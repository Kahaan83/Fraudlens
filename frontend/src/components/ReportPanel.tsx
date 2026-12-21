import { calendarDate, istClock, istTime, sentenceCase } from "../lib/format";
import { reportBody, type CaseDetail } from "../lib/report";
import { splitRuns } from "./ToolTrace";

const ACTION_NOTES: Record<string, string> = {
  approve_escalate: "Approved escalation. STR drafted.",
  approve_close: "Closed the case.",
  reject: "Sent the report back.",
  sign_off: "Signed off the STR.",
  return_str: "Returned the STR to the analyst.",
};

/** "kahaan.shah@bank.example" -> "KS". */
export function initials(email: string | null) {
  if (!email) return "?";
  const words = email.split("@")[0].split(/[._-]+/).filter(Boolean);
  return words.slice(0, 2).map((w) => w[0].toUpperCase()).join("") || "?";
}

type Note = { ts: string; who: string; signed: boolean; text: string };

/** The case history as a noting sheet: dated entries, people by initials. */
function fileNotes(detail: CaseDetail): Note[] {
  const notes: Note[] = [{
    ts: detail.alert.ts, who: "System", signed: false,
    text: `Alert raised${detail.alert.rule_ids.length ? ` by ${detail.alert.rule_ids.join(", ")}` : ""}`
      + `${detail.alert.score === null ? "" : `, score ${detail.alert.score.toFixed(2)}`}.`,
  }];
  const body = reportBody(detail);
  if (detail.report && body) {
    // The report's own run: the last one that started before it was drafted (a failed rerun comes after).
    const drafted = Date.parse(detail.report.created_at);
    const runs = splitRuns(detail.tool_trace);
    const own = runs.filter((r) => Math.min(...r.map((t) => Date.parse(t.created_at))) <= drafted).at(-1) ?? runs.at(-1);
    const steps = own?.length ?? 0;
    notes.push({
      ts: detail.report.created_at, who: "Agent", signed: false,
      text: `${detail.report_count > 1 ? `Draft ${detail.report_count}` : "Report drafted"}: ${sentenceCase(body.recommendation)}, `
        + `${body.confidence} confidence. ${steps} step${steps === 1 ? "" : "s"}.`,
    });
  }
  for (const d of detail.decisions) {
    notes.push({ ts: d.created_at, who: initials(d.actor_email), signed: true,
      text: `${ACTION_NOTES[d.action] ?? sentenceCase(d.action)}${d.reason ? ` Reason: ${d.reason}` : ""}` });
  }
  return notes.sort((a, b) => Date.parse(a.ts) - Date.parse(b.ts));
}

function Waiting({ status }: { status: string }) {
  if (status === "investigating") {
    return <p className="muted">Investigating. The report appears here when the agent finishes.</p>;
  }
  if (status === "investigation_failed") {
    return <p className="flag-red">The investigation failed before it drafted a report. The tool trace shows how far it got.</p>;
  }
  return <p className="muted">No report yet. The agent has not investigated this alert.</p>;
}

/**
 * The case keeps the report it rests on (`cases.report_id`) when a rerun starts or fails, so
 * that report on an investigating or investigation_failed case is the stored one from an earlier
 * run (the demo's cached run). Say so, so nobody takes it for the latest run's. Without a
 * report_id the API serves the newest draft, which belongs to the run that failed: no note.
 */
function StoredRunNote({ detail }: { detail: CaseDetail }) {
  if (!detail.report || detail.case.report_id !== detail.report.id) return null;
  const drafted = istTime(detail.report.created_at);
  if (detail.case.status === "investigation_failed") {
    return (
      <p className="cached-run" role="status">
        <span className="dot" aria-hidden="true" /><b>Cached run</b>
        <span>
          The latest investigation failed at {istTime(detail.case.updated_at)} (IST). This is the stored report
          from the earlier run, drafted {drafted}.
        </span>
      </p>
    );
  }
  if (detail.case.status === "investigating") {
    return (
      <p className="muted" role="status">
        Investigating again. This is the stored report from {drafted} (IST) until the new run finishes.
      </p>
    );
  }
  return null;
}

export function ReportPanel({ detail }: { detail: CaseDetail }) {
  const body = reportBody(detail);
  return (
    <section className="report" aria-label="Agent report">
      {body ? (
        <>
          <StoredRunNote detail={detail} />
          <div className="rec">
            <span className="label">Agent recommends</span>
            <strong className={`rec-${body.recommendation}`}>{sentenceCase(body.recommendation)}</strong>
            <span className="conf">{sentenceCase(body.confidence)} confidence</span>
          </div>
          {detail.report && !detail.report.valid && (
            <p className="flag-amber">This draft did not pass validation, so it cannot be escalated as written.</p>
          )}
          <div className="sec">
            <h2 className="label">Summary</h2>
            <p>{body.summary}</p>
          </div>
          <div className="sec">
            <h2 className="label">Typology</h2>
            <p><b>{sentenceCase(body.typology)}</b> {body.typology_rationale}</p>
          </div>
          <dl className="kyc">
            <div><dt>Declared</dt><dd>{body.kyc_mismatch.declared}</dd></div>
            <div><dt>Observed</dt><dd>{body.kyc_mismatch.observed}</dd></div>
            <div><dt>Assessment</dt><dd className="flag-amber">{body.kyc_mismatch.assessment}</dd></div>
          </dl>
          {body.mule_hold_suggested && <p className="flag-amber">The agent suggests a mule debit hold on this account.</p>}
          <div className="sec">
            <h2 className="label">Citations</h2>
            {body.citations.length === 0
              ? <p className="muted">No citations.</p>
              : (
                <ul className="cites">
                  {body.citations.map((c, i) => {
                    const doc = detail.clauses?.[c.clause_id];
                    return (
                      <li key={`${c.clause_id}-${i}`} className="cite">
                        <span className="id">{c.clause_id}</span>
                        <q>{c.quote}</q>
                        <small>
                          {doc ? `${doc.doc_title} · ${calendarDate(doc.doc_date)}` : "Not found in the regulation corpus"}
                          {doc?.status === "withdrawn" && <span className="flag-red"> · withdrawn</span>}
                        </small>
                        <small>Supports: {c.supports}</small>
                      </li>
                    );
                  })}
                </ul>
              )}
          </div>
        </>
      ) : <Waiting status={detail.case.status} />}

      <div className="sec notes">
        <h2 className="label">File notes</h2>
        <ol className="minutes">
          {fileNotes(detail).map((n, i) => (
            <li key={i}>
              <span className="when" title={istTime(n.ts)}>
                <b className="tn">{istClock(n.ts)}</b>
                {n.signed ? <i>{n.who}</i> : n.who}
              </span>
              <span className="what">{n.text}</span>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
