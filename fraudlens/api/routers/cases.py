"""Case detail, rerun and human transitions."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from fraudlens.api.auth import Conn, User, require_role
from fraudlens.api.deps import get_enqueue_rerun
from fraudlens.api.schemas import (
    AlertSummary,
    CaseDetail,
    CaseOut,
    DecisionOut,
    Graph,
    GraphEdge,
    GraphNode,
    InvestigateOut,
    ReportOut,
    ToolCallOut,
    TransitionIn,
)
from fraudlens.audit import log as audit
from fraudlens.worker.tasks import RERUNNABLE
from fraudlens.workflow.cases import get_case, transition

router = APIRouter(tags=["cases"])

Enqueue = Annotated[Callable[[int], None], Depends(get_enqueue_rerun)]


def _graph(body: dict, aliases: dict[str, str], subject: str | None) -> Graph | None:
    network = body.get("network") if isinstance(body, dict) else None
    if not network:
        return None
    nodes = [GraphNode(id=n, account_key=aliases.get(n), subject=aliases.get(n) == subject)
             for n in network.get("nodes", [])]
    edges = [GraphEdge(source=e[0], target=e[1])
             for e in network.get("edges", []) if len(e) >= 2]
    return Graph(nodes=nodes, edges=edges,
                 highlighted_patterns=network.get("highlighted_patterns", []))


@router.get("/cases/{case_id}", response_model=CaseDetail)
def case_detail(case_id: int, conn: Conn,
                _: Annotated[User, Depends(require_role("analyst", "reviewer", "admin"))]
                ) -> CaseDetail:
    case = get_case(conn, case_id)
    if case is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="no such case")
    alert = conn.execute("SELECT id, transaction_id, ts, score, rule_ids FROM alerts"
                         " WHERE id = %s", [case.alert_id]).fetchone()
    report_row = conn.execute(
        "SELECT id, body, valid, errors, prompt_version, provider, model, created_at"
        " FROM reports WHERE case_id = %s ORDER BY created_at DESC, id DESC LIMIT 1",
        [case_id]).fetchone()
    (report_count,) = conn.execute("SELECT count(*) FROM reports WHERE case_id = %s",
                                   [case_id]).fetchone()
    trace = conn.execute(
        "SELECT step, tool, args, result_summary, latency_ms, provider, model, created_at"
        " FROM tool_calls WHERE case_id = %s ORDER BY id", [case_id]).fetchall()
    decisions = conn.execute(
        "SELECT d.id, d.action, u.email, d.reason, d.created_at FROM decisions d"
        " LEFT JOIN app_users u ON u.id = d.actor WHERE d.case_id = %s ORDER BY d.id",
        [case_id]).fetchall()
    str_row = conn.execute("SELECT id, status FROM strs WHERE case_id = %s",
                           [case_id]).fetchone()
    aliases = dict(conn.execute("SELECT alias, account_key FROM pseudonyms WHERE case_id = %s"
                                " ORDER BY alias", [case_id]).fetchall())
    report = ReportOut(id=report_row[0], body=report_row[1], valid=report_row[2],
                       errors=report_row[3], prompt_version=report_row[4],
                       provider=report_row[5], model=report_row[6],
                       created_at=report_row[7]) if report_row else None
    return CaseDetail(
        case=CaseOut(**case.__dict__),
        alert=AlertSummary(id=alert[0], transaction_id=alert[1], ts=alert[2], score=alert[3],
                           rule_ids=alert[4]),
        report=report,
        report_count=report_count,
        tool_trace=[ToolCallOut(step=t[0], tool=t[1], args=t[2], result_summary=t[3],
                                latency_ms=t[4], provider=t[5], model=t[6], created_at=t[7])
                    for t in trace],
        decisions=[DecisionOut(id=d[0], action=d[1], actor_email=d[2], reason=d[3],
                               created_at=d[4]) for d in decisions],
        str_id=str_row[0] if str_row else None,
        str_status=str_row[1] if str_row else None,
        pseudonyms=aliases,
        graph=_graph(report.body, aliases, case.subject_account_key) if report else None,
    )


@router.post("/cases/{case_id}/investigate", response_model=InvestigateOut,
             status_code=status.HTTP_202_ACCEPTED)
def investigate(case_id: int, conn: Conn, enqueue: Enqueue,
                user: Annotated[User, Depends(require_role("analyst"))]) -> InvestigateOut:
    case = get_case(conn, case_id)
    if case is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="no such case")
    if case.status not in RERUNNABLE:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            detail=f"a case that is {case.status} cannot be re-investigated")
    audit.append(conn, actor=str(user.id), actor_kind="user", action="case.rerun_requested",
                 entity="case", entity_id=str(case_id), payload={"status": case.status})
    enqueue(case_id)
    return InvestigateOut(case_id=case_id, queued=True)


@router.post("/cases/{case_id}/transition", response_model=CaseOut)
def apply_transition(case_id: int, body: TransitionIn, conn: Conn, enqueue: Enqueue,
                     user: Annotated[User, Depends(require_role("analyst", "reviewer",
                                                                "admin"))]) -> CaseOut:
    """Role, four-eyes and version checks happen in the workflow; see its error mapping."""
    case = transition(conn, case_id, body.action, user, reason=body.reason,
                      edited_body=body.edited_body, expected_version=body.expected_version,
                      rerun=body.rerun, enqueue_rerun=enqueue)
    return CaseOut(**case.__dict__)

