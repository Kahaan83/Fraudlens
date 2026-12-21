"""Task 5.1: JWT verification and role enforcement."""

from __future__ import annotations

import uuid

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from fraudlens.api.auth import CurrentUser, require_role
from tests.helpers import TEST_JWT_SECRET, auth_header, make_test_token


@pytest.fixture
def test_auth(monkeypatch, database_url):
    from fraudlens.config import get_settings

    monkeypatch.setenv("FRAUDLENS_AUTH_MODE", "test")
    monkeypatch.setenv("FRAUDLENS_TEST_JWT_SECRET", TEST_JWT_SECRET)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def client(test_auth):
    app = FastAPI()

    @app.get("/me")
    def me(user: CurrentUser) -> dict:
        return {"id": str(user.id), "email": user.email, "role": user.role}

    @app.get("/reviewers-only", dependencies=[Depends(require_role("reviewer", "admin"))])
    def reviewers_only() -> dict:
        return {"ok": True}

    return TestClient(app)


def add_user(conn, role: str, email: str | None = None) -> uuid.UUID:
    user_id = uuid.uuid4()
    conn.execute(
        "INSERT INTO app_users (id, email, role) VALUES (%s, %s, %s)",
        [user_id, email or f"{role}-{user_id.hex[:6]}@example.test", role],
    )
    return user_id


def test_missing_token_401(client):
    response = client.get("/me")
    assert response.status_code == 401
    assert response.headers.get("www-authenticate", "").lower().startswith("bearer")


def test_bad_signature_401(client, conn):
    user_id = add_user(conn, "analyst")
    token = make_test_token(user_id, "a@example.test", secret="some-other-secret-of-32-bytes-xx")
    assert client.get("/me", headers=auth_header(token)).status_code == 401


def test_expired_token_401(client, conn):
    user_id = add_user(conn, "analyst")
    token = make_test_token(user_id, "a@example.test", expires_in=-60)
    assert client.get("/me", headers=auth_header(token)).status_code == 401


def test_slow_local_clock_is_tolerated_up_to_the_leeway(client, conn):
    """A laptop clock a few seconds behind Supabase's must not refuse a token issued "now"."""
    user_id = add_user(conn, "analyst")
    ahead = make_test_token(user_id, "a@example.test", issued_in=10)
    far_ahead = make_test_token(user_id, "a@example.test", issued_in=300)
    assert client.get("/me", headers=auth_header(ahead)).status_code == 200
    assert client.get("/me", headers=auth_header(far_ahead)).status_code == 401


def test_unknown_user_403(client):
    token = make_test_token(uuid.uuid4(), "nobody@example.test")
    assert client.get("/me", headers=auth_header(token)).status_code == 403


def test_known_user_gets_role_from_app_users(client, conn):
    user_id = add_user(conn, "reviewer", "rev@example.test")
    token = make_test_token(user_id, "rev@example.test")
    response = client.get("/me", headers=auth_header(token))
    assert response.status_code == 200
    assert response.json() == {"id": str(user_id), "email": "rev@example.test", "role": "reviewer"}


def test_require_role_403_for_wrong_role(client, conn):
    analyst = add_user(conn, "analyst")
    reviewer = add_user(conn, "reviewer")
    as_analyst = auth_header(make_test_token(analyst, "a@x"))
    as_reviewer = auth_header(make_test_token(reviewer, "r@x"))
    assert client.get("/reviewers-only", headers=as_analyst).status_code == 403
    assert client.get("/reviewers-only", headers=as_reviewer).status_code == 200


def test_supabase_mode_rejects_hs256_test_token(client, conn, monkeypatch):
    """A test-mode token must not pass when the API is in supabase mode."""
    from fraudlens.config import get_settings

    user_id = add_user(conn, "admin")
    monkeypatch.setenv("FRAUDLENS_AUTH_MODE", "supabase")
    monkeypatch.setenv("FRAUDLENS_SUPABASE_JWKS_URL", "http://127.0.0.1:9/jwks.json")
    get_settings.cache_clear()
    token = make_test_token(user_id, "admin@x")
    assert client.get("/me", headers=auth_header(token)).status_code == 401


@pytest.fixture
def supabase_jwks(monkeypatch, test_auth):
    """Supabase mode with an in-memory ES256 JWKS in place of the network fetch."""
    import json

    import jwt
    from cryptography.hazmat.primitives.asymmetric import ec

    from fraudlens.api import auth
    from fraudlens.config import get_settings

    private = ec.generate_private_key(ec.SECP256R1())
    jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(private.public_key()))
    jwk.update(kid="k1", alg="ES256", use="sig")

    class StubClient:
        def get_signing_key_from_jwt(self, token):
            return jwt.PyJWK(jwk)

    monkeypatch.setattr(auth, "_jwks_client", lambda url: StubClient())
    monkeypatch.setenv("FRAUDLENS_AUTH_MODE", "supabase")
    monkeypatch.setenv("FRAUDLENS_SUPABASE_URL", "https://proj.supabase.co")
    monkeypatch.setenv("FRAUDLENS_SUPABASE_JWKS_URL", "https://proj.supabase.co/jwks")
    get_settings.cache_clear()
    return private


def _supabase_token(private, user_id, **header):
    import time

    import jwt

    now = int(time.time())
    claims = {"sub": str(user_id), "aud": "authenticated", "exp": now + 600, "iat": now,
              "iss": "https://proj.supabase.co/auth/v1"}
    return jwt.encode(claims, private, algorithm="ES256", headers={"kid": "k1", **header})


def test_supabase_token_verified_via_jwks(client, conn, supabase_jwks):
    user_id = add_user(conn, "analyst")
    token = _supabase_token(supabase_jwks, user_id)
    assert client.get("/me", headers=auth_header(token)).status_code == 200


def test_alg_header_not_matching_the_key_is_401_not_500(client, conn, supabase_jwks):
    """A token whose alg says RS256 while its kid names an EC key must be a clean 401."""
    import base64
    import json

    user_id = add_user(conn, "analyst")
    token = _supabase_token(supabase_jwks, user_id)
    header, payload, signature = token.split(".")
    forged = base64.urlsafe_b64encode(json.dumps(
        {"alg": "RS256", "kid": "k1", "typ": "JWT"}).encode()).rstrip(b"=").decode()
    response = client.get("/me", headers=auth_header(f"{forged}.{payload}.{signature}"))
    assert response.status_code == 401


def test_supabase_mode_without_url_refuses_instead_of_skipping_issuer(client, conn,
                                                                      supabase_jwks,
                                                                      monkeypatch):
    from fraudlens.config import get_settings

    user_id = add_user(conn, "analyst")
    token = _supabase_token(supabase_jwks, user_id)
    monkeypatch.setenv("FRAUDLENS_SUPABASE_URL", "")
    get_settings.cache_clear()
    assert client.get("/me", headers=auth_header(token)).status_code == 401


def test_test_mode_token_without_exp_is_refused(client, conn):
    import jwt

    user_id = add_user(conn, "analyst")
    token = jwt.encode({"sub": str(user_id), "aud": "authenticated"},
                       TEST_JWT_SECRET, algorithm="HS256")
    assert client.get("/me", headers=auth_header(token)).status_code == 401
