"""Synthetic fixture generator for the T01-T15 acceptance matrix (P0).

Builds small, DETERMINISTIC PDFs (fixed text -> reproducible bytes/hashes, which
T15 depends on) for an invented study that is in a THIRD therapeutic area —
plaque psoriasis — so it shares nothing with either real study the tool has seen
(the RAPIDe-3 HAE study or the valganciclovir CMV study). That is what lets T11
prove there is no study-specific hardcoding.

No production imports. fitz only. Everything is generated into a target dir so
runs are hermetic and the fixtures can be inspected.

Fixture study identity (the "active" study):
    Protocol Number : SYN-1024
    Sponsor         : Synthetica Biopharma
    Drug            : Synthazumab
    Phase           : 3
    Indication      : moderate-to-severe plaque psoriasis

Foreign study (for the T14 contamination test):
    Protocol Number : ELCA-1016
    Drug            : Valganciclovir
"""

from __future__ import annotations

import os
from dataclasses import dataclass

import fitz  # PyMuPDF


# --------------------------------------------------------------------------- page content blocks
# Each block is one page's worth of text, authored to carry the distribution
# signals the real classifiers measure (doc_identifier._PAGE_PROT / _PAGE_SAP /
# _PAGE_TLF), not just a keyword.

_PROTOCOL_PAGES = [
    # title / cover
    "CLINICAL STUDY PROTOCOL\n\n"
    "Protocol Number: SYN-1024\n"
    "Study Title: A Phase 3, Randomised, Double-Blind Study of Synthazumab in "
    "Moderate-to-Severe Plaque Psoriasis\n"
    "Sponsor: Synthetica Biopharma\n"
    "Study Phase: Phase 3\n"
    "Protocol Version: 3.0\n"
    "Date: 15 March 2025",
    # design
    "4. STUDY DESIGN\n\n"
    "This is a randomised, double-blind, placebo-controlled study. Eligible subjects will be "
    "randomised in a 2:1 ratio to Synthazumab or placebo. The study design includes a screening "
    "period, a treatment period and a follow-up period. Randomisation will be stratified by "
    "baseline disease severity.",
    # population / eligibility
    "5. STUDY POPULATION\n\n"
    "5.1 Inclusion Criteria\n"
    "Subjects must provide informed consent. Subjects must have a diagnosis of moderate-to-severe "
    "plaque psoriasis for at least 6 months.\n"
    "5.2 Exclusion Criteria\n"
    "Subjects with a known hypersensitivity to the investigational product are excluded. "
    "Eligibility criteria are assessed at screening.",
    # procedures / SoA
    "6. SCHEDULE OF ASSESSMENTS\n\n"
    "The schedule of assessments defines all study procedures by visit. Adverse event reporting "
    "begins at informed consent. Concomitant medication is recorded at each study visit. The "
    "investigational medicinal product is administered on Day 1.",
    # objectives
    "3. OBJECTIVES\n\n"
    "3.1 Primary Objective\n"
    "To evaluate the efficacy of Synthazumab versus placebo.\n"
    "3.2 Secondary Objectives\n"
    "To evaluate the safety and tolerability of Synthazumab. Adverse event reporting and "
    "protocol deviation handling are described in later sections.",
]

_SAP_PAGES = [
    "Statistical Analysis Plan\n\n"
    "Protocol Number: SYN-1024\n"
    "Sponsor: Synthetica Biopharma\n"
    "This Statistical Analysis Plan describes the planned statistical methods for the study.",
    "Statistical Analysis Plan\n\n"
    "1. ANALYSIS POPULATIONS\n"
    "The analysis set comprises the intent-to-treat population and the safety analysis set. "
    "The per-protocol analysis population is defined for sensitivity analysis.",
    "Statistical Analysis Plan\n\n"
    "2. STATISTICAL METHODS\n"
    "The primary endpoint will be analysed using a mixed model for repeated measures (MMRM). "
    "An ANCOVA model with baseline as a covariate will be used for continuous endpoints. "
    "Least squares means and 95% CI will be reported.",
    "Statistical Analysis Plan\n\n"
    "3. MISSING DATA\n"
    "Missing data will be handled under a defined estimand with an intercurrent event strategy. "
    "Multiple imputation will be used for the primary sensitivity analysis. Missing data and "
    "imputation assumptions are described. Multiplicity is controlled by a hierarchical procedure.",
]

_TLF_PAGES = [
    "Table 14.1.1 Summary of Demographics and Baseline Characteristics (Safety Analysis Set)\n\n"
    "                       Synthazumab (N=200)    Placebo (N=100)\n"
    "Age, years, mean (SD)      45.2 (12.1)          44.8 (11.7)\n"
    "Male, n (%)                110 (55.0)            54 (54.0)\n"
    "Protocol Number: SYN-1024",
    "Table 14.3.1 Summary of Treatment-Emergent Adverse Events by System Organ Class and "
    "Preferred Term (Safety Analysis Set)\n\n"
    "                                   Synthazumab (N=200)   Placebo (N=100)\n"
    "Any TEAE, n (%)                        120 (60.0)          48 (48.0)\n"
    "Headache, n (%)                         20 (10.0)           6 (6.0)\n"
    "Nasopharyngitis, n (%)                  18 (9.0)            5 (5.0)",
    "Table 14.3.2 Summary of Serious Adverse Events (Safety Analysis Set)\n\n"
    "                                   Synthazumab (N=200)   Placebo (N=100)\n"
    "Any serious adverse event, n (%)         6 (3.0)            2 (2.0)",
    "Table 14.3.3 Summary of Extent of Exposure (Safety Analysis Set)\n"
    "Table 14.2.1 Analysis of Primary Efficacy Endpoint (ITT)\n"
    "Table 14.2.2 Analysis of Secondary Efficacy Endpoints (ITT)\n"
    "Listing 16.2.4.1 Listing of Adverse Events\n"
    "Listing 16.2.7.1 Listing of Deaths\n"
    "Listing 16.2.5.1 Listing of Serious Adverse Events\n"
    "Figure 14.2.1 Mean Change from Baseline Over Time\n"
    "Figure 14.2.2 Kaplan-Meier Plot of Time to Response\n"
    "Table 14.1.2 Subject Disposition\n"
    "Table 14.3.4 Summary of Concomitant Medications\n"
    "95% CI reported for each treatment group.",
]

# A protocol whose headings use DIFFERENT terminology (T09) — same study, reworded.
_PROTOCOL_ALT_HEADING_PAGES = [
    "CLINICAL STUDY PROTOCOL\n\nProtocol Number: SYN-1024\nSponsor: Synthetica Biopharma\n"
    "Study Phase: Phase 3",
    "TRIAL SCHEMA\n\nThis trial uses a randomised, double-blind, placebo-controlled design. "
    "Participants are allocated to study arms. Randomisation is stratified.",
    "PARTICIPANT SELECTION\n\nEnrolment requirements: participants provide informed consent and "
    "have a confirmed diagnosis. Non-enrolment conditions are listed. Eligibility criteria apply.",
    "GOALS OF THE STUDY\n\nThe principal goal is to measure treatment benefit. Supportive goals "
    "address safety and tolerability. Study procedures and the schedule of assessments follow.",
]

# A protocol in a DIFFERENT therapeutic area (T11) — oncology, same structure.
_PROTOCOL_ONCOLOGY_PAGES = [
    "CLINICAL STUDY PROTOCOL\n\nProtocol Number: ONC-5540\nSponsor: Oncova Therapeutics\n"
    "Study Title: A Phase 2 Study of Oncozumab in Advanced Solid Tumours\nStudy Phase: Phase 2",
    "STUDY DESIGN\n\nThis is an open-label study. Subjects are randomised to Oncozumab or standard "
    "of care. Tumour response is assessed by RECIST v1.1. Randomisation is stratified by prior therapy.",
    "STUDY POPULATION\n\nInclusion Criteria: subjects provide informed consent and have measurable "
    "disease. Exclusion Criteria: prior intolerance. Eligibility criteria assessed at screening.",
    "SCHEDULE OF ASSESSMENTS\n\nProgression-free survival and overall survival are assessed. "
    "Neutropenia and other adverse events are reported. The investigational product is dosed per cycle. "
    "Concomitant medication recorded each visit.",
]

# Amendment pages (T07) — appended after the base protocol.
_AMENDMENT_PAGES = [
    "PROTOCOL AMENDMENT 1\n\nProtocol Number: SYN-1024\nProtocol Version: 2.0\n"
    "Summary of Changes: the sample size was increased. Study design updated. "
    "This protocol amendment supersedes Version 1.0.",
    "PROTOCOL AMENDMENT 2\n\nProtocol Number: SYN-1024\nProtocol Version: 3.0\n"
    "Summary of Changes: an additional secondary objective was added. "
    "This protocol amendment supersedes Version 2.0 and is the current effective protocol.",
]

# A foreign-study TLF (T14) — different protocol identity throughout.
_FOREIGN_TLF_PAGES = [
    "Table 11.3.1 Summary of Treatment-Emergent Adverse Events\n\n"
    "Study: ELCA-1016   Drug: Valganciclovir\n"
    "Protocol Number: ELCA-1016\n"
    "                       Valganciclovir (N=80)   Placebo (N=40)\n"
    "Any TEAE, n (%)            50 (62.5)             22 (55.0)",
]


# --------------------------------------------------------------------------- PDF writer

def _write_pdf(path: str, pages: list[str]) -> str:
    doc = fitz.open()
    for body in pages:
        page = doc.new_page(width=612, height=792)  # US Letter
        page.insert_textbox(
            fitz.Rect(54, 54, 558, 738), body, fontsize=10, fontname="helv", align=0
        )
    # deterministic: strip volatile metadata, fixed save options
    doc.set_metadata({})
    doc.save(path, garbage=4, deflate=True, clean=True)
    doc.close()
    return path


@dataclass
class FixtureSet:
    root: str
    paths: dict

    def p(self, key: str) -> str:
        return self.paths[key]


def build_fixtures(target_dir: str) -> FixtureSet:
    os.makedirs(target_dir, exist_ok=True)
    j = lambda n: os.path.join(target_dir, n)
    paths: dict[str, str] = {}

    # single-purpose documents
    paths["protocol"] = _write_pdf(j("protocol.pdf"), _PROTOCOL_PAGES)
    paths["sap"] = _write_pdf(j("sap.pdf"), _SAP_PAGES)
    paths["tlf"] = _write_pdf(j("tlf.pdf"), _TLF_PAGES)

    # combined / composite packages (single file, multiple logical components)
    paths["combined_all3"] = _write_pdf(
        j("combined_all3.pdf"), _PROTOCOL_PAGES + _SAP_PAGES + _TLF_PAGES)        # T01, T02
    paths["protocol_sap"] = _write_pdf(j("protocol_sap.pdf"), _PROTOCOL_PAGES + _SAP_PAGES)  # T03
    paths["protocol_tlf"] = _write_pdf(j("protocol_tlf.pdf"), _PROTOCOL_PAGES + _TLF_PAGES)  # T04
    paths["sap_tlf"] = _write_pdf(j("sap_tlf.pdf"), _SAP_PAGES + _TLF_PAGES)                  # T05
    paths["tlf_only"] = _write_pdf(j("tlf_only.pdf"), _TLF_PAGES)                             # T06

    # amendment / reconciliation packages
    paths["protocol_amended"] = _write_pdf(
        j("protocol_amended.pdf"), _PROTOCOL_PAGES + _AMENDMENT_PAGES)                        # T07
    paths["full_package"] = _write_pdf(
        j("full_package.pdf"),
        _PROTOCOL_PAGES + _AMENDMENT_PAGES + _SAP_PAGES + _TLF_PAGES)                         # T08

    # variation documents
    paths["protocol_altheadings"] = _write_pdf(
        j("protocol_altheadings.pdf"), _PROTOCOL_ALT_HEADING_PAGES)                           # T09
    paths["protocol_oncology"] = _write_pdf(
        j("protocol_oncology.pdf"), _PROTOCOL_ONCOLOGY_PAGES)                                 # T11

    # empty / scanned-style doc (no text layer) for the review-flag test
    paths["no_text"] = _write_pdf(j("no_text.pdf"), ["", "", ""])                             # T12

    # foreign-study TLF for the contamination test
    paths["foreign_tlf"] = _write_pdf(j("foreign_tlf.pdf"), _FOREIGN_TLF_PAGES)              # T14

    # T15: an "updated" source — identical except one changed value — to prove the
    # content hash (and therefore the extraction cache key) changes.
    updated = list(_TLF_PAGES)
    updated[1] = updated[1].replace("120 (60.0)", "131 (65.5)")
    paths["tlf_updated"] = _write_pdf(j("tlf_updated.pdf"), updated)                          # T15

    return FixtureSet(root=target_dir, paths=paths)


if __name__ == "__main__":
    import sys
    out = sys.argv[1] if len(sys.argv) > 1 else "fixtures_out"
    fs = build_fixtures(out)
    for k, v in fs.paths.items():
        print(f"{k:22s} {os.path.getsize(v):7d}  {v}")
