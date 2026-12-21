import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { MemoryRouter, Route, Routes, useParams } from "react-router-dom";

import type { Schemas } from "../lib/api";
import { getAccessToken } from "../lib/supabase";
import { server } from "../test/server";
import { AlertQueue } from "./AlertQueue";

vi.mock("../lib/supabase", () => ({ getAccessToken: vi.fn() }));

type Alert = Schemas["AlertOut"];

function alert(over: Partial<Alert>): Alert {
  return {
    id: 1, transaction_id: "TX-1", ts: "2022-09-08T19:17:00Z", score: 0.5, rule_ids: [],
    model_version: "gbm-v1", case_id: null, case_status: "new", typology: null, ...over,
  };
}

const READY = alert({ id: 7, transaction_id: "TX-0007", score: 0.97, rule_ids: ["R1", "R3"],
  case_id: 42, case_status: "report_ready", typology: "FAN-OUT" });
const FRESH = alert({ id: 9, transaction_id: "TX-0009", score: 0.81, case_status: "new" });

function CaseStub() {
  return <h1>Case page {useParams().id}</h1>;
}

function renderQueue(path = "/alerts") {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/alerts" element={<AlertQueue />} />
        <Route path="/cases/:id" element={<CaseStub />} />
      </Routes>
    </MemoryRouter>,
  );
}

function mockMedia(matches: boolean) {
  window.matchMedia = ((q: string) => ({
    matches, media: q, onchange: null,
    addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {}, dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
}

beforeEach(() => vi.mocked(getAccessToken).mockResolvedValue("token"));
afterEach(() => { Reflect.deleteProperty(window, "matchMedia"); });

test("shows alerts from API", async () => {
  server.use(http.get("*/api/alerts", () => HttpResponse.json({ items: [READY, FRESH], next_cursor: null })));
  renderQueue();
  const row = (await screen.findByText("TX-0007")).closest("tr")!;
  expect(within(row).getByText("0.97")).toBeInTheDocument();
  expect(within(row).getByText("R1")).toBeInTheDocument();
  expect(within(row).getByText("Fan-out")).toBeInTheDocument();
  expect(within(row).getByText("Report ready")).toBeInTheDocument();
  // ts is UTC; the queue shows India time.
  expect(within(row).getByText("09 Sep 2022, 00:47")).toBeInTheDocument();
  const fresh = screen.getByText("TX-0009").closest("tr")!;
  expect(within(fresh).getByText("Model")).toBeInTheDocument();
  expect(within(fresh).getByText("New")).toBeInTheDocument();
});

test("filters by status", async () => {
  const asked: (string | null)[] = [];
  server.use(http.get("*/api/alerts", ({ request }) => {
    const status = new URL(request.url).searchParams.get("status");
    asked.push(status);
    return HttpResponse.json({ items: status === "report_ready" ? [READY] : [READY, FRESH], next_cursor: null });
  }));
  renderQueue();
  await screen.findByText("TX-0009");
  await userEvent.click(screen.getByRole("button", { name: "Report ready" }));
  expect(await screen.findByRole("button", { name: "Report ready", pressed: true })).toBeInTheDocument();
  await vi.waitFor(() => expect(screen.queryByText("TX-0009")).not.toBeInTheDocument());
  expect(asked).toEqual([null, "report_ready"]);
});

test("navigates to case on row click", async () => {
  server.use(http.get("*/api/alerts", () => HttpResponse.json({ items: [READY, FRESH], next_cursor: null })));
  renderQueue();
  await userEvent.click(await screen.findByText("TX-0007"));
  expect(await screen.findByRole("heading", { name: "Case page 42" })).toBeInTheDocument();
});

test("an alert with no case yet is not a link", async () => {
  server.use(http.get("*/api/alerts", () => HttpResponse.json({ items: [FRESH], next_cursor: null })));
  renderQueue();
  const row = (await screen.findByText("TX-0009")).closest("tr")!;
  expect(within(row).queryByRole("link")).not.toBeInTheDocument();
  expect(within(row).getByText("No case yet")).toBeInTheDocument();
});

test("loads the next page with the cursor", async () => {
  server.use(http.get("*/api/alerts", ({ request }) => {
    const cursor = new URL(request.url).searchParams.get("cursor");
    return HttpResponse.json(cursor === "0.97:7"
      ? { items: [FRESH], next_cursor: null }
      : { items: [READY], next_cursor: "0.97:7" });
  }));
  renderQueue();
  await userEvent.click(await screen.findByRole("button", { name: "Load more alerts" }));
  expect(await screen.findByText("TX-0009")).toBeInTheDocument();
  expect(screen.getByText("TX-0007")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Load more alerts" })).not.toBeInTheDocument();
});

test("says so when there are no alerts", async () => {
  server.use(http.get("*/api/alerts", () => HttpResponse.json({ items: [], next_cursor: null })));
  renderQueue("/alerts?status=closed");
  expect(await screen.findByText("No alerts with this status.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Closed", pressed: true })).toBeInTheDocument();
});

test("shows the error and retries", async () => {
  let calls = 0;
  server.use(http.get("*/api/alerts", () => {
    calls += 1;
    return calls === 1
      ? HttpResponse.json({ detail: "database down" }, { status: 503 })
      : HttpResponse.json({ items: [READY], next_cursor: null });
  }));
  renderQueue();
  expect(await screen.findByRole("alert")).toHaveTextContent("database down");
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("TX-0007")).toBeInTheDocument();
});

test("on a phone each alert is a card with score, rule ids and status word in that order", async () => {
  mockMedia(true);
  server.use(http.get("*/api/alerts", () => HttpResponse.json({ items: [READY, FRESH], next_cursor: null })));
  const { container } = renderQueue();
  await screen.findByText("TX-0007");
  expect(container.querySelector("table")).toBeNull();
  const card = screen.getByText("TX-0007").closest("li")!;
  const score = within(card).getByText("0.97");
  const rule = within(card).getByText("R1");
  const status = within(card).getByText("Report ready");
  const before = (a: Node, b: Node) => Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
  expect(before(score, rule)).toBe(true);
  expect(before(rule, status)).toBe(true);
  expect(within(card).getByRole("link", { name: "Case 42" })).toBeInTheDocument();
});

test("on a phone the filters sit behind a Filters button", async () => {
  mockMedia(true);
  server.use(http.get("*/api/alerts", () => HttpResponse.json({ items: [READY], next_cursor: null })));
  renderQueue();
  await screen.findByText("TX-0007");
  const toggle = screen.getByRole("button", { name: "Filters" });
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  expect(screen.queryByRole("group", { name: "Filter by status" })).toBeNull();
  await userEvent.click(toggle);
  expect(toggle).toHaveAttribute("aria-expanded", "true");
  expect(screen.getByRole("group", { name: "Filter by status" })).toBeInTheDocument();
});

test("tags Indian-dataset alerts and shows no score for them", async () => {
  const INDIA = alert({ id: 11, transaction_id: "TX-IN-11", score: null, rule_ids: ["IN-M1"],
    model_version: "fl-india-rules-v1", dataset: "india", typology: "MULE" });
  server.use(http.get("*/api/alerts", () => HttpResponse.json({ items: [READY, INDIA], next_cursor: null })));
  renderQueue();
  const row = (await screen.findByText("TX-IN-11")).closest("tr")!;
  expect(within(row).getByText("India")).toBeInTheDocument();
  expect(within(row).getByText("IN-M1")).toBeInTheDocument();
  expect(within(row).getByText("Mule")).toBeInTheDocument();
  const ibm = (await screen.findByText("TX-0007")).closest("tr")!;
  expect(within(ibm).queryByText("India")).not.toBeInTheDocument();
});
