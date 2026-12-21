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

test("a failed first run with no report shows the failure, not a cached run", () => {
  render(<ReportPanel detail={withStatus("investigation_failed", null)} />);
  expect(screen.getByText(/failed before it drafted a report/)).toBeInTheDocument();
  expect(screen.queryByText("Cached run")).toBeNull();
});
