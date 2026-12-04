"""Lean §1 _ask_model + §2 synopsis only (no full build_csr_title_page LLM fan-out)."""
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parents[0] / "pip-platform" / "apps" / "api"))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

OUT = Path(__file__).parent / "_lean_title_synopsis_out.txt"


def log(msg: str) -> None:
    print(msg, flush=True)
    with open(OUT, "a", encoding="utf-8") as f:
        f.write(msg + "\n")


def main() -> int:
    OUT.write_text("", encoding="utf-8")
    PDF = Path(
        r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack"
        r"\attachments\ceaceebc-c80b-46cf-8d57-47b138c08176"
        r"\A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cross-over_Study_of_Oral_Deucrictibant_6.pdf"
    )
    import pip_bridge  # noqa: F401
    from pip_bridge import extract_pdf, population_llm_status
    import csr_builder
    import csr_synopsis

    ok, det = population_llm_status()
    log(f"LLM ready={ok} {det}")
    log(f"OLLAMA_BASE_URL={os.getenv('OLLAMA_BASE_URL')} ROUTE={os.getenv('CSR_LLM_ROUTE_STATUS')}")
    if not ok:
        return 1

    t0 = time.time()
    r = extract_pdf(PDF.read_bytes(), PDF.name, None)
    log(f"extract pages={len(r.pages)} in {time.time() - t0:.1f}s")

    page = csr_builder.CSRTitlePage(source_document=PDF.name)
    page.fields = csr_builder._seed_from_metadata(r)
    page.cover_date = csr_builder._protocol_date(r)
    csr_builder._apply_deterministic_identity(page, r)

    t1 = time.time()
    data, err, nchars = csr_builder._ask_model(r, page.fields)
    log(f"§1 _ask_model {time.time() - t1:.1f}s err={err!r} front_chars={nchars}")
    if data:
        csr_builder._apply_title_page_llm_fields(page, r, data)
        page.llm_used = True

    proto = (page.get("protocol").value or "").strip()
    title = (page.get("study_title").value or "").strip()
    log(f"protocol={proto[:90]!r}")
    log(f"study_title={title[:120]!r}")

    t2 = time.time()
    syn = csr_synopsis.build_csr_synopsis(r, title_page=page, sap_result=r, use_llm=True)
    log(f"§2 synopsis {time.time() - t2:.1f}s filled_count={syn.filled_count}")

    p1 = bool(page.llm_used and data)
    p2 = "PHA022121" in proto or "C306" in proto
    p3 = len(title) > 40 and "deucrictibant" in title.lower()
    p4 = syn.filled_count >= 8
    log(f"PASS title_llm={p1} protocol={p2} title_drug={p3} synopsis={p4}")
    log("DONE")
    return 0 if all((p1, p2, p3, p4)) else 1


if __name__ == "__main__":
    raise SystemExit(main())