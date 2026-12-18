"""Engine 2 – Document boundary detection inside composite PDFs."""
from __future__ import annotations

import re

from composite_schemas import DocumentBoundariesReport, DocumentComponent
import composite_document_inventory as cdi
from csr_exc import swallow

_DATE_RE = cdi._DATE_RE

_EU_ONLY_RE = re.compile(r"(?i)\bEU[- ]only\b|\bEuropean Union only\b|\bapplicable in (?:the )?EU\b")
_AMEND4_RE = re.compile(r"(?i)amendment\s+4(?:\.\d+)?\b")
_SAP_BASED_ON_RE = re.compile(
    r"(?i)based on (?:protocol )?amendment\s+(\d+(?:\.\d+)?)[^\n]{0,80}?(\d{1,2}\s+\w+\s+\d{4})?")


class DocumentBoundaryDetectionAgent:
    """Detect logical document components using deterministic signals + study_package_gate segments."""

    def run(
        self,
        pdf_bytes: bytes,
        *,
        source_document_id: str = "SRC-001",
        source_hash: str = "",
        inventory=None,
    ) -> DocumentBoundariesReport:
        import study_package_gate as spg

        components: list[DocumentComponent] = []
        cid = 0

        def _next_id():
            nonlocal cid
            cid += 1
            return f"DOC-{cid:03d}"

        # --- Protocol version / study blocks
        protos = spg.list_protocol_segments(pdf_bytes)
        for pu in protos:
            lo, hi = pu.get("pages") or (1, 1)
            label = (pu.get("label") or "").lower()
            if "amendment" in label:
                dtype = "PROTOCOL_AMENDMENT"
            elif pu.get("kind") == "study":
                dtype = "CLINICAL_PROTOCOL"
            else:
                dtype = "CLINICAL_PROTOCOL" if "version" in label else "PROTOCOL_AMENDMENT"
            comp = DocumentComponent(
                component_id=_next_id(),
                document_type=dtype,
                physical_page_start=int(lo),
                physical_page_end=int(hi),
                protocol_number=pu.get("protocol_number") or "",
                version=re.sub(r"(?i)^version\s+", "", label).strip() or label,
                boundary_evidence=[f"protocol_segment:{label}", f"pages:{lo}-{hi}"],
            )
            try:
                import fitz
                doc = fitz.open(stream=pdf_bytes, filetype="pdf")
                win = "\n".join(
                    (doc[p].get_text("text") or "") for p in range(max(0, lo - 1), min(hi, doc.page_count))
                )
                doc.close()
                if _EU_ONLY_RE.search(win):
                    comp.regional_applicability = "EU-only (detected in text — verify)"
                    comp.boundary_evidence.append("signal:EU_only_language")
                dm = _DATE_RE.search(win[:2500])
                if dm:
                    comp.document_date = f"{dm.group(1)} {dm.group(2).title()} {dm.group(3)}"
            except Exception as _csr_exc:
                swallow(_csr_exc, "document_boundary_detector")
            components.append(comp)

        # --- SAP segments
        for seg in spg.list_sap_segments(pdf_bytes):
            lo, hi = seg["pages"]
            comp = DocumentComponent(
                component_id=_next_id(),
                document_type="STATISTICAL_ANALYSIS_PLAN",
                physical_page_start=lo,
                physical_page_end=hi,
                protocol_number=seg.get("protocol_number") or "",
                version=seg.get("label", "SAP"),
                boundary_evidence=[f"sap_segment:{seg.get('label')}", f"pages:{lo}-{hi}"],
            )
            try:
                import fitz
                doc = fitz.open(stream=pdf_bytes, filetype="pdf")
                head = "\n".join(
                    (doc[p].get_text("text") or "").splitlines()[:15]
                    for p in range(lo - 1, min(lo + 2, doc.page_count))
                )
                doc.close()
                bm = _SAP_BASED_ON_RE.search(head)
                if bm:
                    comp.supporting_evidence.append(
                        f"SAP states based on Protocol Amendment {bm.group(1)}"
                        + (f" ({bm.group(2)})" if bm.lastindex and bm.group(2) else "")
                    )
                dm = _DATE_RE.search(head)
                if dm:
                    comp.document_date = f"{dm.group(1)} {dm.group(2).title()} {dm.group(3)}"
            except Exception as _csr_exc:
                swallow(_csr_exc, "document_boundary_detector")
            components.append(comp)

        # --- TLF / supplementary blocks (may include published appendix)
        for seg in spg.list_tlf_segments(pdf_bytes):
            lo, hi = seg["pages"]
            label = seg.get("label") or ""
            dtype = "SUPPLEMENTARY_APPENDIX" if "supplementary" in label.lower() else "TLF_PACKAGE"
            # Publication / Lancet signals in block
            try:
                import fitz
                doc = fitz.open(stream=pdf_bytes, filetype="pdf")
                blob = "\n".join((doc[p].get_text("text") or "") for p in range(lo - 1, min(hi, doc.page_count)))
                doc.close()
                if re.search(r"(?i)lancet|doi\.org|published|2026", blob):
                    dtype = "SUPPLEMENTARY_APPENDIX"
                    comp_ev = ["signal:publication_supplement"]
                else:
                    comp_ev = ["signal:tlf_region"]
            except Exception:
                blob, comp_ev = "", ["signal:tlf_region"]
            components.append(DocumentComponent(
                component_id=_next_id(),
                document_type=dtype,
                physical_page_start=lo,
                physical_page_end=hi,
                document_title=label[:120],
                boundary_evidence=comp_ev + [f"pages:{lo}-{hi}"],
            ))

        # --- Front matter before first protocol (if any)
        if protos:
            first_lo = int(protos[0]["pages"][0])
            if first_lo > 5:
                components.insert(0, DocumentComponent(
                    component_id=_next_id(),
                    document_type="REFERENCE_DOCUMENT",
                    physical_page_start=1,
                    physical_page_end=first_lo - 1,
                    document_title="Front matter / cover / supplement (pre-protocol)",
                    boundary_evidence=[f"pages:1-{first_lo - 1}", "signal:before_first_protocol"],
                    validation_status="PENDING",
                ))

        try:
            import fitz
            n = fitz.open(stream=pdf_bytes, filetype="pdf").page_count
        except Exception:
            n = 0

        return DocumentBoundariesReport(
            source_document_id=source_document_id,
            source_hash=source_hash,
            page_count=n,
            components=components,
        )
