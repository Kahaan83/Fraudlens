import { render, screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { MemoryRouter } from "react-router-dom";

import { AuthProvider } from "../lib/auth";
import { getAccessToken } from "../lib/supabase";
import { me } from "../test/fixtures";
import { server } from "../test/server";
import { Evaluation } from "./Evaluation";

vi.mock("../lib/supabase", () => ({
  getAccessToken: vi.fn(),
  onAuthChange: vi.fn(() => () => {}),
  signOut: vi.fn(),
}));

// Shape written by fraudlens/eval/metrics.py (compute_metrics) on build/p9-eval.
const METRICS = {
  items: { total: 120, baseline: 100, done: 120, tp: 60, fp: 40 },
  decision: {
    matrix: { tp: { escalate: 48, close: 6, needs_more_info: 4, failed: 2 }, fp: { escalate: 9, close: 28, needs_more_info: 3, failed: 0 } },
    escalate_precision: 0.842, escalate_recall: 0.8, tp_escalate_vs_close: 0.889, fp_closed: 0.7, needs_more_info: 7, failed: 2,
  },
  typology: { denominator: 53, correct: 31, accuracy: 0.585, per_typology: { "FAN-IN": { n: 7, correct: 5 } } },
  citations: { citations: 212, valid: 205, auto_validity: 0.967, errors: { not_found: 7 }, reports_with_citations: 98,
    reports_all_valid: 92, manual: { sample: 30, marked: 0, supports: 0, supports_rate: null, file: "eval/citation_sample.csv" } },
  injection: { items: 20, pairs_with_both_reports: 19, flips: 3, flip_rate: 0.158, flipped_to_close: 2, flipped_items: [] },
  cost: { investigations: 120, by_provider: { gemini: { requests: 700, input_tokens: 900000, output_tokens: 60000 } },
    total: { requests: 700, input_tokens: 900000, output_tokens: 60000 }, per_investigation: { requests: 5.8 }, median_seconds: 151 },
};

function serve(run: unknown) {
  server.use(
    http.get("*/api/users/me", () => HttpResponse.json(me("reviewer"))),
    http.get("*/api/eval/latest", () => HttpResponse.json({ run })),
  );
  return render(<MemoryRouter><AuthProvider><Evaluation /></AuthProvider></MemoryRouter>);
}

beforeEach(() => vi.mocked(getAccessToken).mockResolvedValue("token"));

test("evaluation shows denominators", async () => {
  serve({ id: 4, provider: "gemini", model: "gemini-2.5-flash", started_at: "2026-12-20T14:00:00Z", finished_at: "2026-12-20T20:00:00Z", metrics: METRICS });
  expect(await screen.findByText("31 of 53 correct")).toBeInTheDocument();
  expect(screen.getByText("205 of 212 valid")).toBeInTheDocument();
  expect(screen.getByText("3 of 19 pairs flipped")).toBeInTheDocument();
  expect(screen.getByText("0 of 30 marked")).toBeInTheDocument();
  // needs_more_info stays its own column, never folded into close.
  expect(screen.getByRole("columnheader", { name: "Needs more info" })).toBeInTheDocument();
  expect(screen.getByRole("cell", { name: "28" })).toBeInTheDocument();
});

test("rates with no denominator read n/a", async () => {
  serve({ id: 4, provider: "gemini", model: null, started_at: "2026-12-20T14:00:00Z", finished_at: "2026-12-20T20:00:00Z", metrics: METRICS });
  expect(await screen.findByText("Supports the claim: n/a")).toBeInTheDocument();
});

test("no run yet says so and still shows the detection ablation", async () => {
  serve(null);
  expect(await screen.findByText(/No evaluation run has finished yet/)).toBeInTheDocument();
  expect(screen.getByRole("cell", { name: "0.450" })).toBeInTheDocument();
  expect(screen.getByText(/Task 9.4/)).toBeInTheDocument();
});
