import { render, screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import { AuthProvider } from "../lib/auth";
import { getAccessToken } from "../lib/supabase";
import { caseDetail } from "../test/caseFixture";
import { me } from "../test/fixtures";
import { server } from "../test/server";
import { CaseView } from "./CaseView";

// The deployed build points the API at another origin (the tunnel); only API_BASE changes here.
vi.mock("../lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../lib/api")>()),
  API_BASE: "https://tunnel.example.com",
}));
vi.mock("../lib/supabase", () => ({
  getAccessToken: vi.fn(),
  onAuthChange: vi.fn(() => () => {}),
  signOut: vi.fn(),
}));
vi.mock("../components/NetworkGraph", () => ({ default: () => <p>network graph</p> }));

class FakeEventSource {
  static last: FakeEventSource | null = null;
  url: string;
  onmessage: ((e: MessageEvent) => void) | null = null;
  constructor(url: string) { this.url = url; FakeEventSource.last = this; }
  addEventListener() {}
  close() {}
}

afterEach(() => vi.unstubAllGlobals());

test("the live trace EventSource uses API_BASE", async () => {
  vi.mocked(getAccessToken).mockResolvedValue("token");
  vi.stubGlobal("EventSource", FakeEventSource);
  const base = caseDetail();
  const running = caseDetail({ case: { ...base.case, status: "investigating", updated_at: "2022-09-08T19:14:00Z" },
    report: null, graph: null, clauses: {} });
  server.use(
    http.get("*/api/users/me", () => HttpResponse.json(me("analyst"))),
    http.get("*/api/cases/42", () => HttpResponse.json(running)),
  );
  render(
    <MemoryRouter initialEntries={["/cases/42"]}>
      <AuthProvider>
        <Routes><Route path="/cases/:id" element={<CaseView />} /></Routes>
      </AuthProvider>
    </MemoryRouter>,
  );
  await screen.findByText("Investigating");
  await vi.waitFor(() => expect(FakeEventSource.last).not.toBeNull());
  expect(FakeEventSource.last!.url).toBe("https://tunnel.example.com/cases/42/events?access_token=token");
});
