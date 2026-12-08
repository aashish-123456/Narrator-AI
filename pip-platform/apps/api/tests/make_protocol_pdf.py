"""Build a synthetic clinical protocol PDF exercising every extraction path.

Deliberately includes the cases that break naive parsers:
  p1 title page + metadata          p5 vector CONSORT flowchart (no image!)
  p2 TOC with dotted leaders        p6 figure + caption + footnote
  p3 headings + paragraphs + list   p7 two-column body text
  p4 ruled table + borderless table p8 SCANNED page (rasterised, no text layer)
                                    p9 multi-page table continuation
"""
from __future__ import annotations

import sys
from pathlib import Path

import fitz

W, H = 595, 842  # A4 points
BLACK = (0, 0, 0)
GRAY = (0.45, 0.45, 0.45)
BLUE = (0.15, 0.35, 0.7)


def _chrome(page, n: int):
    """Running header + footer -- these must be classified, not silently dropped."""
    page.insert_text((50, 30), "Protocol CTX-2291-301  |  Version 3.2  |  Confidential",
                     fontsize=7.5, color=GRAY)
    page.insert_text((50, H - 28), f"Page {n} of 9", fontsize=7.5, color=GRAY)
    page.draw_line(fitz.Point(50, 36), fitz.Point(W - 50, 36), color=GRAY, width=0.4)


def page1(doc):
    p = doc.new_page(width=W, height=H)
    _chrome(p, 1)
    p.insert_text((50, 140), "CLINICAL TRIAL PROTOCOL", fontsize=22, color=BLACK, fontname="hebo")
    p.insert_text((50, 175), "A Phase III Randomised, Double-Blind Study of", fontsize=13)
    p.insert_text((50, 196), "Compound CTX-2291 in Adults with Type 2 Diabetes", fontsize=13)

    meta = [
        "Protocol Number: CTX-2291-301",
        "Study ID: CTX2291-P3-001",
        "NCT Number: NCT04872199",
        "EudraCT Number: 2023-004512-18",
        "Sponsor: Cortexa Therapeutics Inc.",
        "Phase: III",
        "Version: 3.2",
        "Date: 14 March 2024",
    ]
    y = 260
    for line in meta:
        p.insert_text((50, y), line, fontsize=10.5)
        y += 19
    p.insert_text((50, 470), "CONFIDENTIAL — Property of the Sponsor", fontsize=9, color=GRAY)


def page2(doc):
    """TOC with dotted leaders -> must extract as the INDEX category, separately."""
    p = doc.new_page(width=W, height=H)
    _chrome(p, 2)
    p.insert_text((50, 80), "TABLE OF CONTENTS", fontsize=16, fontname="hebo")
    toc = [
        ("1. Introduction", 3), ("1.1 Background", 3), ("2. Study Objectives", 3),
        ("3. Study Design", 4), ("3.1 Schedule of Assessments", 4),
        ("4. Study Population", 5), ("5. Statistical Considerations", 6),
        ("6. Safety Reporting", 7), ("7. Ethical Considerations", 7),
    ]
    y = 120
    for title, pg in toc:
        indent = 60 if title[1] == "." else 75
        dots = "." * max(4, int((430 - len(title) * 5.2 - indent) / 2.6))
        p.insert_text((indent, y), f"{title} {dots} {pg}", fontsize=10)
        y += 22


def page3(doc):
    p = doc.new_page(width=W, height=H)
    _chrome(p, 3)
    p.insert_text((50, 80), "1. Introduction", fontsize=15, fontname="hebo")
    body = (
        "Type 2 diabetes mellitus affects an estimated 462 million adults worldwide and "
        "remains a leading cause of cardiovascular morbidity. Despite the availability of "
        "several therapeutic classes, a substantial proportion of patients fail to achieve "
        "glycaemic targets on existing regimens."
    )
    p.insert_textbox(fitz.Rect(50, 100, W - 50, 175), body, fontsize=10.5, align=3)

    p.insert_text((50, 205), "1.1 Background", fontsize=12.5, fontname="hebo")
    p.insert_textbox(
        fitz.Rect(50, 222, W - 50, 300),
        "CTX-2291 is a selective glucokinase activator. In the Phase II study "
        "(CTX-2291-201), a dose-dependent reduction in HbA1c of up to 1.4% was observed "
        "at week 24 relative to placebo.",
        fontsize=10.5, align=3,
    )

    p.insert_text((50, 335), "2. Study Objectives", fontsize=15, fontname="hebo")
    bullets = [
        "• Primary: change from baseline in HbA1c at Week 52.",
        "• Secondary: proportion of subjects achieving HbA1c < 7.0%.",
        "• Secondary: change from baseline in fasting plasma glucose.",
        "• Safety: incidence of treatment-emergent adverse events.",
    ]
    y = 358
    for b in bullets:
        p.insert_text((60, y), b, fontsize=10.5)
        y += 19

    p.insert_text((50, H - 90), "─" * 40, fontsize=7, color=GRAY)
    p.insert_text((50, H - 75),
                  "1 HbA1c measured by central laboratory using an NGSP-certified assay.",
                  fontsize=8, color=GRAY)


def page4(doc):
    """Ruled table + a borderless table. The borderless one is the hard case."""
    p = doc.new_page(width=W, height=H)
    _chrome(p, 4)
    p.insert_text((50, 80), "3. Study Design", fontsize=15, fontname="hebo")
    p.insert_text((50, 105), "Table 1. Treatment Arms and Dosing", fontsize=10, fontname="hebo")

    cols = [50, 175, 285, 395, 545]
    rows = [125, 148, 171, 194, 217]
    data = [
        ["Treatment Arm", "Dose (mg)", "Frequency", "Subjects (n)"],
        ["CTX-2291 low",  "50",        "Once daily", "420"],
        ["CTX-2291 high", "100",       "Once daily", "420"],
        ["Placebo",       "—",         "Once daily", "420"],
    ]
    for x in cols:
        p.draw_line(fitz.Point(x, rows[0]), fitz.Point(x, rows[-1]), width=0.7)
    for y in rows:
        p.draw_line(fitz.Point(cols[0], y), fitz.Point(cols[-1], y), width=0.7)
    for r, row in enumerate(data):
        for c, cell in enumerate(row):
            p.insert_text((cols[c] + 6, rows[r] + 15), cell, fontsize=9,
                          fontname="hebo" if r == 0 else "helv")

    p.insert_text((50, 265), "3.1 Schedule of Assessments", fontsize=12.5, fontname="hebo")
    p.insert_text((50, 288), "Table 2. Visit Schedule (no ruling lines)", fontsize=10, fontname="hebo")

    # Borderless: alignment is the only structural signal. Line-based detection
    # finds nothing here; this is what forces the vision escalation path.
    bl = [
        ["Visit",      "Week",  "HbA1c",  "FPG",  "AE Review"],
        ["Screening",  "-2",    "X",      "X",    ""],
        ["Baseline",   "0",     "X",      "X",    "X"],
        ["Visit 2",    "12",    "X",      "X",    "X"],
        ["Visit 3",    "24",    "X",      "",     "X"],
        ["Visit 4",    "52",    "X",      "X",    "X"],
    ]
    xs = [55, 145, 225, 300, 375]
    y = 315
    for r, row in enumerate(bl):
        for c, cell in enumerate(row):
            p.insert_text((xs[c], y), cell, fontsize=9.5,
                          fontname="hebo" if r == 0 else "helv")
        y += 20


def page5(doc):
    """A CONSORT flowchart drawn as VECTORS -- there is no image on this page.

    A tool that only looks for embedded images finds nothing here and reports the
    page as pure text at 100% coverage. That is the exact silent failure the
    vector-cluster detector exists to catch.
    """
    p = doc.new_page(width=W, height=H)
    _chrome(p, 5)
    p.insert_text((50, 80), "Figure 1. CONSORT Participant Flow", fontsize=12, fontname="hebo")

    boxes = [
        (170, 110, 425, 155, "Assessed for eligibility (n=1,842)"),
        (170, 195, 425, 240, "Randomised (n=1,260)"),
        (60,  285, 250, 335, "CTX-2291 (n=840)"),
        (345, 285, 535, 335, "Placebo (n=420)"),
        (60,  380, 250, 430, "Completed 52 wks (n=771)"),
        (345, 380, 535, 430, "Completed 52 wks (n=382)"),
        (170, 470, 425, 520, "Analysed (ITT, n=1,260)"),
    ]
    for x0, y0, x1, y1, label in boxes:
        p.draw_rect(fitz.Rect(x0, y0, x1, y1), color=BLUE, width=1.1)
        p.insert_textbox(fitz.Rect(x0 + 5, y0 + 12, x1 - 5, y1), label,
                         fontsize=8.5, align=1)

    arrows = [
        ((297, 155), (297, 195)), ((297, 240), (155, 285)), ((297, 240), (440, 285)),
        ((155, 335), (155, 380)), ((440, 335), (440, 380)),
        ((155, 430), (297, 470)), ((440, 430), (297, 470)),
    ]
    for (x0, y0), (x1, y1) in arrows:
        p.draw_line(fitz.Point(x0, y0), fitz.Point(x1, y1), color=BLUE, width=1.1)
        p.draw_circle(fitz.Point(x1, y1), 2.2, color=BLUE, fill=BLUE)

    # Exclusion side-note, deliberately off to the side: a classic orphan.
    p.draw_rect(fitz.Rect(440, 130, 545, 175), color=GRAY, width=0.8)
    p.insert_textbox(fitz.Rect(444, 138, 545, 175),
                     "Excluded (n=582): did not meet criteria",
                     fontsize=7.5, color=GRAY)


def page6(doc):
    """Raster figure + caption below it (the usual convention)."""
    p = doc.new_page(width=W, height=H)
    _chrome(p, 6)
    p.insert_text((50, 80), "4. Study Population", fontsize=15, fontname="hebo")
    p.insert_textbox(
        fitz.Rect(50, 100, W - 50, 160),
        "Eligible subjects were adults aged 18-75 with a documented diagnosis of type 2 "
        "diabetes and HbA1c between 7.5% and 10.5% at screening.",
        fontsize=10.5, align=3,
    )

    # Build a small bar chart as a raster image, so the image path is exercised.
    import io

    chart = fitz.open()
    cp = chart.new_page(width=300, height=180)
    cp.draw_line(fitz.Point(30, 150), fitz.Point(280, 150), width=1)
    cp.draw_line(fitz.Point(30, 20), fitz.Point(30, 150), width=1)
    for i, (label, h) in enumerate([("Low", 70), ("High", 105), ("Placebo", 28)]):
        x = 60 + i * 70
        cp.draw_rect(fitz.Rect(x, 150 - h, x + 40, 150), color=BLUE, fill=BLUE)
        cp.insert_text((x + 2, 165), label, fontsize=8)
    cp.insert_text((90, 15), "HbA1c reduction (%)", fontsize=9)
    png = cp.get_pixmap(dpi=150).tobytes("png")
    chart.close()

    p.insert_image(fitz.Rect(120, 190, 470, 400), stream=png)
    p.insert_text((120, 420), "Figure 2. Mean HbA1c reduction at Week 52 by treatment arm.",
                  fontsize=9, fontname="hebo")

    p.insert_text((50, H - 90), "─" * 40, fontsize=7, color=GRAY)
    p.insert_text((50, H - 75), "2 Error bars denote 95% confidence intervals.",
                  fontsize=8, color=GRAY)


def page7(doc):
    """Two columns. A naive top-to-bottom sort interleaves them into nonsense."""
    p = doc.new_page(width=W, height=H)
    _chrome(p, 7)
    p.insert_text((50, 80), "5. Statistical Considerations", fontsize=15, fontname="hebo")
    left = (
        "The primary analysis will use a mixed model for repeated measures (MMRM) "
        "with treatment, visit, and treatment-by-visit interaction as fixed effects. "
        "Baseline HbA1c will be included as a covariate. The primary comparison is "
        "CTX-2291 100 mg versus placebo at Week 52."
    )
    right = (
        "A sample size of 1,260 subjects provides 90% power to detect a difference of "
        "0.4% in HbA1c, assuming a standard deviation of 1.1% and a two-sided alpha of "
        "0.05, allowing for a 15% dropout rate. Missing data will be handled by multiple "
        "imputation."
    )
    p.insert_textbox(fitz.Rect(50, 105, 285, 300), left, fontsize=10, align=3)
    p.insert_textbox(fitz.Rect(310, 105, W - 50, 300), right, fontsize=10, align=3)


def _ae_table(p, rows_data, y_start, title):
    """Draw one slice of the long adverse-events table."""
    if title:
        p.insert_text((50, y_start - 12), title, fontsize=10, fontname="hebo")
    cols = [50, 240, 330, 420, 545]
    rows = [y_start + i * 22 for i in range(len(rows_data) + 1)]
    for x in cols:
        p.draw_line(fitz.Point(x, rows[0]), fitz.Point(x, rows[-1]), width=0.7)
    for y in rows:
        p.draw_line(fitz.Point(cols[0], y), fitz.Point(cols[-1], y), width=0.7)
    for r, row in enumerate(rows_data):
        for c, cell in enumerate(row):
            p.insert_text((cols[c] + 5, rows[r] + 15), cell, fontsize=8.5,
                          fontname="hebo" if r == 0 else "helv")


HEADERS = ["System Organ Class", "CTX-2291 (n=840)", "Placebo (n=420)", "Risk Ratio"]


def page8_table_part1(doc):
    """A long ruled table that runs to the bottom of the page ..."""
    p = doc.new_page(width=W, height=H)
    _chrome(p, 8)
    p.insert_text((50, 80), "6. Safety Reporting", fontsize=15, fontname="hebo")
    p.insert_textbox(
        fitz.Rect(50, 100, W - 50, 145),
        "Treatment-emergent adverse events are summarised below by system organ class.",
        fontsize=10.5, align=3,
    )
    body = [
        HEADERS,
        ["Gastrointestinal disorders", "142 (16.9%)", "58 (13.8%)", "1.22"],
        ["Nervous system disorders", "98 (11.7%)", "41 (9.8%)", "1.20"],
        ["Metabolism disorders", "76 (9.0%)", "29 (6.9%)", "1.31"],
        ["Infections", "64 (7.6%)", "34 (8.1%)", "0.94"],
        ["Skin disorders", "51 (6.1%)", "22 (5.2%)", "1.17"],
        ["Musculoskeletal disorders", "44 (5.2%)", "19 (4.5%)", "1.16"],
        ["Cardiac disorders", "38 (4.5%)", "17 (4.0%)", "1.12"],
        ["Renal disorders", "31 (3.7%)", "14 (3.3%)", "1.11"],
        ["Hepatobiliary disorders", "27 (3.2%)", "11 (2.6%)", "1.23"],
        ["Psychiatric disorders", "24 (2.9%)", "13 (3.1%)", "0.92"],
        ["Vascular disorders", "22 (2.6%)", "10 (2.4%)", "1.10"],
        ["Respiratory disorders", "19 (2.3%)", "9 (2.1%)", "1.06"],
        ["Blood disorders", "16 (1.9%)", "7 (1.7%)", "1.14"],
        ["Eye disorders", "14 (1.7%)", "6 (1.4%)", "1.17"],
        ["Ear disorders", "11 (1.3%)", "5 (1.2%)", "1.10"],
        ["Endocrine disorders", "9 (1.1%)", "4 (1.0%)", "1.13"],
        ["Immune system disorders", "8 (1.0%)", "3 (0.7%)", "1.33"],
        ["Reproductive disorders", "7 (0.8%)", "3 (0.7%)", "1.17"],
        ["Neoplasms", "6 (0.7%)", "3 (0.7%)", "1.00"],
        ["Congenital disorders", "5 (0.6%)", "2 (0.5%)", "1.25"],
        ["Hepatic enzyme increased", "4 (0.5%)", "2 (0.5%)", "1.00"],
        ["Investigations", "3 (0.4%)", "1 (0.2%)", "1.50"],
        ["Social circumstances", "2 (0.2%)", "1 (0.2%)", "1.00"],
        ["Product issues", "2 (0.2%)", "1 (0.2%)", "1.00"],
        ["Surgical procedures", "1 (0.1%)", "1 (0.2%)", "0.50"],
        ["Injury and poisoning", "1 (0.1%)", "0 (0.0%)", "—"],
    ]
    _ae_table(p, body, 175, "Table 3. Treatment-Emergent Adverse Events")


def page9_table_part2(doc):
    """... and continues at the top of the next page with the SAME headers.

    This is the multi-page-table case: adjacent pages, repeated header, the
    continuation starting high. Clinical schedule and AE tables routinely do
    this for six or more pages, and treating each page as an unrelated table
    makes the data useless.
    """
    p = doc.new_page(width=W, height=H)
    _chrome(p, 9)
    body = [
        HEADERS,
        ["Pregnancy conditions", "1 (0.1%)", "0 (0.0%)", "—"],
        ["Device issues", "1 (0.1%)", "0 (0.0%)", "—"],
        ["General disorders", "88 (10.5%)", "37 (8.8%)", "1.19"],
        ["Any TEAE", "612 (72.9%)", "281 (66.9%)", "1.09"],
        ["Any serious TEAE", "74 (8.8%)", "31 (7.4%)", "1.19"],
        ["TEAE leading to discontinuation", "41 (4.9%)", "16 (3.8%)", "1.29"],
    ]
    _ae_table(p, body, 70, "Table 3. Treatment-Emergent Adverse Events (continued)")

    p.insert_text((50, 260), "7. Ethical Considerations", fontsize=15, fontname="hebo")
    p.insert_textbox(
        fitz.Rect(50, 282, W - 50, 380),
        "The study will be conducted in accordance with the Declaration of Helsinki and ICH "
        "Good Clinical Practice. Written informed consent will be obtained from every subject "
        "prior to any study-specific procedure.",
        fontsize=10.5, align=3,
    )


def build(path: Path) -> Path:
    doc = fitz.open()
    page1(doc); page2(doc); page3(doc); page4(doc)
    page5(doc); page6(doc); page7(doc)
    page8_table_part1(doc)   # long ruled table, runs to the bottom ...
    page9_table_part2(doc)   # ... continues at the top of page 9

    # --- page 10: a genuine SCANNED page (rasterise, then drop the text layer) ---
    tmp = fitz.open()
    t = tmp.new_page(width=W, height=H)
    t.insert_text((50, 100), "8. Data Management", fontsize=15, fontname="hebo")
    t.insert_textbox(
        fitz.Rect(50, 125, W - 50, 260),
        "All adverse events will be recorded from the time of informed consent until 30 days "
        "after the last dose. Serious adverse events must be reported to the Sponsor within "
        "24 hours of the site becoming aware of the event.",
        fontsize=11, align=3,
    )
    t.insert_text((50, 300), "9. Publication Policy", fontsize=15, fontname="hebo")
    t.insert_textbox(
        fitz.Rect(50, 325, W - 50, 430),
        "The Sponsor intends to publish the results of this study in a peer-reviewed journal "
        "within 12 months of database lock, irrespective of the outcome.",
        fontsize=11, align=3,
    )
    pix = t.get_pixmap(dpi=150)
    tmp.close()

    scanned = doc.new_page(width=W, height=H)
    scanned.insert_image(fitz.Rect(0, 0, W, H), pixmap=pix)  # image only: no text layer

    # Embedded outline, so the IndexExtractor's highest-trust source is exercised.
    doc.set_toc([
        [1, "1. Introduction", 3],
        [2, "1.1 Background", 3],
        [1, "2. Study Objectives", 3],
        [1, "3. Study Design", 4],
        [2, "3.1 Schedule of Assessments", 4],
        [1, "4. Study Population", 6],
        [1, "5. Statistical Considerations", 7],
        [1, "6. Safety Reporting", 8],
        [1, "7. Ethical Considerations", 9],
        [1, "8. Data Management", 10],
    ])

    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path))
    doc.close()
    return path


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "sample_protocol.pdf")
    p = build(out)
    print(f"wrote {p}  ({p.stat().st_size:,} bytes)")
