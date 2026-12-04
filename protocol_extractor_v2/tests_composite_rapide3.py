"""Phase A tests – RAPIDe-3 / PHA022121-C306 composite PDF."""
from __future__ import annotations

import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FIXTURE = Path(os.environ.get(
    "RAPIDE3_COMPOSITE_PDF",
    r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack\attachments"
    r"\ceaceebc-c80b-46cf-8d57-47b138c08176"
    r"\A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cross-over_Study_of_Oral_Deucrictibant_1.pdf",
))


@unittest.skipUnless(FIXTURE.is_file(), f"fixture missing: {FIXTURE}")
class TestCompositePhaseA(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pdf_bytes = FIXTURE.read_bytes()
        from composite_document_orchestrator import run_phase_a
        cls.result = run_phase_a(cls.pdf_bytes, source_filename=FIXTURE.name)

    def test_01_multiple_components(self):
        comps = self.result.boundaries.components
        self.assertGreaterEqual(len(comps), 3, "expected protocol + SAP + TLF/supplement components")

    def test_02_protocol_number(self):
        nums = {c.protocol_number for c in self.result.boundaries.components if c.protocol_number}
        self.assertTrue(any("PHA022121" in (n or "") for n in nums))

    def test_03_version_1_and_amendment(self):
        types = [c.document_type for c in self.result.boundaries.components]
        self.assertIn("CLINICAL_PROTOCOL", types)
        self.assertIn("PROTOCOL_AMENDMENT", types)

    def test_04_sap_present(self):
        types = [c.document_type for c in self.result.boundaries.components]
        self.assertIn("STATISTICAL_ANALYSIS_PLAN", types)

    def test_05_supplementary_or_tlf(self):
        types = {c.document_type for c in self.result.boundaries.components}
        self.assertTrue(types & {"SUPPLEMENTARY_APPENDIX", "TLF_PACKAGE"})

    def test_06_single_study_classifications(self):
        protos = {c.get("protocol_number") for c in self.result.classifications
                  if c.get("protocol_number")}
        self.assertLessEqual(len(protos), 2)

    def test_07_physical_pages_distinct(self):
        inv = self.result.page_inventory
        phys = {r["physical_pdf_page"] for r in inv}
        self.assertEqual(len(phys), len(inv))

    def test_08_readiness_not_full_csr(self):
        from csr_generation_readiness import assess_from_composite
        r = assess_from_composite(self.result.to_dict(), package_valid=True)
        self.assertFalse(r["status"]["EVIDENCE_READY"]["ready"])
        self.assertFalse(r["status"]["CSR_ASSEMBLY_READY"]["ready"])


if __name__ == "__main__":
    unittest.main()
