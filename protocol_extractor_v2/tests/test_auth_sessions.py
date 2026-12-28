from datetime import datetime, timedelta, timezone

from auth_db import make_db
from pip_api.db.models import Role


def _setup():
    from narrator_auth import accounts
    db = make_db()
    adm = accounts.create_account(db, full_name="Admin User", username="boss", password="correct-horse-1",
                                  role=Role.ADMIN, must_change=False)
    usr = accounts.create_account(db, full_name="Priya Sharma", username="priya", password="correct-horse-1")
    return db, adm, usr


def test_create_resolve_roundtrip():
    from narrator_auth import sessions
    db, adm, usr = _setup()
    tok = sessions.create_session(db, usr.user_id, remember=False, ip="1.2.3.4", user_agent="ua")
    su = sessions.resolve(db, tok)
    assert su.username == "priya" and su.display_name == "Priya Sharma"
    assert su.is_admin is False and su.must_change_password is True
    assert sessions.resolve(db, tok + "x") is None and sessions.resolve(db, None) is None


def test_token_not_stored_in_plain():
    from narrator_auth import sessions
    from narrator_auth.models import AppSession
    db, adm, usr = _setup()
    tok = sessions.create_session(db, adm.user_id, remember=False, ip=None, user_agent=None)
    row = db.query(AppSession).one()
    assert row.token_hash != tok and len(row.token_hash) == 64


def test_expired_session_rejected():
    from narrator_auth import sessions
    db, adm, usr = _setup()
    tok = sessions.create_session(db, adm.user_id, remember=False, ip=None, user_agent=None)
    later = datetime.now(timezone.utc) + timedelta(hours=sessions.SESSION_HOURS, seconds=1)
    assert sessions.resolve(db, tok, now=later) is None


def test_remember_slides_expiry():
    from narrator_auth import sessions
    db, adm, usr = _setup()
    tok = sessions.create_session(db, adm.user_id, remember=True, ip=None, user_agent=None)
    t1 = datetime.now(timezone.utc) + timedelta(days=sessions.REMEMBER_DAYS - 1)
    assert sessions.resolve(db, tok, now=t1) is not None          # still valid, slides forward
    t2 = t1 + timedelta(days=sessions.REMEMBER_DAYS - 1)
    assert sessions.resolve(db, tok, now=t2) is not None          # valid only because it slid


def test_revoke_and_revoke_all():
    from narrator_auth import sessions
    db, adm, usr = _setup()
    a = sessions.create_session(db, usr.user_id, remember=False, ip=None, user_agent=None)
    b = sessions.create_session(db, usr.user_id, remember=True, ip=None, user_agent=None)
    sessions.revoke(db, a)
    assert sessions.resolve(db, a) is None and sessions.resolve(db, b) is not None
    assert sessions.revoke_all(db, usr.user_id) == 1
    assert sessions.resolve(db, b) is None


def test_deactivated_user_session_rejected():
    from narrator_auth import accounts, sessions
    db, adm, usr = _setup()
    tok = sessions.create_session(db, usr.user_id, remember=False, ip=None, user_agent=None)
    accounts.set_active(db, usr.user_id, False, actor_id=adm.user_id)
    assert sessions.resolve(db, tok) is None


def test_revoke_does_not_touch_build_jobs():
    import csr_ui_jobs
    from narrator_auth import sessions
    db, adm, usr = _setup()
    jobs_id, n = id(csr_ui_jobs._JOBS), len(csr_ui_jobs._JOBS)
    pool_id = id(csr_ui_jobs._POOL)
    sessions.create_session(db, usr.user_id, remember=False, ip=None, user_agent=None)
    sessions.revoke_all(db, usr.user_id)
    assert id(csr_ui_jobs._JOBS) == jobs_id and len(csr_ui_jobs._JOBS) == n and id(csr_ui_jobs._POOL) == pool_id
