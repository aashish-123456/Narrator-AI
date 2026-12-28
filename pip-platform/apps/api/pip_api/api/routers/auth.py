"""Authentication."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from ...config import get_settings
from ...core import audit, rbac
from ...core.security import create_access_token, hash_password, verify_password
from ...db.models import Role, User
from ...schemas.models import LoginRequest, TokenResponse, UserOut
from ..deps import Principal, client_ip, get_db, get_principal

router = APIRouter(prefix="/auth", tags=["auth"])
settings = get_settings()


# M3: brute-force guard. In-memory sliding window per account AND per client IP (single-node
# deployment; put a shared store behind it if the API is ever scaled out). Tunable with
# LOGIN_MAX_FAILURES (default 5) within LOGIN_WINDOW_SECONDS (default 900).
import os as _os
import threading as _threading
import time as _time

_LOGIN_FAILS: dict[str, list[float]] = {}
_LOGIN_LOCK = _threading.Lock()


def _login_limits() -> tuple[int, float]:
    try:
        return (int(_os.environ.get("LOGIN_MAX_FAILURES", "5")),
                float(_os.environ.get("LOGIN_WINDOW_SECONDS", "900")))
    except ValueError:
        return 5, 900.0


def _login_blocked(keys: list[str]) -> bool:
    limit, window = _login_limits()
    now = _time.monotonic()
    with _LOGIN_LOCK:
        for k in keys:
            hits = [t for t in _LOGIN_FAILS.get(k, []) if now - t < window]
            _LOGIN_FAILS[k] = hits
            if len(hits) >= limit:
                return True
    return False


def _login_failed(keys: list[str]) -> None:
    now = _time.monotonic()
    with _LOGIN_LOCK:
        for k in keys:
            _LOGIN_FAILS.setdefault(k, []).append(now)


def _login_reset(keys: list[str]) -> None:
    with _LOGIN_LOCK:
        for k in keys:
            _LOGIN_FAILS.pop(k, None)


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, request: Request, db: Session = Depends(get_db)):
    _keys = [f"email:{body.email.lower()}", f"ip:{client_ip(request) or '?'}"]
    if _login_blocked(_keys):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "Too many failed sign-in attempts. Try again later.")
    user = db.query(User).filter(User.email == body.email.lower()).one_or_none()

    # Same error and (roughly) the same work for "no such user" and "wrong
    # password", so the endpoint does not enumerate valid accounts.
    if user is None or not verify_password(body.password, user.password_hash):
        if user is None:
            hash_password(body.password)  # burn equivalent time
        _login_failed(_keys)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    _login_reset(_keys)

    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account is deactivated")

    user.last_login_at = datetime.now(timezone.utc)
    audit.record(
        db, org_id=user.org_id, action="auth.login", target_table="users",
        target_id=user.id, actor_id=user.id, actor_label=user.email,
        after={"result": "success"}, ip=client_ip(request),
    )
    db.commit()

    return TokenResponse(
        access_token=create_access_token(user_id=user.id, org_id=user.org_id, role=user.role.value),
        expires_in=settings.jwt_ttl_minutes * 60,
        user=UserOut.model_validate(user),
        permissions=rbac.permissions_for(user.role),
    )


@router.get("/me", response_model=UserOut)
def me(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    if principal.is_machine:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "API keys have no user profile")
    return UserOut.model_validate(db.query(User).filter(User.id == principal.id).one())


@router.get("/permissions")
def my_permissions(principal: Principal = Depends(get_principal)):
    return {"role": principal.role.value, "permissions": rbac.permissions_for(principal.role)}
