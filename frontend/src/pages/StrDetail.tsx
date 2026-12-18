import { useEffect, useState, type FormEvent } from "react";
import { Link, useLocation, useParams } from "react-router-dom";

import { api, ApiError, type Schemas } from "../lib/api";
import { useMe } from "../lib/auth";
import { istTime, sentenceCase } from "../lib/format";
import { openPrintable } from "../lib/printable";
import { usePinnedBar } from "../lib/usePinnedBar";
import { STR_STATUS } from "./StrQueue";

type StrOut = Schemas["StrOut"];

/** The STR body the API types as a plain object; mirrors fraudlens/workflow/str_draft.py (StrDraft). */
interface StrBody {
  reporting_entity: { name: string; registration_no: string };
  principal_officer: { name: string; designation: string; contact: string };
  subject_accounts: { account_key: string; role: string }[];
  transactions: { reference: string; ts: string; description: string }[];
  grounds_of_suspicion: string;
  typology: string;
  typology_rationale: string;
  citations: { clause_id: string; quote: string; supports: string }[];
  filing_timing: string;
  prepared_at: string;
  source: string;
  disclaimer: string;
}

type Loaded = { key: string; str: StrOut | null; error: string | null };
type Problem = { kind: "conflict" } | { kind: "error"; text: string } | null;

function errorText(e: unknown) {
  return e instanceof ApiError ? e.detail : "Could not reach the FraudLens API.";
}

export function StrDetail() {
  const { id = "" } = useParams();
  const me = useMe();
  const { phone, barRef, bannerRef } = usePinnedBar();
  const backTo = (useLocation().state as { from?: string } | null)?.from ?? "/str";
  const [attempt, setAttempt] = useState(0);
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [returning, setReturning] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<Problem>(null);
  const [printError, setPrintError] = useState<string | null>(null);

  const key = `${id}#${attempt}`;
  const reload = () => { setProblem(null); setReturning(false); setAttempt((a) => a + 1); };
  useEffect(() => {
    let live = true;
    api.get<StrOut>(`/str/${id}`).then(
      (str) => live && setLoaded({ key, str, error: null }),
      (e: unknown) => live && setLoaded({ key, str: null, error: e instanceof ApiError && e.status === 404 ? "There is no such STR." : errorText(e) }),
    );
    return () => { live = false; };
  }, [key, id]);

  const current = loaded?.key === key ? loaded : null;
  if (!current || !me) return <main className="page"><p className="muted">Loading the STR&hellip;</p></main>;
  if (!current.str) {
    return (
      <main className="page">
        <h1>STR {id}</h1>
        <div className="row-error" role="alert">
          <span>The STR did not load: {current.error}</span>
          <button type="button" className="btn" onClick={reload}>Try again</button>
        </div>
      </main>
    );
  }

  const str = current.str;
  const body = str.body as unknown as StrBody;
  // Sign-off is the reviewer role only (the API refuses admin), and never the analyst who escalated.
  const canAct = me.role === "reviewer" && str.status === "draft";
  const ownEscalation = str.prepared_by !== null && str.prepared_by === me.email;

  async function decide(payload: Record<string, unknown>) {
    setBusy(true);
    setProblem(null);
    try {
      await api.post(`/cases/${str.case_id}/transition`, { expected_version: str.case_version, ...payload });
      reload();
    } catch (e) {
      if (e instanceof ApiError && e.error === "VersionConflict") setProblem({ kind: "conflict" });
      else setProblem({ kind: "error", text: errorText(e) });
    } finally {
      setBusy(false);
    }
  }

  function submitReturn(event: FormEvent) {
    event.preventDefault();
    void decide({ action: "return_str", reason: reason.trim() });
  }

  async function printable() {
    setPrintError(null);
    try {
      await openPrintable(`/str/${str.id}/html`);
    } catch (e) {
      setPrintError(errorText(e));
    }
  }

  const conflict = problem?.kind === "conflict" && (
    <div className="banner" role="alert" ref={bannerRef}>
      <span>This case changed since you opened the STR. Reload to see the latest before you sign.</span>
      <button type="button" className="btn" onClick={reload}>Reload STR</button>
    </div>
  );

  return (
    <main className="case">
      <header className="band">
        <div className="band-top">
          <h1>STR {str.id}</h1>
          <Link className="back" to={backTo}>Back to STR review</Link>
        </div>
        <dl className="micr micr-5">
          <div><dt>Case</dt><dd><Link className="band-link id" to={`/cases/${str.case_id}`}>Case {str.case_id}</Link></dd></div>
          <div><dt>Prepared by</dt><dd>{str.prepared_by ?? "–"}</dd></div>
          <div><dt>Drafted (IST)</dt><dd className="tn">{istTime(str.created_at)}</dd></div>
          <div><dt>Signed off by</dt><dd>{str.signed_off_by ?? "–"}</dd></div>
          <div><dt>Status</dt><dd>{STR_STATUS[str.status] ?? str.status}</dd></div>
        </dl>
      </header>

      <article className={`str-doc${str.status === "signed_off" ? " signed" : ""}`}>
        <p className="str-disclaimer">{body.disclaimer}</p>
        <section className="sec">
          <h2 className="label">Grounds of suspicion</h2>
          {body.grounds_of_suspicion.split("\n\n").map((p, i) => <p key={i}>{p}</p>)}
          {body.source === "analyst_edit" && <p className="muted">The analyst edited these grounds before escalating.</p>}
        </section>
        <section className="sec">
          <h2 className="label">Typology</h2>
          <p><b>{sentenceCase(body.typology)}</b> {body.typology_rationale}</p>
        </section>
        <section className="sec">
          <h2 className="label">Accounts</h2>
          <ul className="plain">
            {body.subject_accounts.map((a) => <li key={a.account_key}><span className="id">{a.account_key}</span> <span className="muted">{a.role}</span></li>)}
          </ul>
        </section>
        <section className="sec">
          <h2 className="label">Transactions</h2>
          <table className="str-tx" aria-label="Transactions in the STR">
            <thead><tr><th scope="col">Reference</th><th scope="col">Time</th><th scope="col">Description</th></tr></thead>
            <tbody>
              {body.transactions.map((t) => (
                <tr key={t.reference}><td className="id" data-label="Reference">{t.reference}</td><td className="tn" data-label="Time">{t.ts.replace("T", " ").slice(0, 16)}</td><td data-label="Description">{t.description}</td></tr>
              ))}
            </tbody>
          </table>
        </section>
        <section className="sec">
          <h2 className="label">Citations</h2>
          <ul className="cites">
            {body.citations.map((c, i) => (
              <li key={`${c.clause_id}-${i}`} className="cite">
                <span className="id">{c.clause_id}</span><q>{c.quote}</q><small>Supports: {c.supports}</small>
              </li>
            ))}
          </ul>
        </section>
        <section className="sec">
          <h2 className="label">Filing</h2>
          <p>{body.filing_timing}</p>
          <p className="muted">{body.reporting_entity.name} ({body.reporting_entity.registration_no}). Principal officer: {body.principal_officer.name}, {body.principal_officer.designation}.</p>
        </section>
      </article>

      {phone && conflict}
      <footer className="decide" ref={barRef}>
        {!phone && conflict}
        {problem?.kind === "error" && <p className="form-error" role="alert">The decision was not saved: {problem.text}</p>}
        {printError && <p className="form-error" role="alert">The printable copy did not load: {printError}</p>}

        {canAct && returning ? (
          <form className="decide-form" onSubmit={submitReturn}>
            <label className="field">
              <span className="label">Reason for returning</span>
              <textarea rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
            </label>
            <div className="decide-actions">
              <button type="button" className="btn" onClick={() => setReturning(false)}>Cancel</button>
              <button type="submit" className="btn btn-primary" disabled={busy || !reason.trim()}>Return STR</button>
            </div>
          </form>
        ) : (
          <div className="decide-row">
            <p>
              {!canAct && (str.status === "draft"
                ? "A reviewer signs off drafts."
                : str.status === "signed_off" ? "Signed off." : "Returned to the analyst.")}
              {canAct && (ownEscalation
                ? "You approved this escalation, so another reviewer must sign it off (four-eyes rule)."
                : phone
                  ? (str.prepared_by
                    ? `${str.prepared_by} approved this escalation. You sign it off as the second reviewer (four-eyes rule).`
                    : "A second reviewer signs this off (four-eyes rule).")
                  : "Sign-off is recorded under your name in the audit log.")}
            </p>
            <button type="button" className="btn" onClick={() => void printable()}>Open printable copy</button>
            {canAct && <button type="button" className="btn" onClick={() => { setReturning(true); setProblem(null); }}>Return to analyst</button>}
            {canAct && (
              <button type="button" className="btn btn-primary" disabled={busy || ownEscalation}
                onClick={() => void decide({ action: "sign_off" })}>Sign off STR</button>
            )}
          </div>
        )}
      </footer>
    </main>
  );
}
