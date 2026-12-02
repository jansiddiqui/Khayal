"""Where the face-recognition files live. Everything downloaded stays inside the repo, in gitignored folders."""

from __future__ import annotations

from pathlib import Path

ML_DIR = Path(__file__).resolve().parent.parent
REPO = ML_DIR.parent

# Shipped models (committed with the frontend, used by the browser too).
SHIPPED_DIR = REPO / "frontend" / "public" / "models" / "vision"
YUNET = SHIPPED_DIR / "face_detection_yunet_2023mar.onnx"
# SFace fp32 is shipped since face-fp32 (about 5x faster than int8 in onnxruntime-web; ml/results/face_speed.md).
SFACE_FP32 = SHIPPED_DIR / "face_recognition_sface_2021dec.onnx"

# Research-only downloads (gitignored: ml/vision/weights, ml/vision/data, ml/vision/cache).
VISION_DIR = Path(__file__).resolve().parent
WEIGHTS_DIR = VISION_DIR / "weights"
DATA_DIR = VISION_DIR / "data"
CACHE_DIR = VISION_DIR / "cache"
# The int8 file shipped before face-fp32; now a research comparison only.
SFACE_INT8 = WEIGHTS_DIR / "sface_int8" / "face_recognition_sface_2021dec_int8.onnx"
MBF = WEIGHTS_DIR / "buffalo_s" / "w600k_mbf.onnx"

FIXTURES_DIR = REPO / "frontend" / "src" / "vision" / "fixtures"
RESULTS_DIR = ML_DIR / "results"
FACE_RESULTS_DIR = RESULTS_DIR / "face"
