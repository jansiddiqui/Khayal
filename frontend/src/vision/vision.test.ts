import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { apply, REFERENCE_112, similarity, toMatrix, type Point } from "./align";
import { Agreement, cosine, normalise, scorePeople, voteFrame, type EnrolledPerson, type MatchRule } from "./match";
import { laplacianVariance } from "./quality";
import { ENROL_LIMITS, MATCH_RULE, QUALITY_LIMITS } from "./settings";
import { MODEL_TAG } from "./loader";

const RULE: MatchRule = { accept: 0.5, margin: 0.08, agree: 3, window: 4 };
const vec = (...xs: number[]) => normalise(Float32Array.from(xs));

describe("shipped model files (docs/vision/design.md section 8)", () => {
  // Vitest runs from frontend/.
  const at = (file: string) => resolve(process.cwd(), "public/models/vision", file);
  it.each([
    ["face_detection_yunet_2023mar.onnx", "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4", "LICENSE-yunet.txt", "MIT License"],
    // fp32 since face-fp32; the hash is OpenCV Zoo's own (its Git LFS pointer), checked on 2 December 2026.
    ["face_recognition_sface_2021dec.onnx", "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79", "LICENSE-sface.txt", "Apache License"],
  ])("%s has the reviewed SHA-256 and its licence beside it", (file, sha256, licence, words) => {
    const bytes = readFileSync(at(file));
    expect(createHash("sha256").update(bytes).digest("hex")).toBe(sha256);
    expect(readFileSync(at(licence), "utf8")).toContain(words);
  });
});

describe("matching never says a wrong name", () => {
  const people: EnrolledPerson[] = [
    { memberId: 1, name: "Rahul", relation: "Grandson (son's son)", vectors: [vec(1, 0, 0), vec(0.9, 0.1, 0)] },
    { memberId: 2, name: "Meena", relation: "Daughter", vectors: [vec(0, 1, 0)] },
  ];

  it("scores each person by their best photo", () => {
    const scores = scorePeople(vec(1, 0.05, 0), people);
    expect(scores[0]!.memberId).toBe(1);
    expect(scores[0]!.score).toBeCloseTo(cosine(vec(1, 0.05, 0), vec(1, 0, 0)), 6);
  });

  it("is unsure below the threshold, or when two people are too close", () => {
    expect(voteFrame(scorePeople(vec(1, 0, 0), people), RULE)).toEqual({ kind: "person", memberId: 1 });
    expect(voteFrame(scorePeople(vec(0, 0, 1), people), RULE)).toEqual({ kind: "unsure" }); // a stranger
    expect(voteFrame(scorePeople(vec(1, 1, 0), people), RULE)).toEqual({ kind: "unsure" }); // between two people
    expect(voteFrame([], RULE)).toEqual({ kind: "unsure" });
  });

  it("names someone only when 3 of the last 4 good frames agree", () => {
    const a = new Agreement(RULE);
    const rahul = { kind: "person", memberId: 1 } as const;
    expect(a.push(rahul)).toBeNull();
    expect(a.push({ kind: "unsure" })).toBeNull();
    expect(a.push(rahul)).toBeNull();
    expect(a.push(rahul)).toBe(1);
    a.reset();
    expect(a.push({ kind: "person", memberId: 2 })).toBeNull();
    expect(a.push(rahul)).toBeNull();
    expect(a.push({ kind: "person", memberId: 2 })).toBeNull();
    expect(a.push(rahul)).toBeNull(); // 2 and 2: no one wins
  });
});

describe("alignment", () => {
  it("maps landmarks onto the reference points (exact for a scaled, rotated, shifted copy)", () => {
    const angle = 0.3, scale = 2.5;
    const src: Point[] = REFERENCE_112.map(([x, y]) => [
      scale * (Math.cos(angle) * x - Math.sin(angle) * y) + 40,
      scale * (Math.sin(angle) * x + Math.cos(angle) * y) + 15,
    ]);
    const m = similarity(src);
    src.forEach((p, i) => {
      const [x, y] = apply(m, p);
      expect(x).toBeCloseTo(REFERENCE_112[i]![0], 6);
      expect(y).toBeCloseTo(REFERENCE_112[i]![1], 6);
    });
    const [[a, nb], [b, a2]] = toMatrix(m);
    expect(a).toBeCloseTo(a2, 9);
    expect(nb).toBeCloseTo(-b, 9);
  });
});

describe("quality", () => {
  it("measures blur: a flat picture has no detail, a checkerboard a lot", () => {
    const w = 16, h = 16;
    const flat = new Float32Array(w * h).fill(128);
    const checker = Float32Array.from({ length: w * h }, (_, i) => ((i % w) + Math.floor(i / w)) % 2 ? 255 : 0);
    expect(laplacianVariance(flat, w, h)).toBe(0);
    expect(laplacianVariance(checker, w, h)).toBeGreaterThan(1000);
  });
});

describe("thresholds are the evaluated ones (ml/results/face_thresholds.json)", () => {
  const json = JSON.parse(readFileSync(resolve(process.cwd(), "../ml/results/face_thresholds.json"), "utf8")) as {
    model: string;
    match: { T: number; m: number; frames_needed: number; frames_window: number };
    frame_quality: Record<string, number>;
    enrolment_quality: Record<string, number>;
  };
  const limits = (q: Record<string, number>) => ({
    minEyeDistance: q.min_eye_distance, minSharpness: q.min_sharpness, minBrightness: q.min_brightness,
    maxBrightness: q.max_brightness, maxYaw: q.max_abs_yaw, minPitch: q.min_pitch, maxPitch: q.max_pitch,
  });
  it("match rule, frame and enrolment limits, for the shipped model", () => {
    expect(json.model).toBe(MODEL_TAG);
    expect(MATCH_RULE).toEqual({ accept: json.match.T, margin: json.match.m, agree: json.match.frames_needed, window: json.match.frames_window });
    expect(QUALITY_LIMITS).toEqual(limits(json.frame_quality));
    expect(ENROL_LIMITS).toEqual(limits(json.enrolment_quality));
  });
});

