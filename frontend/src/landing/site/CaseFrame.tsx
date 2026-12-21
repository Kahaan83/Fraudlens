import { RUN } from "./run";
import type { ReplayState } from "./replay";

const fmt = (n: number) => n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

/** The subject's direct links, with the cycle 25UT → KCSZ → 5A5I → 25UT drawn in ember. */
export function MiniNetwork({ lit }: { lit: boolean }) {
  const P: Record<string, [number, number]> = {
    "ACC-25UT": [160, 96],
    "ACC-RNZL": [40, 36], "ACC-E7BZ": [28, 118], "ACC-5A5I": [92, 176],
    "ACC-KCSZ": [272, 54], "ACC-DUC6": [294, 136], "ACC-T4IZ": [222, 180],
  };
  const inCycle = (a: string, b: string) =>
    (a === "ACC-25UT" && b === "ACC-KCSZ") || (a === "ACC-5A5I" && b === "ACC-25UT");
  return (
    <svg viewBox="0 0 320 210" className={lit ? "mini-net lit" : "mini-net"} role="img" aria-label="The subject account ACC-25UT, its six direct counterparties, and the cycle through ACC-KCSZ and ACC-5A5I">
      <defs>
        <marker id="arr" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto">
          <path d="M0 0 8 4 0 8Z" className="arr" />
        </marker>
        <marker id="arr-hot" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto">
          <path d="M0 0 8 4 0 8Z" className="arr-hot" />
        </marker>
      </defs>
      {RUN.edges.map((e) => {
        const [x1, y1] = P[e.from];
        const [x2, y2] = P[e.to];
        const hot = inCycle(e.from, e.to);
        const dx = x2 - x1, dy = y2 - y1, len = Math.hypot(dx, dy);
        const pad = e.to === "ACC-25UT" ? 14 : 9;
        return (
          <line
            key={e.from + e.to}
            x1={x1 + (dx / len) * 9} y1={y1 + (dy / len) * 9}
            x2={x2 - (dx / len) * pad} y2={y2 - (dy / len) * pad}
            className={hot ? "edge hot" : "edge"}
            markerEnd={hot ? "url(#arr-hot)" : "url(#arr)"}
          />
        );
      })}
      {/* The cycle closes through the second hop: KCSZ passes money on to 5A5I. */}
      <path d="M272 64 C 250 170, 150 200, 101 180" className="edge hot hop2" markerEnd="url(#arr-hot)" />
      {Object.entries(P).map(([id, [x, y]]) => {
        const subject = id === "ACC-25UT";
        const hot = subject || id === "ACC-KCSZ" || id === "ACC-5A5I";
        return (
          <g key={id} className={hot ? "node hot" : "node"}>
            <circle cx={x} cy={y} r={subject ? 10 : 6} />
            <text x={x} y={y + (y > 150 ? 22 : -14)} textAnchor="middle">{id.replace("ACC-", "")}</text>
          </g>
        );
      })}
    </svg>
  );
}

export function CaseFrame({ state, compact = false }: { state: ReplayState; compact?: boolean }) {
  const reportReady = state.phase === "report";
  const seconds = (state.elapsedMs / 1000).toFixed(1);
  return (
    <div className={compact ? "frame compact" : "frame"}>
      <div className="frame-bar">
        <span className="dots" aria-hidden="true"><i /><i /><i /></span>
        <span className="frame-title">FraudLens · Case {RUN.caseNo}</span>
        <span className="frame-status">
          <span className={reportReady ? "s-dot ready" : state.phase === "idle" ? "s-dot" : "s-dot live"} aria-hidden="true" />
          {reportReady ? "Report ready" : state.phase === "idle" ? "Queued" : "Investigating"}
          <span className="mono">{seconds} s</span>
        </span>
      </div>
      <div className="frame-body">
        <section className="frame-col" aria-label="Alert and agent steps">
          <div className="s-alert">
            <div className="k">Alert</div>
            <div className="alert-row">
              <span className="mono acct">{RUN.alert.account}</span>
              <span className="score"><span className="k">Score</span> <span className="mono">{RUN.alert.score}</span></span>
            </div>
            <div className="muted">{RUN.alert.at} · {RUN.alert.owner}</div>
          </div>
          <ol className="s-trace">
            {RUN.steps.map((s, i) => {
              const status = i < state.done ? "done" : i === state.active ? state.phase : "wait";
              return (
                <li key={s.tool + i} className={`trace-step ${status}`}>
                  <span className="trace-dot" aria-hidden="true" />
                  <div className="trace-main">
                    <div className="trace-head">
                      <span className="mono tool">{s.tool}</span>
                      <span className="mono ms">{status === "done" ? `${(s.ms / 1000).toFixed(2)} s` : status === "calling" ? "running" : status === "thinking" ? "thinking" : ""}</span>
                    </div>
                    <div className="trace-plain">{s.plain}{!compact && <> · <span className="muted">{s.args}</span></>}</div>
                    {status === "done" && !compact && (
                      <ul className="found">
                        {s.found.map((f) => <li key={f}>{f}</li>)}
                      </ul>
                    )}
                  </div>
                </li>
              );
            })}
          </ol>
        </section>
        <section className={reportReady ? "frame-col s-report on" : "frame-col s-report"} aria-label="Case report">
          <div className="report-head">
            <span className="s-chip hot"><span className="s-dot" aria-hidden="true" />Recommends escalate</span>
            <span className="s-chip">Typology <strong>{RUN.report.typology}</strong></span>
            <span className="s-chip">Confidence {RUN.report.confidence}</span>
          </div>
          <MiniNetwork lit={reportReady} />
          {!compact && <p className="report-summary">{RUN.report.summary}</p>}
          {compact && <p className="report-summary">Cycles run back to ACC-25UT through KCSZ and 5A5I: circular routing that doesn't fit a partnership in interfaces.</p>}
          <blockquote className="s-cite">
            <span className="mono">{RUN.report.citation.id}</span>
            <span>“{RUN.report.citation.quote}”</span>
          </blockquote>
          <div className="s-decide">
            <span className="k">The agent recommends. A person decides.</span>
            <div className="s-decide-row" aria-hidden="true">
              <span className="fake-btn primary">Approve escalation</span>
              <span className="fake-btn">Edit</span>
              <span className="fake-btn">Reject</span>
            </div>
          </div>
          {!compact && (
            <p className="muted small">
              Into ACC-25UT over 7 days: {RUN.edges.filter((e) => e.to === "ACC-25UT").map((e) => `${e.from.replace("ACC-", "")} ${fmt(e.total)} SAR`).join(" · ")}
            </p>
          )}
        </section>
      </div>
    </div>
  );
}
