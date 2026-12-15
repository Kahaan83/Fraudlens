"""STR reviewer queue. Sign-off and return go through POST /cases/{id}/transition."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import HTMLResponse

from fraudlens.api.auth import Conn, require_role
from fraudlens.api.schemas import StrOut, StrSummary
from fraudlens.workflow.str_draft import StrDraft, render_str_html

router = APIRouter(tags=["str"], dependencies=[Depends(require_role("reviewer", "admin"))])

SELECT = (
    "SELECT s.id, s.case_id, s.status, p.email, so.email, s.created_at, c.version, s.body"
    " FROM strs s JOIN cases c ON c.id = s.case_id"
    " LEFT JOIN app_users p ON p.id = s.prepared_by"
    " LEFT JOIN app_users so ON so.id = s.signed_off_by"
)


def _summary(row) -> dict:
    return dict(id=row[0], case_id=row[1], status=row[2], prepared_by=row[3],
                signed_off_by=row[4], created_at=row[5], case_version=row[6])


def _one(conn, str_id: int):
    row = conn.execute(SELECT + " WHERE s.id = %s", [str_id]).fetchone()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="no such STR")
    return row


@router.get("/str", response_model=list[StrSummary])
def list_strs(conn: Conn,
              status_: Annotated[Literal["draft", "signed_off", "returned"] | None,
                                 Query(alias="status")] = None,
              ) -> list[StrSummary]:
    rows = conn.execute(SELECT + " WHERE (%s::text IS NULL OR s.status = %s)"
                        " ORDER BY s.created_at, s.id", [status_, status_]).fetchall()
    return [StrSummary(**_summary(r)) for r in rows]


@router.get("/str/{str_id}", response_model=StrOut)
def get_str(str_id: int, conn: Conn) -> StrOut:
    row = _one(conn, str_id)
    return StrOut(**_summary(row), body=row[7])


@router.get("/str/{str_id}/html", response_class=HTMLResponse)
def get_str_html(str_id: int, conn: Conn) -> HTMLResponse:
    row = _one(conn, str_id)
    return HTMLResponse(render_str_html(StrDraft.model_validate(row[7])))
