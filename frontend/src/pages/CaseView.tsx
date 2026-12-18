import { useEffect, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";

import { DecisionBar } from "../components/DecisionBar";
import { EvidenceTabs } from "../components/EvidenceTabs";
import { DesktopOnly } from "../components/DesktopOnly";
import { ReportPanel } from "../components/ReportPanel";
import { api, API_BASE, ApiError } from "../lib/api";
import { useMe } from "../lib/auth";
import { istTime } from "../lib/format";
import { reportBody, type CaseDetail, type LiveStep } from "../lib/report";
import { roleHome } from "../lib/roles";
import { STATUS_LABELS } from "../lib/status";
import { getAccessToken } from "../lib/supabase";

type Loaded = { key: string; detail: CaseDetail | null; error: string | null };

export function CaseView() {
  const { id = "" } = useParams();
  const me = useMe();
  const backTo = (useLocation().state as { from?: string } | null)?.from;
  // The events route serves analysts and admins only (fraudlens/api/routers/events.py).
  const canStream = me?.role === "analyst" || me?.role === "admin";
  const [attempt, setAttempt] = useState(0);
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [live, setLive] = useState<{ key: string; steps: LiveStep[] }>({ key: "", steps: [] });

  const key = `${id}#${attempt}`;
  const reload = () => setAttempt((a) => a + 1);

  useEffect(() => {
    let alive = true;
    api.get<CaseDetail>(`/cases/${id}`).then(
      (detail) => alive && setLoaded({ key, detail, error: null }),
      (e: unknown) => alive && setLoaded({ key, detail: null,
        error: e instanceof ApiError ? (e.status === 404 ? "There is no such case." : e.detail) : "Could not reach the FraudLens API." }),
    );
    return () => { alive = false; };
  }, [key, id]);

  const current = loaded?.key === key ? loaded : null;
  const status = current?.detail?.case.status;

  // While the agent works, stream its steps; when it reports a finish, load the case again.
  // EventSource cannot send headers, so the token rides in the query (the API's SSE ruling).
  useEffect(() => {
    if (status !== "investigating" || !canStream) return;
    let source: EventSource | null = null;
    let alive = true;
    void getAccessToken().then((token) => {
      if (!alive) return;
      const query = token ? `?access_token=${encodeURIComponent(token)}` : "";
      source = new EventSource(`${API_BASE}/cases/${id}/events${query}`);
      // The run may have finished between the page's GET and this subscribe; its "finished"
      // event is then gone. Once subscribed ("ready"), check once and reload only if it moved on.
      source.addEventListener("ready", () => {
        api.get<CaseDetail>(`/cases/${id}`).then(
          (fresh) => { if (alive && fresh.case.status !== "investigating") setAttempt((a) => a + 1); },
          () => {},
        );
      });
      source.onmessage = (message) => {
        const event = JSON.parse(message.data) as { type?: string; status?: string } & LiveStep;
        if (event.type === "step") {
          setLive((prev) => ({ key, steps: [...(prev.key === key ? prev.steps : []), event] }));
        } else if (event.type === "finished" || event.type === "failed"
          || (event.type === "status" && event.status !== "investigating")) {
          setAttempt((a) => a + 1);
        }
      };
    });
    return () => { alive = false; source?.close(); };
  }, [status, id, key, canStream]);

  if (!current || !me) return <main className="page"><p className="muted">Loading the case&hellip;</p></main>;
  if (!current.detail) {
    return (
      <main className="page">
        <h1>Case {id}</h1>
        <div className="row-error" role="alert">
          <span>The case did not load: {current.error}</span>
          <button type="button" className="btn" onClick={reload}>Try again</button>
        </div>
      </main>
    );
  }

  const detail = current.detail;
  const alert = detail.alert;
  const liveSteps = live.key === key ? live.steps : [];
  return (
    <main className="case">
      <header className="band">
        <div className="band-top">
          <h1>Case {detail.case.id}</h1>
          <Link className="back" to={backTo ?? roleHome(me.role)}>Back to the queue</Link>
        </div>
        <dl className="micr">
          <div><dt>Account</dt><dd className="id">{detail.case.subject_account_key ?? "–"}</dd></div>
          <div><dt>Alerted transaction</dt><dd className="id">{alert.transaction_id}</dd></div>
          <div><dt>Alerted at (IST)</dt><dd className="tn">{istTime(alert.ts)}</dd></div>
          <div><dt>Evidence as of (IST)</dt><dd className="tn">{detail.case.as_of ? istTime(detail.case.as_of) : "–"}</dd></div>
          <div><dt>Score</dt><dd className="tn">{alert.score === null ? "–" : alert.score.toFixed(2)}</dd></div>
          <div><dt>Rules</dt><dd>{alert.rule_ids.length ? alert.rule_ids.join(" · ") : "Model only"}</dd></div>
          <div><dt>Status</dt><dd>{STATUS_LABELS[detail.case.status] ?? detail.case.status}</dd></div>
        </dl>
      </header>
      <div className="case-cols">
        <ReportPanel detail={detail} />
        <DesktopOnly what="the evidence (transactions, network, KYC and tool trace)">
          <EvidenceTabs key={key} detail={detail} live={liveSteps} />
        </DesktopOnly>
      </div>
      <DecisionBar key={`d-${key}`} detail={detail} body={reportBody(detail)} role={me.role} onDecided={reload} onReload={reload} />
    </main>
  );
}
