"""Dec-15-2026 §11/§12 review: contamination guard.

The generated CSR showed (a) non-data tables (ethics approvals, investigator sites,
references, abbreviations, synopsis fragments) narrated with FABRICATED clinical numbers
in §12.2.1/§14 — e.g. the ethics row id `2023-507268-37` became "PEAS population
(N=507,268) ... 2023 ... ABC treatment arm"; and (b) efficacy tables/figures routed into
§12 safety subsections.  These tests pin the pure-python guards that stop both.
"""
import csr_table_intelligence as tic


# --- non-data family classification -------------------------------------------------
def test_references_table_is_nondata():
    fam = tic.classify_table_family(
        "References",
        table_md="| Reference | Citation |\n|---|---|\n| 1 | Smith J et al. J Allergy 2023;12:3 |",
    )
    assert fam == tic.TableFamily.REFERENCES
    assert tic.is_nondata_family(fam)


def test_abbreviations_table_is_nondata():
    fam = tic.classify_table_family(
        "Abbreviations",
        table_md="| Abbreviation | Definition |\n|---|---|\n| TEAE | treatment-emergent adverse event |",
    )
    assert fam == tic.TableFamily.ABBREVIATIONS
    assert tic.is_nondata_family(fam)


def test_synopsis_fragment_is_nondata():
    fam = tic.classify_table_family(
        "Synopsis",
        table_md="| Name of Sponsor/Company |\n|---|\n| Pharvaris |",
    )
    assert tic.is_nondata_family(fam)


def test_ethics_table_is_nondata():
    fam = tic.classify_table_family(
        "Ethics committee approvals",
        table_md="| Country | Name of Ethics Committee | Approval |\n|---|---|---|\n| Romania | WIRB | 2023-507268-37 |",
    )
    assert fam in (tic.TableFamily.ETHICS_APPROVAL, tic.TableFamily.INVESTIGATOR_SITE)
    assert tic.is_nondata_family(fam)


# --- fabricated-result suppression on non-data families -----------------------------
def test_fabricated_results_on_ethics_suppressed():
    # The exact hallucination pattern seen in §12.2.1.
    summ = ("The table below presents the safety and efficacy assessment of deucrictibant "
            "based on the PEAS population (N=507,268) from the PHA022121-C306 trial in 2023, "
            "reporting outcomes for the ABC treatment arm with IRR 0.72 (95% CI 0.50-1.04).")
    assert tic.summary_asserts_results(summ)
    assert tic.summary_should_be_suppressed(summ, tic.TableFamily.ETHICS_APPROVAL)


def test_fabricated_patient_counts_on_admin_suppressed():
    summ = ("The table below presents the ETHICS_APPROVAL section; the PEAS comprises 71 "
            "patients, while the ADaM population includes 72 subjects.")
    assert tic.summary_should_be_suppressed(summ, tic.TableFamily.ADMINISTRATIVE)


def test_legit_ethics_summary_not_suppressed():
    # A faithful ethics/governance summary carries NO clinical result tokens -> keep it.
    summ = ("The table below presents the ethics committees and institutional review boards "
            "that approved the study across participating countries, with one approval "
            "identifier per site.")
    assert not tic.summary_asserts_results(summ)
    assert not tic.summary_should_be_suppressed(summ, tic.TableFamily.ETHICS_APPROVAL)


def test_real_safety_summary_not_suppressed():
    # A genuine safety-results summary with numbers must still pass on a SAFETY table.
    summ = ("The table below presents treatment-emergent adverse events; 12 participants "
            "(N=101) reported at least one TEAE versus 8 (N=100) on placebo.")
    assert not tic.summary_should_be_suppressed(summ, tic.TableFamily.SAFETY_RESULTS)


# --- efficacy-domain detection (keep efficacy out of §12 safety) --------------------
def test_efficacy_endpoint_table_is_efficacy_domain():
    assert tic.table_is_efficacy_domain(
        "Table S9: Supplemental analyses for the primary endpoint",
        "| | Deucrictibant | Placebo |\n| time to onset of symptom relief (PGI-C) | 1.28 | 9.99 |",
    )


def test_efficacy_patient_listing_is_efficacy_domain():
    assert tic.table_is_efficacy_domain(
        "Table S10. Efficacy outcomes for participants who treated one attack with deucrictibant",
        "| | Participant A | Participant B |\n| time to symptom relief | ... | ... |",
    )


def test_ae_table_is_not_efficacy_domain():
    # Safety table must NOT be flagged as efficacy (it legitimately stays in §12).
    assert not tic.table_is_efficacy_domain(
        "Table S11: Adverse events within 3 days of study drug administration (safety analysis set)",
        "| | Deucrictibant | Placebo |\n| TEAE | 10 | 101 |",
    )
