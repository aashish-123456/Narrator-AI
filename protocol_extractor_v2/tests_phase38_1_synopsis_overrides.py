"""Pre-build synopsis override helpers."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(_ROOT))

import csr_export as ce
import csr_synopsis
from csr_synopsis import CSRValue, CSRSynopsis, SRC_PROTOCOL


class TestSynopsisOverrides(unittest.TestCase):
    def test_normalize_flat_and_table2(self):
        raw = {
            "n_analysed": "n=100",
            "table2_conclusion": "Primary endpoint met.",
            "table2_report_date": "1 Jan 2026",
        }
        norm = csr_synopsis.normalize_synopsis_overrides(raw)
        self.assertEqual(norm["fields"]["n_analysed"], "n=100")
        self.assertEqual(norm["table2"]["conclusion"], "Primary endpoint met.")

    def test_load_from_env_path(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "ov.json"
            p.write_text(
                '{"table2": {"conclusion": "OK"}}',
                encoding="utf-8",
            )
            os.environ["CSR_SYNOPSIS_OVERRIDES"] = str(p)
            try:
                got = csr_synopsis.load_synopsis_overrides()
                self.assertEqual(got["table2"].get("conclusion"), "OK")
            finally:
                os.environ.pop("CSR_SYNOPSIS_OVERRIDES", None)

    def test_table2_values_use_overrides(self):
        syn = CSRSynopsis()
        syn.build_overrides = {
            "conclusion": "Drug was effective.",
            "report_date": "Dec 2026",
        }
        v = ce._synopsis_table2_template_values(syn)
        self.assertEqual(v["conclusion"], "Drug was effective.")
        self.assertEqual(v["report_date"], "Dec 2026")

    def test_methodology_full_prefers_protocol_design(self):
        os.environ["CSR_SYNOPSIS_METHODOLOGY_FULL"] = "1"
        syn = CSRSynopsis(
            fields={
                "methodology": CSRValue("Short line only.", SRC_PROTOCOL),
            }
        )
        long_design = "A" * 800 + " Phase 3 crossover design."
        text = ce._ich_methodology_text(syn, long_design)
        self.assertGreater(len(text), 200)
        self.assertIn("Phase 3", text)


if __name__ == "__main__":
    unittest.main()