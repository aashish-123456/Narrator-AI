"""Per-page TLF discovery tests."""
from __future__ import annotations

import unittest

import study_package_gate as spg
from tlf_page_discovery import discover_document


class TestPerPageFallback(unittest.TestCase):
    def test_heuristic_pages_included_in_scan(self):
        p = r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack\attachments\ceaceebc-c80b-46cf-8d57-47b138c08176\A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cross-over_Study_of_Oral_Deucrictibant_1.pdf"
        try:
            b = open(p, "rb").read()
        except FileNotFoundError:
            self.skipTest("fixture missing")
        rows = discover_document(b, pages=[55, 137])
        statuses = {r.physical_page: r.detection_status for r in rows}
        self.assertIn(55, statuses)
        self.assertTrue(statuses[55] in ("DETECTED", "FALLBACK", "REVIEW_REQUIRED"))


class TestDedupe(unittest.TestCase):
    def test_slice_unchanged(self):
        import fitz
        doc = fitz.open()
        doc.new_page()
        doc.new_page()
        sl = spg.slice_pdf_page_list(doc.tobytes(), [2, 1, 2])
        d2 = fitz.open(stream=sl, filetype="pdf")
        self.assertEqual(d2.page_count, 2)
        d2.close()
        doc.close()


if __name__ == "__main__":
    unittest.main()
