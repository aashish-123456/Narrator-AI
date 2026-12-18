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
    "USE_REGISTRY_ENV",
    "use_registry",
    "DYNAMIC_ROUTING_ENV",
    "dynamic_routing",
]

ENV_VAR = "CSR_PIPELINE"

# P2 — independently controlled feature flag. Governs whether CSR evidence routing is driven
# by the semantic, section-NAME-driven engine (evidence_router.derive_contract + route_section,
# LLM-first, rulebook guardrail) instead of the hardcoded regex maps. Default OFF -> legacy
# hardcoded routing, identical behaviour. Independent of CSR_PIPELINE and CSR_USE_REGISTRY
# (dynamic routing consumes the registry, so enabling it implies registry mode — see dynamic_routing()).
DYNAMIC_ROUTING_ENV = "CSR_DYNAMIC_ROUTING"

# P1 — independently controlled feature flag (requirement 7). This is SEPARATE from
# CSR_PIPELINE and from the pre-existing CSR_USE_POPULATION_MAP: it governs only whether
# the evidence_registry becomes the authoritative evidence source feeding the (unchanged)
# legacy section builders. Default OFF -> legacy evidence producer, identical behaviour.
USE_REGISTRY_ENV = "CSR_USE_REGISTRY"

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


def use_registry(env: "os._Environ[str] | dict[str, str] | None" = None) -> bool:
    """True only when CSR_USE_REGISTRY is explicitly truthy. Unset / empty / unrecognised
    -> False (legacy evidence producer). Independent of CSR_PIPELINE so a reviewer can
    enable registry-backed evidence without changing the pipeline mode."""
    source = os.environ if env is None else env
    return str(source.get(USE_REGISTRY_ENV, "")).strip().lower() in ("1", "true", "yes", "on")


def dynamic_routing(env: "os._Environ[str] | dict[str, str] | None" = None) -> bool:
    """True only when CSR_DYNAMIC_ROUTING is explicitly truthy. Unset / empty / unrecognised
    -> False (legacy hardcoded routing). The dynamic router consumes the evidence registry,
    so a caller enabling dynamic routing should also enable registry mode; this helper reports
    only the dynamic-routing flag's own state (no implicit coupling here)."""
    source = os.environ if env is None else env
    return str(source.get(DYNAMIC_ROUTING_ENV, "")).strip().lower() in ("1", "true", "yes", "on")
