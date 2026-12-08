"""Role-based access control.

Roles are totally ordered, so a permission check is a rank comparison rather
than a set intersection. Permissions are declared once, here, and enforced as a
FastAPI dependency -- routes never hand-roll `if role == ...`, which is how
authorisation bugs get in.
"""
from __future__ import annotations

from enum import Enum

from fastapi import Depends, HTTPException, status

from ..db.models import Role

# Higher rank subsumes every permission of the ranks below it.
_RANK: dict[Role, int] = {
    Role.VIEWER: 10,
    Role.ANNOTATOR: 20,
    Role.OPERATOR: 30,
    Role.ADMIN: 40,
    Role.OWNER: 50,
}


class Permission(str, Enum):
    DOC_READ = "doc:read"
    DOC_WRITE = "doc:write"          # upload, re-extract, delete
    REVIEW_SUBMIT = "review:submit"  # human-in-the-loop corrections
    EXPORT_READ = "export:read"
    ADMIN_USERS = "admin:users"
    ADMIN_KEYS = "admin:keys"
    ADMIN_AUDIT = "admin:audit"
    ADMIN_METRICS = "admin:metrics"
    ORG_DELETE = "org:delete"


# Minimum role that holds each permission.
_REQUIRES: dict[Permission, Role] = {
    Permission.DOC_READ: Role.VIEWER,
    Permission.EXPORT_READ: Role.VIEWER,
    Permission.REVIEW_SUBMIT: Role.ANNOTATOR,
    Permission.DOC_WRITE: Role.OPERATOR,
    Permission.ADMIN_USERS: Role.ADMIN,
    Permission.ADMIN_KEYS: Role.ADMIN,
    Permission.ADMIN_AUDIT: Role.ADMIN,
    Permission.ADMIN_METRICS: Role.ADMIN,
    Permission.ORG_DELETE: Role.OWNER,
}


def has_permission(role: Role, perm: Permission) -> bool:
    return _RANK[role] >= _RANK[_REQUIRES[perm]]


def permissions_for(role: Role) -> list[str]:
    return [p.value for p in Permission if has_permission(role, p)]


def require(perm: Permission):
    """Route dependency: `_=Depends(require(Permission.DOC_WRITE))`.

    Imported lazily to avoid a circular import (api.deps imports rbac).
    """

    from ..api.deps import Principal, get_principal

    def _guard(principal: "Principal" = Depends(get_principal)) -> "Principal":
        if not has_permission(principal.role, perm):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{principal.role.value}' lacks permission '{perm.value}'",
            )
        return principal

    return _guard
