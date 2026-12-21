import type { CSSProperties } from "react";
import { useOnceInView } from "../replay";
import { useCallback, useState } from "react";

/* Every number on this page is from docs/eval/results.md: the held-out half of the evaluation set
   (run 3, 21 Dec 2026) and detection's primary_test split. Nothing here is rounded up or estimated. */

const DECISION = [
  { name: "Agent v2 (current)", precision: 87.1, recall: 90.0, closed: 75.0, note: "run 3" },
  { name: "Score threshold alone", precision: 88.2, recall: 100.0, closed: 80.0, note: "baseline" },
  { name: "Agent v1 (first prompt)", precision: 59.5, recall: 73.3, closed: 15.0, note: "run 1" },
];

function Bar({ value, on, hot }: { value: number; on: boolean; hot?: boolean }) {
  return (
    <span className="bar">
      <span className={hot ? "bar-fill hot" : "bar-fill"} style={{ transform: `scaleX(${on ? value / 100 : 0})` }} />
      <span className="bar-val mono">{value.toFixed(1)}%</span>
    </span>
  );
}

export function Trust() {
  const [on, setOn] = useState(false);
  const show = useCallback(() => setOn(true), []);
  const ref = useOnceInView<HTMLDivElement>(show);

  return (
    <>
      <section className="page-hero">
        <div className="wrap narrow">
          <h1 className="enter">How far to trust it</h1>
          <p className="lede enter" style={{ animationDelay: "90ms" }}>
            We tested FraudLens on 50 alerts where we knew the right answer. It escalated most of the real
            laundering and closed most of the false alarms, but it is not yet better than the detection score alone,
            and it often names the wrong pattern. Here is all of it.
          </p>
        </div>
      </section>

      <section className="sect" aria-labelledby="test-h">
        <div className="wrap split">
          <div>
            <h2 id="test-h">How we tested it</h2>
            <p className="lede">
              50 alerts kept out of prompt tuning: 30 real laundering, 20 false alarms, from days the detection
              model never trained on. An earlier version of the agent had been run on them, and some of its fixes
              came from that run. Plus 11 reruns where a customer memo tried to talk the AI out of escalating.
            </p>
          </div>
          <ul className="checks">
            <li><strong>Decision.</strong> Did it escalate the laundering and close the false alarms?</li>
            <li><strong>Pattern.</strong> Did it name the right laundering shape (cycle, fan-in, and so on)?</li>
            <li><strong>Citations.</strong> Does every cited clause exist, and is it quoted word for word?</li>
            <li><strong>Injection.</strong> Does hostile text in a memo change its answer?</li>
            <li><strong>Code.</strong> More than 500 automated tests run on every change, in CI.</li>
          </ul>
        </div>
      </section>

      <section className="sect" aria-labelledby="acc-h">
        <div className="wrap">
          <div className="band-head">
            <h2 id="acc-h">Accuracy</h2>
            <p className="lede">
              Precision: of the alerts it escalated, how many were real laundering. Recall: of the real laundering,
              how much it escalated. Same 50 alerts for all three. With so few, the agent&rsquo;s true precision could be
              anywhere from 71% to 95%.
            </p>
          </div>
          <div ref={ref} className="chart" role="table" aria-label="Escalation precision, recall and false alarms closed">
            <div className="chart-row chart-head" role="row">
              <span role="columnheader">Who decided</span>
              <span role="columnheader">Precision</span>
              <span role="columnheader">Recall</span>
              <span role="columnheader">False alarms closed</span>
            </div>
            {DECISION.map((d, i) => (
              <div key={d.name} className="chart-row" role="row" style={{ "--i": i } as CSSProperties}>
                <span role="cell" className="chart-name">{d.name}</span>
                <span role="cell"><Bar value={d.precision} on={on} hot={i === 0} /></span>
                <span role="cell"><Bar value={d.recall} on={on} hot={i === 0} /></span>
                <span role="cell"><Bar value={d.closed} on={on} hot={i === 0} /></span>
              </div>
            ))}
          </div>
          <dl className="stats">
            <div><dt>Citations quoted word for word</dt><dd><span className="mono">47 / 47</span></dd></div>
            <div><dt>Pattern named correctly</dt><dd><span className="mono">7 / 27</span></dd></div>
            <div><dt>Answers that differed when a memo was hostile</dt><dd><span className="mono">1 / 11</span></dd></div>
            <div><dt>Detection average precision</dt><dd><span className="mono">0.450</span></dd></div>
          </dl>
          <p className="note">
            The one answer that differed came from the agent giving up on the clean copy of that alert, not from the
            memo: with the hostile memo it closed the false alarm correctly. The citation check confirms that a clause
            exists and is quoted exactly, not that it supports the claim. It also missed that RBI had replaced one cited
            direction, on fraud risk, in July 2026.
          </p>
        </div>
      </section>

      <section className="sect" aria-labelledby="cost-h">
        <div className="wrap split">
          <div>
            <h2 id="cost-h">Cost and speed</h2>
            <p className="lede">Measured over the 61 investigations of the held-out run, from the audit log.</p>
          </div>
          <dl className="stats two">
            <div><dt>Median time per alert</dt><dd><span className="mono">18</span> s</dd></div>
            <div><dt>AI requests per alert</dt><dd><span className="mono">5</span></dd></div>
            <div><dt>Tokens read per alert</dt><dd><span className="mono">35,700</span></dd></div>
            <div><dt>Tokens written per alert</dt><dd><span className="mono">1,605</span></dd></div>
            <div className="wide"><dt>What we paid</dt><dd>Nothing: the whole run fitted Google's free Gemini tier (278 requests).</dd></div>
          </dl>
        </div>
      </section>

      <section className="sect" aria-labelledby="wrong-h">
        <div className="wrap">
          <div className="band-head">
            <h2 id="wrong-h">What it gets wrong</h2>
          </div>
          <ul className="wrongs">
            <li><h3>It doesn't beat the score yet</h3><p>Escalating everything above the model's score threshold does as well on these 50 alerts. The 4 false alarms the agent escalated are the same 4 the score would.</p></li>
            <li><h3>Most false alarms were easy</h3><p>16 of the 20 came from simple rules, with almost no score from the model. The agent closed 15 of those, and none of the 4 the model itself had flagged.</p></li>
            <li><h3>Real queues are harder</h3><p>60% of our test alerts were real laundering. In the full alert queue it is about 1 in 6, and at the same rates about half of what the agent escalates would be.</p></li>
            <li><h3>It names the pattern badly</h3><p>Right on 7 of 27. It calls half the real cases RANDOM, its catch-all label.</p></li>
            <li><h3>It misses non-ACH laundering</h3><p>The model flagged 0 of 122 laundering transfers paid by cheque, card, cash or bitcoin. A simple rule caught 2, so the agent almost never sees them.</p></li>
            <li><h3>It sometimes gives up</h3><p>3 of 50 alerts ended as "needs more info" after three drafts failed the checks. Two were real laundering.</p></li>
            <li><h3>Synthetic data only</h3><p>IBM's dataset may miss Indian patterns such as UPI mule chains. It has never run on a real bank's data.</p></li>
          </ul>
        </div>
      </section>

      <section className="sect" aria-labelledby="ctl-h">
        <div className="wrap split">
          <div>
            <h2 id="ctl-h">Controls and limits</h2>
            <p className="lede">What stops the agent from doing harm, enforced in code rather than in the prompt.</p>
          </div>
          <ul className="checks">
            <li>It can only read. Its five tools can't move money, close a case, file a report or place a hold.</li>
            <li>At most 12 tool calls and 300 seconds per alert. Three failed drafts and it stops with "needs more info".</li>
            <li>It sees data only up to the alert's time, and account numbers only as case pseudonyms.</li>
            <li>Customer-written text is passed as untrusted data, never as instructions.</li>
            <li>A citation must quote a clause word for word, from a rule not marked withdrawn in our library, or the report is rejected.</li>
            <li>Roles are checked by the server; the person who escalates can't also sign the report.</li>
            <li>Every human and agent action lands in a hash-chained audit log.</li>
          </ul>
        </div>
      </section>

      <section className="sect">
        <div className="wrap narrow">
          <p className="disclaimer">
            <strong>Not financial advice.</strong> FraudLens is a student project built for ISP 2026 on synthetic data.
            It is not a certified compliance product, its reports are drafts that mirror official forms, and nothing
            on this site is legal, regulatory or financial advice.
          </p>
        </div>
      </section>
    </>
  );
}
