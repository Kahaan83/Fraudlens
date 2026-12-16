import type { LiveStep, ToolCall } from "../lib/report";

/** A call this slow, or answered by a different provider than the first step's, is marked amber. */
export const SLOW_MS = 5000;

type Row = { step: number; tool: string; args: string; provider: string | null; latency: number | null; error: boolean };

function argsText(args: Record<string, unknown>) {
  return Object.entries(args)
    .map(([k, v]) => `${k}: ${typeof v === "string" ? v : JSON.stringify(v)}`)
    .join(" · ");
}

/**
 * tool_calls keeps every run's steps (a rerun adds, never deletes) and has no run column, so a
 * run ends where a step number comes round again. Rows arrive in insert order.
 */
export function splitRuns(trace: ToolCall[]): ToolCall[][] {
  const runs: ToolCall[][] = [];
  let seen = new Set<number>();
  for (const t of trace) {
    if (runs.length === 0 || seen.has(t.step)) { runs.push([]); seen = new Set(); }
    runs[runs.length - 1].push(t);
    seen.add(t.step);
  }
  return runs;
}

/**
 * The latest run's steps, plus live steps it has not stored yet, in step order. `runningSince`
 * (set while investigating: the claim time) tells a stored old run from the one now running.
 */
export function traceRows(trace: ToolCall[], live: LiveStep[], runningSince?: string): { rows: Row[]; earlier: number } {
  const runs = splitRuns(trace);
  let current = runs.at(-1) ?? [];
  if (runningSince && current.length && Date.parse(current[0].created_at) < Date.parse(runningSince)) current = [];
  const earlier = runs.length - (current.length ? 1 : 0);
  const rows: Row[] = current.map((t) => ({
    step: t.step, tool: t.tool, args: argsText(t.args), provider: t.provider, latency: t.latency_ms,
    error: Boolean(t.result_summary && (t.result_summary as { is_error?: boolean }).is_error),
  }));
  const stored = new Set(rows.map((r) => r.step));
  for (const s of live) {
    if (!stored.has(s.step)) {
      stored.add(s.step);
      rows.push({ step: s.step, tool: s.tool, args: "", provider: s.provider, latency: s.latency_ms, error: s.is_error });
    }
  }
  return { rows: rows.sort((x, y) => x.step - y.step), earlier };
}

export function ToolTrace({ trace, live, runningSince }: { trace: ToolCall[]; live: LiveStep[]; runningSince?: string }) {
  const { rows, earlier } = traceRows(trace, live, runningSince);
  const note = earlier > 0 && (
    <p className="muted pad">{earlier === 1 ? "One earlier run is" : `${earlier} earlier runs are`} kept in the audit log, not shown here.</p>
  );
  if (rows.length === 0) return <>{note}<p className="muted pad">No tool calls in this run yet.</p></>;
  const longest = Math.max(...rows.map((r) => r.latency ?? 0), 1);
  const first = rows[0].provider;
  return (
    <>
    {note}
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
    </>
  );
}
