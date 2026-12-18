import catchStill from "./stills/catch.webp";
import decideStill from "./stills/decide.webp";
import investigateStill from "./stills/investigate.webp";
import reportStill from "./stills/report.webp";
import type { ReactNode } from "react";

import { BEATS, ILLUSTRATIVE, money, STORY } from "./story";

// Frames of the live scene at each beat (captured from `/about?still=N`, light theme). The text
// beside them carries the content, so they are decorative to screen readers.
const STILLS = { catch: catchStill, investigate: investigateStill, report: reportStill, decide: decideStill };

/** The four beats as stacked still frames: the fallback for reduced motion, no WebGL, a weak device
 *  or a lost WebGL context. */
export function StoryStills({ intro }: { intro?: ReactNode }) {
  const longest = Math.max(...STORY.steps.map((s) => s.seconds));
  return (
    <div className="stills" data-testid="story-stills">
      {intro && <div className="stills-intro">{intro}</div>}
      {BEATS.map((beat, i) => (
        <section key={beat.id} className="still" aria-labelledby={`beat-${beat.id}`}>
          <p className="still-no">{i + 1} of {BEATS.length}</p>
          <h2 id={`beat-${beat.id}`}>{beat.title}</h2>
          <p>{beat.body}</p>
          <img className="still-frame" src={STILLS[beat.id]} alt="" width={960} height={600} loading="lazy" decoding="async" />
          {beat.id === "catch" && (
            <dl className="story-band">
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
            <dl className="story-band">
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
          {beat.id === "decide" && (
            <p className="landing-caption">{ILLUSTRATIVE.decide}</p>
          )}
        </section>
      ))}
    </div>
  );
}
