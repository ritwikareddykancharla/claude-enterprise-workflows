"""HS256 JWT authentication powered by PyJWT with optional REQUIRE_AUTH enforcement."""

from __future__ import annotations

import hmac
import time
from typing import Any, Dict, Optional

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.app.config import require_auth_enabled, settings

_bearer = HTTPBearer(auto_error=False)

DEMO_USERS: Dict[str, Dict[str, str]] = {
    "analyst@deloitte-studio.ai": {
        "password": "studio-demo-password",
        "name": "Elena Vance",
        "role": "principal_ai_architect",
        "tenant": "enterprise-advisory-us",
    },
    "admin@deloitte-studio.ai": {
        "password": "studio-admin-password",
        "name": "Marcus Chen",
        "role": "governance_lead",
        "tenant": "enterprise-advisory-us",
    },
}


def create_access_token(
    subject: str,
    *,
    role: str = "principal_ai_architect",
    name: str = "Elena Vance",
    tenant: str = "enterprise-advisory-us",
    ttl_seconds: Optional[int] = None,
    secret: Optional[str] = None,
) -> str:
    """Issue an HS256-signed JWT access token using PyJWT."""
    now = int(time.time())
    exp = now + (ttl_seconds if ttl_seconds is not None else settings.jwt_ttl_seconds)
    payload = {
        "sub": subject,
        "name": name,
        "role": role,
        "tenant": tenant,
        "iat": now,
        "exp": exp,
        "iss": "claude-enterprise-workflows",
    }
    return jwt.encode(payload, secret or settings.jwt_secret, algorithm="HS256")


def verify_access_token(token: str, *, secret: Optional[str] = None) -> Dict[str, Any]:
    """Verify an HS256 JWT signature and expiration using PyJWT."""
    try:
        decoded = jwt.decode(
            token,
            secret or settings.jwt_secret,
            algorithms=["HS256"],
            options={"require": ["exp", "sub"]},
        )
        return dict(decoded)
    except jwt.ExpiredSignatureError as exc:
        raise ValueError("JWT token expired") from exc
    except jwt.InvalidTokenError as exc:
        raise ValueError(f"Invalid JWT token: {exc}") from exc


def authenticate_user(email: str, password: str) -> Optional[Dict[str, str]]:
    user = DEMO_USERS.get(email.lower().strip())
    if not user:
        return None
    if not hmac.compare_digest(user["password"], password):
        return None
    return {
        "email": email.lower().strip(),
        "name": user["name"],
        "role": user["role"],
        "tenant": user["tenant"],
    }


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
) -> Dict[str, Any]:
    """Strict bearer JWT guard (always enforces valid HS256 JWT)."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Bearer JWT token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        user = verify_access_token(credentials.credentials)
        user["auth_mode"] = "jwt-bearer"
        return user
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def get_optional_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
) -> Dict[str, Any]:
    """Optional bearer guard: enforces JWT when REQUIRE_AUTH=1, open demo session otherwise."""
    if require_auth_enabled():
        return get_current_user(credentials)

    if credentials is None or not credentials.credentials:
        return {
            "sub": "analyst@deloitte-studio.ai",
            "name": "Elena Vance",
            "role": "principal_ai_architect",
            "tenant": "enterprise-advisory-us",
            "auth_mode": "demo-session",
        }
    try:
        user = verify_access_token(credentials.credentials)
        user["auth_mode"] = "jwt-bearer"
        return user
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
