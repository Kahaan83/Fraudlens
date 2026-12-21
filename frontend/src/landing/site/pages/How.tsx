import type { CSSProperties } from "react";
import { Link } from "react-router-dom";

type Node = { id: string; lane: "soft" | "agent" | "person"; title: string; body: string; mono?: boolean };

const FLOW: Node[] = [
  { id: "flag", lane: "soft", title: "Model flags a transfer", body: "A scoring model and three rules mark unusual transfers. Each one becomes an alert." },
  { id: "get_transactions", lane: "agent", title: "get_transactions", body: "The account's transfers in and out, per currency.", mono: true },
  { id: "get_network", lane: "agent", title: "get_network", body: "Who the money moved between, two hops out. Cycles, fan-in, fan-out.", mono: true },
  { id: "get_customer_profile", lane: "agent", title: "get_customer_profile", body: "What the customer declared: business, income band, risk.", mono: true },
  { id: "search_regulations", lane: "agent", title: "search_regulations", body: "The clauses of Indian AML rules that apply.", mono: true },
  { id: "draft_report", lane: "agent", title: "draft_report", body: "A report with a recommendation. Every citation is checked before it saves.", mono: true },
  { id: "decide", lane: "person", title: "An analyst decides", body: "Approve, edit or reject the recommendation." },
  { id: "sign", lane: "person", title: "A reviewer signs", body: "A second person signs the report to FIU-IND, or a mule hold." },
];

const SOURCES = [
  "Prevention of Money-laundering Act, 2002",
  "PML (Maintenance of Records) Rules, 2005",
  "RBI KYC Directions for commercial banks, 2025",
  "RBI KYC Second Amendment Directions, 2026",
  "RBI KYC Amendment Directions for payments banks, 2026",
  "RBI Fraud Risk Management Directions for commercial banks, 2026",
  "RBI Master Directions on Fraud Risk Management, 2024 (kept, marked withdrawn)",
  "RBI Master Direction on KYC, 2016 (kept, marked withdrawn, so it is never cited as current)",
  "The FATF Recommendations",
];

export function How() {
  return (
    <>
      <section className="page-hero">
        <div className="wrap narrow">
          <h1 className="enter">How FraudLens works</h1>
          <p className="lede enter" style={{ animationDelay: "90ms" }}>
            Banks in India have to watch for money laundering and report suspicious transactions to the Financial
            Intelligence Unit (FIU-IND). Software raises alerts; people check them. Checking one alert means pulling
            the account's history, tracing where the money went, comparing it to what the customer declared and finding
            the rule that applies. FraudLens does that legwork and hands the decision back.
          </p>
        </div>
      </section>

      <section className="sect" aria-labelledby="steps-h">
        <div className="wrap">
          <div className="band-head">
            <h2 id="steps-h">The agent's steps</h2>
            <p className="lede">
              The agent picks which tools to call and in what order. This is the usual path, and the one case 222 took.
              The tools only read; none of them can move money, close a case or file anything.
            </p>
          </div>
          <div className="s-legend" aria-hidden="true">
            <span><i className="lg soft" />Software</span>
            <span><i className="lg agent" />AI agent</span>
            <span><i className="lg person" />A person</span>
          </div>
          <ol className="flow">
            {FLOW.map((n, i) => (
              <li key={n.id} className={`flow-node ${n.lane}`} style={{ "--i": i } as CSSProperties}>
                <span className="flow-pin" aria-hidden="true" />
                <div className={n.mono ? "flow-title mono" : "flow-title"}>{n.title}</div>
                <p>{n.body}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <section className="sect" aria-labelledby="tools-h">
        <div className="wrap split">
          <div>
            <h2 id="tools-h">Tools and data</h2>
            <p className="lede">
              Everything here is synthetic or public. No real bank's data is used, and account numbers reach the AI
              only as case pseudonyms like <span className="mono">ACC-25UT</span>.
            </p>
          </div>
          <dl className="spec">
            <div>
              <dt>Transactions</dt>
              <dd>IBM's synthetic anti-money-laundering dataset (HI-Small), split by time so the model is tested on days it never saw.</dd>
            </div>
            <div>
              <dt>Detection</dt>
              <dd>A gradient-boosted model with network features, <span className="mono">fl-xgb-graph-9b5806c1</span>, plus three rules.</dd>
            </div>
            <div>
              <dt>The agent</dt>
              <dd>Google's <span className="mono">gemini-3.5-flash-lite</span>, with Groq as a fallback, calling five tools through a tool server (MCP).</dd>
            </div>
            <div>
              <dt>Regulations</dt>
              <dd>
                1,724 clauses from nine sources, searched by meaning and by keyword:
                <ul className="sources">{SOURCES.map((s) => <li key={s}>{s}</li>)}</ul>
              </dd>
            </div>
          </dl>
        </div>
      </section>

      <section className="sect" aria-labelledby="gates-h">
        <div className="wrap">
          <div className="band-head">
            <h2 id="gates-h">Where a person has to approve</h2>
            <p className="lede">The agent recommends. These three steps need a named person, and the software refuses them otherwise.</p>
          </div>
          <ol className="gates">
            <li>
              <h3>Escalate or close</h3>
              <p>An analyst reads the report and its evidence, then approves, edits or rejects the agent's recommendation.</p>
            </li>
            <li>
              <h3>File the suspicious transaction report</h3>
              <p>A compliance reviewer signs the draft for FIU-IND. It can't be the analyst who approved the escalation: two different people, always.</p>
            </li>
            <li>
              <h3>Hold a mule account</h3>
              <p>A reviewer approves any debit hold, and the deadlines from the RBI's mule-account directions run on a visible clock.</p>
            </li>
          </ol>
          <p className="note">Every decision is written to an audit log that is chained, so an edited entry shows up.</p>
          <div className="band-actions">
            <Link to="/demo" className="btn-site btn-solid">Watch a real run</Link>
            <Link to="/trust" className="link-arrow">How well it works<span aria-hidden="true"> →</span></Link>
          </div>
        </div>
      </section>
    </>
  );
}
