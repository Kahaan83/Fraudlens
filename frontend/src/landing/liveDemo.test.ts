import { http, HttpResponse } from "msw";

import { server } from "../test/server";
import { liveDemoOnline } from "./liveDemo";

test("an HTML 200 (the SPA rewrite answering /api/health) is offline", async () => {
  server.use(http.get("*/api/health", () => new HttpResponse("<!doctype html><html></html>", { headers: { "content-type": "text/html" } })));
  expect(await liveDemoOnline()).toBe(false);
});

test("a JSON body with status ok is online", async () => {
  server.use(http.get("*/api/health", () => HttpResponse.json({ status: "ok", db: false, redis: false })));
  expect(await liveDemoOnline()).toBe(true);
});

test("a JSON body without status ok is offline", async () => {
  server.use(http.get("*/api/health", () => HttpResponse.json({ status: "degraded" })));
  expect(await liveDemoOnline()).toBe(false);
});
