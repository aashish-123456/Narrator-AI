"""TLF intelligence engine unit tests."""
from __future__ import annotations

import unittest

import study_package_gate as spg
from tlf_table_classification import classify_table
from tlf_table_detection import detect_page_tables


class TestStructuralDetection(unittest.TestCase):
    def test_slice_page_list_unique_count(self):
        import fitz

        doc = fitz.open()
        for _ in range(5):
            doc.new_page()
        raw = doc.tobytes()
        doc.close()
        out = spg.slice_pdf_page_list(raw, [5, 3, 3, 1])
        d2 = fitz.open(stream=out, filetype="pdf")
        self.assertEqual(d2.page_count, 3)
        d2.close()

    def test_list_document_table_pages_no_duplicates(self):
        pages = spg.list_document_table_pages(b"")
        self.assertEqual(pages, [])


class TestClassification(unittest.TestCase):
    def test_sap_component_not_results(self):
        from tlf_table_detection import TableCandidate, DetectionSignals

        c = TableCandidate(page=1, table_index=0, bbox=None, rows=[["a", "b"], ["c", "d"]],
                           signals=DetectionSignals(structural=True))
        cat, conf, rat, rtc = classify_table(c, component_type="STATISTICAL_ANALYSIS_PLAN")
        self.assertEqual(cat, "SAP_STATISTICAL_METHODOLOGY")
        self.assertEqual(rtc, "NOT_RESULTS")


if __name__ == "__main__":
    unittest.main()
