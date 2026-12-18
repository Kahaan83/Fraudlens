import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { MemoryRouter } from "react-router-dom";

import { AuthProvider } from "../lib/auth";
import { getAccessToken } from "../lib/supabase";
import { me } from "../test/fixtures";
import { server } from "../test/server";
import { Admin } from "./Admin";

vi.mock("../lib/supabase", () => ({
  getAccessToken: vi.fn(),
  onAuthChange: vi.fn(() => () => {}),
  signOut: vi.fn(),
}));

const ADMIN = me("admin");
const OTHER = { id: "00000000-0000-4000-8000-000000000009", email: "analyst@bank.example", role: "analyst", display_name: "A. Analyst" };
const event = (id: number) => ({ id, ts: "2026-12-16T05:00:00Z", actor: ADMIN.id, actor_kind: "user", action: "rule.updated",
  entity: "rule", entity_id: "R1", payload: { enabled: false }, hash: `h${id}` });

function serve(over: Parameters<typeof server.use> = []) {
  // Overrides first: within one server.use call the earlier handler wins.
  server.use(
    ...over,
    http.get("*/api/users/me", () => HttpResponse.json(ADMIN)),
    http.get("*/api/users", () => HttpResponse.json([ADMIN, OTHER])),
    http.get("*/api/rules", () => HttpResponse.json([
      { id: "R1", description: "Many small credits into one account", params: { k: 5 }, enabled: true }])),
    http.get("*/api/models", () => HttpResponse.json([
      { id: "fl-xgb-graph-9b5806c1", created_at: "2026-12-13T10:00:00Z", metrics: { ap: 0.4498, roc_auc: 0.975 },
        params: {}, data_hash: "abc", active: true }])),
    http.get("*/api/audit", ({ request }) => {
      const cursor = new URL(request.url).searchParams.get("cursor");
      return HttpResponse.json(cursor ? { items: [event(1)], next_cursor: null } : { items: [event(3), event(2)], next_cursor: 2 });
    }),
    http.get("*/api/demo/clock", () => HttpResponse.json({ offset_seconds: 0, now: "2026-12-16T05:00:00Z" })),
  );
  return render(<MemoryRouter><AuthProvider><Admin /></AuthProvider></MemoryRouter>);
}

beforeEach(() => vi.mocked(getAccessToken).mockResolvedValue("token"));

test("verify chain shows ok", async () => {
  serve([http.post("*/api/audit/verify", () => HttpResponse.json({ ok: true, checked: 412, first_bad_id: null }))]);
  await userEvent.click(await screen.findByRole("button", { name: "Verify chain" }));
  expect(await screen.findByText("Chain intact: 412 events checked.")).toBeInTheDocument();
});

test("verify chain names the first broken event", async () => {
  serve([http.post("*/api/audit/verify", () => HttpResponse.json({ ok: false, checked: 412, first_bad_id: 97 }))]);
  await userEvent.click(await screen.findByRole("button", { name: "Verify chain" }));
  expect(await screen.findByText("Chain broken at event 97 (412 checked).")).toBeInTheDocument();
});

test("rule toggle patches", async () => {
  let body: unknown = null;
  serve([http.patch("*/api/rules/:id", async ({ request, params }) => {
    body = await request.json();
    return HttpResponse.json({ id: params.id, description: "Many small credits into one account", params: { k: 5 }, enabled: false });
  })]);
  const toggle = await screen.findByRole("switch", { name: "R1 enabled" });
  expect(toggle).toBeChecked();
  await userEvent.click(toggle);
  expect(body).toEqual({ enabled: false });
  expect(await screen.findByRole("switch", { name: "R1 enabled" })).not.toBeChecked();
});

test("role change patches and own role is locked", async () => {
  let body: unknown = null;
  serve([http.patch("*/api/users/:id", async ({ request }) => {
    body = await request.json();
    return HttpResponse.json({ ...OTHER, role: "reviewer" });
  })]);
  expect(await screen.findByRole("combobox", { name: `Role of ${ADMIN.email}` })).toBeDisabled();
  await userEvent.selectOptions(screen.getByRole("combobox", { name: `Role of ${OTHER.email}` }), "reviewer");
  expect(body).toEqual({ role: "reviewer" });
});

test("demo clock advances by a day", async () => {
  let body: unknown = null;
  serve([http.post("*/api/demo/clock", async ({ request }) => {
    body = await request.json();
    return HttpResponse.json({ offset_seconds: 86400, now: "2026-12-17T05:00:00Z" });
  })]);
  await userEvent.click(await screen.findByRole("button", { name: "+1 day" }));
  expect(body).toEqual({ advance_seconds: 86400 });
  expect(await screen.findByText("17 Dec 2026, 10:30")).toBeInTheDocument();
});

test("audit log pages on the cursor", async () => {
  serve();
  const log = await screen.findByRole("region", { name: "Audit log" });
  await within(log).findByRole("cell", { name: "3" });
  expect(within(log).getAllByRole("row")).toHaveLength(3);
  await userEvent.click(within(log).getByRole("button", { name: "Load more events" }));
  await within(log).findByRole("cell", { name: "1" });
  expect(within(log).getAllByRole("row")).toHaveLength(4);
  expect(within(log).queryByRole("button", { name: "Load more events" })).not.toBeInTheDocument();
});

test("large rule parameters and count metrics stay readable", async () => {
  serve([
    http.get("*/api/rules", () => HttpResponse.json([{ id: "R1", description: "Structuring", enabled: true,
      params: { band: 0.1, thresholds: { Euro: 250, Yuan: 2000, Rupee: 100000 } } }])),
    http.get("*/api/models", () => HttpResponse.json([{ id: "m1", created_at: "2026-12-15T06:24:00Z",
      metrics: { k_per_day: 400, ap: 0.4498 }, params: {}, data_hash: null, active: true }])),
  ]);
  expect(await screen.findByText("band 0.1, thresholds (3 values)")).toBeInTheDocument();
  expect(await screen.findByRole("cell", { name: "400" })).toBeInTheDocument();
  expect(screen.getByRole("cell", { name: "0.450" })).toBeInTheDocument();
});
