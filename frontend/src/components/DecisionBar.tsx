import { useState, type FormEvent } from "react";

import { api, ApiError, type Role } from "../lib/api";
import { usePinnedBar } from "../lib/usePinnedBar";
import type { CaseDetail, ReportBody } from "../lib/report";

type Mode = null | "close" | "reject" | "edit";
type Problem = { kind: "conflict" } | { kind: "error"; text: string } | null;

/**
 * The analyst's decision on a ready report. Every call sends the version the page was loaded
 * at; a 409 VersionConflict means someone else moved the case first.
 */
export function DecisionBar({ detail, body, role, onDecided, onReload }: {
  detail: CaseDetail; body: ReportBody | null; role: Role; onDecided: () => void; onReload: () => void;
}) {
  const { phone, barRef, bannerRef } = usePinnedBar();
  const [mode, setMode] = useState<Mode>(null);
  const [reason, setReason] = useState("");
  const [rerun, setRerun] = useState(true);
  const [summary, setSummary] = useState(body?.summary ?? "");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<Problem>(null);

  const canDecide = role === "analyst" && detail.case.status === "report_ready" && body !== null;
  const canRetry = role === "analyst" && detail.case.status === "investigation_failed";
  if (!canDecide && !canRetry) {
    return (
      <footer className="decide" ref={barRef}>
        <p>{detail.case.status === "report_ready"
          ? "The agent recommends. An analyst decides, and the decision is recorded in the audit log."
          : "Decisions are open while a report is ready."}</p>
      </footer>
    );
  }

  function send(payload: Record<string, unknown>) {
    return post("transition", payload);
  }

  async function post(path: "transition" | "investigate", payload: Record<string, unknown>) {
    setBusy(true);
    setProblem(null);
    try {
      await api.post(`/cases/${detail.case.id}/${path}`, { expected_version: detail.case.version, ...payload });
      setMode(null);
      onDecided();
    } catch (e) {
      if (e instanceof ApiError && e.error === "VersionConflict") setProblem({ kind: "conflict" });
      else setProblem({ kind: "error", text: e instanceof ApiError ? e.detail : "Could not reach the FraudLens API." });
    } finally {
      setBusy(false);
    }
  }

  function open(next: Mode) {
    setMode(next);
    setProblem(null);
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (mode === "close") void send({ action: "approve_close", reason: reason.trim() });
    if (mode === "reject") void send({ action: "reject", reason: reason.trim(), rerun });
    if (mode === "edit") void send({ action: "approve_escalate", edited_body: { ...body, summary: summary.trim() } });
  }

  const conflict = problem?.kind === "conflict" && (
    <div className="banner" role="alert" ref={bannerRef}>
      <span>This case changed since you opened it. Reload to see the latest before you decide.</span>
      <button type="button" className="btn" onClick={onReload}>Reload case</button>
    </div>
  );

  const bar = (
    <footer className="decide" ref={barRef}>
      {!phone && conflict}
      {problem?.kind === "error" && <p className="form-error" role="alert">{canRetry ? "The investigation did not start" : "The decision was not saved"}: {problem.text}</p>}

      {mode !== null && (
        <form className="decide-form" onSubmit={submit}>
          {mode === "edit"
            ? (
              <label className="field">
                <span className="label">Summary for the STR</span>
                <textarea rows={4} value={summary} onChange={(e) => setSummary(e.target.value)} />
              </label>
            )
            : (
              <label className="field">
                <span className="label">{mode === "close" ? "Reason for closing" : "Reason for sending it back"}</span>
                <textarea rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
              </label>
            )}
          {mode === "reject" && (
            <label className="check">
              <input type="checkbox" checked={rerun} onChange={(e) => setRerun(e.target.checked)} />
              Run the investigation again
            </label>
          )}
          <div className="decide-actions">
            <button type="button" className="btn" onClick={() => open(null)}>Cancel</button>
            <button type="submit" className="btn btn-primary"
              disabled={busy || (mode === "edit" ? !summary.trim() : !reason.trim())}>
              {mode === "close" ? "Close case" : mode === "reject" ? "Send back" : "Escalate with edits"}
            </button>
          </div>
        </form>
      )}

      {canRetry && (
        <div className="decide-row">
          <p>The last investigation failed. Run it again, or come back later if the AI provider is busy.</p>
          <button type="button" className="btn btn-primary" disabled={busy}
            onClick={() => void post("investigate", {})}>Investigate again</button>
        </div>
      )}

      {canDecide && mode === null && (
        <div className="decide-row">
          <p>The agent recommends. You decide, and the decision is recorded in the audit log.</p>
          <button type="button" className="btn" onClick={() => open("edit")}>Edit report</button>
          <button type="button" className="btn" onClick={() => open("reject")}>Reject</button>
          <button type="button" className="btn" onClick={() => open("close")}>Close with reason</button>
          <button type="button" className="btn btn-primary" disabled={busy}
            onClick={() => void send({ action: "approve_escalate" })}>Approve escalation</button>
        </div>
      )}
    </footer>
  );
  // On a phone the banner stays in the page flow, above the pinned bar, never inside it.
  return phone ? <>{conflict}{bar}</> : bar;
}
