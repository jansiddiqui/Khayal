/**
 * Open-set matching that never says a wrong name (docs/vision/design.md section 4).
 *
 * A person's score is the best cosine similarity between the camera face and their enrolled
 * faces. One frame names someone only when the best person scores at least `accept` and beats the
 * second-best person by `margin`. The screen says the name only when the same person wins `agree`
 * of the last `window` good frames; anything else is "not sure".
 */

export interface EnrolledPerson {
  memberId: number;
  name: string;
  relation: string;
  /** Unit-length embeddings, one per usable family photo. */
  vectors: readonly Float32Array[];
}

export interface MatchRule {
  /** Cosine similarity a person must reach (chosen for a false-accept rate of at most 0.1%). */
  accept: number;
  /** How far ahead of the second-best person the best one must be. */
  margin: number;
  /** Same person in `agree` of the last `window` good frames. */
  agree: number;
  window: number;
}

export interface PersonScore {
  memberId: number;
  score: number;
}

export type FrameVote = { kind: "person"; memberId: number } | { kind: "unsure" };

export function cosine(a: Float32Array, b: Float32Array): number {
  let dot = 0;
  for (let i = 0; i < a.length; i++) dot += a[i]! * b[i]!;
  return dot;
}

/** L2-normalise in place and return it (a zero vector stays zero). */
export function normalise(v: Float32Array): Float32Array {
  let sum = 0;
  for (const x of v) sum += x * x;
  const norm = Math.sqrt(sum);
  if (norm > 0) for (let i = 0; i < v.length; i++) v[i]! /= norm;
  return v;
}

/** Every person's best similarity to this face, best first. */
export function scorePeople(face: Float32Array, people: readonly EnrolledPerson[]): PersonScore[] {
  return people
    .filter((p) => p.vectors.length > 0)
    .map((p) => ({ memberId: p.memberId, score: Math.max(...p.vectors.map((v) => cosine(face, v))) }))
    .sort((a, b) => b.score - a.score);
}

/** One good frame's vote: a person only when the best clears the threshold and the margin. */
export function voteFrame(scores: readonly PersonScore[], rule: MatchRule): FrameVote {
  const [best, second] = scores;
  if (!best || best.score < rule.accept) return { kind: "unsure" };
  if (second && best.score - second.score < rule.margin) return { kind: "unsure" };
  return { kind: "person", memberId: best.memberId };
}

/** The last few good frames' votes; a name only when one person wins `agree` of the last `window`. */
export class Agreement {
  private votes: FrameVote[] = [];

  constructor(private readonly rule: MatchRule) {}

  push(vote: FrameVote): number | null {
    this.votes = [...this.votes, vote].slice(-this.rule.window);
    const counts = new Map<number, number>();
    for (const v of this.votes) if (v.kind === "person") counts.set(v.memberId, (counts.get(v.memberId) ?? 0) + 1);
    for (const [memberId, n] of counts) if (n >= this.rule.agree) return memberId;
    return null;
  }

  /** Votes so far (for "not sure" after enough frames without agreement). */
  get size(): number {
    return this.votes.length;
  }

  reset(): void {
    this.votes = [];
  }
}
