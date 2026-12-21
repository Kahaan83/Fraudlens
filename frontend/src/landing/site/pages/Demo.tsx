import { useCallback, useState } from "react";
import { useNavigate } from "react-router-dom";

import { liveDemoOnline } from "../../liveDemo";
import { CaseFrame } from "../CaseFrame";
import { RUN_MS, useOnceInView, useReplay } from "../replay";
import { RUN } from "../run";

export function Demo() {
  const navigate = useNavigate();
  const { state, playing, play, finish } = useReplay(1);
  const start = useCallback(() => play(), [play]);
  const ref = useOnceInView<HTMLDivElement>(start);
  const [live, setLive] = useState<"idle" | "checking" | "offline">("idle");

  async function openSandbox() {
    setLive("checking");
    if (await liveDemoOnline()) navigate("/login");
    else setLive("offline");
  }

  const progress = Math.min(1, state.elapsedMs / RUN_MS);

  return (
    <>
      <section className="page-hero">
        <div className="wrap narrow">
          <h1 className="enter">Watch a real run</h1>
          <p className="lede enter" style={{ animationDelay: "90ms" }}>
            Below is case {RUN.caseNo}, replayed at its recorded pace from FraudLens's own database: the alert that went
            in, the five tools the agent called, and the report it wrote. The report's text is the agent's own; each
            tool's result is summed up in plain words.
          </p>
          <div className="notice enter" role="note" style={{ animationDelay: "160ms" }}>
            <strong>Synthetic data.</strong> Every account, amount and customer here comes from IBM's synthetic
            dataset. Don't enter real account details anywhere on this site.
          </div>
        </div>
      </section>

      <section className="sect" aria-labelledby="run-h">
        <div className="wrap">
          <div className="run-bar">
            <h2 id="run-h" className="run-title">Case {RUN.caseNo}: input, steps, output</h2>
            <div className="run-controls">
              <div className="progress" role="progressbar" aria-label="Replay progress" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(progress * 100)}>
                <span style={{ transform: `scaleX(${progress})` }} />
              </div>
              <button type="button" className="btn-site btn-ghost" onClick={() => play()}>{playing ? "Restart" : "Replay"}</button>
              <button type="button" className="btn-site btn-ghost" onClick={finish} disabled={state.phase === "report"}>Skip to report</button>
            </div>
          </div>
          <div ref={ref}>
            <CaseFrame state={state} />
          </div>
          <div className="io">
            <div>
              <h3>Input</h3>
              <p>One alert: account <span className="mono">{RUN.alert.account}</span>, scored {RUN.alert.score} by the detection model on {RUN.alert.at}.</p>
            </div>
            <div>
              <h3>Steps</h3>
              <p>Five tool calls, {(RUN.steps.reduce((a, s) => a + s.ms, 0) / 1000).toFixed(1)} s of tool time; the rest of the {RUN.totalSeconds} s was the model reading and writing.</p>
            </div>
            <div>
              <h3>Output</h3>
              <p>Escalate, pattern CYCLE, one cited clause, and a suggestion to consider a mule debit hold. The evaluation's ground truth for this transfer: a laundering cycle.</p>
            </div>
          </div>
        </div>
      </section>

      <section className="sect" aria-labelledby="sandbox-h">
        <div className="wrap split">
          <div>
            <h2 id="sandbox-h">Try the live app</h2>
            <p className="lede">
              The full app runs on the team's laptop at the booth: the alert queue, live investigations, report
              sign-off and mule holds. Ask us at the booth for a demo account, or sign in if you have one.
            </p>
          </div>
          <div className="sandbox">
            <button type="button" className="btn-site btn-solid btn-lg" onClick={() => void openSandbox()} disabled={live === "checking"}>
              {live === "checking" ? "Checking the live app…" : "Open the live app"}
            </button>
            <p className="muted" role="status">
              {live === "offline"
                ? "The live app is offline right now: the laptop is off or between demos. The recorded run above shows the same flow."
                : "Accounts are made by the team. There is no public sign-up."}
            </p>
          </div>
        </div>
      </section>
    </>
  );
}
