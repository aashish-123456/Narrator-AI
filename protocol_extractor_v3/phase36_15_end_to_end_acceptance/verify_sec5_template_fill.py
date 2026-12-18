"""Verify §5 keeps template 5.1–5.4 text and fills placeholders (Word COM)."""
from __future__ import annotations

import shutil
import sys
import win32com.client
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TPL = Path(__file__).parent / "_template_working.doc"
OUT = Path(__file__).parent / "SEC5_TEMPLATE_VERIFY.docx"
PROTO = Path(
    r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack\attachments"
    r"\ceaceebc-c80b-46cf-8d57-47b138c08176"
    r"\A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cross-over_Study_of_Oral_Deucrictibant_1.pdf"
)

ANCHORS = (
    "The study protocol and all its amendments",
    "declaration of Helsinki",
    "All patients provided written informed consent",
    "EudraCT number",
    "Table I",
)


def sec5_text(path: Path) -> str:
    word = win32com.client.Dispatch("Word.Application")
    word.Visible = False
    doc = word.Documents.Open(str(path.resolve()), ReadOnly=True)
    chunks: list[str] = []
    in5 = False
    for i in range(1, doc.Paragraphs.Count + 1):
        try:
            st = str(doc.Paragraphs(i).Range.Style.NameLocal or "")
        except Exception:
            st = ""
        t = (doc.Paragraphs(i).Range.Text or "").replace("\r", " ").strip()
        u = t.upper()
        if st.startswith("Heading") and "ETHICS AND REGULATORY" in u:
            in5 = True
            continue
        if in5 and st.startswith("Heading") and "INVESTIGATORS AND STUDY ADMINISTRATIVE" in u:
            break
        if in5 and t:
            chunks.append(t)
    doc.Close(False)
    word.Quit()
    return "\n".join(chunks)


def main() -> None:
    import csr_builder
    import csr_export
    import csr_sections_56
    import csr_synopsis
    import pip_bridge

    if OUT.is_file():
        OUT.unlink()
    shutil.copy2(TPL, OUT.with_suffix(".doc"))
    tmp_doc = OUT.with_suffix(".doc")

    raw = PROTO.read_bytes()
    result = pip_bridge.extract_pdf(raw, PROTO.name)
    page = csr_builder.build_csr_title_page(result, use_llm=False)
    synopsis = csr_synopsis.build_csr_synopsis(result, title_page=page, use_llm=False)
    sec5_subs = csr_sections_56.extract_section5_subs(result, page, use_llm=False)
    personnel = csr_sections_56.extract_section6_personnel(page, result)

    word = win32com.client.Dispatch("Word.Application")
    word.Visible = False
    doc = word.Documents.Open(str(tmp_doc.resolve()))
    try:
        doc.SaveAs2(str(OUT.resolve()), FileFormat=16)  # docx
    except Exception:
        pass
    n_eth, n_ins = csr_export.populate_csr_section5_from_template(
        doc,
        synopsis=synopsis,
        personnel=personnel,
        sec5_subs=sec5_subs,
        page=page,
        drks_id="",
        sponsor=synopsis.get("sponsor").value if synopsis else "",
    )
    doc.Save()
    doc.Close(False)
    word.Quit()
    try:
        tmp_doc.unlink(missing_ok=True)
    except Exception:
        pass

    before = sec5_text(TPL)
    after = sec5_text(OUT)
    bl, al = before.lower(), after.lower()
    print("Filled:", n_eth, "table cells,", n_ins, "placeholders")
    print("\nTemplate anchor retained in export:")
    for a in ANCHORS:
        print(f"  {a[:55]:55} {'YES' if a.lower() in al else 'NO'}")
    print("\nTemplate-only (should be YES):")
    print("  5.2 ICH/GCP boilerplate present:", "good clinical practice" in al or "ich" in al)
    print("  5.3 template lead present:", "all patients provided written" in al)
    print("\nProtocol-driven updates:")
    print("  Sponsor name filled:", "pharvaris" in al)
    print("  EU / EudraCT from synopsis:", "2023-507268" in al or "eudract number 2023" in al)
    print("  Multicentre / 9.1.2 ref in table path:", "9.1.2" in al or "multicentre" in al)
    print("\nShould NOT appear:")
    print("  Replaced manual §5 blob:", "comité de ética" in al and "protocol and all its amendments" not in al)
    print("\nWrote", OUT)


if __name__ == "__main__":
    main()
