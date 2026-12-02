# Family face recognition for "Who is this?": design (Step 1)

Branch `face-recognition`. Status: **approved and built (Step 2)**; see "Built" at the end for what changed from this design. CSE471 computer-vision module.

Goal: the elder points the phone camera at a family member and hears "This is Rahul, your grandson."
It is built only from the family photos caregivers already upload, and **it never says a wrong name**.

Licences, sizes and published accuracies below were checked at their sources on 2 December 2026
(official LICENSE files, model cards and the npm registry). Anything not verified is marked
**not verified**. Speeds are **estimates** until measured (section 6.5).

---

## 1. Pipeline

```
camera frame ──► face detection ──► 5-point alignment ──► embedding ──► open-set match ──► spoken result
 (in memory)       YuNet (MIT)        similarity warp        SFace          cosine vs the       "This is Rahul,
                   320×320            to 112×112             (Apache-2.0)   family's enrolled   your grandson."
                   faces + 5 points   (ArcFace template)     L2-normalised  embeddings +        or "I'm not sure
                                                                            "unknown" threshold who this is…"
```

1. **Detection:** YuNet gives a box and 5 landmarks (eyes, nose tip, mouth corners) per face.
   - It runs about 5 times a second on a downscaled frame (320 px on the long side).
   - It needs **exactly one face** of good quality (section 4); otherwise the screen says why.
2. **Alignment:** a similarity transform maps the 5 points onto the standard 112×112
   ArcFace/SFace reference points. This is the same crop OpenCV's `FaceRecognizerSF.alignCrop`
   makes, done on a canvas.
3. **Embedding:** SFace, a MobileFaceNet backbone trained with the SFace loss, run on the
   112×112 crop. The output is L2-normalised. Its length (128-d in OpenCV's sample) is
   **not verified** and gets checked when the model is loaded.
4. **Match:** cosine similarity against every enrolled embedding of this elder's family.
   - A person's score is the best similarity over their enrolled photos.
   - The answer is a name only when all of these hold (section 4):
     - the best score ≥ the threshold `T`;
     - it beats the second-best person by a margin `m`;
     - the same person wins in 3 of the last 4 good frames.
   - Otherwise the answer is "not sure".
5. **Result:** a result card with read-aloud, reusing the existing `copy.whoIsThis.thisIs(name, relation)`.
   It therefore already says "This is Ravi, your grandson", "ये Ravi हैं, आपके नाती।" and
   "یہ Ravi ہیں، آپ کے نواسے۔" correctly.

**Why YuNet + SFace:**
- Both are permissively licensed, including the **weights**.
- They are designed to work together: OpenCV's face-recognition sample is exactly YuNet → `alignCrop` → SFace.
- Both are ONNX, so **one runtime** (onnxruntime-web) runs everything.
- MediaPipe's detector would add a second wasm runtime.

## 2. Where it runs: in the browser

It runs on the elder's phone for recognition, and in the caregiver's browser for enrolment.
- The free Voroa backend can't run models.
- Running on the device is better for privacy: camera frames never leave the phone.

### 2.1 Candidate models (licences verified)

**Detection**

| Model | Weights licence | File | Input | Published accuracy | Speed on a cheap Android phone (estimate) |
|---|---|---|---|---|---|
| **YuNet** (OpenCV Zoo) **← chosen** | **MIT** (LICENSE in the model folder) | 0.23 MB fp32 (0.10 MB int8) | 320×320 | WIDER Face val AP 0.884 / 0.866 / 0.750 (easy / medium / hard) | ~15–40 ms per frame, single-thread wasm |
| MediaPipe BlazeFace short-range | **Apache-2.0** (model card) | 0.23 MB | 128×128 | not stated | ~10–30 ms, but needs `@mediapipe/tasks-vision` (Apache-2.0, ~31 MB unpacked, a second runtime) |
| MediaPipe Face Landmarker | Apache-2.0 | 3.76 MB | 256×256, 478 points | not stated | slower; not needed for 5-point alignment |

**Embedding**

| Model | Weights licence | File | Input / embedding | LFW (published) | Speed on a cheap Android phone (estimate) | For the app? |
|---|---|---|---|---|---|---|
| **SFace int8** (OpenCV Zoo) **← chosen** | **Apache-2.0** | **9.9 MB** | 112×112 / not verified (128?) | 99.32% | ~60–200 ms per crop | **Yes** |
| SFace fp32 | Apache-2.0 | 38.7 MB | 112×112 | 99.40% | ~80–250 ms | Fallback if int8 ops are slow or unsupported in the wasm build |
| dlib ResNet v1 (in face-api.js / `@vladmandic/face-api`, MIT) | Author: public domain; dlib-models repo CC0-1.0 | 6.44 MB (quantised) | 150×150 / 128-d | 99.38% | ~150–400 ms | Possible, but the face-api repo is **archived**; evaluation only |
| InsightFace buffalo_s / MBF / antelopev2 | **Non-commercial research only** | 16–407 MB packs | not verified | 99.70–99.83% | – | **No**; research comparison only |
| EdgeFace XS / XXS (Idiap) | **CC BY-NC-SA 4.0** (checkpoints; code BSD-3) | 1.7–7.2 MB | not verified | 99.57–99.78% | – | **No**; research comparison only |
| FaceNet (davidsandberg / facenet-pytorch, VGGFace2) | Code MIT; **no licence stated for the weights**; trained on VGGFace2 / CASIA-WebFace | ~94–111 MB | 160×160 / 512-d | 99.65% | too big for a phone | **No**; research comparison only |

**Runtime:** `onnxruntime-web` (MIT).
- The SIMD wasm file is 14.8 MB; the WebGPU build is larger and not needed.
- Threads need cross-origin isolation (COOP/COEP headers). Without them it runs single-threaded,
  which the estimates above assume.

**Download for the elder, the first time "Use camera" is opened:** about 25 MB in total
(runtime 14.8 + SFace int8 9.9 + YuNet 0.23). After that it is cached (section 7).

**Is SFace good enough?** Yes. 99.3% LFW is in the same range as the research-only models (99.6–99.8%).
For a small closed family gallery, a strict threshold plus multi-frame agreement matters more than the last 0.4%.
- **Residual risk:** the training data of the zoo's SFace file is **not stated**. The upstream paper
  trained on CASIA-WebFace / VGGFace2 / MS-Celeb-1M, which are web-scraped celebrity sets.
- The same applies to dlib.
- We say this plainly in the report. The weights' own licence (Apache-2.0) allows our use.

## 3. Enrolment: in the caregiver's browser

- **When it runs:** when the caregiver turns on Face recognition for an elder, and again whenever a
  family photo is added afterwards.
- **Where:** the caregiver's browser loads the same two models and computes embeddings from the
  existing family photos.
  - It fetches them through the authenticated photo route it already uses to show them.
  - **No photo is sent anywhere new.**
- **Which photos count:** a photo is used only when YuNet finds **exactly one face**, and that face:
  - is at least 80 px between the eyes' outer points or about 25% of the photo width (thresholds tuned in the evaluation);
  - is sharp (variance of the Laplacian above a threshold);
  - is reasonably lit (mean brightness in a set range);
  - looks roughly at the camera (eye–nose geometry within a set yaw).
- **When a photo isn't usable**, the family page shows a quiet note on it:
  - "Group photo: not used for the camera"
  - "No clear face found"
  - "A bit blurry: not used for the camera"
  - The photo still appears in "Who is this?" as now.
- **Enough photos:** the page says how many usable photos each person has. It suggests 3 or more
  clear photos per person: "Add 2 more clear photos of Rahul's face for the camera".
- **Storage:** a new table `face_embeddings`:
  - `id`, `patient_id`, `member_id`, `photo` (file name), `vector` (float32 bytes),
    `model` (e.g. `"sface-int8-2021dec+yunet-2023mar"`), `quality` (JSON), `created_at`.
  - Vectors are stored, never crops.
  - A model change makes old vectors unusable: the elder's phone ignores rows from another model,
    and the caregiver page offers "Update face data" (it re-enrols from the photos).
- **Checks on the server:** the server can't recompute embeddings, so it checks shape, finite values,
  unit length, the model string, and that the photo and member belong to that elder.
  Only linked caregivers can write.
- **Elder's phone:** downloads only `{member_id, name, relation, vectors}` for its own elder
  (`GET /me/faces`), no photos. It keeps them in memory, plus the browser cache for offline use.

## 4. Safety: never say a wrong name

Open-set recognition tuned for a **very low false-accept rate**, at the cost of saying "not sure" more often.

- **Threshold `T`:** chosen in the evaluation (section 6.2) at **false-accept rate ≤ 0.1%**.
  - It covers both cases: an unknown face accepted as family, and a family member given the wrong name.
  - Expect it to be stricter than OpenCV's sample value (cosine 0.363), which was set for verification, not for "never wrong".
- **Margin `m`:** the best person must beat the second-best person by a margin, so look-alike
  relatives (siblings, parent and child) give "not sure" instead of a guess.
- **Agreement:** the same person in **3 of the last 4 good frames**, about one second.
- **Only one face at a time:** with 2 or more faces: "Please show one face at a time."
- **Good-frame checks before matching**, each with a gentle message in en/hi/ur:
  - "Move a little closer" (face too small);
  - "A little more light, please" (dark);
  - "Hold still for a moment" (blur);
  - "Look at the camera" (turned away).
- **Below the threshold:** "I'm not sure who this is. Try again, a little closer."
  - No name and no "maybe it's…".
  - After 3 unsure tries: "You can also look at the family photos" (Back to the photo grid).
- **Never in the elder's hearing:** no percentages or scores, and no "unknown person" alarm.
- **Placing:** it is a helper next to the photo grid, which keeps working without the camera.
  It is not a security or identity check.

## 5. Privacy: India's DPDP Act 2023

Face embeddings are biometric data. The DPDP Act requires consent for all personal data, and the
earlier SPDI Rules (2011) list biometric data as sensitive. We treat it as sensitive.

- **New separate opt-in** per elder, "Face recognition" (`ConsentKind.face`, versioned like the others):
  - off by default;
  - only possible while the photos opt-in is on;
  - shown in the elder's privacy section.
- **Turning it on, the caregiver confirms:**
  - "The family members whose photos are used know and agreed."
  - "For anyone under 18, a parent or guardian agreed." Grandchildren are often minors, and the
    DPDP Act needs verifiable parental consent for children's data.
- **Deletion:**
  - deleting a photo deletes its embedding;
  - deleting a person deletes theirs;
  - withdrawing face recognition (or photos) deletes **all** of the elder's embeddings straight away;
  - deleting the account deletes everything.
  - Each is logged on the timeline like the other consents.
- **Export:** "Export my data" includes `face-embeddings.json` (member, photo, model, vector) and says what it is.
- **Camera frames:**
  - processed in memory only;
  - **never stored, uploaded or logged**;
  - the stream stops when the screen is left or the app goes to the background.
- **What leaves the phone:** at most an anonymous usage count (e.g. "camera used, result: named / not sure"),
  only if the user agrees in Step 2; no images or vectors.
- **Privacy policy draft (`pages/landing/Legal.tsx`) gets:** what face data is, where it's computed,
  that frames never leave the phone, retention and deletion, and the minors' rule.

## 6. Evaluation plan (the CV result for the report)

Code in `ml/vision/`, run from `ml/.venv` (PyTorch is already approved there). Results in
`ml/results/face_eval.md` plus charts. Every dataset is for evaluation only and never shipped.

### 6.1 Face verification on LFW
- **Data:** LFW through scikit-learn's checksum-pinned figshare mirror (`fetch_lfw_pairs`).
  - The original UMass site did not resolve on 2 December 2026, and its licence page is gone;
    we cite the dataset paper and use it for research evaluation only.
- **Protocol:** the standard 6,000 pairs in 10 folds.
  - All models see the same detection and alignment (YuNet + 5-point warp).
  - The few images YuNet misses are reported separately, not silently dropped.
- **Models:**
  - **SFace int8** (the one we ship);
  - **SFace fp32**;
  - one or two research-licence references, clearly labelled not shippable: EdgeFace-XS (CC BY-NC-SA)
    and/or FaceNet (VGGFace2, facenet-pytorch).
- **Metrics:** accuracy (10-fold), ROC and AUC, TAR @ FAR = 1% and 0.1%.
  - With 3,000 impostor pairs, FAR 0.1% is only 3 pairs, so we also report it on about 1M impostor
    pairs drawn from all of LFW.

### 6.2 Few-shot open-set identification (our real use)
- **Families:** random "families" of 8 people from LFW identities with ≥ 10 images, enrolled with
  **k = 1, 3, 5** photos each.
- **Probes:**
  - the remaining images of family members (known);
  - images of about 1,000 other people (unknown visitors).
- **Repeats:** 50 random families. The threshold is chosen on validation families and reported on held-out ones.
- **Metrics:**
  - correct-name rate;
  - "not sure" rate;
  - **false-accept rate** (unknown named, or a family member given the wrong name);
  - DIR @ FAR curves.
- **Threshold and margin:** the chosen `T` and `m` for FAR ≤ 0.1%, and what that costs in "not sure".
- **Frames:** a simulation of the 3-of-4-frames rule using augmented copies of each probe.

### 6.3 Robustness (synthetic, on 6.1 and 6.2)
- **Low light:** gamma 2–3, brightness × 0.3, sensor noise.
- **Blur:** Gaussian σ 1–3, motion blur 5–15 px.
- **Partial face:** lower-half occlusion like a dupatta or hand, random patches.
- **Small faces:** downscaled to 40–60 px.
- **JPEG quality:** 30.

Reported as accuracy and FAR per condition, plus how often the good-frame checks would have refused
the frame. Refusing is the intended, safe outcome.

### 6.4 Fairness
- **The one verified option:** the RFW Indian subset (about 3,000 identities, 6,000 pairs).
  - **Non-commercial research only.**
  - It needs a request emailed **from an official university account** with the required declaration
    (whdeng.cn/RFW). Jan or Satyam would send it.
  - With access, we report SFace's accuracy and TAR @ FAR on the Indian subset next to LFW.
- **Without access:** it is stated as a limitation.
  - InsightFace's published South Asian (MR-ALL) numbers show sizeable gaps for small models
    (buffalo_s 73.39 vs 99.70 on LFW), so this is a real risk.
  - The strict threshold turns any gap into more "not sure", not into wrong names. We check that
    claim on whatever data we have.
- **Ruled out:**
  - IMFDB: terms not verified, the site didn't resolve.
  - FairFace: CC BY 4.0, but it has no identity labels.

### 6.5 Speed on phones
A small benchmark page in the app (development only) times detection, alignment, embedding and
total, per frame, using onnxruntime-web:
- on this PC;
- on Chrome's CPU throttling (6×);
- on a real low-cost Android phone, if one is available.

The estimates in section 2.1 get replaced with measured numbers.

## 7. UI (section 4 rules)

**"Who is this?" screen**
- The People / Memories switch stays at the top (navigation), and the photo tiles stay (game pieces).
- One new big button above the tiles: **"Use camera"** (camera icon + words, 64 px).
  - Shown only when Face recognition is on and at least one person has a usable face.
  - The main buttons stay within 3.

**Camera screen**
- **Before the camera starts:** one line explains why the camera is needed, then the browser asks for permission.
- **Live view:** camera view (front or back, with a "Turn camera around" toggle as the second button)
  and a face-shaped oval guide.
- **Status line:** one line below the view, 20 px or more, giving the guidance from section 4.
- **Result card:** name and relation in big text, spoken aloud in English, Hindi or Urdu (even when
  Read aloud is off, as for photos).
- **Actions:** "Again" (the main action) and Back (to the photos), plus the usual Home in the top bar.
- **Timers:** nothing ends by itself; the camera stops when the screen is left.
- **First time:**
  - "Getting the camera helper ready… 40%", a calm progress bar with no countdown.
  - The model files are fetched once and kept in the browser's Cache Storage, so later visits start
    straight away and work offline.
  - On a slow connection: "This takes a minute the first time."
- **When the camera can't be used** (no camera, permission refused, or an old browser):
  "The camera can't be used on this phone. You can still look at the family photos", with Back.

**Caregiver side**
- **Privacy section:** the new opt-in, with the confirmations from section 5.
- **Family page:**
  - per-photo notes ("Used for the camera" / "Group photo: not used");
  - "N clear photos for the camera" per person;
  - enrolment progress.

## 8. New dependencies (for your approval)

| Where | Package | Licence | Size | Why |
|---|---|---|---|---|
| frontend | `onnxruntime-web` (current 1.31.1) | MIT | npm unpacked ~151 MB (all builds); we serve only the SIMD wasm, **14.8 MB**, plus small JS | runs YuNet and SFace in the browser |
| frontend static files | YuNet `face_detection_yunet_2023mar.onnx` | MIT | 0.23 MB | detection + 5 points |
| frontend static files | SFace `face_recognition_sface_2021dec_int8.onnx` | Apache-2.0 | 9.9 MB | embedding |
| ml/.venv | `onnxruntime` | MIT | ~15 MB wheel | runs the same ONNX models in Python |
| ml/.venv | `opencv-python` | Apache-2.0 | ~40 MB wheel | YuNet reference, alignment, augmentations |
| ml/.venv | `scikit-learn` | BSD-3 | ~10 MB wheel (may already be present) | LFW download, ROC / AUC |
| ml/.venv (research comparison only) | `facenet-pytorch` and/or EdgeFace code | MIT / BSD-3 code; **non-commercial or unclear weights** | ~100 MB / ~7 MB weights | reference numbers only, never shipped |

Notes:
- The model files are committed under `frontend/public/models/` with their LICENSE / NOTICE files
  (Apache-2.0 needs the notice), about 10 MB. Or they are downloaded by a script at build time;
  this is your call (they are not "model weights we trained", which section 10 forbids committing).
- Nothing new goes into the backend: it only stores and serves vectors.

## 9. What Step 2 changes

- **Backend:**
  - `ConsentKind.face`;
  - the `face_embeddings` table (migration 0018);
  - `GET/PUT/DELETE /patients/{id}/faces` (caregiver) and `GET /me/faces` (elder);
  - deletion hooks on photo, person, consent and account;
  - export;
  - timeline events.
- **Frontend:**
  - `src/vision/` (model loading with caching, detector, aligner, embedder, matcher);
  - enrolment on the family page;
  - "Use camera" and the camera screen;
  - en/hi/ur words and the review file.
- **ML:** `ml/vision/` (datasets, alignment, models, the evaluations in 6.1–6.4), `ml/results/face_eval.md` and charts.
- **Docs:** CLAUDE.md sections 1, 5, 7 and 8, the README, the privacy policy draft, and phone-size screenshots.

## 10. Decisions for you

1. **Models:** YuNet + SFace int8 through onnxruntime-web, or MediaPipe BlazeFace + SFace (two runtimes)?
   Recommendation: **YuNet + SFace**.
2. **Approval** of the dependencies in section 8, and whether the ~10 MB model files are committed
   or fetched by a script.
3. **Fairness data:** will one of you request RFW access from a university email?
   Without it, the South Asian check is a stated limitation.
4. **Research-only references:** OK to evaluate EdgeFace / FaceNet in `ml/` only, clearly labelled
   as never shipped?
5. **Minors' consent:** OK to add the "parent or guardian agreed for anyone under 18" confirmation?

---

## Built (Step 2): what changed from the design

Approved answers:
1. YuNet + SFace through onnxruntime-web only.
2. The dependencies were approved, and the two shipped model files are committed with their licences and a
   SHA-256 test.
3. RFW was requested by Jan; until it arrives, the fairness check is a limitation.
4. Non-commercial models stay in `ml/` only.
5. The minors' confirmation was added.

Changes from the design:
- **YuNet's input is fixed at 640×640** (onnxruntime refuses other sizes), not "320 px on the long side". The
  picture is scaled to at most 640 and drawn at the top left of a black 640×640 frame, as OpenCV does. Detection
  therefore costs the same for any camera size.
- **Thresholds** from the evaluation: T = 0.495, m = 0.18, 3 of the last 4 good frames.
  - Frame checks: eye distance ≥ 18 px, sharpness ≥ 29, brightness 13–215, |yaw| ≤ 0.29, pitch 0.51–0.64.
  - Enrolment checks: ≥ 40 px, ≥ 37, 41–215, ≤ 0.29, 0.52–0.64.
  - The pose limits come from mostly frontal LFW faces; re-check them with real camera frames in the pilot.
- **Speed** (`ml/results/face_speed.md`): SFace int8 is about 5× slower than fp32 in onnxruntime-web. On the 6×
  throttled phone profile, one frame took about 8.6 s (int8) vs 2.3 s (fp32); measured again on an idle laptop,
  3.6 s vs 1.0 s (about 11 s vs 3 s to a name).
- **fp32 shipped (decided after Step 2, branch `face-fp32`).** The 38.7 MB fp32 file replaces int8 in
  `frontend/public/models/vision/` (hash = OpenCV Zoo's Git LFS hash, checked by a test); int8 is now a comparison
  in `ml/vision/weights/`. The evaluation was re-run with fp32 as the shipped model: T = 0.490, m = 0.16; frame
  sharpness ≥ 37 (was 29); family photos brightness 13–215 and pitch 0.51–0.64 (were 41 and 0.52); 98.8% named
  correctly with 3 photos, no member given a wrong name, 0.007% of outsiders named. Face data made with int8 is
  never compared: "Use camera" needs current face data, and the family page asks for one "Update face data".
- **Look-alike relatives** (brothers in LFW) cause most of the remaining false accepts when only one of them is
  enrolled. The caregiver page encourages enrolling everyone who visits often, so look-alikes compete with each
  other and the margin gives "not sure".

