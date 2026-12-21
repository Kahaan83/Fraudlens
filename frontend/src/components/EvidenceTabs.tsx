import { Component, lazy, Suspense, useState, type KeyboardEvent, type ReactNode } from "react";

import { reportBody, type CaseDetail, type LiveStep } from "../lib/report";
import { ToolTrace, traceRows } from "./ToolTrace";

// Cytoscape is large and needs a canvas: load it only when the Network tab opens.
const NetworkGraph = lazy(() => import("./NetworkGraph"));

/** A graph that cannot be drawn says so in its box; without this the whole case page went blank. */
class GraphFailed extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() {
    return this.state.failed
      ? <p className="muted pad">The network could not be drawn. The accounts are listed below.</p>
      : this.props.children;
  }
}

const TABS = ["transactions", "network", "kyc", "trace"] as const;
type Tab = (typeof TABS)[number];
const LABELS: Record<Tab, string> = { transactions: "Transactions", network: "Network", kyc: "KYC", trace: "Tool trace" };

export function EvidenceTabs({ detail, live }: { detail: CaseDetail; live: LiveStep[] }) {
  const body = reportBody(detail);
  const runningSince = detail.case.status === "investigating" ? detail.case.updated_at : undefined;
  const [tab, setTab] = useState<Tab>(body ? "transactions" : "trace");
  const counts: Partial<Record<Tab, number>> = {
    transactions: body?.timeline.length,
    trace: traceRows(detail.tool_trace, live, runningSince).rows.length,
  };

  // Arrow keys move between tabs, as in any tab list.
  function onKey(event: KeyboardEvent) {
    const step = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    const next = TABS[(TABS.indexOf(tab) + step + TABS.length) % TABS.length];
    setTab(next);
    document.getElementById(`tab-${next}`)?.focus();
  }

  return (
    <section className="evidence" aria-label="Evidence">
      <div className="tabs" role="tablist" aria-label="Evidence" onKeyDown={onKey}>
        {TABS.map((t) => (
          <button key={t} id={`tab-${t}`} type="button" role="tab" className="tab" aria-selected={tab === t}
            aria-controls={`panel-${t}`} tabIndex={tab === t ? 0 : -1} onClick={() => setTab(t)}>
            {LABELS[t]}{counts[t] ? <span className="count tn">{counts[t]}</span> : null}
          </button>
        ))}
      </div>
      <div className="panel" role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
        {tab === "transactions" && (body
          ? (
            <ol className="timeline">
              {body.timeline.map((t, i) => (
                <li key={i}><span className="tn muted">{t.ts.replace("T", " ").slice(0, 16)}</span><span>{t.event}</span><span className="id muted">{t.evidence_ref}</span></li>
              ))}
            </ol>
          )
          : <p className="muted pad">The transactions the agent relied on appear with its report.</p>)}
        {tab === "network" && (detail.graph
          ? (
            <>
              <GraphFailed>
                <Suspense fallback={<p className="muted pad">Loading the network&hellip;</p>}>
                  <NetworkGraph graph={detail.graph} />
                </Suspense>
              </GraphFailed>
              <p className="legend">
                <span><i className="key subject" />Subject</span>
                <span><i className="key" />Counterparty</span>
                <span><i className="key cycle" />Edge on a cycle</span>
                {detail.graph.highlighted_patterns.length > 0 && <span>Patterns: {detail.graph.highlighted_patterns.join(", ")}</span>}
              </p>
              <table className="aliases" aria-label="Accounts in the network">
                <thead><tr><th scope="col">In the report</th><th scope="col">Account</th></tr></thead>
                <tbody>
                  {detail.graph.nodes.map((n, i) => (
                    <tr key={`${n.id}-${i}`}><td className="id">{n.id}{n.subject && <span className="muted"> (subject)</span>}</td><td className="id">{n.account_key ?? "–"}</td></tr>
                  ))}
                </tbody>
              </table>
            </>
          )
          : <p className="muted pad">No network in the report.</p>)}
        {tab === "kyc" && (body
          ? (
            <dl className="kyc-list">
              <div><dt>Account</dt><dd className="id">{detail.case.subject_account_key ?? "–"}</dd></div>
              <div><dt>Declared profile</dt><dd>{body.kyc_mismatch.declared}</dd></div>
              <div><dt>Observed activity</dt><dd>{body.kyc_mismatch.observed}</dd></div>
              <div><dt>Agent&rsquo;s assessment</dt><dd className="flag-amber">{body.kyc_mismatch.assessment}</dd></div>
            </dl>
          )
          : <p className="muted pad">The KYC comparison appears with the report.</p>)}
        {tab === "trace" && <ToolTrace trace={detail.tool_trace} live={live} runningSince={runningSince} />}
      </div>
    </section>
  );
}
