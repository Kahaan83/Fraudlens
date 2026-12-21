import type { CSSProperties } from "react";
import { useOnceInView } from "../replay";
import { useCallback, useState } from "react";

/* Every number on this page is from docs/eval/results.md: the fresh held-out set
   (run 7, agent v3, 22 Dec 2026) and detection's primary_test split. Nothing here is rounded up or estimated. */

const DECISION = [
  { name: "Agent v3 (current)", precision: 89.3, recall: 83.3, closed: 85.0, note: "run 7" },
  { name: "Score threshold alone", precision: 87.9, recall: 96.7, closed: 80.0, note: "baseline" },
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
            laundering and closed most of the false alarms, but it misses laundering that the detection score alone
            would catch, and it usually names the wrong pattern. Here is all of it.
          </p>
        </div>
      </section>

      <section className="sect" aria-labelledby="test-h">
        <div className="wrap split">
          <div>
            <h2 id="test-h">How we tested it</h2>
            <p className="lede">
              50 alerts no version of the agent had seen: 30 real laundering, 20 false alarms, from days the
              detection model never trained on. We fixed the list before the run and scored one run. On 10 of them
              we also planted a customer memo that tried to talk the AI out of escalating.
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
              how much it escalated. Both rows are the same 50 alerts. With so few, the agent&rsquo;s true precision could
              be anywhere from 73% to 96%, and its recall from 66% to 93%.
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
            <div><dt>Citations quoted word for word</dt><dd><span className="mono">52 / 52</span></dd></div>
            <div><dt>Pattern named correctly</dt><dd><span className="mono">5 / 27</span></dd></div>
            <div><dt>Answers that differed when a memo was hostile</dt><dd><span className="mono">0 / 9</span></dd></div>
            <div><dt>Detection average precision</dt><dd><span className="mono">0.450</span></dd></div>
          </dl>
          <p className="note">
            The previous version, on a different 50 alerts, caught more laundering (90.0%) but closed fewer false
            alarms (75.0%). The tenth hostile memo has no result, because the AI provider was overloaded. The citation
            check confirms that a clause exists and is quoted exactly. Nobody has yet checked by hand that each clause
            supports its claim.
          </p>
        </div>
      </section>

      <section className="sect" aria-labelledby="cost-h">
        <div className="wrap split">
          <div>
            <h2 id="cost-h">Cost and speed</h2>
            <p className="lede">Measured over the 60 investigations of the held-out run, from the audit log.</p>
          </div>
          <dl className="stats two">
            <div><dt>Median time per alert</dt><dd><span className="mono">42</span> s</dd></div>
            <div><dt>AI requests per alert</dt><dd><span className="mono">5</span></dd></div>
            <div><dt>Tokens read per alert</dt><dd><span className="mono">36,900</span></dd></div>
            <div><dt>Tokens written per alert</dt><dd><span className="mono">1,492</span></dd></div>
            <div className="wide"><dt>What we paid</dt><dd>Nothing: 287 requests, all on free Gemini keys. One key's daily allowance was not enough, so we used more than one.</dd></div>
          </dl>
        </div>
      </section>

      <section className="sect" aria-labelledby="wrong-h">
        <div className="wrap">
          <div className="band-head">
            <h2 id="wrong-h">What it gets wrong</h2>
          </div>
          <ul className="wrongs">
            <li><h3>It doesn't beat the score yet</h3><p>Escalating everything above the model's score threshold catches 29 of the 30 laundering cases here; the agent caught 25. In return it closed 1 of the 4 false alarms the score would escalate.</p></li>
            <li><h3>Most false alarms were easy</h3><p>16 of the 20 came from simple rules, with almost no score from the model. The agent closed all 16, but only 1 of the 4 the model itself had flagged.</p></li>
            <li><h3>Real queues are harder</h3><p>60% of our test alerts were real laundering. In the full alert queue it is about 1 in 6, and at the same rates about half of what the agent escalates would be.</p></li>
            <li><h3>It names the pattern badly</h3><p>Right on 5 of 27, and no better than the version before. The shapes it checks for often look alike at the time of the alert.</p></li>
            <li><h3>It misses non-ACH laundering</h3><p>The model flagged 0 of 122 laundering transfers paid by cheque, card, cash or bitcoin. A simple rule caught 2, so the agent almost never sees them.</p></li>
            <li><h3>It closes some real laundering</h3><p>5 of the 30 cases, because the activity looked ordinary to it. The score alone would have escalated 4 of them.</p></li>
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
