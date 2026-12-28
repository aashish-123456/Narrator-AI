"""Request dependencies: DB session and the authenticated Principal.

Two credential types resolve to the same Principal, so every route and every
RBAC check is written once regardless of whether a human or a machine is calling:

    Authorization: Bearer <jwt>        -> a User
    X-API-Key: pip_sk_...              -> an ApiKey (service integration)
"""
from __future__ import annotations

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from ..core.security import API_KEY_PREFIX, decode_access_token, verify_api_key
from ..db.base import SessionLocal
from ..db.models import ApiKey, Role, User


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@dataclass
class Principal:
    id: uuid.UUID
    org_id: uuid.UUID
    role: Role
    label: str
    kind: str  # "user" | "api_key"

    @property
    def is_machine(self) -> bool:
        return self.kind == "api_key"


def _unauthorised(detail: str = "Not authenticated") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_principal(
    request: Request,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> Principal:
    # --- machine credential ---
    if x_api_key:
        if not x_api_key.startswith(API_KEY_PREFIX):
            raise _unauthorised("Malformed API key")
        # Indexed prefix lookup, then constant-time hash compare on the few
        # candidates -- never a table scan, never a plaintext comparison.
        candidates = (
            db.query(ApiKey)
            .filter(ApiKey.prefix == x_api_key[:12], ApiKey.is_active.is_(True))
            .all()
        )
        for k in candidates:
            if verify_api_key(x_api_key, k.key_hash):
                if k.expires_at and k.expires_at < datetime.now(timezone.utc):
                    raise _unauthorised("API key expired")
                k.last_used_at = datetime.now(timezone.utc)
                db.commit()
                return Principal(k.id, k.org_id, k.role, f"apikey:{k.name}", "api_key")
        raise _unauthorised("Invalid API key")

    # --- human credential ---
    if not authorization or not authorization.lower().startswith("bearer "):
        raise _unauthorised()
    payload = decode_access_token(authorization.split(" ", 1)[1])
    if not payload:
        raise _unauthorised("Invalid or expired token")

    user = db.query(User).filter(User.id == uuid.UUID(payload["sub"])).one_or_none()
    if user is None or not user.is_active:
        raise _unauthorised("User not found or deactivated")

    # Role comes from the database, not the token: a demotion must take effect
    # immediately rather than when the JWT happens to expire.
    return Principal(user.id, user.org_id, user.role, user.email, "user")


def client_ip(request: Request) -> str | None:
    # L1: the FIRST X-Forwarded-For entry is client-supplied (spoofable). Trust the entry added by
    # our own proxy: TRUSTED_PROXY_HOPS (default 1 = one load balancer) entries from the right.
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        import os
        parts = [p.strip() for p in fwd.split(",") if p.strip()]
        try:
            hops = max(1, int(os.environ.get("TRUSTED_PROXY_HOPS", "1")))
        except ValueError:
            hops = 1
        if parts:
            return parts[-hops] if len(parts) >= hops else parts[0]
    return request.client.host if request.client else None
