import { render, screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { MemoryRouter } from "react-router-dom";

import { AppRoutes } from "./App";
import { getAccessToken } from "./lib/supabase";
import { me } from "./test/fixtures";
import { server } from "./test/server";

vi.mock("./lib/supabase", () => ({
  getAccessToken: vi.fn(),
  onAuthChange: vi.fn(() => () => {}),
  signIn: vi.fn(),
  signOut: vi.fn(),
}));

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AppRoutes />
    </MemoryRouter>,
  );
}

test("renders login when signed out", async () => {
  vi.mocked(getAccessToken).mockResolvedValue(null);
  renderAt("/alerts");
  expect(await screen.findByRole("heading", { name: "Sign in" }, { timeout: 8000 })).toBeInTheDocument();
});

test("redirects analyst away from /admin", async () => {
  vi.mocked(getAccessToken).mockResolvedValue("token");
  server.use(
    http.get("*/api/users/me", () => HttpResponse.json(me("analyst"))),
    http.get("*/api/alerts", () => HttpResponse.json({ items: [], next_cursor: null })),
  );
  renderAt("/admin");
  expect(await screen.findByRole("heading", { name: "Alert queue" })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Admin" })).not.toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "Admin" })).not.toBeInTheDocument();
});

test("sends a reviewer home to the STR queue", async () => {
  vi.mocked(getAccessToken).mockResolvedValue("token");
  server.use(
    http.get("*/api/users/me", () => HttpResponse.json(me("reviewer"))),
    http.get("*/api/str", () => HttpResponse.json([])),
  );
  renderAt("/");
  expect(await screen.findByRole("heading", { name: "STR review" })).toBeInTheDocument();
});

test("explains a missing FraudLens account instead of looping to login", async () => {
  vi.mocked(getAccessToken).mockResolvedValue("token");
  server.use(http.get("*/api/users/me", () => HttpResponse.json({ detail: "no account" }, { status: 403 })));
  renderAt("/alerts");
  expect(await screen.findByRole("heading", { name: "No FraudLens account" })).toBeInTheDocument();
});

test("shows the public home page, not sign-in, when a stored session meets an unreachable API", async () => {
  // The public site on Vercel has no API behind it; a visitor left signed in must still get the home page.
  vi.mocked(getAccessToken).mockResolvedValue("token");
  server.use(http.get("*/api/users/me", () => HttpResponse.error()));
  renderAt("/");
  expect(
    await screen.findByRole("heading", { name: "The AML investigator that shows its work." }, { timeout: 8000 }),
  ).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Sign in" })).not.toBeInTheDocument();
});
