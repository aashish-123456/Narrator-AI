"""Insert §9.3 lead paragraph via document.xml (no Word COM)."""
from __future__ import annotations

import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

SEC93_LEAD = (
    "The study population comprised patients meeting the protocol's eligibility criteria "
    "who satisfied all of the inclusion criteria and none of the exclusion criteria. "
    "The full eligibility criteria are given in Sections 9.3.1 and 9.3.2."
)


def main() -> int:
    docx = Path(
        sys.argv[1]
        if len(sys.argv) > 1
        else Path(__file__).resolve().parents[2] / "phase38_1" / "RAPIDE3_CORRECTED_CSR.docx"
    )
    if not docx.is_file():
        print("Missing docx", file=sys.stderr)
        return 2

    shutil.copy2(docx, docx.with_suffix(".docx.bak_sec93"))

    with tempfile.TemporaryDirectory() as td_name:
        td = Path(td_name)
        with zipfile.ZipFile(docx, "r") as zin:
            zin.extractall(td)
        xml_path = td / "word" / "document.xml"
        root = ET.parse(xml_path).getroot()
        body = root.find(f"{{{W}}}body")
        if body is None:
            print("No body", file=sys.stderr)
            return 1
        children = list(body)
        insert_at = None
        for i, child in enumerate(children):
            if child.tag != f"{{{W}}}p":
                continue
            text = "".join(el.text or "" for el in child.iter(f"{{{W}}}t")).strip()
            if text == "SELECTION OF STUDY POPULATION":
                insert_at = i + 1
                break
        if insert_at is None:
            print("§9.3 heading not found", file=sys.stderr)
            return 1
        for child in children[insert_at : insert_at + 5]:
            if child.tag != f"{{{W}}}p":
                continue
            text = "".join(el.text or "" for el in child.iter(f"{{{W}}}t")).strip()
            if "study population comprised" in text.lower():
                print("§9.3 lead already present")
                return 0
            if "INCLUSION CRITERIA" in text.upper():
                break
        para = ET.Element(f"{{{W}}}p")
        p_pr = ET.SubElement(para, f"{{{W}}}pPr")
        p_style = ET.SubElement(p_pr, f"{{{W}}}pStyle")
        p_style.set(f"{{{W}}}val", "Normal")
        run = ET.SubElement(para, f"{{{W}}}r")
        t_el = ET.SubElement(run, f"{{{W}}}t")
        t_el.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        t_el.text = SEC93_LEAD
        body.insert(insert_at, para)
        ET.ElementTree(root).write(xml_path, encoding="UTF-8", xml_declaration=True)
        patched = docx.with_suffix(".docx.patched")
        with zipfile.ZipFile(patched, "w", zipfile.ZIP_DEFLATED) as zout:
            for f in td.rglob("*"):
                if f.is_file():
                    zout.write(f, f.relative_to(td).as_posix().replace("\\", "/"))
        patched.replace(docx)
    print("§9.3 lead inserted (XML)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())