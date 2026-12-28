import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DatabaseError


def test_audit_log_is_append_only():
    from pip_api.db.base import Base, protect_audit_log
    import pip_api.db.models  # noqa: F401
    eng = create_engine("sqlite://")
    Base.metadata.create_all(eng)
    protect_audit_log(eng)
    protect_audit_log(eng)                      # idempotent (runs on every start)
    oid = uuid.uuid4().hex
    with eng.begin() as c:
        c.execute(text("INSERT INTO organizations (id,name,slug,settings,monthly_page_quota,created_at) "
                       "VALUES (:i,'o','o','{}',1,CURRENT_TIMESTAMP)"), {"i": oid})
        c.execute(text("INSERT INTO audit_log (id,org_id,actor_label,action,target_table,before_state,after_state,created_at) "
                       "VALUES (:a,:o,'x','t','t','{}','{}',CURRENT_TIMESTAMP)"), {"a": uuid.uuid4().hex, "o": oid})
    with pytest.raises(DatabaseError, match="append-only"):
        with eng.begin() as c:
            c.execute(text("UPDATE audit_log SET action='tampered'"))
    with pytest.raises(DatabaseError, match="append-only"):
        with eng.begin() as c:
            c.execute(text("DELETE FROM audit_log"))
    with eng.begin() as c:
        assert c.execute(text("SELECT action FROM audit_log")).scalar() == "t"
