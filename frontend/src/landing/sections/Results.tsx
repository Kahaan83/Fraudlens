import { RESULTS } from "../story";

/** Only real figures: detection AP from the model card. P9's evaluation numbers join here, with their
 *  denominators, once docs/eval/results.md has them (RESULTS.evalRun). */
export function Results() {
  const ap = RESULTS.detectionAp;
  return (
    <section className="pitch" aria-labelledby="results">
      <div className="wrap pitch-wrap results">
        <div className="results-text">
          <h2 id="results">Detection results on held-out data</h2>
          <p className="figure-note">
            A random ranking scores close to zero there, because laundering is about one transaction in a thousand.
            The data is synthetic, so this measures how the model ranks, not how it would do on your book.
          </p>
        </div>
        <dl className="figures">
          <div>
            <dt>Average precision on two held-out days the model never trained on</dt>
            <dd className="tn">{ap.value.toFixed(3)}</dd>
          </div>
        </dl>
      </div>
    </section>
  );
}
