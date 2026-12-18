"""CSR Composer widgets: rulebook path, conduct form, write panel. No POPULATED."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ISO = ROOT / "phase_prod_ui" / "apptest"
ISO.mkdir(parents=True, exist_ok=True)
os.environ["DATABASE_URL"] = "sqlite:///" + ISO.joinpath("pip.sqlite").as_posix()
os.environ["CSR_EVIDENCE_DB"] = str(ISO / "csr_evidence.sqlite")
os.environ["CSR_ENFORCE_STUDY_PACKAGE"] = "0"
os.environ["CSR_USE_POPULATION_MAP"] = "0"
os.environ["CSR_POST_EXTRACTION_USE_LLM"] = "0"
os.environ.pop("OLLAMA_API_KEY", None)
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "pip-platform" / "apps" / "api"))


def test_app_csr_nav_has_production_controls():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(ROOT / "protocol_extractor.py"), default_timeout=120)
    at.query_params["nav"] = "csr"
    at.run()
    if list(at.exception):
        raise AssertionError(list(at.exception))

    captions = " ".join(c.value for c in at.caption)
    buttons = [b.label for b in at.button]
    assert "rulebook" in captions.lower() or "Generation: rulebook" in captions
    assert "POPULATED: False" in captions or "POPULATED: false" in captions.lower()
    assert "OIDC:" in captions
    assert "Build CSR" in buttons
    assert "Save conduct metadata" in buttons
    assert any("Write empty sections" in (e.label or "") for e in at.expander)
    build = next(b for b in at.button if b.label == "Build CSR")
    assert build.disabled is True
    save = next(b for b in at.button if b.label == "Save conduct metadata")
    save.click().run()
    if list(at.exception):
        raise AssertionError(list(at.exception))


def _main():
    try:
        test_app_csr_nav_has_production_controls()
        print("PASS test_app_csr_nav_has_production_controls")
        print("OK 1/1")
    except Exception as exc:
        print(f"FAIL test_app_csr_nav_has_production_controls: {type(exc).__name__}: {exc}")
        raise SystemExit(1)


if __name__ == "__main__":
    _main()
