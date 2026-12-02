"""Face embeddings with onnxruntime, each model with its own preprocessing.

- SFace (OpenCV Zoo, 2021dec; fp32 shipped since face-fp32, int8 for comparison): OpenCV's FaceRecognizerSF::feature does
  blobFromImage(aligned, 1.0, Size(112,112), Scalar(0,0,0), swapRB=true, crop=false), i.e. float32 NCHW,
  **RGB**, raw 0..255 values, no mean and no scaling (the network normalises internally). Input "data"
  1x3x112x112, output "fc1" 1x128, **not** L2-normalised; FaceRecognizerSF::match normalises both
  vectors before the cosine.
- InsightFace buffalo_s w600k_mbf (MobileFaceNet, ArcFace loss; research only, non-commercial):
  RGB, (x - 127.5) / 127.5, NCHW 1x3x112x112, output 512-d, normalised by us before the cosine.

All take the same aligned 112x112 BGR crop from ml.vision.align.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from ml.vision import paths


@dataclass(frozen=True)
class ModelSpec:
    key: str
    label: str
    path: Path
    mean: float
    std: float
    licence: str
    shippable: bool


MODELS: dict[str, ModelSpec] = {
    "sface_int8": ModelSpec("sface_int8", "SFace int8", paths.SFACE_INT8, 0.0, 1.0, "Apache-2.0", True),
    "sface_fp32": ModelSpec("sface_fp32", "SFace fp32 (shipped)", paths.SFACE_FP32, 0.0, 1.0, "Apache-2.0", True),
    "mbf": ModelSpec(
        "mbf", "InsightFace MBF (buffalo_s; research only)", paths.MBF, 127.5, 127.5, "non-commercial research only", False
    ),
}


@lru_cache(maxsize=None)
def session(key: str):  # -> onnxruntime.InferenceSession
    import onnxruntime as ort

    so = ort.SessionOptions()
    so.log_severity_level = 3
    so.intra_op_num_threads = int(os.environ.get("KHAYAL_ORT_THREADS", "4"))
    return ort.InferenceSession(str(MODELS[key].path), so, providers=["CPUExecutionProvider"])


def to_blob(crops_bgr: np.ndarray, spec: ModelSpec) -> np.ndarray:
    """(N,112,112,3) BGR uint8 -> (N,3,112,112) float32 RGB, (x - mean) / std."""
    x = crops_bgr[..., ::-1].astype(np.float32)
    x = (x - spec.mean) / spec.std
    return np.ascontiguousarray(x.transpose(0, 3, 1, 2))


@lru_cache(maxsize=None)
def _cv2_recognizer(key: str):  # -> cv2.FaceRecognizerSF
    import cv2

    return cv2.FaceRecognizerSF.create(str(MODELS[key].path), "")


def embed(crops_bgr: np.ndarray, key: str = "sface_fp32", batch: int = 64, backend: str = "ort") -> np.ndarray:
    """Raw (not normalised) embeddings for a stack of aligned crops.

    backend="cv2" runs SFace through OpenCV's FaceRecognizerSF.feature instead of onnxruntime: the same
    network and preprocessing (checked in test_vision.py: cosine >= 0.9999 on identical crops) but about
    4x faster for the int8 file on this CPU, so the large LFW passes use it. The browser uses onnxruntime."""
    spec = MODELS[key]
    if backend == "cv2":
        assert key.startswith("sface"), "OpenCV's recognizer only runs SFace"
        rec = _cv2_recognizer(key)
        crops = np.asarray(crops_bgr)
        crops = crops[None] if crops.ndim == 3 else crops
        return np.stack([rec.feature(c).ravel() for c in crops]).astype(np.float32)
    sess = session(key)
    name = sess.get_inputs()[0].name
    crops = np.asarray(crops_bgr)
    if crops.ndim == 3:
        crops = crops[None]
    # The SFace files have a fixed batch of 1; MBF accepts any batch.
    fixed = sess.get_inputs()[0].shape[0] == 1
    step = 1 if fixed else batch
    out = [sess.run(None, {name: to_blob(crops[i : i + step], spec)})[0] for i in range(0, len(crops), step)]
    return np.concatenate(out).astype(np.float32)


def l2n(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=np.float32)
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-12)
