"""Authentication and role enforcement (spec §5.8).

The browser signs in with Supabase Auth and sends its access token as a Bearer header. In
``supabase`` mode the token is checked against the project's JWKS (asymmetric keys); in ``test``
mode it is HS256 with ``Settings.test_jwt_secret``. Either way the role comes from ``app_users``,
never from the token, so changing a role takes effect on the next request.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated, Literal
from uuid import UUID

import jwt
import psycopg
from fastapi import Depends, HTTPException, Request, status

from fraudlens.api.deps import get_conn
from fraudlens.config import Settings, get_settings

Role = Literal["analyst", "reviewer", "admin"]
AUDIENCE = "authenticated"
# A laptop clock slightly behind Supabase's would refuse a token issued "now" (iat in the future).
CLOCK_LEEWAY_S = 30
SUPABASE_ALGORITHMS = ["ES256", "RS256", "EdDSA"]


@dataclass(frozen=True)
class User:
    id: UUID
    email: str
    role: Role
    display_name: str | None = None


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED, detail=detail, headers={"WWW-Authenticate": "Bearer"}
    )


@lru_cache(maxsize=4)
def _jwks_client(url: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(url, cache_keys=True, lifespan=3600, timeout=5)


def decode_token(token: str, settings: Settings) -> dict:
    """Verified claims, or HTTP 401. Signature, expiry and audience are always checked."""
    try:
        if settings.auth_mode == "test":
            if not settings.test_jwt_secret:
                raise _unauthorized("test auth mode without FRAUDLENS_TEST_JWT_SECRET")
            return jwt.decode(
                token, settings.test_jwt_secret, algorithms=["HS256"], audience=AUDIENCE,
                leeway=CLOCK_LEEWAY_S,
                options={"require": ["exp", "sub"]},
            )
        if not settings.supabase_jwks_url or not settings.supabase_url:
            # Without the URL there is no issuer to check, so refuse rather than skip it.
            raise _unauthorized(
                "FRAUDLENS_SUPABASE_URL and FRAUDLENS_SUPABASE_JWKS_URL must be set")
        key = _jwks_client(settings.supabase_jwks_url).get_signing_key_from_jwt(token)
        # Verify with the key's own algorithm only: a token whose alg header disagrees with its
        # key is rejected, never fed to the wrong verifier (which raised TypeError -> 500).
        if key.algorithm_name not in SUPABASE_ALGORITHMS:
            raise _unauthorized("signing key uses an unsupported algorithm")
        issuer = f"{settings.supabase_url.rstrip('/')}/auth/v1"
        return jwt.decode(
            token,
            key,
            algorithms=[key.algorithm_name],
            audience=AUDIENCE,
            issuer=issuer,
            leeway=CLOCK_LEEWAY_S,
            options={"require": ["exp", "sub"]},
        )
    except HTTPException:
        raise
    except (jwt.PyJWTError, jwt.PyJWKClientError, TypeError, ValueError) as exc:
        raise _unauthorized("invalid token") from exc


def bearer_token(request: Request) -> str:
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise _unauthorized("missing bearer token")
    return token.strip()


def user_from_token(token: str, conn: psycopg.Connection) -> User:
    claims = decode_token(token, get_settings())
    try:
        user_id = UUID(str(claims.get("sub")))
    except ValueError as exc:
        raise _unauthorized("token subject is not a user id") from exc
    row = conn.execute("SELECT email, role, display_name FROM app_users WHERE id = %s",
                       [user_id]).fetchone()
    if row is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="no FraudLens account for this user")
    return User(id=user_id, email=row[0], role=row[1], display_name=row[2])


Conn = Annotated[psycopg.Connection, Depends(get_conn)]


def current_user(request: Request, conn: Conn) -> User:
    return user_from_token(bearer_token(request), conn)


CurrentUser = Annotated[User, Depends(current_user)]


def require_role(*roles: Role) -> Callable[..., User]:
    """Dependency that returns the caller, or 403 when their role is not one of ``roles``."""
    allowed = frozenset(roles)

    def dependency(user: CurrentUser) -> User:
        if user.role not in allowed:
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="role not allowed")
        return user

    return dependency
