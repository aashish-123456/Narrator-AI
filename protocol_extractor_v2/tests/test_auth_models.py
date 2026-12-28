import uuid

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from auth_db import make_db


def test_tables_created_and_unique():
    db = make_db()
    names = set(inspect(db.get_bind()).get_table_names())
    assert {"app_accounts", "app_sessions", "document_owners"} <= names
    from narrator_auth.models import DocumentOwner
    d, u = uuid.uuid4(), uuid.uuid4()
    db.add(DocumentOwner(document_id=d, user_id=u, via="upload"))
    db.commit()
    db.add(DocumentOwner(document_id=d, user_id=u, via="reuse"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_models_survive_module_reload():
    """Streamlit's file watcher re-imports changed modules; table definitions must not crash."""
    import importlib
    import sys
    import narrator_auth.models as m1
    first = m1.AppAccount
    sys.modules.pop("narrator_auth.models", None)
    m2 = importlib.import_module("narrator_auth.models")
    assert m2.AppAccount is first and m2.DocumentOwner.__tablename__ == "document_owners"
