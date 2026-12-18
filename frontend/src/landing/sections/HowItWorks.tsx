import type { CSSProperties } from "react";

import { money, STORY } from "../story";

const RECOMMENDATION = { escalate: "Escalate", close: "Close" } as const;

/** The pipeline, shown with the app's own case header, tool trace and decision bar as live HTML,
 *  filled from the demo case. The frame is a picture of the app: nothing in it can be pressed. */
export function HowItWorks() {
  const longest = Math.max(...STORY.steps.map((s) => s.seconds));
  return (
    <section className="pitch" aria-labelledby="how-it-works">
      <div className="wrap pitch-wrap">
        <div className="pitch-head">
          <h2 id="how-it-works">How a case moves through FraudLens</h2>
          <p>
            Detection flags the transaction, the agent investigates in the open, and a named analyst makes the call.
            Below is the app's own case view for case {STORY.caseNo}.
          </p>
        </div>
        <ol className="flow">
          <li><b>Detection</b> a scored alert from the transaction model</li>
          <li><b>Investigation</b> six tool calls, each with its time</li>
          <li><b>Decision</b> an analyst approves, edits, rejects or closes</li>
        </ol>
        <div className="ui app-frame" role="img" inert
          aria-label={`The FraudLens case view for case ${STORY.caseNo}: the agent's ${STORY.steps.length} tool calls and the analyst's decision bar`}>
          <header className="band">
            <div className="band-top"><p className="band-title">Case {STORY.caseNo}</p></div>
            <dl className="micr micr-6">
              <div><dt>Account</dt><dd className="id">{STORY.account}</dd></div>
              <div><dt>Amount</dt><dd className="tn">{money(STORY.amount.value, STORY.amount.currency)}</dd></div>
              <div><dt>Score</dt><dd className="tn">{STORY.score.toFixed(4)}</dd></div>
              <div><dt>Typology</dt><dd>{STORY.typology}</dd></div>
              <div><dt>Agent recommends</dt><dd>{RECOMMENDATION[STORY.recommendation]}</dd></div>
              <div><dt>Status</dt><dd>Report ready</dd></div>
            </dl>
          </header>
          <table className="trace">
            <colgroup><col className="c-step" /><col className="c-tool" /><col /></colgroup>
            <thead><tr><th scope="col">Step</th><th scope="col">Tool</th><th scope="col" className="r">Latency</th></tr></thead>
            <tbody>
              {STORY.steps.map((step, i) => (
                <tr key={i}>
                  <td className="tn">{i + 1}</td>
                  <td className="id">{step.tool}</td>
                  <td>
                    <span className="lat">
                      <i style={{ "--w": (step.seconds / longest).toFixed(3) } as CSSProperties} />
                      <span className="tn">{step.seconds.toFixed(1)} s</span>
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <footer className="decide">
            <div className="decide-row">
              <p>The agent recommends. You decide, and the decision is recorded in the audit log.</p>
              <span className="btn">Edit report</span>
              <span className="btn">Reject</span>
              <span className="btn">Close with reason</span>
              <span className="btn btn-primary">Approve escalation</span>
            </div>
          </footer>
        </div>
      </div>
    </section>
  );
}
