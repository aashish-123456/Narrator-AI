"""Engine, session factory, and cross-dialect column types.

The same ORM models run on SQLite (local) and Postgres (production). Dialect
differences are isolated here:
  * JSON  -> JSONB on Postgres
  * UUID  -> native uuid on Postgres, CHAR(32) on SQLite
  * VECTOR-> pgvector on Postgres, JSON array on SQLite
Enums are stored as VARCHAR + CHECK (native_enum=False) so adding a variant is a
data migration, not a type migration.
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import JSON, create_engine, event
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.types import TypeDecorator

from ..config import get_settings

settings = get_settings()

# JSONB on Postgres, plain JSON on SQLite.
JSONColumn = JSON().with_variant(JSONB(), "postgresql")


class Vector(TypeDecorator):
    """Embedding column. Native pgvector on Postgres; JSON array on SQLite.

    Keeps the ORM identical across dialects so semantic search code does not
    branch. On SQLite, similarity is computed in Python (fine at dev scale);
    on Postgres it is an HNSW index scan.
    """

    impl = JSON
    cache_ok = True

    def __init__(self, dim: int = 1536, *args, **kw):
        self.dim = dim
        super().__init__(*args, **kw)

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            try:
                from pgvector.sqlalchemy import Vector as PGVector

                return dialect.type_descriptor(PGVector(self.dim))
            except ImportError:  # pgvector not installed -> degrade to JSONB
                return dialect.type_descriptor(JSONB())
        return dialect.type_descriptor(JSON())


class Base(DeclarativeBase):
    type_annotation_map = {dict: JSONColumn, list: JSONColumn}


def _make_engine():
    url = settings.database_url
    if url.startswith("sqlite"):
        eng = create_engine(
            url,
            connect_args={"check_same_thread": False, "timeout": 30},
            pool_pre_ping=True,
        )

        @event.listens_for(eng, "connect")
        def _sqlite_pragmas(dbapi_conn, _rec):  # pragma: no cover - driver hook
            cur = dbapi_conn.cursor()
            # WAL lets the extraction workers write while the API reads.
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.close()

        return eng
    return create_engine(url, pool_pre_ping=True, pool_size=10, max_overflow=20)


engine = _make_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@contextmanager
def session_scope() -> Iterator[Session]:
    """Transactional scope for background workers (agents run outside requests)."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def protect_audit_log(eng=None) -> None:
    """Make audit_log append-only (security review M9): the database itself refuses UPDATE and
    DELETE on audit entries, so the trail cannot be edited by the app or a script using its
    connection. SQLite triggers here; on Postgres revoke UPDATE/DELETE from the app role instead."""
    eng = eng or engine
    if eng.dialect.name != "sqlite":
        return
    from sqlalchemy import text
    with eng.begin() as conn:
        for op in ("UPDATE", "DELETE"):
            conn.execute(text(
                f"CREATE TRIGGER IF NOT EXISTS audit_log_no_{op.lower()} BEFORE {op} ON audit_log "
                "BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END"))


def init_db() -> None:
    from . import models  # noqa: F401  (register mappers)

    if settings.is_postgres:
        with engine.begin() as conn:
            from sqlalchemy import text

            conn.execute(text('CREATE EXTENSION IF NOT EXISTS "uuid-ossp"'))
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.create_all(engine)
    protect_audit_log()
