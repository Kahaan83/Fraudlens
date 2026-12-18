import { BEATS, STORY } from "./story";

const money = (value: number, currency: string) =>
  `${value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ${currency}`;

/** The four beats as stacked still frames: the fallback for reduced motion and no WebGL. */
export function StoryStills() {
  const longest = Math.max(...STORY.steps.map((s) => s.seconds));
  return (
    <div className="stills">
      {BEATS.map((beat, i) => (
        <section key={beat.id} className="still" aria-labelledby={`beat-${beat.id}`}>
          <p className="still-no">{i + 1} of {BEATS.length}</p>
          <h2 id={`beat-${beat.id}`}>{beat.title}</h2>
          <p>{beat.body}</p>
          {beat.id === "catch" && (
            <dl className="band">
              <div><dt>Amount</dt><dd>{money(STORY.amount.value, STORY.amount.currency)}</dd></div>
              <div><dt>Hops</dt><dd>{STORY.hops}</dd></div>
              <div><dt>Score</dt><dd>{STORY.score.toFixed(4)}</dd></div>
            </dl>
          )}
          {beat.id === "investigate" && (
            <ol className="steps" aria-label="Agent steps">
              {STORY.steps.map((step, j) => (
                <li key={j}>
                  <span className="mono">{step.tool}</span>
                  <span className="bar" style={{ width: `${(step.seconds / longest) * 100}%` }} aria-hidden="true" />
                  <span className="mono">{step.seconds.toFixed(1)} s</span>
                </li>
              ))}
            </ol>
          )}
          {beat.id === "report" && (
            <dl className="band">
              <div><dt>Case</dt><dd>{STORY.caseNo}</dd></div>
              <div><dt>Account</dt><dd className="mono">{STORY.account}</dd></div>
              <div><dt>Typology</dt><dd>{STORY.typology}</dd></div>
              <div><dt>Cited</dt><dd className="mono">{STORY.citations.join(", ")}</dd></div>
            </dl>
          )}
          {beat.id === "decide" && (
            <p className="decision">
              The agent recommends {STORY.recommendation === "escalate" ? "escalation" : "closing the case"}. You decide.
              <span className="mono"> {STORY.deciderInitials}</span>
            </p>
          )}
        </section>
      ))}
    </div>
  );
}
