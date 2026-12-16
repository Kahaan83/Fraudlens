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
