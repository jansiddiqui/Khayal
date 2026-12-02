"""5-point alignment to 112x112: a port of OpenCV's FaceRecognizerSF::alignCrop.

OpenCV (objdetect/src/face_recognize.cpp, getSimilarityTransformMatrix) estimates a **similarity**
transform (rotation + uniform scale + translation, no shear, no reflection) with its own closed-form
Umeyama (1991) least-squares fit, the same as skimage's SimilarityTransform.estimate used by
InsightFace; it does not call estimateAffinePartial2D (which is RANSAC-based). It then warps with
warpAffine(..., Size(112, 112), INTER_LINEAR) and the default BORDER_CONSTANT 0.

Source points: YuNet's 5 landmarks in their order (right eye, left eye, nose tip, right mouth
corner, left mouth corner), "right" being the subject's right, i.e. the left side of the image.
"""

from __future__ import annotations

import numpy as np

# ArcFace / InsightFace 112x112 template (identical to OpenCV's dst points).
REFERENCE_112 = np.array(
    [
        [38.2946, 51.6963],
        [73.5318, 51.5014],
        [56.0252, 71.7366],
        [41.5493, 92.3655],
        [70.7299, 92.2041],
    ],
    dtype=np.float32,
)
# OpenCV hard-codes this mean of the template (the exact mean is 56.0262, 71.9008 to 4 d.p.).
REFERENCE_MEAN = np.array([56.0262, 71.9008], dtype=np.float32)


def similarity_matrix(src_points: np.ndarray) -> np.ndarray:
    """2x3 matrix mapping image points onto REFERENCE_112 (Umeyama, as OpenCV computes it).

    Steps (all with 5 points, float32 means as in OpenCV, float64 for the rest):
      A = (dst - dst_mean)^T (src - src_mean) / 5           # 2x2 covariance
      U, S, Vt = svd(A); d = [1, sign(det A) < 0 ? -1 : 1]
      R = U diag(d) Vt  (rank-1 special case as in OpenCV)
      scale = (S0*d0 + S1*d1) / (var_x(src) + var_y(src))   # population variances
      t = dst_mean - scale * R @ src_mean
      M = [scale*R | t]
    """
    src = np.asarray(src_points, dtype=np.float32).reshape(5, 2)
    dst = REFERENCE_112
    src_mean = src.mean(axis=0, dtype=np.float32)
    src_de = (src - src_mean).astype(np.float32)
    dst_de = (dst - REFERENCE_MEAN).astype(np.float32)
    a = (dst_de.astype(np.float64).T @ src_de.astype(np.float64)) / 5.0
    d = np.array([1.0, 1.0])
    if np.linalg.det(a) < 0:
        d[1] = -1.0
    u, s, vt = np.linalg.svd(a)
    tol = s.max() * 2 * np.finfo(np.float32).tiny
    rank = int((s > tol).sum())
    if rank == 1 and np.linalg.det(u) * np.linalg.det(vt) > 0:
        r = u @ vt
    elif rank == 1:
        r = u @ np.diag([d[0], -1.0]) @ vt
    else:
        r = u @ np.diag(d) @ vt
    var = (src_de.astype(np.float64) ** 2).sum(axis=0) / 5.0
    scale = (s[0] * d[0] + s[1] * d[1]) / (var[0] + var[1])
    t = REFERENCE_MEAN.astype(np.float64) - scale * (r @ src_mean.astype(np.float64))
    return np.hstack([scale * r, t[:, None]])


def align_crop(img: np.ndarray, landmarks: np.ndarray) -> np.ndarray:
    """112x112 aligned crop, same channel order as the input."""
    import cv2

    m = similarity_matrix(landmarks)
    return cv2.warpAffine(img, m, (112, 112), flags=cv2.INTER_LINEAR)


def apply(m: np.ndarray, pts: np.ndarray) -> np.ndarray:
    pts = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
    return pts @ m[:, :2].T + m[:, 2]
