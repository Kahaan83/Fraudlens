import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { MemoryRouter } from "react-router-dom";

import type { Role, Schemas } from "../lib/api";
import { AuthProvider } from "../lib/auth";
import { getAccessToken } from "../lib/supabase";
import { me } from "../test/fixtures";
import { server } from "../test/server";
import { Holds } from "./Holds";

vi.mock("../lib/supabase", () => ({
  getAccessToken: vi.fn(),
  onAuthChange: vi.fn(() => () => {}),
  signOut: vi.fn(),
}));

type Hold = Schemas["HoldOut"];
// The demo clock is four days ahead of real time: countdowns must use it, not the laptop's clock.
const DEMO_NOW = "2026-12-20T00:00:00Z";
const plus = (hours: number) => new Date(Date.parse(DEMO_NOW) + hours * 3_600_000).toISOString();

function hold(over: Partial<Hold>): Hold {
  return {
    id: 1, case_id: 42, account_key: "8000ABC10", state: "proposed", version: 1,
    proposed_by: "00000000-0000-4000-8000-000000000001", approved_by: null, placed_at: null, notified_at: null,
    explanation_due: null, explanation_at: null, explanation: null, decision_due: null, decision: null,
    decision_reason: null, referred_at: null, release_due: null, released_at: null, retain_until: null,
    created_at: plus(-48), ...over,
  };
}

function serve(holds: Hold[], next: Record<number, Record<string, string>>) {
  server.use(
    http.get("*/api/holds", () => HttpResponse.json(holds)),
    http.get("*/api/holds/:id", ({ params }) => {
      const h = holds.find((x) => String(x.id) === params.id)!;
      return HttpResponse.json({ hold: h, events: [], next_events: next[h.id] ?? {}, now: DEMO_NOW });
    }),
  );
}

function renderBoard(role: Role) {
  server.use(http.get("*/api/users/me", () => HttpResponse.json(me(role))));
  return render(<MemoryRouter><AuthProvider><Holds /></AuthProvider></MemoryRouter>);
}

function mockMedia(matches: boolean) {
  window.matchMedia = ((q: string) => ({
    matches, media: q, onchange: null,
    addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {}, dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
}

beforeEach(() => vi.mocked(getAccessToken).mockResolvedValue("token"));
afterEach(() => { vi.unstubAllGlobals(); Reflect.deleteProperty(window, "matchMedia"); });

const DECIDING = hold({ id: 3, state: "under_decision", decision_due: plus(100), explanation_at: plus(-68) });
const REFER_OR_RELEASE = { decide_release: "reviewer", decide_refer: "reviewer" };

test("shows only events allowed for role", async () => {
  serve([DECIDING], { 3: REFER_OR_RELEASE });
  renderBoard("analyst");
  const card = (await screen.findByText("8000ABC10")).closest("article")!;
  expect(within(card).queryByRole("button", { name: "Refer to NCRP" })).not.toBeInTheDocument();
  expect(within(card).getByText("Waiting for a reviewer: Decide to release or Refer to NCRP.")).toBeInTheDocument();
});

test("a reviewer gets the events the state allows", async () => {
  serve([DECIDING], { 3: REFER_OR_RELEASE });
  renderBoard("reviewer");
  const card = (await screen.findByText("8000ABC10")).closest("article")!;
  expect(within(card).getByRole("button", { name: "Refer to NCRP" })).toBeInTheDocument();
  expect(within(card).getByRole("button", { name: "Decide to release" })).toBeInTheDocument();
  expect(within(card).queryByRole("button", { name: "Approve hold" })).not.toBeInTheDocument();
});

test("countdown uses demo clock offset", async () => {
  serve([hold({ id: 2, state: "awaiting_explanation", explanation_due: plus(30), notified_at: plus(-138) })], {});
  renderBoard("analyst");
  const card = (await screen.findByText("8000ABC10")).closest("article")!;
  // 30 h after demo now; on the real clock it would be over four days away.
  expect(within(card).getByText("1 d 6 h left")).toBeInTheDocument();
  expect(within(card).getByText("Due soon")).toBeInTheDocument();
});

test("cards are grouped by state", async () => {
  serve([hold({ id: 1 }), DECIDING, hold({ id: 4, account_key: "8000DEF40", state: "proposed" })], {});
  renderBoard("admin");
  const proposed = await screen.findByRole("region", { name: "Proposed" });
  expect(within(proposed).getAllByRole("article")).toHaveLength(2);
  expect(within(screen.getByRole("region", { name: "Under decision" })).getAllByRole("article")).toHaveLength(1);
});

test("an event needing a reason sends it with the version", async () => {
  let sent: unknown = null;
  serve([DECIDING], { 3: REFER_OR_RELEASE });
  server.use(http.post("*/api/holds/3/events", async ({ request }) => {
    sent = await request.json();
    return HttpResponse.json({ ...DECIDING, state: "referred_ncrp", version: 2 });
  }));
  renderBoard("reviewer");
  await userEvent.click(await screen.findByRole("button", { name: "Refer to NCRP" }));
  const confirm = screen.getByRole("button", { name: "Confirm: Refer to NCRP" });
  expect(confirm).toBeDisabled();
  await userEvent.type(screen.getByLabelText("Reason"), "Explanation does not match the credits");
  await userEvent.click(confirm);
  await vi.waitFor(() => expect(sent).toEqual({ event: "decide_refer", expected_version: 1,
    payload: { reason: "Explanation does not match the credits" } }));
});

test("referred holds link to the NCRP pack", async () => {
  serve([hold({ id: 5, state: "referred_ncrp", referred_at: plus(-24), release_due: plus(720) })], {});
  server.use(http.get("*/api/holds/5/ncrp.html", () => new HttpResponse("<h1>NCRP</h1>", { headers: { "Content-Type": "text/html" } })));
  const open = vi.fn(() => ({}) as Window);
  vi.stubGlobal("open", open);
  URL.createObjectURL = vi.fn(() => "blob:ncrp-5");
  URL.revokeObjectURL = vi.fn();
  renderBoard("analyst");
  await userEvent.click(await screen.findByRole("button", { name: "Open NCRP pack" }));
  await vi.waitFor(() => expect(open).toHaveBeenCalledWith("blob:ncrp-5", "_blank"));
});

test("a released hold offers the NCRP pack only if it was referred", async () => {
  serve([hold({ id: 8, state: "released", released_at: plus(-24) }),
    hold({ id: 9, account_key: "8000REF90", state: "released", referred_at: plus(-800), released_at: plus(-24) })], {});
  renderBoard("analyst");
  const direct = (await screen.findByText("8000ABC10")).closest("article")!;
  expect(within(direct).queryByRole("button", { name: "Open NCRP pack" })).not.toBeInTheDocument();
  const referred = screen.getByText("8000REF90").closest("article")!;
  expect(within(referred).getByRole("button", { name: "Open NCRP pack" })).toBeInTheDocument();
});

test("release stays disabled until the release date on the demo clock", async () => {
  serve([hold({ id: 6, state: "referred_ncrp", referred_at: plus(-24), release_due: plus(720) }),
    hold({ id: 7, account_key: "8000DUE70", state: "release_due", referred_at: plus(-800), release_due: plus(-56) })],
  { 6: { release: "reviewer" }, 7: { release: "reviewer" } });
  renderBoard("reviewer");
  const early = (await screen.findByText("8000ABC10")).closest("article")!;
  expect(within(early).getByRole("button", { name: "Release hold" })).toBeDisabled();
  const due = screen.getByText("8000DUE70").closest("article")!;
  expect(within(due).getByRole("button", { name: "Release hold" })).toBeEnabled();
});

test("on a phone each hold card shows its deadline clock first, with a tone word", async () => {
  mockMedia(true);
  serve([hold({ id: 2, state: "awaiting_explanation", explanation_due: plus(30), notified_at: plus(-138) })],
    { 2: { record_explanation: "analyst" } });
  renderBoard("analyst");
  const card = (await screen.findByText("8000ABC10")).closest("article")!;
  const tone = within(card).getByText("Due soon");
  const before = (a: Node, b: Node) => Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
  expect(before(tone, screen.getByText("8000ABC10"))).toBe(true);
  expect(within(card).getByText("1 d 6 h left")).toBeInTheDocument();
  expect(within(card).getByRole("button", { name: "Record explanation" })).toBeInTheDocument();
  expect(within(card).queryByRole("button", { name: "Archive" })).not.toBeInTheDocument();
});
