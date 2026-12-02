// Development only (not routed in production builds): times the face pipeline in this browser,
// for docs/vision/design.md section 6.5. /__vision-bench?runs=20. The result is also on
// window.__visionBench for the headless measurement script (CPU throttled like a cheap phone).
import { useEffect, useState } from "react";
import { loadVision } from "../vision/loader";
import { detectFaces, embedFace } from "../vision/pipeline";
import { QUALITY_LIMITS } from "../vision/settings";
import sunita1 from "../vision/fixtures/sunita-williams-1.jpg?url";
import sunita2 from "../vision/fixtures/sunita-williams-2.jpg?url";
import raja from "../vision/fixtures/raja-chari.jpg?url";

export interface BenchResult {
  load_ms: number;
  runs: number;
  detect_ms: number;
  embed_ms: number;
  frame_ms: number;
  threads: number;
  cross_origin_isolated: boolean;
}

const median = (xs: number[]) => {
  const s = [...xs].sort((a, b) => a - b);
  return s.length ? (s.length % 2 ? s[(s.length - 1) / 2]! : (s[s.length / 2 - 1]! + s[s.length / 2]!) / 2) : 0;
};

async function image(url: string): Promise<ImageBitmap> {
  return createImageBitmap(await (await fetch(url)).blob());
}

export function VisionBench() {
  const [result, setResult] = useState<BenchResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const runs = Number(params.get("runs") ?? "20");
    // ?embedder=int8: the int8 SFace shipped before face-fp32, for comparison; served by the dev server
    // from ml/vision/weights/ (vite.config.ts).
    const embedder = params.get("embedder") === "int8" ? "/models/vision-dev/face_recognition_sface_2021dec_int8.onnx" : undefined;
    (async () => {
      const t0 = performance.now();
      const rt = await loadVision(undefined, embedder);
      const load_ms = performance.now() - t0;
      const pictures = await Promise.all([sunita1, sunita2, raja].map(image));
      // Warm up once.
      for (const p of pictures) {
        const [f] = await detectFaces(rt, p);
        if (f) await embedFace(rt, p, f, QUALITY_LIMITS);
      }
      const detect: number[] = [], embed: number[] = [], frame: number[] = [];
      for (let i = 0; i < runs; i++) {
        const p = pictures[i % pictures.length]!;
        const a = performance.now();
        const [f] = await detectFaces(rt, p);
        const b = performance.now();
        if (f) await embedFace(rt, p, f, QUALITY_LIMITS);
        const c = performance.now();
        detect.push(b - a);
        embed.push(c - b);
        frame.push(c - a);
      }
      const r: BenchResult = {
        load_ms: Math.round(load_ms),
        runs,
        detect_ms: Math.round(median(detect) * 10) / 10,
        embed_ms: Math.round(median(embed) * 10) / 10,
        frame_ms: Math.round(median(frame) * 10) / 10,
        threads: rt.ort.env.wasm.numThreads ?? 1,
        cross_origin_isolated: globalThis.crossOriginIsolated === true,
      };
      (window as unknown as { __visionBench: BenchResult }).__visionBench = r;
      setResult(r);
    })().catch((e: unknown) => setError(String(e)));
  }, []);
  return (
    <main className="p-6 font-mono text-sm">
      <h1>Face pipeline speed (development)</h1>
      {error && <p role="alert">{error}</p>}
      <pre>{result ? JSON.stringify(result, null, 2) : "running…"}</pre>
    </main>
  );
}
