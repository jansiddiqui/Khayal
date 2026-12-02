// @vitest-environment node
/**
 * The browser pipeline gives the same numbers as the Python/OpenCV reference (ml/vision/,
 * frontend/src/vision/fixtures/reference.json "parity"): the same model files, the exact same input
 * tensors, our decode, alignment and normalisation. The canvas resize and warp are not covered here
 * (they need a browser); the screenshots and the speed page exercise them.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import * as ort from "onnxruntime-web";
import { describe, expect, it } from "vitest";
import { similarity, toMatrix, type Point } from "./align";
import { normalise } from "./match";
import { decodeYunet, rescale, type YunetOutputs } from "./pipeline";

const root = process.cwd(); // Vitest runs from frontend/.
const file = (...p: string[]) => resolve(root, ...p);
interface Detection {
  score: number;
  box: [number, number, number, number];
  landmarks: [number, number][];
}
const ref = JSON.parse(readFileSync(file("src/vision/fixtures/reference.json"), "utf8")) as {
  parity: {
    image: string;
    yunet_input: { width: number; height: number; scale_to_original: number };
    yunet_detections_input_coords: Detection[];
    align_matrix: [[number, number, number], [number, number, number]];
    sface_output_raw: number[];
  };
  images: { file: string; detections: Detection[]; embedding: number[] }[];
};
const P = ref.parity;
ort.env.wasm.numThreads = 1;

async function session(name: string): Promise<ort.InferenceSession> {
  return ort.InferenceSession.create(new Uint8Array(readFileSync(file("public/models/vision", name))));
}

describe("parity with OpenCV (ml/vision/README.md)", () => {
  it("YuNet + our decode find the same face, box and 5 points", async () => {
    const det = await session("face_detection_yunet_2023mar.onnx");
    const u8 = new Uint8Array(readFileSync(file("src/vision/fixtures/parity/yunet-input.u8")));
    const input = new ort.Tensor("float32", Float32Array.from(u8), [1, 3, P.yunet_input.height, P.yunet_input.width]);
    const out = await det.run({ [det.inputNames[0]!]: input });
    const faces = decodeYunet(out as unknown as YunetOutputs, P.yunet_input.width, P.yunet_input.height);
    expect(faces).toHaveLength(P.yunet_detections_input_coords.length);
    faces.forEach((f, i) => {
      const r = P.yunet_detections_input_coords[i]!;
      expect(f.score).toBeCloseTo(r.score, 4);
      f.box.forEach((v, k) => expect(v).toBeCloseTo(r.box[k]!, 2));
      f.landmarks.forEach(([x, y], k) => {
        expect(x).toBeCloseTo(r.landmarks[k]![0], 2);
        expect(y).toBeCloseTo(r.landmarks[k]![1], 2);
      });
    });
  }, 60_000);

  it("our least-squares similarity is OpenCV's alignment matrix", () => {
    const [face] = rescale(
      P.yunet_detections_input_coords.map((d) => ({ score: d.score, box: d.box, landmarks: d.landmarks as Point[] })),
      P.yunet_input.scale_to_original,
    );
    const m = toMatrix(similarity(face!.landmarks));
    m.forEach((row, i) => row.forEach((v, j) => expect(Math.abs(v - P.align_matrix[i]![j]!)).toBeLessThan(0.01)));
  });

  it("SFace on the same aligned crop gives the same 128-d embedding", async () => {
    const emb = await session("face_recognition_sface_2021dec_int8.onnx");
    const u8 = new Uint8Array(readFileSync(file("src/vision/fixtures/parity/sface-input.u8")));
    const out = await emb.run({ [emb.inputNames[0]!]: new ort.Tensor("float32", Float32Array.from(u8), [1, 3, 112, 112]) });
    const raw = out[emb.outputNames[0]!]!.data as Float32Array;
    expect(raw).toHaveLength(128);
    raw.forEach((v, i) => expect(Math.abs(v - P.sface_output_raw[i]!)).toBeLessThan(1e-3));
    // Normalised, it is the stored reference embedding of that photo.
    const mine = normalise(Float32Array.from(raw));
    const stored = ref.images.find((im) => im.file === P.image)!.embedding;
    let dot = 0;
    mine.forEach((v, i) => (dot += v * stored[i]!));
    expect(dot).toBeGreaterThan(0.9999);
  }, 60_000);
});
