"""Task 5.3: REST API, role matrix and the SSE relay."""

from __future__ import annotations

import json
import threading

import fakeredis
import pytest
from fastapi.testclient import TestClient

from fraudlens.api.deps import get_async_redis, get_enqueue_rerun
from fraudlens.api.main import app
from fraudlens.workflow.cases import transition
from tests.helpers import TEST_JWT_SECRET, auth_header, make_test_token
from tests.p5_seed import COUNTERPARTY, SUBJECT, SUBJECT_ALIAS, add_case, add_user, case_state

ROLES = ("analyst", "reviewer", "admin")


@pytest.fixture
def redis_server():
    return fakeredis.FakeServer()


@pytest.fixture
def queued():
    return []


@pytest.fixture
def client(monkeypatch, database_url, redis_server, queued):
    from fraudlens.config import get_settings

    monkeypatch.setenv("FRAUDLENS_AUTH_MODE", "test")
    monkeypatch.setenv("FRAUDLENS_TEST_JWT_SECRET", TEST_JWT_SECRET)
    get_settings.cache_clear()

    async def fake_redis():
        client = fakeredis.aioredis.FakeRedis(server=redis_server)
        try:
            yield client
        finally:
            await client.aclose()

    app.dependency_overrides[get_async_redis] = fake_redis
    app.dependency_overrides[get_enqueue_rerun] = lambda: (lambda c, v: queued.append((c, v)))
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    get_settings.cache_clear()


@pytest.fixture
def world(conn):
    """One user per role, a case ready for review, and a case with an STR draft."""
    users = {role: add_user(conn, role) for role in ROLES}
    headers = {role: auth_header(make_test_token(u.id, u.email)) for role, u in users.items()}
    case_id = add_case(conn)
    str_case = add_case(conn)
    preparer = add_user(conn, "analyst")
    transition(conn, str_case, "approve_escalate", preparer,
               expected_version=case_state(conn, str_case)[1])
    str_id = conn.execute("SELECT id FROM strs WHERE case_id = %s", [str_case]).fetchone()[0]
    return {"users": users, "headers": headers, "case": case_id, "str_case": str_case,
            "str": str_id, "conn": conn}


# (method, path template, json body or None, roles allowed). {case} / {str} / {rule} / {user}
# are filled from the world fixture.
ROUTES = [
    ("GET", "/alerts", None, {"analyst", "admin"}),
    ("GET", "/cases/{case}", None, {"analyst", "reviewer", "admin"}),
    ("POST", "/cases/{case}/investigate", "version", {"analyst"}),
    ("POST", "/cases/{case}/transition", "close", {"analyst"}),
    ("GET", "/str", None, {"reviewer", "admin"}),
    ("GET", "/str/{str}", None, {"reviewer", "admin"}),
    ("GET", "/str/{str}/html", None, {"reviewer", "admin"}),
    ("GET", "/audit", None, {"admin"}),
    ("POST", "/audit/verify", None, {"admin"}),
    ("GET", "/rules", None, {"admin"}),
    ("PATCH", "/rules/R1", {"enabled": False}, {"admin"}),
    ("GET", "/models", None, {"admin"}),
    ("GET", "/users", None, {"admin"}),
    ("GET", "/users/me", None, {"analyst", "reviewer", "admin"}),
    ("PATCH", "/users/{user}", {"role": "reviewer"}, {"admin"}),
    ("GET", "/eval/latest", None, {"analyst", "reviewer", "admin"}),
    ("POST", "/demo/clock", {"advance_seconds": 3600}, {"admin"}),
    ("GET", "/demo/clock", None, {"admin"}),
]


def _request(client, world, method, template, body):
    path = template.format(case=world["case"], str=world["str"],
                           user=world["users"]["analyst"].id)
    version = case_state(world["conn"], world["case"])[1]
    if body == "close":
        body = {"action": "approve_close", "reason": "benign payroll",
                "expected_version": version}
    elif body == "version":
        body = {"expected_version": version}
    return path, body


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize(("method", "template", "body", "allowed"), ROUTES,
                         ids=[f"{m} {t}" for m, t, _, _ in ROUTES])
def test_role_matrix(client, world, method, template, body, allowed, role):
    path, json_body = _request(client, world, method, template, body)
    response = client.request(method, path, json=json_body, headers=world["headers"][role])
    if role in allowed:
        assert response.status_code in (200, 202), (response.status_code, response.text)
    else:
        assert response.status_code == 403, (response.status_code, response.text)


@pytest.mark.parametrize("role", ROLES)
def test_role_matrix_events(client, world, role):
    path = f"/cases/{world['case']}/events"
    if role not in {"analyst", "admin"}:
        assert client.get(path, headers=world["headers"][role]).status_code == 403
        return
    with client.stream("GET", path, headers=world["headers"][role]) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        assert next(response.iter_lines()).startswith("event: ready")


@pytest.mark.parametrize(("method", "template", "body", "allowed"), ROUTES,
                         ids=[f"{m} {t}" for m, t, _, _ in ROUTES])
def test_every_route_needs_a_token(client, world, method, template, body, allowed):
    path, json_body = _request(client, world, method, template, body)
    assert client.request(method, path, json=json_body).status_code == 401


def test_case_detail_unmasks_for_human(client, world):
    response = client.get(f"/cases/{world['case']}", headers=world["headers"]["reviewer"])
    assert response.status_code == 200
    detail = response.json()
    assert detail["pseudonyms"][SUBJECT_ALIAS] == SUBJECT
    assert COUNTERPARTY in detail["pseudonyms"].values()
    nodes = {n["id"]: n for n in detail["graph"]["nodes"]}
    assert nodes[SUBJECT_ALIAS]["account_key"] == SUBJECT and nodes[SUBJECT_ALIAS]["subject"]
    assert detail["case"]["status"] == "report_ready"
    assert detail["report"]["body"]["typology"] == "FAN-IN"


def test_case_detail_names_the_cited_documents(client, world):
    detail = client.get(f"/cases/{world['case']}", headers=world["headers"]["analyst"]).json()
    clause = detail["clauses"]["PMLR2005:R8(2)"]
    assert clause["doc_title"] == "PML (Maintenance of Records) Rules, 2005"
    assert clause["doc_date"] == "2005-07-01"
    assert (clause["clause_no"], clause["status"]) == ("8(2)", "current")


def test_case_detail_names_the_report_the_case_rests_on(client, conn, world):
    """A failed rerun keeps cases.report_id, so the case view can mark its report as cached."""
    detail = client.get(f"/cases/{world['case']}", headers=world["headers"]["analyst"]).json()
    assert detail["case"]["report_id"] is None  # the seed does not set it; the worker does
    conn.execute("UPDATE cases SET report_id = (SELECT max(id) FROM reports WHERE case_id = %s)"
                 " WHERE id = %s", [world["case"], world["case"]])
    detail = client.get(f"/cases/{world['case']}", headers=world["headers"]["analyst"]).json()
    assert detail["case"]["report_id"] == detail["report"]["id"]
    conn.execute("UPDATE cases SET status = 'investigation_failed' WHERE id = %s", [world["case"]])
    detail = client.get(f"/cases/{world['case']}", headers=world["headers"]["analyst"]).json()
    assert detail["case"]["status"] == "investigation_failed"
    assert detail["case"]["report_id"] == detail["report"]["id"]


def test_case_detail_404(client, world):
    assert client.get("/cases/999999", headers=world["headers"]["analyst"]).status_code == 404


def test_transition_conflict_returns_409(client, world):
    version = case_state(world["conn"], world["case"])[1]
    body = {"action": "approve_close", "reason": "benign", "expected_version": version}
    headers = world["headers"]["analyst"]
    first = client.post(f"/cases/{world['case']}/transition", json=body, headers=headers)
    assert first.status_code == 200 and first.json()["status"] == "closed"
    second = client.post(f"/cases/{world['case']}/transition", json=body, headers=headers)
    assert second.status_code == 409


def test_transition_errors_map_to_status_codes(client, world):
    case_path = f"/cases/{world['case']}/transition"
    version = case_state(world["conn"], world["case"])[1]
    no_reason = {"action": "approve_close", "expected_version": version}
    assert client.post(case_path, json=no_reason,
                       headers=world["headers"]["analyst"]).status_code == 422
    sign_off = {"action": "sign_off", "expected_version": version}
    assert client.post(case_path, json=sign_off,
                       headers=world["headers"]["reviewer"]).status_code == 409
    assert client.post("/cases/999999/transition", json=no_reason | {"reason": "x"},
                       headers=world["headers"]["analyst"]).status_code == 404


def test_four_eyes_returns_403(client, world, conn):
    preparer = conn.execute("SELECT prepared_by FROM strs WHERE id = %s",
                            [world["str"]]).fetchone()[0]
    conn.execute("UPDATE app_users SET role = 'reviewer' WHERE id = %s", [preparer])
    email = conn.execute("SELECT email FROM app_users WHERE id = %s", [preparer]).fetchone()[0]
    body = {"action": "sign_off",
            "expected_version": case_state(conn, world["str_case"])[1]}
    response = client.post(f"/cases/{world['str_case']}/transition", json=body,
                           headers=auth_header(make_test_token(preparer, email)))
    assert response.status_code == 403


def test_investigate_enqueues(client, world, queued):
    version = case_state(world["conn"], world["case"])[1]
    response = client.post(f"/cases/{world['case']}/investigate",
                           json={"expected_version": version},
                           headers=world["headers"]["analyst"])
    assert response.status_code == 202
    assert queued == [(world["case"], version + 1)]
    assert case_state(world["conn"], world["case"]) == ("investigating", version + 1)


def test_investigate_double_click_queues_one_run(client, world, queued):
    body = {"expected_version": case_state(world["conn"], world["case"])[1]}
    path = f"/cases/{world['case']}/investigate"
    headers = world["headers"]["analyst"]
    assert client.post(path, json=body, headers=headers).status_code == 202
    assert client.post(path, json=body, headers=headers).status_code == 409
    assert len(queued) == 1


def test_investigate_refuses_finished_case(client, world, queued):
    body = {"expected_version": case_state(world["conn"], world["str_case"])[1]}
    response = client.post(f"/cases/{world['str_case']}/investigate", json=body,
                           headers=world["headers"]["analyst"])
    assert response.status_code == 409
    assert queued == []


def test_sse_relays_published_event(client, world, redis_server):
    path = f"/cases/{world['case']}/events"
    event = {"type": "step", "case_id": world["case"], "tool": "get_transactions"}
    publisher = fakeredis.FakeRedis(server=redis_server)
    with client.stream("GET", path, headers=world["headers"]["analyst"]) as response:
        lines = response.iter_lines()
        assert next(lines).startswith("event: ready")
        assert next(lines) == "data: {}"
        # Publish from another thread once the relay is subscribed.
        threading.Timer(0.2, publisher.publish,
                        args=(f"case:{world['case']}", json.dumps(event))).start()
        data = next(line for line in lines if line.startswith("data:"))
    assert json.loads(data.removeprefix("data:").strip()) == event


def test_sse_accepts_query_token(client, world):
    """EventSource cannot send headers, so the token may come as ?access_token=."""
    token = world["headers"]["admin"]["Authorization"].split()[1]
    with client.stream("GET", f"/cases/{world['case']}/events?access_token={token}") as resp:
        assert resp.status_code == 200


def test_audit_verify_ok(client, world):
    response = client.post("/audit/verify", headers=world["headers"]["admin"])
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True and body["checked"] >= 1 and body["first_bad_id"] is None


@pytest.mark.parametrize("role", ROLES)
def test_users_me_returns_the_caller(client, world, role):
    user = world["users"][role]
    response = client.get("/users/me", headers=world["headers"][role])
    assert response.status_code == 200
    body = response.json()
    assert (body["id"], body["email"], body["role"]) == (str(user.id), user.email, role)


def test_admin_cannot_change_own_role(client, world):
    admin = world["users"]["admin"]
    response = client.patch(f"/users/{admin.id}", json={"role": "analyst"},
                            headers=world["headers"]["admin"])
    assert response.status_code == 409


def test_demo_clock_advances_and_never_goes_negative(client, world):
    headers = world["headers"]["admin"]
    assert client.post("/demo/clock", json={"advance_seconds": 7200},
                       headers=headers).json()["offset_seconds"] == 7200
    assert client.post("/demo/clock", json={"advance_seconds": -99999},
                       headers=headers).json()["offset_seconds"] == 0
    assert client.post("/demo/clock", json={"advance_seconds": 10**18},
                       headers=headers).status_code == 422


def test_alerts_filters_and_paginates(client, world):
    headers = world["headers"]["analyst"]
    page = client.get("/alerts?limit=1", headers=headers).json()
    assert len(page["items"]) == 1 and page["next_cursor"]
    rest = client.get(f"/alerts?limit=10&cursor={page['next_cursor']}", headers=headers).json()
    ids = [page["items"][0]["id"]] + [a["id"] for a in rest["items"]]
    assert len(ids) == len(set(ids)) == 2
    drafts = client.get("/alerts?status=str_draft", headers=headers).json()["items"]
    assert [a["case_id"] for a in drafts] == [world["str_case"]]
    assert client.get("/alerts?min_score=0.99", headers=headers).json()["items"] == []


def test_alerts_carry_report_typology(client, world):
    conn = world["conn"]
    no_report = add_case(conn)
    conn.execute("DELETE FROM reports WHERE case_id = %s", [no_report])
    items = client.get("/alerts?limit=50", headers=world["headers"]["analyst"]).json()["items"]
    typology = {a["case_id"]: a["typology"] for a in items}
    assert typology[world["case"]] == "FAN-IN"
    assert typology[no_report] is None


def test_str_html_is_html(client, world):
    response = client.get(f"/str/{world['str']}/html", headers=world["headers"]["reviewer"])
    assert response.headers["content-type"].startswith("text/html")
    assert SUBJECT in response.text and "promptly" in response.text


def test_openapi_served(client):
    spec = client.get("/openapi.json").json()
    assert "/cases/{case_id}/transition" in spec["paths"]


def test_latest_eval_skips_unscored_and_indian_runs(client, world):
    conn = world["conn"]
    scored = {"decision": {}, "eval_set": {"seed": 23}}
    runs = [conn.execute(
        "INSERT INTO eval_runs (provider, metrics, finished_at)"
        " VALUES ('gemini', %s::jsonb, now() + make_interval(hours => %s)) RETURNING id",
        [json.dumps(metrics), hours]).fetchone()[0] for hours, metrics in enumerate([
            {"decision": {}}, scored,
            {"eval_set": {"seed": 7}},  # finished but never scored (a tuning run)
            {"decision": {}, "eval_set": {"dataset": "india"}},
        ])]
    got = client.get("/eval/latest", headers=world["headers"]["analyst"]).json()["run"]
    assert got["id"] == runs[1]
