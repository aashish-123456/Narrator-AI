"""New tables only -- the project has no migrations, so existing tables are never altered."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from pip_api.db.base import Base
from pip_api.db.models import PK, _now


# Streamlit's file watcher can re-import this module; SQLAlchemy refuses to define a table twice.
# Re-use the classes registered on the first import instead of redefining them.
_NAMES = ("AppAccount", "AppSession", "DocumentOwner")
_REG = {m.class_.__name__: m.class_ for m in Base.registry.mappers
        if m.class_.__name__ in _NAMES and m.class_.__module__ == __name__}

if len(_REG) == len(_NAMES):
    AppAccount, AppSession, DocumentOwner = (_REG[n] for n in _NAMES)
else:
    class AppAccount(Base):
        """A login-capable person. Users without a row here (e.g. the bootstrap admin) cannot sign in."""
        __tablename__ = "app_accounts"

        id: Mapped[uuid.UUID] = PK()
        user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"),
                                                   unique=True)
        username: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
        google_email: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True)
        must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
        created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
        created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
        disabled_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)


    class AppSession(Base):
        """A signed-in browser. Only the SHA-256 of the cookie token is stored."""
        __tablename__ = "app_sessions"

        id: Mapped[uuid.UUID] = PK()
        token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
        user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
        created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
        last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
        expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
        remember: Mapped[bool] = mapped_column(Boolean, default=False)
        ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
        user_agent: Mapped[str | None] = mapped_column(String(300), nullable=True)
        revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


    class DocumentOwner(Base):
        """Who may see a document. One extraction can belong to several people (shared extraction)."""
        __tablename__ = "document_owners"
        __table_args__ = (UniqueConstraint("document_id", "user_id", name="uq_document_owner"),)

        id: Mapped[uuid.UUID] = PK()
        document_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True),
                                                       ForeignKey("documents.id", ondelete="CASCADE"), index=True)
        user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"),
                                                   index=True)
        added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
        via: Mapped[str] = mapped_column(String(10), default="upload")   # upload | reuse | admin
