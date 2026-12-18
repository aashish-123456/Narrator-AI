"""TLF placement gate (v3 G1 identity + G7 routing) before summarization or body placement.

By default the gate is **advisory only** — foreign TLF tables are still summarized so mixed
packages can be exercised in dev. Set ``CSR_ENFORCE_TLF_IDENTITY=1`` to block summarization and
routing for identity failures (production / strict mode).
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from csr_exc import swallow

# Decisive foreign-study signals when the canonical protocol is already known (COPD/mepolizumab
# vs HIV/valganciclovir vs warts SAP language). Study-agnostic: matched against table text only
# when canonical terms contradict.
_FOREIGN_TABLE_MARKERS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"valganciclovir|ganciclovir|CMV\s+DNA|HIV\s+load|antiretroviral", re.I), "HIV/CMV"),
    (re.compile(r"\bwart(s)?\b|A-101-WART|common\s+warts", re.I), "warts"),
    (re.compile(r"four\s+treatment\s+groups|factorial[- ]group", re.I), "foreign arm structure"),
    (re.compile(r"RMST|restricted\s+mean\s+survival", re.I), "HIV mortality TLF family"),
]

_CANON_COPD = re.compile(r"mepolizumab|208657|eosinophil|COPD|exacerbat", re.I)
_CANON_WART = re.compile(r"wart|A-101", re.I)


@dataclass
class TlfGateResult:
    allowed: bool
    identity_status: str  # MATCH | FOREIGN | UNKNOWN
    reason: str = ""
    enforced: bool = False
    would_block: bool = False


def enforce_tlf_identity() -> bool:
    """When True, ``assess_tlf_table`` sets ``allowed=False`` on identity failure."""
    return os.environ.get("CSR_ENFORCE_TLF_IDENTITY", "0").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _canonical_blob(canon: dict) -> str:
    parts = []
    for k in ("study_id", "protocol_number", "product", "indication", "sponsor"):
        v = (canon.get(k) or "").strip()
        if v:
            parts.append(v)
    terms = canon.get("signature_terms") or canon.get("terms") or []
    if isinstance(terms, (list, set)):
        parts.extend(str(t) for t in list(terms)[:40])
    return " ".join(parts)


def _assess_tlf_table_strict(
    canonical: dict | None,
    table_title: str,
    table_md: str,
    *,
    package_doc_status: str = "",
) -> TlfGateResult:
    if package_doc_status == "FOREIGN":
        return TlfGateResult(
            False, "FOREIGN", "TLF package classified FOREIGN vs protocol", would_block=True
        )

    blob = f"{table_title or ''}\n{(table_md or '')[:6000]}"
    if not blob.strip():
        return TlfGateResult(False, "UNKNOWN", "empty table", would_block=True)

    canon = canonical or {}
    cb = _canonical_blob(canon)
    canon_is_copd = bool(_CANON_COPD.search(cb)) or "copd" in cb.lower()

    for pat, label in _FOREIGN_TABLE_MARKERS:
        if pat.search(blob):
            if canon_is_copd or _CANON_COPD.search(cb):
                return TlfGateResult(
                    False,
                    "FOREIGN",
                    f"table markers ({label}) vs COPD canonical",
                    would_block=True,
                )
            if _CANON_WART.search(blob) and not _CANON_WART.search(cb):
                return TlfGateResult(
                    False,
                    "FOREIGN",
                    f"table markers ({label}) vs canonical study",
                    would_block=True,
                )

    if canonical:
        try:
            import study_package_gate as spg

            ctoks = {t for t in re.split(r"[^a-z0-9]+", cb.lower()) if len(t) > 4}
            ttoks = {t for t in re.split(r"[^a-z0-9]+", blob.lower()) if len(t) > 4}
            generic = spg._GENERIC if hasattr(spg, "_GENERIC") else set()
            ctoks -= generic
            ttoks -= generic
            if ctoks and not (ctoks & ttoks):
                if any(pat.search(blob) for pat, _ in _FOREIGN_TABLE_MARKERS):
                    return TlfGateResult(
                        False,
                        "FOREIGN",
                        "no canonical token overlap + foreign markers",
                        would_block=True,
                    )
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_tlf_placement_gate")

    return TlfGateResult(True, "MATCH" if canonical else "UNKNOWN", "", would_block=False)


def assess_tlf_table(
    canonical: dict | None,
    table_title: str,
    table_md: str,
    *,
    package_doc_status: str = "",
) -> TlfGateResult:
    """Identity test for one TLF table. Blocks only when ``CSR_ENFORCE_TLF_IDENTITY=1``."""
    strict = _assess_tlf_table_strict(
        canonical, table_title, table_md, package_doc_status=package_doc_status
    )
    if enforce_tlf_identity():
        strict.enforced = True
        return strict
    if strict.would_block:
        return TlfGateResult(
            allowed=True,
            identity_status=strict.identity_status,
            reason=strict.reason,
            enforced=False,
            would_block=True,
        )
    return TlfGateResult(
        allowed=True,
        identity_status=strict.identity_status,
        reason=strict.reason,
        enforced=False,
        would_block=False,
    )


def scrub_summary_register(text: str) -> str:
    """Remove v3-forbidden routing/meta fragments from a table summary."""
    if not text:
        return text
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    kept = []
    for sent in parts:
        if re.search(r"supports\s+Section\s+\d", sent, re.I):
            continue
        if re.search(r"This table supports", sent, re.I):
            continue
        sent = re.sub(r"\*{2,}\s*\*{2,}", "", sent)
        sent = re.sub(r"Table\s+\[Number\]\.\s*\[Caption\]", "", sent, flags=re.I)
        if sent.strip():
            kept.append(sent.strip())
    return " ".join(kept)
