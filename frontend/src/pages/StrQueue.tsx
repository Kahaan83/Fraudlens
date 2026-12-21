import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";

import { api, ApiError, type Schemas } from "../lib/api";
import { istTime } from "../lib/format";
import { useIsPhone } from "../lib/useIsPhone";

type StrSummary = Schemas["StrSummary"];

export const STR_STATUS: Record<string, string> = { draft: "Draft", signed_off: "Signed off", returned: "Returned" };

// Drafts are the reviewer's work, so they are the default; "all" is an explicit choice.
const FILTERS: [string, string][] = [["draft", "Waiting for sign-off"], ["signed_off", "Signed off"], ["returned", "Returned"], ["all", "All"]];

type Loaded = { key: string; items: StrSummary[]; error: string | null };

export function StrQueue() {
  const phone = useIsPhone();
  const [params, setParams] = useSearchParams();
  const filter = params.get("status") ?? "draft";
  const navigate = useNavigate();
  const location = useLocation();
  const back = { from: `${location.pathname}${location.search}` };
  const [attempt, setAttempt] = useState(0);
  const [loaded, setLoaded] = useState<Loaded | null>(null);

  const key = `${filter}#${attempt}`;
  useEffect(() => {
    let live = true;
    const query = filter === "all" ? "" : `?status=${filter}`;
    api.get<StrSummary[]>(`/str${query}`).then(
      (items) => live && setLoaded({ key, items, error: null }),
      (e: unknown) => live && setLoaded({ key, items: [], error: e instanceof ApiError ? e.detail : "Could not reach the FraudLens API." }),
    );
    return () => { live = false; };
  }, [key, filter]);

  const current = loaded?.key === key ? loaded : null;

  return (
    <main className="page">
      <header>
        <h1>STR review</h1>
        <p className="page-lede">Drafts an analyst escalated, oldest first. A reviewer other than the analyst who escalated signs each one off.</p>
      </header>

      <div className="chips" role="group" aria-label="Filter by status">
        {FILTERS.map(([value, label]) => (
          <button key={value} type="button" className="chip" aria-pressed={filter === value}
            onClick={() => setParams(value === "draft" ? {} : { status: value })}>
            {label}
          </button>
        ))}
      </div>

      {phone ? (
        <div aria-busy={current === null}>
          {current === null && <p className="muted">Loading STRs&hellip;</p>}
          {current?.error && (
            <div className="row-error" role="alert">
              <span>STRs did not load: {current.error}</span>
              <button type="button" className="btn" onClick={() => setAttempt((a) => a + 1)}>Try again</button>
            </div>
          )}
          {current && !current.error && current.items.length === 0 && (
            <p className="muted">{filter === "draft" ? "No drafts are waiting for sign-off." : "No STRs with this status."}</p>
          )}
          <ul className="alert-cards" aria-label="STR drafts">
            {current?.items.map((s) => (
              <li key={s.id} className="alert-card">
                <div className="ac-top">
                  <span className={`status str-${s.status}`}><span className="dot" aria-hidden="true" />{STR_STATUS[s.status] ?? s.status}</span>
                  <Link className="id ac-link" to={`/str/${s.id}`} state={back}>STR {s.id}</Link>
                </div>
                <div className="ac-meta muted">
                  <span>Prepared by {s.prepared_by ?? "–"}</span>
                  <span className="tn">{istTime(s.created_at)}</span>
                  {s.signed_off_by && <span>Signed off by {s.signed_off_by}</span>}
                </div>
                <Link className="id ac-case" to={`/cases/${s.case_id}`}>Case {s.case_id}</Link>
              </li>
            ))}
          </ul>
        </div>
      ) : (
      <div className="table-card">
        <table aria-label="STR drafts" aria-busy={current === null}>
          <thead>
            <tr>
              <th scope="col">STR</th>
              <th scope="col">Case</th>
              <th scope="col">Prepared by</th>
              <th scope="col">Drafted (IST)</th>
              <th scope="col">Signed off by</th>
              <th scope="col">Status</th>
            </tr>
          </thead>
          <tbody>
            {current === null && <tr className="note-row"><td colSpan={6}>Loading STRs&hellip;</td></tr>}
            {current?.error && (
              <tr className="note-row">
                <td colSpan={6}>
                  <div className="row-error" role="alert">
                    <span>STRs did not load: {current.error}</span>
                    <button type="button" className="btn" onClick={() => setAttempt((a) => a + 1)}>Try again</button>
                  </div>
                </td>
              </tr>
            )}
            {current && !current.error && current.items.length === 0 && (
              <tr className="note-row"><td colSpan={6}>{filter === "draft" ? "No drafts are waiting for sign-off." : "No STRs with this status."}</td></tr>
            )}
            {current?.items.map((s) => (
              <tr key={s.id} className="linked" onClick={(event) => {
                if ((event.target as Element).closest("a")) return;
                navigate(`/str/${s.id}`, { state: back });
              }}>
                <td><Link className="id" to={`/str/${s.id}`} state={back}>STR {s.id}</Link></td>
                <td><Link className="id" to={`/cases/${s.case_id}`}>Case {s.case_id}</Link></td>
                <td>{s.prepared_by ?? <span className="muted">&ndash;</span>}</td>
                <td className="tn">{istTime(s.created_at)}</td>
                <td>{s.signed_off_by ?? <span className="muted">&ndash;</span>}</td>
                <td className={`status str-${s.status}`}><span className="dot" aria-hidden="true" />{STR_STATUS[s.status] ?? s.status}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      )}
    </main>
  );
}
