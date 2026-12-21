import { useEffect, useRef } from "react";
import { Link } from "react-router-dom";

import { ALERT_BUDGET, count, rupees, type Transfer, when } from "./transfers";

/* A drum card opened up: a short report on one transfer, read from the dataset and the model's
   scores. It says what FraudLens would do with the transfer; it never claims the agent ran on it. */

function ordinal(n: number) {
  const tail = n % 100 >= 11 && n % 100 <= 13 ? "th" : ({ 1: "st", 2: "nd", 3: "rd" } as Record<number, string>)[n % 10] ?? "th";
  return `${count(n)}${tail}`;
}

function plural(n: number, one: string, many = `${one}s`) {
  return `${count(n)} ${n === 1 ? one : many}`;
}

function list(xs: string[]) {
  return xs.length < 2 ? xs.join("") : `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`;
}

export function TransferReport({ transfer: t, onClose }: { transfer: Transfer; onClose: () => void }) {
  const box = useRef<HTMLDialogElement>(null);
  const alerted = t.rank <= ALERT_BUDGET;

  useEffect(() => {
    const d = box.current;
    if (!d) return;
    if (typeof d.showModal === "function") {
      if (!d.open) d.showModal();
    } else {
      d.setAttribute("open", "");
    }
    return () => {
      if (typeof d.close === "function" && d.open) d.close();
    };
  }, []);

  return (
    <dialog
      ref={box}
      className={t.laundering ? "tr tr-hot" : "tr"}
      aria-labelledby="tr-title"
      onCancel={(e) => { e.preventDefault(); onClose(); }}
      onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}
    >
      <article className="tr-body">
        <header className="tr-top">
          <span className="dc-format">{t.format}</span>
          <time className="mono">{when(t.at)}</time>
          <button type="button" className="tr-close" onClick={onClose}>Close</button>
        </header>

        <h2 id="tr-title" className="tr-amt">{rupees(t.amount)}</h2>
        <p className="dc-route mono">
          <span>{t.from}</span>
          <svg viewBox="0 0 24 8" aria-hidden="true"><path d="M0 4h21M18 1l3 3-3 3" /></svg>
          <span>{t.to}</span>
        </p>

        <div className="tr-verdict">
          <span className="s-dot" aria-hidden="true" />
          {alerted ? "Becomes an alert" : "No alert from the model"}
        </div>

        <ul className="tr-facts">
          <li>
            Model score <b className="mono">{t.score.toFixed(4)}</b>, {ordinal(t.rank)} of {count(t.dayTotal)} scored
            transfers that day. Alerts are each day's top {ALERT_BUDGET}
            {alerted ? ", so this one opens a case." : ", so the model alone leaves it in the ledger."}
          </li>
          <li>
            The sender made {plural(t.sent72, "transfer")} to {plural(t.receivers72, "account")} in the 72 hours up
            to it, by {list(t.formats72)}.
          </li>
          <li>
            The receiver took in {plural(t.received72, "transfer")} from {plural(t.senders72, "account")} in the same
            window.
          </li>
          <li>
            Dataset label: {t.laundering ? <>laundering, part of a <b>{t.pattern}</b> attempt.</> : "normal."}
          </li>
        </ul>

        <p className="tr-next">
          {alerted
            ? "Next, the agent pulls the account's transfers, maps the money two hops out, reads the KYC profile, finds the rule that applies and drafts a cited report. A named analyst decides."
            : "Nothing more happens to it unless a rule or a person flags it."}
        </p>

        <footer className="tr-foot">
          <span>Synthetic data (IBM AML HI-Small). The agent has not run on this transfer.</span>
          <Link to="/demo" className="link-arrow" onClick={onClose}>
            Watch a real run<span aria-hidden="true"> →</span>
          </Link>
        </footer>
      </article>
    </dialog>
  );
}
