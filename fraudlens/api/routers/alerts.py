"""Alert queue: alerts with their case status and report typology, best score first."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query

from fraudlens.api.auth import Conn, require_role
from fraudlens.api.schemas import AlertOut, AlertPage

router = APIRouter(tags=["alerts"], dependencies=[Depends(require_role("analyst", "admin"))])


def _parse_cursor(cursor: str) -> tuple[float, int]:
    try:
        score, _, alert_id = cursor.partition(":")
        return float(score), int(alert_id)
    except ValueError as e:
        raise HTTPException(422, detail="bad cursor") from e


@router.get("/alerts", response_model=AlertPage)
def list_alerts(
    conn: Conn,
    status: Annotated[str | None, Query(description="case status; 'new' = no case yet")] = None,
    min_score: float | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    cursor: str | None = None,
    dataset: Annotated[Literal["ibm", "india"] | None,
                       Query(description="only alerts from this dataset")] = None,
) -> AlertPage:
    where, args = ["NOT a.is_eval"], []  # evaluation alerts never reach the analyst queue
    if dataset:
        where.append("a.dataset = %s")
        args.append(dataset)
    if status:
        where.append("COALESCE(c.status, 'new') = %s")
        args.append(status)
    if min_score is not None:
        where.append("a.score >= %s::real")
        args.append(min_score)
    if cursor:
        # score is real; compare as real, or the float8 cast of 0.93 never equals 0.93.
        where.append("(COALESCE(a.score, -1), a.id) < (%s::real, %s)")
        args.extend(_parse_cursor(cursor))
    sql = (
        "SELECT a.id, a.transaction_id, a.ts, a.score, a.rule_ids, a.model_version, c.id,"
        " COALESCE(c.status, 'new'),"
        # Typology from the report the case rests on, the same pick as case detail.
        " (SELECT r.body->>'typology' FROM reports r WHERE r.case_id = c.id"
        "  AND (c.report_id IS NULL OR r.id = c.report_id)"
        "  ORDER BY r.created_at DESC, r.id DESC LIMIT 1),"
        " a.dataset"
        " FROM alerts a LEFT JOIN cases c ON c.alert_id = a.id"
        + (" WHERE " + " AND ".join(where) if where else "")
        + " ORDER BY COALESCE(a.score, -1) DESC, a.id DESC LIMIT %s"
    )
    rows = conn.execute(sql, [*args, limit + 1]).fetchall()
    items = [AlertOut(id=r[0], transaction_id=r[1], ts=r[2], score=r[3], rule_ids=r[4],
                      model_version=r[5], case_id=r[6], case_status=r[7],
                      typology=r[8], dataset=r[9]) for r in rows[:limit]]
    next_cursor = None
    if len(rows) > limit:
        last = items[-1]
        next_cursor = f"{last.score if last.score is not None else -1}:{last.id}"
    return AlertPage(items=items, next_cursor=next_cursor)
