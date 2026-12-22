"""CI end-to-end smoke test (Task 10.1): the whole Compose stack on fixture data.

    RUN_E2E=1 python -m pytest -q -rs -s tests/e2e

Skipped unless RUN_E2E=1 (the CI job ``smoke`` sets it): it builds the images and starts
``docker-compose.yml`` + ``docker-compose.ci.yml`` + ``tests/e2e/docker-compose.smoke.yml`` (local
Postgres with pgvector, test auth, ``FRAUDLENS_LLM_PROVIDER=fake``, the fixture data). Needs Docker
with Compose v2.

What it does, from the host:
1. prepares ``work/e2e-data``: the fixture's processed files plus a deterministic scores file;
2. starts the stack and waits for it, applies the migrations (``9xxx`` skipped, as in tests),
   registers a model, adds an analyst, a reviewer and an admin, and indexes the fixture corpus
   with the fake embedder (the toolserver uses the same one);
3. replays 10 fixture minutes inside the ``worker`` container with a budget of 1 a day, starting at
   the minute of the best-scored transaction, so exactly that transaction is alerted;
4. waits for the ``agent`` service to investigate it with ``FakeProvider``'s default script
   (``fraudlens.agent.providers.fake.default_script``: evidence, a regulation search, a valid
   needs_more_info report);
5. checks through the API, with test tokens: a ``report_ready`` case with a valid report, the
   analyst approves the escalation, a second person (the reviewer) signs off the STR, and the
   audit chain verifies.

``E2E_KEEP=1`` leaves the stack running afterwards for debugging. On teardown the services' logs
are printed (shown by pytest when the test fails, or always with ``-s``).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import duckdb
import psycopg
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from fraudlens.config import REPO
from tests.conftest import FIXTURE_DATA_DIR, migration_files
from tests.helpers import make_test_token

pytestmark = pytest.mark.skipif(os.environ.get("RUN_E2E") != "1",
                                reason="end-to-end smoke test: set RUN_E2E=1 (CI job smoke)")

PROJECT = "fraudlens-smoke"
COMPOSE = ["docker", "compose", "-p", PROJECT, "-f", "docker-compose.yml",
           "-f", "docker-compose.ci.yml", "-f", "tests/e2e/docker-compose.smoke.yml"]
DB_URL = "postgresql://postgres:postgres@localhost:55432/fraudlens"
API = "http://localhost:8000"
JWT_SECRET = "ci-smoke-test-secret-at-least-32-bytes-long"  # tests/e2e/docker-compose.smoke.yml
MODEL = "fl-smoke-model"
DATA = REPO / "work" / "e2e-data"
USERS = {role: (uuid.UUID(int=i + 1), f"{role}@smoke.test")
         for i, role in enumerate(("analyst", "reviewer", "admin"))}
REPLAY_MINUTES = 10
INVESTIGATION_TIMEOUT_S = 300


def _score(tid: str) -> float:
    return int(hashlib.sha256(f"smoke:{tid}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


def prepare_data(target: Path = DATA) -> tuple[datetime, datetime]:
    """Fixture data plus scores_primary_test.parquet; returns the replay window [start, end)."""
    if target.exists():
        shutil.rmtree(target)
    processed = target / "processed"
    processed.mkdir(parents=True)
    for f in (FIXTURE_DATA_DIR / "processed").glob("*.parquet"):
        shutil.copy(f, processed / f.name)
    tx = duckdb.sql("SELECT transaction_id, timestamp FROM read_parquet($p) ORDER BY 1",
                    params={"p": str(processed / "transactions.parquet")}).fetchall()
    scores = [_score(t) for t, _ in tx]
    pq.write_table(pa.table({
        "transaction_id": [t for t, _ in tx],
        "ts": pa.array([ts for _, ts in tx], pa.timestamp("us")),
        "score": pa.array(scores, pa.float32()),
        "rule_ids": pa.array([[] for _ in tx], pa.list_(pa.string())),
    }), processed / "scores_primary_test.parquet")
    # The containers run as uid 1000: make every file readable whoever owns the checkout.
    for p in [target, *target.rglob("*")]:
        p.chmod(0o755 if p.is_dir() else 0o644)
    best = max(range(len(tx)), key=lambda i: (scores[i], tx[i][0]))
    start = tx[best][1].replace(second=0, microsecond=0)
    return start, start + timedelta(minutes=REPLAY_MINUTES)


def compose(*args: str, check: bool = True, timeout: int = 1200) -> subprocess.CompletedProcess:
    env = {**os.environ, "FRAUDLENS_FIXTURE_DIR": str(DATA)}
    out = subprocess.run([*COMPOSE, *args], cwd=REPO, env=env, text=True, capture_output=True,
                         timeout=timeout)
    if check and out.returncode != 0:
        raise AssertionError(f"docker compose {' '.join(args)} failed ({out.returncode}):\n"
                             f"{out.stdout[-4000:]}\n{out.stderr[-4000:]}")
    return out


def connect(deadline_s: float = 60) -> psycopg.Connection:
    end = time.monotonic() + deadline_s
    while True:
        try:
            return psycopg.connect(DB_URL, autocommit=True, connect_timeout=5)
        except psycopg.OperationalError:
            if time.monotonic() > end:
                raise
            time.sleep(2)


def call(method: str, path: str, role: str, body: dict | None = None) -> dict:
    uid, email = USERS[role]
    req = urllib.request.Request(
        API + path, method=method, data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {make_test_token(uid, email, secret=JWT_SECRET)}",
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise AssertionError(f"{method} {path} as {role}: {e.code} {e.read()[:500]!r}") from e


@pytest.fixture(scope="module")
def stack():
    window = prepare_data()
    try:
        compose("up", "-d", "--build", "--wait", "--wait-timeout", "600")
        yield window
    finally:
        logs = compose("logs", "--no-color", "--tail", "150", check=False, timeout=120)
        print(logs.stdout[-30000:])
        if os.environ.get("E2E_KEEP") != "1":
            compose("down", "-v", "--remove-orphans", check=False, timeout=300)


def setup_database(conn: psycopg.Connection) -> None:
    from fraudlens.corpus.index import index_corpus
    from fraudlens.corpus.search import FakeEmbedder

    for path in migration_files():
        conn.execute(path.read_text(encoding="utf-8"))
    conn.execute("INSERT INTO model_versions (id, active) VALUES (%s, true)", [MODEL])
    for role, (uid, email) in USERS.items():
        conn.execute("INSERT INTO app_users (id, email, role) VALUES (%s, %s, %s)",
                     [uid, email, role])
    assert index_corpus(conn, REPO / "tests" / "fixtures" / "corpus" / "manifest.yaml",
                        FakeEmbedder()) > 0


def wait_for_alerts(conn: psycopg.Connection, timeout_s: float = 60) -> tuple:
    """The replay only queues the scoring task; the worker writes the alerts a moment later."""
    end = time.monotonic() + timeout_s
    while True:
        row = conn.execute("SELECT count(*), bool_and(sender_key IS NOT NULL),"
                           " bool_and(model_version = %s) FROM alerts", [MODEL]).fetchone()
        if row[0] or time.monotonic() > end:
            return row
        time.sleep(0.5)


def wait_for_case(conn: psycopg.Connection) -> int:
    end = time.monotonic() + INVESTIGATION_TIMEOUT_S
    while time.monotonic() < end:
        row = conn.execute("SELECT id, status FROM cases ORDER BY id LIMIT 1").fetchone()
        if row and row[1] == "report_ready":
            return row[0]
        if row and row[1] == "investigation_failed":
            reason = conn.execute(
                "SELECT payload FROM audit_events WHERE action = 'case.investigation_failed'"
                " ORDER BY id DESC LIMIT 1").fetchone()
            pytest.fail(f"case {row[0]} investigation failed: {reason}")
        time.sleep(3)
    counts = conn.execute("SELECT (SELECT count(*) FROM alerts), (SELECT count(*) FROM cases),"
                          " (SELECT string_agg(status, ',') FROM cases)").fetchone()
    pytest.fail(f"no report_ready case after {INVESTIGATION_TIMEOUT_S} s"
                f" (alerts, cases, statuses: {counts})")


def test_smoke_end_to_end(stack):
    start, end = stack
    health = json.loads(urllib.request.urlopen(f"{API}/health", timeout=30).read())
    assert health["status"] == "ok" and health["redis"], health

    with connect() as conn:
        setup_database(conn)

        replay = compose("exec", "-T", "worker", "python", "-m", "fraudlens.replay",
                         "--from", start.isoformat(), "--to", end.isoformat(),
                         "--speedup", "0", "--budget", "1", timeout=300)
        print(replay.stdout[-2000:])
        alerts = wait_for_alerts(conn)
        assert alerts[0] >= 1 and alerts[1] and alerts[2], f"alerts after replay: {alerts}"

        case_id = wait_for_case(conn)
        valid = conn.execute("SELECT r.valid FROM cases c JOIN reports r ON r.id = c.report_id"
                             " WHERE c.id = %s", [case_id]).fetchone()
        assert valid == (True,), f"case {case_id} report: {valid}"
        assert conn.execute("SELECT count(*) FROM tool_calls WHERE case_id = %s",
                            [case_id]).fetchone()[0] >= 3

    detail = call("GET", f"/cases/{case_id}", "analyst")
    assert detail["case"]["status"] == "report_ready" and detail["report"]["valid"]

    escalated = call("POST", f"/cases/{case_id}/transition", "analyst",
                     {"action": "approve_escalate",
                      "expected_version": detail["case"]["version"]})
    assert escalated["status"] == "str_draft", escalated

    signed = call("POST", f"/cases/{case_id}/transition", "reviewer",
                  {"action": "sign_off", "expected_version": escalated["version"]})
    assert signed["status"] == "str_signed_off", signed
    assert call("GET", f"/cases/{case_id}", "reviewer")["str_status"] == "signed_off"

    verified = call("POST", "/audit/verify", "admin")
    assert verified["ok"] and verified["checked"] > 0, verified
