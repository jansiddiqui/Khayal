"""Run the reference pipeline over many images (optionally degraded), in parallel processes.

Each image gives: detection status, number of faces, the chosen landmarks, quality numbers and one
embedding per model. Results are cached as .npz in ml/vision/cache/ (gitignored).
"""

from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ml.vision import paths

STATUS = {"one": 0, "several": 1, "none": 2}
QFIELDS = ("eye_distance", "face_width", "sharpness", "brightness", "yaw", "pitch")


@dataclass(frozen=True)
class Job:
    index: int
    path: str
    condition: str
    seed: int
    clean_landmarks: np.ndarray | None  # (5,2) of the clean image, for occlusion and fallback placement
    clean_width: float
    fallback: np.ndarray | None  # (5,2) in clean-image coordinates
    models: tuple[str, ...]


def _init() -> None:
    os.environ["KHAYAL_ORT_THREADS"] = "1"
    from ml.vision import detect

    detect.quiet_cv2()
    import cv2

    cv2.setNumThreads(1)


def _run(job: Job) -> tuple[int, int, int, np.ndarray, np.ndarray, dict[str, np.ndarray]]:
    import cv2

    from ml.vision import augment, embed, pipeline

    img = cv2.imread(job.path, cv2.IMREAD_COLOR)
    rng = np.random.default_rng([job.seed, job.index])
    aug = augment.make(job.condition.split("#")[0], job.clean_width)
    lm_clean = job.clean_landmarks if job.clean_landmarks is not None else job.fallback
    if aug is not None:
        img = aug(img, rng, lm_clean)
    s = augment.image_scale(job.condition, job.clean_width)
    fb = None if job.fallback is None else job.fallback * s
    p = pipeline.process(img, fallback=fb, pick="centre")
    if p is None:
        return job.index, STATUS["none"], 0, np.full((5, 2), np.nan, np.float32), np.full(6, np.nan), {}
    q = np.array([getattr(p.quality, f) for f in QFIELDS])
    embs = {m: embed.embed(p.crop, m, backend="cv2" if m == "sface_int8" else "ort")[0] for m in job.models}
    return job.index, STATUS[p.status], p.n_faces, p.landmarks, q, embs


def run(jobs: list[Job], workers: int = 6) -> dict[str, np.ndarray]:
    n = len(jobs)
    status = np.full(n, -1, np.int8)
    nfaces = np.zeros(n, np.int16)
    lms = np.full((n, 5, 2), np.nan, np.float32)
    q = np.full((n, len(QFIELDS)), np.nan, np.float32)
    models = jobs[0].models if jobs else ()
    embs: dict[str, np.ndarray] = {}
    pos = {j.index: k for k, j in enumerate(jobs)}
    with ProcessPoolExecutor(max_workers=workers, initializer=_init) as ex:
        for done, (idx, st, nf, lm, qq, e) in enumerate(ex.map(_run, jobs, chunksize=16)):
            k = pos[idx]
            status[k], nfaces[k], lms[k], q[k] = st, nf, lm, qq
            for m, v in e.items():
                if m not in embs:
                    embs[m] = np.full((n, v.shape[0]), np.nan, np.float32)
                embs[m][k] = v
            if done % 1000 == 0:
                print(f"  {done}/{n}", flush=True)
    out = {"status": status, "n_faces": nfaces, "landmarks": lms, "quality": q}
    for m in models:
        out[f"emb_{m}"] = embs.get(m, np.full((n, 1), np.nan, np.float32))
    return out


def cached(name: str, make: "callable[[], dict[str, np.ndarray]]") -> dict[str, np.ndarray]:  # type: ignore[valid-type]
    path: Path = paths.CACHE_DIR / f"{name}.npz"
    if path.exists():
        with np.load(path) as z:
            return {k: z[k] for k in z.files}
    paths.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    data = make()
    np.savez(path, **data)
    return data
