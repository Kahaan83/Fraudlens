"""Test helpers shared across API tests."""

from __future__ import annotations

import time
from uuid import UUID

import jwt

TEST_JWT_SECRET = "test-only-jwt-secret-at-least-32-bytes-long"


def make_test_token(
    user_id: UUID | str,
    email: str,
    *,
    secret: str = TEST_JWT_SECRET,
    expires_in: int = 3600,
    issued_in: int = 0,
) -> str:
    """An HS256 token shaped like a Supabase access token, for FRAUDLENS_AUTH_MODE=test."""
    now = int(time.time())
    claims = {
        "sub": str(user_id),
        "email": email,
        "aud": "authenticated",
        "role": "authenticated",
        "iat": now + issued_in,
        "exp": now + expires_in,
    }
    return jwt.encode(claims, secret, algorithm="HS256")


def auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
