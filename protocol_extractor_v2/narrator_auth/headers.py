"""Security response headers (security review M3), as pure ASGI middleware so websockets pass through.

Adds nosniff, a referrer policy, framing limited to this site, a minimal CSP (frame-ancestors only,
so Streamlit's own scripts keep working) and HSTS when the request arrived over https. A header a
page already set (e.g. X-Frame-Options: DENY on the sign-in pages) is left as it is.
"""
from __future__ import annotations

_BASE = [
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"strict-origin-when-cross-origin"),
    (b"x-frame-options", b"SAMEORIGIN"),
    (b"content-security-policy", b"frame-ancestors 'self'"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
]
_HSTS = (b"strict-transport-security", b"max-age=31536000; includeSubDomains")


def _is_https(scope) -> bool:
    if scope.get("scheme") in ("https", "wss"):
        return True
    for k, v in scope.get("headers") or []:
        if k == b"x-forwarded-proto":
            return v.split(b",")[0].strip().lower() == b"https"
    return False


class SecurityHeaders:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            return await self.app(scope, receive, send)
        extra = _BASE + ([_HSTS] if _is_https(scope) else [])

        async def _send(message):
            if message.get("type") == "http.response.start":
                headers = list(message.get("headers") or [])
                have = {k.lower() for k, _ in headers}
                headers += [(k, v) for k, v in extra if k not in have]
                message = {**message, "headers": headers}
            await send(message)
        return await self.app(scope, receive, _send)
