"""Image -> chosen face -> aligned crop -> quality (-> embeddings). The reference for the browser pipeline."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np

from ml.vision import align, detect, quality

Status = Literal["one", "several", "none"]


@dataclass(frozen=True)
class Processed:
    status: Status  # how many faces YuNet found (score >= threshold)
    n_faces: int
    face: detect.Face | None  # the chosen detection (None when nothing was found)
    landmarks: np.ndarray  # (5, 2) used for alignment (the fallback template when nothing was found)
    crop: np.ndarray  # (112, 112, 3) BGR
    quality: quality.Quality


def choose(faces: list[detect.Face], img_shape: tuple[int, ...], pick: Literal["largest", "centre"]) -> detect.Face:
    if pick == "largest":
        best = detect.largest(faces)
        assert best is not None
        return best
    h, w = img_shape[:2]

    def dist(f: detect.Face) -> float:
        x, y, bw, bh = f.box
        return float(np.hypot(x + bw / 2 - w / 2, y + bh / 2 - h / 2))

    return min(faces, key=dist)


def process(
    img_bgr: np.ndarray,
    fallback: np.ndarray | None = None,
    pick: Literal["largest", "centre"] = "largest",
    score_threshold: float = detect.SCORE_THRESHOLD,
) -> Processed | None:
    """Detect, choose one face, align it and measure its quality. With no face found, uses `fallback`
    landmarks (image coordinates) if given, else returns None."""
    faces = detect.detect(img_bgr, score_threshold=score_threshold)
    if faces:
        face: detect.Face | None = choose(faces, img_bgr.shape, pick)
        assert face is not None
        lm = np.asarray(face.landmarks, dtype=np.float32)
        width = face.box[2]
    elif fallback is not None:
        face = None
        lm = np.asarray(fallback, dtype=np.float32).reshape(5, 2)
        width = float(np.hypot(*(lm[1] - lm[0]))) * 2.2  # rough box width for reporting only
    else:
        return None
    crop = align.align_crop(img_bgr, lm)
    status: Status = "none" if not faces else ("one" if len(faces) == 1 else "several")
    return Processed(status, len(faces), face, lm, crop, quality.measure(crop, lm, width))
