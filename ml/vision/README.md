# `ml/vision`: face pipeline reference and evaluation

Python reference for the browser face pipeline in `docs/vision/design.md` (YuNet -> 5-point alignment ->
SFace -> open-set match), plus the evaluation for the report (`ml/results/face_eval.md`). Research code:
run it from `ml/.venv` with `ml/requirements-vision.txt`. Nothing here is imported by the backend.

```
ml/.venv/Scripts/python -m ml.vision.download             # LFW + research-only weights (gitignored folders)
ml/.venv/Scripts/python -m ml.vision.fixtures             # frontend/src/vision/fixtures/reference.json + parity/
ml/.venv/Scripts/python -m ml.vision.stages --workers 10  # LFW passes, cached in ml/vision/cache/ (about 1-2 h on a 6-core laptop)
ml/.venv/Scripts/python -m ml.vision.evaluate             # ml/results/face_eval.md, face/*.png, face_thresholds.json
ml/.venv/Scripts/python -m pytest ml/vision               # parity tests (skip without cv2/onnxruntime)
```

| Module | What |
|---|---|
| `detect.py` | YuNet: letterbox, blob, hand-written decode + NMS (and `cv2.FaceDetectorYN` for comparison) |
| `align.py` | OpenCV's similarity transform (Umeyama) to the 112x112 ArcFace template; `warpAffine` |
| `embed.py` | SFace fp32 (shipped) / int8 and InsightFace MBF through onnxruntime, each with its own preprocessing |
| `quality.py` | Face size, sharpness, brightness, yaw / pitch, and the refusal order |
| `pipeline.py` | Image -> chosen face -> crop -> quality |
| `openset.py` | Families, the T / m / 3-of-4 rule, open-set metrics |
| `lfw.py`, `download.py` | LFW (via scikit-learn's figshare mirror, `data_home` inside the repo) and weights |
| `augment.py`, `batch.py`, `stages.py` | Synthetic conditions, parallel cached passes |
| `evaluate.py`, `report.py` | Metrics, report and charts |
| `fixtures.py` | The browser's test fixture (`reference.json`, `parity/*.u8`) |

Downloaded data and weights live only in `ml/vision/data/`, `ml/vision/weights/` and `ml/vision/cache/`, all
gitignored.

---

## Spec for the TypeScript port (onnxruntime-web, no OpenCV)

Every statement below was checked twice: by reading OpenCV's source
(`modules/objdetect/src/face_detect.cpp`, `face_recognize.cpp`, `include/opencv2/objdetect/face.hpp`,
`modules/dnn/src/nms.inl.hpp` and `nms.cpp`, branches 4.x and 5.x, fetched 2 December 2026; the two branches
are the same for everything here) and by experiment (`test_vision.py`): raw onnxruntime + our decode matches
`cv2.FaceDetectorYN` to **3e-5 px** on all fixture faces, and raw onnxruntime SFace on our own aligned crop
matches `cv2.FaceRecognizerSF.feature` with **cosine >= 0.9998** (1.0000 when the crop is identical).

### 1. YuNet 2023mar (`face_detection_yunet_2023mar.onnx`)

**Input:** name `input`, float32, shape **`[1, 3, 640, 640]` (fixed)**.

- onnxruntime refuses any other size ("Got invalid dimensions for input ... Expected: 640"). OpenCV accepts
  any size only because it reshapes the network itself (`setInputShape`). So in the browser, **always feed
  640x640**.
- Layout NCHW, channel order **B, G, R** (OpenCV's `blobFromImage(img)` with its defaults: scale 1, no mean,
  `swapRB=false`, no crop). Values are the raw pixel values **0..255 as float32**; no normalisation.
- Canvas `getImageData` gives RGBA, so plane 0 = B, plane 1 = G, plane 2 = R; drop alpha.

**How OpenCV prepares it:** `copyMakeBorder(img, 0, padH - h, 0, padW - w, BORDER_CONSTANT, 0)` with
`padW = ceil(w / 32) * 32`, `padH = ceil(h / 32) * 32`: zeros at the **bottom and right only**, never centred.

**Our browser convention (what `reference.json` uses):**
1. `scale = min(1, 640 / max(w, h))`: big photos and camera frames are scaled down so the long side is 640;
   smaller images are never scaled up. (Python uses `cv2.INTER_AREA`; canvas `drawImage` with
   `imageSmoothingQuality = "high"` is close but not bit-identical, so compare with tolerances.)
2. Draw the scaled image at **(0, 0)** of a black 640x640 canvas (zeros to the right and below), exactly
   OpenCV's padding.
3. Run, decode, NMS in canvas pixels, then divide every coordinate by `scale`.

This is bit-for-bit what `cv2.FaceDetectorYN` does with `setInputSize((640, 640))` on that canvas. Running
OpenCV at the photo's own size (e.g. 512x640, padded to 512x640) gives the same faces on the fixtures to
0.01 px. Compute is fixed at 640x640 whatever the frame size, so there is no speed gain from a 320 px frame;
it would only lose small faces. (A dynamic-shape copy of the model would allow smaller inputs; we did not make
one, because the shipped file must stay unmodified.)

**Outputs** (all float32; the names are fixed and OpenCV asks for them in this order):

| Stride s | Grid (640 input) | cls_s | obj_s | bbox_s | kps_s |
|---|---|---|---|---|---|
| 8 | 80x80 = 6400 | `[1, 6400, 1]` | `[1, 6400, 1]` | `[1, 6400, 4]` | `[1, 6400, 10]` |
| 16 | 40x40 = 1600 | `[1, 1600, 1]` | `[1, 1600, 1]` | `[1, 1600, 4]` | `[1, 1600, 10]` |
| 32 | 20x20 = 400 | `[1, 400, 1]` | `[1, 400, 1]` | `[1, 400, 4]` | `[1, 400, 10]` |

`cls` and `obj` are already probabilities (sigmoid inside the model; observed range 0..1). There are **no
prior boxes or anchor sizes**: one anchor-free point per grid cell, row-major: `idx = row * cols + col`, with
`cols = padW / s` (= 640 / s here).

**Decode (exactly `postProcess`):** for each stride s in (8, 16, 32), each `idx`:

```
cls   = clamp(cls_s[idx], 0, 1);  obj = clamp(obj_s[idx], 0, 1)
score = sqrt(cls * obj)                    // geometric mean, not the product
if (score < scoreThreshold) skip           // note: "<", so score == threshold is kept here
c = idx % cols; r = floor(idx / cols)
cx = (c + bbox[idx*4+0]) * s;   cy = (r + bbox[idx*4+1]) * s
w  = exp(bbox[idx*4+2]) * s;    h  = exp(bbox[idx*4+3]) * s
x  = cx - w/2;                  y  = cy - h/2
for n in 0..4:  lx_n = (kps[idx*10+2n] + c) * s;  ly_n = (kps[idx*10+2n+1] + r) * s
row = [x, y, w, h, lx0, ly0, ..., lx4, ly4, score]   // OpenCV's 15-value face row
```

Landmark order: **right eye, left eye, nose tip, right mouth corner, left mouth corner** (the subject's right,
i.e. the eye on the left of the image comes first).

**NMS (`cv::dnn::NMSBoxes`), only when there are 2 or more candidates** (a single candidate is returned as is):

- Boxes become integer rects with C++ truncation toward zero: `Rect2i(int(x), int(y), int(w), int(h))`.
- Keep candidates with `score > scoreThreshold` (strictly greater here), stable-sorted by score descending,
  then the first `topK`.
- Greedy: a candidate is kept if its IoU with **every** already-kept box is `<= nmsThreshold`.
  IoU = `inter / (areaA + areaB - inter)` with `area = w * h` (no +1) and `inter` = the area of the integer
  rect intersection (0 if empty). `eta = 1`, so the threshold never adapts.
- The kept rows keep their float values (only the overlap test uses ints).

**Thresholds:** OpenCV's defaults are `score_threshold = 0.9`, `nms_threshold = 0.3`, `top_k = 5000`. We use
**score 0.6, NMS 0.3, top_k 5000** (0.9 misses small and turned faces; the camera then still needs exactly one
face plus the quality checks before matching).

### 2. Alignment (`FaceRecognizerSF::alignCrop`)

- Destination: 112x112, reference points (ArcFace / InsightFace template):
  `(38.2946, 51.6963) (73.5318, 51.5014) (56.0252, 71.7366) (41.5493, 92.3655) (70.7299, 92.2041)`,
  in the same order as YuNet's landmarks. OpenCV hard-codes their mean as `(56.0262, 71.9008)`.
- Transform: a **similarity** (rotation + one scale + translation; no shear, no reflection), estimated with
  OpenCV's **own closed-form Umeyama least squares** (`getSimilarityTransformMatrix`), **not**
  `estimateAffinePartial2D` (which uses RANSAC/LMeds). Equivalent to scikit-image's
  `SimilarityTransform.estimate`, which InsightFace uses.

```
src_mean = mean of the 5 source points           dst_mean = (56.0262, 71.9008)
S = src - src_mean;  D = dst - dst_mean           (5x2 each)
A = D^T S / 5                                     (2x2: A00 = sum(Dx*Sx)/5, A01 = sum(Dx*Sy)/5,
                                                          A10 = sum(Dy*Sx)/5, A11 = sum(Dy*Sy)/5)
d = [1, 1]; if det(A) < 0: d[1] = -1
U, sigma, Vt = svd(A)
R = U diag(d) Vt          (rank-deficient case: R = U Vt if det(U) det(Vt) > 0, else U diag(1, -1) Vt)
scale = (sigma0 d0 + sigma1 d1) / (var(Sx) + var(Sy))     // population variances (divide by 5)
t = dst_mean - scale * R src_mean
M = [[scale R00, scale R01, t0], [scale R10, scale R11, t1]]   // maps image (x, y) -> crop (u, v)
```

For a 2x2 matrix the SVD can be done in closed form, or skip it: for a similarity the same result is
`a = (A00 + A11), b = (A10 - A01)` normalised, i.e. `R = [[cos, -sin], [sin, cos]]` with
`theta = atan2(A10 - A01, A00 + A11)` and `scale = sqrt((A00 + A11)^2 + (A10 - A01)^2) / (var(Sx) + var(Sy))`
when `det(A) > 0` (always the case for a real, non-mirrored face). Checked on 1,000 random rotated, scaled,
shifted and noisy point sets: it matches our port of OpenCV's SVD version to 0.004 (OpenCV keeps the means in
float32), far below a pixel. `reference.json` gives `align_matrix` per
image to check against.

- Warp: `warpAffine(src, M, (112, 112), INTER_LINEAR)`, constant border 0 (black). In a canvas:
  `ctx.setTransform(M00, M10, M01, M11, M02, M12)` then `drawImage(source, 0, 0)` on a 112x112 canvas
  (note the canvas argument order a, b, c, d, e, f = M00, M10, M01, M11, M02, M12). Canvas bilinear
  filtering differs slightly from OpenCV's fixed-point bilinear; expect a few grey levels of difference and an
  embedding cosine around 0.99+, not 1.0.

### 3. SFace 2021dec (`face_recognition_sface_2021dec.onnx`, fp32, shipped since face-fp32; the int8 file has the same interface)

- **Input:** name `data`, float32 `[1, 3, 112, 112]` (batch fixed at 1). Layout NCHW, channel order
  **R, G, B** (`blobFromImage(aligned, 1.0, Size(112,112), Scalar(0,0,0), swapRB=true, crop=false)`), raw
  values **0..255**, no mean, no scaling: normalisation is inside the network.
- **Output:** name `fc1`, float32 `[1, 128]`: a **128-d** embedding, **not normalised** (norm about 11-12).
- **Matching:** `FaceRecognizerSF::match` L2-normalises both vectors, then cosine = dot product (FR_COSINE).
  Store and compare normalised vectors. OpenCV's sample uses cosine >= 0.363 for "same person"; we do not
  (see `ml/results/face_eval.md`).
- **Speed (measured here, single thread, Ryzen 5 5500U):** int8 about 0.6 s per crop in onnxruntime (QLinearConv),
  0.15 s in OpenCV; fp32 about 0.07 s in onnxruntime. In onnxruntime-web int8 was about 5x slower than fp32
  (`ml/results/face_speed.md`), so fp32 is shipped.

### 4. InsightFace MBF (research comparison only, never shipped)

`w600k_mbf.onnx` from buffalo_s: input `input.1` `[N, 3, 112, 112]`, RGB, `(x - 127.5) / 127.5`;
output 512-d, L2-normalised before the cosine. Same aligned crop. Licence: non-commercial research only.

### 5. Quality checks (`quality.py`) and decision rule

Thresholds: `ml/results/face_thresholds.json`. Definitions to port exactly:

- eye distance = distance between YuNet's two eye points, in **original-image** pixels;
- grey = `round(0.299 R + 0.587 G + 0.114 B)` of the aligned 112x112 crop;
- sharpness = variance (population) of the 3x3 Laplacian `[[0,1,0],[1,-4,1],[0,1,0]]` of grey, over rows and
  columns 16..95 (the central 80x80; every needed neighbour is inside the crop);
- brightness = mean grey over the same 80x80;
- rotate the 5 points so the eyes are level (around the right eye); yaw = (nose_x - eye_mid_x) / eye
  distance; pitch = (nose_y - eye_mid_y) / (mouth_mid_y - eye_mid_y);
- refusal order: too small, too dark, too bright, blurry, turned away.

Match: person score = max cosine over the person's enrolled (normalised) embeddings; name the best person only
if `score >= T` and `score - second_best_person_score >= m`, and the same person wins in 3 of the last 4 good
frames.

### 6. Fixture for the browser tests

`frontend/src/vision/fixtures/reference.json` (`python -m ml.vision.fixtures`): per image the size, every
detection at score >= 0.6 (image coordinates), the alignment matrix and the SFace fp32 embedding of the largest
face (raw and normalised), and all pairwise cosines. Its `parity` section, for `sunita-williams-1.jpg`, gives the
exact YuNet input (`parity/yunet-input.u8`, CHW BGR uint8, 640x640), the detections in input coordinates, the
exact SFace input (`parity/sface-input.u8`, CHW RGB uint8, 112x112), the 2x3 matrix and the raw SFace output.
Feeding those tensors to onnxruntime-web must reproduce the outputs to float precision.
