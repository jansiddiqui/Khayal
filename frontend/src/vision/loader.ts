/**
 * Loads the face models on first use (docs/vision/design.md sections 2 and 7).
 *
 * Nothing is fetched until the camera screen (or the caregiver's enrolment) needs it: the runtime
 * (onnxruntime-web, its SIMD wasm, about 14.8 MB) and the two models (YuNet 0.23 MB, SFace fp32
 * 38.7 MB) are downloaded once with progress, kept in the browser's Cache Storage, and served from
 * our own site, never a CDN. Later visits start at once and work offline.
 */
import type { InferenceSession } from "onnxruntime-web";

/** The two shipped models (frontend/public/models/vision, with their LICENSE files). */
export const MODEL_FILES = {
  detector: "/models/vision/face_detection_yunet_2023mar.onnx",
  // fp32 since face-fp32: about 5x faster than the int8 file in onnxruntime-web (ml/results/face_speed.md).
  embedder: "/models/vision/face_recognition_sface_2021dec.onnx",
} as const;

/** Stored with every embedding: vectors from another model are never compared. */
export const MODEL_TAG = "sface-fp32-2021dec+yunet-2023mar";

const CACHE = "khayal-vision-v2";
/** Earlier caches (v1 held the int8 file): removed once, so a phone does not keep 25 MB it never uses. */
const OLD_CACHES = ["khayal-vision-v1"];
let oldCachesDropped = false;

export interface VisionRuntime {
  ort: typeof import("onnxruntime-web/wasm");
  detector: InferenceSession;
  embedder: InferenceSession;
}

/** Bytes of a file, from Cache Storage when there, else downloaded (with progress) and cached. */
export async function fetchCached(url: string, onBytes: (loaded: number, total: number) => void): Promise<ArrayBuffer> {
  let cache: Cache | null = null;
  try {
    if (typeof caches !== "undefined" && !oldCachesDropped) {
      oldCachesDropped = true;
      await Promise.all(OLD_CACHES.map((name) => caches.delete(name)));
    }
    cache = typeof caches === "undefined" ? null : await caches.open(CACHE);
    const hit = await cache?.match(url);
    if (hit) {
      const buf = await hit.arrayBuffer();
      onBytes(buf.byteLength, buf.byteLength);
      return buf;
    }
  } catch {
    cache = null; // Private window or storage blocked: just download.
  }
  const response = await fetch(url);
  if (!response.ok || !response.body) throw new Error(`Could not download ${url}`);
  const total = Number(response.headers.get("Content-Length")) || 0;
  const reader = response.body.getReader();
  const chunks: Uint8Array[] = [];
  let loaded = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    chunks.push(value);
    loaded += value.byteLength;
    onBytes(loaded, total);
  }
  const bytes = new Uint8Array(loaded);
  let at = 0;
  for (const c of chunks) {
    bytes.set(c, at);
    at += c.byteLength;
  }
  try {
    await cache?.put(url, new Response(bytes, { headers: { "Content-Type": response.headers.get("Content-Type") ?? "application/octet-stream" } }));
  } catch {
    // Full or blocked storage: it just downloads again next time.
  }
  return bytes.buffer;
}

let loading: Promise<VisionRuntime> | null = null;

/**
 * The runtime and both models, loaded once per page. `onProgress` gets 0–1 over all three
 * downloads (sizes known in advance, so the bar moves steadily even without Content-Length).
 */
export function loadVision(
  onProgress: (fraction: number) => void = () => undefined,
  /** Development speed page only: try another embedder file (never used by the app). */
  embedderUrl: string = MODEL_FILES.embedder,
): Promise<VisionRuntime> {
  loading ??= (async () => {
    const ort = await import("onnxruntime-web/wasm");
    const { default: wasmUrl } = await import("onnxruntime-web/ort-wasm-simd-threaded.wasm?url");
    const sizes = { wasm: 14_848_852, detector: 232_589, embedder: 38_696_353 };
    const loaded = { wasm: 0, detector: 0, embedder: 0 };
    const total = sizes.wasm + sizes.detector + sizes.embedder;
    const report = (key: keyof typeof loaded) => (n: number) => {
      loaded[key] = Math.min(n, sizes[key]);
      onProgress((loaded.wasm + loaded.detector + loaded.embedder) / total);
    };
    const [wasm, detectorBytes, embedderBytes] = await Promise.all([
      fetchCached(wasmUrl, report("wasm")),
      fetchCached(MODEL_FILES.detector, report("detector")),
      fetchCached(embedderUrl, report("embedder")),
    ]);
    ort.env.wasm.wasmBinary = wasm;
    // Threads need cross-origin isolation (COOP/COEP); without it, one thread (the speed estimates assume this).
    ort.env.wasm.numThreads = globalThis.crossOriginIsolated ? Math.min(4, navigator.hardwareConcurrency || 1) : 1;
    const options: InferenceSession.SessionOptions = { executionProviders: ["wasm"], graphOptimizationLevel: "all" };
    const detector = await ort.InferenceSession.create(new Uint8Array(detectorBytes), options);
    const embedder = await ort.InferenceSession.create(new Uint8Array(embedderBytes), options);
    onProgress(1);
    return { ort, detector, embedder };
  })().catch((error: unknown) => {
    loading = null; // Let "Try again" start over.
    throw error;
  });
  return loading;
}
