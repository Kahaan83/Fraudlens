from fastapi import FastAPI
from fastapi.testclient import TestClient

from fraudlens.api.main import add_cors
from fraudlens.config import Settings

ORIGIN = "https://fraudlens.vercel.app"


def _app(origins: list[str]) -> FastAPI:
    app = FastAPI()

    @app.get("/ping")
    def ping():
        return {"ok": True}

    add_cors(app, origins)
    return app


def test_preflight_allows_configured_origin():
    response = TestClient(_app([ORIGIN])).options(
        "/ping",
        headers={
            "Origin": ORIGIN,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "Authorization",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == ORIGIN


def test_simple_request_exposes_server_timing():
    response = TestClient(_app([ORIGIN])).get("/ping", headers={"Origin": ORIGIN})
    assert response.headers["access-control-allow-origin"] == ORIGIN
    assert "Server-Timing" in response.headers["access-control-expose-headers"]


def test_no_cors_header_for_other_origin():
    response = TestClient(_app([ORIGIN])).get("/ping", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in response.headers


def test_empty_list_adds_no_middleware():
    app = _app([])
    assert app.user_middleware == []
    response = TestClient(app).get("/ping", headers={"Origin": ORIGIN})
    assert "access-control-allow-origin" not in response.headers


def test_settings_parse_origins_as_json_list(monkeypatch):
    monkeypatch.setenv("FRAUDLENS_CORS_ORIGINS", f'["{ORIGIN}", "http://localhost:5173"]')
    assert Settings().cors_origins == [ORIGIN, "http://localhost:5173"]
    monkeypatch.delenv("FRAUDLENS_CORS_ORIGINS")
    assert Settings(_env_file=None).cors_origins == []
