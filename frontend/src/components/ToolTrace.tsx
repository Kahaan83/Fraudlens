import type { LiveStep, ToolCall } from "../lib/report";

/** A call this slow, or answered by a different provider than the first step's, is marked amber. */
export const SLOW_MS = 5000;

type Row = { step: number; tool: string; args: string; provider: string | null; latency: number | null; error: boolean };

function argsText(args: Record<string, unknown>) {
  return Object.entries(args)
    .map(([k, v]) => `${k}: ${typeof v === "string" ? v : JSON.stringify(v)}`)
    .join(" · ");
}

/** Stored steps first, then live steps the database has not returned yet, in step order. */
export function traceRows(trace: ToolCall[], live: LiveStep[]): Row[] {
  const rows: Row[] = trace.map((t) => ({
    step: t.step, tool: t.tool, args: argsText(t.args), provider: t.provider, latency: t.latency_ms,
    error: Boolean(t.result_summary && (t.result_summary as { is_error?: boolean }).is_error),
  }));
  const seen = new Set(rows.map((r) => r.step));
  for (const s of live) {
    if (!seen.has(s.step)) rows.push({ step: s.step, tool: s.tool, args: "", provider: s.provider, latency: s.latency_ms, error: s.is_error });
  }
  return rows.sort((a, b) => a.step - b.step);
}

export function ToolTrace({ trace, live }: { trace: ToolCall[]; live: LiveStep[] }) {
  const rows = traceRows(trace, live);
  if (rows.length === 0) return <p className="muted pad">No tool calls yet.</p>;
  const longest = Math.max(...rows.map((r) => r.latency ?? 0), 1);
  const first = rows[0].provider;
  return (
    <table className="trace" aria-label="Tool trace">
      <colgroup><col className="c-step" /><col className="c-tool" /><col /><col className="c-prov" /><col className="c-lat" /></colgroup>
      <thead>
        <tr><th scope="col">Step</th><th scope="col">Tool</th><th scope="col">Arguments</th><th scope="col">Provider</th><th scope="col" className="r">Latency</th></tr>
      </thead>
      <tbody>
        {rows.map((r) => {
          const fallback = r.provider !== null && first !== null && r.provider !== first;
          const slow = (r.latency ?? 0) >= SLOW_MS;
          return (
            <tr key={r.step} className={slow || fallback || r.error ? "warn" : undefined}>
              <td className="tn">{r.step}</td>
              <td className="id">{r.tool}</td>
              <td className="args" title={r.args}>{r.args || <span className="muted">&ndash;</span>}</td>
              <td>{r.provider ?? "–"}{fallback && <span className="prov"> (fallback)</span>}{r.error && <span className="prov"> (error)</span>}</td>
              <td>
                <span className="lat">
                  <i style={{ width: `${Math.max(4, Math.round(((r.latency ?? 0) / longest) * 48))}px` }} aria-hidden="true" />
                  <span className="tn">{r.latency === null ? "–" : `${(r.latency / 1000).toFixed(1)} s`}</span>
                </span>
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
