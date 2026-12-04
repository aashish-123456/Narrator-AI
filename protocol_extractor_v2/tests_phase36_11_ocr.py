"""Page-level OCR state. Does not call extract_pdf or a vision model."""
from __future__ import annotations

import hashlib
import sys
import time
from pathlib import Path

import csr_extraction_supervisor as supervisor
import csr_page_extraction as ocr
import fitz

ROOT = Path(__file__).resolve().parent
ELCA_DB = ROOT / "oncology_phase36_6_acceptance" / "pipeline_library" / "pip.sqlite"
TRANSCRIPT = ROOT / "oncology_phase36_9_acceptance" / "page3_ocr" / "page3.txt"
BRIDGE = ROOT / "pip_bridge.py"
BRIDGE_HASH = "249979d2d585537ee4837b5cf46062a79b83b7000e9c388df91f3a3bcf560cec"
PDF = ROOT / "phase36_10_acceptance" / "synthetic_csr" / "SYN-P3610_b.pdf"


def _page(number, kind, regions, pending=0):
    return {
        "page_number": number,
        "kind": kind,
        "text_regions": regions,
        "pending_regions": pending,
        "library_coverage_pct": 0,
        "library_status": "pending",
    }


def test_native_scanned_and_mixed_pages_stay_distinct():
    native = ROOT / "phase36_11_acceptance" / "_tmp_native.pdf"
    scanned = ROOT / "phase36_11_acceptance" / "_tmp_scanned.pdf"
    native.parent.mkdir(parents=True, exist_ok=True)
    document = fitz.open()
    document.new_page().insert_text((72, 72), "Protocol Number: SYN-P369-8801. This native page has a text layer for the check.")
    native.write_bytes(document.tobytes())
    document.close()
    blank = fitz.open()
    blank.new_page()
    scanned.write_bytes(blank.tobytes())
    blank.close()
    native_doc = fitz.open(native)
    scanned_doc = fitz.open(scanned)
    assert len(native_doc[0].get_text("text").strip()) > 60
    assert scanned_doc[0].get_text("text").strip() == ""
    native_doc.close()
    scanned_doc.close()
    ocr_page = ocr.record_ocr_page(
        source_sha256="abc", document_id="doc", page_number=2, transcript="Page two Pa? transcript.",
        engine="tesseract", engine_version="test", method="image_to_string", native_chars=0,
    )
    pages = [
        {**_page(1, "native", 4), "outcome": ocr.page_outcome(_page(1, "native", 4), {})},
        {**_page(2, "scanned", 0), "outcome": ocr.page_outcome(_page(2, "scanned", 0), {2: ocr_page})},
        {**_page(3, "native", 0), "outcome": ocr.page_outcome(_page(3, "native", 0), {})},
    ]
    assert pages[0]["outcome"] == ocr.NATIVE
    assert pages[1]["outcome"] == ocr.OCR_REVIEW
    assert pages[2]["outcome"] == ocr.NOT_PROCESSED
    counted = ocr.coverage(pages)
    assert counted["coverage_pct"] == 33.33
    assert counted["recorded_pages"] == 2
    assert ocr.document_state(pages, library_status="processing", pending_regions=1) == ocr.PARTIAL
    print("PASS test_native_scanned_and_mixed_pages_stay_distinct")


def test_illegible_ocr_and_ocr_failure_keep_warnings():
    transcript = "Signature Pa? cia\nlalso agree to comply\n"
    record = ocr.record_ocr_page(
        source_sha256="abc", document_id="doc", page_number=3, transcript=transcript,
        engine="tesseract", engine_version="5.4.0", method="image_to_string", native_chars=0,
    )
    assert record["transcript"] == transcript
    assert record["status"] == ocr.OCR_REVIEW
    assert record["native_text_replaced"] is False
    assert any("?" in item for item in record["warnings"])
    failed = ocr.record_ocr_page(
        source_sha256="abc", document_id="doc", page_number=4, transcript="",
        engine="tesseract", engine_version="5.4.0", method="image_to_string", native_chars=0,
        failed=True, error="tesseract exited",
    )
    assert failed["status"] == ocr.FAILED
    assert failed["transcript"] == ""
    assert failed["accepted_for_population"] is False
    print("PASS test_illegible_ocr_and_ocr_failure_keep_warnings")


def test_worker_crash_is_not_a_completed_document():
    tmp = ROOT / "phase36_11_acceptance" / "_tmp_crash"
    if tmp.exists():
        for child in tmp.rglob("*"):
            if child.is_file():
                child.unlink()
    tmp.mkdir(parents=True, exist_ok=True)
    script = tmp / "crash.py"
    script.write_text("import sys\nsys.exit(3)\n", encoding="utf-8")
    source = tmp / "source.bin"
    source.write_bytes(b"synthetic-crash-source")
    store = supervisor.JobStore(tmp / "jobs")
    job = store.submit(source, [sys.executable, str(script)], deadline_seconds=30)
    current = job
    for _ in range(20):
        current = store.poll(job["job_id"])
        if current["state"] != "RUNNING":
            break
        time.sleep(0.2)
    assert current["state"] == "EXTRACTION_FAILED"
    assert current["failure_class"] == "worker_crash"
    assert current["library_visible_as_complete"] is False
    print("PASS test_worker_crash_is_not_a_completed_document")


def test_one_finished_page_does_not_complete_the_document():
    pages = [
        {"outcome": ocr.NATIVE},
        {"outcome": ocr.OCR_REVIEW},
        {"outcome": ocr.NOT_PROCESSED},
    ]
    counted = ocr.coverage(pages)
    assert counted["coverage_pct"] != 100
    assert counted["coverage_pct"] != 0
    assert ocr.document_state(pages, library_status="processing", pending_regions=3) == ocr.PARTIAL
    print("PASS test_one_finished_page_does_not_complete_the_document")


def test_elca_page3_is_recorded_and_the_library_stays_incomplete():
    if not ELCA_DB.exists() or not TRANSCRIPT.exists():
        raise AssertionError("ELCA library or page-3 transcript is missing")
    before = ELCA_DB.read_bytes()
    library = ocr.read_library(ELCA_DB, "coronary artery disease.pdf")
    transcript = TRANSCRIPT.read_text(encoding="utf-8")
    record = ocr.record_ocr_page(
        source_sha256=library["file_hash"],
        document_id=library["document_id"],
        page_number=3,
        transcript=transcript,
        engine="tesseract",
        engine_version="5.4.0",
        method="image_to_string",
        native_chars=0,
    )
    view = ocr.posture(library, [record])
    page3 = next(page for page in view["pages"] if page["page_number"] == 3)
    assert library["library_status"] == "processing"
    assert library["pipeline_coverage_pct"] == 0
    assert record["text_length"] == len(transcript)
    assert len(transcript.strip()) == 1485
    assert page3["outcome"] == ocr.OCR_REVIEW
    assert view["document_state"] == ocr.PARTIAL
    assert view["coverage"]["coverage_pct"] not in {0, 100}
    assert view["library_row_changed"] is False
    assert view["populated"] is False
    assert ELCA_DB.read_bytes() == before
    assert hashlib.sha256(BRIDGE.read_bytes()).hexdigest() == BRIDGE_HASH
    print("PASS test_elca_page3_is_recorded_and_the_library_stays_incomplete")


def test_synthetic_pdf_regression_still_holds():
    if not PDF.exists():
        raise AssertionError(f"missing synthetic PDF: {PDF}")
    document = fitz.open(PDF)
    text = "\n".join(page.get_text("text") for page in document)
    document.close()
    assert "SYN-P369-8801" in text
    assert "Draft, not approved." in text
    assert "1/10 (10.0%)" in text
    assert "ELCA-1016" not in text
    assert "A-101-WART-303" not in text
    print("PASS test_synthetic_pdf_regression_still_holds")


def _main():
    tests = [
        test_native_scanned_and_mixed_pages_stay_distinct,
        test_illegible_ocr_and_ocr_failure_keep_warnings,
        test_worker_crash_is_not_a_completed_document,
        test_one_finished_page_does_not_complete_the_document,
        test_elca_page3_is_recorded_and_the_library_stays_incomplete,
        test_synthetic_pdf_regression_still_holds,
    ]
    failed = 0
    for test in tests:
        try:
            test()
        except Exception as exc:
            failed += 1
            print("FAIL", test.__name__, type(exc).__name__, exc)
    print(f"{len(tests) - failed} passed, {failed} failed, {len(tests)} total")
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    _main()
