"""Few-shot open-set identification for "Who is this?" (design.md 6.2): families, the name / not-sure rule, metrics."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

KS = (1, 3, 5)
FAMILY_SIZE = 8
MIN_IMAGES = 10
CAP_PER_PERSON = 30
N_NONMEMBER_IDS = 1000
N_FAMILIES = 50
MAX_ENROL = max(KS)


@dataclass(frozen=True)
class Pools:
    member_images: dict[int, np.ndarray]  # identity -> image indices (shuffled, capped at 30)
    split_ids: dict[str, np.ndarray]  # "val"/"test" -> identities with >= 10 images
    nonmember_images: dict[str, np.ndarray]  # "val"/"test" -> image indices of people with < 10 images

    def pool(self, split: str) -> np.ndarray:
        """Every image used as a probe somewhere in this split (members' capped lists + non-members)."""
        parts = [self.member_images[i] for i in self.split_ids[split]] + [self.nonmember_images[split]]
        return np.concatenate(parts)


@dataclass(frozen=True)
class Family:
    split: str
    members: np.ndarray  # 8 identities
    enrol: dict[int, np.ndarray]  # identity -> first 5 image indices (k uses the first k)
    member_probes: np.ndarray  # image indices
    member_truth: np.ndarray  # position 0..7 of the true person
    unknown_probes: np.ndarray  # image indices of people outside the family


def make_pools(labels: np.ndarray, seed: int = 0) -> Pools:
    rng = np.random.default_rng(seed)
    counts = np.bincount(labels)
    big = np.flatnonzero(counts >= MIN_IMAGES)
    small = np.flatnonzero(counts < MIN_IMAGES)
    big = rng.permutation(big)
    half = len(big) // 2
    split_ids = {"val": np.sort(big[:half]), "test": np.sort(big[half:])}
    member_images = {int(i): rng.permutation(np.flatnonzero(labels == i))[:CAP_PER_PERSON] for i in big}
    chosen = rng.choice(small, N_NONMEMBER_IDS, replace=False)
    nm = {"val": chosen[: N_NONMEMBER_IDS // 2], "test": chosen[N_NONMEMBER_IDS // 2 :]}
    nonmember_images = {s: np.flatnonzero(np.isin(labels, ids)) for s, ids in nm.items()}
    return Pools(member_images, split_ids, nonmember_images)


def make_families(pools: Pools, labels: np.ndarray, seed: int = 1) -> list[Family]:
    rng = np.random.default_rng(seed)
    fams: list[Family] = []
    for f in range(N_FAMILIES):
        split = "val" if f < N_FAMILIES // 2 else "test"
        members = rng.choice(pools.split_ids[split], FAMILY_SIZE, replace=False)
        enrol, probes, truth = {}, [], []
        for pos, ident in enumerate(members):
            imgs = rng.permutation(pools.member_images[int(ident)])
            enrol[int(ident)] = imgs[:MAX_ENROL]
            probes.append(imgs[MAX_ENROL:])
            truth.append(np.full(len(imgs) - MAX_ENROL, pos))
        pool = pools.pool(split)
        unknown = pool[~np.isin(labels[pool], members)]
        fams.append(Family(split, members, enrol, np.concatenate(probes), np.concatenate(truth), unknown))
    return fams


def person_scores(probe_emb: np.ndarray, gallery: list[np.ndarray]) -> np.ndarray:
    """(n_probes, n_people): best cosine over each person's enrolment embeddings (all L2-normalised)."""
    return np.stack([(probe_emb @ g.T).max(axis=1) for g in gallery], axis=1)


def top2(scores: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    order = np.argsort(-scores, axis=1)
    rows = np.arange(scores.shape[0])
    return scores[rows, order[:, 0]], scores[rows, order[:, 1]], order[:, 0]


@dataclass
class Scored:
    """Per-probe best score, second-best score, best person and truth (-1 = not in the family)."""

    s1: np.ndarray
    s2: np.ndarray
    best: np.ndarray
    truth: np.ndarray
    valid: np.ndarray  # False when the frame would be refused (no face / quality); never named

    def concat(self, other: Scored) -> Scored:
        return Scored(*(np.concatenate([getattr(self, f), getattr(other, f)]) for f in ("s1", "s2", "best", "truth", "valid")))


def score_family(fam: Family, k: int, emb_gallery: np.ndarray, probe_emb: dict[str, np.ndarray], probe_valid: dict[str, np.ndarray]) -> Scored:
    """emb_gallery: clean embeddings indexed by image; probe_emb/valid: 'member' and 'unknown' arrays aligned
    with fam.member_probes / fam.unknown_probes."""
    gallery = [emb_gallery[fam.enrol[int(i)][:k]] for i in fam.members]
    out = []
    for kind, truth in (("member", fam.member_truth), ("unknown", np.full(len(fam.unknown_probes), -1))):
        s = person_scores(probe_emb[kind], gallery)
        s1, s2, best = top2(s)
        out.append(Scored(s1, s2, best, truth, probe_valid[kind].copy()))
    return out[0].concat(out[1])


@dataclass(frozen=True)
class Rates:
    correct: float  # member probes named correctly / member probes
    not_sure_member: float  # member probes not named / member probes
    wrong_name: float  # member probes given another member's name / member probes
    unknown_named: float  # unknown probes named / unknown probes
    far: float  # all false names / all probes
    n_member: int
    n_unknown: int


def decide(sc: Scored, t: float, m: float) -> np.ndarray:
    return sc.valid & (sc.s1 >= t) & ((sc.s1 - sc.s2) >= m)


def rates(sc: Scored, t: float, m: float) -> Rates:
    named = decide(sc, t, m)
    mem = sc.truth >= 0
    correct = named & mem & (sc.best == sc.truth)
    wrong = named & mem & (sc.best != sc.truth)
    unk = named & ~mem
    nm, nu = int(mem.sum()), int((~mem).sum())
    return Rates(
        correct=correct.sum() / max(nm, 1),
        not_sure_member=(mem & ~named).sum() / max(nm, 1),
        wrong_name=wrong.sum() / max(nm, 1),
        unknown_named=unk.sum() / max(nu, 1),
        far=(wrong.sum() + unk.sum()) / max(nm + nu, 1),
        n_member=nm,
        n_unknown=nu,
    )


def grid_counts(sc: Scored, ts: np.ndarray, ms: np.ndarray) -> tuple[dict[str, np.ndarray], int, int]:
    """Counts of correct / wrong_name / unknown_named over a T x m grid, plus (n_member, n_unknown)."""
    mem = sc.truth >= 0
    right = sc.best == sc.truth
    shape = (len(ts), len(ms))
    out = {k: np.zeros(shape) for k in ("correct", "wrong_name", "unknown_named")}
    gap = sc.s1 - sc.s2
    for j, m in enumerate(ms):
        ok = sc.valid & (gap >= m)
        for name, sel in (("correct", mem & right), ("wrong_name", mem & ~right), ("unknown_named", ~mem)):
            s = np.sort(sc.s1[ok & sel])
            out[name][:, j] = len(s) - np.searchsorted(s, ts, side="left")
    return out, int(mem.sum()), int((~mem).sum())


def grid_rates(sc: Scored, ts: np.ndarray, ms: np.ndarray) -> dict[str, np.ndarray]:
    """correct / wrong_name / unknown_named rates over a T x m grid."""
    c, nm, nu = grid_counts(sc, ts, ms)
    return {
        "correct": c["correct"] / max(nm, 1),
        "wrong_name": c["wrong_name"] / max(nm, 1),
        "unknown_named": c["unknown_named"] / max(nu, 1),
    }


def multi_frame(frame_named: np.ndarray, frame_best: np.ndarray, need: int = 3) -> tuple[np.ndarray, np.ndarray]:
    """frame_named/frame_best: (n_probes, 4). A name is given when the same person is named in >= need frames.
    Returns (named, person)."""
    n, f = frame_best.shape
    named = np.zeros(n, bool)
    person = np.full(n, -1)
    for p in range(int(frame_best.max(initial=0)) + 1):
        votes = (frame_named & (frame_best == p)).sum(axis=1)
        hit = votes >= need
        named |= hit
        person[hit] = p
    return named, person


def dir_far(sc: Scored, taus: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Open-set ROC without the margin: DIR(tau) = member probes with the right top-1 and s1 >= tau;
    FAR(tau) = unknown probes with s1 >= tau."""
    mem = sc.truth >= 0
    good = np.sort(sc.s1[mem & (sc.best == sc.truth) & sc.valid])
    unk = np.sort(sc.s1[~mem & sc.valid])
    dir_ = (len(good) - np.searchsorted(good, taus)) / max(int(mem.sum()), 1)
    far = (len(unk) - np.searchsorted(unk, taus)) / max(int((~mem).sum()), 1)
    return dir_, far
