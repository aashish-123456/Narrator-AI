"""Phase 38.1 synopsis dual-table acceptance tests (SYN-001–SYN-012 subset)."""
from __future__ import annotations

import sys
import unittest
from dataclasses import dataclass
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(_ROOT))

import csr_export as ce
import csr_synopsis

_COMPOSITE = Path(
    r"C:\Users\aashish\Downloads\A Phase 3, Randomized, Double-blind, Placebo-controlled, "
    r"Cross-over Study of Oral Deucrictibant.pdf"
)


@dataclass
class _Proto:
    pdf_bytes: bytes
    filename: str = "composite.pdf"


def _load_synopsis():
    if not _COMPOSITE.is_file():
        raise unittest.SkipTest(f"composite protocol missing: {_COMPOSITE}")
    syn = csr_synopsis.build_csr_synopsis(_Proto(_COMPOSITE.read_bytes()), use_llm=False)
    return syn


class TestPhase38SynopsisDualTables(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.syn = _load_synopsis()
        except unittest.SkipTest as e:
            raise unittest.SkipTest(str(e))

    def test_syn001_amendment_region_present(self):
        reg = self.syn.verbatim_region
        self.assertIn("Protocol Amendment", reg)
        self.assertIn("PHA022121-C306", reg)
        self.assertIn("17 January 2025", reg)
        self.assertTrue(self.syn.synopsis_amendment_label)
        self.assertIn("4.1", self.syn.synopsis_amendment_label)
        self.assertIn("17 January 2025", self.syn.synopsis_amendment_label)

    def test_syn012_latest_amendment_not_superseded_synopsis(self):
        """§2 must use the highest amendment synopsis (4.1), not an older protocol synopsis."""
        prov = csr_synopsis.synopsis_amendment_provenance(
            _Proto(_COMPOSITE.read_bytes()))
        self.assertEqual(prov.get("amendment_number"), "4.1")
        self.assertIn("Study Endpoints", self.syn.verbatim_table2_region)

    def test_syn002_endpoints_block_identified(self):
        t2 = self.syn.verbatim_table2_region
        self.assertTrue(t2.strip(), "table2 region missing")
        self.assertRegex(t2, r"(?i)Study\s+Endpoints")
        self.assertRegex(t2, r"(?i)Primary\s+Efficacy\s+Endpoint")
        self.assertRegex(t2, r"(?i)Safety\s+Endpoints")

    def test_syn003_table1_excludes_endpoints_block(self):
        t1 = self.syn.verbatim_table1_region
        self.assertNotRegex(t1, r"(?i)Study\s+Endpoints\s*:")
        self.assertIn("Objectives", t1)

    def test_syn005_rows_preserved_table1(self):
        rows = ce._parse_synopsis_verbatim(self.syn.verbatim_table1_region)
        self.assertGreaterEqual(len(rows), 10)
        labels = {r[0].lower() for r in rows}
        self.assertTrue(any("sponsor" in l for l in labels))
        self.assertTrue(any("objective" in l for l in labels))

    def test_syn008_table2_not_empty_html(self):
        html2 = ce._synopsis_table2_verbatim_html(self.syn)
        self.assertTrue(html2 and "Study Endpoints" in html2)

    def test_syn009_no_duplicate_study_endpoints_in_table1_html(self):
        html1 = ce._synopsis_verbatim_html(self.syn) or ""
        self.assertNotIn("Study Endpoints:", html1)

    def test_syn003_table1_html(self):
        html1 = ce._synopsis_verbatim_html(self.syn)
        self.assertTrue(html1 and "<table" in html1)

    def test_syn004_table2_html(self):
        html2 = ce._synopsis_table2_verbatim_html(self.syn)
        self.assertTrue(html2 and "Study Endpoints" in html2)

    def test_syn013_table2_protocol_rows(self):
        rows = ce._parse_synopsis_table2_protocol(self.syn.verbatim_table2_region)
        self.assertGreaterEqual(len(rows), 3)
        labels = " ".join(lab.lower() for lab, _ in rows)
        self.assertIn("primary efficacy", labels)
        self.assertIn("safety", labels)

    def test_syn015_table2_template_from_protocol(self):
        rows = ce._synopsis_table2_rows_for_fill(self.syn)
        self.assertGreaterEqual(len(rows), 3)
        labels = {lab.lower() for lab, _ in rows}
        self.assertIn("study endpoints", labels)
        self.assertIn("efficacy results", labels)
        self.assertIn("safety results", labels)
        endpoints = next(v for lab, v in rows if lab.lower() == "study endpoints")
        self.assertIn("PGI", endpoints)
        eff_res = next(v for lab, v in rows if "efficacy results" in lab.lower())
        self.assertIn("[to be entered]", eff_res.lower())
        saf_res = next(v for lab, v in rows if "safety results" in lab.lower())
        self.assertIn("[to be entered]", saf_res.lower())

    def test_syn016_table1_no_title_page_backfill_by_default(self):
        import os

        os.environ["CSR_SYNOPSIS_TABLE1_BACKFILL"] = "0"
        rows = ce._synopsis_rows_from_syn(self.syn)
        self.assertGreaterEqual(len(rows), 10)

    def test_syn010_dual_structure_no_duplicate_block(self):
        h1 = ce._synopsis_verbatim_html(self.syn) or ""
        h2 = ce._synopsis_table2_verbatim_html(self.syn) or ""
        self.assertNotIn("Study Endpoints:", h1)
        self.assertIn("Primary Efficacy", h2)

    def test_syn011_protocol_numbers_not_invented(self):
        rows = ce._synopsis_rows_from_syn(self.syn)
        blob = " ".join(v for _, v in rows)
        self.assertIn("PHA022121-C306", blob)
        self.assertNotRegex(blob, r"\bn\s*=\s*\d{3,}\b", "no invented analysed N in planned synopsis")

    def test_syn018_ich_augment_finished_product_from_protocol(self):
        m = ce._ich_augment_map_from_protocol(self.syn, ce._ich_synopsis_value_map(self.syn))
        fin = m.get(ce._synopsis_label_norm("Name of Finished Product")) or ""
        self.assertIn("soft capsule", fin.lower())

    def test_syn019_short_methodology_strips_headers(self):
        raw = (
            "This is a Phase 3 cross-over study for the on-Deucrictibant\n\n"
            "Pharvaris Netherlands B.V.\ndemand treatment of HAE. Eligibility is assessed in screening."
        )
        short = ce._short_ich_methodology(raw)
        self.assertIn("on-demand", short.lower())
        self.assertNotIn("Pharvaris", short)

    def test_syn017_ich_table1_blank_without_protocol_data(self):
        import os

        from csr_synopsis import CSRValue

        os.environ["CSR_SYNOPSIS_TABLE1_MODE"] = "ich"

        class _EmptySyn:
            def get(self, _key):
                return CSRValue()

        self.assertEqual(
            ce._ich_synopsis_value(_EmptySyn(), "Investigator(s)", [("investigators", "")]),
            "",
        )
        self.assertEqual(
            ce._ich_synopsis_value(
                _EmptySyn(),
                "Number of patients",
                [("n_planned", "Planned:"), ("n_analysed", "Analysed:")],
            ),
            "",
        )
        self.assertEqual(ce._synopsis_protocol_value("[to be entered]"), "")

    def test_syn014_scrub_running_headers_from_cells(self):
        sample = (
            "• Laboratory testing\n\nDeucrictibant\n\nPharvaris Netherlands B.V.\n"
            "Protocol Amendment 4.1: PHA022121-C306\n\n17 January 2025\n• Vital signs"
        )
        out = ce._scrub_synopsis_cell_value(sample)
        self.assertIn("Laboratory testing", out)
        self.assertIn("Vital signs", out)
        self.assertNotIn("Protocol Amendment 4.1", out)
        self.assertNotRegex(out, r"(?i)pharvaris.*\n.*17 january", "no running header block in cell")


if __name__ == "__main__":
    unittest.main()