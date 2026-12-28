import uuid

from auth_db import make_db
from pip_api.db.models import DocStatus, Document, Organization, Role


def test_extraction_jobs_list_only_shows_own_files_to_users():
    from narrator_auth import accounts, library_view, ownership, sessions
    db = make_db()
    org = db.query(Organization).one()
    adm = accounts.create_account(db, full_name="A", username="boss", password="correct-horse-1", role=Role.ADMIN)
    usr = accounts.create_account(db, full_name="U", username="priya", password="correct-horse-1",
                                  created_by=adm.user_id)
    d = Document(id=uuid.uuid4(), org_id=org.id, filename="mine.pdf", file_hash="h-mine", file_size=1,
                 storage_key="k", status=DocStatus.PROCESSING, uploaded_by=usr.user_id)
    db.add(d); db.commit()
    ownership.add_owner(db, d.id, usr.user_id, "upload")
    su = lambda acc: sessions.resolve(db, sessions.create_session(db, acc.user_id, remember=False,  # noqa: E731
                                                                   ip=None, user_agent=None))
    jobs = [{"source_sha256": "h-mine", "filename": "mine.pdf"}, {"source_sha256": "h-other", "filename": "secret.pdf"}]
    mine = library_view.visible_jobs(jobs, ownership.owned_file_hashes(db, su(usr)))
    assert [j["filename"] for j in mine] == ["mine.pdf"]
    assert len(library_view.visible_jobs(jobs, ownership.owned_file_hashes(db, su(adm)))) == 2


def test_hosted_errors_are_generic_local_errors_detailed(monkeypatch, capsys):
    import app_security
    e = ValueError("C:\\secret\\path.pdf broken")
    monkeypatch.setenv("ENVIRONMENT", "local")
    assert "C:\\secret\\path.pdf" in app_security.user_error("Extraction failed", e)
    monkeypatch.setenv("ENVIRONMENT", "staging")
    msg = app_security.user_error("Extraction failed", e)
    assert msg == "Extraction failed. The details were written to the server log."
    assert "path.pdf broken" in capsys.readouterr().out
