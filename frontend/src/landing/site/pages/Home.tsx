import type { CSSProperties } from "react";
import { useCallback } from "react";
import { Link } from "react-router-dom";

import { CaseFrame } from "../CaseFrame";
import { FINISHED, useOnceInView, useReplay } from "../replay";
import { RUN } from "../run";
import { SITE } from "../site";

export function Home() {
  const { state, play } = useReplay(1.6);
  const start = useCallback(() => play(), [play]);
  const frameRef = useOnceInView<HTMLDivElement>(start);

  return (
    <>
      <section className="hero" data-enter>
        <div className="wrap hero-grid">
          <div className="hero-copy">
            <p className="hero-tag enter" style={{ "--d": "0ms" } as CSSProperties}>
              <span className="pulse-dot" aria-hidden="true" />
              {SITE.team} · Booth {SITE.booth}
            </p>
            <h1 className="enter" style={{ "--d": "80ms" } as CSSProperties}>
              The AML investigator that shows its work.
            </h1>
            <p className="lede enter" style={{ "--d": "180ms" } as CSSProperties}>
              FraudLens is an AI agent for anti-money-laundering teams at Indian banks: it investigates each flagged
              transfer, drafts a report that cites its evidence and the regulation, and leaves the decision to a person.
            </p>
            <div className="hero-actions enter" style={{ "--d": "280ms" } as CSSProperties}>
              <Link to="/demo" className="btn-site btn-solid btn-lg">Try it</Link>
              <Link to="/how" className="btn-site btn-ghost btn-lg">See how it works</Link>
            </div>
            <dl className="hero-facts enter" style={{ "--d": "380ms" } as CSSProperties}>
              <div><dt>One real run</dt><dd><span className="mono">{RUN.steps.length}</span> tool calls</dd></div>
              <div><dt>Start to report</dt><dd><span className="mono">{RUN.totalSeconds}</span> s</dd></div>
              <div><dt>Who decides</dt><dd>A named analyst</dd></div>
            </dl>
          </div>
          <div className="hero-shot enter" style={{ "--d": "260ms" } as CSSProperties}>
            <CaseFrame state={FINISHED} compact />
          </div>
        </div>
        <a href="#product" className="scroll-cue" aria-label="See the product">
          <span aria-hidden="true" />
        </a>
      </section>

      <section id="product" className="sect">
        <div className="wrap">
          <div className="band-head">
            <h2>An alert goes in. A cited case report comes out.</h2>
            <p className="lede">
              This is case {RUN.caseNo}, recorded from the database and replayed at 1.6× speed: a laundering cycle in synthetic bank
              data. The agent called five tools, named the pattern and recommended escalation. It does not close the
              case.
            </p>
          </div>
          <div ref={frameRef}>
            <CaseFrame state={state} compact />
          </div>
          <div className="band-actions">
            <button type="button" className="btn-site btn-ghost" onClick={() => play()}>Replay the run</button>
            <Link to="/demo" className="link-arrow">Walk through every step<span aria-hidden="true"> →</span></Link>
          </div>
        </div>
      </section>
    </>
  );
}
