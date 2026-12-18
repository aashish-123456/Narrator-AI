"""Title page medical officer normalization (COPD SRM delegation)."""
from __future__ import annotations

import unittest

from csr_frontmatter import normalize_personnel_value


class TestMedicalOfficerNormalize(unittest.TestCase):
    def test_srm_boilerplate(self):
        raw = (
            "Medical Monitor Name and Contact Information can be found in the "
            "Study Reference Manual"
        )
        self.assertEqual(
            normalize_personnel_value(raw),
            "[to be entered — per Study Reference Manual]",
        )

    def test_keeps_real_name(self):
        self.assertEqual(
            normalize_personnel_value("Dr. Jane Smith, MD"),
            "Dr. Jane Smith, MD",
        )


if __name__ == "__main__":
    unittest.main()
