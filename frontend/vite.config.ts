/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import basicSsl from "@vitejs/plugin-basic-ssl";
import { createReadStream, existsSync } from "node:fs";
import { resolve } from "node:path";
import type { Plugin } from "vite";

// Development only (face speed bench, `/__vision-bench?embedder=int8`): the int8 SFace file shipped before face-fp32,
// served from the gitignored ml/vision/weights/ so it never lands in public/ or a production build.
function visionDevModels(): Plugin {
  const file = resolve(__dirname, "../ml/vision/weights/sface_int8/face_recognition_sface_2021dec_int8.onnx");
  return {
    name: "khayal-vision-dev-models",
    apply: "serve",
    configureServer(server) {
      server.middlewares.use("/models/vision-dev/face_recognition_sface_2021dec_int8.onnx", (_req, res) => {
        if (!existsSync(file)) {
          res.statusCode = 404;
          res.end("Run python -m ml.vision.download --only sface_int8 first.");
          return;
        }
        res.setHeader("Content-Type", "application/octet-stream");
        createReadStream(file).pipe(res);
      });
    },
  };
}

// `npm run dev:https` (mode "https"): a self-signed HTTPS dev server on the local network,
// so a phone can open it and use the microphone (browsers only allow it on secure pages).
export default defineConfig(({ mode }) => {
  const https = mode === "https";
  return {
    plugins: [react(), tailwindcss(), visionDevModels(), ...(https ? [basicSsl()] : [])],
    server: {
      port: 5173,
      host: https ? true : undefined,
      proxy: {
        "/api": "http://127.0.0.1:8000",
      },
    },
    test: {
      environment: "jsdom",
      globals: true,
      setupFiles: ["./src/test/setup.ts"],
      // Pages are lazy-loaded; their first compile under a full parallel run can be slow.
      testTimeout: 20_000,
      css: false,
    },
  };
});
