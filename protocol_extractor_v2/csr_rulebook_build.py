"""Build a CSR with the Zuality rulebook engine (not fill_template).

QC1-5 can pass automatically. That is a composition check only.
POPULATED and accepted_for_population stay false. No reviewer identity is invented.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

TOOL = Path(__file__).resolve().parent / "csr_tool"
if str(TOOL) not in sys.path:
    sys.path.insert(0, str(TOOL))

ORIGINAL_TEMPLATE = Path(r"C:\Users\aashish\Downloads\Clinical_Study_Report_template_Version 2.0.doc")
ORIGINAL_TEMPLATE_HASH = "c2434c646ca4441b06bb0735ead8d1a00e85da8d3fc3bf782dc8f0747875dd77"
MED1_DIR = TOOL / "studies" / "MED1-202201"
POPPLER_BIN = Path(
    r"C:\Users\aashish\AppData\Local\Microsoft\WinGet\Packages"
    r"\oschwartz10612.Poppler_Microsoft.Winget.Source_8wekyb3d8bbwe"
    r"\poppler-25.07.0\Library\bin"
)


def _ensure_poppler() -> None:
    if POPPLER_BIN.is_dir():
        os.environ["PATH"] = str(POPPLER_BIN) + os.pathsep + os.environ.get("PATH", "")


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def ensure_disposable_template() -> Path:
    dest = TOOL / "_disposable_template.docx"
    if dest.is_file() and dest.stat().st_size > 10000:
        return dest
    if not ORIGINAL_TEMPLATE.is_file():
        raise FileNotFoundError(f"CSR template not found: {ORIGINAL_TEMPLATE}")
    before = file_sha256(ORIGINAL_TEMPLATE)
    import win32com.client
    word = win32com.client.Dispatch("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    document = word.Documents.Open(str(ORIGINAL_TEMPLATE), ReadOnly=True)
    document.SaveAs2(str(dest), FileFormat=12)
    document.Close(False)
    word.Quit()
    after = file_sha256(ORIGINAL_TEMPLATE)
    if before != after or after != ORIGINAL_TEMPLATE_HASH:
        raise RuntimeError("Original CSR template hash changed; disposable copy aborted.")
    return dest


def detect_study_id(protocol_bytes: bytes, filename: str = "") -> str:
    text = ""
    try:
        import fitz
        document = fitz.open(stream=protocol_bytes, filetype="pdf")
        text = "\n".join((page.get_text("text") or "") for page in document[:8])
        document.close()
    except Exception:
        text = protocol_bytes[:20000].decode("latin-1", errors="ignore")
    blob = f"{filename}\n{text}"
    if "MED1-202201" in blob or "CADLY" in blob.upper():
        return "MED1-202201"
    return ""


def med1_pack() -> dict:
    llm_path = MED1_DIR / "llm_outputs.json"
    tlf_path = MED1_DIR / "tlf_structured.json"
    derived = MED1_DIR / "derived_values.json"
    return {
        "llm": json.loads(llm_path.read_text(encoding="utf-8")) if llm_path.is_file() else {},
        "tlf_structured": json.loads(tlf_path.read_text(encoding="utf-8")) if tlf_path.is_file() else {},
        "derived": str(derived) if derived.is_file() else None,
        "used_worked_example": llm_path.is_file(),
    }


CONDUCT_FIELDS = [
    ("sponsor", "Legal sponsor"),
    ("report_date", "Report date (YYYY-MM-DD)"),
    ("fpfv", "First patient first visit (YYYY-MM-DD)"),
    ("lplv", "Last patient last visit (YYYY-MM-DD)"),
    ("medical_officer", "Medical officer"),
    ("sponsor_signatory", "Sponsor signatory"),
    ("therapeutic_area", "§7.1 heading (e.g. CORONARY ARTERY DISEASE)"),
    ("registry_nct", "Registry ID (NCT… or DRKS…)"),
    ("registry_other", "Other registry / competent authority reference"),
    ("ethics_sites", "Ethics committees / sites (semicolon-separated)"),
    ("ethics_summary", "Ethics approvals (one line per site: committee, date, protocol version)"),
    ("regulatory_summary", "Regulatory approvals (one line per authority: country, date, reference)"),
]


def production_status(local_llm=None) -> dict:
    import csr_evidence_coverage as coverage
    import csr_rulebook_llm as local

    ok, detail = local.local_endpoint_ok()
    info = local_llm or {}
    oidc = coverage.oidc_readiness()
    if oidc.get("production_ready"):
        oidc_label = "PRODUCTION_READY"
    elif oidc.get("operational"):
        oidc_label = "CONFIGURED"
    else:
        oidc_label = oidc.get("production_reason") or "BLOCKED_NOT_CONFIGURED"
    pop_reason = (
        "POPULATED stays false until an authenticated reviewer accepts the exact content version."
    )
    if oidc.get("operational"):
        auth_note = (
            "Streamlit OIDC settings are present. "
            + ("Production HTTPS/issuer checks passed. " if oidc.get("production_ready") else "Production HTTPS/issuer checks are not complete (local HTTP IdP is OK for dev). ")
        )
    else:
        auth_note = "OIDC is not operational. " + (oidc.get("blocker") or "Configure [auth] in .streamlit/secrets.toml.")
    return {
        "generation_path": "rulebook",
        "local_llm_available": ok if info.get("available") is None else bool(info.get("available")),
        "local_llm_detail": info.get("detail") or detail,
        "oidc": oidc_label,
        "oidc_detail": oidc,
        "populated": False,
        "accepted_for_population": False,
        "production_ready": bool(oidc.get("production_ready")),
        "reason": f"CSR generation uses the rulebook engine. {auth_note}{pop_reason}",
    }


def qc_approval(summary: dict) -> dict:
    hard = sum(int(summary.get(code, 0) or 0) for code in ("QC1", "QC2", "QC3", "QC4", "QC5"))
    gaps = int(summary.get("QC6", 0) or 0)
    if hard:
        status = "QC_FAILED"
        automatic = False
        reason = "QC1-5 findings are present. The draft is not QC-approved."
    elif gaps:
        status = "QC_PASSED_WITH_GAPS"
        automatic = True
        reason = (
            "QC1-5 are clean. Open gaps (QC6) remain as [DATA REQUIRED] / [PENDING]. "
            "This is automatic QC approval of composition only."
        )
    else:
        status = "QC_PASSED"
        automatic = True
        reason = "QC1-5 are clean and no QC6 gaps were listed. This is automatic QC approval of composition only."
    return {
        "automatic_qc_approval": automatic,
        "qc_status": status,
        "populated": False,
        "accepted_for_population": False,
        "reason": reason + " POPULATED requires an authenticated reviewer on this exact content version.",
    }


def _write_pdf(docx_path: Path, pdf_path: Path) -> Path | None:
    try:
        import win32com.client
        word = win32com.client.Dispatch("Word.Application")
        word.Visible = False
        word.DisplayAlerts = 0
        opened = word.Documents.Open(str(docx_path), ReadOnly=True)
        opened.SaveAs2(str(pdf_path), FileFormat=17)
        opened.Close(False)
        word.Quit()
        return pdf_path
    except Exception:
        return None


def build_rulebook_csr(*, protocol_bytes, protocol_name="protocol.pdf",
                       tlf_docs=None, sap_bytes=None, sap_name="sap.pdf",
                       out_dir, name="CSR", manual_fill=None, metadata=None) -> dict:
    """Run the rulebook engine on uploaded PDFs. Does not set POPULATED."""
    if not protocol_bytes:
        raise ValueError("A protocol PDF is required.")
    _ensure_poppler()
    work = Path(out_dir)
    work.mkdir(parents=True, exist_ok=True)
    proto_path = work / "protocol.pdf"
    proto_path.write_bytes(protocol_bytes)
    tlf_paths = []
    for i, item in enumerate(tlf_docs or []):
        raw = item.get("bytes")
        if not raw:
            continue
        dest = work / f"tlf_{i + 1}.pdf"
        dest.write_bytes(raw)
        tlf_paths.append(dest)
    sap_path = None
    if sap_bytes:
        sap_path = work / "sap.pdf"
        sap_path.write_bytes(sap_bytes)

    study_id = detect_study_id(protocol_bytes, protocol_name)
    pack = med1_pack() if study_id == "MED1-202201" else {
        "llm": {}, "tlf_structured": {}, "derived": None, "used_worked_example": False,
    }
    template = ensure_disposable_template()
    before = file_sha256(ORIGINAL_TEMPLATE) if ORIGINAL_TEMPLATE.is_file() else ""

    import csr_engine
    import csr_qc
    import tlf_structure
    import csr_rulebook_llm as local_llm

    prepared = csr_engine.prepare(
        TOOL / "csr_rulebook.json", proto_path,
        sap_path=sap_path, tlf_paths=tlf_paths, metadata=metadata or {},
    )
    laid_out = tlf_structure.structure_tlfs(prepared["tlfs"])
    tlf_struct = tlf_structure.overlay(laid_out, pack.get("tlf_structured") or {})
    llm = dict(pack.get("llm") or {})
    drafted = local_llm.draft_missing_sections(
        prepared["rulebook"], prepared["plan"], prepared["docs"],
        prepared["tlfs"], llm, csr_engine.find_block,
    )
    if drafted.get("llm"):
        llm = drafted["llm"]
    # Generate G13 table summaries for TLFs that lack one
    table_summaries = local_llm.generate_table_summaries(prepared["tlfs"], tlf_struct)
    for tid, summ in (table_summaries or {}).items():
        if tid in tlf_struct:
            tlf_struct[tid]["summary"] = summ
        else:
            tlf_struct[tid] = {"summary": summ}
    if metadata:
        fields = dict(llm.get("_fields") or {})
        for key, value in metadata.items():
            if str(value or "").strip():
                fields[key] = str(value).strip()
        llm["_fields"] = fields

    engine = csr_engine.run_engine(
        TOOL / "csr_rulebook.json",
        template,
        proto_path,
        work,
        sap_path=sap_path,
        tlf_paths=tlf_paths,
        metadata=metadata or {},
        llm=llm,
        tlf_structured=tlf_struct,
        name=name,
        manual_fill=manual_fill or {},
        prepared=prepared,
    )
    engine["tlf_structured_count"] = len(tlf_struct)
    engine["local_llm"] = {
        "available": drafted.get("available"),
        "detail": drafted.get("detail"),
        "drafted": drafted.get("drafted") or [],
        "skipped": drafted.get("skipped") or [],
    }
    qc = csr_qc.run_qc(
        engine["docx"],
        TOOL / "csr_rulebook.json",
        tlf_paths[0] if tlf_paths else None,
        pack["derived"],
    )
    approval = qc_approval(qc.get("summary") or {})
    pdf = _write_pdf(Path(engine["docx"]), work / f"{name}.pdf")
    after = file_sha256(ORIGINAL_TEMPLATE) if ORIGINAL_TEMPLATE.is_file() else ""
    report = {
        **engine,
        "pdf": str(pdf) if pdf else None,
        "study_id": study_id,
        "engine": "csr_rulebook_v2",
        "used_worked_example": pack["used_worked_example"],
        "qc": qc,
        **approval,
        "template_unchanged": before == after == ORIGINAL_TEMPLATE_HASH,
        "content_complete": False,
        "production": production_status(engine.get("local_llm")),
    }
    (work / "build_report.json").write_text(json.dumps({
        k: v for k, v in report.items() if k != "qc"
    } | {"qc_summary": qc.get("summary")}, indent=2), encoding="utf-8")
    return report
