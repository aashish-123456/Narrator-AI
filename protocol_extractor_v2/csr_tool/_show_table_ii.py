"""Print §6 Table II fill pipeline and rows for ELCA protocol."""
from pathlib import Path

import csr_engine
import csr_rulebook_metadata as meta

TOOL = Path(__file__).resolve().parent
PROTO = Path(r"C:\Users\aashish\Downloads\Protocols\coronary artery disease.pdf")


def main():
    prep = csr_engine.prepare(TOOL / "csr_rulebook.json", PROTO)
    fields = meta.merge_admin_fields({}, prep["docs"], prep["synopsis_fields"], {})
    personnel = fields.get("personnel") or []

    print("=== Fill path ===")
    print("prepare() -> protocol blocks (e.g. §1 Study contact information)")
    print("parse_protocol_personnel() -> list of (role, name) tuples")
    print("merge_admin_fields() -> fields['personnel']")
    print("render() -> fill_personnel() writes into Word Table II")
    print()
    print(f"=== Table II data ({len(personnel)} rows) ===")
    print("| Title | Name and affiliation |")
    print("| --- | --- |")
    for role, name in personnel:
        name = name.replace("|", "/").replace("\n", " ")
        if len(name) > 120:
            name = name[:117] + "..."
        print(f"| {role} | {name} |")

    hits = prep["plan"]["6"].get("hits") or []
    if hits:
        print()
        print("Section 6 body source:", hits[0].get("ref", hits[0]))

    template = TOOL / "_disposable_template.docx"
    if template.is_file() and personnel:
        composed = csr_engine.compose(
            prep["rulebook"], prep["plan"], prep["docs"], prep["tlfs"],
            {}, {}, {}, {}, {},
        )
        out = TOOL / "studies" / "_section6_preview.docx"
        csr_engine.render(template, out, prep["rulebook"], composed, fields, {}, [])
        import docx
        doc = docx.Document(str(out))
        for table in doc.tables:
            if not table.rows:
                continue
            if table.rows[0].cells[0].text.strip() != "Title":
                continue
            if "Name and affiliation" not in table.rows[0].cells[-1].text:
                continue
            print()
            print("=== Word export (Table II after fill_personnel) ===")
            for row in table.rows:
                c0 = row.cells[0].text.strip().replace("\n", " ")
                c1 = row.cells[1].text.strip().replace("\n", " ")
                print(f"| {c0[:40]} | {c1[:70]} |")
            print()
            print("Preview DOCX:", out)
            break


if __name__ == "__main__":
    main()
