"""Admin: audit log, rules, models and users. Every change is audited.

``GET /users/me`` is here too, open to every role."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from fraudlens.api.auth import Conn, CurrentUser, User, require_role
from fraudlens.api.schemas import (
    AuditEventOut,
    AuditPage,
    AuditVerifyOut,
    ModelOut,
    RuleOut,
    RulePatch,
    UserOut,
    UserPatch,
)
from fraudlens.audit import log as audit

Admin = Annotated[User, Depends(require_role("admin"))]
router = APIRouter(tags=["admin"])


def _audit(conn, user: User, action: str, entity: str, entity_id: str, payload: dict) -> None:
    audit.append(conn, actor=str(user.id), actor_kind="user", action=action, entity=entity,
                 entity_id=entity_id, payload=payload)


@router.get("/audit", response_model=AuditPage)
def list_audit(conn: Conn, _: Admin, limit: Annotated[int, Query(ge=1, le=500)] = 100,
               cursor: int | None = None) -> AuditPage:
    rows = conn.execute(
        "SELECT id, ts, actor, actor_kind, action, entity, entity_id, payload, hash"
        " FROM audit_events WHERE (%s::bigint IS NULL OR id < %s) ORDER BY id DESC LIMIT %s",
        [cursor, cursor, limit + 1]).fetchall()
    items = [AuditEventOut(id=r[0], ts=r[1], actor=r[2], actor_kind=r[3], action=r[4],
                           entity=r[5], entity_id=r[6], payload=r[7], hash=r[8])
             for r in rows[:limit]]
    return AuditPage(items=items, next_cursor=items[-1].id if len(rows) > limit else None)


@router.post("/audit/verify", response_model=AuditVerifyOut)
def verify_audit(conn: Conn, _: Admin) -> AuditVerifyOut:
    result = audit.verify_chain(conn)
    return AuditVerifyOut(ok=result.ok, checked=result.checked, first_bad_id=result.first_bad_id)


@router.get("/rules", response_model=list[RuleOut])
def list_rules(conn: Conn, _: Admin) -> list[RuleOut]:
    rows = conn.execute("SELECT id, description, params, enabled FROM rules ORDER BY id")
    return [RuleOut(id=r[0], description=r[1], params=r[2], enabled=r[3]) for r in rows]


@router.patch("/rules/{rule_id}", response_model=RuleOut)
def patch_rule(rule_id: str, body: RulePatch, conn: Conn, user: Admin) -> RuleOut:
    with conn.transaction():
        row = conn.execute("UPDATE rules SET enabled = %s WHERE id = %s"
                           " RETURNING id, description, params, enabled",
                           [body.enabled, rule_id]).fetchone()
        if row is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="no such rule")
        _audit(conn, user, "rule.updated", "rule", rule_id, {"enabled": body.enabled})
    return RuleOut(id=row[0], description=row[1], params=row[2], enabled=row[3])


@router.get("/models", response_model=list[ModelOut])
def list_models(conn: Conn, _: Admin) -> list[ModelOut]:
    rows = conn.execute("SELECT id, created_at, metrics, params, data_hash, active"
                        " FROM model_versions ORDER BY created_at DESC")
    return [ModelOut(id=r[0], created_at=r[1], metrics=r[2], params=r[3], data_hash=r[4],
                     active=r[5]) for r in rows]


@router.get("/users", response_model=list[UserOut])
def list_users(conn: Conn, _: Admin) -> list[UserOut]:
    rows = conn.execute("SELECT id, email, role, display_name FROM app_users ORDER BY email")
    return [UserOut(id=r[0], email=r[1], role=r[2], display_name=r[3]) for r in rows]


@router.get("/users/me", response_model=UserOut)
def me(conn: Conn, user: CurrentUser) -> UserOut:
    """The signed-in user, for any role: the frontend reads its role from here."""
    row = conn.execute("SELECT display_name FROM app_users WHERE id = %s", [user.id]).fetchone()
    return UserOut(id=user.id, email=user.email, role=user.role, display_name=row[0])


@router.patch("/users/{user_id}", response_model=UserOut)
def patch_user(user_id: UUID, body: UserPatch, conn: Conn, user: Admin) -> UserOut:
    if user_id == user.id:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            detail="admins cannot change their own role")
    with conn.transaction():
        before = conn.execute("SELECT role FROM app_users WHERE id = %s FOR UPDATE",
                              [user_id]).fetchone()
        if before is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="no such user")
        row = conn.execute("UPDATE app_users SET role = %s WHERE id = %s"
                           " RETURNING id, email, role, display_name",
                           [body.role, user_id]).fetchone()
        _audit(conn, user, "user.role_changed", "user", str(user_id),
               {"from": before[0], "to": body.role})
    return UserOut(id=row[0], email=row[1], role=row[2], display_name=row[3])
