"""Face-recognition evaluation for the report (docs/vision/design.md section 6).

    python -m ml.vision.download             # LFW + research-only weights, into gitignored folders
    python -m ml.vision.stages --workers 11  # the expensive passes, cached in ml/vision/cache/
    python -m ml.vision.evaluate             # metrics, ml/results/face_eval.md, face/*.png, face_thresholds.json

Run from ml/.venv (ml/requirements-vision.txt). Research evaluation only; nothing here is shipped.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np

from ml.vision import augment, batch, lfw, openset, paths, stages
from ml.vision.embed import MODELS, l2n
from ml.vision.quality import Thresholds

SHIPPED = stages.SHIPPED
TARGET_FAR = 0.001
TS = np.round(np.arange(0.20, 0.901, 0.005), 3)
MS = np.round(np.arange(0.0, 0.201, 0.01), 3)
OPENCV_SAMPLE_T = 0.363  # cosine threshold in OpenCV's face_match sample (verification, not open-set)
QI = {name: i for i, name in enumerate(batch.QFIELDS)}


# --- 6.1 verification ---------------------------------------------------------------------------


@dataclass
class Verification:
    model: str
    acc_mean: float
    acc_std: float
    threshold_mean: float
    auc: float
    tar_1: float
    tar_01: float
    big_tar_1: float
    big_tar_01: float
    big_thr_1: float
    big_thr_01: float
    n_big_genuine: int
    n_big_impostor: int
    acc_no_miss: float
    n_pairs_with_miss: int
    roc: tuple[np.ndarray, np.ndarray]
    big_roc: tuple[np.ndarray, np.ndarray]


def _best_threshold(sim: np.ndarray, same: np.ndarray) -> float:
    grid = np.arange(-0.2, 1.0, 0.0005)
    s = np.sort(sim[same])
    d = np.sort(sim[~same])
    tp = len(s) - np.searchsorted(s, grid)
    tn = np.searchsorted(d, grid)
    return float(grid[np.argmax(tp + tn)])


def tar_at_far(gen: np.ndarray, imp: np.ndarray, far: float) -> tuple[float, float]:
    """Threshold = the (1 - far) quantile of impostor scores (higher method); TAR = genuine >= threshold."""
    imp = np.sort(imp)
    k = int(np.ceil(len(imp) * (1 - far)))
    thr = float(imp[min(k, len(imp) - 1)])
    return float((gen > thr).mean()), thr


def _roc(gen: np.ndarray, imp: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    from sklearn.metrics import roc_curve

    y = np.r_[np.ones(len(gen)), np.zeros(len(imp))]
    fpr, tpr, _ = roc_curve(y, np.r_[gen, imp], drop_intermediate=True)
    return fpr, tpr


def large_scale_pairs(labels: np.ndarray, n_impostor: int = 1_000_000, seed: int = 3) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Every same-person pair in LFW, and n_impostor random different-person pairs."""
    ga, gb = [], []
    for ident in np.flatnonzero(np.bincount(labels) >= 2):
        idx = np.flatnonzero(labels == ident)
        i, j = np.triu_indices(len(idx), 1)
        ga.append(idx[i])
        gb.append(idx[j])
    rng = np.random.default_rng(seed)
    ia = rng.integers(0, len(labels), int(n_impostor * 1.01))
    ib = rng.integers(0, len(labels), int(n_impostor * 1.01))
    keep = labels[ia] != labels[ib]
    return np.concatenate(ga), np.concatenate(gb), ia[keep][:n_impostor], ib[keep][:n_impostor]


def pair_cos(e: np.ndarray, a: np.ndarray, b: np.ndarray, chunk: int = 100_000) -> np.ndarray:
    return np.concatenate([(e[a[i : i + chunk]] * e[b[i : i + chunk]]).sum(axis=1) for i in range(0, len(a), chunk)])


def verification(data: lfw.Lfw, base: dict[str, np.ndarray], model: str, big: tuple[np.ndarray, ...]) -> Verification:
    from sklearn.metrics import roc_auc_score

    a, b, same, fold = lfw.pairs(data)
    e = l2n(base[f"emb_{model}"])
    sim = (e[a] * e[b]).sum(axis=1)
    accs, thrs = [], []
    for f in range(10):
        te = fold == f
        t = _best_threshold(sim[~te], same[~te])
        thrs.append(t)
        accs.append(float(((sim[te] >= t) == same[te]).mean()))
    miss = ~(base["detected"][a] & base["detected"][b])
    accs_nm = []
    for f in range(10):
        te = (fold == f) & ~miss
        accs_nm.append(float(((sim[te] >= thrs[f]) == same[te]).mean()))
    gen, imp = sim[same], sim[~same]
    tar1, _ = tar_at_far(gen, imp, 0.01)
    tar01, _ = tar_at_far(gen, imp, 0.001)
    ga, gb, ia, ib = big
    bg = pair_cos(e, ga, gb)
    bi = pair_cos(e, ia, ib)
    btar1, bthr1 = tar_at_far(bg, bi, 0.01)
    btar01, bthr01 = tar_at_far(bg, bi, 0.001)
    return Verification(
        model, float(np.mean(accs)), float(np.std(accs)), float(np.mean(thrs)),
        float(roc_auc_score(same, sim)), tar1, tar01, btar1, btar01, bthr1, bthr01, len(bg), len(bi),
        float(np.mean(accs_nm)), int(miss.sum()), _roc(gen, imp), _roc(bg, bi[:: max(1, len(bi) // 200_000)]),
    )


# --- 6.2 open-set ---------------------------------------------------------------------------------


def family_scored(fam: openset.Family, k: int, gallery: np.ndarray, probe: np.ndarray, valid: np.ndarray) -> openset.Scored:
    """probe/valid are indexed by global image index (clean pass) or a remapped full-size array."""
    pe = {"member": probe[fam.member_probes], "unknown": probe[fam.unknown_probes]}
    pv = {"member": valid[fam.member_probes], "unknown": valid[fam.unknown_probes]}
    return openset.score_family(fam, k, gallery, pe, pv)


def split_scored(fams: list[openset.Family], split: str, k: int, gallery: np.ndarray, probe: np.ndarray, valid: np.ndarray) -> openset.Scored:
    scs = [family_scored(f, k, gallery, probe, valid) for f in fams if f.split == split]
    out = scs[0]
    for s in scs[1:]:
        out = out.concat(s)
    return out


@dataclass
class Choice:
    model: str
    t: float
    m: float
    val_correct: dict[int, float]
    val_far_point: dict[int, float]  # pooled outsider-named rate on validation at (t, m)
    val_far_upper: dict[int, float]  # 95th percentile over the family bootstrap


N_BOOT = 1000


def choose_t_m(
    fams: list[openset.Family], gallery: np.ndarray, valid: np.ndarray, model: str, split: str = "val"
) -> tuple[Choice, dict[int, dict[str, np.ndarray]]]:
    """On one half's families only: the (T, m) with the highest mean correct-name rate over k = 1, 3, 5 such that,
    for every k, the 95th percentile (bootstrap over families, which keeps each person's look-alikes together) of
    both 'member given a wrong name' and 'outsider named' is <= 0.1%. Ties: smaller m, then smaller T.

    A plain point estimate on validation was not enough: at the T it picked, held-out families had 0.16-0.20%
    of outsiders named, because false accepts cluster on a few look-alike people. The bootstrap bound accounts
    for that clustering."""
    val = [f for f in fams if f.split == split]
    rng = np.random.default_rng(5)
    boots = rng.integers(0, len(val), (N_BOOT, len(val)))
    feasible = np.ones((len(TS), len(MS)), bool)
    corr, point, upper = {}, {}, {}
    for k in openset.KS:
        per = [openset.grid_counts(family_scored(f, k, gallery, gallery, valid), TS, MS) for f in val]
        c = {n: np.stack([p[0][n] for p in per]) for n in ("correct", "wrong_name", "unknown_named")}  # (fam, T, m)
        nm = np.array([p[1] for p in per], float)
        nu = np.array([p[2] for p in per], float)
        corr[k] = c["correct"].sum(0) / nm.sum()
        point[k] = c["unknown_named"].sum(0) / nu.sum()
        ub = {}
        for name, den in (("wrong_name", nm), ("unknown_named", nu)):
            samples = np.stack([c[name][b].sum(0) / den[b].sum() for b in boots])  # (boot, T, m)
            ub[name] = np.percentile(samples, 95, axis=0)
        upper[k] = ub["unknown_named"]
        feasible &= (ub["wrong_name"] <= TARGET_FAR) & (ub["unknown_named"] <= TARGET_FAR)
    score = np.where(feasible, np.mean([corr[k] for k in openset.KS], axis=0), -1.0)
    best = None
    for j in range(len(MS)):
        for i in range(len(TS)):
            if score[i, j] >= 0 and (best is None or score[i, j] > score[best] + 1e-12):
                best = (i, j)
    assert best is not None, "no feasible threshold"
    i, j = best
    pick = lambda d: {k: float(d[k][i, j]) for k in openset.KS}  # noqa: E731
    return Choice(model, float(TS[i]), float(MS[j]), pick(corr), pick(point), pick(upper)), {}


# --- quality thresholds from outcomes --------------------------------------------------------------

FRAME_SLACK = 0.03  # frames: refuse a tail whose correct-name rate is > 3 points below the pooled rate (~4 standard errors)
ENROL_SLACK = 0.0  # enrolment photos: refuse any tail below the pooled rate
N_BINS = 20


def rate_by_bins(x: np.ndarray, ok: np.ndarray, n_bins: int = N_BINS) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Equal-count bins of x: (bin centres, correct-name rate, bin edges)."""
    edges = np.unique(np.quantile(x, np.linspace(0, 1, n_bins + 1)))
    idx = np.clip(np.searchsorted(edges, x, side="right") - 1, 0, len(edges) - 2)
    rate = np.array([ok[idx == b].mean() if (idx == b).any() else np.nan for b in range(len(edges) - 1)])
    return (edges[:-1] + edges[1:]) / 2, rate, edges


def lower_cut(x: np.ndarray, ok: np.ndarray, target: float) -> float:
    """Tail rule: walk up from the lowest bin while bins are below target; the cut is where the first bin at or
    above target starts (the lowest observed value when the lowest bin already passes, i.e. no cut)."""
    _, rate, edges = rate_by_bins(x, ok)
    b = 0
    while b < len(rate) and rate[b] < target:
        b += 1
    return float(edges[min(b, len(rate) - 1)])


def upper_cut(x: np.ndarray, ok: np.ndarray, target: float) -> float:
    return -lower_cut(-x, ok, target)


OCCLUSIONS = ("lower_half_occluded", "random_patch")


def outcome_thresholds(q: np.ndarray, ok: np.ndarray, slack: float, min_eye: float, pose_rows: np.ndarray) -> Thresholds:
    """Pose cuts use only frames without synthetic occlusion: covering the mouth moves YuNet's mouth points, which would
    blame a pose for what the occlusion did (occluded frames are still judged by the other checks)."""
    target = float(ok.mean()) - slack
    col = lambda f: q[:, QI[f]]  # noqa: E731
    pq, pok = q[pose_rows], ok[pose_rows]
    ptarget = float(pok.mean()) - slack
    pcol = lambda f: pq[:, QI[f]]  # noqa: E731
    return Thresholds(
        min_eye_distance=min_eye,
        min_sharpness=float(np.floor(lower_cut(col("sharpness"), ok, target))),
        min_brightness=float(np.floor(lower_cut(col("brightness"), ok, target))),
        max_brightness=float(np.ceil(upper_cut(col("brightness"), ok, target))),
        max_abs_yaw=float(np.ceil(upper_cut(np.abs(pcol("yaw")), pok, ptarget) * 100) / 100),
        min_pitch=float(np.floor(lower_cut(pcol("pitch"), pok, ptarget) * 100) / 100),
        max_pitch=float(np.ceil(upper_cut(pcol("pitch"), pok, ptarget) * 100) / 100),
    )


# --- report helpers ----------------------------------------------------------------------------------


def pct(x: float, d: int = 1) -> str:
    return f"{100 * x:.{d}f}%"


def remap(images: np.ndarray, values: np.ndarray, n: int, fill: float = np.nan) -> np.ndarray:
    out = np.full((n, *values.shape[1:]), fill, dtype=values.dtype if fill is not np.nan else np.float32)
    out[images] = values
    return out


def refusal_reasons(status: np.ndarray, q: np.ndarray, th: Thresholds) -> np.ndarray:
    from ml.vision.quality import Quality

    out = np.empty(len(status), dtype=object)
    for i in range(len(status)):
        if status[i] == batch.STATUS["none"] or not np.isfinite(q[i]).all():
            out[i] = "no_face"
            continue
        out[i] = th.refusal(Quality(*(float(v) for v in q[i]))) or ""
    return out


def main() -> None:  # noqa: C901 (a report script, read top to bottom)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--workers", type=int, default=11)
    args = ap.parse_args()
    from ml.vision import report

    data = lfw.load()
    base = stages.clean(data, args.workers)
    n = len(data.files)
    labels = data.labels
    pools = openset.make_pools(labels)
    fams = openset.make_families(pools, labels)
    detected = base["detected"].astype(bool)
    models = [m for m in MODELS if np.isfinite(base[f"emb_{m}"]).all()]

    # 6.1
    big = large_scale_pairs(labels)
    ver = {m: verification(data, base, m, big) for m in models}

    # 6.2 (clean): choose T, m per model on each half (bootstrap-bounded), cross-fitted
    gal = {m: l2n(base[f"emb_{m}"]) for m in models}
    choice: dict[str, Choice] = {}
    test_rates: dict[str, dict[int, openset.Rates]] = {}
    opencv_rates: dict[int, openset.Rates] = {}
    curves: dict[str, dict[int, tuple[np.ndarray, np.ndarray]]] = {}
    tradeoff: dict[int, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
    # Cross-fitting: choose on each half, test on the other; recommend the stricter of the two choices.
    crossfit: dict[str, dict[str, Any]] = {}
    rec_rates: dict[str, dict[str, dict[int, openset.Rates]]] = {}
    sweep: dict[str, list[tuple[float, openset.Rates]]] = {}
    for m in models:
        c_val, _ = choose_t_m(fams, gal[m], detected, m, "val")
        c_test, _ = choose_t_m(fams, gal[m], detected, m, "test")
        crossfit[m] = {
            "val": c_val,
            "test": c_test,
            "val_to_test": {k: openset.rates(split_scored(fams, "test", k, gal[m], gal[m], detected), c_val.t, c_val.m) for k in openset.KS},
            "test_to_val": {k: openset.rates(split_scored(fams, "val", k, gal[m], gal[m], detected), c_test.t, c_test.m) for k in openset.KS},
        }
        c = Choice(m, max(c_val.t, c_test.t), max(c_val.m, c_test.m), {}, {}, {})
        choice[m] = c
        rec_rates[m] = {
            sp: {k: openset.rates(split_scored(fams, sp, k, gal[m], gal[m], detected), c.t, c.m) for k in openset.KS}
            for sp in ("val", "test")
        }
        test_rates[m], curves[m] = {}, {}
        for k in openset.KS:
            sc = split_scored(fams, "test", k, gal[m], gal[m], detected)
            test_rates[m][k] = openset.rates(sc, c.t, c.m)
            if m == SHIPPED and k == 3:
                both = sc.concat(split_scored(fams, "val", k, gal[m], gal[m], detected))
                sweep[m] = [(float(t), openset.rates(both, float(t), c.m)) for t in np.arange(0.40, 0.601, 0.02)]
            taus = np.linspace(0.0, 1.0, 1001)
            curves[m][k] = openset.dir_far(sc, taus)
            if m == SHIPPED:
                if k == 3:
                    opencv_rates[k] = openset.rates(sc, OPENCV_SAMPLE_T, 0.0)
                rs = [openset.rates(sc, float(t), c.m) for t in TS]
                tradeoff[k] = (TS, np.array([r.correct for r in rs]), np.array([r.far for r in rs]))
    T, M = choice[SHIPPED].t, choice[SHIPPED].m

    # Who are the false accepts? (k = 3, both halves, at the recommended T, m)
    from collections import Counter

    lookalikes: Counter[tuple[str, str]] = Counter()
    for fam in fams:
        sc = family_scored(fam, 3, gal[SHIPPED], gal[SHIPPED], detected)
        named = openset.decide(sc, T, M)
        nmem = len(fam.member_probes)
        for u in np.flatnonzero(named & (sc.truth < 0)):
            probe = fam.unknown_probes[u - nmem]
            lookalikes[(data.names[probe], data.identities[fam.members[sc.best[u]]])] += 1
        for u in np.flatnonzero(named & (sc.truth >= 0) & (sc.best != sc.truth)):
            lookalikes[(data.identities[fam.members[sc.truth[u]]], data.identities[fam.members[sc.best[u]]])] += 1

    # quality thresholds (chosen on clean validation-pool images + the size sweep; see report)
    val_pool = pools.pool("val")
    qv = base["quality"][val_pool][detected[val_pool]]
    robust = {c: stages.robust(data, base, c, args.workers) for c in augment.CONDITIONS[1:]}
    test_pool = stages.robust_pool(data)

    def cond_arrays(c: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        if c == "clean":
            st = np.where(detected, 0, batch.STATUS["none"]).astype(np.int8)
            return gal[SHIPPED], st, base["quality"]
        r = robust[c]
        e = remap(r["images"], l2n(r[f"emb_{SHIPPED}"]), n)
        st = remap(r["images"], r["status"].astype(np.float32), n, fill=0).astype(np.int8)
        q = remap(r["images"], r["quality"], n)
        return e, st, q

    def openset_cond(c: str, th: Thresholds | None, k: int = 3) -> tuple[openset.Rates, float]:
        e, st, q = cond_arrays(c)
        ok = st != batch.STATUS["none"]
        if th is not None:
            reasons = refusal_reasons(st, q, th)
            ok = ok & (reasons == "")
        sc = split_scored(fams, "test", k, gal[SHIPPED], np.nan_to_num(e), ok)
        refused = 1.0 - float(ok[test_pool].mean())
        return openset.rates(sc, T, M), refused

    size_conditions = ["clean", "face_80px", "face_60px", "face_40px", "face_30px"]
    size_rows = []
    clean_correct = openset_cond("clean", None)[0].correct
    for c in size_conditions:
        _, st, q = cond_arrays(c)
        ed = q[test_pool, QI["eye_distance"]]
        r, _ = openset_cond(c, None)
        size_rows.append((c, float(np.nanmedian(ed)), r))
    # Outcome-based quality cuts: every member probe (test families, k = 3) under every condition is one frame
    # with its quality numbers and whether it was named correctly at (T, m). A cut is placed where frames on the
    # wrong side are named correctly less than TARGET_OK of the time (FAR is controlled by T, not by these checks).
    frames_q, frames_ok, frames_c = [], [], []
    for c in augment.CONDITIONS:
        e, st, q = cond_arrays(c)
        ok = st != batch.STATUS["none"]
        for fam in fams:
            if fam.split != "test":
                continue
            sc = family_scored(fam, 3, gal[SHIPPED], np.nan_to_num(e), ok)
            nm = len(fam.member_probes)
            named = openset.decide(sc, T, M)[:nm]
            frames_q.append(q[fam.member_probes])
            frames_ok.append(named & (sc.best[:nm] == sc.truth[:nm]))
            frames_c.append(np.full(nm, c, dtype=object))
    fq, fok, fc = np.concatenate(frames_q), np.concatenate(frames_ok), np.concatenate(frames_c)
    good = np.isfinite(fq).all(axis=1)
    fq, fok, fc = fq[good], fok[good], fc[good]
    pose_ok = ~np.isin(fc, OCCLUSIONS)
    # Eye distance from the size sweep: the smallest tested size within 1 point of clean, rounded down.
    ok_sizes = [row for row in size_rows if row[2].correct >= clean_correct - 0.01 and row[2].far <= TARGET_FAR] or size_rows[:1]
    min_eye = float(np.floor(min(row[1] for row in ok_sizes)))
    th = outcome_thresholds(fq, fok, FRAME_SLACK, min_eye, pose_ok)
    cut_curves = {f: rate_by_bins(fq[:, QI[f]] if f != "yaw" else np.abs(fq[:, QI["yaw"]]), fok) for f in ("eye_distance", "sharpness", "brightness", "yaw", "pitch")}

    # 6.3 robustness table
    rob_rows = []
    lfw_thr = ver[SHIPPED].threshold_mean
    member_ids = pools.split_ids["test"]
    rng = np.random.default_rng(11)
    for c in augment.CONDITIONS:
        e, st, q = cond_arrays(c)
        probes = test_pool[np.isin(labels[test_pool], member_ids)]
        gen, imp = [], []
        for p in probes:
            same = pools.member_images[int(labels[p])]
            same = same[same != p]
            gen.append(e[p] @ gal[SHIPPED][same].T)
            others = test_pool[labels[test_pool] != labels[p]]
            imp.append(e[p] @ gal[SHIPPED][rng.choice(others, 200, replace=False)].T)
        g, im = np.concatenate(gen), np.concatenate(imp)
        bal_acc = 0.5 * ((g >= lfw_thr).mean() + (im < lfw_thr).mean())
        r_all, _ = openset_cond(c, None)
        r_q, refused = openset_cond(c, th)
        reasons = refusal_reasons(st[test_pool], q[test_pool], th)
        vals, cnts = np.unique(reasons[reasons != ""], return_counts=True)
        rob_rows.append(
            {
                "condition": c,
                "miss": float((st[test_pool] == batch.STATUS["none"]).mean()),
                "bal_acc": float(bal_acc),
                "tar_T": float((g >= T).mean()),
                "far_T": float((im >= T).mean()),
                "n_imp": len(im),
                "open": r_all,
                "open_q": r_q,
                "refused": refused,
                "reasons": {str(v): int(cn) for v, cn in zip(vals, cnts, strict=True)},
                "median_q": {f: float(np.nanmedian(q[test_pool, QI[f]])) for f in batch.QFIELDS},
            }
        )

    # 6.2 frames: 3-of-4 rule on test families (k = 3), with and without the quality gate
    fr = [stages.frames(data, base, i, args.workers) for i in range(stages.N_FRAMES)]
    frame_rows = []
    for gate in (None, th):
        per_frame = []
        for f in fr:
            e = remap(f["images"], l2n(f[f"emb_{SHIPPED}"]), n)
            st = remap(f["images"], f["status"].astype(np.float32), n, fill=0).astype(np.int8)
            ok = st != batch.STATUS["none"]
            if gate is not None:
                ok &= refusal_reasons(st, remap(f["images"], f["quality"], n), gate) == ""
            per_frame.append([family_scored(fm, 3, gal[SHIPPED], np.nan_to_num(e), ok) for fm in fams if fm.split == "test"])
        named_all, person_all, truth_all, single = [], [], [], []
        for j in range(len(per_frame[0])):
            scs = [per_frame[i][j] for i in range(stages.N_FRAMES)]
            dec = np.stack([openset.decide(s, T, M) for s in scs], axis=1)
            best = np.stack([s.best for s in scs], axis=1)
            nm, pr = openset.multi_frame(dec, best)
            named_all.append(nm)
            person_all.append(pr)
            truth_all.append(scs[0].truth)
            single.append(scs[0])
        nm, pr, tr = np.concatenate(named_all), np.concatenate(person_all), np.concatenate(truth_all)
        s0 = single[0]
        for s in single[1:]:
            s0 = s0.concat(s)
        mem = tr >= 0
        frame_rows.append(
            {
                "gate": gate is not None,
                "single": openset.rates(s0, T, M),
                "rule_correct": float((nm & mem & (pr == tr)).sum() / mem.sum()),
                "rule_wrong": float((nm & mem & (pr != tr)).sum() / mem.sum()),
                "rule_unknown": float((nm & ~mem).sum() / (~mem).sum()),
                "rule_far": float(((nm & mem & (pr != tr)).sum() + (nm & ~mem).sum()) / len(tr)),
                "n_member": int(mem.sum()),
                "n_unknown": int((~mem).sum()),
            }
        )

    enrol = outcome_thresholds(fq, fok, ENROL_SLACK, max(40.0, th.min_eye_distance), pose_ok)
    thresholds = {
        "model": "sface-int8-2021dec+yunet-2023mar",
        "match": {
            "T": T,
            "m": M,
            "frames_needed": 3,
            "frames_window": 4,
            "person_score": "max cosine over the person's enrolled embeddings (all L2-normalised)",
            "target_false_accept": TARGET_FAR,
        },
        "detector": {"input": [640, 640], "score_threshold": 0.6, "nms_threshold": 0.3, "exactly_one_face": True},
        "frame_quality": asdict(th),
        "enrolment_quality": asdict(enrol),
        "quality_definitions": "ml/vision/quality.py (eye distance in source px between YuNet eye points; sharpness = variance of the 3x3 Laplacian of the grey 112x112 aligned crop over its central 80x80; brightness = mean grey of the same region; yaw = (nose_x - eye_mid_x) / eye_distance after levelling the eyes; pitch = (nose_y - eye_y) / (mouth_y - eye_y))",
        "evidence": "ml/results/face_eval.md",
    }
    paths.RESULTS_DIR.mkdir(exist_ok=True)
    (paths.RESULTS_DIR / "face_thresholds.json").write_text(json.dumps(thresholds, indent=2) + "\n", encoding="utf-8")

    ctx: dict[str, Any] = {
        "data": data, "base": base, "pools": pools, "fams": fams, "ver": ver, "choice": choice,
        "test_rates": test_rates, "crossfit": crossfit, "lookalikes": lookalikes, "rec_rates": rec_rates, "sweep": sweep, "opencv_rates": opencv_rates, "curves": curves, "tradeoff": tradeoff,
        "size_rows": size_rows, "clean_correct": clean_correct, "th": th, "enrol": enrol, "rob_rows": rob_rows,
        "frame_rows": frame_rows, "qv": qv, "cut_curves": cut_curves, "n_frames_q": int(len(fok)), "pooled_ok": float(fok.mean()), "robust": robust, "test_pool": test_pool, "T": T, "M": M,
        "models": models, "big": big,
    }
    report.write(ctx)
    print(f"T = {T}, m = {M}; wrote {paths.RESULTS_DIR / 'face_eval.md'}")


if __name__ == "__main__":
    main()
