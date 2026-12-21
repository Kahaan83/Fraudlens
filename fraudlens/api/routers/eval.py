"""Latest scored evaluation run on the IBM data (P9 fills eval_runs)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from fraudlens.api.auth import Conn, require_role
from fraudlens.api.schemas import EvalLatest, EvalRunOut

router = APIRouter(tags=["eval"],
                   dependencies=[Depends(require_role("analyst", "reviewer", "admin"))])


@router.get("/eval/latest", response_model=EvalLatest)
def latest_eval(conn: Conn) -> EvalLatest:
    # Tuning runs are never scored, and the 20-alert Indian run is only a sanity check: neither
    # may stand in for the held-out result.
    row = conn.execute(
        "SELECT id, provider, model, started_at, finished_at, metrics FROM eval_runs"
        " WHERE finished_at IS NOT NULL AND jsonb_exists(metrics, 'decision')"
        " AND coalesce(metrics->'eval_set'->>'dataset', 'ibm') = 'ibm'"
        " ORDER BY finished_at DESC, id DESC LIMIT 1").fetchone()
    if row is None:
        return EvalLatest(run=None)
    return EvalLatest(run=EvalRunOut(id=row[0], provider=row[1], model=row[2],
                                     started_at=row[3], finished_at=row[4], metrics=row[5]))
