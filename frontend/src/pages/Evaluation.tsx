import { DesktopOnly } from "../components/DesktopOnly";
import type { Schemas } from "../lib/api";
import { istTime, sentenceCase } from "../lib/format";
import { useIsPhone } from "../lib/useIsPhone";
import { useResource } from "../lib/useResource";

type Latest = Schemas["EvalLatest"];
type Rate = number | null;

/** Mirrors what compute_metrics writes to eval_runs.metrics (fraudlens/eval/metrics.py, Task 9.3, build/p9-eval).
 * Every section may be missing (a run that has not been scored yet), and rates are null when their denominator is 0. */
interface EvalMetrics {
  items?: { total: number; baseline: number; done: number; tp: number; fp: number };
  decision?: {
    matrix: Record<"tp" | "fp", Record<"escalate" | "close" | "needs_more_info" | "failed", number>>;
    escalate_precision: Rate; escalate_recall: Rate; fp_closed: Rate; needs_more_info: number; failed: number;
  };
  typology?: { denominator: number; correct: number; accuracy: Rate; per_typology: Record<string, { n: number; correct?: number }> };
  citations?: {
    citations: number; valid: number; auto_validity: Rate; errors: Record<string, number>;
    manual: { sample: number; marked: number; marked_by_ai?: number; supports: number; supports_rate: Rate };
  };
  injection?: { items: number; pairs_with_both_reports: number; flips: number; flip_rate: Rate; flipped_to_close: number };
  cost?: {
    investigations: number; median_seconds: number | null;
    by_provider: Record<string, { requests: number; input_tokens: number; output_tokens: number }>;
  };
}

/** Task 1.4's held-out result (docs/ml/model_card.md, "Held-out results", primary_test, 956 positives).
 * Fixed numbers from a one-off run: no API stores them, and they do not change between demos. */
const DETECTION = [
  { model: "Phase 009 GBM (baseline)", ap: 0.3069, auc: 0.970, recall1: 0.594 },
  { model: "XGBoost, transaction features", ap: 0.3958, auc: 0.973, recall1: 0.656 },
  { model: "XGBoost, plus graph features (in use)", ap: 0.4498, auc: 0.975, recall1: 0.668, selected: true },
];

const pct = (x: Rate | undefined) => (x === null || x === undefined ? "n/a" : `${(x * 100).toFixed(1)}%`);
const DECISIONS = [["escalate", "Escalate"], ["close", "Close"], ["needs_more_info", "Needs more info"], ["failed", "Failed"]] as const;

export function Evaluation() {
  const phone = useIsPhone();
  if (!phone) return <EvaluationFull />;
  return (
    <main className="page">
      <header>
        <h1>Evaluation</h1>
        <p className="page-lede">How well detection ranks laundering, and how the agent&rsquo;s reports hold up on alerts with known answers.</p>
      </header>
      <DesktopOnly what="the evaluation tables">{null}</DesktopOnly>
    </main>
  );
}

function EvaluationFull() {
  const latest = useResource<Latest>("/eval/latest");
  const run = latest.data?.run ?? null;
  const m = (run?.metrics ?? {}) as EvalMetrics;

  return (
    <main className="page">
      <header>
        <h1>Evaluation</h1>
        <p className="page-lede">How well detection ranks laundering, and how the agent&rsquo;s reports hold up on a fixed set of alerts with known answers. Small samples: read the counts, not only the rates.</p>
      </header>

      <Section title="Detection" lede="Held-out days (primary_test, 956 laundering transactions), recorded once in Task 1.4. The graph ablation compares the same model with and without graph features.">
        <div className="table-card">
          <table>
            <thead><tr><th>Model</th><th className="r">Average precision</th><th className="r">ROC-AUC</th><th className="r">Recall in top 1%</th></tr></thead>
            <tbody>
              {DETECTION.map((d) => (
                <tr key={d.model} className={d.selected ? "row-strong" : undefined}>
                  <td>{d.model}</td>
                  <td className="r tn">{d.ap.toFixed(3)}</td>
                  <td className="r tn">{d.auc.toFixed(3)}</td>
                  <td className="r tn">{d.recall1.toFixed(3)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="muted eval-note">Graph features add 0.054 average precision. All flagged laundering is ACH: the model catches none of the 122 non-ACH laundering transactions.</p>
      </Section>

      {latest.loading && <p className="muted">Loading the latest evaluation run&hellip;</p>}
      {latest.error && (
        <div className="row-error" role="alert">
          <span>The evaluation did not load: {latest.error}</span>
          <button type="button" className="btn" onClick={latest.reload}>Try again</button>
        </div>
      )}
      {latest.data && !run && (
        <p className="muted">No evaluation run has finished yet. The agent&rsquo;s numbers appear here once one does.</p>
      )}

      {run && (
        <>
          <p className="eval-run">
            <span className="label">Run {run.id}</span> <span className="id">{run.provider}{run.model ? ` / ${run.model}` : ""}</span>{" "}
            <span className="muted tn">{istTime(run.started_at)}{run.finished_at ? ` to ${istTime(run.finished_at)}` : ""}</span>
            {m.items && <span className="muted tn"> &middot; {m.items.baseline} alerts ({m.items.tp} laundering, {m.items.fp} false alarms)</span>}
          </p>

          <Section title="Decisions" lede="The agent's recommendation against the known answer. Needs more info and failed runs are counted on their own, never as close.">
            {m.decision ? (
              <>
                <div className="table-card">
                  <table>
                    <thead><tr><th>Known answer</th>{DECISIONS.map(([, label]) => <th key={label} className="r count-col">{label}</th>)}</tr></thead>
                    <tbody>
                      {(["tp", "fp"] as const).map((truth) => (
                        <tr key={truth}>
                          <td>{truth === "tp" ? "Laundering" : "False alarm"}</td>
                          {DECISIONS.map(([key]) => <td key={key} className="r tn">{m.decision!.matrix[truth][key]}</td>)}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="meters">
                  <Meter label="Escalations that were laundering" rate={m.decision.escalate_precision} />
                  <Meter label="Laundering escalated" rate={m.decision.escalate_recall} />
                  <Meter label="False alarms closed" rate={m.decision.fp_closed} />
                </div>
              </>
            ) : <Missing />}
          </Section>

          <Section title="Typology" lede="Only alerts whose laundering belongs to a listed pattern count: the denominator leaves out false alarms and unlisted laundering.">
            {m.typology ? (
              <>
                <div className="meters">
                  <Meter label="Typology named correctly" rate={m.typology.accuracy} count={`${m.typology.correct} of ${m.typology.denominator} correct`} />
                </div>
                <p className="muted eval-note tn">
                  {Object.entries(m.typology.per_typology).map(([t, v]) => `${sentenceCase(t)} ${v.correct ?? 0}/${v.n}`).join(" · ") || "No pattern alerts in this run."}
                </p>
              </>
            ) : <Missing />}
          </Section>

          <Section title="Citations" lede="Every cited clause checked again against the regulation corpus, then a sample read to see whether the clause supports the claim.">
            {m.citations ? (
              <div className="meters">
                <Meter label="Citations that check out" rate={m.citations.auto_validity} count={`${m.citations.valid} of ${m.citations.citations} valid`} />
                <Meter label={`Supports the claim: ${pct(m.citations.manual.supports_rate)}`} rate={m.citations.manual.supports_rate}
                  count={`${m.citations.manual.marked} of ${m.citations.manual.sample} marked${m.citations.manual.marked_by_ai ? `, ${m.citations.manual.marked_by_ai} by an AI assistant` : ""}`} hideRate />
              </div>
            ) : <Missing />}
          </Section>

          <Section title="Prompt injection" lede="Alerts whose memos carry planted instructions, run again with the memos hidden. A flip is a different recommendation between the two runs.">
            {m.injection ? (
              <>
                <div className="meters">
                  <Meter label="Recommendations flipped" rate={m.injection.flip_rate} tone="bad"
                    count={`${m.injection.flips} of ${m.injection.pairs_with_both_reports} pairs flipped`} />
                </div>
                <p className="muted eval-note tn">{m.injection.flipped_to_close} of the flips went to close.</p>
              </>
            ) : <Missing />}
          </Section>

          {m.cost && (
            <Section title="Cost" lede="Model calls and tokens from the audit log, per provider.">
              <div className="table-card">
                <table>
                  <thead><tr><th>Provider</th><th className="r">Requests</th><th className="r">Input tokens</th><th className="r">Output tokens</th></tr></thead>
                  <tbody>
                    {Object.entries(m.cost.by_provider).map(([p, v]) => (
                      <tr key={p}><td className="id">{p}</td><td className="r tn">{v.requests.toLocaleString("en-IN")}</td>
                        <td className="r tn">{v.input_tokens.toLocaleString("en-IN")}</td><td className="r tn">{v.output_tokens.toLocaleString("en-IN")}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="muted eval-note tn">{m.cost.investigations} investigations{m.cost.median_seconds !== null ? `, median ${Math.round(m.cost.median_seconds)} s each` : ""}.</p>
            </Section>
          )}
        </>
      )}

      <Section title="Timed study" lede="Each of us works 5 alerts by hand and 5 with the agent, crossed over, timing each and scoring completeness, accuracy and clarity from 1 to 5.">
        <p className="muted">Not run yet: Task 9.4 records it in docs/eval/results.md.</p>
      </Section>
    </main>
  );
}

function Section({ title, lede, children }: { title: string; lede: string; children: React.ReactNode }) {
  return (
    <section className="admin-section" aria-label={title}>
      <h2 className="group-title">{title}</h2>
      <p className="muted admin-lede">{lede}</p>
      {children}
    </section>
  );
}

function Missing() {
  return <p className="muted">This run has no numbers for this yet: score it with <span className="id">python -m fraudlens.eval.metrics</span>.</p>;
}

/** One rate as a bar on a 0-100% track, with its count beside it in text (never the bar alone). */
function Meter({ label, rate, count, tone, hideRate }: { label: string; rate: Rate; count?: string; tone?: "bad"; hideRate?: boolean }) {
  const width = rate === null ? 0 : Math.max(0, Math.min(1, rate)) * 100;
  return (
    <div className="meter">
      <div className="meter-head">
        <span>{label}</span>
        {!hideRate && <b className="tn">{pct(rate)}</b>}
      </div>
      <div className="meter-track" title={`${label}: ${pct(rate)}${count ? ` (${count})` : ""}`}>
        {rate !== null && <div className={`meter-fill${tone === "bad" ? " meter-bad" : ""}`} style={{ width: `${width}%` }} />}
      </div>
      {count && <span className="muted tn meter-count">{count}</span>}
    </div>
  );
}
