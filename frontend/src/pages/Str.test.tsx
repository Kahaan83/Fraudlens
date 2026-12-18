import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import type { Role, Schemas } from "../lib/api";
import { AuthProvider } from "../lib/auth";
import { getAccessToken } from "../lib/supabase";
import { me } from "../test/fixtures";
import { server } from "../test/server";
import { StrDetail } from "./StrDetail";
import { StrQueue } from "./StrQueue";

vi.mock("../lib/supabase", () => ({
  getAccessToken: vi.fn(),
  onAuthChange: vi.fn(() => () => {}),
  signOut: vi.fn(),
}));

type StrOut = Schemas["StrOut"];

function summary(over: Partial<Schemas["StrSummary"]> = {}): Schemas["StrSummary"] {
  return { id: 5, case_id: 42, status: "draft", prepared_by: "analyst@example.test", signed_off_by: null,
    created_at: "2022-09-08T19:30:00Z", case_version: 4, ...over };
}

function strOut(over: Partial<StrOut> = {}): StrOut {
  return {
    ...summary(),
    body: {
      case_id: 42, alert_id: 7, report_id: 11,
      reporting_entity: { name: "Demo Bank", registration_no: "FIU-REG-1" },
      principal_officer: { name: "P. Officer", designation: "Principal Officer", contact: "po@bank.example" },
      subject_accounts: [{ account_key: "8000ABC10", role: "subject" }, { account_key: "8000XYZ20", role: "linked" }],
      transactions: [{ reference: "TX-0007", ts: "2022-09-09T10:15:00", description: "9,800 USD to 8000XYZ20" }],
      grounds_of_suspicion: "Fourteen small credits gathered and forwarded within an hour.",
      typology: "FAN-IN", typology_rationale: "Many small inbound credits gathered then moved on.",
      citations: [{ clause_id: "PMLR2005:R8(2)", quote: "furnish the information promptly", supports: "STR timing" }],
      filing_timing: "Within 7 working days of the conclusion that the transaction is suspicious.",
      prepared_by: "analyst@example.test", prepared_at: "2022-09-08T19:30:00Z",
      source: "agent_report", disclaimer: "Draft for review. Not filed.",
    },
    ...over,
  };
}

function renderAt(path: string, role: Role) {
  server.use(http.get("*/api/users/me", () => HttpResponse.json(me(role))));
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <Routes>
          <Route path="/str" element={<StrQueue />} />
          <Route path="/str/:id" element={<StrDetail />} />
        </Routes>
      </AuthProvider>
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
afterEach(() => { vi.unstubAllGlobals(); Reflect.deleteProperty(window, "matchMedia"); });

test("lists drafts", async () => {
  const asked: (string | null)[] = [];
  server.use(http.get("*/api/str", ({ request }) => {
    asked.push(new URL(request.url).searchParams.get("status"));
    return HttpResponse.json([summary(), summary({ id: 6, case_id: 43, prepared_by: "kahaan@example.test" })]);
  }));
  renderAt("/str", "reviewer");
  const row = (await screen.findByRole("link", { name: "STR 6" })).closest("tr")!;
  expect(within(row).getByText("kahaan@example.test")).toBeInTheDocument();
  expect(within(row).getByRole("link", { name: "Case 43" })).toHaveAttribute("href", "/cases/43");
  expect(screen.getByRole("link", { name: "STR 5" })).toHaveAttribute("href", "/str/5");
  expect(asked).toEqual(["draft"]);
});

test("sign-off disabled with four-eyes message when reviewer approved the escalation", async () => {
  server.use(http.get("*/api/str/5", () =>
    HttpResponse.json(strOut({ prepared_by: "reviewer@example.test" }))));
  renderAt("/str/5", "reviewer");
  expect(await screen.findByRole("button", { name: "Sign off STR" })).toBeDisabled();
  expect(screen.getByText(/You approved this escalation/)).toBeInTheDocument();
});

test("a different reviewer signs off with the case version", async () => {
  let sent: unknown = null;
  server.use(
    http.get("*/api/str/5", () => HttpResponse.json(strOut())),
    http.post("*/api/cases/42/transition", async ({ request }) => {
      sent = await request.json();
      return HttpResponse.json({ id: 42, alert_id: 7, status: "str_signed_off", version: 5, as_of: null,
        subject_account_key: null, updated_at: "2022-09-08T19:40:00Z" });
    }),
  );
  renderAt("/str/5", "reviewer");
  await userEvent.click(await screen.findByRole("button", { name: "Sign off STR" }));
  await vi.waitFor(() => expect(sent).toEqual({ action: "sign_off", expected_version: 4 }));
});

test("return needs a reason", async () => {
  let sent: unknown = null;
  server.use(
    http.get("*/api/str/5", () => HttpResponse.json(strOut())),
    http.post("*/api/cases/42/transition", async ({ request }) => {
      sent = await request.json();
      return HttpResponse.json({ id: 42, alert_id: 7, status: "report_ready", version: 5, as_of: null,
        subject_account_key: null, updated_at: "2022-09-08T19:40:00Z" });
    }),
  );
  renderAt("/str/5", "reviewer");
  await userEvent.click(await screen.findByRole("button", { name: "Return to analyst" }));
  const confirm = screen.getByRole("button", { name: "Return STR" });
  expect(confirm).toBeDisabled();
  await userEvent.type(screen.getByLabelText("Reason for returning"), "Grounds omit the return transfer");
  await userEvent.click(confirm);
  await vi.waitFor(() => expect(sent).toEqual({ action: "return_str", expected_version: 4, reason: "Grounds omit the return transfer" }));
});

test("admin reads the STR but cannot sign it", async () => {
  server.use(http.get("*/api/str/5", () => HttpResponse.json(strOut())));
  renderAt("/str/5", "admin");
  expect(await screen.findByText("Fourteen small credits gathered and forwarded within an hour.")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Sign off STR" })).not.toBeInTheDocument();
});

test("opens printable HTML", async () => {
  let auth: string | null = null;
  server.use(
    http.get("*/api/str/5", () => HttpResponse.json(strOut())),
    http.get("*/api/str/5/html", ({ request }) => {
      auth = request.headers.get("Authorization");
      return new HttpResponse("<!doctype html><h1>STR draft</h1>", { headers: { "Content-Type": "text/html" } });
    }),
  );
  const open = vi.fn(() => ({}) as Window);
  const blobs: Blob[] = [];
  vi.stubGlobal("open", open);
  URL.createObjectURL = vi.fn((b: Blob) => { blobs.push(b); return "blob:str-5"; });
  URL.revokeObjectURL = vi.fn();
  renderAt("/str/5", "reviewer");
  await userEvent.click(await screen.findByRole("button", { name: "Open printable copy" }));
  await vi.waitFor(() => expect(open).toHaveBeenCalledWith("blob:str-5", "_blank"));
  expect(auth).toBe("Bearer token");
  expect(blobs[0].type).toBe("text/html");
  expect(await blobs[0].text()).toContain("<h1>STR draft</h1>");
});

test("on a phone the STR queue is cards and sign-off is full width", async () => {
  mockMedia(true);
  server.use(http.get("*/api/str", () => HttpResponse.json([summary()])),
    http.get("*/api/str/5", () => HttpResponse.json(strOut())));
  const queue = renderAt("/str", "reviewer");
  const card = (await screen.findByRole("link", { name: "STR 5" })).closest("li")!;
  expect(queue.container.querySelector("table")).toBeNull();
  expect(within(card).getByText("Draft")).toBeInTheDocument();
  expect(within(card).getByRole("link", { name: "Case 42" })).toHaveAttribute("href", "/cases/42");
  queue.unmount();
  // The sign-off bar is the one pinned footer; its Return form is a single full-width column.
  const detail = renderAt("/str/5", "reviewer");
  expect(await screen.findByRole("button", { name: "Sign off STR" })).toBeEnabled();
  expect(detail.container.querySelectorAll("footer.decide")).toHaveLength(1);
  await userEvent.click(screen.getByRole("button", { name: "Return to analyst" }));
  expect(screen.getByLabelText("Reason for returning").closest("form")).toHaveClass("decide-form");
});

test("on a phone the four-eyes line names who approved the escalation", async () => {
  mockMedia(true);
  server.use(http.get("*/api/str/5", () => HttpResponse.json(strOut())));
  renderAt("/str/5", "reviewer");
  expect(await screen.findByText(/analyst@example\.test approved this escalation.*four-eyes rule/)).toBeInTheDocument();
});

test("on a phone the four-eyes line has a fallback when nobody is recorded as the approver", async () => {
  mockMedia(true);
  server.use(http.get("*/api/str/5", () => HttpResponse.json(strOut({ prepared_by: null }))));
  renderAt("/str/5", "reviewer");
  expect(await screen.findByText("A second reviewer signs this off (four-eyes rule).")).toBeInTheDocument();
});

test("each transaction cell carries a label for the phone layout", async () => {
  server.use(http.get("*/api/str/5", () => HttpResponse.json(strOut())));
  renderAt("/str/5", "reviewer");
  const cell = (await screen.findByText("TX-0007")).closest("td")!;
  expect(cell).toHaveAttribute("data-label", "Reference");
  const row = cell.closest("tr")!;
  expect(within(row).getByText("2022-09-09 10:15")).toHaveAttribute("data-label", "Time");
  expect(within(row).getByText("9,800 USD to 8000XYZ20")).toHaveAttribute("data-label", "Description");
});

test("on a phone a 409 on sign-off shows the reload banner above the pinned bar", async () => {
  mockMedia(true);
  server.use(
    http.get("*/api/str/5", () => HttpResponse.json(strOut())),
    http.post("*/api/cases/42/transition", () =>
      HttpResponse.json({ error: "VersionConflict", detail: "changed" }, { status: 409 })),
  );
  const { container } = renderAt("/str/5", "reviewer");
  await userEvent.click(await screen.findByRole("button", { name: "Sign off STR" }));
  const banner = await screen.findByRole("alert");
  expect(banner).toHaveTextContent("This case changed since you opened the STR");
  expect(banner.closest("footer")).toBeNull();
  expect(container.querySelector("footer.decide")).not.toBeNull();
});
