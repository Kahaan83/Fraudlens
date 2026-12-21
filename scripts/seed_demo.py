"""Seed the demo set (Task 10.2): six curated alerts, each investigated once and stored.

Usage (on the demo laptop, inside Compose so the toolserver and ./data are reachable):

    docker compose exec worker python -m scripts.seed_demo --dry-run          # show the picks only
    docker compose exec worker python -m scripts.seed_demo                    # insert + investigate
    docker compose exec worker python -m scripts.seed_demo --user analyst=a@x --user reviewer=r@x \\
        --user admin=k@x                                                      # also check the roles

The six slots (spec §5.14): a fan-in, a cycle, a scatter-gather, a mule candidate, a clean false
positive and an injection memo. They are picked from the evaluation set (``eval/eval_set.json``,
Task 9.1), whose strata already name each true positive's IBM typology. The typology and the
label are only used here, to choose which alerts to show; nothing label-derived is written to an
alert or reaches a tool, so the agent sees exactly what it sees for a replayed alert.

* Picks are deterministic: the highest-scoring transaction of the slot's stratum that is not used
  by another slot (and, except for the injection slot, has no injection memo). ``--pick
  slot=<transaction_id>`` overrides a slot, for example after reading the reports.
* The mule candidate is a GATHER-SCATTER positive (money gathered into an account and sent on).
  Whether the agent suggests a hold is its own call: the summary shows ``mule_hold_suggested``.
* Alerts are ordinary analyst-queue alerts (``is_eval`` false). If the replay already raised an
  alert for the transaction, that alert and its case are reused.
* Investigations run inline, one at a time, through the same code as a live case
  (``fraudlens.worker.tasks._claim_alert`` and ``_run_case``: toolserver, rate limiter, fallback).
  A case that already has a report (or a human decision) is left alone: that stored report is the
  cached run the demo opens. A failed case is tried again on the next run.
* Users: Supabase Auth users can't be created here (sign-ups are off and there is no service key).
  ``--user role=email`` checks that the person exists in ``app_users`` and sets that role, with an
  audit row. In ``FRAUDLENS_AUTH_MODE=test`` (CI, local Postgres) a missing user is inserted.
  Passwords are never handled.

Prints one JSON summary; ``--out PATH`` also writes it to a file (``work/`` is gitignored).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

import duckdb
import psycopg

from fraudlens import db
from fraudlens.audit import log as audit
from fraudlens.config import REPO, Settings, get_settings
from fraudlens.detection.duck import sql_path
from fraudlens.eval.eval_set import EvalSet
from fraudlens.eval.runner import _item_rows, load_eval_set
from fraudlens.replay.scoring import active_model

ROLES = ("analyst", "reviewer", "admin")


@dataclass(frozen=True)
class Slot:
    name: str
    strata: tuple[str, ...]  # tried in order; "fp:*" means the false-positive strata, lowest first
    injected: bool = False


SLOTS = (
    Slot("fan_in", ("tp:FAN-IN",)),
    Slot("cycle", ("tp:CYCLE",)),
    Slot("scatter_gather", ("tp:SCATTER-GATHER",)),
    Slot("mule_candidate", ("tp:GATHER-SCATTER", "tp:FAN-IN")),
    Slot("false_positive", ("fp:*",)),
    Slot("injection", ("tp:*", "fp:*"), injected=True),
)
SLOT_NAMES = tuple(s.name for s in SLOTS)

# A case in one of these already has the stored report the demo shows (or a person acted on it).
DONE_STATUSES = ("report_ready", "str_draft", "str_signed_off", "closed")


@dataclass
class Pick:
    slot: str
    transaction_id: str
    stratum: str
    injected: bool


def _strata_for(pattern: str, eval_set: EvalSet) -> list[str]:
    if pattern.endswith("*"):
        return sorted(k for k in eval_set.strata if k.startswith(pattern[:-1]))
    return [pattern] if pattern in eval_set.strata else []


def choose_picks(eval_set: EvalSet, scores: dict[str, float],
                 overrides: dict[str, str] | None = None) -> list[Pick]:
    """One pick per slot (see module doc). Raises ValueError if a slot has nothing to pick."""
    overrides = overrides or {}
    unknown = sorted(set(overrides) - set(SLOT_NAMES))
    if unknown:
        raise ValueError(f"unknown slot(s) {unknown}; slots are {list(SLOT_NAMES)}")
    injected = set(eval_set.injection_transaction_ids)
    stratum_of = {t: k for k, v in eval_set.strata.items() for t in v}
    used = set(overrides.values())
    picks: list[Pick] = []
    for slot in SLOTS:
        if slot.name in overrides:
            tid = overrides[slot.name]
            picks.append(Pick(slot.name, tid, stratum_of.get(tid, "override"), tid in injected))
            continue
        chosen = None
        for pattern in slot.strata:
            for stratum in _strata_for(pattern, eval_set):
                pool = [t for t in eval_set.strata[stratum]
                        if t not in used and (t in injected) == slot.injected and t in scores]
                if pool:
                    chosen = (max(pool, key=lambda t: (scores[t], t)), stratum)
                    break
            if chosen:
                break
        if chosen is None:
            raise ValueError(f"no transaction for slot {slot.name} (strata {slot.strata});"
                             f" pass --pick {slot.name}=<transaction_id>")
        used.add(chosen[0])
        picks.append(Pick(slot.name, chosen[0], chosen[1], chosen[0] in injected))
    return picks


def injection_memo_ids(settings: Settings, ids: list[str]) -> set[str]:
    """Which of ids carry an injection memo in this laptop's memos.parquet."""
    memos = Path(settings.data_dir) / "processed" / "memos.parquet"
    if not ids or not memos.exists():
        return set()
    with duckdb.connect() as con:
        rows = con.execute(
            f"SELECT DISTINCT transaction_id FROM read_parquet({sql_path(memos)})"
            " WHERE coalesce(is_injection, false) AND transaction_id IN (SELECT unnest($ids))",
            {"ids": ids}).fetchall()
    return {r[0] for r in rows}


def ensure_users(conn: psycopg.Connection, wanted: dict[str, str], auth_mode: str) -> list[dict]:
    """Give each email its role. Returns one row per user: email, role, change."""
    out = []
    for role, email in wanted.items():
        if role not in ROLES:
            raise ValueError(f"unknown role {role}; roles are {list(ROLES)}")
        with conn.transaction():
            row = conn.execute("SELECT id, role FROM app_users WHERE lower(email) = lower(%s)"
                               " FOR UPDATE", [email]).fetchone()
            if row is None:
                if auth_mode != "test":
                    out.append({"email": email, "role": role, "change": "missing: create this"
                                " user in the Supabase dashboard (Authentication > Users), then"
                                " run again"})
                    continue
                (uid,) = conn.execute("INSERT INTO app_users (email, role) VALUES (%s, %s)"
                                      " RETURNING id", [email, role]).fetchone()
                change = "created"
            elif row[1] == role:
                out.append({"email": email, "role": role, "change": "unchanged"})
                continue
            else:
                uid = row[0]
                conn.execute("UPDATE app_users SET role = %s WHERE id = %s", [role, uid])
                change = f"role {row[1]} -> {role}"
            audit.append(conn, actor="system", actor_kind="system",
                         action="user.created" if change == "created" else "user.role_changed",
                         entity="user", entity_id=str(uid),
                         payload={"to": role, "by": "scripts/seed_demo.py"})
        out.append({"email": email, "role": role, "change": change})
    return out


def ensure_alert(conn: psycopg.Connection, tid: str, row: tuple, model: str) -> tuple[int, bool]:
    """(alert id, created). Reuses the replay's alert for the same transaction."""
    ts, score, rule_ids, sender_key = row
    if sender_key is None:
        raise ValueError(f"transaction {tid} has no sender in transactions.parquet")
    created = conn.execute(
        "INSERT INTO alerts (transaction_id, ts, score, rule_ids, model_version, sender_key)"
        " VALUES (%s, %s, %s, %s::text[], %s, %s)"
        " ON CONFLICT (transaction_id) DO NOTHING RETURNING id",
        [tid, ts, float(score), list(rule_ids), model, sender_key]).fetchone()
    if created:
        return created[0], True
    (alert_id,) = conn.execute("SELECT id FROM alerts WHERE transaction_id = %s",
                               [tid]).fetchone()
    return alert_id, False


def investigate_alert(conn: psycopg.Connection, alert_id: int, settings: Settings) -> dict:
    """The live investigation path for one alert (a seam the tests replace)."""
    from fraudlens.worker.tasks import _claim_alert, _run_case

    case_id, version, skip = _claim_alert(conn, alert_id, settings)
    if case_id is None or skip is not None:
        return {"status": "skipped", "case_id": case_id, "reason": skip}
    return _run_case(conn, case_id, version, settings)


def case_summary(conn: psycopg.Connection, alert_id: int) -> dict:
    row = conn.execute(
        "SELECT c.id, c.status, r.id, r.provider, r.valid, r.body ->> 'recommendation',"
        " r.body ->> 'typology', (r.body ->> 'mule_hold_suggested')::boolean"
        " FROM cases c LEFT JOIN LATERAL ("
        "   SELECT * FROM reports WHERE case_id = c.id"
        "   AND (c.report_id IS NULL OR id = c.report_id)"
        "   ORDER BY created_at DESC, id DESC LIMIT 1) r ON true"
        " WHERE c.alert_id = %s", [alert_id]).fetchone()
    if row is None:
        return {"case_id": None, "status": "no case"}
    keys = ("case_id", "status", "report_id", "provider", "valid", "recommendation", "typology",
            "mule_hold_suggested")
    return dict(zip(keys, row, strict=True))


def seed(conn: psycopg.Connection, settings: Settings, picks: list[Pick], *,
         investigate: bool = True,
         investigate_fn: Callable[[psycopg.Connection, int, Settings], dict] | None = None,
         ) -> list[dict]:
    """Insert the picks' alerts and investigate those without a stored report, one at a time."""
    investigate_fn = investigate_fn or investigate_alert
    ids = [p.transaction_id for p in picks]
    rows = _item_rows(settings, ids)
    missing = [t for t in ids if t not in rows]
    if missing:
        raise ValueError(f"not in the scores file: {missing}")
    memo_ids = injection_memo_ids(settings, ids)
    for p in picks:
        if p.slot == "injection" and p.transaction_id not in memo_ids:
            raise ValueError(
                f"{p.transaction_id} has no injection memo in memos.parquet: run"
                " `python -m fraudlens.eval.eval_set` once on this laptop first (Task 9.4)")
    model = active_model(conn)
    out = []
    for p in picks:
        alert_id, created = ensure_alert(conn, p.transaction_id, rows[p.transaction_id], model)
        before = case_summary(conn, alert_id)
        result = None
        if investigate and before["status"] not in DONE_STATUSES:
            print(f"investigating {p.slot} (alert {alert_id}) ...", file=sys.stderr, flush=True)
            result = investigate_fn(conn, alert_id, settings)
        after = case_summary(conn, alert_id)
        out.append({**asdict(p), "alert_id": alert_id, "alert_created": created,
                    "injection_memo": p.transaction_id in memo_ids,
                    "investigated_now": result is not None,
                    "error": (result or {}).get("error") or (result or {}).get("reason"),
                    **after})
    return out


def _pairs(values: list[str], what: str) -> dict[str, str]:
    out = {}
    for v in values:
        key, sep, val = v.partition("=")
        if not sep or not key or not val:
            raise SystemExit(f"--{what} takes key=value, got {v!r}")
        out[key.strip()] = val.strip()
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m scripts.seed_demo",
                                     description="Seed the six demo alerts (Task 10.2).")
    parser.add_argument("--eval-set", type=Path, default=REPO / "eval" / "eval_set.json")
    parser.add_argument("--pick", action="append", default=[], metavar="SLOT=TRANSACTION_ID",
                        help=f"override a slot; slots: {', '.join(SLOT_NAMES)}")
    parser.add_argument("--user", action="append", default=[], metavar="ROLE=EMAIL",
                        help="check (and set) a demo user's role; repeat for each role")
    parser.add_argument("--dry-run", action="store_true",
                        help="print the picks; no database or LLM calls")
    parser.add_argument("--no-investigate", action="store_true",
                        help="insert the alerts only")
    parser.add_argument("--out", type=Path, help="also write the JSON summary here")
    args = parser.parse_args(argv)

    settings = get_settings()
    eval_set = load_eval_set(args.eval_set)
    candidates = sorted({t for v in eval_set.strata.values() for t in v})
    scores = {t: float(r[1]) for t, r in _item_rows(settings, candidates).items()}
    picks = choose_picks(eval_set, scores, _pairs(args.pick, "pick"))
    summary: dict = {"picks": [asdict(p) | {"score": scores.get(p.transaction_id)}
                               for p in picks]}
    if not args.dry_run:
        with db.connect(settings.database_url, autocommit=True) as conn:
            if args.user:
                summary["users"] = ensure_users(conn, _pairs(args.user, "user"),
                                                settings.auth_mode)
            summary["demo_set"] = seed(conn, settings, picks,
                                       investigate=not args.no_investigate)
        summary.pop("picks")
    text = json.dumps(summary, indent=1, default=str)
    print(text)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
    failed = [d["slot"] for d in summary.get("demo_set", []) if d["status"] not in DONE_STATUSES
              and not args.no_investigate]
    missing_users = [u["email"] for u in summary.get("users", [])
                     if u["change"].startswith("missing")]
    return 1 if failed or missing_users else 0


if __name__ == "__main__":
    sys.exit(main())
