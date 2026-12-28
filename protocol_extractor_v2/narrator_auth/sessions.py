"""Signed-in browsers. The cookie carries a random token; the database keeps only its SHA-256, so
sessions can be revoked (sign out, switch off, password reset) and a stolen DB yields no tokens."""
from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from pip_api.db.models import User

from . import accounts
from .models import AppAccount, AppSession

SESSION_HOURS = 12
REMEMBER_DAYS = 30
COOKIE_NAME = "narrator_session"
_SLIDE_EVERY_S = 60


@dataclass(frozen=True)
class SessionUser:
    user_id: object
    username: str
    display_name: str
    is_admin: bool
    must_change_password: bool


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)   # SQLite drops the timezone


def create_session(db, user_id, *, remember: bool, ip: str | None, user_agent: str | None) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    life = timedelta(days=REMEMBER_DAYS) if remember else timedelta(hours=SESSION_HOURS)
    db.add(AppSession(token_hash=_hash(token), user_id=user_id, created_at=now, last_seen_at=now,
                      expires_at=now + life, remember=bool(remember),
                      ip=(ip or "")[:64] or None, user_agent=(user_agent or "")[:300] or None))
    db.commit()
    return token


def resolve(db, token: str | None, *, now: datetime | None = None) -> SessionUser | None:
    if not token:
        return None
    now = now or datetime.now(timezone.utc)
    s = db.query(AppSession).filter(AppSession.token_hash == _hash(token)).one_or_none()
    if s is None or s.revoked_at is not None or _aware(s.expires_at) <= now:
        return None
    user = db.query(User).filter(User.id == s.user_id).one_or_none()
    acc = db.query(AppAccount).filter(AppAccount.user_id == s.user_id).one_or_none()
    if user is None or acc is None or not user.is_active:
        return None
    if s.remember and (now - _aware(s.last_seen_at)).total_seconds() >= _SLIDE_EVERY_S:
        s.last_seen_at = now
        s.expires_at = now + timedelta(days=REMEMBER_DAYS)
        db.commit()
    return SessionUser(user_id=user.id, username=acc.username,
                       display_name=user.full_name or acc.username,
                       is_admin=accounts.is_admin(user), must_change_password=bool(acc.must_change_password))


def revoke(db, token: str) -> None:
    s = db.query(AppSession).filter(AppSession.token_hash == _hash(token or "")).one_or_none()
    if s is not None and s.revoked_at is None:
        s.revoked_at = datetime.now(timezone.utc)
        db.commit()


def revoke_all(db, user_id) -> int:
    n = accounts._revoke_sessions(db, user_id)
    db.commit()
    return n
