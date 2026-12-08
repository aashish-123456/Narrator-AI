"""First-run bootstrap: create the default org and its owner account.

Idempotent -- safe to run on every boot. The bootstrap password is a dev
convenience and is logged at startup; production deployments should set
BOOTSTRAP_ADMIN_PASSWORD and rotate it after first login.
"""
from __future__ import annotations

import logging

from ..config import get_settings
from ..core import audit
from ..core.security import hash_password
from ..db.base import session_scope
from ..db.models import Organization, Role, User

log = logging.getLogger("pip.bootstrap")
settings = get_settings()


def bootstrap_org() -> tuple[str, bool]:
    """-> (admin_email, created_now)"""
    email = settings.bootstrap_admin_email.lower()

    with session_scope() as db:
        if db.query(User).filter(User.email == email).first():
            return email, False

        org = db.query(Organization).filter(Organization.slug == "default").one_or_none()
        if org is None:
            org = Organization(name="Default Organization", slug="default")
            db.add(org)
            db.flush()

        user = User(
            org_id=org.id,
            email=email,
            full_name="Platform Owner",
            password_hash=hash_password(settings.bootstrap_admin_password),
            role=Role.OWNER,
        )
        db.add(user)
        db.flush()
        audit.record(
            db, org_id=org.id, action="org.bootstrap", target_table="users",
            target_id=user.id, actor_label="system",
            after={"email": email, "role": "owner"},
        )
        log.info("bootstrapped organization 'default' with owner %s", email)
        return email, True
