import { STORY } from "../story";

/** The closing action. The live demo runs on a laptop, so the button checks it is up first. */
export function Close({ onSeeItWork, checking, offline }: { onSeeItWork: () => void; checking: boolean; offline: boolean }) {
  return (
    <section className="pitch pitch-close" aria-labelledby="close">
      <div className="wrap pitch-wrap">
        <h2 id="close">See case {STORY.caseNo} in the live app</h2>
        <p className="close-line">The same app runs live, with case {STORY.caseNo} and the rest of the alert queue.</p>
        <div className="close-action">
          <button className="btn btn-primary" onClick={onSeeItWork} disabled={checking}>See it work</button>
          <p className="landing-note" role="status">{offline ? "The live demo is offline. Try again later." : ""}</p>
        </div>
        <p className="landing-data">Synthetic data: IBM AML HI-Small, pseudonymised. No bank or customer data.</p>
      </div>
    </section>
  );
}
