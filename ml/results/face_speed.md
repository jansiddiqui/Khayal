# Face recognition: speed in the browser (design.md 6.5)

**Shipped since face-fp32: SFace fp32** (see "Decision" below). The first table is the measurement that led to it.

Measured on 2 December 2026 with the development page `/__vision-bench` (`frontend/src/pages/VisionBench.tsx`,
only in development builds). Setup:
- headless Chrome, emulated phone screen (375 × 812, 2× pixels), onnxruntime-web 1.31.1 (SIMD wasm);
- **one thread** (no cross-origin isolation, as on the deployed site today);
- the three public-domain fixture photos, 9 timed runs after a warm-up, median per step.

**Phone profile:** Chrome DevTools CPU throttling, run on this laptop (AMD Ryzen 5 5500U).
- 1× is the laptop itself.
- 4× is roughly a mid-range Android phone; 6× is a cheap one (the usual DevTools "low-end mobile" setting).
- These are emulations, not a real phone; the real phone check is listed as still to do.

A "frame" is one camera picture: detection (YuNet, fixed 640×640 input), alignment, quality, embedding.
The screen names someone after **3 agreeing good frames**.

| Embedder | CPU | Load (download cached, start runtime) | Detect | Embed | Frame | About 3 frames to a name |
|---|---|---|---|---|---|---|
| **SFace int8 (shipped)** | 1× | 1.3 s | 121 ms | 701 ms | 825 ms | 2.5 s |
| SFace int8 | 4× | 6.7 s | 606 ms | 3,673 ms | 4,209 ms | 12.6 s |
| SFace int8 | 6× | 12.6 s | 1,189 ms | 7,383 ms | 8,567 ms | 25.7 s |
| SFace fp32 (not shipped) | 1× | 1.5 s | 128 ms | 144 ms | 264 ms | 0.8 s |
| SFace fp32 | 4× | 5.8 s | 651 ms | 794 ms | 1,423 ms | 4.3 s |
| SFace fp32 | 6× | 8.7 s | 1,111 ms | 1,221 ms | 2,343 ms | 7.0 s |

- **The int8 file is about 5× slower than fp32 in onnxruntime-web.** Its quantised convolutions (QLinearConv)
  are slow in the wasm build; onnxruntime on the laptop showed the same (0.6 s vs 0.07 s). It is smaller
  (9.9 MB vs 38.7 MB), not faster.
- **On a cheap phone, int8 needs about 26 s to name someone; fp32 about 7 s.** fp32 is also slightly more
  accurate (LFW 99.37% vs 99.23%, `face_eval.md`), and its evaluated thresholds are T = 0.490, m = 0.16.
- **Detection** costs about 1.1 s per frame at 6× whatever the embedder, because YuNet's input is fixed at
  640×640.

## Decision: fp32 shipped (branch `face-fp32`)

After this measurement fp32 was approved and replaced int8 in the app (thresholds re-chosen for fp32 in
`face_eval.md`: T = 0.490, m = 0.16).

**Measured again with the shipped files** (same page and phone profile, 9 timed runs, median per step), this
time with nothing else running on the laptop. Both models came out about twice as fast as in the table above,
which was most likely slowed by other work running at the same time (the LFW evaluation); the gap between them
is the same.

| Embedder | CPU | Load (download cached, start runtime) | Detect | Embed | Frame | About 3 frames to a name |
|---|---|---|---|---|---|---|
| **SFace fp32 (shipped)** | 1× | 1.3 s | 60 ms | 63 ms | 124 ms | 0.4 s |
| SFace fp32 | 4× | 2.6 s | 285 ms | 326 ms | 611 ms | 1.8 s |
| SFace fp32 | 6× | 4.5–5.1 s | 440–468 ms | 502–510 ms | 951–982 ms | 2.9 s |
| SFace int8 (before) | 1× | 0.7 s | 60 ms | 358 ms | 423 ms | 1.3 s |
| SFace int8 | 4× | 2.4 s | 307 ms | 1,868 ms | 2,180 ms | 6.5 s |
| SFace int8 | 6× | 3.7 s | 533 ms | 3,114 ms | 3,625 ms | 10.9 s |

- On the cheap-phone profile a name now takes about **3 s with fp32 against about 11 s with int8**; the embedding
  step alone is about 6× faster.
- The first use downloads about 54 MB (runtime 14.8 MB, YuNet 0.23 MB, SFace fp32 38.7 MB) instead of about 25 MB,
  once; it is then cached (`khayal-vision-v2`; the old cache with the int8 file is deleted on first use).
- Still emulated: a real phone check is still to do.

**Still possible later (each needs a decision):**
- enable cross-origin isolation (COOP/COEP headers) for multi-threaded wasm;
- a dynamic-shape YuNet at 320 px, which would change the committed model file.
