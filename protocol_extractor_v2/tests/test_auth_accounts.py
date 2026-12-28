import re

import pytest

from auth_db import make_db
from pip_api.db.models import Role, User


def _acc():
    from narrator_auth import accounts
    return accounts


def test_create_and_authenticate_normalizes_username():
    a = _acc(); db = make_db()
    a.create_account(db, full_name="Priya Sharma", username=" Priya.Sharma ", password="correct-horse-1")
    u = a.authenticate(db, "PRIYA.sharma", "correct-horse-1")
    assert u is not None and u.full_name == "Priya Sharma"
    assert a.authenticate(db, "priya.sharma", "wrong-password") is None


def test_duplicate_username_case_insensitive_refused():
    a = _acc(); db = make_db()
    a.create_account(db, full_name="P", username="priya.sharma", password="correct-horse-1")
    with pytest.raises(ValueError):
        a.create_account(db, full_name="P2", username="Priya.Sharma", password="correct-horse-2")


def test_password_min_length():
    a = _acc(); db = make_db()
    with pytest.raises(ValueError):
        a.create_account(db, full_name="X", username="xuser", password="123456789")


def test_temp_password_format():
    assert re.fullmatch(r"[a-z]+-[a-z]+-\d{4}", _acc().generate_temp_password())


def test_bootstrap_admin_cannot_authenticate():
    a = _acc(); db = make_db()
    from pip_api.core.security import hash_password
    from pip_api.db.models import Organization
    org = db.query(Organization).one()
    db.add(User(org_id=org.id, email="admin@pip.local", password_hash=hash_password("ChangeMe!123"),
                role=Role.OWNER)); db.commit()
    assert a.authenticate(db, "admin@pip.local", "ChangeMe!123") is None


def test_inactive_cannot_authenticate():
    a = _acc(); db = make_db()
    adm = a.create_account(db, full_name="A", username="boss", password="correct-horse-1", role=Role.ADMIN)
    acc = a.create_account(db, full_name="U", username="user1", password="correct-horse-1")
    a.set_active(db, acc.user_id, False, actor_id=adm.user_id)
    assert a.authenticate(db, "user1", "correct-horse-1") is None


def test_last_admin_protection():
    a = _acc(); db = make_db()
    one = a.create_account(db, full_name="A", username="admin1", password="correct-horse-1", role=Role.ADMIN)
    with pytest.raises(a.LastAdminError):
        a.set_role(db, one.user_id, Role.OPERATOR, actor_id=one.user_id)
    with pytest.raises(a.LastAdminError):
        a.set_active(db, one.user_id, False, actor_id=one.user_id)
    two = a.create_account(db, full_name="B", username="admin2", password="correct-horse-1", role=Role.ADMIN)
    a.set_active(db, two.user_id, False, actor_id=one.user_id)
    assert a.active_admin_count(db) == 1
    with pytest.raises(a.LastAdminError):
        a.set_active(db, one.user_id, False, actor_id=one.user_id)


def test_reset_password_sets_must_change_and_returns_temp():
    a = _acc(); db = make_db()
    adm = a.create_account(db, full_name="A", username="boss", password="correct-horse-1", role=Role.ADMIN)
    u = a.create_account(db, full_name="U", username="user1", password="correct-horse-1", must_change=False)
    temp = a.reset_password(db, u.user_id, actor_id=adm.user_id)
    assert re.fullmatch(r"[a-z]+-[a-z]+-\d{4}", temp)
    assert a.authenticate(db, "user1", temp) is not None
    assert a.authenticate(db, "user1", "correct-horse-1") is None
    row = [r for r in a.list_accounts(db) if r["username"] == "user1"][0]
    assert row["status"] == "password_due"


def test_limiter_blocks_after_5_and_resets():
    from narrator_auth.limiter import LoginLimiter
    lim = LoginLimiter(max_failures=5, window_s=900)
    keys = ["user:x", "ip:1.2.3.4"]
    for _ in range(5):
        assert lim.blocked(keys) == 0
        lim.failed(keys)
    assert lim.blocked(keys) > 0
    lim.reset(keys)
    assert lim.blocked(keys) == 0


def test_google_domain_setting_roundtrip():
    a = _acc(); db = make_db()
    adm = a.create_account(db, full_name="A", username="boss", password="correct-horse-1", role=Role.ADMIN)
    assert a.get_google_domain(db) == ""
    a.set_google_domain(db, " Zuality.com ", actor_id=adm.user_id)
    assert a.get_google_domain(db) == "zuality.com"
    a.set_google_domain(db, "", actor_id=adm.user_id)
    assert a.get_google_domain(db) == ""


def _admin_and_user():
    a = _acc(); db = make_db()
    adm = a.create_account(db, full_name="Admin", username="boss", password="correct-horse-1", role=Role.ADMIN)
    usr = a.create_account(db, full_name="Priya", username="priya", password="correct-horse-1",
                           created_by=adm.user_id)
    return a, db, adm, usr


def test_only_admins_can_add_or_manage_users():
    a, db, adm, usr = _admin_and_user()
    with pytest.raises(PermissionError):
        a.create_account(db, full_name="X", username="xuser", password="correct-horse-1", created_by=usr.user_id)
    with pytest.raises(PermissionError):
        a.reset_password(db, adm.user_id, actor_id=usr.user_id)
    with pytest.raises(PermissionError):
        a.set_role(db, usr.user_id, Role.ADMIN, actor_id=usr.user_id)
    with pytest.raises(PermissionError):
        a.delete_account(db, adm.user_id, actor_id=usr.user_id)


def test_delete_account_removes_sign_in_and_frees_username():
    from narrator_auth import sessions
    a, db, adm, usr = _admin_and_user()
    tok = sessions.create_session(db, usr.user_id, remember=False, ip=None, user_agent=None)
    a.delete_account(db, usr.user_id, actor_id=adm.user_id)
    assert sessions.resolve(db, tok) is None
    assert a.authenticate(db, "priya", "correct-horse-1") is None
    assert [r["username"] for r in a.list_accounts(db)] == ["boss"]
    a.create_account(db, full_name="New Priya", username="priya", password="correct-horse-2",
                     created_by=adm.user_id)                       # username can be reused


def test_cannot_delete_yourself_or_last_admin():
    a, db, adm, usr = _admin_and_user()
    with pytest.raises(ValueError):
        a.delete_account(db, adm.user_id, actor_id=adm.user_id)
    other = a.create_account(db, full_name="Other", username="other", password="correct-horse-1",
                             role=Role.ADMIN, created_by=adm.user_id)
    a.set_active(db, adm.user_id, False, actor_id=other.user_id)
    with pytest.raises(a.LastAdminError):
        a.delete_account(db, other.user_id, actor_id=None)          # local recovery tool, last active admin


def test_deleted_users_documents_stay_visible_to_admins():
    import uuid
    from narrator_auth import ownership, sessions
    from pip_api.db.models import DocStatus, Document, Organization
    a, db, adm, usr = _admin_and_user()
    org = db.query(Organization).one()
    d = Document(id=uuid.uuid4(), org_id=org.id, filename="p.pdf", file_hash="h", file_size=1,
                 storage_key="k", status=DocStatus.COMPLETE, uploaded_by=usr.user_id)
    db.add(d); db.commit()
    ownership.add_owner(db, d.id, usr.user_id, "upload")
    a.delete_account(db, usr.user_id, actor_id=adm.user_id)
    admin_su = sessions.resolve(db, sessions.create_session(db, adm.user_id, remember=False, ip=None,
                                                            user_agent=None))
    assert ownership.can_open(db, d.id, admin_su)
    assert ownership.backfill_bootstrap_documents(db) == 1         # orphaned file handed to admins
