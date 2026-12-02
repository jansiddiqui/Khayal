"""The expensive passes over LFW, each cached in ml/vision/cache/ (gitignored).

- clean: every LFW image (13,233), all three models. Two passes: first without a fallback; images where
  YuNet finds no face (score >= 0.6) are then redone with the fallback landmarks = the median of the
  detected landmarks over all LFW images (LFW faces are centred by construction).
- robust_<condition>_<model>: the test split's probe pool, degraded (augment.CONDITIONS), shipped model only.
- frame_<i>_<model> (i = 0..3): the same pool, 4 independently jittered "camera frames", shipped model only.
  (Before face-fp32 these were named without the model and held SFace int8.)
"""

from __future__ import annotations

import numpy as np

from ml.vision import augment, batch, lfw, openset
from ml.vision.embed import MODELS

ALL_MODELS = tuple(MODELS)
SHIPPED = "sface_fp32"
N_FRAMES = 4


def clean(data: lfw.Lfw, workers: int) -> dict[str, np.ndarray]:
    def make() -> dict[str, np.ndarray]:
        files = [str(f) for f in data.files]
        print(f"clean pass: {len(files)} images, models {ALL_MODELS}")
        jobs = [batch.Job(i, f, "clean", 0, None, 0.0, None, ALL_MODELS) for i, f in enumerate(files)]
        out = batch.run(jobs, workers)
        found = out["status"] != batch.STATUS["none"]
        fallback = np.median(out["landmarks"][found], axis=0).astype(np.float32)
        miss = np.flatnonzero(~found)
        print(f"  {len(miss)} images without a detection; redoing them with the fallback landmarks")
        if len(miss):
            redo = batch.run(
                [batch.Job(int(i), files[i], "clean", 0, None, 0.0, fallback, ALL_MODELS) for i in miss], workers
            )
            for key in ("landmarks", "quality", *(f"emb_{m}" for m in ALL_MODELS)):
                out[key][miss] = redo[key]
        out["fallback"] = fallback
        out["detected"] = found
        return out

    return batch.cached("lfw_clean", make)


def robust_pool(data: lfw.Lfw) -> np.ndarray:
    pools = openset.make_pools(data.labels)
    return pools.pool("test")


def robust(data: lfw.Lfw, base: dict[str, np.ndarray], condition: str, workers: int) -> dict[str, np.ndarray]:
    pool = robust_pool(data)

    def make() -> dict[str, np.ndarray]:
        print(f"robustness pass '{condition}': {len(pool)} images")
        widths = base["quality"][:, 1]
        jobs = [
            batch.Job(int(i), str(data.files[i]), condition, 7, base["landmarks"][i], float(widths[i]), base["fallback"], (SHIPPED,))
            for i in pool
        ]
        out = batch.run(jobs, workers)
        out["images"] = pool
        return out

    return batch.cached(f"robust_{condition}_{SHIPPED}", make)


def frames(data: lfw.Lfw, base: dict[str, np.ndarray], i: int, workers: int) -> dict[str, np.ndarray]:
    pool = robust_pool(data)

    def make() -> dict[str, np.ndarray]:
        print(f"frame pass {i}: {len(pool)} images")
        jobs = [
            batch.Job(int(j), str(data.files[j]), "frame", 100 + i, base["landmarks"][j], float(base["quality"][j, 1]), base["fallback"], (SHIPPED,))
            for j in pool
        ]
        out = batch.run(jobs, workers)
        out["images"] = pool
        return out

    return batch.cached(f"frame_{i}_{SHIPPED}", make)


def run_all(workers: int) -> None:
    data = lfw.load()
    base = clean(data, workers)
    for c in augment.CONDITIONS[1:]:
        robust(data, base, c, workers)
    for i in range(N_FRAMES):
        frames(data, base, i, workers)


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=11)
    run_all(ap.parse_args().workers)
