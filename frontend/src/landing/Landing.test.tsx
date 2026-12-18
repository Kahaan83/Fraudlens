import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { MemoryRouter } from "react-router-dom";

import { AppRoutes } from "../App";
import { getAccessToken } from "../lib/supabase";
import { me } from "../test/fixtures";
import { server } from "../test/server";
import { liveDemoOnline } from "./liveDemo";
import { BEATS, STORY } from "./story";

vi.mock("../lib/supabase", () => ({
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

function signedOut() {
  vi.mocked(getAccessToken).mockResolvedValue(null);
}

function signedIn(role: "analyst" | "reviewer") {
  vi.mocked(getAccessToken).mockResolvedValue("token");
  server.use(
    http.get("*/api/users/me", () => HttpResponse.json(me(role))),
    http.get("*/api/alerts", () => HttpResponse.json({ items: [], next_cursor: null })),
    http.get("*/api/str", () => HttpResponse.json({ items: [], next_cursor: null })),
  );
}

test("shows the landing page at / when signed out", async () => {
  signedOut();
  renderAt("/");
  expect(await screen.findByRole("heading", { name: BEATS[0].title })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "See it work" })).toBeInTheDocument();
});

test("has four beats, each with a title", async () => {
  signedOut();
  renderAt("/");
  await screen.findByRole("heading", { name: BEATS[0].title });
  expect(BEATS.map((b) => b.id)).toEqual(["catch", "investigate", "report", "decide"]);
  for (const beat of BEATS) {
    expect(screen.getByRole("heading", { name: beat.title })).toBeInTheDocument();
  }
});

test("shows the four stills in jsdom", async () => {
  // jsdom has no WebGL, so the scroll story falls back to the still frames, text and all.
  signedOut();
  renderAt("/");
  expect(await screen.findByTestId("story-stills")).toBeInTheDocument();
  for (const beat of BEATS) {
    expect(screen.getByRole("heading", { name: beat.title })).toBeVisible();
  }
});

test("sends a signed-in user from / to their role home", async () => {
  signedIn("analyst");
  const first = renderAt("/");
  expect(await screen.findByRole("heading", { name: "Alert queue" })).toBeInTheDocument();
  first.unmount();

  signedIn("reviewer");
  renderAt("/");
  expect(await screen.findByRole("heading", { name: /STR/ })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: BEATS[0].title })).not.toBeInTheDocument();
});

test("shows the landing page at /about when signed in", async () => {
  signedIn("analyst");
  renderAt("/about");
  expect(await screen.findByRole("heading", { name: BEATS[0].title })).toBeInTheDocument();
});

test("See it work goes to /login when the demo is online", async () => {
  signedOut();
  server.use(http.get("*/api/health", () => HttpResponse.json({ status: "ok" })));
  renderAt("/");
  await userEvent.click(await screen.findByRole("button", { name: "See it work" }));
  expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
});

test("See it work says the live demo is offline when health fails", async () => {
  signedOut();
  server.use(http.get("*/api/health", () => HttpResponse.error()));
  renderAt("/");
  await userEvent.click(await screen.findByRole("button", { name: "See it work" }));
  expect(await screen.findByText(/The live demo is offline/)).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Sign in" })).not.toBeInTheDocument();
  expect(screen.getByRole("heading", { name: BEATS[0].title })).toBeInTheDocument();
});

test("every step in the story has a tool and seconds from STORY", async () => {
  signedOut();
  renderAt("/");
  const list = await screen.findByRole("list", { name: "Agent steps" });
  const items = within(list).getAllByRole("listitem");
  expect(items).toHaveLength(STORY.steps.length);
  STORY.steps.forEach((step, i) => {
    expect(within(items[i]).getByText(step.tool)).toBeInTheDocument();
    expect(within(items[i]).getByText(`${step.seconds.toFixed(1)} s`)).toBeInTheDocument();
  });
});

test("says the data is synthetic", async () => {
  signedOut();
  renderAt("/");
  expect(await screen.findByText(/IBM AML HI-Small/)).toBeInTheDocument();
});

test("an auth error at / goes to /login, not the landing page", async () => {
  vi.mocked(getAccessToken).mockResolvedValue("token");
  server.use(http.get("*/api/users/me", () => HttpResponse.json({ detail: "boom" }, { status: 500 })));
  renderAt("/");
  expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: BEATS[0].title })).not.toBeInTheDocument();
});

test("See it work says offline when health returns 500", async () => {
  signedOut();
  server.use(http.get("*/api/health", () => new HttpResponse(null, { status: 500 })));
  renderAt("/");
  await userEvent.click(await screen.findByRole("button", { name: "See it work" }));
  expect(await screen.findByText(/The live demo is offline/)).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Sign in" })).not.toBeInTheDocument();
});

test("liveDemoOnline is false when health never answers within the timeout", async () => {
  server.use(http.get("*/api/health", () => new Promise(() => {})));
  expect(await liveDemoOnline(50)).toBe(false);
});
