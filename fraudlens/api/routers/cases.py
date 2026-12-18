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
    ClauseRef,
    DecisionOut,
    Graph,
    GraphEdge,
    GraphNode,
    InvestigateIn,
    InvestigateOut,
    ReportOut,
    ToolCallOut,
    TransitionIn,
)
from fraudlens.workflow.cases import CASE_COLUMNS, Case, claim_rerun, transition

router = APIRouter(tags=["cases"])

Enqueue = Annotated[Callable[[int, int], None], Depends(get_enqueue_rerun)]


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


def _clauses(conn, body: dict) -> dict[str, ClauseRef]:
    """Document facts per cited clause id; a split clause's base id takes its first part's."""
    citations = body.get("citations") if isinstance(body, dict) else None
    ids = sorted({c["clause_id"] for c in citations or []
                  if isinstance(c, dict) and "clause_id" in c})
    if not ids:
        return {}
    rows = conn.execute(
        "SELECT ch.clause_id, substring(ch.clause_id FROM '^(.*)-[a-z]+$'), d.title, d.date,"
        " ch.clause_no, ch.heading, ch.status FROM regulation_chunks ch"
        " JOIN regulation_docs d ON d.doc_id = ch.doc_id"
        " WHERE ch.clause_id = ANY(%(ids)s)"
        " OR substring(ch.clause_id FROM '^(.*)-[a-z]+$') = ANY(%(ids)s)"
        " ORDER BY length(ch.clause_id), ch.clause_id", {"ids": ids}).fetchall()
    found: dict[str, ClauseRef] = {}
    for clause_id, base, title, doc_date, clause_no, heading, state in rows:
        ref = ClauseRef(doc_title=title, doc_date=doc_date, clause_no=clause_no,
                        heading=heading, status=state)
        if clause_id in ids:
            found[clause_id] = ref  # a real clause with the base id wins over its parts
        elif base in ids:
            found.setdefault(base, ref)
    return found


@router.get("/cases/{case_id}", response_model=CaseDetail)
def case_detail(case_id: int, conn: Conn,
                _: Annotated[User, Depends(require_role("analyst", "reviewer", "admin"))]
                ) -> CaseDetail:
    # Independent reads, sent as one pipeline: one round trip to a distant database, not eight.
    with conn.pipeline():
        q_case = conn.execute(f"SELECT {CASE_COLUMNS} FROM cases WHERE id = %s", [case_id])
        q_alert = conn.execute("SELECT a.id, a.transaction_id, a.ts, a.score, a.rule_ids"
                               " FROM alerts a JOIN cases c ON c.alert_id = a.id WHERE c.id = %s",
                               [case_id])
        # The report the status rests on (cases.report_id), not a later one from a discarded run.
        q_report = conn.execute(
            "SELECT r.id, r.body, r.valid, r.errors, r.prompt_version, r.provider, r.model,"
            " r.created_at FROM cases c JOIN reports r ON r.case_id = c.id WHERE c.id = %s"
            " AND (c.report_id IS NULL OR r.id = c.report_id)"
            " ORDER BY r.created_at DESC, r.id DESC LIMIT 1", [case_id])
        q_count = conn.execute("SELECT count(*) FROM reports WHERE case_id = %s", [case_id])
        q_trace = conn.execute(
            "SELECT step, tool, args, result_summary, latency_ms, provider, model, created_at"
            " FROM tool_calls WHERE case_id = %s ORDER BY id", [case_id])
        q_decisions = conn.execute(
            "SELECT d.id, d.action, u.email, d.reason, d.created_at FROM decisions d"
            " LEFT JOIN app_users u ON u.id = d.actor WHERE d.case_id = %s ORDER BY d.id",
            [case_id])
        q_str = conn.execute("SELECT id, status FROM strs WHERE case_id = %s", [case_id])
        q_aliases = conn.execute("SELECT alias, account_key FROM pseudonyms WHERE case_id = %s"
                                 " ORDER BY alias", [case_id])
    case_row = q_case.fetchone()
    if case_row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="no such case")
    case = Case(*case_row)
    alert = q_alert.fetchone()
    report_row = q_report.fetchone()
    (report_count,) = q_count.fetchone()
    trace = q_trace.fetchall()
    decisions = q_decisions.fetchall()
    str_row = q_str.fetchone()
    aliases = dict(q_aliases.fetchall())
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
        clauses=_clauses(conn, report.body) if report else {},
    )


@router.post("/cases/{case_id}/investigate", response_model=InvestigateOut,
             status_code=status.HTTP_202_ACCEPTED)
def investigate(case_id: int, body: InvestigateIn, conn: Conn, enqueue: Enqueue,
                user: Annotated[User, Depends(require_role("analyst"))]) -> InvestigateOut:
    """Claim the case (409 on a stale version or a live run), then queue the run."""
    case = claim_rerun(conn, case_id, user, expected_version=body.expected_version)
    enqueue(case.id, case.version)
    return InvestigateOut(case_id=case.id, version=case.version, queued=True)


@router.post("/cases/{case_id}/transition", response_model=CaseOut)
def apply_transition(case_id: int, body: TransitionIn, conn: Conn, enqueue: Enqueue,
                     user: Annotated[User, Depends(require_role("analyst", "reviewer",
                                                                "admin"))]) -> CaseOut:
    """Role, four-eyes and version checks happen in the workflow; see its error mapping."""
    case = transition(conn, case_id, body.action, user, reason=body.reason,
                      edited_body=body.edited_body, expected_version=body.expected_version,
                      rerun=body.rerun, enqueue_rerun=enqueue)
    return CaseOut(**case.__dict__)

