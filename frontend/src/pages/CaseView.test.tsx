import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import type { Role } from "../lib/api";
import { AuthProvider } from "../lib/auth";
import { getAccessToken } from "../lib/supabase";
import { caseDetail } from "../test/caseFixture";
import { me } from "../test/fixtures";
import { server } from "../test/server";
import { CaseView } from "./CaseView";

vi.mock("../lib/supabase", () => ({
  getAccessToken: vi.fn(),
  onAuthChange: vi.fn(() => () => {}),
  signOut: vi.fn(),
}));
// Cytoscape needs a canvas; the graph has its own lazy chunk and is not under test here.
vi.mock("../components/NetworkGraph", () => ({ default: () => <p>network graph</p> }));

/** EventSource stand-in: tests push messages through `emit`. */
class FakeEventSource {
  static last: FakeEventSource | null = null;
  url: string;
  closed = false;
  onmessage: ((e: MessageEvent) => void) | null = null;
  listeners: Record<string, () => void> = {};
  constructor(url: string) { this.url = url; FakeEventSource.last = this; }
  addEventListener(name: string, fn: () => void) { this.listeners[name] = fn; }
  ready() { this.listeners.ready?.(); }
  emit(data: unknown) { this.onmessage?.(new MessageEvent("message", { data: JSON.stringify(data) })); }
  close() { this.closed = true; }
}

function renderCase(role: Role, detail = caseDetail(), from?: string) {
  server.use(
    http.get("*/api/users/me", () => HttpResponse.json(me(role))),
    http.get("*/api/cases/42", () => HttpResponse.json(detail)),
  );
  return render(
    <MemoryRouter initialEntries={[{ pathname: "/cases/42", state: from ? { from } : null }]}>
      <AuthProvider>
        <Routes><Route path="/cases/:id" element={<CaseView />} /></Routes>
      </AuthProvider>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.mocked(getAccessToken).mockResolvedValue("token");
  FakeEventSource.last = null;
  vi.stubGlobal("EventSource", FakeEventSource);
});
afterEach(() => { vi.unstubAllGlobals(); Reflect.deleteProperty(window, "matchMedia"); });

function mockMedia(matches: boolean) {
  window.matchMedia = ((q: string) => ({
    matches, media: q, onchange: null,
    addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {}, dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
}

test("renders citations with clause ids", async () => {
  renderCase("analyst");
  const cite = (await screen.findByText("PMLR2005:R8(2)")).closest("li")!;
  expect(within(cite).getByText(/furnish the information promptly/)).toBeInTheDocument();
  expect(within(cite).getByText("PML (Maintenance of Records) Rules, 2005 · 01 Jul 2005")).toBeInTheDocument();
  expect(screen.getByText("Escalate")).toBeInTheDocument();
});

test("trace lists steps in order", async () => {
  renderCase("analyst");
  await userEvent.click(await screen.findByRole("tab", { name: /Tool trace/ }));
  const rows = within(screen.getByRole("table", { name: "Tool trace" })).getAllByRole("row").slice(1);
  expect(rows.map((r) => within(r).getAllByRole("cell")[1].textContent)).toEqual(["get_account_profile", "get_transactions"]);
});

test("decision buttons hidden for reviewer", async () => {
  renderCase("reviewer");
  await screen.findByText("PMLR2005:R8(2)");
  expect(screen.queryByRole("button", { name: "Approve escalation" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Close with reason" })).not.toBeInTheDocument();
});

test("close requires reason", async () => {
  let sent: unknown = null;
  server.use(http.post("*/api/cases/42/transition", async ({ request }) => {
    sent = await request.json();
    return HttpResponse.json({ ...caseDetail().case, status: "closed", version: 4 });
  }));
  renderCase("analyst");
  await userEvent.click(await screen.findByRole("button", { name: "Close with reason" }));
  const confirm = screen.getByRole("button", { name: "Close case" });
  expect(confirm).toBeDisabled();
  await userEvent.type(screen.getByLabelText("Reason for closing"), "Known payroll pattern");
  expect(confirm).toBeEnabled();
  await userEvent.click(confirm);
  await vi.waitFor(() => expect(sent).toEqual({ action: "approve_close", expected_version: 3, reason: "Known payroll pattern" }));
});

test("shows conflict banner on 409", async () => {
  server.use(http.post("*/api/cases/42/transition", () =>
    HttpResponse.json({ detail: "case 42 is at version 4, not 3", error: "VersionConflict" }, { status: 409 })));
  renderCase("analyst");
  await userEvent.click(await screen.findByRole("button", { name: "Approve escalation" }));
  const banner = await screen.findByRole("alert");
  expect(banner).toHaveTextContent("This case changed since you opened it");
  expect(within(banner).getByRole("button", { name: "Reload case" })).toBeInTheDocument();
});

// Claimed at 19:14, so the stored steps (19:15) belong to the run now going.
function running() {
  return caseDetail({ case: { ...caseDetail().case, status: "investigating", updated_at: "2022-09-08T19:14:00Z" },
    report: null, graph: null, clauses: {} });
}

const failedCase = () => {
  const base = caseDetail();
  return { ...base, case: { ...base.case, status: "investigation_failed" } };
};

test("an analyst can investigate a failed case again", async () => {
  renderCase("analyst", failedCase());
  let sent: unknown;
  server.use(http.post("*/api/cases/42/investigate", async ({ request }) => {
    sent = await request.json();
    server.use(http.get("*/api/cases/42", () => HttpResponse.json({ ...failedCase(), case: { ...failedCase().case, status: "investigating" } })));
    return HttpResponse.json({ case_id: 42, version: 99, queued: true }, { status: 202 });
  }));
  await userEvent.click(await screen.findByRole("button", { name: "Investigate again" }));
  expect(await screen.findByText("Investigating")).toBeInTheDocument();
  expect(sent).toEqual({ expected_version: failedCase().case.version });
  expect(screen.queryByRole("button", { name: "Investigate again" })).not.toBeInTheDocument();
});

test("a failed case someone else already restarted shows the conflict banner", async () => {
  renderCase("analyst", failedCase());
  server.use(http.post("*/api/cases/42/investigate", () => HttpResponse.json({ error: "VersionConflict", detail: "stale" }, { status: 409 })));
  await userEvent.click(await screen.findByRole("button", { name: "Investigate again" }));
  expect(await screen.findByText(/This case changed since you opened it/)).toBeInTheDocument();
});

test("a reviewer cannot restart a failed case", async () => {
  renderCase("reviewer", failedCase());
  expect(await screen.findByText("Decisions are open while a report is ready.")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Investigate again" })).not.toBeInTheDocument();
});

test("appends live step from SSE", async () => {
  renderCase("analyst", running());
  await screen.findByText("Investigating");
  await vi.waitFor(() => expect(FakeEventSource.last).not.toBeNull());
  expect(FakeEventSource.last!.url).toBe("/api/cases/42/events?access_token=token");
  act(() => FakeEventSource.last!.emit({ type: "step", step: 3, tool: "get_network", latency_ms: 2400,
    provider: "groq", model: "llama", is_error: false }));
  await userEvent.click(screen.getByRole("tab", { name: /Tool trace/ }));
  const rows = within(screen.getByRole("table", { name: "Tool trace" })).getAllByRole("row").slice(1);
  expect(rows.map((r) => within(r).getAllByRole("cell")[1].textContent))
    .toEqual(["get_account_profile", "get_transactions", "get_network"]);
});

test("reviewer does not open the event stream", async () => {
  renderCase("reviewer", running());
  await screen.findByText("Investigating");
  await new Promise((r) => setTimeout(r, 50));
  expect(FakeEventSource.last).toBeNull();
});

test("reloads when the run finished before the stream opened", async () => {
  let calls = 0;
  server.use(
    http.get("*/api/users/me", () => HttpResponse.json(me("analyst"))),
    http.get("*/api/cases/42", () => {
      calls += 1;
      return HttpResponse.json(calls === 1 ? running() : caseDetail());
    }),
  );
  render(
    <MemoryRouter initialEntries={["/cases/42"]}>
      <AuthProvider><Routes><Route path="/cases/:id" element={<CaseView />} /></Routes></AuthProvider>
    </MemoryRouter>,
  );
  await vi.waitFor(() => expect(FakeEventSource.last).not.toBeNull());
  act(() => FakeEventSource.last!.ready());
  expect(await screen.findByText("PMLR2005:R8(2)")).toBeInTheDocument();
  expect(FakeEventSource.last!.closed).toBe(true);
});

test("back link returns to the queue with its filter", async () => {
  renderCase("analyst", caseDetail(), "/alerts?status=closed");
  expect(await screen.findByRole("link", { name: "Back to the queue" })).toHaveAttribute("href", "/alerts?status=closed");
});

test("on a phone the case shows the report before the evidence, and the evidence tabs show the DesktopOnly note", async () => {
  mockMedia(true);
  renderCase("analyst");
  const report = await screen.findByRole("region", { name: "Agent report" });
  const note = screen.getByText(/Best on a larger screen: .*transactions.*graph.*KYC.*tool trace/);
  expect(report.compareDocumentPosition(note) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(screen.queryByRole("tablist")).toBeNull();
});

test("on a phone a 409 shows the case-changed banner above the pinned decision bar", async () => {
  mockMedia(true);
  server.use(http.post("*/api/cases/42/transition", () =>
    HttpResponse.json({ detail: "case 42 is at version 4, not 3", error: "VersionConflict" }, { status: 409 })));
  const { container } = renderCase("analyst");
  await userEvent.click(await screen.findByRole("button", { name: "Approve escalation" }));
  const banner = await screen.findByRole("alert");
  const bar = container.querySelector(".decide")!;
  expect(banner).toHaveTextContent("This case changed since you opened it");
  expect(bar.contains(banner)).toBe(false);
  expect(container.contains(banner)).toBe(true);
  expect(banner.compareDocumentPosition(bar) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});

test("the agent-recommends line is visible on a phone", async () => {
  mockMedia(true);
  renderCase("analyst");
  expect(await screen.findByText(/The agent recommends\. You decide/)).toBeVisible();
});
