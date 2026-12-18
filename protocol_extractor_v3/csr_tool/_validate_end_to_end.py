import sys
import docx
from pathlib import Path
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn

doc_path = Path("studies/coronary_mixed/full_audit/coronary_CAD_CSR.docx")
doc = docx.Document(doc_path)

print(f"Total paragraphs: {len(doc.paragraphs)}")
print(f"Total tables: {len(doc.tables)}")

# 1. Count inline shapes / drawings / images
images_found = 0
for p in doc.paragraphs:
    # check for blip / drawing / graphic
    xml = p._p.xml
    if "pic:pic" in xml or "a:blip" in xml:
        images_found += 1
for t in doc.tables:
    for row in t.rows:
        for cell in row.cells:
            for p in cell.paragraphs:
                if "pic:pic" in p._p.xml or "a:blip" in p._p.xml:
                    images_found += 1

print(f"Total image runs/drawings detected: {images_found}")

# Check figures specifically
print("\n--- FIGURE PARAGRAPHS & IMAGES ---")
for i, p in enumerate(doc.paragraphs):
    txt = p.text.strip()
    if txt.lower().startswith("figure"):
        print(f"P#{i}: {txt[:80]}")
        # check next 3 paragraphs for an image
        has_img = False
        for offset in range(1, 4):
            if i + offset < len(doc.paragraphs):
                next_p = doc.paragraphs[i + offset]
                if "pic:pic" in next_p._p.xml or "a:blip" in next_p._p.xml:
                    has_img = True
                    print(f"   -> Found image in P#{i+offset}")
                    break
        if not has_img:
            print(f"   -> [WARNING] No image found following figure caption: {txt[:50]}")

# 2. Check Section 2 (Synopsis Table - Table 0)
print("\n--- SECTION 2: SYNOPSIS TABLE (Table 0) ---")
syn_table = doc.tables[0]
print(f"Synopsis rows: {len(syn_table.rows)}, cols: {len(syn_table.columns)}")
for r_idx, row in enumerate(syn_table.rows):
    cells_text = [c.text.strip().replace('\n', ' ') for c in row.cells]
    # deduplicate merged cells for printing
    unique_cells = []
    for c in cells_text:
        if not unique_cells or c != unique_cells[-1]:
            unique_cells.append(c)
    print(f"Row {r_idx:2d}: {' | '.join(unique_cells)[:140]}")

# 3. Check Section 6 Table II (Table 3)
print("\n--- SECTION 6: TABLE II (Study Personnel & Administrative Structure) ---")
table_ii = doc.tables[3]
print(f"Table II rows: {len(table_ii.rows)}, cols: {len(table_ii.columns)}")
for r_idx, row in enumerate(table_ii.rows):
    cells_text = [c.text.strip().replace('\n', ' ') for c in row.cells]
    unique_cells = []
    for c in cells_text:
        if not unique_cells or c != unique_cells[-1]:
            unique_cells.append(c)
    print(f"Row {r_idx:2d}: {' | '.join(unique_cells)}")

# 4. Check all tables distribution across headings
print("\n--- SECTION-BY-SECTION CONTENT & TABLE AUDIT ---")
current_heading = "START"
section_tables = {}
section_paras = {}
section_placeholders = {}

for element in doc.element.body:
    tag = element.tag.split('}')[-1]
    if tag == 'p':
        p = docx.text.paragraph.Paragraph(element, doc)
        txt = p.text.strip()
        style = p.style.name if p.style else ""
        if style.startswith("Heading") or (len(txt) > 0 and txt[0].isdigit() and (" " in txt[:6] or "." in txt[:6]) and len(txt) < 80):
            # Potential heading
            if any(txt.startswith(f"{n} ") or txt.startswith(f"{n}.") for n in range(1, 17)):
                current_heading = txt
                if current_heading not in section_tables:
                    section_tables[current_heading] = 0
                    section_paras[current_heading] = 0
                    section_placeholders[current_heading] = 0
        if current_heading in section_paras:
            section_paras[current_heading] += 1
            if "[DATA REQUIRED" in txt or "[TABLE SUMMARY" in txt:
                section_placeholders[current_heading] += 1
    elif tag == 'tbl':
        if current_heading in section_tables:
            section_tables[current_heading] += 1

print(f"{'Section Heading':<55} | {'Paras':<6} | {'Tables':<6} | {'Placeholders':<12}")
print("-" * 85)
for h in section_tables:
    print(f"{h[:54]:<55} | {section_paras[h]:<6} | {section_tables[h]:<6} | {section_placeholders[h]:<12}")

# 5. Placeholders scan across whole document
print("\n--- GLOBAL PLACEHOLDERS / GAPS SCAN ---")
placeholders = []
for p_idx, p in enumerate(doc.paragraphs):
    if "[DATA REQUIRED" in p.text or "[TABLE SUMMARY" in p.text or "[PLACEHOLDER" in p.text:
        placeholders.append((f"P#{p_idx}", p.text[:120]))
for t_idx, t in enumerate(doc.tables):
    for r_idx, r in enumerate(t.rows):
        for c_idx, c in enumerate(r.cells):
            if "[DATA REQUIRED" in c.text or "[TABLE SUMMARY" in c.text:
                placeholders.append((f"T#{t_idx} R{r_idx}C{c_idx}", c.text[:120]))

print(f"Total placeholders found: {len(placeholders)}")
for loc, snippet in placeholders[:25]:
    print(f"  {loc}: {snippet}")
if len(placeholders) > 25:
    print(f"  ... and {len(placeholders)-25} more")
