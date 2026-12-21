import { render, screen } from "@testing-library/react";

import { caseDetail } from "../test/caseFixture";
import { ReportPanel } from "./ReportPanel";

function withStatus(status: string, report = caseDetail().report) {
  const base = caseDetail();
  return caseDetail({ case: { ...base.case, status }, report });
}

test("a failed rerun keeps the stored report and marks it as a cached run", () => {
  render(<ReportPanel detail={withStatus("investigation_failed")} />);
  const note = screen.getByRole("status");
  expect(note).toHaveTextContent("Cached run");
  // case.updated_at 19:20Z and report.created_at 19:17Z, shown in IST.
  expect(note).toHaveTextContent("The latest investigation failed at 09 Sep 2022, 00:50 (IST)");
  expect(note).toHaveTextContent("stored report from the earlier run, drafted 09 Sep 2022, 00:47");
  // The recommendation stays in view.
  expect(screen.getByText("Escalate")).toBeInTheDocument();
});

test("the file note counts the stored report's own run, not the failed rerun's", () => {
  const detail = withStatus("investigation_failed");
  detail.tool_trace = [...detail.tool_trace, {
    step: 1, tool: "get_account_profile", args: {}, result_summary: { is_error: true }, latency_ms: 50,
    provider: "groq", model: "gpt-oss", created_at: "2022-09-08T19:19:00Z",
  }];
  render(<ReportPanel detail={detail} />);
  expect(screen.getByText(/Report drafted: Escalate, high confidence\. 2 steps\./)).toBeInTheDocument();
});

test("a rerun in progress says the shown report is the stored one", () => {
  render(<ReportPanel detail={withStatus("investigating")} />);
  expect(screen.getByRole("status")).toHaveTextContent(
    "Investigating again. This is the stored report from 09 Sep 2022, 00:47 (IST) until the new run finishes.");
});

test("a current report has no cached-run note", () => {
  render(<ReportPanel detail={withStatus("report_ready")} />);
  expect(screen.queryByRole("status")).toBeNull();
  expect(screen.queryByText("Cached run")).toBeNull();
});

test("a first run that gave up after storing drafts is not called a cached run", () => {
  // No report_id: the API serves the newest draft, which is the failed run's own.
  const base = caseDetail();
  render(<ReportPanel detail={caseDetail({
    case: { ...base.case, status: "investigation_failed", report_id: null },
    report: { ...base.report!, valid: false },
  })} />);
  expect(screen.queryByText("Cached run")).toBeNull();
  expect(screen.queryByRole("status")).toBeNull();
  expect(screen.getByText(/did not pass validation/)).toBeInTheDocument();
});

test("a failed first run with no report shows the failure, not a cached run", () => {
  render(<ReportPanel detail={withStatus("investigation_failed", null)} />);
  expect(screen.getByText(/failed before it drafted a report/)).toBeInTheDocument();
  expect(screen.queryByText("Cached run")).toBeNull();
});
