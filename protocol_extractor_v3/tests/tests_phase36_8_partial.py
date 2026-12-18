"""Phase 36.8 partial-extract and timeout facts. Does not call extract_pdf or a model."""
from __future__ import annotations

import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB = ROOT / "oncology_phase36_6_acceptance" / "pipeline_library" / "pip.sqlite"


def test_partial_cad_row_stays_processing_with_zero_coverage():
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    status, coverage, completed = con.execute(
        "select status, coverage_pct, completed_at from documents where filename=?",
        ("coronary artery disease.pdf",),
    ).fetchone()
    agents = dict(con.execute(
        "select r.extracting_agent || '|' || r.status, count(*) from regions r "
        "join pages p on p.id=r.page_id join documents d on d.id=p.document_id "
        "where d.filename=? group by 1",
        ("coronary artery disease.pdf",),
    ))
    ran = [row[0] for row in con.execute(
        "select agent from agent_runs ar join documents d on d.id=ar.document_id "
        "where d.filename=?",
        ("coronary artery disease.pdf",),
    )]
    con.close()
    assert status == "processing"
    assert coverage == 0.0
    assert completed is None
    assert agents["TextExtractor|extracted"] == 1196
    assert agents["OCRConsensus|failed"] == 1
    assert "CoverageValidator" not in ran
    assert "TableIntelligence" not in ran


def test_configured_ollama_timeout_is_one_request_budget():
    import sys
    sys.path.insert(0, str(ROOT.parent / "pip-platform" / "apps" / "api"))
    from pip_api.config import get_settings

    assert get_settings().ollama_timeout_seconds == 600


def _main() -> None:
    tests = [
        test_partial_cad_row_stays_processing_with_zero_coverage,
        test_configured_ollama_timeout_is_one_request_budget,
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
