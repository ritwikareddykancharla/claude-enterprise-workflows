"""Self-contained HS256 JWT authentication utilities (stdlib-only for Lambda portability)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any, Dict, Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.app.config import settings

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


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def create_access_token(
    subject: str,
    *,
    role: str = "principal_ai_architect",
    name: str = "Elena Vance",
    tenant: str = "enterprise-advisory-us",
    ttl_seconds: Optional[int] = None,
    secret: Optional[str] = None,
) -> str:
    now = int(time.time())
    exp = now + (ttl_seconds if ttl_seconds is not None else settings.jwt_ttl_seconds)
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": subject,
        "name": name,
        "role": role,
        "tenant": tenant,
        "iat": now,
        "exp": exp,
        "iss": "claude-enterprise-workflows",
    }
    h_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    p_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{h_b64}.{p_b64}".encode("ascii")
    key = (secret or settings.jwt_secret).encode("utf-8")
    sig = hmac.new(key, signing_input, hashlib.sha256).digest()
    return f"{h_b64}.{p_b64}.{_b64url_encode(sig)}"


def verify_access_token(token: str, *, secret: Optional[str] = None) -> Dict[str, Any]:
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("Malformed JWT token")
    h_b64, p_b64, s_b64 = parts
    signing_input = f"{h_b64}.{p_b64}".encode("ascii")
    key = (secret or settings.jwt_secret).encode("utf-8")
    expected_sig = hmac.new(key, signing_input, hashlib.sha256).digest()
    actual_sig = _b64url_decode(s_b64)
    if not hmac.compare_digest(expected_sig, actual_sig):
        raise ValueError("Invalid JWT signature")
    payload = json.loads(_b64url_decode(p_b64).decode("utf-8"))
    if int(payload.get("exp", 0)) < int(time.time()):
        raise ValueError("JWT token expired")
    return payload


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
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Bearer JWT token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        return verify_access_token(credentials.credentials)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def get_optional_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
) -> Dict[str, Any]:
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
