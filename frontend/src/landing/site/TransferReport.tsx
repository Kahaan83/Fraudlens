import { useEffect, useRef } from "react";
import { Link } from "react-router-dom";

import { ALERT_BUDGET, count, rupees, type Transfer, when } from "./transfers";

/* A drum card opened up: a short report on one transfer, written for someone who has never seen an
   anti-money-laundering tool. Every fact is read from the dataset and the model's scores; the plain
   meanings say what such a sign usually means, never that the model used it. The report never claims
   the agent ran on the transfer. */

function ordinal(n: number) {
  const tail = n % 100 >= 11 && n % 100 <= 13 ? "th" : ({ 1: "st", 2: "nd", 3: "rd" } as Record<number, string>)[n % 10] ?? "th";
  return `${count(n)}${tail}`;
}

function plural(n: number, one: string, many = `${one}s`) {
  return `${count(n)} ${n === 1 ? one : many}`;
}

/** The dataset's pattern names, said in everyday words. */
const PATTERNS: Record<string, string> = {
  "SCATTER-GATHER": "money is split across many accounts and then collected back into one, so no single payment looks large",
  "GATHER-SCATTER": "money is pulled in from many accounts into one and then split out again, which blurs where it came from",
  STACK: "money is passed through layer after layer of accounts, so it gets harder to trace back to where it started",
};

const FORMATS: Record<Transfer["format"], string> = {
  ACH: "bank transfer", Cheque: "cheque", "Credit Card": "credit card", Wire: "wire transfer", Cash: "cash",
};

/** The reasons, in plain words, for and against flagging this transfer. */
export function reasons(t: Transfer): string[] {
  const alerted = t.rank <= ALERT_BUDGET;
  const out: string[] = [];
  out.push(
    `Our model gave it a risk score of ${Math.round(t.score * 100)} out of 100. That made it the ${ordinal(t.rank)} ` +
    `riskiest of the ${count(t.dayTotal)} transfers that day. Investigators only have time for the ` +
    `${ALERT_BUDGET} riskiest each day, so ${alerted ? "this one made the list." : "this one was nowhere near the list."}`,
  );
  const sender = `In the 3 days before, the sender made ${plural(t.sent72, "payment")} to ${t.receivers72 === 1 ? "1 account" : `${count(t.receivers72)} different accounts`}`;
  if (alerted && t.receivers72 >= 3) out.push(`${sender}. Spreading money across many accounts in a short time is a common way to hide it.`);
  else out.push(`${sender}.`);
  if (alerted && t.received72 === 1) out.push("The account that got the money received nothing else in those 3 days. An account that only exists to pass one payment along is a warning sign.");
  else out.push(`The account that got the money received ${plural(t.received72, "payment")} from ${plural(t.senders72, "account")} in those 3 days.`);
  return out;
}

export function TransferReport({ transfer: t, onClose }: { transfer: Transfer; onClose: () => void }) {
  const box = useRef<HTMLDialogElement>(null);
  const alerted = t.rank <= ALERT_BUDGET;
  const pattern = t.pattern ? PATTERNS[t.pattern] : undefined;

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
          {alerted ? "Flagged for a closer look" : "Not flagged"}
        </div>

        <p className="tr-lede">
          Account {t.from} sent {rupees(t.amount)} to account {t.to} by {FORMATS[t.format]}.
          {alerted
            ? " FraudLens picked it out as one of the day's most suspicious payments."
            : " FraudLens saw nothing unusual and let it through."}
        </p>

        <h3 className="tr-h">{alerted ? "Why it was flagged" : "Why it wasn't flagged"}</h3>
        <ul className="tr-facts">
          {reasons(t).map((r) => <li key={r}>{r}</li>)}
        </ul>

        <h3 className="tr-h">Was it right?</h3>
        <p className="tr-check">
          {t.laundering
            ? <>Yes. This practice data comes with an answer key, and it marks this payment as money laundering. It was one step in a scheme where {pattern ?? "money is moved to hide where it came from"}.</>
            : alerted
              ? "No. The answer key marks this as an ordinary payment, so an investigator would close it."
              : "Yes. The practice data's answer key marks this as an ordinary payment."}
        </p>

        <h3 className="tr-h">What happens next</h3>
        <p className="tr-next">
          {alerted
            ? "FraudLens's AI assistant gathers the evidence: the account's other payments, who it pays and who pays it, and what the customer said their business was. It writes a short report with sources. A person reads it and makes the final call. The AI never decides on its own."
            : "Nothing. The payment goes through as normal."}
        </p>

        <footer className="tr-foot">
          <span>Made-up practice data from IBM: no real people or money. The AI assistant has not looked at this payment.</span>
          <Link to="/demo" className="link-arrow" onClick={onClose}>
            Watch it investigate a case<span aria-hidden="true"> →</span>
          </Link>
        </footer>
      </article>
    </dialog>
  );
}
