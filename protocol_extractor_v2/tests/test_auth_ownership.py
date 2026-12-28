import uuid

from auth_db import make_db
from pip_api.db.models import DocStatus, Document, Organization, Role, User


def _setup():
    from narrator_auth import accounts, sessions
    db = make_db()
    org = db.query(Organization).one()
    boot = User(org_id=org.id, email="admin@pip.local", password_hash="x", role=Role.OWNER)
    db.add(boot); db.commit()
    adm = accounts.create_account(db, full_name="Admin", username="boss", password="correct-horse-1",
                                  role=Role.ADMIN, must_change=False)
    a = accounts.create_account(db, full_name="Alice", username="alice", password="correct-horse-1")
    b = accounts.create_account(db, full_name="Bob", username="bob", password="correct-horse-1")

    def su(acc):
        return sessions.resolve(db, sessions.create_session(db, acc.user_id, remember=False, ip=None,
                                                            user_agent=None))
    return db, org, boot, su(adm), su(a), su(b)


def _doc(db, org, uploader_id, name):
    d = Document(id=uuid.uuid4(), org_id=org.id, filename=name, file_hash=uuid.uuid4().hex, file_size=1,
                 storage_key="k", status=DocStatus.COMPLETE, uploaded_by=uploader_id)
    db.add(d); db.commit()
    return d


def test_reuse_adds_single_owner():
    from narrator_auth import ownership
    from narrator_auth.models import DocumentOwner
    db, org, boot, adm, alice, bob = _setup()
    d = _doc(db, org, alice.user_id, "protocol.pdf")
    assert ownership.add_owner(db, d.id, alice.user_id, "upload") is True
    assert ownership.add_owner(db, d.id, bob.user_id, "reuse") is True
    assert ownership.add_owner(db, d.id, bob.user_id, "reuse") is False
    assert db.query(DocumentOwner).filter(DocumentOwner.document_id == d.id).count() == 2


def test_admin_sees_all_user_sees_own():
    from narrator_auth import ownership
    db, org, boot, adm, alice, bob = _setup()
    da = _doc(db, org, alice.user_id, "a.pdf"); ownership.add_owner(db, da.id, alice.user_id, "upload")
    dbb = _doc(db, org, bob.user_id, "b.pdf"); ownership.add_owner(db, dbb.id, bob.user_id, "upload")
    assert ownership.visible_document_ids(db, adm) is None
    assert ownership.visible_document_ids(db, alice) == {da.id}
    assert ownership.visible_document_ids(db, bob) == {dbb.id}


def test_can_open_refuses_foreign_document():
    from narrator_auth import ownership
    db, org, boot, adm, alice, bob = _setup()
    da = _doc(db, org, alice.user_id, "a.pdf"); ownership.add_owner(db, da.id, alice.user_id, "upload")
    assert ownership.can_open(db, da.id, alice) and ownership.can_open(db, da.id, adm)
    assert not ownership.can_open(db, da.id, bob)
    assert ownership.can_open(db, da.id, None)          # no signed-in context = local tool use


def test_backfill_bootstrap_documents_gives_admins_access():
    from narrator_auth import ownership
    db, org, boot, adm, alice, bob = _setup()
    old = _doc(db, org, boot.id, "old.pdf")
    assert ownership.backfill_bootstrap_documents(db) == 1
    assert ownership.backfill_bootstrap_documents(db) == 0
    assert ownership.owners_by_document(db, [old.id])[old.id] == ["boss"]
    assert not ownership.can_open(db, old.id, alice)


def test_change_owner_moves_upload_row():
    from narrator_auth import ownership
    db, org, boot, adm, alice, bob = _setup()
    old = _doc(db, org, boot.id, "old.pdf"); ownership.backfill_bootstrap_documents(db)
    ownership.change_owner(db, old.id, alice.user_id, actor_id=adm.user_id)
    assert ownership.owners_by_document(db, [old.id])[old.id][0] == "alice"
    assert ownership.can_open(db, old.id, alice) and ownership.can_open(db, old.id, adm)
