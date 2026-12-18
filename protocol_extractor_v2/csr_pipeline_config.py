"""CSR pipeline mode selector (P0 — inert flag module).

This module is the single, isolated seam through which a future (P1+) build may
choose between the existing production path ("legacy") and the new composite
document-set-independent path ("composite"), or run both and diff them
("compare").

P0 CONTRACT (do not violate without explicit approval):
  * This module is imported by NOTHING in the production code path. Introducing
    it therefore changes zero application behaviour. It exists so the acceptance
    harness has a stable, testable contract to assert against, and so that P1 has
    one obvious place to wire the switch.
  * ``legacy`` is the UNCONDITIONAL DEFAULT. If the environment variable is unset,
    empty, whitespace, or any unrecognised value, this returns ``legacy``. There
    is no code path by which an unset/garbled env var silently selects a new
    pipeline.
  * No side effects on import: no logging config, no env mutation, no I/O.

Environment variable: ``CSR_PIPELINE``
  legacy   -> existing production pipeline (default)
  composite-> new composite pipeline (NOT activated in P0)
  compare  -> run both and diff (NOT activated in P0)
"""

from __future__ import annotations

import os

__all__ = [
    "LEGACY",
    "COMPOSITE",
    "COMPARE",
    "VALID_MODES",
    "DEFAULT_MODE",
    "ENV_VAR",
    "pipeline_mode",
    "is_legacy",
    "normalize_mode",
]

ENV_VAR = "CSR_PIPELINE"

LEGACY = "legacy"
COMPOSITE = "composite"
COMPARE = "compare"

VALID_MODES = (LEGACY, COMPOSITE, COMPARE)
DEFAULT_MODE = LEGACY


def normalize_mode(raw: object) -> str:
    """Map an arbitrary value to a valid mode, defaulting to ``legacy``.

    Any unrecognised, empty, or non-string value resolves to ``legacy`` — the
    safe production default. Matching is case-insensitive and whitespace-tolerant.
    """
    if not isinstance(raw, str):
        return DEFAULT_MODE
    val = raw.strip().lower()
    if val in VALID_MODES:
        return val
    return DEFAULT_MODE


def pipeline_mode(env: "os._Environ[str] | dict[str, str] | None" = None) -> str:
    """Return the configured pipeline mode.

    Reads ``CSR_PIPELINE`` from ``env`` (defaults to ``os.environ``). Unset or
    unrecognised -> ``legacy``. ``env`` is accepted as a parameter purely so the
    harness can test resolution without mutating the real process environment.
    """
    source = os.environ if env is None else env
    return normalize_mode(source.get(ENV_VAR))


def is_legacy(env: "os._Environ[str] | dict[str, str] | None" = None) -> bool:
    """True when the resolved mode is the legacy production pipeline."""
    return pipeline_mode(env) == LEGACY
