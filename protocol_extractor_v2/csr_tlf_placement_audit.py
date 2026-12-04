"""P0 — compare TLF items collected in Step 1 vs Word export inserts (fill_template result)."""
from __future__ import annotations

import os
import re
from typing import Any


def preflight_tlf_quarantine(
    tlf_items,
    page,
    pkg_docs,
    package_confirmations=None,
) -> dict | None:
    """Mirror ``fill_template`` TLF quarantine — returns metadata if tables would be dropped."""
    if not tlf_items or not pkg_docs:
        return None
    try:
        import study_package_gate as spg
    except Exception:
        return None
    try:
        _required = ["sap"]
        if any((d.get("kind") or "").lower() == "tlf" for d in pkg_docs):
            _required.append("tlf")
        assess = spg.assess_package(
            pkg_docs,
            confirmations=package_confirmations or [],
            required_types=tuple(_required),
        )
    except Exception:
        return None
    _accepted_tlf = any(
        str(getattr(d, "source_type", "")).lower() == "tlf"
        and getattr(d, "identity_status", "") in ("MATCH", "ACCEPTED_FOR_PACKAGE")
        for d in getattr(assess, "documents", []) or []
    )
    _has_tlf = any(
        str(getattr(d, "source_type", "")).lower() == "tlf"
        for d in getattr(assess, "documents", []) or []
    )
    _allow_foreign = os.environ.get("CSR_ALLOW_FOREIGN_POPULATION", "0").strip().lower() in (
        "1", "true", "yes", "on",
    )
    _sep_tlf_doc = any(
        (d.get("kind") or "").lower() == "tlf"
        and not getattr(d.get("result"), "embedded_same_file", False)
        for d in pkg_docs
    )
    _same_file_tlf = (not _sep_tlf_doc) and bool(tlf_items)
    _foreign_tlf = any(
        str(getattr(d, "source_type", "")).upper() == "TLF"
        and getattr(d, "identity_status", "") == "FOREIGN"
        for d in getattr(assess, "documents", []) or []
    )
    _proto_known = bool(getattr(getattr(page, "study_context", None), "known", False))
    if _has_tlf and not _accepted_tlf and not _allow_foreign and not _same_file_tlf:
        if _proto_known and not _foreign_tlf:
            return None
        return {
            "count": len(tlf_items),
            "reason": "package_tlf_not_accepted",
            "package_status": getattr(assess, "package_status", "?"),
            "action": "Confirm TLF study match in Intake (Study Package Integrity) or upload combined file.",
        }
    return None


def _item_key(it) -> str:
    return (getattr(it, "key", None) or getattr(it, "name", None) or "").strip()


def audit_export_placement(
    tlf_items: list,
    export_result: dict | None,
    *,
    study_label: str = "",
) -> dict[str, Any]:
    """Return a machine-readable parity report (no DOCX parsing)."""
    export_result = export_result or {}
    n_collected = len(tlf_items or [])
    n_inserted = int(export_result.get("tlf_insert_count") or 0)
    early = dict(export_result.get("early_tlf") or {})
    quarantine = export_result.get("tlf_quarantine")
    placed = list(export_result.get("placed") or [])
    issues: list[str] = []

    if quarantine:
        issues.append(
            f"Package gate quarantined {quarantine.get('count', '?')} TLF item(s): "
            f"{quarantine.get('reason', 'identity')}. "
            "Confirm study package in Intake or set CSR_ALLOW_FOREIGN_POPULATION=1 only after review."
        )

    if n_collected == 0:
        issues.append("No TLF items in session — Step 1 did not collect tables.")

    if n_collected > 0 and n_inserted == 0 and not quarantine:
        issues.append(
            "Zero Word TLF HTML inserts despite collected tables — check early_tlf skip, "
            "heading match, or Word COM failures in export log."
        )
    elif n_collected > 0 and n_inserted < n_collected:
        ratio = n_inserted / max(n_collected, 1)
        if ratio < 0.35:
            issues.append(
                f"Low TLF insert ratio: {n_inserted}/{n_collected} HTML block(s) inserted "
                f"(early_tlf={early!r})."
            )

    table_mentions = sum(
        1 for p in placed
        if re.search(r"(?i)table|tlf|11\.5\.1|§12.*routed|\(\+\d+ table", str(p))
    )
    if n_collected >= 5 and table_mentions == 0 and n_inserted == 0:
        issues.append("Export `placed` log has no table placement lines.")

    missing_headings = [m for m in (export_result.get("missing") or []) if "14" in str(m)]
    if missing_headings:
        issues.append(f"Template headings missing: {missing_headings[:3]}")

    status = "FAIL" if issues else ("WARN" if n_inserted < n_collected else "PASS")
    return {
        "study_label": study_label,
        "status": status,
        "n_collected": n_collected,
        "n_inserted": n_inserted,
        "early_tlf": early,
        "table_placed_log_lines": table_mentions,
        "issues": issues,
        "collected_keys_sample": [_item_key(it) for it in (tlf_items or [])[:12]],
    }


def format_report_md(report: dict[str, Any]) -> str:
    lines = [
        f"# TLF placement audit — {report.get('study_label') or 'study'}",
        "",
        f"**Status:** {report.get('status')}",
        f"**Collected (Step 1):** {report.get('n_collected')}",
        f"**Word HTML inserts:** {report.get('n_inserted')}",
        f"**Early TLF flags:** `{report.get('early_tlf')}`",
        "",
    ]
    for issue in report.get("issues") or []:
        lines.append(f"- {issue}")
    if not report.get("issues"):
        lines.append("- No placement parity issues detected.")
    return "\n".join(lines)