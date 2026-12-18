"""Logged suppression for optional CSR steps (replaces bare ``except Exception: pass``)."""
from __future__ import annotations

import logging
import os
from typing import Optional

_log = logging.getLogger("csr.exc")
_RECORDED = 0
_MAX_RECORDS = int(os.getenv("CSR_SWALLOW_LOG_CAP", "500") or "500")


def swallow(exc: BaseException, where: str, *, detail: Optional[str] = None) -> None:
    """Record a non-fatal failure; re-raise when CSR_STRICT_ERRORS=1."""
    strict = os.getenv("CSR_STRICT_ERRORS", "").strip().lower() in ("1", "true", "yes", "on")
    if strict:
        raise exc
    global _RECORDED
    _RECORDED += 1
    if _RECORDED > _MAX_RECORDS:
        return
    msg = f"{where}: {exc}"
    if detail:
        msg = f"{msg} ({detail})"
    _log.debug(msg, exc_info=True)


def reset_swallow_counter() -> None:
    global _RECORDED
    _RECORDED = 0