"""Synthetic camera conditions for the robustness study (design.md 6.3) and the multi-frame simulation (6.2).

Every function takes a BGR uint8 image and returns a new one; randomness comes from the given generator.
`landmarks` are the clean image's 5 points (for occlusion placement).
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

Aug = Callable[[np.ndarray, np.random.Generator, np.ndarray], np.ndarray]


def _u8(x: np.ndarray) -> np.ndarray:
    return np.clip(np.rint(x), 0, 255).astype(np.uint8)


def gamma(g: float) -> Aug:
    def f(img: np.ndarray, rng: np.random.Generator, lm: np.ndarray) -> np.ndarray:
        return _u8(255.0 * (img / 255.0) ** g)

    return f


def low_light(factor: float = 0.3, noise_sigma: float = 6.0) -> Aug:
    """Brightness x factor plus Gaussian sensor noise (in 0..255 units, per pixel and channel)."""

    def f(img: np.ndarray, rng: np.random.Generator, lm: np.ndarray) -> np.ndarray:
        return _u8(img * factor + rng.normal(0, noise_sigma, img.shape))

    return f


def gaussian_blur(sigma: float) -> Aug:
    def f(img: np.ndarray, rng: np.random.Generator, lm: np.ndarray) -> np.ndarray:
        import cv2

        return cv2.GaussianBlur(img, (0, 0), sigma)

    return f


def motion_blur(length: int) -> Aug:
    """A line kernel of `length` px at a random angle."""

    def f(img: np.ndarray, rng: np.random.Generator, lm: np.ndarray) -> np.ndarray:
        import cv2

        k = np.zeros((length, length), np.float32)
        k[length // 2, :] = 1.0
        rot = cv2.getRotationMatrix2D(((length - 1) / 2, (length - 1) / 2), float(rng.uniform(0, 180)), 1.0)
        k = cv2.warpAffine(k, rot, (length, length))
        k /= k.sum()
        return cv2.filter2D(img, -1, k)

    return f


def lower_occlusion() -> Aug:
    """Cover everything from just below the nose tip down (like a dupatta or a hand), in a plain cloth colour."""

    def f(img: np.ndarray, rng: np.random.Generator, lm: np.ndarray) -> np.ndarray:
        out = img.copy()
        p = np.asarray(lm).reshape(5, 2)
        eye_d = float(np.hypot(*(p[1] - p[0])))
        top = int(p[2, 1] + 0.15 * eye_d)
        x0 = int(min(p[:, 0]) - 1.2 * eye_d)
        x1 = int(max(p[:, 0]) + 1.2 * eye_d)
        colour = rng.integers(40, 200, 3)
        out[max(top, 0) :, max(x0, 0) : max(x1, 0)] = colour
        return out

    return f


def random_patch(frac: float = 0.35) -> Aug:
    """A square patch (side = frac x 2.5 eye distances) at a random place over the face."""

    def f(img: np.ndarray, rng: np.random.Generator, lm: np.ndarray) -> np.ndarray:
        out = img.copy()
        p = np.asarray(lm).reshape(5, 2)
        eye_d = float(np.hypot(*(p[1] - p[0])))
        side = int(frac * 2.5 * eye_d)
        cx, cy = p.mean(axis=0)
        x = int(cx + rng.uniform(-1.0, 1.0) * eye_d - side / 2)
        y = int(cy + rng.uniform(-1.2, 1.0) * eye_d - side / 2)
        out[max(y, 0) : max(y + side, 0), max(x, 0) : max(x + side, 0)] = rng.integers(0, 255, 3)
        return out

    return f


def face_width(target_px: float, clean_width: float) -> Aug:
    """Scale the whole image down so the face box is about target_px wide (INTER_AREA, like a far camera)."""

    def f(img: np.ndarray, rng: np.random.Generator, lm: np.ndarray) -> np.ndarray:
        import cv2

        s = target_px / max(clean_width, 1.0)
        h, w = img.shape[:2]
        return cv2.resize(img, (max(1, round(w * s)), max(1, round(h * s))), interpolation=cv2.INTER_AREA)

    return f


def jpeg(q: int) -> Aug:
    def f(img: np.ndarray, rng: np.random.Generator, lm: np.ndarray) -> np.ndarray:
        import cv2

        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, q])
        assert ok
        return cv2.imdecode(buf, cv2.IMREAD_COLOR)

    return f


def frame_jitter() -> Aug:
    """One of the 4 'camera frames' of a probe: shift up to 6 px, brightness x0.8-1.2, blur sigma 0-1, noise."""

    def f(img: np.ndarray, rng: np.random.Generator, lm: np.ndarray) -> np.ndarray:
        import cv2

        h, w = img.shape[:2]
        m = np.float32([[1, 0, rng.uniform(-6, 6)], [0, 1, rng.uniform(-6, 6)]])
        out = cv2.warpAffine(img, m, (w, h), borderMode=cv2.BORDER_REPLICATE)
        sigma = rng.uniform(0, 1.0)
        if sigma > 0.2:
            out = cv2.GaussianBlur(out, (0, 0), sigma)
        return _u8(out * rng.uniform(0.8, 1.2) + rng.normal(0, 2.0, out.shape))

    return f


# Named conditions for the robustness study. `clean_width` is the clean face box width (for "small faces").
CONDITIONS: tuple[str, ...] = (
    "clean",
    "gamma_2.5",
    "low_light_x0.3_noise",
    "gauss_blur_1",
    "gauss_blur_2",
    "gauss_blur_3",
    "motion_blur_9",
    "motion_blur_15",
    "lower_half_occluded",
    "random_patch",
    "face_80px",
    "face_60px",
    "face_40px",
    "face_30px",
    "jpeg_q30",
)


def make(name: str, clean_width: float) -> Aug | None:
    table: dict[str, Aug] = {
        "gamma_2.5": gamma(2.5),
        "low_light_x0.3_noise": low_light(0.3, 6.0),
        "gauss_blur_1": gaussian_blur(1.0),
        "gauss_blur_2": gaussian_blur(2.0),
        "gauss_blur_3": gaussian_blur(3.0),
        "motion_blur_9": motion_blur(9),
        "motion_blur_15": motion_blur(15),
        "lower_half_occluded": lower_occlusion(),
        "random_patch": random_patch(),
        "jpeg_q30": jpeg(30),
        "frame": frame_jitter(),
    }
    if name == "clean":
        return None
    if name.startswith("face_") and name.endswith("px"):
        return face_width(float(name[5:-2]), clean_width)
    return table[name]


def image_scale(name: str, clean_width: float) -> float:
    """How much the condition rescales the whole image (for moving fallback landmarks)."""
    if name.startswith("face_") and name.endswith("px"):
        return float(name[5:-2]) / max(clean_width, 1.0)
    return 1.0
