"""Write ml/results/face_eval.md and the charts in ml/results/face/ from evaluate.main's results."""

from __future__ import annotations

from datetime import date
from typing import Any

import numpy as np

from ml.vision import batch, paths
from ml.vision.embed import MODELS

INK, MUTED, GRID, SURFACE = "#0b0b0b", "#52514e", "#e5e4df", "#fcfcfb"
MODEL_COLOURS = {"sface_int8": "#2a78d6", "sface_fp32": "#eb6834", "mbf": "#1baf7a"}
K_COLOURS = {1: "#86b6ef", 3: "#2a78d6", 5: "#184f95"}  # one hue, light -> dark (k is ordinal)
SHIPPED_KEY = "sface_int8"
SPEED_NOTE = (
    "Measured single-threaded on this laptop (AMD Ryzen 5 5500U, onnxruntime 1.32.0 CPU): SFace **int8** takes "
    "about **0.6 s per crop** in onnxruntime (almost all of it in QLinearConv) but 0.15 s in OpenCV's runtime; "
    "SFace **fp32** takes about **0.07 s** in onnxruntime; YuNet at 640x640 about 0.05 s. onnxruntime-web's wasm "
    "build is usually slower than native onnxruntime, so int8 may be too slow on a cheap phone while fp32 (38.7 MB "
    "instead of 9.9 MB) is about 9x faster here and slightly more accurate. Measure both in the 6.5 benchmark "
    "before choosing; the thresholds below are for int8 and must be re-chosen (same script) if fp32 ships."
)


def pct(x: float, d: int = 1) -> str:
    return f"{100 * x:.{d}f}%"


def _style(ax: Any) -> None:
    ax.set_facecolor(SURFACE)
    ax.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=MUTED, labelsize=8)


def _fig(w: float = 6.4, h: float = 4.0):  # type: ignore[no-untyped-def]
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(w, h), dpi=150)
    fig.patch.set_facecolor(SURFACE)
    _style(ax)
    return fig, ax


def _save(fig: Any, name: str) -> None:
    paths.FACE_RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(paths.FACE_RESULTS_DIR / name, facecolor=SURFACE)


def charts(ctx: dict[str, Any]) -> None:
    ver, models = ctx["ver"], ctx["models"]
    fig, ax = _fig()
    for m in models:
        fpr, tpr = ver[m].big_roc
        ax.plot(np.maximum(fpr, 1e-7), tpr, color=MODEL_COLOURS[m], linewidth=2, label=f"{MODELS[m].label}  (AUC {ver[m].auc:.4f} on 6,000 pairs)")
    for far in (0.01, 0.001):
        ax.axvline(far, color=MUTED, linewidth=0.8, linestyle=":")
    ax.set_xscale("log")
    ax.set_xlim(1e-6, 1)
    ax.set_ylim(0.8, 1.0)
    ax.set_xlabel("False accept rate (all-LFW impostor pairs, log scale)", fontsize=9, color=MUTED)
    ax.set_ylabel("True accept rate", fontsize=9, color=MUTED)
    ax.set_title("LFW verification ROC (all genuine pairs vs 1M impostor pairs)", fontsize=10, color=INK, loc="left")
    ax.legend(fontsize=8, frameon=False, loc="lower right")
    _save(fig, "roc.png")

    fig, ax = _fig()
    curves = ctx["curves"]
    for k in (1, 3, 5):
        d, f = curves["sface_int8"][k]
        ax.plot(np.maximum(f, 1e-5), d, color=K_COLOURS[k], linewidth=2, label=f"SFace int8, k = {k}")
    for m in models:
        if m == "sface_int8":
            continue
        d, f = curves[m][3]
        ax.plot(np.maximum(f, 1e-5), d, color=MODEL_COLOURS[m], linewidth=1.5, linestyle="--", label=f"{MODELS[m].label}, k = 3")
    ax.axvline(0.001, color=MUTED, linewidth=0.8, linestyle=":")
    ax.set_xscale("log")
    ax.set_xlim(1e-5, 1)
    ax.set_ylim(0, 1)
    ax.set_xlabel("Outsiders named (FAR, log scale)", fontsize=9, color=MUTED)
    ax.set_ylabel("Family members named correctly (DIR)", fontsize=9, color=MUTED)
    ax.set_title("Open-set identification, test-half families (no margin)", fontsize=10, color=INK, loc="left")
    ax.legend(fontsize=8, frameon=False, loc="lower right")
    _save(fig, "dir_far.png")

    fig, ax = _fig()
    for k, (ts, corr, far) in ctx["tradeoff"].items():
        ax.plot(ts, corr, color=K_COLOURS[k], linewidth=2, label=f"Named correctly, k = {k}")
    ax.axvline(ctx["T"], color=INK, linewidth=1, linestyle="--")
    ax.text(ctx["T"] + 0.005, 0.03, f"T = {ctx['T']:.3f}", fontsize=8, color=INK)
    ax.set_xlim(0.2, 0.9)
    ax.set_ylim(0, 1)
    ax.set_xlabel(f"Threshold T (margin m = {ctx['M']:.2f})", fontsize=9, color=MUTED)
    ax.set_ylabel("Share of family-member probes", fontsize=9, color=MUTED)
    ax.set_title("SFace int8: what the threshold costs (test-half families)", fontsize=10, color=INK, loc="left")
    ax.legend(fontsize=8, frameon=False, loc="upper right")
    _save(fig, "threshold_tradeoff.png")

    rows = ctx["rob_rows"]
    fig, ax = _fig(7.2, 4.6)
    y = np.arange(len(rows))[::-1]
    nogate = [r["open"].correct for r in rows]
    gate = [r["open_q"].correct for r in rows]
    ax.barh(y + 0.2, nogate, height=0.38, color="#86b6ef", label="No quality checks")
    ax.barh(y - 0.2, gate, height=0.38, color="#2a78d6", label="With the good-frame checks")
    ax.set_yticks(y, [r["condition"] for r in rows], fontsize=8)
    ax.set_xlim(0, 1)
    ax.set_xlabel(f"Family members named correctly (k = 3, T = {ctx['T']:.3f}, m = {ctx['M']:.2f})", fontsize=9, color=MUTED)
    ax.set_title("Robustness: correct names per condition (single frame)", fontsize=10, color=INK, loc="left")
    ax.legend(fontsize=8, frameon=False, loc="upper center", bbox_to_anchor=(0.4, -0.13), ncol=2)
    _save(fig, "robustness.png")

    import matplotlib.pyplot as plt

    th, en = ctx["th"], ctx["enrol"]
    fig, axes = plt.subplots(1, 5, figsize=(12.5, 3.0), dpi=150, sharey=True)
    fig.patch.set_facecolor(SURFACE)
    panels = (
        ("eye_distance", "eye distance (px)", [th.min_eye_distance], [en.min_eye_distance], (0, 80)),
        ("sharpness", "sharpness", [th.min_sharpness], [en.min_sharpness], (0, 600)),
        ("brightness", "brightness", [th.min_brightness, th.max_brightness], [en.min_brightness, en.max_brightness], (0, 255)),
        ("yaw", "|yaw|", [th.max_abs_yaw], [en.max_abs_yaw], (0, 0.8)),
        ("pitch", "pitch", [th.min_pitch, th.max_pitch], [en.min_pitch, en.max_pitch], (0.2, 0.9)),
    )
    for ax, (key, label, cuts, ecuts, lims) in zip(axes, panels, strict=True):
        _style(ax)
        centres, rate, _ = ctx["cut_curves"][key]
        ax.plot(centres, rate, color="#2a78d6", linewidth=2, marker="o", markersize=3)
        for c in cuts:
            ax.axvline(c, color=INK, linewidth=1, linestyle="--")
        for c in ecuts:
            ax.axvline(c, color="#eb6834", linewidth=1, linestyle=":")
        ax.set_xlim(*lims)
        ax.set_ylim(0, 1)
        ax.set_title(label, fontsize=9, color=INK, loc="left")
    axes[0].set_ylabel("Members named correctly", fontsize=9, color=MUTED)
    fig.suptitle("Correct names by frame quality (all conditions pooled; dashed = frame cut, dotted = enrolment cut)", fontsize=9, color=INK, x=0.01, ha="left")
    _save(fig, "quality.png")


def write(ctx: dict[str, Any]) -> None:
    charts(ctx)
    ver, choice, tr, models = ctx["ver"], ctx["choice"], ctx["test_rates"], ctx["models"]
    T, M, th, enrol = ctx["T"], ctx["M"], ctx["th"], ctx["enrol"]
    base, data = ctx["base"], ctx["data"]
    n_img = len(data.files)
    n_miss = int((~base["detected"].astype(bool)).sum())
    several = int((base["status"] == batch.STATUS["several"]).sum())
    pools, fams = ctx["pools"], ctx["fams"]
    L: list[str] = []
    a = L.append
    a("# Face recognition for \"Who is this?\": evaluation")
    a("")
    a(f"Generated by `python -m ml.vision.evaluate` (from `ml/.venv`, `ml/requirements-vision.txt`) on {date.today().isoformat()}. "
      "Research evaluation for `docs/vision/design.md` section 6; no dataset or research-only weight is shipped. "
      "Pipeline: YuNet 2023mar (score >= 0.6, NMS 0.3, 640x640 input) -> 5-point similarity alignment to 112x112 -> embedding -> cosine. "
      "Exact pre/post-processing and the browser port: `ml/vision/README.md`.")
    a("")
    a("## Recommendation (SFace int8, the shipped model)")
    a("")
    c = choice["sface_int8"]
    cf0 = ctx["crossfit"]["sface_int8"]
    held = "val" if cf0["test"].t >= cf0["val"].t else "test"  # the half that did NOT set the stricter T
    t3 = ctx["rec_rates"]["sface_int8"][held][3]
    fr_rows = ctx["frame_rows"]
    gated = next(r for r in fr_rows if r["gate"])
    a(f"- **Threshold T = {T:.3f}** (cosine of L2-normalised embeddings; person score = max over that person's enrolled photos) "
      f"and **margin m = {M:.2f}** over the second-best person: the stricter of two cross-fitted choices (each half of the LFW "
      f"people chooses on its own 25 families, keeping the 95% bootstrap bound of *a member given another member's name* and "
      f"*an outsider given a name* at or below 0.1% for k = 1, 3 and 5).")
    a(f"- On the {'validation' if held == 'val' else 'test'} half's 25 families (held out from the stricter choice) with 3 enrolled photos per person: **{pct(t3.correct)} named correctly, "
      f"{pct(t3.not_sure_member)} \"not sure\"**, {pct(t3.wrong_name, 2)} wrong name, {pct(t3.unknown_named, 3)} of outsiders named "
      f"(overall false-accept rate {pct(t3.far, 3)}).")
    a(f"- With the good-frame checks and the **3-of-4-frames rule**: {pct(gated['rule_correct'])} named correctly, "
      f"{pct(gated['rule_wrong'], 3)} wrong name, {pct(gated['rule_unknown'], 3)} of outsiders named.")
    a(f"- **Frame checks** (camera): eye distance >= {th.min_eye_distance:.0f} px, sharpness >= {th.min_sharpness:.0f}, "
      f"brightness {th.min_brightness:.0f}-{th.max_brightness:.0f}, |yaw| <= {th.max_abs_yaw:.2f}, pitch {th.min_pitch:.2f}-{th.max_pitch:.2f}.")
    a(f"- **Enrolment checks** (family photos): eye distance >= {enrol.min_eye_distance:.0f} px, sharpness >= {enrol.min_sharpness:.0f}, "
      f"brightness {enrol.min_brightness:.0f}-{enrol.max_brightness:.0f}, |yaw| <= {enrol.max_abs_yaw:.2f}, pitch {enrol.min_pitch:.2f}-{enrol.max_pitch:.2f}; "
      "exactly one face. Recommend 3 or more usable photos per person.")
    a("- All of these are in `ml/results/face_thresholds.json`. The OpenCV sample's 0.363 is far too loose for \"never a wrong name\" (table in 6.2).")
    a(f"- **Speed warning.** {SPEED_NOTE}")
    a("")

    a("## 6.1 Verification on LFW (standard 6,000 pairs, 10 folds)")
    a("")
    a(f"LFW original 250x250 images (not funnelled), {n_img:,} images of {len(data.identities):,} people. Every model gets the same "
      "detection and alignment. Accuracy: the threshold is fitted on 9 folds and tested on the 10th. TAR @ FAR on the 6,000 pairs "
      "has only 3,000 impostor pairs (0.1% = 3 pairs), so it is repeated on **every same-person pair in LFW** "
      f"({ver[models[0]].n_big_genuine:,}) against **{ver[models[0]].n_big_impostor:,} random different-person pairs**.")
    a("")
    a("| Model | Weights licence | Accuracy (10-fold) | AUC | TAR @ FAR 1% (6k) | TAR @ FAR 0.1% (6k) | TAR @ FAR 1% (1M) | TAR @ FAR 0.1% (1M) | Cosine at FAR 0.1% (1M) |")
    a("|---|---|---|---|---|---|---|---|---|")
    for m in models:
        v = ver[m]
        a(f"| {MODELS[m].label} | {MODELS[m].licence} | {pct(v.acc_mean, 2)} ± {pct(v.acc_std, 2)} | {v.auc:.4f} | {pct(v.tar_1, 2)} | "
          f"{pct(v.tar_01, 2)} | {pct(v.big_tar_1, 2)} | {pct(v.big_tar_01, 2)} | {v.big_thr_01:.3f} |")
    a("")
    a(f"Published LFW accuracies for comparison: SFace int8 99.32%, fp32 99.40% (OpenCV Zoo), buffalo_s / MBF 99.70% (InsightFace). "
      f"Our numbers use YuNet + our alignment on the unfunnelled images, so small differences are expected.")
    a("")
    pairs_miss = ver[models[0]].n_pairs_with_miss
    a(f"**YuNet misses** (score >= 0.6): {n_miss} of {n_img:,} LFW images ({pct(n_miss / n_img, 2)}) had no detection; "
      f"{pairs_miss} of the 6,000 pairs contain one. These images are **not dropped**: they use a fixed fallback (the median "
      "of all detected LFW landmarks, which works because LFW faces are centred by construction; the app would instead refuse "
      f"the frame). Accuracy on the pairs without a miss: " + ", ".join(f"{MODELS[m].label} {pct(ver[m].acc_no_miss, 2)}" for m in models) + ". "
      f"{several:,} images had more than one face; the one nearest the image centre was used.")
    a("")
    a("![ROC](face/roc.png)")
    a("")

    a("## 6.2 Few-shot open-set identification (our real use)")
    a("")
    a(f"- **People:** the {sum(len(v) for v in pools.split_ids.values())} LFW people with >= 10 images, split at random into validation "
      f"and test halves ({len(pools.split_ids['val'])} / {len(pools.split_ids['test'])}); each person capped at 30 images. Plus 1,000 people "
      "with fewer than 10 images (500 per half) as visitors.")
    a(f"- **Families:** {len(fams)} random families of 8 (25 validation, 25 test), each from its own half, so thresholds are never "
      "chosen on the people they are tested on. Each member has 5 photos set aside for enrolment; k = 1, 3, 5 use the first k, so "
      "the probes are the same for every k.")
    a("- **Probes:** the remaining photos of the 8 members (known), and every pool photo of anyone else in that half: the other "
      "people with >= 10 images and the visitors (unknown).")
    a("- **Rule:** name person P only if P's score >= T **and** it beats the second-best person by >= m. Otherwise \"not sure\". "
      "False accept = an outsider named, or a member given another member's name. Probes where YuNet found no face count as \"not sure\".")
    a("")
    a("**Choosing T and m.** On one half's 25 families only: the (T, m) with the most correct names (mean over k = 1, 3, 5) such "
      "that, for every k, the 95th percentile of a 1,000-sample **bootstrap over families** of both \"member given another member's "
      "name\" and \"outsider named\" is <= 0.1%. (A plain point estimate was not enough: false accepts cluster on a few look-alike "
      "people, so a threshold that just meets 0.1% on one set of families overshoots on another.) This is done on each half and "
      "tested on the other (cross-fitting); the **recommendation is the stricter of the two** (higher T, higher m).")
    a("")
    a("| Model | Chosen on | T | m | Held-out k = 1: correct / false accepts | k = 3 | k = 5 |")
    a("|---|---|---|---|---|---|---|")
    cf = ctx["crossfit"]
    for m in models:
        for src, key, held in (("validation", "val", "val_to_test"), ("test", "test", "test_to_val")):
            ch = cf[m][key]
            cells = " | ".join(f"{pct(cf[m][held][k].correct)} / {pct(cf[m][held][k].far, 3)}" for k in (1, 3, 5))
            a(f"| {MODELS[m].label} | {src} half | {ch.t:.3f} | {ch.m:.2f} | {cells} |")
    a("")
    a("**At the recommended (T, m)** (the stricter pair; each half shown separately, so one of the two is partly in-sample):")
    a("")
    a("| Model | T | m | Half | k | Named correctly | Not sure | Wrong name (members) | Outsiders named | Overall false accepts | Member / outsider probes |")
    a("|---|---|---|---|---|---|---|---|---|---|---|")
    for m in models:
        ch = choice[m]
        for sp in ("val", "test"):
            for k in (1, 3, 5):
                r = ctx["rec_rates"][m][sp][k]
                a(f"| {MODELS[m].label} | {ch.t:.3f} | {ch.m:.2f} | {sp} | {k} | {pct(r.correct)} | {pct(r.not_sure_member)} | {pct(r.wrong_name, 3)} | "
                  f"{pct(r.unknown_named, 3)} | {pct(r.far, 3)} | {r.n_member:,} / {r.n_unknown:,} |")
    a("")
    la = ctx["lookalikes"]
    tot = sum(la.values())
    a(f"**Who gets a wrong name** (SFace int8, k = 3, all 50 families, recommended T and m): {tot} false accepts in total. "
      "The most frequent (probe's real identity -> name given):")
    a("")
    a("| Real person | Named as | Times |")
    a("|---|---|---|")
    for (who, as_), cnt in la.most_common(8):
        a(f"| {who.replace('_', ' ')} | {as_.replace('_', ' ')} | {cnt} |")
    a("")
    a("Brothers (George W. and Jeb Bush) and other look-alikes dominate. This is exactly the family risk: a relative who is "
      "**not enrolled** can be named as an enrolled sibling, and the margin cannot help because only one of them is in the gallery. "
      "The app should therefore encourage enrolling every regular visitor, so look-alikes compete with each other and the margin "
      "turns them into \"not sure\".")
    a("")
    a("**Threshold sweep** (SFace int8, k = 3, both halves together, m as recommended), for choosing a stricter T later:")
    a("")
    a("| T | Named correctly | Not sure | Outsiders named | Wrong name |")
    a("|---|---|---|---|---|")
    for t, r in ctx["sweep"][SHIPPED_KEY]:
        a(f"| {t:.2f} | {pct(r.correct)} | {pct(r.not_sure_member)} | {pct(r.unknown_named, 3)} | {pct(r.wrong_name, 3)} |")
    a("")
    oc = ctx["opencv_rates"][3]
    a("")
    a(f"For comparison, SFace int8 at **OpenCV's sample threshold 0.363 with no margin** (k = 3): {pct(oc.correct)} named correctly but "
      f"**{pct(oc.wrong_name, 2)} of members given a wrong name and {pct(oc.unknown_named, 2)} of outsiders named**. That threshold was set "
      "for verification, not for never naming the wrong person.")
    a("")
    a("![DIR at FAR](face/dir_far.png)")
    a("")
    a("![Threshold trade-off](face/threshold_tradeoff.png)")
    a("")
    a("### The 3-of-4-frames rule")
    a("")
    a("Each test probe (k = 3) was turned into 4 \"camera frames\" (independent jitter: shift up to 6 px, brightness x0.8-1.2, "
      "Gaussian blur sigma 0-1, mild noise), each run through detection, alignment and SFace int8. A frame names a person under "
      "(T, m); the answer is a name only when the same person is named in at least 3 of the 4 frames.")
    a("")
    a("| Good-frame checks | Single frame: correct | Single frame: wrong name | Single frame: outsiders named | 3 of 4: correct | 3 of 4: wrong name | 3 of 4: outsiders named |")
    a("|---|---|---|---|---|---|---|")
    for r in fr_rows:
        s = r["single"]
        a(f"| {'on' if r['gate'] else 'off'} | {pct(s.correct)} | {pct(s.wrong_name, 3)} | {pct(s.unknown_named, 3)} | "
          f"{pct(r['rule_correct'])} | {pct(r['rule_wrong'], 3)} | {pct(r['rule_unknown'], 3)} |")
    a("")
    a(f"({fr_rows[0]['n_member']:,} member and {fr_rows[0]['n_unknown']:,} outsider probes.) The frames are synthetic copies of one photo, so "
      "they are more alike than real video frames; the rule's real benefit against one-off flukes is probably larger than shown, "
      "and its cost in \"not sure\" somewhat larger too.")
    a("")

    a("## 6.3 Robustness (synthetic, SFace int8)")
    a("")
    a(f"The test half's probe pool ({len(ctx['test_pool']):,} images) under each condition, applied to the whole photo **before** "
      "detection. Enrolment photos stay clean (as in the app). Verification columns: each degraded member photo against that "
      "person's other clean photos (genuine) and 200 random other people's clean photos (impostor); balanced accuracy at the "
      f"LFW 10-fold threshold ({ver['sface_int8'].threshold_mean:.3f}); TAR and FAR at T = {T:.3f}. Open-set columns: the test families "
      f"with k = 3 at (T, m). \"Refused\" = no face found or a frame check failed (the safe outcome: the elder is asked to adjust). "
      "The robustness passes exist for the test half only, and the stricter (T, m) came from that half's families, so read the "
      "conditions against the clean row rather than as held-out absolute numbers.")
    a("")
    a("| Condition | Median eye dist. (px) | No face | Balanced acc. | TAR @ T | FAR @ T | Open-set correct | Open-set false accepts | Refused by checks | Correct with checks | False accepts with checks | Main refusal reasons |")
    a("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in ctx["rob_rows"]:
        reasons = ", ".join(f"{k} {v}" for k, v in sorted(r["reasons"].items(), key=lambda kv: -kv[1])[:3]) or "-"
        a(f"| {r['condition']} | {r['median_q']['eye_distance']:.0f} | {pct(r['miss'])} | {pct(r['bal_acc'])} | {pct(r['tar_T'])} | "
          f"{pct(r['far_T'], 3)} | {pct(r['open'].correct)} | {pct(r['open'].far, 3)} | {pct(r['refused'])} | {pct(r['open_q'].correct)} | "
          f"{pct(r['open_q'].far, 3)} | {reasons} |")
    a("")
    a("![Robustness](face/robustness.png)")
    a("")

    a("## Quality thresholds: how they were chosen")
    a("")
    a("Measured as in `ml/vision/quality.py` (and to be ported exactly): eye distance in source pixels between YuNet's eye points; "
      "sharpness = variance of the 3x3 Laplacian of the grey aligned 112x112 crop over its central 80x80; brightness = mean grey of "
      "the same region; yaw = horizontal nose offset from the eye midpoint / eye distance (eyes levelled first); pitch = "
      "(nose y - eye y) / (mouth y - eye y).")
    a("")
    a("**Face size** (open-set, k = 3, no other checks):")
    a("")
    a("| Condition | Median eye distance (px) | Named correctly | Not sure | False accepts |")
    a("|---|---|---|---|---|")
    for cnd, ed, r in ctx["size_rows"]:
        a(f"| {cnd} | {ed:.1f} | {pct(r.correct)} | {pct(r.not_sure_member)} | {pct(r.far, 3)} |")
    a("")
    a(f"**How the cuts were set.** Every member probe of the test families (k = 3) under every condition above is one \"frame\" "
      f"({ctx['n_frames_q']:,} frames, {pct(ctx['pooled_ok'])} named correctly overall) with its quality numbers and whether it was named "
      "correctly at (T, m). For each measure the frames are split into 20 equal-count bins (about 1,900 frames each, so a bin's rate has a "
      "standard error under 1 point). Starting from each extreme, bins are cut while their correct-name rate is more than 3 points below "
      "the pooled rate (frames) or below the pooled rate at all (enrolment); the cut stops at the first bin that passes. Where no tail "
      "fails, the cut is just the lowest or highest value seen (no evidence for a cut). Eye distance comes from the size sweep instead "
      "(the smallest size within 1 point of clean), because size and sharpness move together. Pose cuts leave out the two "
      "occlusion conditions, whose covered mouths move YuNet's mouth points and would be mistaken for a tilted head.")
    a("")
    a("The checks are about **usefulness and guidance**, not safety: false accepts stayed at or below 0.04% in every condition even "
      "without them, because T controls them. The cuts were set on the same synthetic test-half frames they are shown on, so treat "
      "them as starting values to re-check with real camera frames.")
    a("")
    a(f"- **Eye distance >= {th.min_eye_distance:.0f} px (frames) / {enrol.min_eye_distance:.0f} px (enrolment).** Recognition holds up well "
      "down to small faces (table above). Enrolment requires >= 40 px: the aligned crop's eyes are 35.2 px apart, so the crop is never "
      "upsampled. (Design.md's 80 px could not be tested: LFW faces have a median eye distance of about 43 px.)")
    a(f"- **Sharpness >= {th.min_sharpness:.0f} (frames) / {enrol.min_sharpness:.0f} (enrolment)**: the one measure with a clear drop "
      "(the blurriest fifth of frames are named correctly only about 75-80% of the time).")
    a(f"- **Brightness {th.min_brightness:.0f}-{th.max_brightness:.0f} (frames) / {enrol.min_brightness:.0f}-{enrol.max_brightness:.0f} (enrolment).** "
      "SFace was surprisingly tolerant of dark faces here (gamma 2.5 and x0.3 + noise still named most members), so the frame bounds "
      "only catch extremes. Real low light also brings detector misses and motion blur, which the other checks handle.")
    a(f"- **|yaw| <= {th.max_abs_yaw:.2f} (frames) / {enrol.max_abs_yaw:.2f} (enrolment); pitch {th.min_pitch:.2f}-{th.max_pitch:.2f} / "
      f"{enrol.min_pitch:.2f}-{enrol.max_pitch:.2f}.** LFW is mostly near-frontal, so turned heads are rare here; tune with real camera frames.")
    a("")
    a("![Correct names by frame quality](face/quality.png)")
    a("")

    a("## 6.4 Fairness")
    a("")
    a("- **Not measured.** The verified option, RFW (Racial Faces in-the-Wild; its Indian subset, about 3,000 people and 6,000 pairs), "
      "is for non-commercial research only and needs a request from an official university account (whdeng.cn/RFW). Jan has "
      "requested access; until it arrives, this is a stated limitation.")
    a("- LFW is mostly white, male, adult and well-lit celebrity photos. The numbers above say nothing about elderly Indian faces, "
      "grandchildren or the lighting of an Indian home.")
    a("- InsightFace's published MR-ALL South Asian figure for buffalo_s is 73.39 (vs 99.70 on LFW), a sign that small models can "
      "lose a lot on South Asian faces. The SFace training data of the zoo file is not stated.")
    a("- What protects the elder anyway: the threshold is set for false accepts, so a model that is weaker on a group turns into "
      "more \"not sure\", not more wrong names, **provided** impostor scores do not rise for that group. That proviso is exactly what "
      "RFW would test (impostor score distributions per group); it is not verified here.")
    a("")

    a("## Limitations")
    a("")
    a("- LFW celebrities are not families: real relatives look more alike than random LFW people, so the wrong-name rate within a "
      "family is probably **underestimated**. The margin m is the guard for this; consider a larger m if a pilot shows look-alike errors.")
    a("- Degradations are synthetic and applied to already-compressed 250x250 JPEGs; real phone frames differ.")
    a("- At 0.1%, the member wrong-name rate rests on a few thousand member probes per half (a handful of events), so it is a coarse estimate.")
    a("- Embeddings for the large passes were computed with OpenCV's runtime for the int8 file (identical network and preprocessing; "
      "cosine >= 0.9999 to onnxruntime on the same crop, checked in `ml/vision/test_vision.py`) because it is 4x faster on this CPU.")
    a("")

    a("## Licences and sources")
    a("")
    a("- **LFW** (Huang, Ramesh, Berg, Learned-Miller, *Labeled Faces in the Wild*, UMass Amherst TR 07-49, 2007). The UMass site did not "
      "resolve on 2 December 2026 and no licence text was reachable; used through scikit-learn's checksum-pinned figshare mirror "
      "for research evaluation only, never redistributed (gitignored `ml/vision/data/`).")
    a("- **YuNet 2023mar** (OpenCV Zoo, `face_detection_yunet`): MIT. Wu et al., *YuNet*, Machine Intelligence Research 2023.")
    a("- **SFace 2021dec int8 / fp32** (OpenCV Zoo, `face_recognition_sface`): Apache-2.0. Zhong et al., *SFace: Sigmoid-Constrained "
      "Hypersphere Loss for Robust Face Recognition*, IEEE TIP 2021.")
    a("- **InsightFace buffalo_s / w600k_mbf** (MobileFaceNet trained on WebFace600K): the pretrained models are for "
      "**non-commercial research purposes only**; used here only as a reference number, kept in gitignored `ml/vision/weights/`, never shipped.")
    a("- **RFW**: non-commercial research only, by request (not used yet).")
    a("- onnxruntime (MIT), opencv-python (Apache-2.0), scikit-learn (BSD-3).")
    a("")
    (paths.RESULTS_DIR / "face_eval.md").write_text("\n".join(L), encoding="utf-8")
