"""Phase 36.7 package isolation. Does not call extract_pdf."""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import fitz

import study_package_gate as gate
import tests_regression as regression

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "oncology_phase36_6_acceptance" / "sources"
DB = ROOT / "oncology_phase36_6_acceptance" / "pipeline_library" / "pip.sqlite"
FILES = {
    "protocol": SRC / "coronary artery disease.pdf",
    "tlf": SRC / "Tables and figures.pdf",
    "sap": SRC / "SAP_002(Common Warts).pdf",
}


def _loaded(path: Path):
    data = path.read_bytes()
    doc = fitz.open(stream=data, filetype="pdf")
    pages = []
    for index, page in enumerate(doc, start=1):
        pages.append(type("P", (), {"number": index, "regions": [type("R", (), {"text": page.get_text() or ""})()]})())
    doc.close()
    return type("E", (), {"filename": path.name, "pages": pages, "pdf_bytes": data})()


def _package():
    return [
        {"kind": role, "name": path.name, "result": _loaded(path)}
        for role, path in FILES.items()
    ]


def test_real_mixed_package_is_invalid():
    assessment = gate.assess_package(_package(), required_types=("sap", "tlf"))
    by_name = {item.filename: item for item in assessment.documents}
    assert assessment.package_status == gate.INVALID
    assert assessment.can_generate()[0] is False
    assert by_name["Tables and figures.pdf"].identity_status == gate.FOREIGN
    assert by_name["SAP_002(Common Warts).pdf"].identity_status == gate.FOREIGN
    assert "A-101-WART-303" in " ".join(by_name["SAP_002(Common Warts).pdf"].study_id_candidates)
    assert "Tables and figures.pdf" in assessment.can_generate()[1]
    assert all(item["status"] == gate.FOREIGN for item in assessment.quarantine)


def test_protocol_colon_label_is_not_unknown():
    canon = gate.canonical_fingerprint(regression._doc("protocol", "p.pdf", regression._PROTO_ELCA)["result"])
    sap = regression._doc("sap", "sap.pdf", "Statistical Analysis Plan\nProtocol: A-101-WART-303\n")
    found = gate.classify_document(canon, sap["result"], source_type="SAP", document_id="sap", filename="sap.pdf")
    assert found.identity_status == gate.FOREIGN
    assert found.identity_status != gate.MATCH


def test_protocol_only_package_cannot_generate():
    assessment = gate.assess_package([_package()[0]], required_types=("sap",))
    assert assessment.package_status == gate.INCOMPLETE
    assert assessment.can_generate()[0] is False


def test_enforced_export_blocks_before_a_document_is_written(tmp_path=None):
    import csr_export

    docs = [
        regression._doc("protocol", "proto.pdf", regression._PROTO_ELCA),
        regression._doc("sap", "sap.pdf", "Statistical Analysis Plan\nProtocol: A-101-WART-303\n"),
        regression._doc("tlf", "tables.pdf", regression._TLF_FOREIGN),
    ]
    os.environ["CSR_ENFORCE_STUDY_PACKAGE"] = "1"
    try:
        csr_export.fill_template("TEMPLATE_UNUSED", None, [], "x", ".", package_docs=docs)
    except csr_export.StudyPackageBlocked as exc:
        assert "INVALID" in str(exc)
    else:
        raise AssertionError("enforced gate did not block the mixed package")
    finally:
        os.environ.pop("CSR_ENFORCE_STUDY_PACKAGE", None)


def test_incomplete_cad_extract_is_not_library_ready():
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    status, coverage = con.execute(
        "select status, coverage_pct from documents where filename=?",
        ("coronary artery disease.pdf",),
    ).fetchone()
    con.close()
    assert status == "processing", status
    assert coverage == 0.0
    import subprocess
    import sys

    code = (
        "import os\n"
        "os.environ['DATABASE_URL']=os.environ['P37_DB']\n"
        "os.environ['STORAGE_ROOT']=os.environ['P37_STORAGE']\n"
        "os.environ['CSR_LLM_ROUTING']='local'\n"
        "os.environ.pop('OLLAMA_API_KEY', None)\n"
        "from pip_bridge import list_library\n"
        "names={row['filename'] for row in list_library()}\n"
        "raise SystemExit(0 if 'coronary artery disease.pdf' not in names else 2)\n"
    )
    env = os.environ.copy()
    env["P37_DB"] = "sqlite:///" + DB.as_posix()
    env["P37_STORAGE"] = str(DB.parent / "objects")
    env["CSR_LLM_ROUTING"] = "local"
    env.pop("OLLAMA_API_KEY", None)
    completed = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT), env=env, capture_output=True, text=True)
    assert completed.returncode == 0, completed.stderr[-500:]


def _main() -> None:
    tests = [
        test_real_mixed_package_is_invalid,
        test_protocol_colon_label_is_not_unknown,
        test_protocol_only_package_cannot_generate,
        test_enforced_export_blocks_before_a_document_is_written,
        test_incomplete_cad_extract_is_not_library_ready,
    ]
    failed = 0
    for test in tests:
        try:
            test()
            print("PASS", test.__name__)
        except Exception as exc:
            failed += 1
            print("FAIL", test.__name__, type(exc).__name__, exc)
    print(f"{len(tests) - failed} passed, {failed} failed, {len(tests)} total")
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    _main()
