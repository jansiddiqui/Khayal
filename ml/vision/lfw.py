"""LFW for research evaluation only (original 250x250 images, not funnelled).

Downloaded by scikit-learn's own LFW helper (the checksum-pinned figshare mirror that fetch_lfw_pairs and
fetch_lfw_people use) into ml/vision/data/lfw_home. We read the JPEGs ourselves instead of calling
fetch_lfw_pairs(resize=1.0, slice_=None, color=True), because that returns 12,000 float32 250x250x3
arrays (about 9 GB) where we only need each file once; the image files and the pair list are identical.
Pairs come from the official 10-fold `pairs.txt` (6,000 pairs, 300 same + 300 different per fold).

Each image is processed once (detection, alignment, quality, embeddings for every model) and cached in
ml/vision/cache/ (gitignored).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ml.vision import paths


@dataclass(frozen=True)
class Lfw:
    folder: Path
    files: list[Path]  # sorted by identity, then file name
    names: list[str]  # identity name per file
    labels: np.ndarray  # identity index per file
    identities: list[str]


def load(download: bool = True) -> Lfw:
    folder = paths.DATA_DIR / "lfw_home" / "lfw"
    if not folder.exists():
        if not download:
            raise FileNotFoundError(folder)
        from ml.vision.download import lfw as fetch

        folder = fetch()
    identities = sorted(d for d in os.listdir(folder) if (folder / d).is_dir())
    files: list[Path] = []
    names: list[str] = []
    labels: list[int] = []
    for i, ident in enumerate(identities):
        for fname in sorted(os.listdir(folder / ident)):
            files.append(folder / ident / fname)
            names.append(ident)
            labels.append(i)
    return Lfw(folder, files, names, np.asarray(labels), identities)


def pairs(data: Lfw) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The official 6,000 pairs: (idx_a, idx_b) into data.files, same (bool) and fold (0..9)."""
    index = {(n, f.name): i for i, (n, f) in enumerate(zip(data.names, data.files, strict=True))}

    def idx(name: str, num: str) -> int:
        return index[(name, f"{name}_{int(num):04d}.jpg")]

    lines = (paths.DATA_DIR / "lfw_home" / "pairs.txt").read_text().splitlines()
    n_folds, per = (int(v) for v in lines[0].split())
    a, b, same = [], [], []
    for line in lines[1:]:
        parts = line.strip().split("\t")
        if len(parts) == 3:
            a.append(idx(parts[0], parts[1]))
            b.append(idx(parts[0], parts[2]))
            same.append(True)
        elif len(parts) == 4:
            a.append(idx(parts[0], parts[1]))
            b.append(idx(parts[2], parts[3]))
            same.append(False)
    fold = np.repeat(np.arange(n_folds), 2 * per)
    assert len(a) == n_folds * 2 * per == 6000
    return np.asarray(a), np.asarray(b), np.asarray(same), fold  # type: ignore[return-value]
