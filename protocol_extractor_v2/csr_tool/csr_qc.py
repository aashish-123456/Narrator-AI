"""csr_qc.py — rulebook QC checks on a populated CSR.

  python csr_qc.py --csr out.docx --rulebook csr_rulebook.json --tlf tlf.pdf [--derived derived.json]

Checks
  QC1  no future/modal planning language in METHODS/RESULTS sections (G3)
  QC2  no source-document artefacts: running headers, page x of y, TOC leaders, SAP title text (G4)
  QC3  canonical arm labels only in RESULTS (G10)
  QC4  every number in RESULTS sections is found in the TLF text or in the declared derived values (G6)
  QC5  RESULTS sections contain no protocol/SAP definitional text (G1) — heuristic phrase list
  QC6  open gaps inventory ([DATA REQUIRED], [PENDING], [CONFIRM], [REVIEW])
"""
import argparse, json, re, subprocess, sys
from collections import defaultdict
import docx
from docx.oxml.ns import qn

def sections(doc_path, rulebook):
    d = docx.Document(doc_path)
    ids = [s for s in rulebook["sections"] if re.match(r"^\d", s["id"])]
    norm = lambda s: re.sub(r"[^a-z]", "", s.lower().replace("’", "'"))
    order, k = [], 0
    heads = {}
    paras = d.element.body.iterchildren()
    cur, out = "front", defaultdict(list)
    for el in d.element.body.iterchildren():
        if el.tag == qn("w:p"):
            ps = el.find(qn("w:pPr")); st = ""
            if ps is not None and ps.find(qn("w:pStyle")) is not None: st = ps.find(qn("w:pStyle")).get(qn("w:val"))
            txt = "".join(t.text or "" for t in el.iter(qn("w:t")))
            m = re.match(r"^(9\.5\.3\.[12])\s", txt.strip())
            if (st.lower().startswith("heading") and txt.strip()) or m:
                hit = None
                for j in range(k, min(k + 5, len(ids))):
                    if norm(ids[j]["template_heading"]) in (norm(txt), norm(re.sub(r"^[\d\.]+\s*", "", txt))) or (ids[j]["template_heading"].startswith("[") and j == k):
                        hit = j; break
                if hit is not None:
                    cur = ids[hit]["id"]; k = hit + 1; continue
            out[cur].append(txt)
        elif el.tag == qn("w:tbl"):
            for tc in el.iter(qn("w:tc")):
                out[cur].append("".join(t.text or "" for t in tc.iter(qn("w:t"))))
    return out

def run_qc(csr_path, rulebook_path, tlf_path=None, derived_path=None) -> dict:
    rb = json.load(open(rulebook_path, encoding="utf-8"))
    cls = {s["id"]: s["content_class"] for s in rb["sections"]}
    secs = sections(csr_path, rb)
    tlf_txt = ""
    if tlf_path:
        tlf_txt = subprocess.run(
            ["pdftotext", "-layout", str(tlf_path), "-"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        ).stdout.replace("·", ".")
    tlf_nums = set(re.findall(r"\d+(?:\.\d+)?", tlf_txt))
    derived = set(json.load(open(derived_path, encoding="utf-8"))) if derived_path else set()
    findings = []
    def add(code, sid, msg): findings.append({"check": code, "section": sid, "detail": msg})
    for sid, texts in secs.items():
        c = cls.get(sid, "ADMIN")
        body = "\n".join(texts)
        clean = re.sub(r"\[(DATA REQUIRED|PENDING|CONFIRM|REVIEW|AUTO)[^\]]*\]", "", body)
        noquote = re.sub(r'“[^”]*”|"[^"]*"', "", clean)   # verbatim quotations are exempt from G3
        if c in ("METHODS", "RESULTS", "CONDUCT"):
            for m in re.finditer(r"\b(will|shall|should|must)\b", noquote, re.I):
                add("QC1", sid, noquote[max(0, m.start() - 50):m.end() + 30].replace("\n", " "))
        for rx in [r"Version \d+\.\d+ / \d", r"Page \d+ of \d+", r"\.{6,}", r"Trial Code:", r"SAP Version", r"We hereby approve"]:
            for m in re.finditer(rx, body):
                add("QC2", sid, m.group(0))
        if c == "RESULTS":
            for m in re.finditer(r"\bHD-WL\b(?!E)|\bCADe\b(?! procedures)", clean):
                add("QC3", sid, clean[max(0, m.start() - 30):m.end() + 20].replace("\n", " "))
            for m in re.finditer(r"(?<![\w§\.])(\d+(?:\.\d+)?)(?![\w])", clean):
                n = m.group(1)
                ctx = clean[max(0, m.start() - 25):m.end() + 5]
                if re.search(r"(Section|Table|Tables|Appendix|SAP §|Supp\.? T|Supplementary Tables?|protocol Section|§)\s*[\d\.,\sand/]*$", clean[max(0, m.start() - 30):m.start()] ):
                    continue  # cross-reference numbers
                if n in tlf_nums or n in derived or n.rstrip("0").rstrip(".") in tlf_nums:
                    continue
                if re.fullmatch(r"\d", n) and re.search(r"(Arm|score|grade|centres?)\s*$", clean[max(0, m.start() - 12):m.start()], re.I):
                    continue
                add("QC4", sid, f"number '{n}' not found in TLFs: …{ctx.strip()}…")
            for ph in ["any untoward medical occurrence", "reasonable possibility", "is defined as", "will be analysed", "Note 1:"]:
                if ph.lower() in clean.lower():
                    add("QC5", sid, f"definitional/protocol text in results: '{ph}'")
        for m in re.finditer(r"\[(DATA REQUIRED|PENDING|CONFIRM|REVIEW)[^\]]*\]", body):
            add("QC6", sid, m.group(0)[:140])
    summary = defaultdict(int)
    for f in findings: summary[f["check"]] += 1
    return {"summary": dict(summary), "findings": findings}


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(); ap.add_argument("--csr"); ap.add_argument("--rulebook"); ap.add_argument("--tlf"); ap.add_argument("--derived"); ap.add_argument("--out")
    a = ap.parse_args()
    report = run_qc(a.csr, a.rulebook, a.tlf, a.derived)
    print("QC summary:", report["summary"])
    for f in report["findings"]:
        if f["check"] != "QC6":
            print(f" {f['check']} [{f['section']}] {f['detail']}")
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=1, ensure_ascii=False)

if __name__ == "__main__":
    main()
