import { getAccessToken } from "./supabase";
import type { components } from "./types.gen";

export type Schemas = components["schemas"];
export type Me = Schemas["UserOut"];
export type Role = Me["role"];

/** Every API path is under this prefix; the dev server forwards it to FastAPI. The deployed build sets
 *  VITE_API_BASE to the API's absolute URL with no
 *  `/api` and no trailing slash (a trailing slash is dropped here anyway). */
export const API_BASE = (import.meta.env.VITE_API_BASE as string | undefined)?.trim().replace(/\/+$/, "") || "/api";

/** A non-2xx answer. `error` is the workflow error name (VersionConflict, FourEyesViolation...). */
export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;
  readonly error: string | null;

  constructor(status: number, detail: string, error: string | null) {
    super(`${status}: ${detail}`);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.error = error;
  }
}

async function send(method: string, path: string, body: unknown, accept: string): Promise<Response> {
  const headers: Record<string, string> = { Accept: accept };
  const token = await getAccessToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";

  const response = await fetch(new URL(API_BASE + path, window.location.origin), {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    const text = await response.text();
    let data: unknown;
    try { data = text ? JSON.parse(text) : undefined; } catch { data = undefined; }
    const fields = (data ?? {}) as { detail?: unknown; error?: unknown };
    const detail = typeof fields.detail === "string" ? fields.detail : response.statusText;
    const error = typeof fields.error === "string" ? fields.error : null;
    throw new ApiError(response.status, detail, error);
  }
  return response;
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const text = await (await send(method, path, body, "application/json")).text();
  return (text ? JSON.parse(text) : undefined) as T;
}

// Identical GETs in flight at once share one request. Pages and the auth provider ask for the same
// path together (and React's dev StrictMode runs every effect twice); the browser sends a second
// identical request only after the first finishes, so duplicates doubled the wait.
const inFlight = new Map<string, Promise<unknown>>();

function get<T>(path: string): Promise<T> {
  let pending = inFlight.get(path) as Promise<T> | undefined;
  if (!pending) {
    pending = request<T>("GET", path).finally(() => inFlight.delete(path));
    inFlight.set(path, pending);
  }
  return pending;
}

export const api = {
  get,
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, body),
  patch: <T>(path: string, body?: unknown) => request<T>("PATCH", path, body),
  /** A server-rendered page (the printable STR), fetched with the token like any other call. */
  html: async (path: string) => (await send("GET", path, undefined, "text/html")).text(),
};
