import { useState } from "react";

import { DesktopOnly } from "../components/DesktopOnly";
import { api, type Role, type Schemas } from "../lib/api";
import { useMe } from "../lib/auth";
import { istTime } from "../lib/format";
import { errorText, useResource } from "../lib/useResource";

type User = Schemas["UserOut"];
type Rule = Schemas["RuleOut"];
type Model = Schemas["ModelOut"];
type AuditPage = Schemas["AuditPage"];
type AuditEvent = Schemas["AuditEventOut"];
type Verify = Schemas["AuditVerifyOut"];
type Clock = Schemas["ClockOut"];

const ROLES: Role[] = ["analyst", "reviewer", "admin"];
const STEPS = [["+1 h", 3600], ["+1 day", 86_400], ["+7 days", 604_800]] as const;

export function Admin() {
  return (
    <main className="page">
      <header>
        <h1>Admin</h1>
        <p className="page-lede">Demo clock, users, detection rules, model versions and the audit log. Every change here is written to the audit log.</p>
      </header>
      <DesktopOnly what="the admin tools">
        <DemoClock />
        <Users />
        <Rules />
        <Models />
        <AuditLog />
      </DesktopOnly>
    </main>
  );
}

function Section({ title, lede, children }: { title: string; lede?: string; children: React.ReactNode }) {
  return (
    <section className="admin-section" aria-label={title}>
      <h2 className="group-title">{title}</h2>
      {lede && <p className="muted admin-lede">{lede}</p>}
      {children}
    </section>
  );
}

function LoadError({ what, error, retry }: { what: string; error: string; retry: () => void }) {
  return (
    <div className="row-error" role="alert">
      <span>{what} did not load: {error}</span>
      <button type="button" className="btn" onClick={retry}>Try again</button>
    </div>
  );
}

function DemoClock() {
  const clock = useResource<Clock>("/demo/clock");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  async function advance(seconds: number) {
    setBusy(true);
    setProblem(null);
    try {
      clock.set(await api.post<Clock>("/demo/clock", { advance_seconds: seconds }));
    } catch (e) {
      setProblem(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  const offset = clock.data?.offset_seconds ?? 0;
  return (
    <Section title="Demo clock" lede="Moves mule-hold deadlines forward for the demo. Alerts, cases and the audit log keep real time.">
      {clock.error && <LoadError what="The demo clock" error={clock.error} retry={clock.reload} />}
      <div className="clock">
        <div className="clock-now">
          <span className="label">Demo time (IST)</span>
          <span className="clock-time tn">{clock.data ? istTime(clock.data.now) : "–"}</span>
          <span className="muted tn">{offset === 0 ? "Same as real time" : `${(offset / 3600).toFixed(offset % 3600 ? 1 : 0)} h ahead of real time`}</span>
        </div>
        <div className="hold-actions">
          {STEPS.map(([label, seconds]) => (
            <button key={label} type="button" className="btn" disabled={busy || !clock.data} onClick={() => void advance(seconds)}>{label}</button>
          ))}
        </div>
      </div>
      {problem && <p className="form-error" role="alert">{problem}</p>}
    </Section>
  );
}

function Users() {
  const me = useMe();
  const users = useResource<User[]>("/users");
  const [problem, setProblem] = useState<string | null>(null);

  async function change(user: User, role: Role) {
    setProblem(null);
    try {
      const saved = await api.patch<User>(`/users/${user.id}`, { role });
      users.set((users.data ?? []).map((u) => (u.id === saved.id ? saved : u)));
    } catch (e) {
      setProblem(`${user.email} was not changed: ${errorText(e)}`);
    }
  }

  return (
    <Section title="Users" lede="A role decides what each person can do. Admins cannot change their own role.">
      {problem && <p className="form-error" role="alert">{problem}</p>}
      <div className="table-card">
        <table>
          <thead><tr><th>Name</th><th>Email</th><th>Role</th></tr></thead>
          <tbody>
            {users.loading && <tr className="note-row"><td colSpan={3}>Loading users&hellip;</td></tr>}
            {users.error && <tr className="note-row"><td colSpan={3}><LoadError what="Users" error={users.error} retry={users.reload} /></td></tr>}
            {users.data?.map((u) => (
              <tr key={u.id}>
                <td>{u.display_name ?? <span className="muted">&ndash;</span>}</td>
                <td className="id">{u.email}</td>
                <td>
                  <select className="select" aria-label={`Role of ${u.email}`} value={u.role} disabled={u.id === me?.id}
                    onChange={(e) => void change(u, e.target.value as Role)}>
                    {ROLES.map((r) => <option key={r} value={r}>{r[0].toUpperCase() + r.slice(1)}</option>)}
                  </select>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Section>
  );
}

function Rules() {
  const rules = useResource<Rule[]>("/rules");
  const [busy, setBusy] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  async function toggle(rule: Rule) {
    setBusy(rule.id);
    setProblem(null);
    try {
      const saved = await api.patch<Rule>(`/rules/${rule.id}`, { enabled: !rule.enabled });
      rules.set((rules.data ?? []).map((r) => (r.id === saved.id ? saved : r)));
    } catch (e) {
      setProblem(`${rule.id} was not changed: ${errorText(e)}`);
    } finally {
      setBusy(null);
    }
  }

  return (
    <Section title="Detection rules" lede="A disabled rule stops raising alerts from the next replayed transaction. The model keeps scoring.">
      {problem && <p className="form-error" role="alert">{problem}</p>}
      <div className="table-card">
        <table>
          <thead><tr><th>Rule</th><th className="desc-col">What it looks for</th><th>Parameters</th><th>Enabled</th></tr></thead>
          <tbody>
            {rules.loading && <tr className="note-row"><td colSpan={4}>Loading rules&hellip;</td></tr>}
            {rules.error && <tr className="note-row"><td colSpan={4}><LoadError what="Rules" error={rules.error} retry={rules.reload} /></td></tr>}
            {rules.data?.map((r) => (
              <tr key={r.id}>
                <td className="id">{r.id}</td>
                <td className="wrap-cell">{r.description}</td>
                <td className="id muted wrap-cell" title={JSON.stringify(r.params, null, 1)}>{paramsText(r.params)}</td>
                <td>
                  <label className="switch">
                    <input type="checkbox" role="switch" aria-label={`${r.id} enabled`} checked={r.enabled}
                      disabled={busy === r.id} onChange={() => void toggle(r)} />
                    <span>{r.enabled ? "On" : "Off"}</span>
                  </label>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Section>
  );
}

/** {"band": 0.1, "thresholds": {...13 currencies}} -> "band 0.1, thresholds (13 values)"; the full JSON is in the tooltip. */
function paramsText(params: Record<string, unknown>) {
  return Object.entries(params).map(([k, v]) => {
    if (v !== null && typeof v === "object") return `${k} (${Object.keys(v).length} values)`;
    return `${k} ${typeof v === "string" ? v : JSON.stringify(v)}`;
  }).join(", ");
}

/** 0.4498 -> "0.450"; 400 -> "400": counts are not rates. */
function metricText(x: number) {
  return Number.isInteger(x) ? x.toLocaleString("en-IN") : x.toFixed(3);
}

/** A UUID is unreadable in a table: its first 8 characters, with the whole id in the tooltip. */
function shortId(id: string) {
  return /^[0-9a-f]{8}-[0-9a-f-]{27}$/i.test(id) ? id.slice(0, 8) : id;
}

/** Model metrics have no fixed shape (whoever registers a model chooses them): show the numeric ones. */
function numericMetrics(m: Record<string, unknown>) {
  return Object.entries(m).filter((e): e is [string, number] => typeof e[1] === "number");
}

function Models() {
  const models = useResource<Model[]>("/models");
  const keys = [...new Set((models.data ?? []).flatMap((m) => numericMetrics(m.metrics).map(([k]) => k)))];
  const cols = 3 + keys.length;
  return (
    <Section title="Model versions" lede="The active model scores every replayed transaction. Metrics are as recorded when the model was registered.">
      <div className="table-card">
        <table>
          <thead><tr><th>Version</th><th>Registered</th>{keys.map((k) => <th key={k} className="r">{k}</th>)}<th>Status</th></tr></thead>
          <tbody>
            {models.loading && <tr className="note-row"><td colSpan={cols}>Loading models&hellip;</td></tr>}
            {models.error && <tr className="note-row"><td colSpan={cols}><LoadError what="Models" error={models.error} retry={models.reload} /></td></tr>}
            {models.data?.length === 0 && <tr className="note-row"><td colSpan={cols}>No model registered yet.</td></tr>}
            {models.data?.map((m) => {
              const values = Object.fromEntries(numericMetrics(m.metrics));
              return (
                <tr key={m.id}>
                  <td className="id">{m.id}</td>
                  <td className="tn">{istTime(m.created_at)}</td>
                  {keys.map((k) => <td key={k} className="r tn">{k in values ? metricText(values[k]) : <span className="muted">&ndash;</span>}</td>)}
                  <td className={m.active ? "status s-report_ready" : "status s-closed"}><span className="dot" aria-hidden="true" />{m.active ? "Active" : "Retired"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Section>
  );
}

/** {"from": "a", "to": "b"} -> "from a · to b": easier to scan than raw JSON; the full payload is in the tooltip. */
function details(payload: Record<string, unknown>) {
  return Object.entries(payload).map(([k, v]) => `${k} ${typeof v === "string" ? v : JSON.stringify(v)}`).join(" \u00b7 ");
}

function AuditLog() {
  const first = useResource<AuditPage>("/audit?limit=50");
  const [extra, setExtra] = useState<{ items: AuditEvent[]; next: number | null; from: AuditPage } | null>(null);
  const [more, setMore] = useState<{ busy: boolean; error: string | null }>({ busy: false, error: null });
  const [verify, setVerify] = useState<{ busy: boolean; result: Verify | null; error: string | null }>({ busy: false, result: null, error: null });

  // Pages loaded with "Load more" belong to the first page they followed; a reload drops them.
  const own = extra && extra.from === first.data ? extra : null;
  const items = [...(first.data?.items ?? []), ...(own?.items ?? [])];
  const next = own ? own.next : first.data?.next_cursor ?? null;

  async function loadMore() {
    if (next === null || !first.data) return;
    setMore({ busy: true, error: null });
    try {
      const page = await api.get<AuditPage>(`/audit?limit=50&cursor=${next}`);
      setExtra({ items: [...(own?.items ?? []), ...page.items], next: page.next_cursor, from: first.data });
      setMore({ busy: false, error: null });
    } catch (e) {
      setMore({ busy: false, error: errorText(e) });
    }
  }

  async function check() {
    setVerify({ busy: true, result: null, error: null });
    try {
      setVerify({ busy: false, result: await api.post<Verify>("/audit/verify"), error: null });
    } catch (e) {
      setVerify({ busy: false, result: null, error: errorText(e) });
    }
  }

  const r = verify.result;
  return (
    <Section title="Audit log" lede="Every action, newest first. Each event's hash covers the one before it, so an edited or deleted row breaks the chain.">
      <div className="verify">
        <button type="button" className="btn" disabled={verify.busy} onClick={() => void check()}>{verify.busy ? "Checking…" : "Verify chain"}</button>
        {r && (
          <span className={`tone ${r.ok ? "tone-ok" : "tone-overdue"}`} role="status">
            <span className="dot" aria-hidden="true" />
            <b>{r.ok ? `Chain intact: ${r.checked} events checked.` : `Chain broken at event ${r.first_bad_id} (${r.checked} checked).`}</b>
          </span>
        )}
        {verify.error && <span className="form-error" role="alert">The check did not run: {verify.error}</span>}
      </div>
      <div className="table-card">
        <table>
          <thead><tr><th className="r">Event</th><th>Time (IST)</th><th>Actor</th><th>Action</th><th>Entity</th><th>Details</th></tr></thead>
          <tbody>
            {first.loading && <tr className="note-row"><td colSpan={6}>Loading the audit log&hellip;</td></tr>}
            {first.error && <tr className="note-row"><td colSpan={6}><LoadError what="The audit log" error={first.error} retry={first.reload} /></td></tr>}
            {items.map((e) => (
              <tr key={e.id}>
                <td className="r tn">{e.id}</td>
                <td className="tn">{istTime(e.ts)}</td>
                <td>{e.actor_kind === "user" ? <span className="id" title={e.actor}>{shortId(e.actor)}</span> : <span className="pill">{e.actor_kind}</span>}</td>
                <td className="id">{e.action}</td>
                <td className="id" title={e.entity_id ?? undefined}>{e.entity}{e.entity_id ? ` ${shortId(e.entity_id)}` : ""}</td>
                <td className="id muted audit-payload" title={JSON.stringify(e.payload)}>{details(e.payload)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {next !== null && (
        <div className="more">
          <button type="button" className="btn" onClick={() => void loadMore()} disabled={more.busy}>{more.busy ? "Loading…" : "Load more events"}</button>
          {more.error && <span className="form-error" role="alert">More events did not load: {more.error}</span>}
        </div>
      )}
    </Section>
  );
}
