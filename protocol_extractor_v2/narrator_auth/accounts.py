"""Accounts: who can sign in, with which role. Built on pip_api's users table + app_accounts."""
from __future__ import annotations

import re
import secrets
import uuid
from datetime import datetime, timezone

from sqlalchemy import func

from pip_api.core import audit
from pip_api.core.security import hash_password, verify_password
from pip_api.db.models import Organization, Role, User

from .models import AppAccount, AppSession, DocumentOwner

MIN_PASSWORD = 10
_ADMIN_ROLES = (Role.ADMIN, Role.OWNER)
_USERNAME_RE = re.compile(r"[a-z0-9._-]{3,80}")
_WORDS = ("plum", "harbor", "river", "cobalt", "maple", "cedar", "amber", "delta", "orbit", "quartz",
          "lumen", "sable", "willow", "falcon", "ember", "glacier", "meadow", "copper", "violet", "summit",
          "lotus", "beacon", "canyon", "harvest", "juniper", "marble", "nectar", "opal", "pebble", "tundra")


class LastAdminError(ValueError):
    """The change would leave the company with no active administrator."""


def normalize_username(s: str) -> str:
    u = (s or "").strip().lower()
    if not _USERNAME_RE.fullmatch(u):
        raise ValueError("Usernames are 3–80 characters: letters, numbers, dots, dashes or underscores.")
    return u


def generate_temp_password() -> str:
    return f"{secrets.choice(_WORDS)}-{secrets.choice(_WORDS)}-{secrets.randbelow(10000):04d}"


def _check_password(pw: str) -> None:
    if len(pw or "") < MIN_PASSWORD:
        raise ValueError(f"Passwords must be at least {MIN_PASSWORD} characters.")


def _org(db) -> Organization:
    return db.query(Organization).filter(Organization.slug == "default").one()


def is_admin(user: User) -> bool:
    return Role(user.role) in _ADMIN_ROLES


def active_admin_count(db) -> int:
    return (db.query(User).join(AppAccount, AppAccount.user_id == User.id)
            .filter(User.role.in_(_ADMIN_ROLES), User.is_active.is_(True)).count())


def _revoke_sessions(db, user_id) -> int:
    now = datetime.now(timezone.utc)
    rows = db.query(AppSession).filter(AppSession.user_id == user_id, AppSession.revoked_at.is_(None)).all()
    for r in rows:
        r.revoked_at = now
    return len(rows)


def _account(db, user_id) -> tuple[AppAccount, User]:
    acc = db.query(AppAccount).filter(AppAccount.user_id == user_id).one_or_none()
    user = db.query(User).filter(User.id == user_id).one_or_none()
    if acc is None or user is None:
        raise LookupError("Account not found")
    return acc, user


def _require_admin(db, actor_id) -> None:
    """Only an active administrator may add or manage users. actor_id None = the local recovery
    tool, first-run setup or Google domain sign-up (no signed-in actor)."""
    if actor_id is None:
        return
    actor = db.query(User).filter(User.id == actor_id).one_or_none()
    has_account = db.query(AppAccount).filter(AppAccount.user_id == actor_id).first() is not None
    if actor is None or not has_account or not actor.is_active or not is_admin(actor):
        raise PermissionError("Only administrators can manage users.")


def _audit(db, action, user_id, actor_id, before=None, after=None):
    audit.record(db, org_id=_org(db).id, action=action, target_table="users", target_id=user_id,
                 actor_id=actor_id, actor_label="narrator-ui", before=before, after=after)


def create_account(db, *, full_name: str, username: str, password: str, role: Role = Role.OPERATOR,
                   google_email: str | None = None, must_change: bool = True,
                   created_by=None) -> AppAccount:
    _require_admin(db, created_by)
    uname = normalize_username(username)
    _check_password(password)
    gmail = (google_email or "").strip().lower() or None
    if db.query(AppAccount).filter(AppAccount.username == uname).first():
        raise ValueError(f"The username {uname} is already taken.")
    if gmail and db.query(AppAccount).filter(AppAccount.google_email == gmail).first():
        raise ValueError(f"{gmail} is already linked to another account.")
    org = _org(db)
    user = User(org_id=org.id, email=gmail or uname, full_name=(full_name or uname).strip()[:200],
                password_hash=hash_password(password), role=role, is_active=True)
    db.add(user)
    db.flush()
    acc = AppAccount(user_id=user.id, username=uname, google_email=gmail,
                     must_change_password=bool(must_change), created_by=created_by)
    db.add(acc)
    _audit(db, "account.create", user.id, created_by, after={"username": uname, "role": Role(role).value})
    db.commit()
    return acc


def authenticate(db, username: str, password: str) -> User | None:
    try:
        uname = normalize_username(username)
    except ValueError:
        hash_password(password or "x")          # same work as a real check (no username probing)
        return None
    acc = db.query(AppAccount).filter(AppAccount.username == uname).one_or_none()
    user = db.query(User).filter(User.id == acc.user_id).one_or_none() if acc else None
    if user is None:
        hash_password(password or "x")
        return None
    if not verify_password(password or "", user.password_hash) or not user.is_active:
        return None
    user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    return user


def set_password(db, user_id, new_password: str, *, must_change: bool = False) -> None:
    _check_password(new_password)
    acc, user = _account(db, user_id)
    user.password_hash = hash_password(new_password)
    acc.must_change_password = bool(must_change)
    db.commit()


def reset_password(db, user_id, *, actor_id) -> str:
    _require_admin(db, actor_id)
    temp = generate_temp_password()
    acc, user = _account(db, user_id)
    user.password_hash = hash_password(temp)
    acc.must_change_password = True
    _revoke_sessions(db, user_id)
    _audit(db, "account.reset_password", user_id, actor_id)
    db.commit()
    return temp


def set_active(db, user_id, active: bool, *, actor_id) -> None:
    _require_admin(db, actor_id)
    acc, user = _account(db, user_id)
    if not active and is_admin(user) and user.is_active and active_admin_count(db) <= 1:
        raise LastAdminError("You can't switch off the last active administrator.")
    before = {"is_active": user.is_active}
    user.is_active = bool(active)
    acc.disabled_reason = None if active else "switched off by an administrator"
    if not active:
        _revoke_sessions(db, user_id)
    _audit(db, "account.set_active", user_id, actor_id, before=before, after={"is_active": bool(active)})
    db.commit()


def set_role(db, user_id, role: Role, *, actor_id) -> None:
    _require_admin(db, actor_id)
    acc, user = _account(db, user_id)
    if is_admin(user) and Role(role) not in _ADMIN_ROLES and user.is_active and active_admin_count(db) <= 1:
        raise LastAdminError("You can't remove the last active administrator.")
    before = {"role": Role(user.role).value}
    user.role = Role(role)
    _audit(db, "account.set_role", user_id, actor_id, before=before, after={"role": Role(role).value})
    db.commit()


def set_google_email(db, user_id, email: str | None, *, actor_id) -> None:
    _require_admin(db, actor_id)
    acc, _user = _account(db, user_id)
    gmail = (email or "").strip().lower() or None
    if gmail and db.query(AppAccount).filter(AppAccount.google_email == gmail,
                                             AppAccount.user_id != user_id).first():
        raise ValueError(f"{gmail} is already linked to another account.")
    acc.google_email = gmail
    _audit(db, "account.google_email", user_id, actor_id, after={"google_email": gmail})
    db.commit()


def delete_account(db, user_id, *, actor_id) -> None:
    """Remove a person's sign-in: their account, sessions and file ownership go; the username can be
    reused. The users row is kept (switched off, anonymised email) so the audit trail still names
    who did what; their files stay in the library for administrators (who can change the owner)."""
    _require_admin(db, actor_id)
    if actor_id is not None and str(actor_id) == str(user_id):
        raise ValueError("You can't delete your own account.")
    acc, user = _account(db, user_id)
    if is_admin(user) and user.is_active and active_admin_count(db) <= 1:
        raise LastAdminError("You can't delete the last active administrator.")
    before = {"username": acc.username, "role": Role(user.role).value}
    _revoke_sessions(db, user_id)
    for row in db.query(DocumentOwner).filter(DocumentOwner.user_id == user_id).all():
        db.delete(row)
    db.delete(acc)
    user.is_active = False
    user.email = f"deleted-{user.id}"
    user.password_hash = hash_password(secrets.token_urlsafe(32))
    _audit(db, "account.delete", user_id, actor_id, before=before, after={"deleted": True})
    db.commit()


def account_for_google_email(db, email: str) -> AppAccount | None:
    e = (email or "").strip().lower()
    return db.query(AppAccount).filter(AppAccount.google_email == e).one_or_none() if e else None


def get_google_domain(db) -> str:
    return str((_org(db).settings or {}).get("google_allowed_domain") or "")


def set_google_domain(db, domain: str, *, actor_id) -> None:
    _require_admin(db, actor_id)
    d = (domain or "").strip().lower().lstrip("@")
    if d and not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", d):
        raise ValueError("Enter a domain like company.com, or leave it empty for invite-only.")
    org = _org(db)
    settings = dict(org.settings or {})
    settings["google_allowed_domain"] = d
    org.settings = settings
    audit.record(db, org_id=org.id, action="org.google_domain", target_table="organizations",
                 target_id=org.id, actor_id=actor_id, actor_label="narrator-ui", after={"domain": d})
    db.commit()


def list_accounts(db) -> list[dict]:
    files = dict(db.query(DocumentOwner.user_id, func.count(DocumentOwner.id))
                 .filter(DocumentOwner.via != "admin").group_by(DocumentOwner.user_id).all())
    out = []
    rows = (db.query(AppAccount, User).join(User, User.id == AppAccount.user_id)
            .order_by(AppAccount.created_at).all())
    for acc, user in rows:
        status = "off" if not user.is_active else ("password_due" if acc.must_change_password else "active")
        out.append({"user_id": user.id, "full_name": user.full_name or acc.username, "username": acc.username,
                    "role": Role(user.role).value, "is_admin": is_admin(user), "status": status,
                    "last_sign_in": user.last_login_at, "files": int(files.get(user.id, 0)),
                    "google_email": acc.google_email})
    return out
