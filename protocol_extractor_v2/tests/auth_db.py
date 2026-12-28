"""Test helper: a fresh in-memory database with the pip_api tables + narrator_auth tables."""
from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool


def make_db():
    from pip_api.db.base import Base
    from pip_api.db.models import Organization
    import narrator_auth.models  # noqa: F401  (registers the auth tables on Base)

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)()
    db.add(Organization(name="Default Organization", slug="default"))
    db.commit()
    return db
