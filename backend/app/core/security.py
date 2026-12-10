"""Supabase Auth JWT verification and user provisioning for protected FastAPI routes."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

import httpx
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.db.models import User
from app.db.session import get_db

_bearer_scheme = HTTPBearer(auto_error=False)
_jwk_clients: dict[str, PyJWKClient] = {}


@dataclass(frozen=True, slots=True)
class SupabaseAuthClaims:
    """Verified identity claims extracted from a Supabase Auth JWT."""

    supabase_user_id: uuid.UUID
    email: str | None
    role: str
    full_name: str | None


def _resolve_jwks_url(settings: Settings) -> str:
    if settings.supabase_jwks_url.strip():
        return settings.supabase_jwks_url.strip()
    if settings.supabase_url.strip():
        base = settings.supabase_url.strip().rstrip("/")
        return f"{base}/auth/v1/.well-known/jwks.json"
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Supabase Auth JWKS URL is not configured.",
    )


def _get_jwk_client(jwks_url: str) -> PyJWKClient:
    client = _jwk_clients.get(jwks_url)
    if client is None:
        client = PyJWKClient(jwks_url, cache_keys=True, lifespan=3600)
        _jwk_clients[jwks_url] = client
    return client


def decode_supabase_jwt(token: str, settings: Settings) -> SupabaseAuthClaims:
    """Verify and decode a Supabase Auth JWT using the configured project JWKS endpoint.

    Authorization decisions read only verified `sub` and `app_metadata` (never `user_metadata`).
    """
    jwks_url = _resolve_jwks_url(settings)
    jwk_client = _get_jwk_client(jwks_url)
    try:
        signing_key = jwk_client.get_signing_key_from_jwt(token)
        payload: dict[str, Any] = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256", "ES256"],
            audience=settings.supabase_jwt_audience,
            options={"require": ["exp", "sub"]},
        )
    except (jwt.PyJWTError, httpx.HTTPError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired Supabase authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    try:
        sub_uid = uuid.UUID(str(payload["sub"]))
    except (KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="JWT subject claim must be a valid UUID.",
        ) from exc

    app_meta = payload.get("app_metadata")
    app_role = "VIEWER"
    if isinstance(app_meta, dict) and str(app_meta.get("role", "")).upper() in {
        "ADMIN",
        "ANALYST",
        "VIEWER",
    }:
        app_role = str(app_meta["role"]).upper()

    email_val = payload.get("email")
    email = str(email_val).strip().lower() if isinstance(email_val, str) and email_val else None
    return SupabaseAuthClaims(
        supabase_user_id=sub_uid,
        email=email,
        role=app_role,
        full_name=None,
    )


async def get_current_supabase_claims(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    settings: Settings = Depends(get_settings),
) -> SupabaseAuthClaims:
    """Extract and verify Bearer JWT claims from the incoming request."""
    if credentials is None or not credentials.credentials.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Sign in with Supabase Auth to manage personal alerts.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return decode_supabase_jwt(credentials.credentials.strip(), settings)


async def get_current_user(
    claims: SupabaseAuthClaims = Depends(get_current_supabase_claims),
    db: AsyncSession | None = Depends(get_db),
) -> User:
    """Resolve or provision the local User row linked to a verified Supabase Auth UID."""
    if db is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database is not configured.",
        )

    user = await db.scalar(select(User).where(User.supabase_user_id == claims.supabase_user_id))
    if user is not None:
        return user

    fallback_email = claims.email or f"{claims.supabase_user_id}@users.aurum.local"
    by_email = await db.scalar(select(User).where(User.email == fallback_email))
    if by_email is not None:
        by_email.supabase_user_id = claims.supabase_user_id
        await db.commit()
        await db.refresh(by_email)
        return by_email

    user = User(
        supabase_user_id=claims.supabase_user_id,
        email=fallback_email,
        full_name=claims.full_name or fallback_email.split("@", 1)[0],
        role=claims.role,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user
