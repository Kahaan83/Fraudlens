"""Request and response models. The frontend generates its types from /openapi.json."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from fraudlens.api.auth import Role
from fraudlens.workflow.cases import Action


class AlertOut(BaseModel):
    id: int
    transaction_id: str
    ts: datetime
    score: float | None
    rule_ids: list[str]
    model_version: str | None
    case_id: int | None
    case_status: str
    typology: str | None = None


class AlertPage(BaseModel):
    items: list[AlertOut]
    next_cursor: str | None


class CaseOut(BaseModel):
    id: int
    alert_id: int
    status: str
    version: int
    as_of: datetime | None
    subject_account_key: str | None
    updated_at: datetime


class ReportOut(BaseModel):
    id: int
    body: dict[str, Any]
    valid: bool
    errors: list[Any]
    prompt_version: str | None
    provider: str | None
    model: str | None
    created_at: datetime


class ToolCallOut(BaseModel):
    step: int
    tool: str
    args: dict[str, Any]
    result_summary: dict[str, Any] | None
    latency_ms: int | None
    provider: str | None
    model: str | None
    created_at: datetime


class DecisionOut(BaseModel):
    id: int
    action: str
    actor_email: str | None
    reason: str | None
    created_at: datetime


class GraphNode(BaseModel):
    id: str
    account_key: str | None
    subject: bool


class GraphEdge(BaseModel):
    source: str
    target: str


class Graph(BaseModel):
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    highlighted_patterns: list[str]


class AlertSummary(BaseModel):
    id: int
    transaction_id: str
    ts: datetime
    score: float | None
    rule_ids: list[str]


class ClauseRef(BaseModel):
    """Where a cited clause comes from, so the case view can name the document."""
    doc_title: str
    doc_date: date
    clause_no: str
    heading: str
    status: str


class CaseDetail(BaseModel):
    case: CaseOut
    alert: AlertSummary
    report: ReportOut | None
    report_count: int
    tool_trace: list[ToolCallOut]
    decisions: list[DecisionOut]
    str_id: int | None
    str_status: str | None
    pseudonyms: dict[str, str] = Field(description="alias -> real account key")
    graph: Graph | None
    clauses: dict[str, ClauseRef] = Field(default_factory=dict,
                                          description="cited clause_id -> its document")


class TransitionIn(BaseModel):
    action: Action
    expected_version: int
    reason: str | None = None
    edited_body: dict[str, Any] | None = None
    rerun: bool = Field(True, description="reject only: rerun the investigation, else close")


class InvestigateIn(BaseModel):
    expected_version: int


class InvestigateOut(BaseModel):
    case_id: int
    version: int
    queued: bool


class StrSummary(BaseModel):
    id: int
    case_id: int
    status: str
    prepared_by: str | None
    signed_off_by: str | None
    created_at: datetime
    case_version: int


class StrOut(StrSummary):
    body: dict[str, Any]


class AuditEventOut(BaseModel):
    id: int
    ts: datetime
    actor: str
    actor_kind: str
    action: str
    entity: str
    entity_id: str | None
    payload: dict[str, Any]
    hash: str


class AuditPage(BaseModel):
    items: list[AuditEventOut]
    next_cursor: int | None


class AuditVerifyOut(BaseModel):
    ok: bool
    checked: int
    first_bad_id: int | None


class RuleOut(BaseModel):
    id: str
    description: str
    params: dict[str, Any]
    enabled: bool


class RulePatch(BaseModel):
    enabled: bool


class ModelOut(BaseModel):
    id: str
    created_at: datetime
    metrics: dict[str, Any]
    params: dict[str, Any]
    data_hash: str | None
    active: bool


class UserOut(BaseModel):
    id: UUID
    email: str
    role: Role
    display_name: str | None


class UserPatch(BaseModel):
    role: Role


class EvalRunOut(BaseModel):
    id: int
    provider: str
    model: str | None
    started_at: datetime
    finished_at: datetime | None
    metrics: dict[str, Any]


class EvalLatest(BaseModel):
    run: EvalRunOut | None


class ClockOut(BaseModel):
    offset_seconds: int
    now: datetime


class ClockAdvance(BaseModel):
    # At most a year per call: an unbounded int overflowed Postgres' interval (500).
    advance_seconds: int = Field(ge=-366 * 86400, le=366 * 86400,
                                 description="seconds to move demo time; the offset stays >= 0")

