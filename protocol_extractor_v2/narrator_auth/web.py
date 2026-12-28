"""HTTP sign-in routes + the gate in front of the Streamlit app (st.App routes / middleware).

Sign-in works like an ordinary website: the server sets an HttpOnly session cookie after a correct
password or Google sign-in, so reloads, sidebar links and new tabs stay signed in. Signed-out
browsers are redirected to /login and never receive the Streamlit app (its websocket is refused).
"""
from __future__ import annotations

import hashlib
import hmac
import math
import secrets
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote

from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from pip_api.core.security import verify_password
from pip_api.db.models import Role, User

from . import accounts, google, pages, sessions
from .limiter import IP_LIMITER, LIMITER

CSRF_COOKIE = "narrator_csrf"
_CSRF_SECRET = secrets.token_bytes(32)
_SETUP_CODE: str | None = None
_PUBLIC_PREFIXES = ("/auth/",)
_PUBLIC_PATHS = {"/login", "/setup", "/change-password", "/logout", "/_stcore/health", "/favicon.ico"}
_STATIC_DIR = Path(__file__).resolve().parent / "static"
_DB_FACTORY = None


# ----------------------------------------------------------------------------------- helpers
@contextmanager
def _default_db():
    from pip_api.db.base import session_scope
    with session_scope() as db:
        yield db


def _db():
    return (_DB_FACTORY or _default_db)()


def setup_code() -> str:
    """One-time code that must be typed on /setup (printed in the console while no admin exists)."""
    global _SETUP_CODE
    if _SETUP_CODE is None:
        raw = secrets.token_hex(4).upper()
        _SETUP_CODE = f"{raw[:4]}-{raw[4:]}"
    return _SETUP_CODE


def _is_https(request: Request) -> bool:
    proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    return proto == "https" or request.url.scheme == "https"


def _client_ip(request: Request) -> str:
    """The connecting address. X-Forwarded-For is trusted only behind TRUSTED_PROXY_HOPS proxies
    (Render / Hugging Face = 1); without it a client could set the header to anything."""
    import os
    try:
        hops = int(os.environ.get("TRUSTED_PROXY_HOPS", "0"))
    except ValueError:
        hops = 0
    if hops > 0:
        parts = [p.strip() for p in (request.headers.get("x-forwarded-for") or "").split(",") if p.strip()]
        if len(parts) >= hops:
            return parts[-hops]
    return request.client.host if request.client else "?"


def _csrf_token(cookie_val: str) -> str:
    return hmac.new(_CSRF_SECRET, cookie_val.encode("utf-8"), hashlib.sha256).hexdigest()


def _csrf_pair(request: Request) -> tuple[str, str | None]:
    """(form token, new cookie value to set or None)."""
    cur = request.cookies.get(CSRF_COOKIE)
    if cur:
        return _csrf_token(cur), None
    new = secrets.token_urlsafe(24)
    return _csrf_token(new), new


def _page(request: Request, html_fn, status: int = 200, **kw) -> HTMLResponse:
    token, new_cookie = _csrf_pair(request)
    resp = HTMLResponse(html_fn(csrf=token, **kw), status_code=status)
    if new_cookie:
        resp.set_cookie(CSRF_COOKIE, new_cookie, httponly=True, samesite="lax", path="/",
                        secure=_is_https(request))
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["X-Frame-Options"] = "DENY"
    return resp


def _csrf_ok(request: Request, form) -> bool:
    cookie = request.cookies.get(CSRF_COOKIE) or ""
    return bool(cookie) and hmac.compare_digest(str(form.get("csrf") or ""), _csrf_token(cookie))


EXPIRED_NOTE = "The page was open from before Narrator AI restarted. Enter the details again."


def _bad_request(request: Request) -> RedirectResponse:
    """Stale or missing form token (e.g. the page was opened before an app restart): send the
    person back to the same form with a fresh token and a short note, never a dead end."""
    return RedirectResponse(f"{request.url.path}?expired=1", status_code=303)


def _expired_note(request: Request) -> str:
    return EXPIRED_NOTE if request.query_params.get("expired") == "1" else ""


def _no_admin(db) -> bool:
    return accounts.active_admin_count(db) == 0


def set_session_cookie(request: Request, resp: Response, token: str, remember: bool) -> None:
    resp.set_cookie(sessions.COOKIE_NAME, token, httponly=True, samesite="lax", path="/",
                    secure=_is_https(request),
                    max_age=(sessions.REMEMBER_DAYS * 86400) if remember else None)


def _current(request: Request, db):
    return sessions.resolve(db, request.cookies.get(sessions.COOKIE_NAME))


# ------------------------------------------------------------------------------------ routes
async def login(request: Request) -> Response:
    with _db() as db:
        if _no_admin(db):
            return RedirectResponse("/setup", status_code=302)
        if request.method == "GET":
            if _current(request, db) is not None:
                return RedirectResponse("/", status_code=302)
            return _page(request, pages.login_page, google=google.enabled(),
                         error=request.query_params.get("error", "")[:200], info=_expired_note(request))
        form = await request.form()
        if not _csrf_ok(request, form):
            return _bad_request(request)
        username = str(form.get("username") or "")
        keys = [f"user:{username.strip().lower()}"]
        ip_keys = [f"ip:{_client_ip(request)}"]
        wait = max(LIMITER.blocked(keys), IP_LIMITER.blocked(ip_keys))
        if wait:
            mins = max(1, math.ceil(wait / 60))
            return _page(request, pages.login_page, status=429, google=google.enabled(), username=username,
                         error=f"Sign-in paused, try again in {mins} minute{'s' if mins != 1 else ''}.")
        user = accounts.authenticate(db, username, str(form.get("password") or ""))
        if user is None:
            LIMITER.failed(keys)
            IP_LIMITER.failed(ip_keys)
            return _page(request, pages.login_page, status=401, google=google.enabled(), username=username,
                         error="That username and password don't match.")
        LIMITER.reset(keys)              # the address counter is NOT reset by a success
        remember = form.get("remember") in ("on", "1", "true")
        token = sessions.create_session(db, user.id, remember=remember, ip=_client_ip(request),
                                        user_agent=request.headers.get("user-agent"))
        su = sessions.resolve(db, token)
        resp = RedirectResponse("/change-password" if su.must_change_password else "/", status_code=303)
        set_session_cookie(request, resp, token, remember)
        return resp


async def setup(request: Request) -> Response:
    with _db() as db:
        if not _no_admin(db):
            return RedirectResponse("/login", status_code=302)
        if request.method == "GET":
            return _page(request, pages.setup_page, info=_expired_note(request))
        form = await request.form()
        if not _csrf_ok(request, form):
            return _bad_request(request)
        full_name, username = str(form.get("full_name") or ""), str(form.get("username") or "")
        again = dict(full_name=full_name, username=username)
        if not hmac.compare_digest(str(form.get("code") or "").strip().upper(), setup_code()):
            return _page(request, pages.setup_page, status=400, error="That setup code isn't right. "
                         "Copy it from the Narrator AI console window.", **again)
        if form.get("password") != form.get("confirm"):
            return _page(request, pages.setup_page, status=400, error="The two passwords don't match.", **again)
        try:
            acc = accounts.create_account(db, full_name=full_name, username=username,
                                          password=str(form.get("password") or ""), role=Role.ADMIN,
                                          must_change=False)
        except ValueError as e:
            return _page(request, pages.setup_page, status=400, error=str(e), **again)
        token = sessions.create_session(db, acc.user_id, remember=False, ip=_client_ip(request),
                                        user_agent=request.headers.get("user-agent"))
        resp = RedirectResponse("/", status_code=303)
        set_session_cookie(request, resp, token, False)
        return resp


async def change_password(request: Request) -> Response:
    with _db() as db:
        su = _current(request, db)
        if su is None:
            return RedirectResponse("/login", status_code=302)
        if request.method == "GET":
            return _page(request, pages.change_password_page, forced=su.must_change_password,
                         info=_expired_note(request))
        form = await request.form()
        if not _csrf_ok(request, form):
            return _bad_request(request)
        user = db.query(User).filter(User.id == su.user_id).one()

        def again(msg):
            return _page(request, pages.change_password_page, status=400,
                         forced=su.must_change_password, error=msg)
        if not verify_password(str(form.get("current") or ""), user.password_hash):
            return again("Your current password isn't right.")
        if form.get("new") != form.get("confirm"):
            return again("The two new passwords don't match.")
        if form.get("new") == form.get("current"):
            return again("Choose a password that's different from the current one.")
        try:
            accounts.set_password(db, su.user_id, str(form.get("new") or ""), must_change=False)
        except ValueError as e:
            return again(str(e))
        return RedirectResponse("/", status_code=303)


async def logout(request: Request) -> Response:
    with _db() as db:
        tok = request.cookies.get(sessions.COOKIE_NAME)
        if tok:
            sessions.revoke(db, tok)
    resp = RedirectResponse("/login", status_code=303)
    resp.delete_cookie(sessions.COOKIE_NAME, path="/")
    return resp


async def google_start(request: Request) -> Response:
    if not google.enabled():
        return RedirectResponse("/login", status_code=302)
    return await google.start(request)


async def google_callback(request: Request) -> Response:
    if not google.enabled():
        return RedirectResponse("/login", status_code=302)
    with _db() as db:
        return await google.callback(request, db)


def auth_routes(db_factory=None) -> list:
    """Starlette routes for st.App(routes=...). With no db_factory, uses the app database (created
    on first use) and prints the first-run setup code while no administrator exists."""
    global _DB_FACTORY
    _DB_FACTORY = db_factory
    if db_factory is None:
        from pip_api.db.base import init_db
        from pip_api.services.bootstrap import bootstrap_org
        init_db()
        bootstrap_org()
        with _db() as db:
            if _no_admin(db):
                print(f"[auth] First-run setup code: {setup_code()}  "
                      "(open the app and enter it to create the administrator)", flush=True)
    return [
        Route("/login", login, methods=["GET", "POST"]),
        Route("/setup", setup, methods=["GET", "POST"]),
        Route("/change-password", change_password, methods=["GET", "POST"]),
        Route("/logout", logout, methods=["GET", "POST"]),
        Route("/auth/google", google_start, methods=["GET"]),
        Route("/auth/google/callback", google_callback, methods=["GET"]),
        Mount("/auth/static", app=StaticFiles(directory=str(_STATIC_DIR)), name="auth-static"),
    ]


# -------------------------------------------------------------------------------------- gate
def _cookie(scope, name: str) -> str | None:
    for k, v in scope.get("headers") or []:
        if k == b"cookie":
            for part in v.decode("latin-1").split(";"):
                key, _, val = part.strip().partition("=")
                if key == name:
                    return val
    return None


def _public(path: str) -> bool:
    return path in _PUBLIC_PATHS or path.startswith(_PUBLIC_PREFIXES)


class AuthGate:
    """Pure ASGI middleware (also sees websockets): no valid session -> /login (HTTP) or close 4401
    (websocket). A session that must change its password is sent to /change-password first."""

    def __init__(self, app, db_factory=None):
        self.app = app
        self.db_factory = db_factory

    async def __call__(self, scope, receive, send):
        kind = scope.get("type")
        if kind not in ("http", "websocket") or _public(scope.get("path", "")):
            return await self.app(scope, receive, send)
        token = _cookie(scope, sessions.COOKIE_NAME)
        with (self.db_factory or _db)() as db:
            su = sessions.resolve(db, token)
        if su is None or su.must_change_password:
            if kind == "websocket":
                await send({"type": "websocket.close", "code": 4401})
                return
            target = "/change-password" if su is not None else "/login"
            return await RedirectResponse(target, status_code=302)(scope, receive, send)
        return await self.app(scope, receive, send)


def login_url(error: str = "") -> str:
    return "/login" + (f"?error={quote(error)}" if error else "")
