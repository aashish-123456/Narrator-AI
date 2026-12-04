import docx
import sys
sys.stdout.reconfigure(encoding="utf-8")
doc = docx.Document("studies/coronary_mixed/full_audit/coronary_CAD_CSR.docx")

print("=== 1. FIGURES & IMAGES AUDIT ===")
pics_total = 0
for p in doc.paragraphs:
    if "pic:pic" in p._p.xml:
        pics_total += 1
print(f"Total pictures/drawings in docx: {pics_total}\n")

for i, p in enumerate(doc.paragraphs):
    txt = p.text.strip()
    if txt.lower().startswith("figure"):
        has_pic = False
        pic_p = None
        for offset in range(0, 4):
            idx = i + offset
            if idx < len(doc.paragraphs):
                if "pic:pic" in doc.paragraphs[idx]._p.xml:
                    has_pic = True
                    pic_p = idx
                    break
        status = f"YES at P#{pic_p}" if has_pic else "NO"
        print(f"P#{i:3d}: {txt[:75]:<75} -> Image: {status}")

print("\n=== 2. SECTION 2: SYNOPSIS TABLE (Table 0) ===")
t0 = doc.tables[0]
for idx, r in enumerate(t0.rows):
    cells = [c.text.strip().replace("\n", " ") for c in r.cells]
    dedup = []
    for c in cells:
        if not dedup or c != dedup[-1]:
            dedup.append(c)
    label = dedup[0][:35]
    val = dedup[-1][:120] if len(dedup) > 1 else ""
    print(f"Row {idx:2d}: {label:<35} | {val}")

print("\n=== 3. SECTION 6: TABLE II (Table 3) ===")
t3 = doc.tables[3]
for idx, r in enumerate(t3.rows):
    cells = [c.text.strip().replace("\n", " ") for c in r.cells]
    dedup = []
    for c in cells:
        if not dedup or c != dedup[-1]:
            dedup.append(c)
    label = dedup[0]
    val = dedup[-1] if len(dedup) > 1 else ""
    print(f"Row {idx:2d}: {label:<40} | {val}")
