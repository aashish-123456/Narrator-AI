import time
from contextlib import contextmanager

import pytest
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from auth_db import make_db
from pip_api.db.models import Role

CID = "client-123.apps.googleusercontent.com"


def _claims(email="Priya@Company.com", verified=True, nonce="n1", aud=CID, iss="https://accounts.google.com"):
    return {"iss": iss, "aud": aud, "nonce": nonce, "email": email, "email_verified": verified,
            "exp": int(time.time()) + 600, "sub": "1234"}


def test_verify_identity_ok_lowercases():
    from narrator_auth import google
    assert google.verify_identity(_claims(), client_id=CID, nonce="n1") == "priya@company.com"


def test_verify_identity_rejects_unverified_email():
    from narrator_auth import google
    with pytest.raises(ValueError):
        google.verify_identity(_claims(verified=False), client_id=CID, nonce="n1")


@pytest.mark.parametrize("kw", [{"aud": "other"}, {"iss": "https://evil.example"}, {"nonce": "zz"}])
def test_verify_identity_rejects_wrong_audience_issuer_nonce(kw):
    from narrator_auth import google
    with pytest.raises(ValueError):
        google.verify_identity(_claims(**kw), client_id=CID, nonce="n1")


@pytest.fixture()
def gapp(monkeypatch):
    from narrator_auth import accounts, google, web
    monkeypatch.setenv("GOOGLE_CLIENT_ID", CID)
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "secret")
    db = make_db()
    admin = accounts.create_account(db, full_name="Admin", username="boss", password="correct-horse-1",
                                    role=Role.ADMIN, must_change=False)

    @contextmanager
    def factory():
        yield db

    async def home(request):
        return PlainTextResponse("APP")

    app = Starlette(routes=web.auth_routes(db_factory=factory) + [Route("/", home)],
                    middleware=[Middleware(web.AuthGate, db_factory=factory)])
    state = {"claims": _claims()}

    async def fake_exchange(request, code, verifier, redirect_uri):
        return state["claims"]
    monkeypatch.setattr(google, "_exchange", fake_exchange)
    c = TestClient(app, follow_redirects=False)
    c.cookies.set(google.OAUTH_COOKIE, google._sign({"state": "s1", "nonce": "n1", "verifier": "v"}))
    return db, accounts, admin, c, state


def test_callback_invite_only_unknown_email_message(gapp):
    db, accounts, admin, c, state = gapp
    r = c.get("/auth/google/callback?state=s1&code=abc")
    assert r.status_code == 303
    page = c.get(r.headers["location"]).text
    assert "This Google account hasn't been added to Narrator AI. Ask your administrator." in page


def test_callback_invited_email_signs_in(gapp):
    db, accounts, admin, c, state = gapp
    accounts.create_account(db, full_name="Priya", username="priya", password="correct-horse-1",
                            google_email="priya@company.com", must_change=False)
    r = c.get("/auth/google/callback?state=s1&code=abc")
    assert r.status_code == 303 and r.headers["location"] == "/"
    assert c.get("/").text == "APP"


def test_callback_domain_mode_creates_user_role(gapp):
    db, accounts, admin, c, state = gapp
    accounts.set_google_domain(db, "company.com", actor_id=admin.user_id)
    r = c.get("/auth/google/callback?state=s1&code=abc")
    assert r.headers["location"] == "/"
    row = [a for a in accounts.list_accounts(db) if a["google_email"] == "priya@company.com"][0]
    assert row["role"] == "operator" and row["username"] == "priya"


def test_google_invitee_with_must_change_is_not_stuck(gapp):
    """Review #3: an invited Google user never had a temporary password -> no forced change."""
    db, accounts, admin, c, state = gapp
    accounts.create_account(db, full_name="Priya", username="priya", password="correct-horse-1",
                            google_email="priya@company.com", must_change=True)
    r = c.get("/auth/google/callback?state=s1&code=abc")
    assert r.headers["location"] == "/"
    assert c.get("/").text == "APP"
