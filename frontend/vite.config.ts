import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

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
    plugins: [react()],
    server: { port: 5173, proxy },
    preview: { port: 4173, proxy },
    test: {
      environment: "jsdom",
      globals: true,
      setupFiles: ["./src/test/setup.ts"],
    },
  };
});
