"""Regression tests for Deucrictibant CSR audit fixes (export routing & integrity)."""
from __future__ import annotations

import os
import types
import unittest
import unittest.mock

import csr_export as ex
import csr_export
import csr_hierarchical_mapper as hm
import csr_synopsis
import csr_section11 as s11
import csr_section_integrity as si


class TestSec10DispositionRouting(unittest.TestCase):
    def test_country_table_not_disposition(self):
        items = [
            types.SimpleNamespace(name="Table S2: Participant location by country"),
            types.SimpleNamespace(name="Table 14.1.1 Subject disposition and accountability"),
        ]
        routed = csr_export._sec10_named_tables("10.1", items)
        names = [getattr(x, "name", "") for x in routed]
        self.assertEqual(len(routed), 1)
        self.assertIn("disposition", names[0].lower())

    def test_flow_table_is_disposition(self):
        items = [types.SimpleNamespace(name="Table 10.1 Patient flow by treatment arm")]
        self.assertEqual(len(csr_export._sec10_named_tables("10.1", items)), 1)


class TestEfficacyRouting(unittest.TestCase):
    def test_endpoint_definition_skipped(self):
        items = [types.SimpleNamespace(name="Summary of endpoint definitions", markdown="", footnote="")]
        route = s11.efficacy_tlf_routing(items)
        self.assertEqual(route["11.5"], [])


class TestDrugAndProtocolSanitize(unittest.TestCase):
    def test_deucentirumab_html(self):
        out = csr_export._sanitize_rendered_html("Deucentirumab 50 mg")
        self.assertIn("Deucrictibant", out)
        self.assertNotIn("Deucentirumab", out)

    def test_protocol_amendment_only_rejected(self):
        from csr_frontmatter import sanitize_protocol_number
        self.assertEqual(sanitize_protocol_number("amendment 4.1"), "")
        self.assertEqual(
            sanitize_protocol_number("Protocol amendment 4.1, PHA022121-C306"),
            "PHA022121-C306",
        )


class TestSec981ProtocolExtract(unittest.TestCase):
    def test_extract_contains_summary_of_changes(self):
        import csr_builder as cb
        from pathlib import Path
        proto = Path(
            r"c:\Users\aashish\.cursor\projects\c-Users-aashish-Downloads-AI-Tool-Stack"
            r"\attachments\ceaceebc-c80b-46cf-8d57-47b138c08176"
            r"\A_Phase_3__Randomized__Double-blind__Placebo-controlled__Cross-over_Study_of_Oral_Deucrictibant_1.pdf"
        )
        if not proto.is_file():
            self.skipTest("Deucrictibant protocol PDF not on disk")
        R = type("R", (), {"pdf_bytes": proto.read_bytes(), "pages": []})()
        out = cb.extract_sec981_protocol_text(R)
        self.assertIn("Amendment 4.1", out)
        self.assertIn("Substantive changes", out)
        self.assertIn("HAE type", out)
        self.assertIn("16.1.1", out)


class TestCriteriaReflow(unittest.TestCase):
    def test_reflow_joins_wrapped_bullet(self):
        import csr_builder as cb
        raw = (
            "• Other medical condition or situation occurs that negatively impacts that benefit-risk\n"
            "such that continued participation in the study would not be in the best interest of the\n"
            "participant"
        )
        out = cb._reflow_criteria(raw)
        self.assertEqual(out.count("\n"), 0)
        self.assertIn("best interest of the participant", out)

    def test_reflow_joins_numbered_criterion_wrap(self):
        import csr_builder as cb
        raw = (
            "1. Provision of written informed consent. If the participant is a minor (i.e., <18 years of\n"
            "age or as determined by local law), consent will be obtained."
        )
        out = cb._reflow_criteria(raw)
        self.assertEqual(out.count("\n"), 0)
        self.assertIn("<18 years of age", out)

    def test_reflow_withdrawal_splits_participant_request(self):
        import csr_builder as cb
        raw = "• Participant request A participant will be considered lost to follow-up if he fails."
        out = cb._reflow_withdrawal(raw)
        self.assertIn("• Participant request", out)
        self.assertIn("A participant will", out)
        self.assertGreater(out.count("\n"), 0)


class TestEligibilityVerbatim(unittest.TestCase):
    def test_best_criteria_prefers_lift(self):
        page = "1. Short criterion."
        lift = "### Participant Inclusion Criteria\n\n1. First long criterion here.\n2. Second.\n3. Third."
        out = ex._best_criteria_text(page, lift)
        self.assertIn("Second", out)
        self.assertGreater(len(out), len(page))

    def test_lift_markdown_strips_hashes(self):
        md = "### Heading\n\n1. Item"
        self.assertIn("1. Item", ex._lift_markdown_to_criteria_plain(md))
        self.assertNotIn("###", ex._lift_markdown_to_criteria_plain(md))


class TestScheduleOfEventsStrip(unittest.TestCase):
    def test_strip_611_promo_after_figure(self):
        import csr_builder as cb
        md = (
            "Design overview.\n\n"
            "6.1.1 Schedule of Events\n"
            "The Schedule of Events is presented in Table 4.\n\n"
            "6.2 Rationale\nMore text."
        )
        out = cb._strip_schedule_of_events_promo(md)
        self.assertNotIn("presented in Table 4", out)
        self.assertNotIn("6.1.1", out)
        self.assertIn("6.2 Rationale", out)


class TestSec7Sec9Numbering(unittest.TestCase):
    def test_study_design_markdown_title_only(self):
        md = hm.study_design_to_csr_markdown(
            "6.1 Screening\nText.\n6.2 Treatment Period\nDose text."
        )
        self.assertIn("### Treatment Period", md)
        self.assertNotIn("9.1.1", md)
        self.assertNotIn("6.2.1", md)

    def test_heading_title_only(self):
        self.assertEqual(ex._heading_title_only("9.1.1.1 Study Activities"), "Study Activities")

    def test_sidehead_marker_under_91_decimal(self):
        # CSR deliberately DROPPED letter side-head markers for §7/§9 (dated design 2026-11-11, see
        # csr_export line ~10814 + tests_csr_sidehead_strip): §9.1 side-heads now get a DECIMAL
        # literal ("9.1.1 "), never "9.1(a)". This test previously asserted the removed letter form.
        m = ex._build_sidehead_marker("9.1", [1], 0, marker_style="decimal")
        self.assertEqual(m, "9.1.1 ")
        self.assertNotIn("(a)", m)

    def test_sidehead_marker_under_911_decimal(self):
        m = ex._build_sidehead_marker("9.1.1", [1], 0, marker_style="decimal")
        self.assertEqual(m, "9.1.1.1 ")


class TestClaudeReviewApply(unittest.TestCase):
    def test_apply_verified_text_replaces_draft(self):
        import csr_claude_review as rev
        rev.clear_issues()
        drafted = "47 males (61.0%)"
        data = {
            "text": "41 males (54.6%)",
            "changed": True,
            "issue": "Counts did not match source table",
        }
        out = rev._apply_verified_text(drafted, data, "table X", "table")
        self.assertEqual(out, "41 males (54.6%)")
        self.assertEqual(len(rev.issues()), 1)

    def test_apply_verified_text_unchanged(self):
        import csr_claude_review as rev
        rev.clear_issues()
        drafted = "Same text."
        data = {"text": "Same text.", "changed": False, "issue": ""}
        out = rev._apply_verified_text(drafted, data, "sec", "cleanup")
        self.assertEqual(out, drafted)
        self.assertEqual(rev.issues(), [])


class TestClaudeReviewGating(unittest.TestCase):
    def test_anthropic_only_skips_review_default(self):
        import csr_claude_review as rev
        with unittest.mock.patch.dict(
            os.environ,
            {
                "CSR_LLM_PROVIDER": "anthropic",
                "ANTHROPIC_API_KEY": "sk-test",
                "CSR_CLAUDE_REVIEW": "",
            },
            clear=False,
        ):
            self.assertFalse(rev.ollama_drafts_csr())
            self.assertFalse(rev.enabled())

    def test_local_ollama_enables_review(self):
        import csr_claude_review as rev
        with unittest.mock.patch.dict(
            os.environ,
            {
                "CSR_LLM_PROVIDER": "",
                "CSR_LLM_ROUTING": "local",
                "CSR_LLM_ROUTE_STATUS": "LOCAL",
                "ANTHROPIC_API_KEY": "sk-test",
                "CSR_CLAUDE_REVIEW": "",
            },
            clear=False,
        ):
            self.assertTrue(rev.ollama_drafts_csr())
            self.assertTrue(rev.enabled())


class TestSynopsisStatisticalMethods(unittest.TestCase):
    def test_supplement_gehan_detected(self):
        bad = "Gehan's generalised Wilcoxon test For time-to-event endpoints"
        self.assertTrue(csr_synopsis._statistical_methods_is_supplement_leak(bad))

    def test_synopsis_peas_ok(self):
        good = (
            "All efficacy endpoints will use PEAS. Kaplan-Meier for primary endpoint. "
            "Safety analysis on the Safety Analysis Set."
        )
        self.assertFalse(csr_synopsis._statistical_methods_is_supplement_leak(good))


class TestAeAbbreviationRouting(unittest.TestCase):
    def test_abbrev_table_not_in_ae_incidence(self):
        items = [
            types.SimpleNamespace(
                name="Abbreviations: ADL, HAE, SUSAR, WAO",
                markdown="| Term | Definition |\n| ADL | activity |",
                footnote="",
            ),
            types.SimpleNamespace(
                name="Table S11 Treatment-emergent adverse events",
                markdown="Adverse events n (%)",
                footnote="",
            ),
        ]
        import csr_assembly
        route = csr_assembly.ae_tlf_routing(items)
        names = [getattr(x, "name", "") for x in route["incidence"] + route["summary"]]
        self.assertFalse(any("abbreviation" in n.lower() for n in names))


class TestObjectivesLatex(unittest.TestCase):
    def test_latex_stripped(self):
        md = r"Primary Objective: Reduce \(HAE\) attacks with \textbf{deucrictibant}."
        out = si.repair_objectives_md(md)
        self.assertIn("HAE", out)
        self.assertNotIn(r"\textbf", out)
        self.assertNotIn(r"\(", out)


if __name__ == "__main__":
    unittest.main()
