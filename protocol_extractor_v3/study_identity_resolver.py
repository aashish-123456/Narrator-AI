"""Engine 4 – Study identity resolution (Phase B; deterministic core)."""
from __future__ import annotations


def resolve_canonical_study(protocol_result) -> dict:
    try:
        import study_package_gate as spg
        canon = spg.canonical_fingerprint(protocol_result)
        ctx = canon.get("_ctx")
        return {
            "canonical_study_id": canon.get("protocol_number") or canon.get("study_id") or "",
            "study_acronym": canon.get("study_acronym") or "",
            "sponsor": canon.get("sponsor") or "",
            "product": getattr(getattr(ctx, "investigational_product", None), "value", "") if ctx else "",
            "phase": canon.get("phase") or "",
            "indication": canon.get("indication") or "",
            "identity_status": "VERIFIED" if canon.get("protocol_number") else "UNRESOLVED_IDENTITY",
            "supporting_fields": {k: v for k, v in canon.items() if k != "_ctx" and v},
        }
    except Exception as exc:
        return {"identity_status": "UNRESOLVED_IDENTITY", "error": str(exc)}
