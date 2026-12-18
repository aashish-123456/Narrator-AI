"""Dual-protocol CSR pairing: distinct TLF per version; SAP shared when one embedded SAP."""
from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest.mock import patch

import study_package_gate as spg

FIXTURE = Path(os.environ.get(
    "RAPIDE3_COMPOSITE_PDF",
    r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack\attachments"
    r"\ceaceebc-c80b-46cf-8d57-47b138c08176"
    r"\A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cross-over_Study_of_Oral_Deucrictibant_1.pdf",
))


@unittest.skipUnless(FIXTURE.is_file(), f"fixture missing: {FIXTURE}")
class TestDualCsrPairing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = FIXTURE.read_bytes()
        cls.plans = spg.plan_csr_builds(cls.raw)

    def test_two_csrs_required(self):
        ident = spg.identify_multi_csr_build(self.raw)
        self.assertTrue(ident["multi_csr_required"])
        self.assertGreaterEqual(len(self.plans), 2)

    def test_distinct_protocol_bytes(self):
        self.assertNotEqual(self.plans[0]["protocol_bytes"], self.plans[1]["protocol_bytes"])

    def test_distinct_tlf_slices_when_embedded(self):
        notes0 = self.plans[0]["pairing_notes"]
        notes1 = self.plans[1]["pairing_notes"]
        self.assertIn("TLF:", notes0)
        self.assertIn("TLF:", notes1)
        self.assertIn("table page", notes0.lower())
        if self.plans[0].get("tlf_bytes") and self.plans[1].get("tlf_bytes"):
            self.assertNotEqual(self.plans[0]["tlf_bytes"], self.plans[1]["tlf_bytes"])

    def test_tlf_is_table_pages_not_empty(self):
        tbl = spg.list_document_table_pages(self.raw)
        self.assertGreater(len(tbl), 10, "fixture should contain many table pages")
        for plan in self.plans:
            self.assertTrue(plan.get("tlf_bytes"))
            notes = plan["pairing_notes"].lower()
            self.assertIn("table page", notes)

    def test_external_tlf_list_by_index(self):
        fake_a, fake_b = b"%PDF-1.4 tlf-a", b"%PDF-1.4 tlf-b"
        with patch.object(spg, "list_tlf_segments", return_value=[]):
            plans = spg.plan_csr_builds(
                self.raw,
                external_tlf_bytes_list=[fake_a, fake_b],
            )
        self.assertEqual(plans[0]["tlf_bytes"], fake_a)
        self.assertEqual(plans[1]["tlf_bytes"], fake_b)


if __name__ == "__main__":
    unittest.main()
