"""Task 7.2: hold API (role per event, version checks, NCRP pack) and the tick_holds beat task."""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from fraudlens.api.deps import get_hold_clock
from fraudlens.api.main import app
from fraudlens.worker.app import app as celery_app
from fraudlens.workflow.holds import EVENTS, get_hold, propose_hold
from tests.helpers import TEST_JWT_SECRET, auth_header, make_test_token
from tests.p5_seed import SUBJECT, add_case, add_user
from tests.p7_seed import MONDAY, FixedClock, placed_hold, referred_hold, step

ROLES = ("analyst", "reviewer", "admin")
PAYLOADS = {
    "approve": {},
    "place_and_notify": {"channel": "electronic"},
    "record_explanation": {"explanation": "salary"},
    "decide_release": {"reason": "invoices match"},
    "decide_refer": {"reason": "mule pattern confirmed"},
    "release": {"edd_satisfactory": True, "police_direction": False},
    "archive": {},
}


def test_beat_runs_tick_holds_every_minute():
    beat = {v["task"]: v["schedule"] for v in celery_app.conf.beat_schedule.values()}
    assert beat["fraudlens.tick_holds"] == 60.0


def test_payload_examples_cover_every_event():
    assert set(PAYLOADS) == set(EVENTS)


# ---------------------------------------------------------------------------------- DB tests


@pytest.fixture
def api_clock():
    return FixedClock(MONDAY)


@pytest.fixture
def client(monkeypatch, database_url, api_clock):
    from fraudlens.config import get_settings

    monkeypatch.setenv("FRAUDLENS_AUTH_MODE", "test")
    monkeypatch.setenv("FRAUDLENS_TEST_JWT_SECRET", TEST_JWT_SECRET)
    get_settings.cache_clear()
    app.dependency_overrides[get_hold_clock] = lambda: api_clock
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    get_settings.cache_clear()


@pytest.fixture
def people(conn):
    return {role: add_user(conn, role) for role in ROLES}


@pytest.fixture
def headers(people):
    return {role: auth_header(make_test_token(u.id, u.email)) for role, u in people.items()}


def hold_ready_for(conn, people, event: str) -> int:
    """A hold in a state that allows `event`, built 40 days before the API's clock, so a
    referral's day-31 release date has passed by the time the API sees it."""
    clock = FixedClock(MONDAY - timedelta(days=40))
    if event in ("approve", "place_and_notify"):
        hold = propose_hold(conn, add_case(conn), people["analyst"], clock)
        if event == "place_and_notify":
            step(conn, hold.id, "approve", people["reviewer"], clock)
        return hold.id
    if event == "release":
        return referred_hold(conn, people, clock).id
    hold = placed_hold(conn, people, clock)
    if event == "record_explanation":
        return hold.id
    step(conn, hold.id, "record_explanation", people["analyst"], clock, {"explanation": "x"})
    if event in ("decide_release", "decide_refer"):
        return hold.id
    step(conn, hold.id, "decide_release", people["reviewer"], clock, {"reason": "fine"})
    return hold.id  # released: ready for archive


def test_hold_role_matrix(client, conn, people, headers):
    for event, rule in EVENTS.items():
        for role in ROLES:
            hold_id = hold_ready_for(conn, people, event)
            version = get_hold(conn, hold_id).version
            response = client.post(f"/holds/{hold_id}/events", headers=headers[role], json={
                "event": event, "expected_version": version, "payload": PAYLOADS[event]})
            expected = 200 if role == rule.role else 403
            assert response.status_code == expected, (event, role, response.text)
            if expected == 200:
                assert response.json()["version"] == version + 1


def test_propose_and_read_routes(client, conn, people, headers):
    case_id = add_case(conn)
    for role in ("reviewer", "admin"):
        assert client.post(f"/cases/{case_id}/holds", headers=headers[role],
                           json={}).status_code == 403
    response = client.post(f"/cases/{case_id}/holds", headers=headers["analyst"],
                           json={"reason": "mule pattern"})
    assert response.status_code == 201, response.text
    hold = response.json()
    assert (hold["state"], hold["account_key"], hold["version"]) == ("proposed", SUBJECT, 0)
    assert client.post(f"/cases/{case_id}/holds", headers=headers["analyst"],
                       json={}).status_code == 409  # one hold per case
    assert client.post("/cases/999999/holds", headers=headers["analyst"],
                       json={}).status_code == 404

    for role in ROLES:
        listed = client.get("/holds", params={"state": "proposed"}, headers=headers[role])
        assert listed.status_code == 200
        assert [h["id"] for h in listed.json()] == [hold["id"]]
        detail = client.get(f"/holds/{hold['id']}", headers=headers[role])
        assert detail.status_code == 200
    body = detail.json()
    assert body["next_events"] == {"approve": "reviewer"}
    assert [e["event"] for e in body["events"]] == ["propose"]
    assert body["events"][0]["actor_email"] == people["analyst"].email
    assert client.get("/holds", params={"state": "released"},
                      headers=headers["admin"]).json() == []
    assert client.get("/holds", params={"case_id": case_id},
                      headers=headers["admin"]).json()[0]["id"] == hold["id"]
    assert client.get("/holds/999999", headers=headers["admin"]).status_code == 404
    assert client.get("/holds").status_code == 401


def test_api_errors_map_to_statuses(client, conn, people, headers):
    hold_id = hold_ready_for(conn, people, "approve")
    url = f"/holds/{hold_id}/events"
    stale = client.post(url, headers=headers["reviewer"],
                        json={"event": "approve", "expected_version": 5})
    assert stale.status_code == 409 and stale.json()["error"] == "VersionConflict"
    wrong_state = client.post(url, headers=headers["reviewer"],
                              json={"event": "decide_refer", "expected_version": 0,
                                    "payload": {"reason": "x"}})
    assert wrong_state.status_code == 409
    assert client.post(url, headers=headers["reviewer"],
                       json={"event": "explode", "expected_version": 0}).status_code == 422
    assert client.post("/holds/999999/events", headers=headers["reviewer"],
                       json={"event": "approve", "expected_version": 0}).status_code == 404
    placed = hold_ready_for(conn, people, "record_explanation")
    missing = client.post(f"/holds/{placed}/events", headers=headers["analyst"],
                          json={"event": "record_explanation",
                                "expected_version": get_hold(conn, placed).version})
    assert missing.status_code == 422 and missing.json()["error"] == "ReasonRequired"


def test_ncrp_routes(client, conn, people, headers):
    placed = hold_ready_for(conn, people, "record_explanation")
    assert client.get(f"/holds/{placed}/ncrp.html", headers=headers["reviewer"]).status_code \
        == 409
    hold = referred_hold(conn, people, FixedClock(MONDAY))
    for role in ROLES:
        page = client.get(f"/holds/{hold.id}/ncrp.html", headers=headers[role])
        assert page.status_code == 200
        assert page.headers["content-type"].startswith("text/html")
        assert "SIMULATED referral for NCRP-CFCFRMS" in page.text and SUBJECT in page.text
    pack = client.get(f"/holds/{hold.id}/ncrp", headers=headers["analyst"]).json()
    assert pack["bank_decision"]["decision"] == "refer"
    assert client.get(f"/holds/{hold.id}/ncrp.html").status_code == 401


def test_tick_holds_task_eager(conn, people):
    from fraudlens.worker.tasks import tick_holds

    hold = placed_hold(conn, people, FixedClock(MONDAY))
    # The beat task uses the demo clock: move it past the 7-day explanation deadline.
    conn.execute("UPDATE demo_clock SET offset_seconds = %s WHERE id = 1", [
        int((MONDAY + timedelta(days=8)).timestamp()
            - conn.execute("SELECT extract(epoch FROM now())").fetchone()[0])])
    before = {k: celery_app.conf[k] for k in ("task_always_eager", "task_eager_propagates")}
    celery_app.conf.update(task_always_eager=True, task_eager_propagates=True)
    try:
        result = tick_holds.delay().get()
        again = tick_holds.delay().get()
    finally:
        celery_app.conf.update(before)
    assert [(r["hold_id"], r["event"], r["state"]) for r in result] == [
        (hold.id, "explanation_overdue", "explanation_overdue")]
    assert again == []
    assert get_hold(conn, hold.id).state == "explanation_overdue"
