"""How §7 / §9 side-headings render (HTML + Word markers). Run: python preview_sec7_sec9_numbering.py"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import csr_export as ex
import csr_hierarchical_mapper as hm


def main() -> None:
    md7 = "### Disease Background\n\nHAE is a rare disorder.\n\n### Current Treatment Options\n\n..."
    html7 = ex._introduction_html(md7)
    print("=== §7 Introduction (HTML body — before Word markers) ===")
    print(html7[:600], "...\n")

    md9 = hm.study_design_to_csr_markdown(
        "6.1 Overview\nOverview text.\n\n6.2.1 Day 1 Visit\nAdolescents administer dose."
    )
    html9 = ex._introduction_html(md9)
    print("=== §9.1 study design lift (no 6.x / 9.1.1.x in markdown) ===")
    print("markdown:\n", md9, "\n")
    print("=== HTML (bold titles; numbers added at Word export) ===")
    print(html9, "\n")

    print("=== Word literal markers after export (side-heading pass) ===")
    print("§7 under heading 7 Introduction:")
    for i, c in enumerate([1, 2], 1):
        print(" ", ex._build_sidehead_marker("7", [i], 0, marker_style="letter").strip(),
              "Disease Background / Current Treatment …")
    print("§9 under heading 9.1 Overall Study Design:")
    print(" ", ex._build_sidehead_marker("9.1", [1], 0, marker_style="decimal").strip(),
          "Overall Study Design narrative topic")
    print(" ", "(template Word heading)", "9.1.1", "STUDY TIMING — unchanged")
    print("§9 under heading 9.1.1 Study Timing:")
    print(" ", ex._build_sidehead_marker("9.1.1", [1], 0, marker_style="decimal").strip(),
          "Day 1 Visit")
    print(" ", ex._build_sidehead_marker("9.1.1", [1, 1], 1, marker_style="decimal").strip(),
          "nested subtopic (10.5pt)")


if __name__ == "__main__":
    main()
