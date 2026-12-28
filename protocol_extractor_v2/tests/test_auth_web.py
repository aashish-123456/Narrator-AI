import re
from contextlib import contextmanager

import pytest
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.responses import PlainTextResponse
from starlette.routing import Route, WebSocketRoute
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from auth_db import make_db
from pip_api.db.models import Role


@pytest.fixture()
def env(monkeypatch):
    from narrator_auth import accounts, limiter, web
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_SECRET", raising=False)
    limiter.LIMITER.reset(list(limiter.LIMITER._hits))
    limiter.IP_LIMITER.reset(list(limiter.IP_LIMITER._hits))
    db = make_db()

    @contextmanager
    def factory():
        yield db

    async def home(request):
        return PlainTextResponse("APP")

    async def stream(ws):
        await ws.accept()
        await ws.send_text("hello")
        await ws.close()

    routes = web.auth_routes(db_factory=factory) + [Route("/", home), WebSocketRoute("/_stcore/stream", stream)]
    app = Starlette(routes=routes, middleware=[Middleware(web.AuthGate, db_factory=factory)])
    return db, accounts, web, app


def _client(app, **kw):
    return TestClient(app, follow_redirects=False, **kw)


def _csrf(c, path="/login"):
    r = c.get(path)
    return re.search(r'name="csrf" value="([^"]+)"', r.text).group(1)


def _user(db, accounts, must_change=False, role=Role.OPERATOR, name="priya"):
    return accounts.create_account(db, full_name="Priya Sharma", username=name, password="correct-horse-1",
                                   role=role, must_change=must_change)


def test_unauthenticated_page_redirects_to_login(env):
    db, accounts, web, app = env
    _user(db, accounts, role=Role.ADMIN)
    r = _client(app).get("/")
    assert r.status_code == 302 and r.headers["location"] == "/login"


def test_login_sets_httponly_cookie_and_redirects(env):
    db, accounts, web, app = env
    _user(db, accounts, role=Role.ADMIN)
    c = _client(app)
    r = c.post("/login", data={"csrf": _csrf(c), "username": "Priya", "password": "correct-horse-1"})
    assert r.status_code == 303 and r.headers["location"] == "/"
    sc = [h for h in r.headers.get_list("set-cookie") if h.startswith("narrator_session=")][0]
    assert "HttpOnly" in sc and "SameSite=lax" in sc.replace("Lax", "lax") and "Path=/" in sc
    assert "Secure" not in sc
    assert c.get("/").text == "APP"


def test_secure_flag_behind_https_proxy(env):
    db, accounts, web, app = env
    _user(db, accounts, role=Role.ADMIN)
    c = _client(app)
    tok = _csrf(c)          # form fetched first; the TLS-terminating proxy then forwards the post
    r = c.post("/login", data={"csrf": tok, "username": "priya", "password": "correct-horse-1"},
               headers={"X-Forwarded-Proto": "https"})
    sc = [h for h in r.headers.get_list("set-cookie") if h.startswith("narrator_session=")][0]
    assert "Secure" in sc


def test_wrong_password_generic_error_and_429_after_5(env):
    db, accounts, web, app = env
    _user(db, accounts, role=Role.ADMIN)
    c = _client(app)
    tok = _csrf(c)
    a = c.post("/login", data={"csrf": tok, "username": "priya", "password": "wrong-pass-123"})
    b = c.post("/login", data={"csrf": tok, "username": "nobody", "password": "wrong-pass-123"})
    msg = "That username and password don't match."
    assert msg in a.text and msg in b.text
    for _ in range(4):
        c.post("/login", data={"csrf": tok, "username": "priya", "password": "wrong-pass-123"})
    r = c.post("/login", data={"csrf": tok, "username": "priya", "password": "correct-horse-1"})
    assert r.status_code == 429 and "Sign-in paused" in r.text


def test_one_persons_typos_do_not_lock_out_the_office(env):
    """Review #2: failures are counted per username; a shared IP (office NAT) is not paused at 5."""
    db, accounts, web, app = env
    _user(db, accounts, role=Role.ADMIN, name="boss")
    _user(db, accounts, name="priya")
    c = _client(app)
    tok = _csrf(c)
    for _ in range(6):
        c.post("/login", data={"csrf": tok, "username": "priya", "password": "wrong-pass-123"})
    r = c.post("/login", data={"csrf": tok, "username": "boss", "password": "correct-horse-1"})
    assert r.status_code == 303


def test_spoofed_forwarded_for_ignored_without_trusted_proxy(env, monkeypatch):
    from starlette.requests import Request
    db, accounts, web, app = env
    monkeypatch.delenv("TRUSTED_PROXY_HOPS", raising=False)
    req = Request({"type": "http", "headers": [(b"x-forwarded-for", b"6.6.6.6")], "client": ("10.0.0.5", 1)})
    assert web._client_ip(req) == "10.0.0.5"
    monkeypatch.setenv("TRUSTED_PROXY_HOPS", "1")
    req2 = Request({"type": "http", "headers": [(b"x-forwarded-for", b"6.6.6.6, 203.0.113.9")],
                    "client": ("10.0.0.5", 1)})
    assert web._client_ip(req2) == "203.0.113.9"


def test_csrf_required(env):
    db, accounts, web, app = env
    _user(db, accounts, role=Role.ADMIN)
    c = _client(app)
    c.get("/login")
    r = c.post("/login", data={"username": "priya", "password": "correct-horse-1"})
    assert r.status_code == 303 and r.headers["location"] == "/login?expired=1"
    assert c.cookies.get("narrator_session") is None


def test_stale_form_after_restart_reloads_with_note(env):
    """A form opened before an app restart must not dead-end: back to the same form, fresh token."""
    db, accounts, web, app = env
    c = _client(app)
    tok = _csrf(c, "/setup")
    web._CSRF_SECRET = b"new-process-secret-0123456789abcd"     # simulate a restart
    r = c.post("/setup", data={"csrf": tok, "code": web.setup_code()})
    assert r.status_code == 303 and r.headers["location"] == "/setup?expired=1"
    page = c.get(r.headers["location"]).text
    assert "The page was open from before Narrator AI restarted" in page
    assert accounts.active_admin_count(db) == 0


def test_must_change_password_forced(env):
    db, accounts, web, app = env
    _user(db, accounts, role=Role.ADMIN, name="boss")
    _user(db, accounts, must_change=True)
    c = _client(app)
    r = c.post("/login", data={"csrf": _csrf(c), "username": "priya", "password": "correct-horse-1"})
    assert r.headers["location"] == "/change-password"
    assert c.get("/").headers["location"] == "/change-password"
    tok = _csrf(c, "/change-password")
    r = c.post("/change-password", data={"csrf": tok, "current": "correct-horse-1",
                                         "new": "brand-new-pass-1", "confirm": "brand-new-pass-1"})
    assert r.status_code == 303 and c.get("/").text == "APP"


def test_logout_revokes_session(env):
    db, accounts, web, app = env
    _user(db, accounts, role=Role.ADMIN)
    c = _client(app)
    c.post("/login", data={"csrf": _csrf(c), "username": "priya", "password": "correct-horse-1"})
    old = c.cookies.get("narrator_session")
    c.post("/logout")
    c2 = _client(app, cookies={"narrator_session": old})
    assert c2.get("/").headers["location"] == "/login"


def test_websocket_without_session_closed_4401(env):
    db, accounts, web, app = env
    _user(db, accounts, role=Role.ADMIN)
    with pytest.raises(WebSocketDisconnect) as e:
        with _client(app).websocket_connect("/_stcore/stream") as ws:
            ws.receive_text()
    assert e.value.code == 4401


def test_setup_only_when_no_admin_and_requires_code(env):
    db, accounts, web, app = env
    c = _client(app)
    assert c.get("/login").headers["location"] == "/setup"
    tok = _csrf(c, "/setup")
    bad = c.post("/setup", data={"csrf": tok, "code": "WRONG-CODE", "full_name": "Admin User",
                                 "username": "admin.user", "password": "correct-horse-1",
                                 "confirm": "correct-horse-1"})
    assert bad.status_code == 400 and accounts.active_admin_count(db) == 0
    ok = c.post("/setup", data={"csrf": tok, "code": web.setup_code(), "full_name": "Admin User",
                                "username": "admin.user", "password": "correct-horse-1",
                                "confirm": "correct-horse-1"})
    assert ok.status_code == 303 and accounts.active_admin_count(db) == 1
    assert _client(app).get("/setup").headers["location"] == "/login"


def test_google_button_hidden_without_credentials(env):
    db, accounts, web, app = env
    _user(db, accounts, role=Role.ADMIN)
    assert "Continue with Google" not in _client(app).get("/login").text
