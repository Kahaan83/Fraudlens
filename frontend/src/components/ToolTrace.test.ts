import { caseDetail } from "../test/caseFixture";
import { splitRuns, traceRows } from "./ToolTrace";

const [two, one] = caseDetail().tool_trace; // steps 2 and 1, stored at 19:15
const rerun = { ...one, tool: "get_network", created_at: "2022-09-08T19:30:00Z" };

test("a rerun starts a new run where a step number comes round again", () => {
  expect(splitRuns([one, two, rerun]).map((r) => r.map((t) => t.step))).toEqual([[1, 2], [1]]);
});

test("shows only the latest run and counts the earlier ones", () => {
  const { rows, earlier } = traceRows([one, two, rerun], []);
  expect(rows.map((r) => r.tool)).toEqual(["get_network"]);
  expect(earlier).toBe(1);
});

test("live steps of a new run are not hidden by the old run's step numbers", () => {
  const live = [{ step: 1, tool: "get_account_profile", latency_ms: 500, provider: "gemini", model: null, is_error: false },
    { step: 2, tool: "get_transactions", latency_ms: 900, provider: "gemini", model: null, is_error: false }];
  // Claimed at 19:20: the stored run (19:15) is the old one.
  const { rows, earlier } = traceRows([one, two], live, "2022-09-08T19:20:00Z");
  expect(rows.map((r) => `${r.step}:${r.tool}`)).toEqual(["1:get_account_profile", "2:get_transactions"]);
  expect(rows.every((r) => r.args === "")).toBe(true); // both from the stream, not the old run
  expect(earlier).toBe(1);
});
