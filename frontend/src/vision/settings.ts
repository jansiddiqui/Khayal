/**
 * Decision thresholds for the shipped model pair (MODEL_TAG in loader.ts), from the evaluation:
 * ml/results/face_eval.md and ml/results/face_thresholds.json (docs/vision/design.md 4 and 6.2).
 * vision.test.ts checks they match the JSON. Change them only together with a new evaluation.
 */
import type { MatchRule } from "./match";
import type { QualityLimits } from "./quality";

/**
 * Chosen on held-out LFW families so that, at the 95% bootstrap bound, at most 0.1% of answers
 * name an outsider or give a family member another member's name (SFace fp32 since face-fp32:
 * T = 0.490, m = 0.16; int8 had 0.495 / 0.18).
 */
export const MATCH_RULE: MatchRule = { accept: 0.49, margin: 0.16, agree: 3, window: 4 };

/** A camera frame is matched only within these limits (otherwise gentle guidance). */
export const QUALITY_LIMITS: QualityLimits = {
  minEyeDistance: 18,
  minSharpness: 37,
  minBrightness: 13,
  maxBrightness: 215,
  maxYaw: 0.29,
  minPitch: 0.51,
  maxPitch: 0.64,
};

/** A family photo becomes face data only within these (stricter) limits, with exactly one face. */
export const ENROL_LIMITS: QualityLimits = {
  minEyeDistance: 40,
  minSharpness: 37,
  minBrightness: 13,
  maxBrightness: 215,
  maxYaw: 0.29,
  minPitch: 0.51,
  maxPitch: 0.64,
};

/** Good frames without agreement before "I'm not sure who this is". */
export const FRAMES_BEFORE_UNSURE = 8;
/** How often the camera picture is looked at (ms); the next frame waits for the last one. */
export const FRAME_INTERVAL_MS = 200;
