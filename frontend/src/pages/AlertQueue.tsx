import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";

import { api, ApiError, type Schemas } from "../lib/api";
import { istTime, sentenceCase } from "../lib/format";
import { STATUS_LABELS } from "../lib/status";
import { useIsPhone } from "../lib/useIsPhone";

type Alert = Schemas["AlertOut"];
type AlertPage = Schemas["AlertPage"];


function errorText(e: unknown) {
  return e instanceof ApiError ? e.detail : "Could not reach the FraudLens API.";
}

function alertsPath(status: string | null, cursor?: string) {
  const query = new URLSearchParams({ limit: "50" });
  if (status) query.set("status", status);
  if (cursor) query.set("cursor", cursor);
  return `/alerts?${query}`;
}

type Loaded = { key: string; items: Alert[]; next: string | null; error: string | null };

export function AlertQueue() {
  const phone = useIsPhone();
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [params, setParams] = useSearchParams();
  const status = params.get("status");
  const navigate = useNavigate();
  // The case page's back link returns here with the same filter.
  const location = useLocation();
  const back = { from: `${location.pathname}${location.search}` };
  const [attempt, setAttempt] = useState(0);
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [more, setMore] = useState<{ busy: boolean; error: string | null }>({ busy: false, error: null });

  // A new filter or a retry is a new key; the page shows loading until that key's answer lands.
  const key = `${status ?? ""}#${attempt}`;
  useEffect(() => {
    let live = true;
    api.get<AlertPage>(alertsPath(status)).then(
      (page) => live && setLoaded({ key, items: page.items, next: page.next_cursor, error: null }),
      (e: unknown) => live && setLoaded({ key, items: [], next: null, error: errorText(e) }),
    );
    return () => { live = false; };
  }, [key, status]);

  const current = loaded?.key === key ? loaded : null;

  function pickStatus(next: string | null) {
    setMore({ busy: false, error: null });
    setParams(next ? { status: next } : {});
  }

  async function loadMore() {
    if (!current?.next) return;
    setMore({ busy: true, error: null });
    try {
      const page = await api.get<AlertPage>(alertsPath(status, current.next));
      setLoaded((prev) => prev && prev.key === key
        ? { ...prev, items: [...prev.items, ...page.items], next: page.next_cursor }
        : prev);
      setMore({ busy: false, error: null });
    } catch (e) {
      setMore({ busy: false, error: errorText(e) });
    }
  }

  return (
    <main className="page">
      <header>
        <h1>Alert queue</h1>
        <p className="page-lede">Highest score first. Open a case to read the agent&rsquo;s report and decide.</p>
      </header>

      {phone && (
        <div className="filter-toggle">
          <button type="button" className="btn" aria-expanded={filtersOpen} aria-controls="queue-filters"
            onClick={() => setFiltersOpen((o) => !o)}>Filters</button>
          <span className="muted">{status ? STATUS_LABELS[status] ?? status : "All statuses"}</span>
        </div>
      )}
      {(!phone || filtersOpen) && (
        <div id="queue-filters" className="chips" role="group" aria-label="Filter by status">
        <button type="button" className="chip" aria-pressed={status === null} onClick={() => pickStatus(null)}>All</button>
        {Object.entries(STATUS_LABELS).map(([value, label]) => (
          <button key={value} type="button" className="chip" aria-pressed={status === value} onClick={() => pickStatus(value)}>
            {label}
          </button>
        ))}
        </div>
      )}

      {phone ? (
        <div className="card-list" aria-busy={current === null}>
          {current === null && <p className="muted">Loading alerts&hellip;</p>}
          {current?.error && (
            <div className="row-error" role="alert">
              <span>Alerts did not load: {current.error}</span>
              <button type="button" className="btn" onClick={() => setAttempt((a) => a + 1)}>Try again</button>
            </div>
          )}
          {current && !current.error && current.items.length === 0 && (
            <p className="muted">{status ? "No alerts with this status." : "No alerts yet."}</p>
          )}
          <ul aria-label="Alerts" className="alert-cards">
            {current?.items.map((a) => (
              <li key={a.id} className="alert-card">
                <div className="ac-top">
                  <span className="ac-score tn">{a.score === null ? <span className="muted">&ndash;</span> : a.score.toFixed(2)}</span>
                  {a.case_id === null
                    ? <span className="muted">No case yet</span>
                    : <Link className="id ac-link" to={`/cases/${a.case_id}`} state={back}>Case {a.case_id}</Link>}
                </div>
                <div className="ac-rules">
                  {a.rule_ids.map((r) => <span key={r} className="pill">{r}</span>)}
                  {a.rule_ids.length === 0 && a.model_version && <span className="pill">Model</span>}
                  {a.dataset === "india" && <span className="pill">India</span>}
                </div>
                <div className={`status s-${a.case_status}`}>
                  <span className="dot" aria-hidden="true" />
                  {STATUS_LABELS[a.case_status] ?? a.case_status}
                </div>
                <div className="ac-meta muted">
                  <span className="id">{a.transaction_id}</span>
                  <span className="tn">{istTime(a.ts)}</span>
                  {a.typology && <span>{sentenceCase(a.typology)}</span>}
                </div>
              </li>
            ))}
          </ul>
        </div>
      ) : (
      <div className="table-card">
        <table className="queue" aria-label="Alerts" aria-busy={current === null}>
          <thead>
            <tr>
              <th scope="col">Case</th>
              <th scope="col">Transaction</th>
              <th scope="col">Time (IST)</th>
              <th scope="col" className="r">Score</th>
              <th scope="col">Rules</th>
              <th scope="col">Typology</th>
              <th scope="col">Status</th>
            </tr>
          </thead>
          <tbody>
            {current === null && <tr className="note-row"><td colSpan={7}>Loading alerts&hellip;</td></tr>}
            {current?.error && (
              <tr className="note-row">
                <td colSpan={7}>
                  <div className="row-error" role="alert">
                    <span>Alerts did not load: {current.error}</span>
                    <button type="button" className="btn" onClick={() => setAttempt((a) => a + 1)}>Try again</button>
                  </div>
                </td>
              </tr>
            )}
            {current && !current.error && current.items.length === 0 && (
              <tr className="note-row"><td colSpan={7}>{status ? "No alerts with this status." : "No alerts yet."}</td></tr>
            )}
            {current?.items.map((a) => (
              <tr
                key={a.id}
                className={a.case_id === null ? undefined : "linked"}
                onClick={(event) => {
                  // The case link handles its own click; the rest of the row is a bigger target for the mouse.
                  if (a.case_id === null || (event.target as Element).closest("a")) return;
                  navigate(`/cases/${a.case_id}`, { state: back });
                }}
              >
                <td>
                  {a.case_id === null
                    ? <span className="muted">No case yet</span>
                    : <Link className="id" to={`/cases/${a.case_id}`} state={back}>Case {a.case_id}</Link>}
                </td>
                <td className="id tx-cell" title={a.transaction_id}>{a.transaction_id}</td>
                <td className="tn">{istTime(a.ts)}</td>
                <td className="r tn">{a.score === null ? <span className="muted">&ndash;</span> : a.score.toFixed(2)}</td>
                <td>
                  {a.rule_ids.map((r) => <span key={r} className="pill">{r}</span>)}
                  {a.rule_ids.length === 0 && a.model_version && <span className="pill">Model</span>}
                  {a.dataset === "india" && <span className="pill">India</span>}
                </td>
                <td>{a.typology ? sentenceCase(a.typology) : <span className="muted">&ndash;</span>}</td>
                <td className={`status s-${a.case_status}`}>
                  <span className="dot" aria-hidden="true" />
                  {STATUS_LABELS[a.case_status] ?? a.case_status}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      )}

      {current?.next && (
        <div className="more">
          <button type="button" className="btn" onClick={loadMore} disabled={more.busy}>
            {more.busy ? "Loading…" : "Load more alerts"}
          </button>
          {more.error && <span className="form-error" role="alert">More alerts did not load: {more.error}</span>}
        </div>
      )}
    </main>
  );
}
