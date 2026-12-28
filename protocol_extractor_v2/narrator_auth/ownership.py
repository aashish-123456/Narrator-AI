"""Who may see which document. One company space; administrators see everything, other users see
the documents they own. Re-uploading an already-extracted file adds an owner (shared extraction)."""
from __future__ import annotations

from sqlalchemy.exc import IntegrityError

from pip_api.core import audit
from pip_api.db.models import Document, Organization, User

from . import accounts
from .models import AppAccount, DocumentOwner

_VIA_ORDER = {"upload": 0, "reuse": 1, "admin": 2}


def add_owner(db, document_id, user_id, via: str) -> bool:
    if db.query(DocumentOwner).filter(DocumentOwner.document_id == document_id,
                                      DocumentOwner.user_id == user_id).first():
        return False
    db.add(DocumentOwner(document_id=document_id, user_id=user_id, via=via))
    try:
        db.commit()
    except IntegrityError:          # a concurrent rerun added it first
        db.rollback()
        return False
    return True


def visible_document_ids(db, user) -> set | None:
    """None = everything (administrators); otherwise the ids this user owns."""
    if user is None or user.is_admin:
        return None
    return {r[0] for r in db.query(DocumentOwner.document_id).filter(DocumentOwner.user_id == user.user_id)}


def owned_file_hashes(db, user) -> set | None:
    """SHA-256 of every file this user owns (any extraction state); None = everything (admins)."""
    if user is None or user.is_admin:
        return None
    return {r[0] for r in db.query(Document.file_hash).join(DocumentOwner, DocumentOwner.document_id == Document.id)
            .filter(DocumentOwner.user_id == user.user_id)}


def can_open(db, document_id, user) -> bool:
    if user is None or user.is_admin:
        return True
    return db.query(DocumentOwner).filter(DocumentOwner.document_id == document_id,
                                          DocumentOwner.user_id == user.user_id).first() is not None


def backfill_bootstrap_documents(db) -> int:
    """Documents with no owner yet (uploaded before sign-in existed) become visible to every active
    administrator, who can hand them on with change_owner."""
    owned = {r[0] for r in db.query(DocumentOwner.document_id).distinct()}
    orphans = [d.id for d in db.query(Document.id) if d.id not in owned]
    if not orphans:
        return 0
    admins = [u.id for u in db.query(User).join(AppAccount, AppAccount.user_id == User.id)
              .filter(User.is_active.is_(True)) if accounts.is_admin(u)]
    if not admins:
        return 0
    for doc_id in orphans:
        for uid in admins:
            db.add(DocumentOwner(document_id=doc_id, user_id=uid, via="admin"))
    db.commit()
    return len(orphans)


def owners_by_document(db, ids) -> dict:
    ids = list(ids)
    out: dict = {i: [] for i in ids}
    if not ids:
        return out
    rows = (db.query(DocumentOwner, AppAccount.username)
            .join(AppAccount, AppAccount.user_id == DocumentOwner.user_id)
            .filter(DocumentOwner.document_id.in_(ids)).all())
    rows.sort(key=lambda r: (_VIA_ORDER.get(r[0].via, 9), r[0].added_at))
    for own, uname in rows:
        out[own.document_id].append(uname)
    return out


def change_owner(db, document_id, new_user_id, *, actor_id) -> None:
    for row in db.query(DocumentOwner).filter(DocumentOwner.document_id == document_id,
                                              DocumentOwner.via == "upload").all():
        db.delete(row)
    existing = db.query(DocumentOwner).filter(DocumentOwner.document_id == document_id,
                                              DocumentOwner.user_id == new_user_id).one_or_none()
    if existing is not None:
        existing.via = "upload"
    else:
        db.add(DocumentOwner(document_id=document_id, user_id=new_user_id, via="upload"))
    org = db.query(Organization).filter(Organization.slug == "default").one()
    audit.record(db, org_id=org.id, action="document.change_owner", target_table="documents",
                 target_id=document_id, actor_id=actor_id, actor_label="narrator-ui",
                 after={"owner": str(new_user_id)})
    db.commit()
