"""Where the face-recognition files live. Everything downloaded stays inside the repo, in gitignored folders."""

from __future__ import annotations

from pathlib import Path

ML_DIR = Path(__file__).resolve().parent.parent
REPO = ML_DIR.parent

# Shipped models (committed with the frontend, used by the browser too).
SHIPPED_DIR = REPO / "frontend" / "public" / "models" / "vision"
YUNET = SHIPPED_DIR / "face_detection_yunet_2023mar.onnx"
SFACE_INT8 = SHIPPED_DIR / "face_recognition_sface_2021dec_int8.onnx"

# Research-only downloads (gitignored: ml/vision/weights, ml/vision/data, ml/vision/cache).
VISION_DIR = Path(__file__).resolve().parent
WEIGHTS_DIR = VISION_DIR / "weights"
DATA_DIR = VISION_DIR / "data"
CACHE_DIR = VISION_DIR / "cache"
SFACE_FP32 = WEIGHTS_DIR / "sface_fp32" / "face_recognition_sface_2021dec.onnx"
MBF = WEIGHTS_DIR / "buffalo_s" / "w600k_mbf.onnx"

FIXTURES_DIR = REPO / "frontend" / "src" / "vision" / "fixtures"
RESULTS_DIR = ML_DIR / "results"
FACE_RESULTS_DIR = RESULTS_DIR / "face"
