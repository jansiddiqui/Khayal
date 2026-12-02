/**
 * 5-point face alignment to the 112×112 crop SFace expects (docs/vision/design.md section 1).
 *
 * The 5 landmarks YuNet gives (right eye, left eye, nose tip, right and left mouth corners, as
 * seen in the picture: the person's right eye is on the picture's left) are mapped onto the
 * standard ArcFace reference points by the least-squares similarity transform (rotation, uniform
 * scale, translation; no reflection), the same family of transform OpenCV's alignCrop uses.
 */

export type Point = readonly [number, number];

/** ArcFace / SFace reference points in the 112×112 crop. */
export const REFERENCE_112: readonly Point[] = [
  [38.2946, 51.6963],
  [73.5318, 51.5014],
  [56.0252, 71.7366],
  [41.5493, 92.3655],
  [70.7299, 92.2041],
];

/** x' = a·x − b·y + tx, y' = b·x + a·y + ty. */
export interface Similarity {
  a: number;
  b: number;
  tx: number;
  ty: number;
}

/** Least-squares similarity mapping `src` onto `dst` (Umeyama without reflection, 2D closed form). */
export function similarity(src: readonly Point[], dst: readonly Point[] = REFERENCE_112): Similarity {
  const n = src.length;
  let sx = 0, sy = 0, dx = 0, dy = 0;
  for (let i = 0; i < n; i++) {
    sx += src[i]![0];
    sy += src[i]![1];
    dx += dst[i]![0];
    dy += dst[i]![1];
  }
  sx /= n;
  sy /= n;
  dx /= n;
  dy /= n;
  let num1 = 0, num2 = 0, den = 0;
  for (let i = 0; i < n; i++) {
    const x = src[i]![0] - sx, y = src[i]![1] - sy;
    const u = dst[i]![0] - dx, v = dst[i]![1] - dy;
    num1 += x * u + y * v;
    num2 += x * v - y * u;
    den += x * x + y * y;
  }
  const a = num1 / den;
  const b = num2 / den;
  return { a, b, tx: dx - (a * sx - b * sy), ty: dy - (b * sx + a * sy) };
}

export function apply(m: Similarity, [x, y]: Point): Point {
  return [m.a * x - m.b * y + m.tx, m.b * x + m.a * y + m.ty];
}

/** As a 2×3 matrix [[a, −b, tx], [b, a, ty]] (OpenCV's layout, for comparisons). */
export function toMatrix(m: Similarity): [[number, number, number], [number, number, number]] {
  return [
    [m.a, -m.b, m.tx],
    [m.b, m.a, m.ty],
  ];
}

/**
 * Draw the aligned 112×112 crop of `source` (a camera frame or photo) with the canvas's own
 * bilinear filtering, and return its pixels.
 */
export function alignedCrop(source: CanvasImageSource, m: Similarity, size = 112): ImageData {
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  if (!ctx) throw new Error("No 2D canvas");
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = "high";
  // Canvas transform(a, b, c, d, e, f): x' = a·x + c·y + e, y' = b·x + d·y + f.
  ctx.setTransform(m.a, m.b, -m.b, m.a, m.tx, m.ty);
  ctx.drawImage(source, 0, 0);
  return ctx.getImageData(0, 0, size, size);
}
