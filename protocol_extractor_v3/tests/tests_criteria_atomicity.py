"""§9.3 inclusion/exclusion criterion atomicity (composite AND/OR)."""
from __future__ import annotations

import unittest

import csr_builder


class TestCriteriaAtomicity(unittest.TestCase):
    def test_merge_and_or_split_criteria(self):
        raw = (
            "1. Age at least 40 years\n"
            "2. Eosinophils ≥300 cells/μL at Screening Visit 0 AND\n"
            "3. documented historical count ≥150/μL within 12 months\n"
            "4. No asthma diagnosis\n"
        )
        out = csr_builder._merge_compound_criteria(raw)
        self.assertIn("2. Eosinophils", out)
        self.assertNotIn("\n3. documented", out)
        self.assertIn("historical count", out)
        self.assertIn("3. No asthma", out)

    def test_no_merge_when_complete_sentence(self):
        raw = "1. First criterion complete.\n2. Second criterion complete.\n"
        out = csr_builder._merge_compound_criteria(raw)
        self.assertEqual(out.count("\n2."), 1)
        self.assertEqual(out.count("\n3."), 0)


if __name__ == "__main__":
    unittest.main()
