"""Download the research-only data and weights into gitignored folders inside the repo.

    python -m ml.vision.download            # everything
    python -m ml.vision.download --only lfw

- LFW (original, not funnelled) through scikit-learn's checksum-pinned figshare mirror, into
  ml/vision/data/lfw_home (never the default ~/scikit_learn_data).
- SFace int8 (Apache-2.0, OpenCV Zoo; shipped before face-fp32, now a comparison) into ml/vision/weights/sface_int8/.
  The shipped fp32 file is committed in frontend/public/models/vision/.
- InsightFace buffalo_s (non-commercial research only); only w600k_mbf.onnx is kept, in
  ml/vision/weights/buffalo_s/. Nothing here is ever shipped or committed.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import urllib.request
import zipfile
from pathlib import Path

from ml.vision import paths

SFACE_INT8_URL = (
    "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/"
    "face_recognition_sface/face_recognition_sface_2021dec_int8.onnx"
)
BUFFALO_S_URL = "https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_s.zip"


def _inside_repo(path: Path) -> Path:
    resolved = path.resolve()
    if paths.REPO not in resolved.parents:
        raise RuntimeError(f"refusing to write outside the repo: {resolved}")
    return resolved


def _fetch(url: str, dest: Path) -> None:
    dest = _inside_repo(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    print(f"downloading {url}\n  -> {dest}")
    req = urllib.request.Request(url, headers={"User-Agent": "research-eval-client"})
    with urllib.request.urlopen(req, timeout=120) as resp, open(tmp, "wb") as out:
        shutil.copyfileobj(resp, out, length=1 << 20)
    tmp.replace(dest)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def lfw() -> Path:
    """Download and unpack LFW (original 250x250 images) and its pair lists. Returns the image folder."""
    from sklearn.datasets._lfw import _check_fetch_lfw  # the same helper fetch_lfw_pairs uses

    _inside_repo(paths.DATA_DIR).mkdir(parents=True, exist_ok=True)
    _, folder = _check_fetch_lfw(data_home=str(paths.DATA_DIR), funneled=False, download_if_missing=True)
    return Path(folder)


def sface_int8() -> Path:
    if not paths.SFACE_INT8.exists():
        _fetch(SFACE_INT8_URL, paths.SFACE_INT8)
    return paths.SFACE_INT8


def mbf() -> Path:
    if not paths.MBF.exists():
        zpath = paths.WEIGHTS_DIR / "buffalo_s.zip"
        if not zpath.exists():
            _fetch(BUFFALO_S_URL, zpath)
        with zipfile.ZipFile(zpath) as z:
            member = next(n for n in z.namelist() if n.endswith("w600k_mbf.onnx"))
            dest = _inside_repo(paths.MBF)
            dest.parent.mkdir(parents=True, exist_ok=True)
            with z.open(member) as src, open(dest, "wb") as out:
                shutil.copyfileobj(src, out)
        print(f"kept {paths.MBF.name}; the zip stays at {zpath} (gitignored)")
    return paths.MBF


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", choices=["lfw", "sface_int8", "mbf"], default=None)
    args = ap.parse_args()
    jobs = {"lfw": lfw, "sface_int8": sface_int8, "mbf": mbf}
    for name, job in jobs.items():
        if args.only in (None, name):
            out = job()
            print(f"{name}: {out}")
            if out.is_file():
                print(f"  sha256 {sha256(out)}")


if __name__ == "__main__":
    main()
