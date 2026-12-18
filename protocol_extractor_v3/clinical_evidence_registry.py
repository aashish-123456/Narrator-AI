"""Engine 7 – wraps existing evidence_registry for composite packages (Phase C)."""
from __future__ import annotations

# Re-use evidence_registry.build_from_docs when Phase C wires component-scoped extraction.


def build_registry_from_package(docs: list):
    import evidence_registry as er
    return er.build_registry(docs)
