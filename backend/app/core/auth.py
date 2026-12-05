"""Authentication.

With Supabase configured, every API call must carry a Supabase access token
(`Authorization: Bearer <jwt>`). Tokens are verified with the project's public JWKS
(asymmetric keys, preferred) or with the legacy HS256 JWT secret.

Without Supabase, setting APP_PASSWORD turns on a simple single-owner sign-in: POST /api/auth/login with the
password returns a signed token (HS256, signed with APP_SECRET) that is checked the same way.

With none of these configured, the API runs in single-user demo mode as user "local-demo".
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import Settings, get_settings

bearer = HTTPBearer(auto_error=False)


@dataclass
class CurrentUser:
    id: str
    email: str | None
    demo_mode: bool


@lru_cache
def _jwks_client(url: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(url, cache_keys=True)


APP_ISSUER = "aoi-password"


def issue_password_token(settings: Settings) -> tuple[str, int]:
    import time

    now = int(time.time())
    exp = now + settings.session_days * 86400
    claims = {"sub": "owner", "aud": "authenticated", "iss": APP_ISSUER, "iat": now, "exp": exp}
    return jwt.encode(claims, settings.token_secret, algorithm="HS256"), exp


def verify_token(token: str, settings: Settings) -> dict:
    if settings.auth_mode == "password":
        return jwt.decode(token, settings.token_secret, algorithms=["HS256"], audience="authenticated", issuer=APP_ISSUER)
    header = jwt.get_unverified_header(token)
    alg = header.get("alg", "")
    if alg == "HS256":
        if not settings.supabase_jwt_secret:
            raise jwt.InvalidTokenError("HS256 token but SUPABASE_JWT_SECRET is not set")
        return jwt.decode(token, settings.supabase_jwt_secret, algorithms=["HS256"], audience="authenticated")
    if not settings.supabase_url:
        raise jwt.InvalidTokenError("Asymmetric token but SUPABASE_URL is not set")
    jwks_url = settings.supabase_url.rstrip("/") + "/auth/v1/.well-known/jwks.json"
    key = _jwks_client(jwks_url).get_signing_key_from_jwt(token)
    return jwt.decode(token, key.key, algorithms=["RS256", "ES256"], audience="authenticated")


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    settings: Settings = Depends(get_settings),
) -> CurrentUser:
    if not settings.auth_enabled:
        return CurrentUser(id="local-demo", email=None, demo_mode=True)
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in required", headers={"WWW-Authenticate": "Bearer"})
    try:
        claims = verify_token(creds.credentials, settings)
    except (jwt.PyJWTError, jwt.PyJWKClientError) as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, f"Invalid token: {exc}") from exc
    return CurrentUser(id=claims["sub"], email=claims.get("email"), demo_mode=False)
