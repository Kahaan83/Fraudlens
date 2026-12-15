import { getAccessToken } from "./supabase";
import type { components } from "./types.gen";

export type Schemas = components["schemas"];
export type Me = Schemas["UserOut"];
export type Role = Me["role"];

/** Every API path is under this prefix; the dev server forwards it to FastAPI. */
export const API_BASE = "/api";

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

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  const token = await getAccessToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";

  const response = await fetch(new URL(API_BASE + path, window.location.origin), {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await response.text();
  const data: unknown = text ? JSON.parse(text) : undefined;
  if (!response.ok) {
    const fields = (data ?? {}) as { detail?: unknown; error?: unknown };
    const detail = typeof fields.detail === "string" ? fields.detail : response.statusText;
    const error = typeof fields.error === "string" ? fields.error : null;
    throw new ApiError(response.status, detail, error);
  }
  return data as T;
}

export const api = {
  get: <T>(path: string) => request<T>("GET", path),
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, body),
  patch: <T>(path: string, body?: unknown) => request<T>("PATCH", path, body),
};
