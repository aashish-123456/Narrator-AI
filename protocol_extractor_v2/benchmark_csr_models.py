"""Compare CSR LLM population quality across Ollama models (§1, §2, sample §4/TLF/§10).

Usage (from protocol_extractor_v2, with repo .env / OLLAMA_API_KEY set):
  python benchmark_csr_models.py
  python benchmark_csr_models.py --models gemma4:31b gpt-oss:20b

Writes: CSR_MODEL_BENCHMARK.md and CSR_MODEL_BENCHMARK.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from csr_exc import swallow

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

PATHS = {
    "protocol": Path(r"C:\Users\aashish\Downloads\Protocols\COPD.pdf"),
    "tlf": Path(r"C:\Users\aashish\Downloads\Tables and figures.pdf"),
    "sap": Path(r"C:\Users\aashish\Downloads\SAP_002(Common Warts).pdf"),
}

DEFAULT_MODELS = ("gemma4:31b", "gpt-oss:20b")


@dataclass
class ModelRun:
    model: str
    ok: bool = False
    error: str = ""
    wall_sec: float = 0.0
    s1_llm_used: bool = False
    s1_error: str = ""
    s1_fields_filled: int = 0
    s1_fields_total: int = 10
    s1_study_title_snip: str = ""
    s1_identity_ok: bool = False
    s2_auto_filled: int = 0
    s2_auto_total: int = 0
    s2_methodology_snip: str = ""
    s2_stat_methods_snip: str = ""
    s4_abbr_expansions: int = 0
    tlf_summary_ok: bool = False
    tlf_summary_len: int = 0
    s10_context_status: str = ""
    s10_context_len: int = 0
    extra: dict = field(default_factory=dict)


def _set_model(name: str) -> None:
    os.environ["LLM_PROVIDER"] = "ollama"
    os.environ["OLLAMA_MODEL"] = name
    if not os.getenv("OLLAMA_BASE_URL"):
        os.environ["OLLAMA_BASE_URL"] = "https://ollama.com"
    try:
        from pip_api.config import get_settings

        get_settings.cache_clear()
    except Exception as _csr_exc:
        swallow(_csr_exc, "benchmark_csr_models")


def _identity_ok(title: str, drug: str, proto_num: str) -> bool:
    blob = f"{title} {drug} {proto_num}".lower()
    return ("208657" in blob or "mepolizumab" in blob) and "wart" not in blob


def run_one_model(model: str, proto, sap, tlf_items, abbr_undefined: list[str]) -> ModelRun:
    import csr_assembly
    import csr_builder
    import csr_context_synth
    import csr_synopsis
    import pip_bridge  # noqa: F401

    out = ModelRun(model=model)
    t0 = time.perf_counter()
    _set_model(model)

    try:
        from pip_api.adapters.llm import _ollama_ready, build_provider

        p = build_provider()
        if p.name == "none":
            out.error = "No LLM provider configured"
            return out
        if p.name == "ollama" and not _ollama_ready():
            out.error = f"Ollama model not reachable: {p.model}"
            return out
    except Exception as e:
        out.error = f"Provider check failed: {e}"
        return out

    try:
        # --- §1 (Title Page LLM only — canonical prompt via csr_llm_json) ---
        page = csr_builder.CSRTitlePage(source_document=getattr(proto, "filename", ""))
        page.fields = csr_builder._seed_from_metadata(proto)
        data, err, _n = csr_builder._ask_model(proto, page.fields)
        out.s1_error = err or ""
        if data:
            page.llm_used = True
            csr_builder._apply_title_page_llm_fields(page, proto, data)
        out.s1_llm_used = page.llm_used
        out.s1_fields_filled = sum(1 for k in csr_builder.PROTOCOL_FIELDS if page.get(k).filled)
        out.s1_study_title_snip = (page.get("study_title").value or "")[:120]
        out.s1_identity_ok = _identity_ok(
            page.get("study_title").value,
            page.get("test_drug").value,
            page.get("protocol").value,
        )

        # --- §2 (Synopsis — full use_llm path, SAP foreign is OK for methodology gating test) ---
        syn = csr_synopsis.build_csr_synopsis(
            proto, title_page=page, sap_result=sap, use_llm=True
        )
        out.s2_auto_filled = syn.filled_count
        out.s2_auto_total = len(csr_synopsis.AUTO_FIELDS)
        out.s2_methodology_snip = (syn.get("methodology").value or "")[:160]
        out.s2_stat_methods_snip = (syn.get("statistical_methods").value or "")[:160]

        # --- §4 sample (abbreviation AI fill, capped tokens) ---
        if abbr_undefined:
            m = csr_assembly._abbr_ai_fill_map(abbr_undefined[:18])
            out.s4_abbr_expansions = sum(1 for v in m.values() if (v or "").strip())
        else:
            out.s4_abbr_expansions = 0

        # --- TLF sample (one table summary, G5-style narrative) ---
        if tlf_items:
            it = tlf_items[0]
            md = getattr(it, "markdown", None) or it.get("markdown", "")
            name = getattr(it, "name", None) or it.get("name", "Table")
            summ = csr_assembly.summarize_table(name, md, glossary="")
            out.tlf_summary_ok = bool(summ and len(summ) > 40)
            out.tlf_summary_len = len(summ or "")

        # --- §10 planned context (one subsection, v3 rules in system) ---
        cp = csr_context_synth.build_subsection_context(
            "10.1",
            protocol_result=proto,
            sap_result=sap,
            tlf_names=[],
            covered=set(),
            use_llm=True,
        )
        out.s10_context_status = getattr(cp, "status", "") or ""
        out.s10_context_len = len(getattr(cp, "text", "") or "")

        out.ok = out.s1_llm_used or out.s2_auto_filled >= 8
    except Exception as e:
        out.error = f"{type(e).__name__}: {e}"
    finally:
        out.wall_sec = round(time.perf_counter() - t0, 1)

    return out


def _markdown_table(runs: list[ModelRun]) -> str:
    lines = [
        "# CSR LLM model comparison (COPD protocol package)",
        "",
        "Package: COPD protocol + foreign SAP/TLF (identity gate stress test). "
        "§1/§2 use `GENERIC_CSR_POPULATION_ENGINE_PROMPT`; other rows sample §4 / TLF / §10 context "
        "with v3 population rules.",
        "",
        "| Metric | " + " | ".join(r.model for r in runs) + " |",
        "| --- | " + " | ".join("---" for _ in runs) + " |",
    ]

    def row(label: str, vals: list[str]) -> None:
        lines.append("| " + label + " | " + " | ".join(vals) + " |")

    row("Run OK", ["Yes" if r.ok else "No" for r in runs])
    row("Wall time (s)", [str(r.wall_sec) for r in runs])
    row("§1 LLM used", ["Yes" if r.s1_llm_used else "No" for r in runs])
    row("§1 fields filled (/10)", [f"{r.s1_fields_filled}/{r.s1_fields_total}" for r in runs])
    row("§1 COPD identity OK", ["Yes" if r.s1_identity_ok else "No" for r in runs])
    row("§1 error", [_esc(r.s1_error[:80]) for r in runs])
    row("§1 study title (snippet)", [_esc(r.s1_study_title_snip[:70]) for r in runs])
    row("§2 auto fields filled", [f"{r.s2_auto_filled}/{r.s2_auto_total}" for r in runs])
    row("§2 methodology (snippet)", [_esc(r.s2_methodology_snip[:70]) for r in runs])
    row("§2 statistical methods (snippet)", [_esc(r.s2_stat_methods_snip[:70]) for r in runs])
    row("§4 abbr AI expansions (sample 18)", [str(r.s4_abbr_expansions) for r in runs])
    row("§10.1 context status", [r.s10_context_status or "—" for r in runs])
    row("§10.1 context length", [str(r.s10_context_len) for r in runs])
    row("TLF summary OK", ["Yes" if r.tlf_summary_ok else "No" for r in runs])
    row("TLF summary length", [str(r.tlf_summary_len) for r in runs])
    row("Fatal error", [_esc(r.error[:60]) for r in runs])
    lines.append("")
    lines.append(
        "**How to choose:** prefer the model with §1 LLM used, §1 identity OK, "
        "higher §2 auto fill, GENERATED §10 context, and non-empty TLF summary — "
        "without §1 JSON errors."
    )
    return "\n".join(lines)


def _esc(s: str) -> str:
    return (s or "—").replace("|", "\\|").replace("\n", " ")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=list(DEFAULT_MODELS))
    args = ap.parse_args()

    import csr_assembly
    from pip_bridge import extract_pdf

    for k, p in PATHS.items():
        if not p.is_file():
            sys.exit(f"Missing {k}: {p}")

    print("Extracting PDFs (once)…")
    proto = extract_pdf(PATHS["protocol"].read_bytes(), PATHS["protocol"].name)
    sap = extract_pdf(PATHS["sap"].read_bytes(), PATHS["sap"].name)
    tlf = extract_pdf(PATHS["tlf"].read_bytes(), PATHS["tlf"].name)

    tlf_items = csr_assembly.tlf_items(tlf) or csr_assembly.extract_sn_tables(tlf) or []
    try:
        cands = csr_assembly.collect_abbreviations([proto, sap, tlf])
        undefined = [k for k, v in cands.items() if not v][:40]
    except Exception:
        undefined = []

    runs: list[ModelRun] = []
    for m in args.models:
        print(f"\n=== Model: {m} ===")
        r = run_one_model(m, proto, sap, tlf_items, undefined)
        runs.append(r)
        print(
            f"  §1 llm={r.s1_llm_used} fields={r.s1_fields_filled}/10 "
            f"identity={r.s1_identity_ok} err={r.s1_error[:60]!r}"
        )
        print(f"  §2 filled={r.s2_auto_filled}/{r.s2_auto_total}  time={r.wall_sec}s")

    md = _markdown_table(runs)
    out_md = ROOT / "CSR_MODEL_BENCHMARK.md"
    out_json = ROOT / "CSR_MODEL_BENCHMARK.json"
    out_md.write_text(md, encoding="utf-8")
    out_json.write_text(json.dumps([asdict(r) for r in runs], indent=2), encoding="utf-8")
    print(f"\nWrote {out_md} and {out_json}")
    print("\n" + md)


if __name__ == "__main__":
    main()
