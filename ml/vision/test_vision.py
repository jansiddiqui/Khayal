"""Fast tests for the face pipeline reference (ml/vision). The parity tests need opencv-python and onnxruntime
(ml/.venv, ml/requirements-vision.txt) and skip without them, e.g. under the backend venv."""

from __future__ import annotations

import json
import math

import numpy as np
import pytest

from ml.vision import align, detect, openset, paths, quality

FIXTURES = sorted(paths.FIXTURES_DIR.glob("*.jpg"))
REFERENCE = paths.FIXTURES_DIR / "reference.json"


# --- pure numpy (run everywhere) ---------------------------------------------------------------


def test_similarity_maps_template_onto_itself() -> None:
    m = align.similarity_matrix(align.REFERENCE_112)
    assert np.allclose(m[:, :2], np.eye(2), atol=1e-3)
    assert np.allclose(align.apply(m, align.REFERENCE_112), align.REFERENCE_112, atol=0.02)


def test_similarity_undoes_rotation_scale_and_shift() -> None:
    a, s = math.radians(17), 2.3
    rot = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
    pts = (align.REFERENCE_112 @ rot.T) * s + np.array([140.0, 90.0])
    m = align.similarity_matrix(pts)
    assert np.allclose(align.apply(m, pts), align.REFERENCE_112, atol=0.02)
    # a similarity: equal scale on both axes, no shear
    assert math.isclose(np.linalg.norm(m[:, 0]), np.linalg.norm(m[:, 1]), rel_tol=1e-6)
    assert abs(float(m[:, 0] @ m[:, 1])) < 1e-9


def test_decode_matches_the_formulas() -> None:
    outs = {}
    for s in detect.STRIDES:
        n = (64 // s) ** 2
        outs[f"cls_{s}"] = np.zeros((1, n, 1), np.float32)
        outs[f"obj_{s}"] = np.zeros((1, n, 1), np.float32)
        outs[f"bbox_{s}"] = np.zeros((1, n, 4), np.float32)
        outs[f"kps_{s}"] = np.zeros((1, n, 10), np.float32)
    # one anchor at stride 16, row 1, col 2 (64 px wide input: 4 columns)
    idx = 1 * 4 + 2
    outs["cls_16"][0, idx, 0], outs["obj_16"][0, idx, 0] = 0.81, 1.2  # obj is clamped to 1
    outs["bbox_16"][0, idx] = [0.5, 0.25, math.log(2), 0.0]
    outs["kps_16"][0, idx] = [0.1, 0.2, 0, 0, 0, 0, 0, 0, 0, 0]
    rows = detect.decode(outs, 64, 64, 0.6)
    assert rows.shape == (1, 15)
    cx, cy, w, h = (2 + 0.5) * 16, (1 + 0.25) * 16, 2 * 16, 16
    assert np.allclose(rows[0, :4], [cx - w / 2, cy - h / 2, w, h])
    assert np.allclose(rows[0, 4:6], [(0.1 + 2) * 16, (0.2 + 1) * 16])
    assert math.isclose(rows[0, 14], 0.9, rel_tol=1e-6)  # sqrt(0.81 * 1)


def test_nms_uses_truncated_int_boxes_and_keeps_the_best() -> None:
    a = np.zeros(15, np.float32)
    a[:4], a[14] = [10.9, 10.9, 50.9, 50.9], 0.95
    b = a.copy()
    b[:4], b[14] = [12, 12, 50, 50], 0.9
    c = a.copy()
    c[:4], c[14] = [200, 200, 40, 40], 0.8
    kept = detect.nms(np.stack([b, a, c]), 0.6, 0.3, 5000)
    assert [r[14] for r in kept] == pytest.approx([0.95, 0.8])
    assert detect._iou_int((10, 10, 50, 50), (12, 12, 50, 50)) == pytest.approx(48 * 48 / (2 * 2500 - 48 * 48))


def test_pose_is_zero_yaw_for_the_template() -> None:
    yaw, pitch = quality.pose(align.REFERENCE_112)
    assert abs(yaw) < 0.02 and 0.4 < pitch < 0.6


def test_open_set_rule_needs_threshold_margin_and_agreement() -> None:
    sc = openset.Scored(
        s1=np.array([0.7, 0.7, 0.4, 0.7]),
        s2=np.array([0.2, 0.68, 0.1, 0.1]),
        best=np.array([0, 1, 2, 3]),
        truth=np.array([0, 1, 2, -1]),
        valid=np.array([True, True, True, True]),
    )
    r = openset.rates(sc, t=0.5, m=0.05)
    assert r.correct == pytest.approx(1 / 3)  # probe 1 fails the margin, probe 2 the threshold
    assert r.unknown_named == 1.0 and r.wrong_name == 0.0
    named, person = openset.multi_frame(np.array([[1, 1, 1, 0], [1, 1, 0, 0]], bool), np.array([[2, 2, 2, 5], [3, 3, 3, 3]]))
    assert named.tolist() == [True, False] and person[0] == 2


# --- parity with OpenCV (need cv2 + onnxruntime) ------------------------------------------------


@pytest.fixture(scope="module")
def cv2():  # type: ignore[no-untyped-def]
    mod = pytest.importorskip("cv2")
    pytest.importorskip("onnxruntime")
    if not paths.YUNET.exists() or not paths.SFACE_FP32.exists():
        pytest.skip("shipped models not present")
    detect.quiet_cv2()
    return mod


@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: p.name)
def test_raw_decode_matches_opencv_within_1px(cv2, path) -> None:  # type: ignore[no-untyped-def]
    img = cv2.imread(str(path))
    canvas, _ = detect.letterbox(img)
    raw = detect.detect_canvas(canvas)
    ref = detect.detect_cv2(canvas)
    assert raw.shape == ref.shape and len(raw) >= 1
    a, b = raw[np.argsort(-raw[:, 14])], ref[np.argsort(-ref[:, 14])]
    assert np.abs(a[:, :14] - b[:, :14]).max() < 1.0
    assert np.abs(a[:, 14] - b[:, 14]).max() < 1e-3


@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: p.name)
def test_alignment_and_sface_match_opencv(cv2, path) -> None:  # type: ignore[no-untyped-def]
    from ml.vision import embed

    img = cv2.imread(str(path))
    face = detect.largest(detect.detect(img))
    assert face is not None
    rec = cv2.FaceRecognizerSF.create(str(paths.SFACE_FP32), "")
    ref_crop = rec.alignCrop(img, face.row)
    crop = align.align_crop(img, np.asarray(face.landmarks))
    diff = np.abs(ref_crop.astype(int) - crop.astype(int))
    assert diff.max() <= 1 and (diff > 0).mean() < 0.01
    ours = embed.l2n(embed.embed(crop, "sface_fp32")[0])
    theirs = embed.l2n(rec.feature(ref_crop).ravel())
    assert float(ours @ theirs) >= 0.999
    # the int8 comparison's fast path (OpenCV's runtime) gives the same embedding as onnxruntime on the same crop
    if paths.SFACE_INT8.exists():
        slow = embed.l2n(embed.embed(crop, "sface_int8")[0])
        fast = embed.l2n(embed.embed(crop, "sface_int8", backend="cv2")[0])
        assert float(slow @ fast) >= 0.9999


def test_reference_json_is_current(cv2) -> None:  # type: ignore[no-untyped-def]
    from ml.vision import embed

    ref = json.loads(REFERENCE.read_text(encoding="utf-8"))
    assert [e["file"] for e in ref["images"]] == [p.name for p in FIXTURES]
    for entry, path in zip(ref["images"], FIXTURES, strict=True):
        img = cv2.imread(str(path))
        faces = detect.detect(img)
        assert len(faces) == len(entry["faces"])
        for f, e in zip(faces, entry["faces"], strict=True):
            assert np.allclose(f.box, e["box"], atol=1e-3)
            assert np.allclose(f.landmarks, e["landmarks"], atol=1e-3)
        big = faces[entry["largest_face"]]
        emb = embed.l2n(embed.embed(align.align_crop(img, np.asarray(big.landmarks)), "sface_fp32")[0])
        assert float(emb @ np.asarray(entry["embedding"])) > 0.99999


def test_parity_tensors_match_the_pipeline(cv2) -> None:  # type: ignore[no-untyped-def]
    from ml.vision import embed

    ref = json.loads(REFERENCE.read_text(encoding="utf-8"))["parity"]
    img = cv2.imread(str(paths.FIXTURES_DIR / ref["image"]))
    canvas, _ = detect.letterbox(img)
    yin = np.frombuffer((paths.FIXTURES_DIR / ref["yunet_input"]["file"]).read_bytes(), np.uint8).reshape(3, 640, 640)
    assert np.array_equal(yin, canvas.transpose(2, 0, 1))
    sin = np.frombuffer((paths.FIXTURES_DIR / ref["sface_input"]["file"]).read_bytes(), np.uint8).reshape(3, 112, 112)
    face = detect.largest(detect.detect(img))
    assert face is not None
    lm = np.asarray(face.landmarks)
    assert np.allclose(align.similarity_matrix(lm), ref["align_matrix"], atol=1e-5)
    crop = align.align_crop(img, lm)
    assert np.array_equal(sin, crop[..., ::-1].transpose(2, 0, 1))
    # the rounded matrix in the JSON gives the same crop to within 1 grey level
    crop6 = cv2.warpAffine(img, np.asarray(ref["align_matrix"]), (112, 112), flags=cv2.INTER_LINEAR)
    assert np.abs(crop6.astype(int) - crop.astype(int)).max() <= 1
    raw = embed.session("sface_fp32").run(None, {"data": sin[None].astype(np.float32)})[0][0]
    assert np.allclose(raw, ref["sface_output_raw"], atol=1e-4)
