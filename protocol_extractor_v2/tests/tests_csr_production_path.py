"""Production generation path: generic TLF, local LLM gate, no POPULATED."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "csr_tool"))


def test_structure_tlfs_any_tables():
    import csr_tool.tlf_structure as tlf_structure
    from csr_tool.csr_engine import TLF

    t = TLF("Table 1", "Baseline characteristics", 1, [
        "                  Arm A     Arm B",
        "Age, years        65        62",
        "Male, n (%)       10 (50)   12 (60)",
    ])
    out = tlf_structure.structure_tlfs([t])
    assert "Table 1" in out
    assert out["Table 1"]["n_cols"] >= 2
    assert out["Table 1"]["n_rows"] >= 1


def test_overlay_verified_wins():
    import csr_tool.tlf_structure as tlf_structure
    base = {"Table 1": {"title": "parsed", "n_cols": 2, "n_rows": 1, "columns": ["A", "B"], "rows": [["1", "2"]]}}
    verified = {"Table 1": {"title": "verified", "n_cols": 3, "columns": ["A", "B", "C"], "rows": [["1", "2", "3"]]}}
    out = tlf_structure.overlay(base, verified)
    assert out["Table 1"]["title"] == "verified"
    assert out["Table 1"]["n_cols"] == 3


def test_local_llm_refuses_hosted():
    import csr_rulebook_llm as llm
    import os
    old = os.environ.get("CSR_LOCAL_LLM_URL")
    os.environ["CSR_LOCAL_LLM_URL"] = "https://ollama.com/api/generate"
    ok, detail = llm.local_endpoint_ok()
    if old is None:
        os.environ.pop("CSR_LOCAL_LLM_URL", None)
    else:
        os.environ["CSR_LOCAL_LLM_URL"] = old
    assert ok is False
    assert "hosted" in detail.lower() or "refused" in detail.lower()


def test_production_status_never_populated():
    import csr_rulebook_build as b
    st = b.production_status()
    assert st["generation_path"] == "rulebook"
    assert st["populated"] is False
    assert st["accepted_for_population"] is False
    assert st["production_ready"] is False
    assert st["oidc"] in ("BLOCKED_NOT_CONFIGURED", "CONFIGURED", "PRODUCTION_READY")


def test_qc_approval_does_not_populate():
    import csr_rulebook_build as b
    ok = b.qc_approval({"QC1": 0, "QC2": 0, "QC3": 0, "QC4": 0, "QC5": 0, "QC6": 0})
    fail = b.qc_approval({"QC1": 1, "QC2": 0, "QC3": 0, "QC4": 0, "QC5": 0, "QC6": 0})
    assert ok["automatic_qc_approval"] is True
    assert ok["populated"] is False
    assert fail["automatic_qc_approval"] is False
    assert fail["populated"] is False


def test_build_wires_prepare_and_structure():
    import inspect
    import csr_rulebook_build as b
    src = inspect.getsource(b.build_rulebook_csr)
    assert "csr_engine.prepare" in src
    assert "structure_tlfs" in src
    assert "draft_missing_sections" in src
    assert "fill_template" not in src
    assert "production_status" in src


def test_prepare_exists():
    import csr_engine
    assert callable(csr_engine.prepare)
    assert callable(csr_engine.run_engine)


def test_draft_skips_existing_pack():
    import csr_rulebook_llm as llm
    called = []
    old_ok, old_gen = llm.local_endpoint_ok, llm._generate
    llm.local_endpoint_ok = lambda: (True, "gemma4:latest")
    llm._generate = lambda prompt: called.append(prompt) or '{"section":"9.2","items":["invented"]}'
    try:
        rulebook = {
            "sections": [{"id": "9.2", "output": {"llm": True}, "template_heading": "X"}],
            "prompts": {},
        }
        out = llm.draft_missing_sections(
            rulebook, {"9.2": {"hits": [{"doc": "PROTOCOL", "num": "1"}]}},
            {"PROTOCOL": []}, [], {"9.2": ["already from pack"]}, lambda *a: None,
        )
        assert called == []
        assert out["llm"]["9.2"] == ["already from pack"]
        assert out["drafted"] == []
    finally:
        llm.local_endpoint_ok, llm._generate = old_ok, old_gen


def test_draft_fills_absent_section():
    import csr_rulebook_llm as llm
    old_ok, old_gen = llm.local_endpoint_ok, llm._generate

    class Block:
        text = "The trial was randomised and open-label."
        ref = "PROTOCOL 9.1"

    llm.local_endpoint_ok = lambda: (True, "gemma4:latest")
    llm._generate = lambda prompt: '{"section":"9.2","items":["The trial was randomised and open-label."]}'
    try:
        rulebook = {
            "sections": [{"id": "9.2", "output": {"llm": True, "prompt_id": "METHODS_REWRITE"}, "template_heading": "X", "purpose": ""}],
            "prompts": {"METHODS_REWRITE": "heading={heading} purpose={purpose} max={max_words} title={title}"},
        }
        out = llm.draft_missing_sections(
            rulebook, {"9.2": {"hits": [{"doc": "PROTOCOL", "num": "9.1"}]}},
            {"PROTOCOL": []}, [], {}, lambda docs, doc, num: Block(),
        )
        assert out["drafted"] == ["9.2"]
        assert out["llm"]["9.2"] == ["The trial was randomised and open-label."]
    finally:
        llm.local_endpoint_ok, llm._generate = old_ok, old_gen


def _main():
    tests = [
        test_structure_tlfs_any_tables,
        test_overlay_verified_wins,
        test_local_llm_refuses_hosted,
        test_production_status_never_populated,
        test_qc_approval_does_not_populate,
        test_prepare_exists,
        test_build_wires_prepare_and_structure,
        test_draft_skips_existing_pack,
        test_draft_fills_absent_section,
    ]
    failed = 0
    for fn in tests:
        try:
            fn()
            print(f"PASS {fn.__name__}")
        except Exception as e:
            failed += 1
            print(f"FAIL {fn.__name__}: {e}")
    if failed:
        raise SystemExit(1)
    print(f"OK {len(tests)}/{len(tests)}")


if __name__ == "__main__":
    _main()
