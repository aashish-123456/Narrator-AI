"""Tests for CSR §5/§6 protocol extraction."""
from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import MagicMock

import csr_sections_56


class TestSection56Helpers(unittest.TestCase):
    def test_merge_preserves_manual_body(self):
        existing = [{"id": "a", "title": "Ethical Conduct of the Study", "body": "Manual text", "children": []}]
        extracted = [{"id": "b", "title": "Ethical Conduct of the Study", "body": "From protocol", "children": []}]
        out = csr_sections_56.merge_section5_subs(existing, extracted)
        self.assertEqual(out[0]["body"], "Manual text")

    def test_scrub_shredded_soa_from_consent(self):
        raw = "Informed Consent X | Reconsent x | Genetic sample\nReal consent paragraph here."
        out = csr_sections_56._scrub_shredded_fragments(raw)
        self.assertIn("Real consent paragraph", out)
        self.assertNotIn("Reconsent", out)

    def test_merge_fills_empty_body(self):
        existing = [{"id": "a", "title": "Patient Information and Consent", "body": "", "children": []}]
        extracted = [{"id": "b", "title": "Patient Information and Consent", "body": "Consent process", "children": []}]
        out = csr_sections_56.merge_section5_subs(existing, extracted)
        self.assertEqual(out[0]["body"], "Consent process")

    def test_populate_personnel_skips_filled(self):
        tp = MagicMock()
        tp.get = lambda k: MagicMock(value="Dr Smith" if k == "medical_officer" else "")
        state = {"csr_pers_medical_adviser_1": "Already saved"}
        csr_sections_56.populate_sec56_session(state, MagicMock(metadata={}), tp, doc_id="x")
        self.assertEqual(state["csr_pers_medical_adviser_1"], "Already saved")


@unittest.skipUnless(
    Path(r"C:\Users\aashish\Downloads\Protocols\COPD.pdf").is_file(),
    "COPD protocol not on disk",
)
class TestCOPDIntegration(unittest.TestCase):
    def test_copd_ethics_extract(self):
        from pip_bridge import extract_pdf
        import csr_builder

        p = Path(r"C:\Users\aashish\Downloads\Protocols\COPD.pdf")
        r = extract_pdf(p.read_bytes(), p.name)
        nodes = csr_sections_56.extract_section5_subs(r, None)
        self.assertEqual(len(nodes), 4)
        self.assertIn("Declaration of Helsinki", nodes[1]["body"])
        consent_text = (nodes[2].get("body") or nodes[2].get("title") or "").lower()
        self.assertTrue(
            "informed consent" in consent_text
            or "voluntary written" in consent_text
            or "written informed" in consent_text,
            msg=nodes[2].get("body") or nodes[2].get("title"),
        )
        self.assertTrue(nodes[2]["body"] or nodes[0]["body"])


if __name__ == "__main__":
    unittest.main()
