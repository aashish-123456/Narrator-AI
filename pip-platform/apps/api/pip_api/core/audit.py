"""Append-only audit trail.

`record()` is the only supported way to write to audit_log. It snapshots the
row before and after the change so a reviewer can reconstruct any historical
state -- the requirement that separates a GxP-credible system from one that
merely logs.
"""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from ..db.models import AuditLog

# Fields that must never be persisted into an audit snapshot.
_REDACT = {"password", "password_hash", "key_hash", "token", "secret", "authorization"}


def snapshot(obj: Any, fields: list[str] | None = None) -> dict:
    """Serialise an ORM row to a JSON-safe dict, redacting credentials."""
    if obj is None:
        return {}
    cols = fields or [c.key for c in obj.__table__.columns]
    out: dict[str, Any] = {}
    for c in cols:
        if c in _REDACT:
            out[c] = "***redacted***"
            continue
        v = getattr(obj, c, None)
        if isinstance(v, uuid.UUID):
            v = str(v)
        elif hasattr(v, "isoformat"):
            v = v.isoformat()
        elif hasattr(v, "value"):  # Enum
            v = v.value
        out[c] = v
    return out


def record(
    db: Session,
    *,
    org_id: uuid.UUID,
    action: str,
    target_table: str,
    target_id: uuid.UUID | None = None,
    actor_id: uuid.UUID | None = None,
    actor_label: str = "system",
    before: dict | None = None,
    after: dict | None = None,
    ip: str | None = None,
) -> AuditLog:
    entry = AuditLog(
        org_id=org_id,
        actor_id=actor_id,
        actor_label=actor_label,
        action=action,
        target_table=target_table,
        target_id=target_id,
        before_state=before or {},
        after_state=after or {},
        ip_address=ip,
    )
    db.add(entry)
    return entry
