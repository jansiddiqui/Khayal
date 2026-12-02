/**
 * Is this face good enough to enrol or to match? (docs/vision/design.md sections 3–4)
 *
 * Measured on the detection (size, frontal-ness) and on the aligned 112×112 crop (brightness,
 * sharpness). The limits come from the evaluation (ml/results/face_thresholds.json); a refused
 * frame is the safe outcome, so the elder hears gentle guidance instead of a guess.
 */
import type { Point } from "./align";

export interface QualityLimits {
  /** Distance between the eyes in the original picture, in pixels. */
  minEyeDistance: number;
  /** Mean grey level of the crop, 0–255. */
  minBrightness: number;
  maxBrightness: number;
  /** Variance of the Laplacian of the crop's grey image. */
  minSharpness: number;
  /** |nose offset from the eyes' midpoint, eyes levelled| / eye distance. */
  maxYaw: number;
  /** Nose height between eyes (0) and mouth (1), eyes levelled. */
  minPitch: number;
  maxPitch: number;
}

export type QualityProblem = "small" | "dark" | "bright" | "blurry" | "turned";

export interface Quality {
  eyeDistance: number;
  brightness: number;
  sharpness: number;
  yaw: number;
  pitch: number;
  problems: QualityProblem[];
}

/** Grey levels round(0.299 R + 0.587 G + 0.114 B) of an RGBA image (as ml/vision/quality.py). */
export function grey(image: ImageData): Float32Array {
  const out = new Float32Array(image.width * image.height);
  const d = image.data;
  for (let i = 0, j = 0; j < out.length; i += 4, j++) out[j] = Math.round(0.299 * d[i]! + 0.587 * d[i + 1]! + 0.114 * d[i + 2]!);
  return out;
}

/** The central 80×80 of the 112×112 crop (rows and columns 16..95): face, not background. */
const WIN_FROM = 16, WIN_TO = 95;

/**
 * Population variance of the 3×3 Laplacian [[0,1,0],[1,−4,1],[0,1,0]] of the grey image, over
 * rows and columns `from`..`to` (every neighbour inside the image): a standard blur measure.
 */
export function laplacianVariance(g: Float32Array, width: number, height: number, from = 1, to = Math.min(width, height) - 2): number {
  let sum = 0, sumSq = 0, n = 0;
  for (let y = Math.max(1, from); y <= Math.min(height - 2, to); y++) {
    for (let x = Math.max(1, from); x <= Math.min(width - 2, to); x++) {
      const i = y * width + x;
      const v = g[i - 1]! + g[i + 1]! + g[i - width]! + g[i + width]! - 4 * g[i]!;
      sum += v;
      sumSq += v * v;
      n++;
    }
  }
  const mean = sum / n;
  return sumSq / n - mean * mean;
}

/**
 * landmarks: right eye, left eye, nose tip, right mouth corner, left mouth corner (picture order),
 * in original-picture pixels; crop: the aligned 112×112 face. Same definitions as
 * ml/vision/quality.py; refusal order: too small, too dark, too bright, blurry, turned away.
 */
export function measure(landmarks: readonly Point[], crop: ImageData, limits: QualityLimits): Quality {
  const [eyeA, eyeB, nose, mouthA, mouthB] = landmarks as [Point, Point, Point, Point, Point];
  const eyeDistance = Math.hypot(eyeB[0] - eyeA[0], eyeB[1] - eyeA[1]);
  // Level the eyes (rotate every point around the first eye), then measure.
  const angle = Math.atan2(eyeB[1] - eyeA[1], eyeB[0] - eyeA[0]);
  const cos = Math.cos(-angle), sin = Math.sin(-angle);
  const level = ([x, y]: Point): Point => [eyeA[0] + (x - eyeA[0]) * cos - (y - eyeA[1]) * sin, eyeA[1] + (x - eyeA[0]) * sin + (y - eyeA[1]) * cos];
  const [e1, e2, n, m1, m2] = [eyeA, eyeB, nose, mouthA, mouthB].map(level) as [Point, Point, Point, Point, Point];
  const eyeMidX = (e1[0] + e2[0]) / 2, eyeMidY = (e1[1] + e2[1]) / 2;
  const yaw = (n[0] - eyeMidX) / eyeDistance;
  const pitch = (n[1] - eyeMidY) / ((m1[1] + m2[1]) / 2 - eyeMidY);
  const g = grey(crop);
  let total = 0, count = 0;
  for (let y = WIN_FROM; y <= WIN_TO; y++) {
    for (let x = WIN_FROM; x <= WIN_TO; x++) {
      total += g[y * crop.width + x]!;
      count++;
    }
  }
  const brightness = total / count;
  const sharpness = laplacianVariance(g, crop.width, crop.height, WIN_FROM, WIN_TO);
  const problems: QualityProblem[] = [];
  if (eyeDistance < limits.minEyeDistance) problems.push("small");
  if (brightness < limits.minBrightness) problems.push("dark");
  if (brightness > limits.maxBrightness) problems.push("bright");
  if (sharpness < limits.minSharpness) problems.push("blurry");
  if (Math.abs(yaw) > limits.maxYaw || pitch < limits.minPitch || pitch > limits.maxPitch) problems.push("turned");
  return { eyeDistance, brightness, sharpness, yaw, pitch, problems };
}
