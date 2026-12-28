"""Admin surface: users, API keys, audit trail, usage + cost metrics."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from ...adapters.queue import queue
from ...core import audit
from ...core.rbac import Permission, has_permission, require
from ...core.security import generate_api_key, hash_password
from ...db.models import (
    AgentRun,
    ApiKey,
    AuditLog,
    Document,
    DocStatus,
    Page,
    Region,
    RegionStatus,
    Role,
    User,
)
from ...schemas.models import (
    ApiKeyCreate,
    ApiKeyCreated,
    ApiKeyOut,
    AuditOut,
    MetricsOut,
    UserCreate,
    UserOut,
)
from ..deps import Principal, client_ip, get_db

router = APIRouter(prefix="/admin", tags=["admin"])


# ------------------------------------------------------------------- users
@router.get("/users", response_model=list[UserOut])
def list_users(
    principal: Principal = Depends(require(Permission.ADMIN_USERS)),
    db: Session = Depends(get_db),
):
    rows = db.query(User).filter(User.org_id == principal.org_id).order_by(User.created_at).all()
    return [UserOut.model_validate(u) for u in rows]


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    body: UserCreate,
    request: Request,
    principal: Principal = Depends(require(Permission.ADMIN_USERS)),
    db: Session = Depends(get_db),
):
    try:
        role = Role(body.role)
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown role '{body.role}'")

    # Privilege-escalation guard: you cannot mint an account more powerful than
    # your own. Without this, any admin could bootstrap themselves an owner.
    if not _can_grant(principal.role, role):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"A '{principal.role.value}' cannot create a '{role.value}'",
        )

    email = body.email.lower()
    if db.query(User).filter(User.org_id == principal.org_id, User.email == email).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "A user with that email already exists")

    user = User(
        org_id=principal.org_id,
        email=email,
        full_name=body.full_name,
        password_hash=hash_password(body.password),
        role=role,
    )
    db.add(user)
    db.flush()
    audit.record(
        db, org_id=principal.org_id, action="user.create", target_table="users",
        target_id=user.id, actor_id=principal.id, actor_label=principal.label,
        after=audit.snapshot(user), ip=client_ip(request),
    )
    db.commit()
    db.refresh(user)
    return UserOut.model_validate(user)


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: uuid.UUID,
    request: Request,
    role: str | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    principal: Principal = Depends(require(Permission.ADMIN_USERS)),
    db: Session = Depends(get_db),
):
    user = (
        db.query(User)
        .filter(User.id == user_id, User.org_id == principal.org_id)
        .one_or_none()
    )
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if user.id == principal.id and is_active is False:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot deactivate yourself")
    # M4: you may only change users at or below your own rank (an ADMIN must not demote or
    # deactivate an OWNER), and the organisation must always keep one active OWNER.
    if not _can_grant(principal.role, Role(user.role)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Cannot modify a user above your own role")
    if Role(user.role) == Role.OWNER and ((role is not None and role != Role.OWNER.value)
                                          or is_active is False):
        other_owners = (
            db.query(User)
            .filter(User.org_id == principal.org_id, User.id != user.id,
                    User.role == Role.OWNER, User.is_active.is_(True))
            .count()
        )
        if other_owners == 0:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cannot remove the last active owner")

    before = audit.snapshot(user)
    if role is not None:
        try:
            new_role = Role(role)
        except ValueError:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown role '{role}'")
        if not _can_grant(principal.role, new_role):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Cannot grant a role above your own")
        user.role = new_role
    if is_active is not None:
        user.is_active = is_active

    audit.record(
        db, org_id=principal.org_id, action="user.update", target_table="users",
        target_id=user.id, actor_id=principal.id, actor_label=principal.label,
        before=before, after=audit.snapshot(user), ip=client_ip(request),
    )
    db.commit()
    db.refresh(user)
    return UserOut.model_validate(user)


def _can_grant(actor: Role, target: Role) -> bool:
    order = [Role.VIEWER, Role.ANNOTATOR, Role.OPERATOR, Role.ADMIN, Role.OWNER]
    return order.index(target) <= order.index(actor)


# ----------------------------------------------------------------- api keys
@router.get("/api-keys", response_model=list[ApiKeyOut])
def list_keys(
    principal: Principal = Depends(require(Permission.ADMIN_KEYS)),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(ApiKey)
        .filter(ApiKey.org_id == principal.org_id)
        .order_by(ApiKey.created_at.desc())
        .all()
    )
    return [ApiKeyOut.model_validate(k) for k in rows]


@router.post("/api-keys", response_model=ApiKeyCreated, status_code=status.HTTP_201_CREATED)
def create_key(
    body: ApiKeyCreate,
    request: Request,
    principal: Principal = Depends(require(Permission.ADMIN_KEYS)),
    db: Session = Depends(get_db),
):
    try:
        role = Role(body.role)
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown role '{body.role}'")
    if not _can_grant(principal.role, role):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Cannot issue a key above your own role")

    plaintext, prefix, key_hash = generate_api_key()
    key = ApiKey(
        org_id=principal.org_id,
        created_by=principal.id,
        name=body.name,
        prefix=prefix,
        key_hash=key_hash,
        role=role,
        expires_at=(
            datetime.now(timezone.utc) + timedelta(days=body.expires_in_days)
            if body.expires_in_days else None
        ),
    )
    db.add(key)
    db.flush()
    audit.record(
        db, org_id=principal.org_id, action="apikey.create", target_table="api_keys",
        target_id=key.id, actor_id=principal.id, actor_label=principal.label,
        after=audit.snapshot(key), ip=client_ip(request),  # snapshot() redacts key_hash
    )
    db.commit()
    db.refresh(key)

    out = ApiKeyCreated.model_validate(key)
    out.plaintext_key = plaintext  # the only time this value ever leaves the server
    return out


@router.delete("/api-keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_key(
    key_id: uuid.UUID,
    request: Request,
    principal: Principal = Depends(require(Permission.ADMIN_KEYS)),
    db: Session = Depends(get_db),
):
    key = (
        db.query(ApiKey)
        .filter(ApiKey.id == key_id, ApiKey.org_id == principal.org_id)
        .one_or_none()
    )
    if key is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "API key not found")
    before = audit.snapshot(key)
    key.is_active = False  # revoked, not deleted: the audit trail must still resolve it
    audit.record(
        db, org_id=principal.org_id, action="apikey.revoke", target_table="api_keys",
        target_id=key.id, actor_id=principal.id, actor_label=principal.label,
        before=before, after=audit.snapshot(key), ip=client_ip(request),
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# -------------------------------------------------------------------- audit
@router.get("/audit", response_model=list[AuditOut])
def audit_trail(
    action: str | None = Query(default=None),
    target_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=100, le=1000),
    offset: int = 0,
    principal: Principal = Depends(require(Permission.ADMIN_AUDIT)),
    db: Session = Depends(get_db),
):
    q = db.query(AuditLog).filter(AuditLog.org_id == principal.org_id)
    if action:
        q = q.filter(AuditLog.action == action)
    if target_id:
        q = q.filter(AuditLog.target_id == target_id)
    rows = q.order_by(AuditLog.created_at.desc()).offset(offset).limit(limit).all()
    return [AuditOut.model_validate(a) for a in rows]


# ------------------------------------------------------------------ metrics
@router.get("/metrics", response_model=MetricsOut)
def metrics(
    days: int = Query(default=30, le=365),
    principal: Principal = Depends(require(Permission.ADMIN_METRICS)),
    db: Session = Depends(get_db),
):
    """Operational dashboard: throughput, quality, per-agent latency, LLM spend."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    org = principal.org_id

    by_status = dict(
        db.query(Document.status, func.count(Document.id))
        .filter(Document.org_id == org)
        .group_by(Document.status)
        .all()
    )
    docs = {
        "total": sum(by_status.values()),
        "by_status": {k.value if hasattr(k, "value") else str(k): v for k, v in by_status.items()},
    }

    agg = (
        db.query(
            func.count(Document.id),
            func.sum(Document.page_count),
            func.avg(Document.coverage_pct),
            func.avg(Document.confidence),
        )
        .filter(Document.org_id == org, Document.created_at >= since)
        .one()
    )
    n_docs, n_pages, avg_cov, avg_conf = agg

    review_backlog = (
        db.query(func.count(Region.id))
        .join(Page, Region.page_id == Page.id)
        .join(Document, Page.document_id == Document.id)
        .filter(
            Document.org_id == org,
            Region.status.in_([RegionStatus.NEEDS_REVIEW, RegionStatus.FAILED]),
        )
        .scalar()
    ) or 0

    pages = {
        "processed": int(n_pages or 0),
        "avg_coverage_pct": round(float(avg_cov or 0), 2),
        "avg_confidence_pct": round(float(avg_conf or 0), 2),
        "review_backlog": review_backlog,
        "window_days": days,
        "documents_in_window": int(n_docs or 0),
    }

    agent_rows = (
        db.query(
            AgentRun.agent,
            func.count(AgentRun.id),
            func.avg(AgentRun.duration_ms),
            func.sum(AgentRun.cost_usd),
            func.sum(
                func.coalesce(AgentRun.input_tokens, 0) + func.coalesce(AgentRun.output_tokens, 0)
            ),
        )
        .join(Document, AgentRun.document_id == Document.id)
        .filter(Document.org_id == org, AgentRun.started_at >= since)
        .group_by(AgentRun.agent)
        .all()
    )
    failures = dict(
        db.query(AgentRun.agent, func.count(AgentRun.id))
        .join(Document, AgentRun.document_id == Document.id)
        .filter(
            Document.org_id == org,
            AgentRun.started_at >= since,
            AgentRun.status == "failed",
        )
        .group_by(AgentRun.agent)
        .all()
    )
    agents = [
        {
            "agent": a,
            "runs": int(n),
            "avg_ms": round(float(ms or 0), 1),
            "cost_usd": round(float(cost or 0), 4),
            "tokens": int(tok or 0),
            "failures": int(failures.get(a, 0)),
        }
        for a, n, ms, cost, tok in agent_rows
    ]
    agents.sort(key=lambda x: -x["avg_ms"])

    total_cost = float(
        db.query(func.sum(AgentRun.cost_usd))
        .join(Document, AgentRun.document_id == Document.id)
        .filter(Document.org_id == org, AgentRun.started_at >= since)
        .scalar()
        or 0
    )
    cost = {
        "llm_usd_window": round(total_cost, 4),
        "usd_per_page": round(total_cost / n_pages, 5) if n_pages else 0.0,
        "usd_per_document": round(total_cost / n_docs, 4) if n_docs else 0.0,
    }

    return MetricsOut(
        documents=docs, pages=pages, agents=agents, cost=cost, queue_depth=queue().depth()
    )
