/**
 * Face detection and embedding in the browser (docs/vision/design.md section 1), the same steps
 * as OpenCV's FaceDetectorYN + FaceRecognizerSF, without OpenCV:
 *
 * 1. YuNet (input fixed at 640×640): the picture scaled down so its long side is at most 640, drawn
 *    at the top left of a black 640×640 frame, BGR, 0–255; outputs per stride (8, 16, 32): cls, obj,
 *    bbox, kps. score = √(cls·obj); box centre = (col + dx, row + dy)·stride, size = exp(dw, dh)·stride;
 *    landmarks = (col + kx, row + ky)·stride; then OpenCV's NMSBoxes (integer rects, IoU ≤ 0.3).
 *    Verified against OpenCV in ml/vision/README.md.
 * 2. Alignment: least-squares similarity onto the ArcFace reference points (align.ts).
 * 3. SFace: the 112×112 crop as RGB, 0–255, no mean or scale; the output is L2-normalised here.
 *
 * Checked against the Python reference (ml/vision/, OpenCV) in vision/parity.test.ts.
 */
import type { Tensor } from "onnxruntime-web";
import { alignedCrop, similarity, type Point } from "./align";
import type { VisionRuntime } from "./loader";
import { normalise } from "./match";
import { measure, type Quality, type QualityLimits } from "./quality";

/** YuNet 2023mar's input is fixed at 640×640 (onnxruntime refuses other sizes). */
export const DETECT_SIDE = 640;
export const SCORE_THRESHOLD = 0.6;
export const NMS_IOU = 0.3;
const STRIDES = [8, 16, 32] as const;

export interface Face {
  score: number;
  /** x, y, width, height in the original picture's pixels. */
  box: [number, number, number, number];
  /** Right eye, left eye, nose tip, right and left mouth corners, in picture order. */
  landmarks: Point[];
}

/** Scale and drawn size for a picture of `width`×`height` in the fixed DETECT_SIDE² input. */
export function detectGeometry(width: number, height: number, side = DETECT_SIDE) {
  const scale = Math.min(1, side / Math.max(width, height));
  const w = Math.max(1, Math.round(width * scale));
  const h = Math.max(1, Math.round(height * scale));
  return { scale, w, h, padW: side, padH: side };
}

/** RGBA pixels (w×h) → YuNet's CHW BGR float input (padW×padH, black padding). */
export function yunetInput(rgba: Uint8ClampedArray, w: number, h: number, padW: number, padH: number): Float32Array {
  const plane = padW * padH;
  const out = new Float32Array(3 * plane);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const i = (y * w + x) * 4;
      const o = y * padW + x;
      out[o] = rgba[i + 2]!; // B
      out[plane + o] = rgba[i + 1]!; // G
      out[2 * plane + o] = rgba[i]!; // R
    }
  }
  return out;
}

/** IoU of OpenCV's integer rects (C++ truncation toward zero), area = w·h. */
function iou(a: Face["box"], b: Face["box"]): number {
  const [ax, ay, aw, ah] = a.map(Math.trunc) as [number, number, number, number];
  const [bx, by, bw, bh] = b.map(Math.trunc) as [number, number, number, number];
  const x1 = Math.max(ax, bx), y1 = Math.max(ay, by);
  const x2 = Math.min(ax + aw, bx + bw), y2 = Math.min(ay + ah, by + bh);
  const inter = x2 > x1 && y2 > y1 ? (x2 - x1) * (y2 - y1) : 0;
  return inter / (aw * ah + bw * bh - inter);
}

export type YunetOutputs = Record<string, { data: ArrayLike<number> }>;

/** Decode YuNet's outputs (in padded-input pixels) and suppress overlaps. */
export function decodeYunet(outputs: YunetOutputs, padW: number, padH: number, threshold = SCORE_THRESHOLD, nms = NMS_IOU): Face[] {
  const candidates: Face[] = [];
  for (const stride of STRIDES) {
    const cols = padW / stride, rows = padH / stride;
    const cls = outputs[`cls_${stride}`]!.data, obj = outputs[`obj_${stride}`]!.data;
    const bbox = outputs[`bbox_${stride}`]!.data, kps = outputs[`kps_${stride}`]!.data;
    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) {
        const i = r * cols + c;
        const score = Math.sqrt(Math.min(1, Math.max(0, cls[i]!)) * Math.min(1, Math.max(0, obj[i]!)));
        if (score < threshold) continue;
        const cx = (c + bbox[i * 4]!) * stride, cy = (r + bbox[i * 4 + 1]!) * stride;
        const w = Math.exp(bbox[i * 4 + 2]!) * stride, h = Math.exp(bbox[i * 4 + 3]!) * stride;
        const landmarks: Point[] = [];
        for (let k = 0; k < 5; k++) landmarks.push([(c + kps[i * 10 + 2 * k]!) * stride, (r + kps[i * 10 + 2 * k + 1]!) * stride]);
        candidates.push({ score, box: [cx - w / 2, cy - h / 2, w, h], landmarks });
      }
    }
  }
  // OpenCV runs NMSBoxes only with 2 or more candidates (and then keeps scores strictly above the threshold).
  if (candidates.length < 2) return candidates;
  const ranked = candidates.filter((f) => f.score > threshold).sort((a, b) => b.score - a.score);
  const kept: Face[] = [];
  for (const f of ranked) if (kept.every((k) => iou(k.box, f.box) <= nms)) kept.push(f);
  return kept;
}

/** Scale faces from detector pixels back to the original picture. */
export function rescale(faces: Face[], scale: number): Face[] {
  return faces.map((f) => ({
    score: f.score,
    box: [f.box[0] / scale, f.box[1] / scale, f.box[2] / scale, f.box[3] / scale],
    landmarks: f.landmarks.map(([x, y]) => [x / scale, y / scale] as Point),
  }));
}

/** SFace's input (`data`) from the aligned 112×112 RGBA crop: CHW RGB, 0–255; output `fc1` is 128-d, not normalised. */
export function sfaceInput(crop: ImageData): Float32Array {
  const plane = crop.width * crop.height;
  const out = new Float32Array(3 * plane);
  const d = crop.data;
  for (let j = 0; j < plane; j++) {
    out[j] = d[j * 4]!;
    out[plane + j] = d[j * 4 + 1]!;
    out[2 * plane + j] = d[j * 4 + 2]!;
  }
  return out;
}

function size(source: CanvasImageSource): { width: number; height: number } {
  if (source instanceof HTMLVideoElement) return { width: source.videoWidth, height: source.videoHeight };
  if (source instanceof HTMLImageElement) return { width: source.naturalWidth, height: source.naturalHeight };
  const s = source as { width: number; height: number };
  return { width: s.width, height: s.height };
}

/** Every face in a picture or video frame, in its own pixels. */
export async function detectFaces(rt: VisionRuntime, source: CanvasImageSource): Promise<Face[]> {
  const { width, height } = size(source);
  const g = detectGeometry(width, height);
  const canvas = document.createElement("canvas");
  canvas.width = g.w;
  canvas.height = g.h;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  if (!ctx) throw new Error("No 2D canvas");
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(source, 0, 0, g.w, g.h);
  const input = yunetInput(ctx.getImageData(0, 0, g.w, g.h).data, g.w, g.h, g.padW, g.padH);
  const feeds = { [rt.detector.inputNames[0]!]: new rt.ort.Tensor("float32", input, [1, 3, g.padH, g.padW]) };
  const outputs = (await rt.detector.run(feeds)) as Record<string, Tensor>;
  return rescale(decodeYunet(outputs as unknown as YunetOutputs, g.padW, g.padH), g.scale);
}

export interface FaceSample {
  vector: Float32Array;
  quality: Quality;
}

/** The face's embedding and quality, from its landmarks in `source`. */
export async function embedFace(rt: VisionRuntime, source: CanvasImageSource, face: Face, limits: QualityLimits): Promise<FaceSample> {
  const crop = alignedCrop(source, similarity(face.landmarks));
  const feeds = { [rt.embedder.inputNames[0]!]: new rt.ort.Tensor("float32", sfaceInput(crop), [1, 3, 112, 112]) };
  const out = (await rt.embedder.run(feeds)) as Record<string, Tensor>;
  const vector = normalise(Float32Array.from(out[rt.embedder.outputNames[0]!]!.data as Float32Array));
  return { vector, quality: measure(face.landmarks, crop, limits) };
}
