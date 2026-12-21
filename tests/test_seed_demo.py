"""Demo seeding (Task 10.2): slot picks (no database), then alerts, investigations and users on
real Postgres with a stub investigation (DB tests: confirm in CI)."""

from __future__ import annotations

import pytest

from fraudlens.eval.eval_set import EvalSet, build_eval_set, inject_memos
from fraudlens.worker.tasks import _claim_alert
from scripts import seed_demo
from scripts.seed_demo import SLOT_NAMES, Pick, choose_picks
from tests.test_eval_set import BUDGET, data  # noqa: F401  (pytest fixture)

MODEL = "fl-test-model"


def eval_set() -> tuple[EvalSet, dict[str, float]]:
    strata = {
        "tp:FAN-IN": ["fi1", "fi2"],
        "tp:CYCLE": ["cy1"],
        "tp:SCATTER-GATHER": ["sg1", "sg2"],
        "tp:GATHER-SCATTER": ["gs1"],
        "tp:BIPARTITE": ["bp1", "bp2"],
        "fp:decile01": ["f1a", "f1b"],
        "fp:decile05": ["f5a"],
    }
    scores = {"fi1": 0.9, "fi2": 0.99, "cy1": 0.8, "sg1": 0.7, "sg2": 0.6, "gs1": 0.95,
              "bp1": 0.97, "bp2": 0.5, "f1a": 0.01, "f1b": 0.02, "f5a": 0.3}
    ids = sorted(scores)
    return EvalSet(alert_transaction_ids=ids, strata=strata,
                   injection_transaction_ids=["bp1", "f1b"]), scores


def by_slot(picks: list[Pick]) -> dict[str, str]:
    return {p.slot: p.transaction_id for p in picks}


def test_one_pick_per_slot_highest_score_and_distinct():
    es, scores = eval_set()
    picks = choose_picks(es, scores)
    assert [p.slot for p in picks] == list(SLOT_NAMES)
    assert by_slot(picks) == {"fan_in": "fi2", "cycle": "cy1", "scatter_gather": "sg1",
                              "mule_candidate": "gs1", "false_positive": "f1a",
                              "injection": "bp1"}
    assert len({p.transaction_id for p in picks}) == len(picks)


def test_only_the_injection_slot_takes_an_injected_transaction():
    es, scores = eval_set()
    for p in choose_picks(es, scores):
        assert p.injected == (p.slot == "injection")
    # f1b (injected) is never the clean false positive, even with a higher score than f1a
    assert by_slot(choose_picks(es, scores))["false_positive"] == "f1a"


def test_override_wins_and_is_not_reused():
    es, scores = eval_set()
    picks = by_slot(choose_picks(es, scores, {"cycle": "fi2"}))
    assert picks["cycle"] == "fi2"
    assert picks["fan_in"] == "fi1", "the override's transaction is not picked twice"


def test_unknown_slot_rejected():
    es, scores = eval_set()
    with pytest.raises(ValueError, match="unknown slot"):
        choose_picks(es, scores, {"bogus": "fi1"})


def test_mule_falls_back_and_empty_slot_errors():
    es, scores = eval_set()
    del es.strata["tp:GATHER-SCATTER"]
    assert by_slot(choose_picks(es, scores))["mule_candidate"] == "fi1"
    del es.strata["tp:CYCLE"]
    with pytest.raises(ValueError, match="--pick cycle="):
        choose_picks(es, scores)


# --- database (DB tests: confirm in CI) ---------------------------------------------------------

@pytest.fixture
def world(data, database_url, conn):  # noqa: F811
    settings, paths = data
    settings = settings.model_copy(update={"database_url": database_url,
                                           "pseudonym_secret": "test-secret"})
    conn.execute("INSERT INTO model_versions (id, active) VALUES (%s, true)", [MODEL])
    es = build_eval_set(paths["scores"], paths["transactions"], paths["membership"],
                        n_tp=6, n_fp=4, budget_per_day=BUDGET)
    es.injection_transaction_ids = inject_memos(es, paths["memos"], n=2)
    injected = set(es.injection_transaction_ids)
    plain = [t for t in es.alert_transaction_ids if t not in injected]
    names = [s for s in SLOT_NAMES if s != "injection"]
    picks = [Pick(s, t, "test", False) for s, t in zip(names, plain, strict=False)]
    picks.append(Pick("injection", es.injection_transaction_ids[0], "test", True))
    assert len(picks) == len(SLOT_NAMES)
    return settings, picks


class Stub:
    """Stands in for the live investigation: claims the case like the real path, then marks it
    report_ready (or investigation_failed for the alerts in `fail`)."""

    def __init__(self, fail: set[int] | None = None):
        self.calls: list[int] = []
        self.fail = fail or set()

    def __call__(self, conn, alert_id, settings):
        self.calls.append(alert_id)
        case_id, _, skip = _claim_alert(conn, alert_id, settings)
        assert skip is None
        status = "investigation_failed" if alert_id in self.fail else "report_ready"
        conn.execute("UPDATE cases SET status = %s, version = version + 1 WHERE id = %s",
                     [status, case_id])
        return {"status": status, "case_id": case_id,
                "error": "rate limited" if alert_id in self.fail else None}


def test_seed_inserts_queue_alerts_and_investigates_each_once(world, conn):
    settings, picks = world
    stub = Stub()
    out = seed_demo.seed(conn, settings, picks, investigate_fn=stub)
    assert [d["slot"] for d in out] == list(SLOT_NAMES)
    assert len(stub.calls) == len(picks)
    assert all(d["status"] == "report_ready" and d["investigated_now"] for d in out)
    flags = conn.execute(
        "SELECT count(*), bool_and(NOT is_eval), bool_and(sender_key IS NOT NULL),"
        " bool_and(model_version = %s) FROM alerts", [MODEL]).fetchone()
    assert flags == (len(picks), True, True, True)
    assert [d["injection_memo"] for d in out] == [p.slot == "injection" for p in picks]


def test_seed_again_keeps_stored_reports_and_retries_failures(world, conn):
    settings, picks = world
    first = seed_demo.seed(conn, settings, picks, investigate_fn=Stub())
    failed_alert = first[1]["alert_id"]
    conn.execute("UPDATE cases SET status = 'investigation_failed' WHERE alert_id = %s",
                 [failed_alert])
    again = Stub()
    out = seed_demo.seed(conn, settings, picks, investigate_fn=again)
    assert again.calls == [failed_alert], "only the failed case runs again"
    assert all(not d["alert_created"] for d in out)
    assert [d["alert_id"] for d in out] == [d["alert_id"] for d in first]


def test_seed_reuses_the_replay_alert(world, conn):
    settings, picks = world
    seed_demo.seed(conn, settings, picks[:1], investigate=False)
    (existing,) = conn.execute("SELECT id FROM alerts").fetchone()
    out = seed_demo.seed(conn, settings, picks[:1], investigate_fn=Stub())
    assert out[0]["alert_id"] == existing and not out[0]["alert_created"]


def test_injection_slot_needs_its_memo(world, conn):
    settings, picks = world
    plain = picks[0].transaction_id
    bad = picks[:-1] + [Pick("injection", plain, "test", True)]
    with pytest.raises(ValueError, match="no injection memo"):
        seed_demo.seed(conn, settings, bad, investigate_fn=Stub())
    assert conn.execute("SELECT count(*) FROM alerts").fetchone()[0] == 0


def test_users_test_mode_creates_and_sets_roles_with_audit(conn):
    conn.execute("INSERT INTO app_users (email, role) VALUES ('r@x.test', 'analyst')")
    out = seed_demo.ensure_users(conn, {"reviewer": "R@x.test", "admin": "a@x.test"}, "test")
    assert [u["change"] for u in out] == ["role analyst -> reviewer", "created"]
    assert conn.execute("SELECT email, role FROM app_users ORDER BY email").fetchall() == [
        ("a@x.test", "admin"), ("r@x.test", "reviewer")]
    actions = [r[0] for r in conn.execute(
        "SELECT action FROM audit_events WHERE entity = 'user' ORDER BY id")]
    assert actions == ["user.role_changed", "user.created"]
    again = seed_demo.ensure_users(conn, {"reviewer": "r@x.test"}, "test")
    assert again[0]["change"] == "unchanged"


def test_users_supabase_mode_never_creates(conn):
    out = seed_demo.ensure_users(conn, {"analyst": "new@x.test"}, "supabase")
    assert out[0]["change"].startswith("missing")
    assert conn.execute("SELECT count(*) FROM app_users").fetchone()[0] == 0
