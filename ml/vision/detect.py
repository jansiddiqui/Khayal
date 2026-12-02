"""YuNet (2023mar) face detection: a hand-written port of OpenCV's FaceDetectorYN, run with onnxruntime.

This is the reference for the browser (onnxruntime-web, no OpenCV). Every step mirrors
opencv/modules/objdetect/src/face_detect.cpp (4.x and 5.x are the same here):

1. Pad the image with zeros at the bottom and right to a multiple of 32 (copyMakeBorder, BORDER_CONSTANT 0).
2. blobFromImage with no scaling, no mean and no channel swap: float32 NCHW, **BGR**, values 0..255.
3. Outputs cls_8/16/32, obj_8/16/32, bbox_8/16/32, kps_8/16/32 (row-major over the stride grid).
4. score = sqrt(clamp01(cls) * clamp01(obj)); keep score >= score_threshold.
5. cx = (col + bbox[0]) * stride, cy = (row + bbox[1]) * stride, w = exp(bbox[2]) * stride,
   h = exp(bbox[3]) * stride, x = cx - w/2, y = cy - h/2;
   landmark n = ((kps[2n] + col) * stride, (kps[2n+1] + row) * stride).
6. If more than one candidate: NMS (cv::dnn::NMSBoxes) on boxes truncated to int, IoU = inter/union of
   int rects (area = w*h), sorted by score (stable), score > threshold, keep a box when its IoU with
   every kept box is <= nms_threshold; top_k candidates before NMS.

The 2023mar ONNX file has a **fixed input of 1x3x640x640** in onnxruntime (OpenCV reshapes the
network itself, onnxruntime refuses other sizes), so the raw-onnxruntime path always feeds a 640x640
canvas: the image, scaled to fit, at the top-left, zero-padded at the bottom and right.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from ml.vision import paths

STRIDES = (8, 16, 32)
DIVISOR = 32
MODEL_SIZE = 640  # the ONNX input is fixed at 1x3x640x640
# OpenCV's defaults (objdetect/face.hpp, FaceDetectorYN::create)
CV_DEFAULT_SCORE = 0.9
CV_DEFAULT_NMS = 0.3
CV_DEFAULT_TOP_K = 5000
# Our browser setting
SCORE_THRESHOLD = 0.6
NMS_THRESHOLD = 0.3
TOP_K = 5000

LANDMARK_NAMES = ("right_eye", "left_eye", "nose_tip", "right_mouth", "left_mouth")


@dataclass(frozen=True)
class Face:
    """One detection in the coordinates of the image passed in."""

    score: float
    box: tuple[float, float, float, float]  # x, y, w, h
    landmarks: tuple[tuple[float, float], ...]  # 5 points: right eye, left eye, nose, right mouth, left mouth

    @property
    def row(self) -> np.ndarray:
        """OpenCV's 15-value layout: x, y, w, h, 5 x (x, y), score."""
        flat = [*self.box, *(v for p in self.landmarks for v in p), self.score]
        return np.asarray(flat, dtype=np.float32)

    @staticmethod
    def from_row(row: np.ndarray) -> Face:
        r = [float(v) for v in row]
        return Face(score=r[14], box=(r[0], r[1], r[2], r[3]), landmarks=tuple((r[4 + 2 * i], r[5 + 2 * i]) for i in range(5)))

    def scaled(self, s: float) -> Face:
        return Face(
            score=self.score,
            box=tuple(v * s for v in self.box),  # type: ignore[arg-type]
            landmarks=tuple((x * s, y * s) for x, y in self.landmarks),
        )

    @property
    def eye_distance(self) -> float:
        (rx, ry), (lx, ly) = self.landmarks[0], self.landmarks[1]
        return math.hypot(lx - rx, ly - ry)


def quiet_cv2() -> None:
    import cv2

    cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)


def _session(path: str):  # -> onnxruntime.InferenceSession
    import onnxruntime as ort

    so = ort.SessionOptions()
    so.log_severity_level = 3
    so.intra_op_num_threads = int(os.environ.get("KHAYAL_ORT_THREADS", "4"))
    return ort.InferenceSession(path, so, providers=["CPUExecutionProvider"])


@lru_cache(maxsize=1)
def yunet_session():  # -> onnxruntime.InferenceSession
    return _session(str(paths.YUNET))


def pad_to_divisor(img: np.ndarray, divisor: int = DIVISOR) -> np.ndarray:
    h, w = img.shape[:2]
    ph, pw = ((h - 1) // divisor + 1) * divisor, ((w - 1) // divisor + 1) * divisor
    out = np.zeros((ph, pw, 3), dtype=img.dtype)
    out[:h, :w] = img
    return out


def to_blob_bgr(img_bgr: np.ndarray) -> np.ndarray:
    """blobFromImage(img) with defaults: float32, NCHW, BGR order kept, 0..255."""
    return np.ascontiguousarray(img_bgr.astype(np.float32).transpose(2, 0, 1)[None])


def letterbox(img_bgr: np.ndarray, size: int = MODEL_SIZE) -> tuple[np.ndarray, float]:
    """Fit the image into size x size and put it at the top-left of a black size x size canvas.

    Larger images are scaled down so the long side is `size` (INTER_AREA); smaller ones are never scaled
    up. Returns (canvas, scale) with image_coords = canvas_coords / scale."""
    import cv2

    h, w = img_bgr.shape[:2]
    scale = min(1.0, size / max(h, w))
    if abs(scale - 1.0) > 1e-9:
        nw, nh = max(1, round(w * scale)), max(1, round(h * scale))
        img_bgr = cv2.resize(img_bgr, (nw, nh), interpolation=cv2.INTER_AREA)
    canvas = np.zeros((size, size, 3), dtype=np.uint8)
    canvas[: img_bgr.shape[0], : img_bgr.shape[1]] = img_bgr
    return canvas, scale


def decode(outputs: dict[str, np.ndarray], pad_w: int, pad_h: int, score_threshold: float) -> np.ndarray:
    """OpenCV's postProcess before NMS. Returns an (N, 15) float32 array."""
    rows_out: list[np.ndarray] = []
    for s in STRIDES:
        cols, rows = pad_w // s, pad_h // s
        cls = np.clip(outputs[f"cls_{s}"].reshape(-1), 0.0, 1.0)
        obj = np.clip(outputs[f"obj_{s}"].reshape(-1), 0.0, 1.0)
        bbox = outputs[f"bbox_{s}"].reshape(-1, 4)
        kps = outputs[f"kps_{s}"].reshape(-1, 10)
        score = np.sqrt(cls * obj).astype(np.float32)
        idx = np.nonzero(score >= score_threshold)[0]
        if idx.size == 0:
            continue
        r, c = (idx // cols).astype(np.float32), (idx % cols).astype(np.float32)
        cx = (c + bbox[idx, 0]) * s
        cy = (r + bbox[idx, 1]) * s
        w = np.exp(bbox[idx, 2]) * s
        h = np.exp(bbox[idx, 3]) * s
        out = np.empty((idx.size, 15), dtype=np.float32)
        out[:, 0], out[:, 1], out[:, 2], out[:, 3] = cx - w / 2, cy - h / 2, w, h
        for n in range(5):
            out[:, 4 + 2 * n] = (kps[idx, 2 * n] + c) * s
            out[:, 5 + 2 * n] = (kps[idx, 2 * n + 1] + r) * s
        out[:, 14] = score[idx]
        rows_out.append(out)
    if not rows_out:
        return np.zeros((0, 15), dtype=np.float32)
    return np.concatenate(rows_out)


def _iou_int(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    """cv::Rect jaccard overlap: areas are w*h, the intersection of int rects."""
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    area_a, area_b = aw * ah, bw * bh
    if area_a + area_b <= 0:
        return 0.0
    iw = min(ax + aw, bx + bw) - max(ax, bx)
    ih = min(ay + ah, by + bh) - max(ay, by)
    inter = iw * ih if iw > 0 and ih > 0 else 0
    return inter / (area_a + area_b - inter)


def nms(faces: np.ndarray, score_threshold: float, nms_threshold: float, top_k: int) -> np.ndarray:
    """cv::dnn::NMSBoxes as FaceDetectorYN calls it (only when there are 2 or more candidates)."""
    if faces.shape[0] <= 1:
        return faces
    boxes = [(int(f[0]), int(f[1]), int(f[2]), int(f[3])) for f in faces]  # C++ int() truncates toward zero
    scores = faces[:, 14]
    order = [i for i in range(len(scores)) if scores[i] > score_threshold]
    order.sort(key=lambda i: -float(scores[i]))  # Python's sort is stable, like std::stable_sort
    if 0 < top_k < len(order):
        order = order[:top_k]
    kept: list[int] = []
    for i in order:
        if all(_iou_int(boxes[i], boxes[k]) <= nms_threshold for k in kept):
            kept.append(i)
    return faces[kept]


def detect_canvas(
    canvas_bgr: np.ndarray,
    score_threshold: float = SCORE_THRESHOLD,
    nms_threshold: float = NMS_THRESHOLD,
    top_k: int = TOP_K,
) -> np.ndarray:
    """Raw onnxruntime YuNet on a 640x640 BGR uint8 canvas. Returns (N, 15) rows in canvas coordinates."""
    if canvas_bgr.shape[:2] != (MODEL_SIZE, MODEL_SIZE):
        raise ValueError("the YuNet ONNX input is fixed at 640x640; letterbox first")
    sess = yunet_session()
    names = [o.name for o in sess.get_outputs()]
    out = dict(zip(names, sess.run(names, {"input": to_blob_bgr(canvas_bgr)}), strict=True))
    faces = decode(out, MODEL_SIZE, MODEL_SIZE, score_threshold)
    return nms(faces, score_threshold, nms_threshold, top_k)


def detect(img_bgr: np.ndarray, score_threshold: float = SCORE_THRESHOLD, nms_threshold: float = NMS_THRESHOLD) -> list[Face]:
    """Faces in image coordinates, best score first (letterboxed to 640x640, raw onnxruntime)."""
    canvas, scale = letterbox(img_bgr)
    rows = detect_canvas(canvas, score_threshold, nms_threshold)
    faces = [Face.from_row(r).scaled(1.0 / scale) for r in rows]
    return sorted(faces, key=lambda f: -f.score)


def detect_cv2(img_bgr: np.ndarray, score_threshold: float = SCORE_THRESHOLD, nms_threshold: float = NMS_THRESHOLD) -> np.ndarray:
    """OpenCV's own FaceDetectorYN at the image's size (it pads to a multiple of 32 itself). (N, 15) rows."""
    import cv2

    quiet_cv2()
    h, w = img_bgr.shape[:2]
    det = cv2.FaceDetectorYN.create(str(paths.YUNET), "", (w, h), score_threshold, nms_threshold, TOP_K)
    _, faces = det.detect(img_bgr)
    return np.zeros((0, 15), np.float32) if faces is None else faces.astype(np.float32)


def largest(faces: list[Face]) -> Face | None:
    return max(faces, key=lambda f: f.box[2] * f.box[3]) if faces else None
