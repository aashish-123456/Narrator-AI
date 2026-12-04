"""Engine 5 – Protocol version/amendment resolution (Phase B placeholder)."""
from __future__ import annotations

# Phase B will add section-level diff and applicability; reuse list_protocol_segments today.


def protocol_version_chain(pdf_bytes: bytes) -> list[dict]:
    import study_package_gate as spg
    return spg.list_protocol_segments(pdf_bytes)
