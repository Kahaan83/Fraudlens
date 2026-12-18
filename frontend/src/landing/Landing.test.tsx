import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { MemoryRouter } from "react-router-dom";

import { AppRoutes } from "../App";
import { getAccessToken } from "../lib/supabase";
import { me } from "../test/fixtures";
import { server } from "../test/server";
import { liveDemoOnline } from "./liveDemo";
import { BEATS, RESULTS, STORY } from "./story";

vi.mock("../lib/supabase", () => ({
  getAccessToken: vi.fn(),
  onAuthChange: vi.fn(() => () => {}),
  signIn: vi.fn(),
  signOut: vi.fn(),
}));

// Load the lazy landing chunk once up front: a cold import under a full parallel run can outlast
// findBy's one-second wait in the first test.
beforeAll(async () => {
  await import("./Landing");
});

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AppRoutes />
    </MemoryRouter>,
  );
}

/** The header's button; the closing section has a second one with the same label. */
async function topSeeItWork() {
  return (await screen.findAllByRole("button", { name: "See it work" }))[0];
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
  expect(await topSeeItWork()).toBeInTheDocument();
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
  await userEvent.click(await topSeeItWork());
  expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
});

test("See it work says the live demo is offline when health fails", async () => {
  signedOut();
  server.use(http.get("*/api/health", () => HttpResponse.error()));
  renderAt("/");
  await userEvent.click(await topSeeItWork());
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

test("the page says the data is synthetic", async () => {
  signedOut();
  renderAt("/");
  expect(await screen.findByText(/Synthetic data: IBM AML HI-Small/)).toBeInTheDocument();
});

test("the h1 names the category and the buyer", async () => {
  signedOut();
  renderAt("/");
  expect(await screen.findByRole("heading", { level: 1, name: "AML investigation for Indian banks" })).toBeInTheDocument();
});

test("Results shows AP 0.450 from the model card and no other figure when no eval run is committed", async () => {
  signedOut();
  renderAt("/");
  expect(RESULTS.evalRun).toBeNull();
  const results = await screen.findByRole("region", { name: "Detection results on held-out data" });
  expect(results.textContent?.match(/\d[\d.,]*/g)).toEqual(["0.450"]);
});

test("Guardrails names four-eyes sign-off, the audit chain and clause-level citations", async () => {
  signedOut();
  renderAt("/");
  const guardrails = await screen.findByRole("region", { name: /Guardrails/ });
  expect(within(guardrails).getByText("Four-eyes STR sign-off")).toBeInTheDocument();
  expect(within(guardrails).getByText(/verify the audit chain/)).toBeInTheDocument();
  expect(within(guardrails).getByText("Clause-level citations")).toBeInTheDocument();
});

test("amounts show a currency code, not the currency's name", async () => {
  signedOut();
  renderAt("/");
  await screen.findByRole("heading", { level: 1, name: /AML investigation/ });
  expect(screen.queryByText(/US Dollar/)).not.toBeInTheDocument();
  expect(screen.getAllByText(/15,362\.86 USD/).length).toBeGreaterThan(0);
});

test("See it work in the closing section says offline beside it", async () => {
  signedOut();
  server.use(http.get("*/api/health", () => HttpResponse.error()));
  renderAt("/");
  const close = await screen.findByRole("region", { name: /in the live app/ });
  await userEvent.click(within(close).getByRole("button", { name: "See it work" }));
  expect(await within(close).findByText(/The live demo is offline/)).toBeInTheDocument();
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
  await userEvent.click(await topSeeItWork());
  expect(await screen.findByText(/The live demo is offline/)).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Sign in" })).not.toBeInTheDocument();
});

test("liveDemoOnline is false when health never answers within the timeout", async () => {
  server.use(http.get("*/api/health", () => new Promise(() => {})));
  expect(await liveDemoOnline(50)).toBe(false);
});

test("while the live demo is being checked, the status region says so", async () => {
  signedOut();
  let answer: () => void = () => {};
  server.use(
    http.get("*/api/health", async () => {
      await new Promise<void>((resolve) => { answer = resolve; });
      return HttpResponse.json({ status: "ok" });
    }),
  );
  renderAt("/");
  const button = await topSeeItWork();
  await userEvent.click(button);
  const [topStatus] = screen.getAllByRole("status");
  expect(topStatus).toHaveTextContent("Checking the live demo…");
  expect(button).toBeDisabled();
  answer();
  expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
});

test("the sign-off on the page is labelled illustrative, at the decide beat and under the phone", async () => {
  signedOut();
  renderAt("/");
  await screen.findByRole("heading", { level: 1, name: /AML investigation/ });
  expect(screen.getAllByText(/sign-off is illustrative: case 1 has no recorded decision/i).length).toBeGreaterThan(0);
  const phone = await screen.findByRole("region", { name: /STR sign-off on the reviewer's phone/ });
  expect(within(phone).getByText(/Illustrative sign-off on case 1's figures/)).toBeInTheDocument();
});
