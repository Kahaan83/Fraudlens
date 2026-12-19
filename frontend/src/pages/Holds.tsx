import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { api, ApiError, type Role, type Schemas } from "../lib/api";
import { useMe } from "../lib/auth";
import { activeDeadline, countdownText, deadlineTone, demoNow } from "../lib/deadlines";
import { istTime } from "../lib/format";
import { openPrintable } from "../lib/printable";
import { useIsPhone } from "../lib/useIsPhone";

type Hold = Schemas["HoldOut"];
type Detail = Schemas["HoldDetail"];
type HoldEvent = Schemas["HoldEventIn"]["event"];

/** States in workflow order (fraudlens/workflow/holds.py, HoldState). */
const STATES: [Hold["state"], string][] = [
  ["proposed", "Proposed"], ["senior_approved", "Approved, not placed"], ["hold_placed", "Placed, notice pending"],
  ["awaiting_explanation", "Awaiting explanation"], ["explanation_overdue", "Explanation overdue"],
  ["under_decision", "Under decision"], ["referred_ncrp", "Referred to NCRP"], ["release_due", "Release due"],
  ["released", "Released"], ["archived", "Archived"],
];

const EVENT_LABELS: Record<HoldEvent, string> = {
  approve: "Approve hold", place_and_notify: "Place hold and notify", record_explanation: "Record explanation",
  decide_release: "Decide to release", decide_refer: "Refer to NCRP", release: "Release hold", archive: "Archive",
};
const ROLE_NAMES: Record<string, string> = { analyst: "an analyst", reviewer: "a reviewer", admin: "an admin" };
const TONE_WORDS = { ok: "On time", soon: "Due soon", overdue: "Overdue" } as const;
// The pack exists once the bank refers the hold (the API answers 409 before that).
const REFERRED: Hold["state"][] = ["referred_ncrp", "release_due", "released", "archived"];

function errorText(e: unknown) {
  return e instanceof ApiError ? e.detail : "Could not reach the FraudLens API.";
}

type Loaded = { key: string; details: Detail[]; fetchedAt: number; error: string | null };

export function Holds() {
  const me = useMe();
  const [attempt, setAttempt] = useState(0);
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [, setTick] = useState(0);
  const key = String(attempt);
  const reload = () => setAttempt((a) => a + 1);

  // The list has no allowed events or demo time; each hold's detail has both. A demo has a handful of holds.
  useEffect(() => {
    let live = true;
    api.get<Hold[]>("/holds")
      .then((holds) => Promise.all(holds.map((h) => api.get<Detail>(`/holds/${h.id}`))))
      .then(
        (details) => live && setLoaded({ key, details, fetchedAt: Date.now(), error: null }),
        (e: unknown) => live && setLoaded({ key, details: [], fetchedAt: Date.now(), error: errorText(e) }),
      );
    return () => { live = false; };
  }, [key]);

  // Countdowns move on their own between loads.
  useEffect(() => {
    const timer = setInterval(() => setTick((t) => t + 1), 30_000);
    return () => clearInterval(timer);
  }, []);

  const current = loaded?.key === key ? loaded : null;
  const groups = STATES
    .map(([state, label]) => ({ state, label, items: (current?.details ?? []).filter((d) => d.hold.state === state) }))
    .filter((g) => g.items.length > 0);

  return (
    <main className="page">
      <header>
        <h1>Mule holds</h1>
        <p className="page-lede">Debit holds on suspected mule accounts, by stage. Deadlines run on the demo clock. Working days skip weekends only; national holidays are not counted.</p>
      </header>

      {current === null && <p className="muted">Loading holds&hellip;</p>}
      {current?.error && (
        <div className="row-error" role="alert">
          <span>Holds did not load: {current.error}</span>
          <button type="button" className="btn" onClick={reload}>Try again</button>
        </div>
      )}
      {current && !current.error && groups.length === 0 && (
        <p className="muted">No holds yet. An analyst proposes one from a case the agent flagged as a likely mule account.</p>
      )}

      {me && current && groups.map((g) => (
        <section key={g.state} className="hold-group" aria-label={g.label}>
          <h2 className="group-title">{g.label} <span className="count tn">{g.items.length}</span></h2>
          <div className="hold-cards">
            {g.items.map((d) => (
              <HoldCard key={d.hold.id} detail={d} role={me.role} now={demoNow(d.now, current.fetchedAt)} onChanged={reload} />
            ))}
          </div>
        </section>
      ))}
    </main>
  );
}

function HoldCard({ detail, role, now, onChanged }: { detail: Detail; role: Role; now: number; onChanged: () => void }) {
  const hold = detail.hold;
  const phone = useIsPhone();
  const [open, setOpen] = useState<HoldEvent | null>(null);
  const [text, setText] = useState("");
  const [channel, setChannel] = useState<"electronic" | "offline">("electronic");
  const [edd, setEdd] = useState(false);
  const [noPolice, setNoPolice] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const allowed = Object.entries(detail.next_events) as [HoldEvent, string][];
  const mine = allowed.filter(([, r]) => r === role).map(([e]) => e);
  const others = allowed.filter(([, r]) => r !== role);
  const deadline = activeDeadline(hold);
  const msLeft = deadline ? Date.parse(deadline.at) - now : 0;
  const tone = deadlineTone(msLeft);

  async function send(event: HoldEvent, payload: Record<string, unknown>) {
    setBusy(true);
    setProblem(null);
    try {
      await api.post(`/holds/${hold.id}/events`, { event, expected_version: hold.version, payload });
      setOpen(null);
      onChanged();
    } catch (e) {
      setProblem(e instanceof ApiError && e.error === "VersionConflict"
        ? "This hold changed since the board loaded. Reload the board and try again."
        : errorText(e));
    } finally {
      setBusy(false);
    }
  }

  function start(event: HoldEvent) {
    setProblem(null);
    // Events with nothing to fill in go straight through.
    if (event === "approve" || event === "archive") void send(event, {});
    else { setText(""); setEdd(false); setNoPolice(false); setOpen(event); }
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    if (open === "place_and_notify") void send(open, { channel });
    if (open === "record_explanation") void send(open, { explanation: text.trim() });
    if (open === "decide_release" || open === "decide_refer") void send(open, { reason: text.trim() });
    if (open === "release") void send(open, { edd_satisfactory: true, police_direction: false });
  }

  const ready = open === "place_and_notify" || (open === "release" ? edd && noPolice : text.trim().length > 0);

  const top = (
    <div className="hold-top">
      <span className="id">{hold.account_key}</span>
      <Link className="id" to={`/cases/${hold.case_id}`}>Case {hold.case_id}</Link>
    </div>
  );
  const clock = (
    <>
      {deadline && (
        <div className="hold-deadline">
          <span className="label">{deadline.label}</span>
          <span className="tn">{istTime(deadline.at)}</span>
          {deadline.toned
            ? <span className={`tone tone-${tone}`}><span className="dot" aria-hidden="true" /><b>{TONE_WORDS[tone]}</b> <span className="tn">{countdownText(msLeft).replace("overdue ", "")}</span></span>
            : <span className="muted tn">{msLeft >= 0 ? `in ${countdownText(msLeft).replace(" left", "")}` : "passed"}</span>}
        </div>
      )}
    </>
  );

  return (
    <article className="hold-card">
      {phone ? <>{clock}{top}</> : <>{top}{clock}</>}
      {hold.decision_reason && <p className="hold-note">Bank&rsquo;s reason: {hold.decision_reason}</p>}
      {hold.explanation && <p className="hold-note">Customer&rsquo;s explanation: {hold.explanation}</p>}

      {problem && <p className="form-error" role="alert">{problem}</p>}

      {open ? (
        <form className="hold-form" onSubmit={submit}>
          {open === "place_and_notify" && (
            <fieldset className="radios">
              <legend className="label">How the customer is told</legend>
              <label><input type="radio" name={`ch-${hold.id}`} checked={channel === "electronic"} onChange={() => setChannel("electronic")} /> Electronic notice (takes effect now)</label>
              <label><input type="radio" name={`ch-${hold.id}`} checked={channel === "offline"} onChange={() => setChannel("offline")} /> Offline notice (next working day)</label>
            </fieldset>
          )}
          {(open === "record_explanation" || open === "decide_release" || open === "decide_refer") && (
            <label className="field">
              <span className="label">{open === "record_explanation" ? "Customer's explanation" : "Reason"}</span>
              <textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} />
            </label>
          )}
          {open === "release" && (
            <>
              <label className="check"><input type="checkbox" checked={edd} onChange={(e) => setEdd(e.target.checked)} /> Enhanced due diligence is satisfactory</label>
              <label className="check"><input type="checkbox" checked={noPolice} onChange={(e) => setNoPolice(e.target.checked)} /> No police direction to keep the hold</label>
            </>
          )}
          <div className="decide-actions">
            <button type="button" className="btn" onClick={() => setOpen(null)}>Cancel</button>
            <button type="submit" className="btn btn-primary" disabled={busy || !ready}>Confirm: {EVENT_LABELS[open]}</button>
          </div>
        </form>
      ) : (
        <div className="hold-actions">
          {mine.map((e) => {
            // next_events lists release from referred_ncrp, but the API refuses it until release_due passes.
            const early = e === "release" && hold.release_due !== null && Date.parse(hold.release_due) > now;
            return (
              <button key={e} type="button" className="btn" disabled={busy || early}
                title={early ? "Release opens on the date above" : undefined} onClick={() => start(e)}>{EVENT_LABELS[e]}</button>
            );
          })}
          {REFERRED.includes(hold.state) && (
            <button type="button" className="btn" onClick={() => openPrintable(`/holds/${hold.id}/ncrp.html`).catch((e) => setProblem(errorText(e)))}>
              Open NCRP pack
            </button>
          )}
        </div>
      )}
      {/* explanation_overdue allows an analyst event and reviewer events at once: one line per other role. */}
      {!open && [...new Set(others.map(([, r]) => r))].map((r) => (
        <p key={r} className="muted hold-wait">
          Waiting for {ROLE_NAMES[r] ?? r}: {others.filter(([, x]) => x === r).map(([e]) => EVENT_LABELS[e]).join(" or ")}.
        </p>
      ))}
    </article>
  );
}
