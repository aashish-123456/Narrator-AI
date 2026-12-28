"""Continue with Google (OpenID Connect, authorization-code flow with PKCE).

Invite-only by default: the verified Google email must already be linked to an account on the
Users screen. When an administrator sets a company domain, any verified email at that domain is
admitted as a new User on first sign-in. Needs GOOGLE_CLIENT_ID + GOOGLE_CLIENT_SECRET; without
them the Google button is hidden and password sign-in works as usual.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from urllib.parse import quote, urlencode

from starlette.requests import Request
from starlette.responses import RedirectResponse, Response

from pip_api.db.models import Role

from . import accounts, sessions

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = ("https://accounts.google.com", "accounts.google.com")
OAUTH_COOKIE = "narrator_oauth"
_SIGN_KEY = secrets.token_bytes(32)
UNKNOWN_EMAIL = "This Google account hasn't been added to Narrator AI. Ask your administrator."


def enabled() -> bool:
    return bool(os.environ.get("GOOGLE_CLIENT_ID") and os.environ.get("GOOGLE_CLIENT_SECRET"))


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def _sign(data: dict) -> str:
    body = _b64(json.dumps({**data, "t": int(time.time())}).encode("utf-8"))
    mac = _b64(hmac.new(_SIGN_KEY, body.encode("ascii"), hashlib.sha256).digest())
    return f"{body}.{mac}"


def _unsign(value: str | None, max_age: int = 600) -> dict | None:
    try:
        body, mac = (value or "").split(".", 1)
        good = _b64(hmac.new(_SIGN_KEY, body.encode("ascii"), hashlib.sha256).digest())
        if not hmac.compare_digest(mac, good):
            return None
        data = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        return data if time.time() - int(data.get("t", 0)) <= max_age else None
    except Exception:
        return None


def _redirect_uri(request: Request) -> str:
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme).split(",")[0].strip()
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc)
    return f"{proto}://{host.split(',')[0].strip()}/auth/google/callback"


def _to_login(error: str) -> RedirectResponse:
    return RedirectResponse("/login?error=" + quote(error), status_code=303)


async def start(request: Request) -> Response:
    state, nonce, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(24), secrets.token_urlsafe(48)
    challenge = _b64(hashlib.sha256(verifier.encode("ascii")).digest())
    params = {"client_id": os.environ["GOOGLE_CLIENT_ID"], "response_type": "code",
              "scope": "openid email profile", "redirect_uri": _redirect_uri(request), "state": state,
              "nonce": nonce, "code_challenge": challenge, "code_challenge_method": "S256",
              "prompt": "select_account"}
    resp = RedirectResponse(f"{AUTH_URL}?{urlencode(params)}", status_code=302)
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme).split(",")[0].strip()
    resp.set_cookie(OAUTH_COOKIE, _sign({"state": state, "nonce": nonce, "verifier": verifier}),
                    max_age=600, httponly=True, samesite="lax", path="/", secure=proto == "https")
    return resp


async def _exchange(request: Request, code: str, verifier: str, redirect_uri: str) -> dict:
    """Swap the code for tokens and return the ID token's claims after checking its signature."""
    import httpx
    from authlib.jose import JsonWebKey, jwt

    async with httpx.AsyncClient(timeout=20) as client:
        tok = await client.post(TOKEN_URL, data={
            "code": code, "client_id": os.environ["GOOGLE_CLIENT_ID"],
            "client_secret": os.environ["GOOGLE_CLIENT_SECRET"], "redirect_uri": redirect_uri,
            "grant_type": "authorization_code", "code_verifier": verifier})
        tok.raise_for_status()
        id_token = tok.json()["id_token"]
        keys = JsonWebKey.import_key_set((await client.get(JWKS_URL)).json())
    claims = jwt.decode(id_token, keys)
    claims.validate()                       # exp / iat
    return dict(claims)


def verify_identity(claims: dict, *, client_id: str, nonce: str) -> str:
    if claims.get("iss") not in ISSUERS:
        raise ValueError("wrong issuer")
    aud = claims.get("aud")
    if (aud != client_id) and not (isinstance(aud, list) and client_id in aud):
        raise ValueError("wrong audience")
    if not hmac.compare_digest(str(claims.get("nonce") or ""), nonce or ""):
        raise ValueError("wrong nonce")
    if int(claims.get("exp", 0)) < time.time():
        raise ValueError("expired")
    if claims.get("email_verified") not in (True, "true"):
        raise ValueError("email not verified")
    email = str(claims.get("email") or "").strip().lower()
    if "@" not in email:
        raise ValueError("no email")
    return email


def _unique_username(db, email: str) -> str:
    import re
    base = re.sub(r"[^a-z0-9._-]", "", email.split("@", 1)[0].lower())[:70] or "user"
    if len(base) < 3:
        base = (base + "user")[:70]
    name, n = base, 2
    from .models import AppAccount
    while db.query(AppAccount).filter(AppAccount.username == name).first():
        name, n = f"{base}{n}", n + 1
    return name


async def callback(request: Request, db) -> Response:
    if request.query_params.get("error"):
        return _to_login("Google sign-in was cancelled.")
    data = _unsign(request.cookies.get(OAUTH_COOKIE))
    if not data or not hmac.compare_digest(str(data.get("state")), request.query_params.get("state", "")):
        return _to_login("Google sign-in expired. Try again.")
    try:
        claims = await _exchange(request, request.query_params.get("code", ""), data["verifier"],
                                 _redirect_uri(request))
        email = verify_identity(claims, client_id=os.environ["GOOGLE_CLIENT_ID"], nonce=data["nonce"])
    except Exception as e:
        print(f"[auth] Google sign-in failed: {type(e).__name__}: {e}", flush=True)
        return _to_login("Google sign-in didn't complete. Try again or use your password.")
    acc = accounts.account_for_google_email(db, email)
    if acc is None:
        domain = accounts.get_google_domain(db)
        if not domain or not email.endswith("@" + domain):
            return _to_login(UNKNOWN_EMAIL)
        acc = accounts.create_account(db, full_name=str(claims.get("name") or email.split("@")[0]),
                                      username=_unique_username(db, email),
                                      password=secrets.token_urlsafe(24), role=Role.OPERATOR,
                                      google_email=email, must_change=False)
    if acc.must_change_password:          # never had a temporary password to change
        acc.must_change_password = False
        db.commit()
    token = sessions.create_session(db, acc.user_id, remember=True, ip=request.client.host if request.client else None,
                                    user_agent=request.headers.get("user-agent"))
    su = sessions.resolve(db, token)
    if su is None:
        return _to_login("This account is switched off. Ask your administrator.")
    from .web import set_session_cookie
    resp = RedirectResponse("/", status_code=303)
    set_session_cookie(request, resp, token, True)
    resp.delete_cookie(OAUTH_COOKIE, path="/")
    return resp
