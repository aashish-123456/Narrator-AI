"""Multi-protocol / multi-SAP detection in study_package_gate."""
from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

import study_package_gate as spg


class TestVersionStartPages(unittest.TestCase):
    def test_two_version_spans(self):
        doc = MagicMock()
        doc.page_count = 80

        def page_text(i):
            if i == 0:
                return "Clinical Study Protocol\nProtocol Version 1.0\n03 November 2023\nTitle"
            if i == 40:
                return "Clinical Study Protocol\nProtocol Amendment 4.1\n17 January 2025\nTitle"
            if i == 41:
                return "Protocol Amendment 4.1\n17 January 2025\nSection 1"
            return "Section body text " * 20

        doc.__getitem__.side_effect = lambda i: MagicMock(
            get_text=lambda *a, **k: page_text(i),
        )
        starts = spg._version_start_pages(doc, 79)
        self.assertEqual(len(starts), 2)
        blocks = spg._protocol_version_blocks(doc, b"")
        self.assertGreaterEqual(len(blocks), 2)


class TestSec10Regression(unittest.TestCase):
    def test_list_csr_build_units_empty_on_garbage(self):
        self.assertEqual(spg.list_csr_build_units(b""), [])


class TestPlanBuilds(unittest.TestCase):
    def test_plan_requires_two_protocols(self):
        self.assertEqual(spg.plan_csr_builds(b""), [])


if __name__ == "__main__":
    unittest.main()
