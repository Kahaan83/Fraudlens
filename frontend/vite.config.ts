import fs from "node:fs";
import path from "node:path";

import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv, type Plugin } from "vite";

// Writes which modules went into which chunk, so scripts/check-chunks.mjs can prove three and gsap
// stay in the landing page's own chunks. It goes to .cache/ (gitignored), not dist/, so it is never
// deployed, and its paths are relative to this folder.
function chunkModules(): Plugin {
  const here = path.resolve(".");
  const rel = (id: string | null) => (id ? path.relative(here, id).split(path.sep).join("/") : null);
  return {
    name: "chunk-modules",
    apply: "build",
    writeBundle(_options, bundle) {
      const chunks = Object.values(bundle)
        .filter((c) => c.type === "chunk")
        .map((c) => ({
          file: c.fileName,
          isEntry: c.isEntry,
          facade: rel(c.facadeModuleId),
          imports: c.imports,
          dynamicImports: c.dynamicImports,
          modules: c.moduleIds.map(rel),
        }));
      fs.mkdirSync(".cache", { recursive: true });
      fs.writeFileSync(".cache/chunk-modules.json", JSON.stringify(chunks, null, 1));
    },
  };
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, ".", "VITE_");
  const target = env.VITE_API_PROXY_TARGET || "http://localhost:8000";
  const proxy = {
    "/api": { target, changeOrigin: true, rewrite: (p: string) => p.replace(/^\/api/, "") },
  };
  return {
    plugins: [react(), chunkModules()],
    server: { port: 5173, proxy },
    preview: { port: 4173, proxy },
    test: {
      environment: "jsdom",
      globals: true,
      setupFiles: ["./src/test/setup.ts"],
    },
  };
});
