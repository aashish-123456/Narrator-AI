import fitz
import re
from pathlib import Path

def get_personnel():
    rows = []
    seen = set()
    
    def _append(r, n):
        n = re.sub(r"\s+", " ", n).strip()
        n = re.split(r"\b(Phone|Email|E-mail|Fax)\s*:", n, flags=re.I)[0].strip(" ,;")
        if (r.lower(), n.lower()) not in seen:
            seen.add((r.lower(), n.lower()))
            rows.append((r, n))

    doc = fitz.open(r"C:\Users\aashish\Downloads\Protocols\coronary artery disease.pdf")
    page = doc[1]
    blocks = page.get_text("blocks")
    valid = [b for b in blocks if not any(k in b[4] for k in ["Protocol Number", "Confidential", "Page 2", "STUDY CONTACT"])]
    
    left_roles = [
        ("Sponsor", 100, 225),
        ("Sponsor's Authorized Personnel", 225, 320),
        ("Clinical research organisation (CRO)", 320, 415),
        ("Safety reporting contact", 415, 530),
    ]
    for role, y_min, y_max in left_roles:
        items = ["Spectranetics Corporation"] if role == "Sponsor" else []
        for b in valid:
            if b[0] >= 180 and y_min <= b[1] <= y_max:
                items.append(b[4].replace("\n", " "))
        val = " ".join(items)
        if val:
            _append(role, val)
    _append("Participating investigators", "Per protocol, site list provided separately (Appendix 16.1.4)")
    return rows

res = get_personnel()
for r, n in res:
    print(f"{r:40s} | {n}")
