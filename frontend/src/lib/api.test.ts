import { http, HttpResponse } from "msw";

import { server } from "../test/server";
import { api, ApiError } from "./api";

vi.mock("./supabase", () => ({ getAccessToken: vi.fn(async () => "token-123") }));

test("api client sends bearer token", async () => {
  let authorization: string | null = null;
  server.use(
    http.get("*/api/users/me", ({ request }) => {
      authorization = request.headers.get("Authorization");
      return HttpResponse.json({ ok: true });
    }),
  );

  await expect(api.get("/users/me")).resolves.toEqual({ ok: true });
  expect(authorization).toBe("Bearer token-123");
});

test("api errors keep status, detail and the workflow error name", async () => {
  server.use(
    http.post("*/api/cases/7/transition", () =>
      HttpResponse.json({ detail: "case changed", error: "VersionConflict" }, { status: 409 }),
    ),
  );

  const failure = await api.post("/cases/7/transition", {}).catch((err: unknown) => err);
  expect(failure).toBeInstanceOf(ApiError);
  expect(failure).toMatchObject({ status: 409, detail: "case changed", error: "VersionConflict" });
});

test("identical GETs in flight share one request, later ones fetch again", async () => {
  let calls = 0;
  server.use(http.get("*/api/alerts", () => { calls += 1; return HttpResponse.json({ n: calls }); }));
  const [a, b] = await Promise.all([api.get("/alerts"), api.get("/alerts")]);
  expect(calls).toBe(1);
  expect(a).toEqual(b);
  await api.get("/alerts");
  expect(calls).toBe(2);
});

describe("API_BASE", () => {
  afterEach(() => { vi.unstubAllEnvs(); vi.resetModules(); });

  test("defaults to the /api prefix the dev server forwards", async () => {
    vi.stubEnv("VITE_API_BASE", "");
    vi.resetModules();
    expect((await import("./api")).API_BASE).toBe("/api");
  });

  test("uses VITE_API_BASE when set", async () => {
    vi.stubEnv("VITE_API_BASE", "https://tunnel.example.com");
    vi.resetModules();
    const fresh = await import("./api");
    expect(fresh.API_BASE).toBe("https://tunnel.example.com");
    let url = "";
    server.use(http.get("https://tunnel.example.com/users/me", ({ request }) => {
      url = request.url;
      return HttpResponse.json({ ok: true });
    }));
    await fresh.api.get("/users/me");
    expect(url).toBe("https://tunnel.example.com/users/me");
  });

  test("drops trailing slashes so paths do not get a double slash", async () => {
    vi.stubEnv("VITE_API_BASE", "https://tunnel.example.com//");
    vi.resetModules();
    expect((await import("./api")).API_BASE).toBe("https://tunnel.example.com");
  });
});
