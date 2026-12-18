import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv, type Plugin } from "vite";

// Writes which modules went into which chunk, so scripts/check-chunks.mjs can prove three and gsap
// stay in the landing page's own chunks.
function chunkModules(): Plugin {
  return {
    name: "chunk-modules",
    apply: "build",
    generateBundle(_options, bundle) {
      const chunks = Object.values(bundle)
        .filter((c) => c.type === "chunk")
        .map((c) => ({
          file: c.fileName,
          isEntry: c.isEntry,
          facade: c.facadeModuleId,
          imports: c.imports,
          dynamicImports: c.dynamicImports,
          modules: c.moduleIds,
        }));
      this.emitFile({ type: "asset", fileName: "chunk-modules.json", source: JSON.stringify(chunks, null, 1) });
    },
  };
}

// The SPA calls the API under /api, and the dev server forwards that to FastAPI with the prefix
// removed. The page routes (/cases/:id) and the API routes share paths, so the prefix keeps a
// page refresh from landing on the API. Same origin, so the API needs no CORS.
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
