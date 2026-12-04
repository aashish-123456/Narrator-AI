"""Unit tests for csr_section_integrity (build-time CSR repairs)."""
from __future__ import annotations

import unittest

import csr_section_integrity as si


class TestScrubAndSec5(unittest.TestCase):
    def test_scrub_shredded_consent(self):
        raw = "Informed Consent X | V0 | V2\nValid consent paragraph."
        out = si.scrub_text(raw)
        self.assertIn("Valid consent", out)
        self.assertNotIn("V0", out)

    def test_dedupe_sec5(self):
        b51 = "The protocol was submitted to an IRB. Declaration of Helsinki applies."
        b52 = "The protocol was submitted to an IRB. The study follows ICH-GCP."
        a, b = si.dedupe_sec5_bodies(b51, b52)
        self.assertIn("submitted to an IRB", a)
        self.assertNotIn("submitted to an IRB", b)
        self.assertIn("ICH-GCP", b)

    def test_repair_data_quality_drops_961_heading(self):
        raw = "9.6.1 Quality Control\n• Data recorded on CRFs.\n• Investigator signs CRF."
        out = si.repair_data_quality(raw)
        self.assertNotIn("9.6.1", out)
        self.assertIn("CRFs", out)

    def test_safety_conclusions_no_meta(self):
        out = si.repair_safety_conclusions(None, None)
        self.assertNotIn("REVIEW_REQUIRED", out)
        self.assertNotIn("Status:", out)
        self.assertIn("[not available — pending matched TLF outputs]", out)

    def test_objectives_table_to_list(self):
        md = (
            "| Objective | Endpoint |\n|---|---|\n"
            "| Primary objective: Foo drug | Rate of events |\n"
            "| Secondary objective: More data | Time to event |\n"
        )
        out = si.repair_objectives_md(md)
        self.assertIn("8.1.1 Primary Objectives", out)
        self.assertIn("8.1.2 Primary Endpoints", out)
        self.assertIn("Foo drug", out)
        self.assertNotIn("| Objective |", out)


    def test_mixed_intro_split(self):
        mixed = (
            "COPD is a progressive respiratory disease with high mortality and treatment burden. "
            "Triple therapy remains limited for frequent exacerbators.\n\n"
            "This study evaluates a monoclonal antibody in participants at high exacerbation risk "
            "and builds on prior phase III data for the investigational product."
        )
        intro, ta, rat = si.split_mixed_introduction(mixed)
        self.assertIn("progressive", ta.lower())
        self.assertIn("this study", rat.lower())
        self.assertIn("monoclonal", rat.lower())
        self.assertNotIn("this study", ta.lower())


if __name__ == "__main__":
    unittest.main()
