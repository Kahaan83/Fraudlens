from fastapi import FastAPI
from fastapi.testclient import TestClient

from fraudlens.api.main import add_cors, server_timing
from fraudlens.config import Settings

ORIGIN = "https://fraudlens.vercel.app"


def _app(origins: list[str]) -> FastAPI:
    app = FastAPI()

    @app.get("/ping")
    def ping():
        return {"ok": True}

    @app.get("/boom")
    def boom():
        raise RuntimeError("unexpected")

    # Same order as fraudlens.api.main: server_timing first, so CORS ends up outermost.
    app.middleware("http")(server_timing)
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
    assert [m.cls.__name__ for m in app.user_middleware] == ["BaseHTTPMiddleware"]
    response = TestClient(app).get("/ping", headers={"Origin": ORIGIN})
    assert "access-control-allow-origin" not in response.headers


def test_settings_parse_origins_as_json_list(monkeypatch):
    monkeypatch.setenv("FRAUDLENS_CORS_ORIGINS", f'["{ORIGIN}", "http://localhost:5173"]')
    assert Settings().cors_origins == [ORIGIN, "http://localhost:5173"]
    monkeypatch.delenv("FRAUDLENS_CORS_ORIGINS")
    assert Settings(_env_file=None).cors_origins == []


def test_unhandled_error_is_json_500_with_cors_header():
    """Starlette's own 500 is built outside CORSMiddleware; the browser would block its body."""
    response = TestClient(_app([ORIGIN]), raise_server_exceptions=False).get(
        "/boom", headers={"Origin": ORIGIN}
    )
    assert response.status_code == 500
    assert response.headers["access-control-allow-origin"] == ORIGIN
    assert response.json() == {"detail": "Internal server error", "error": "InternalError"}


def test_origins_are_trimmed_and_lose_trailing_slash():
    app = _app([f" {ORIGIN}/ ", "", "  "])
    response = TestClient(app).get("/ping", headers={"Origin": ORIGIN})
    assert response.headers["access-control-allow-origin"] == ORIGIN


def test_blank_origins_add_no_cors():
    app = _app(["", " "])
    assert "CORSMiddleware" not in [m.cls.__name__ for m in app.user_middleware]
