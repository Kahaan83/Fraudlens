import { API_BASE } from "../lib/api";

/** True only when the API answers GET /health with JSON `{status: "ok"}` within the timeout.
 *  Vercel's SPA rewrite answers unknown paths with index.html (200), which must not count. */
export async function liveDemoOnline(timeoutMs = 3000): Promise<boolean> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(`${API_BASE}/health`, { signal: controller.signal });
    if (!res.ok || !(res.headers.get("content-type") ?? "").includes("application/json")) return false;
    const body: unknown = await res.json();
    return typeof body === "object" && body !== null && (body as { status?: unknown }).status === "ok";
  } catch {
    return false;
  } finally {
    clearTimeout(timer);
  }
}
