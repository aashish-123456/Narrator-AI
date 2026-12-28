"""Credentials: passwords, JWTs, API keys.

Password hashing uses PBKDF2-HMAC-SHA256 from the stdlib at OWASP's 2023
iteration count. This is a deliberate choice over passlib+bcrypt: that pairing
has a well-known version incompatibility and needs a C toolchain on Windows,
and a wedged auth install is a worse outcome than the marginal GPU-hardness
bcrypt buys. Swap `hash_password`/`verify_password` for argon2id when the
deployment target has a build chain -- nothing else changes.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

try:
    import jwt
except ModuleNotFoundError:
    # PyJWT is not installed. The extraction pipeline never calls create_access_token
    # or decode_access_token (those are FastAPI-only paths), so a minimal shim is safe.
    # L5: the shim FAILS CLOSED -- it can never mint a token, and every token is rejected -- so a
    # broken install cannot silently disable authentication in API mode.
    import types as _types

    class _NoPyJWT(Exception):
        pass

    def _no_jwt(*_a, **_k):
        raise _NoPyJWT("PyJWT is not installed -- JWT authentication is unavailable")

    jwt = _types.SimpleNamespace(encode=_no_jwt, decode=_no_jwt, PyJWTError=_NoPyJWT)

from ..config import get_settings

settings = get_settings()

_ALGO = "pbkdf2_sha256"
_ITERATIONS = 600_000
API_KEY_PREFIX = "pip_sk"


# ---------------------------------------------------------------- passwords
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _ITERATIONS)
    return f"{_ALGO}${_ITERATIONS}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iters, b64salt, b64dk = stored.split("$")
        if algo != _ALGO:
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), base64.b64decode(b64salt), int(iters))
    except (ValueError, TypeError):
        return False
    # constant-time: do not leak hash prefix length via early return
    return hmac.compare_digest(dk, base64.b64decode(b64dk))


# ---------------------------------------------------------------- jwt
def create_access_token(*, user_id: uuid.UUID, org_id: uuid.UUID, role: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "org": str(org_id),
        "role": role,
        "iat": now,
        "exp": now + timedelta(minutes=settings.jwt_ttl_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any] | None:
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:
        return None


# ---------------------------------------------------------------- api keys
def generate_api_key() -> tuple[str, str, str]:
    """-> (plaintext, prefix, hash). Plaintext is shown to the user exactly once.

    The prefix is stored in the clear purely as a lookup shard, so verifying a
    key is one indexed row fetch plus one hash compare rather than a full scan
    of every key in the table.
    """
    raw = secrets.token_urlsafe(32)
    plaintext = f"{API_KEY_PREFIX}_{raw}"
    prefix = plaintext[:12]
    return plaintext, prefix, hash_api_key(plaintext)


def hash_api_key(plaintext: str) -> str:
    # Keys are high-entropy (256 bits) so a fast hash is safe here -- there is
    # nothing to brute-force. Slow KDFs are for low-entropy human passwords.
    return hashlib.sha256(plaintext.encode()).hexdigest()


def verify_api_key(plaintext: str, stored_hash: str) -> bool:
    return hmac.compare_digest(hash_api_key(plaintext), stored_hash)
