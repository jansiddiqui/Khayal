/**
 * Enrolment in the caregiver's browser (docs/vision/design.md section 3): each family photo is
 * read where it already is (the private, authenticated photo route), and only a clear photo with
 * exactly one face becomes face data. No photo is sent anywhere new; only the numbers are stored.
 */
import { fetchPhotoBlob, putMemberFaces, type FaceUpload, type FamilyMember } from "../api/client";
import { loadVision, MODEL_TAG, type VisionRuntime } from "./loader";
import { detectFaces, embedFace } from "./pipeline";
import type { QualityProblem } from "./quality";
// Enrolment photos must be clearer than camera frames: a stored face is used every day.
import { ENROL_LIMITS } from "./settings";

export type PhotoVerdict = { kind: "used" } | { kind: "group" } | { kind: "none" } | { kind: "poor"; problem: QualityProblem };

export async function readPhoto(rt: VisionRuntime, url: string): Promise<{ verdict: PhotoVerdict; face?: FaceUpload }> {
  const bitmap = await createImageBitmap(await fetchPhotoBlob(url));
  try {
    const faces = await detectFaces(rt, bitmap);
    if (faces.length === 0) return { verdict: { kind: "none" } };
    if (faces.length > 1) return { verdict: { kind: "group" } };
    const sample = await embedFace(rt, bitmap, faces[0]!, ENROL_LIMITS);
    const problem = sample.quality.problems[0];
    if (problem) return { verdict: { kind: "poor", problem } };
    const q = sample.quality;
    return {
      verdict: { kind: "used" },
      face: {
        photo: "",
        vector: Array.from(sample.vector),
        quality: {
          eye_px: Math.round(q.eyeDistance),
          brightness: Math.round(q.brightness),
          sharpness: Math.round(q.sharpness),
          yaw: Math.round(q.yaw * 100) / 100,
          pitch: Math.round(q.pitch * 100) / 100,
        },
      },
    };
  } finally {
    bitmap.close();
  }
}

/** Read every photo of one person and store their usable faces (replacing any before). */
export async function enrolMember(
  patientId: number,
  member: FamilyMember,
  onProgress: (fraction: number) => void = () => undefined,
): Promise<Record<string, PhotoVerdict>> {
  const rt = await loadVision((f) => onProgress(f * 0.5));
  const verdicts: Record<string, PhotoVerdict> = {};
  const faces: FaceUpload[] = [];
  for (const [i, photo] of member.photos.entries()) {
    const { verdict, face } = await readPhoto(rt, photo.url);
    verdicts[photo.id] = verdict;
    if (face) faces.push({ ...face, photo: photo.id });
    onProgress(0.5 + (0.5 * (i + 1)) / Math.max(1, member.photos.length));
  }
  await putMemberFaces(patientId, member.id, MODEL_TAG, faces);
  return verdicts;
}
