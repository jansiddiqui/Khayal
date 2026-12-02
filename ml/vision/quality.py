"""Good-frame / usable-photo checks, measured the same way the browser will.

All measures except size come from the aligned 112x112 crop, so they don't depend on the photo's resolution:

- size: eye distance in source pixels (between YuNet's two eye points) and the box width.
- sharpness: variance of the 3x3 Laplacian ([[0,1,0],[1,-4,1],[0,1,0]], cv2.Laplacian ksize=1) of the
  grey crop, over the central 80x80 (rows and columns 16..95), so the crop's border handling never matters.
  Grey = round(0.299 R + 0.587 G + 0.114 B) (cv2.COLOR_BGR2GRAY).
- brightness: mean grey of the same central 80x80, 0..255.
- frontal-ness from the 5 points, after rotating so the eyes are level:
  yaw = (nose_x - eye_mid_x) / eye_distance (0 = facing the camera, about +-0.5 = nose under one eye);
  pitch = (nose_y - eye_y) / (mouth_y - eye_y) (about 0.5 straight on; lower = head tipped back,
  higher = head bowed).
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np

CENTRE = slice(16, 96)


@dataclass(frozen=True)
class Quality:
    eye_distance: float
    face_width: float
    sharpness: float
    brightness: float
    yaw: float
    pitch: float

    def as_dict(self) -> dict[str, float]:
        return {k: round(float(v), 6) for k, v in asdict(self).items()}


@dataclass(frozen=True)
class Thresholds:
    min_eye_distance: float
    min_sharpness: float
    min_brightness: float
    max_brightness: float
    max_abs_yaw: float
    min_pitch: float
    max_pitch: float

    def refusal(self, q: Quality) -> str | None:
        """The first reason this frame would be refused (the order the camera screen asks in), or None."""
        if q.eye_distance < self.min_eye_distance:
            return "too_small"
        if q.brightness < self.min_brightness:
            return "too_dark"
        if q.brightness > self.max_brightness:
            return "too_bright"
        if q.sharpness < self.min_sharpness:
            return "blurry"
        if abs(q.yaw) > self.max_abs_yaw or not (self.min_pitch <= q.pitch <= self.max_pitch):
            return "turned_away"
        return None


def grey(crop_bgr: np.ndarray) -> np.ndarray:
    import cv2

    return cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY)


def sharpness(crop_bgr: np.ndarray) -> float:
    import cv2

    lap = cv2.Laplacian(grey(crop_bgr), cv2.CV_64F, ksize=1)
    return float(lap[CENTRE, CENTRE].var())


def brightness(crop_bgr: np.ndarray) -> float:
    return float(grey(crop_bgr)[CENTRE, CENTRE].mean())


def pose(landmarks: np.ndarray) -> tuple[float, float]:
    p = np.asarray(landmarks, dtype=np.float64).reshape(5, 2)
    re, le, nose, rm, lm = p
    ang = math.atan2(le[1] - re[1], le[0] - re[0])
    c, s = math.cos(-ang), math.sin(-ang)
    rot = np.array([[c, -s], [s, c]])
    q = (p - re) @ rot.T
    eye_d = max(q[1, 0], 1e-6)
    eye_mid = (q[0] + q[1]) / 2
    mouth_y = (q[3, 1] + q[4, 1]) / 2
    yaw = (q[2, 0] - eye_mid[0]) / eye_d
    denom = mouth_y - eye_mid[1]
    pitch = (q[2, 1] - eye_mid[1]) / denom if abs(denom) > 1e-6 else 0.0
    return float(yaw), float(pitch)


def measure(crop_bgr: np.ndarray, landmarks: np.ndarray, box_width: float) -> Quality:
    p = np.asarray(landmarks, dtype=np.float64).reshape(5, 2)
    yaw, pitch = pose(p)
    return Quality(
        eye_distance=float(np.hypot(*(p[1] - p[0]))),
        face_width=float(box_width),
        sharpness=sharpness(crop_bgr),
        brightness=brightness(crop_bgr),
        yaw=yaw,
        pitch=pitch,
    )
