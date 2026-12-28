from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient


def _app(mw):
    async def home(request):
        return PlainTextResponse("ok")

    async def framed(request):
        return PlainTextResponse("x", headers={"X-Frame-Options": "DENY"})
    return Starlette(routes=[Route("/", home), Route("/f", framed)], middleware=[Middleware(mw)])


def test_ui_security_headers_added():
    from narrator_auth.headers import SecurityHeaders
    c = TestClient(_app(SecurityHeaders))
    h = c.get("/").headers
    assert h["x-content-type-options"] == "nosniff"
    assert h["referrer-policy"] == "strict-origin-when-cross-origin"
    assert h["x-frame-options"] == "SAMEORIGIN"
    assert "frame-ancestors 'self'" in h["content-security-policy"]
    assert "strict-transport-security" not in h                       # plain http: no HSTS
    assert c.get("/f").headers["x-frame-options"] == "DENY"            # a page's own stricter value wins


def test_hsts_only_over_https():
    from narrator_auth.headers import SecurityHeaders
    c = TestClient(_app(SecurityHeaders))
    assert "max-age=" in c.get("/", headers={"X-Forwarded-Proto": "https"}).headers["strict-transport-security"]


def test_api_security_headers_added():
    from pip_api.api.security_headers import SecurityHeaders
    h = TestClient(_app(SecurityHeaders)).get("/").headers
    assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "SAMEORIGIN"
