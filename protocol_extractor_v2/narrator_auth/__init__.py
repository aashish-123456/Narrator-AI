"""Narrator AI sign-in: accounts, sessions, document ownership, login pages (design 2026-12-28).

Importing the package registers its tables on pip_api's SQLAlchemy Base, so
``pip_api.db.base.init_db()`` (create_all) creates them alongside the existing tables.
"""
from . import models  # noqa: F401
