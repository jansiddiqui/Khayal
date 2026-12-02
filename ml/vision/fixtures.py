"""Write frontend/src/vision/fixtures/reference.json (+ parity/*.u8) from the Python reference pipeline.

    python -m ml.vision.fixtures

For each fixture JPEG: size, every YuNet detection at score >= 0.6 (raw onnxruntime + our decode, on the
640x640 letterboxed input, mapped back to image coordinates), the SFace int8 embedding of the largest
face (raw and L2-normalised) and pairwise cosines. Also checks every number against OpenCV itself.

parity/ (sunita-williams-1.jpg only): the exact YuNet input tensor and the exact SFace input tensor as raw
uint8, so the browser can test each stage in isolation.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from ml.vision import align, detect, embed, paths

PARITY_IMAGE = "sunita-williams-1.jpg"


def r6(x: float) -> float:
    return round(float(x), 6)


def face_json(f: detect.Face) -> dict[str, Any]:
    return {
        "score": r6(f.score),
        "box": [r6(v) for v in f.box],
        "landmarks": [[r6(x), r6(y)] for x, y in f.landmarks],
    }


def build(fixtures_dir: Path = paths.FIXTURES_DIR) -> dict[str, Any]:
    import cv2

    detect.quiet_cv2()
    rec = cv2.FaceRecognizerSF.create(str(paths.SFACE_INT8), "")
    images: list[dict[str, Any]] = []
    embs: dict[str, np.ndarray] = {}
    parity: dict[str, Any] = {}
    for path in sorted(fixtures_dir.glob("*.jpg")):
        img = cv2.imread(str(path), cv2.IMREAD_COLOR)
        h, w = img.shape[:2]
        canvas, scale = detect.letterbox(img)
        rows = detect.detect_canvas(canvas)
        faces = sorted((detect.Face.from_row(r).scaled(1 / scale) for r in rows), key=lambda f: -f.score)
        # Check against OpenCV's FaceDetectorYN on the same 640x640 input (must agree within 1 px).
        ref = detect.detect_cv2(canvas)
        assert ref.shape == rows.shape, (path.name, ref.shape, rows.shape)
        if len(rows):
            a, b = rows[np.argsort(-rows[:, 14])], ref[np.argsort(-ref[:, 14])]
            assert np.abs(a[:, :14] - b[:, :14]).max() < 1.0, path.name
        entry: dict[str, Any] = {"file": path.name, "width": w, "height": h, "scale": r6(scale), "faces": [face_json(f) for f in faces]}
        big = detect.largest(faces)
        if big is not None:
            lm = np.asarray(big.landmarks, dtype=np.float32)
            m = align.similarity_matrix(lm)
            crop = align.align_crop(img, lm)
            raw = embed.embed(crop, "sface_int8")[0]
            cvraw = rec.feature(rec.alignCrop(img, big.row)).ravel()
            cos_cv = float(embed.l2n(raw) @ embed.l2n(cvraw))
            assert cos_cv >= 0.999, (path.name, cos_cv)
            embs[path.name] = embed.l2n(raw)
            entry["largest_face"] = faces.index(big)
            entry["align_matrix"] = [[r6(v) for v in row] for row in m]
            entry["embedding_raw"] = [r6(v) for v in raw]
            entry["embedding"] = [r6(v) for v in embed.l2n(raw)]
            entry["cosine_vs_opencv"] = r6(cos_cv)
            if path.name == PARITY_IMAGE:
                pdir = fixtures_dir / "parity"
                pdir.mkdir(exist_ok=True)
                yin = np.ascontiguousarray(canvas.transpose(2, 0, 1))  # CHW, BGR
                (pdir / "yunet-input.u8").write_bytes(yin.tobytes())
                sin = np.ascontiguousarray(crop[..., ::-1].transpose(2, 0, 1))  # CHW, RGB
                (pdir / "sface-input.u8").write_bytes(sin.tobytes())
                parity = {
                    "image": path.name,
                    "yunet_input": {
                        "file": "parity/yunet-input.u8",
                        "layout": "CHW uint8, channels B,G,R; feed as float32 0..255 (no scaling, no mean), shape [1,3,640,640]",
                        "width": detect.MODEL_SIZE,
                        "height": detect.MODEL_SIZE,
                        "image_size_in_input": [round(w * scale), round(h * scale)],
                        "padding": "image at top-left, zeros to the right and bottom up to 640x640",
                        "scale_to_original": r6(1 / scale),
                    },
                    "yunet_detections_input_coords": [face_json(detect.Face.from_row(r)) for r in rows],
                    "sface_input": {
                        "file": "parity/sface-input.u8",
                        "layout": "CHW uint8, channels R,G,B; feed as float32 0..255 (no scaling, no mean), shape [1,3,112,112]",
                    },
                    "align_matrix": entry["align_matrix"],
                    "align_matrix_note": "2x3, maps original-image (x, y) to crop (u, v): [u, v] = M[:, :2] @ [x, y] + M[:, 2]; warpAffine INTER_LINEAR, border 0",
                    "sface_output_raw": entry["embedding_raw"],
                }
        images.append(entry)
    names = list(embs)
    cos = {f"{a}|{b}": r6(embs[a] @ embs[b]) for i, a in enumerate(names) for b in names[i + 1 :]}
    return {
        "generated_by": "python -m ml.vision.fixtures (ml/.venv: onnxruntime 1.32.0, opencv-python 5.1.0.95)",
        "models": {"detector": "face_detection_yunet_2023mar.onnx", "embedder": "face_recognition_sface_2021dec_int8.onnx"},
        "detector_input": {
            "size": [detect.MODEL_SIZE, detect.MODEL_SIZE],
            "how": "scale the image down (never up) so its long side fits 640 (cv2 INTER_AREA), place it at the top-left of a 640x640 black canvas; the ONNX input is fixed at 1x3x640x640. Coordinates are divided by `scale` to get back to the image.",
            "score_threshold": detect.SCORE_THRESHOLD,
            "nms_threshold": detect.NMS_THRESHOLD,
            "top_k": detect.TOP_K,
        },
        "landmark_order": list(detect.LANDMARK_NAMES),
        "box_format": "x, y, w, h in original-image pixels",
        "embedding": "SFace int8 output fc1 (128) of the aligned crop of the largest face; `embedding` is L2-normalised",
        "tolerances_suggested": {"box_and_landmarks_px": 1.0, "score": 0.01, "cosine_vs_reference": 0.99},
        "images": images,
        "cosine": cos,
        "parity": parity,
    }


def main() -> None:
    out = build()
    dest = paths.FIXTURES_DIR / "reference.json"
    dest.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {dest}")
    for e in out["images"]:
        print(e["file"], len(e["faces"]), "faces", "cos vs OpenCV", e.get("cosine_vs_opencv"))


if __name__ == "__main__":
    main()
