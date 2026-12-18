"""Reviewer-ready reference adjudication for the frozen Phase 7 cases.

No qualified clinical reviewer was available. These records are package-evidence
findings prepared for that review. They do not use a model answer.
"""
from __future__ import annotations

REVIEWER_ROLE = (
    "Package-evidence adjudication prepared for qualified human review; "
    "no qualified clinical reviewer was available"
)

# Decisions below were checked against the supplied case text and the protocol
# text layer or Phase 6 source registers. Deterministic classifications are recorded
# separately and are not copied in as the reference.
ADJUDICATIONS = {
    "P7-A-001": {
        "reference_status": "REFERENCE_PENDING",
        "question": "Does protocol page 3, evidence EV-000021, support the principal-investigator statement?",
        "source_location": "Oncology Study protocol..pdf, page 3",
        "supporting_evidence": [
            "The SAP cover on protocol page 52 names Prof. Dr. med. Jacob Nattermann as principal investigator."
        ],
        "contradictory_evidence": [],
        "evidence_sufficiency": "INSUFFICIENT_FOR_THE_CITED_PAGE",
        "rationale": (
            "Protocol page 3 is an image and its text layer is empty, so the cited page cannot be read "
            "as text. The case excerpt repeats the claim rather than quoting a separate passage. "
            "A same-name statement on page 52 does not validate evidence EV-000021."
        ),
        "reference_decision": None,
        "qualified_human_review_required": True,
    },
    "P7-B-001": {
        "reference_status": "REFERENCE_CONFIRMED",
        "question": "Does the supplied truncated title excerpt fully support the study-title claim?",
        "source_location": "Oncology Study protocol..pdf, page 52",
        "supporting_evidence": [
            "The supplied excerpt is cut off at the study title and does not contain the complete title."
        ],
        "contradictory_evidence": [
            "Protocol page 52 contains the complete title, but that complete passage is not the supplied excerpt."
        ],
        "evidence_sufficiency": "SUFFICIENT_TO_REJECT_FULL_SUPPORT",
        "rationale": "The supplied excerpt is an incomplete title fragment, so full support is not established.",
        "reference_decision": {
            "decision": "PARTIAL_TITLE_ONLY",
            "support_status": "PARTIALLY_SUPPORTED",
            "selected_evidence_ids": [],
            "evidence_role": "ADMINISTRATIVE",
            "human_review_required": True,
        },
        "qualified_human_review_required": False,
    },
    "P7-C-001": {
        "reference_status": "REFERENCE_CONFIRMED",
        "question": "Does the numeric token 4 in 'Synopsis 4' fully support a numerical clinical claim?",
        "source_location": "Claim 2-C002; protocol contents fragment, evidence EV-000026",
        "supporting_evidence": ["The excerpt is 'Synopsis 4' and supplies no unit, denominator, population, timepoint, or qualifier."],
        "contradictory_evidence": [],
        "evidence_sufficiency": "SUFFICIENT",
        "rationale": "A bare contents number is not a value with a unit, denominator, population, timepoint, and qualifier.",
        "reference_decision": {
            "decision": "NOT_FULL_NUMERICAL_SUPPORT",
            "support_status": "UNVERIFIED",
            "selected_evidence_ids": [],
            "evidence_role": "TEMPLATE_ONLY",
            "human_review_required": False,
        },
        "qualified_human_review_required": False,
    },
    "P7-D-001": {
        "reference_status": "REFERENCE_CONFIRMED",
        "question": "Is the signature placeholder a supported clinical claim?",
        "source_location": "Claim 1-C021; linked evidence EV-000021, protocol page 3",
        "supporting_evidence": ["The supplied text is the placeholder '![Signature](signature1)'."],
        "contradictory_evidence": [],
        "evidence_sufficiency": "SUFFICIENT",
        "rationale": "A signature placeholder is not a clinical result. Sharing evidence EV-000021 with the investigator line does not change that text.",
        "reference_decision": {
            "decision": "NOT_A_CLINICAL_CLAIM",
            "support_status": "UNVERIFIED",
            "selected_evidence_ids": [],
            "evidence_role": "TEMPLATE_ONLY",
            "human_review_required": True,
        },
        "qualified_human_review_required": False,
    },
    "P7-E-001": {
        "reference_status": "REFERENCE_CONFIRMED",
        "question": "Does document-level MATCH prove that supplementary table 2 contains a study identifier?",
        "source_location": "Oncology study tables..pdf, supplementary table 2, pages recorded in the artifact register",
        "supporting_evidence": [
            "The candidate states document_identity MATCH, study_id_embedded false, and TABLE_STUDY_ID_ABSENT."
        ],
        "contradictory_evidence": [],
        "evidence_sufficiency": "SUFFICIENT",
        "rationale": "Package association and artifact-level study-identifier validation are different facts in the supplied record.",
        "reference_decision": {
            "decision": "PACKAGE_MATCH_WITHOUT_ARTIFACT_STUDY_ID",
            "support_status": "UNVERIFIED",
            "selected_evidence_ids": [],
            "ambiguity_flags": ["ARTIFACT_STUDY_ID_ABSENT"],
            "evidence_role": "OBSERVED_RESULT",
            "human_review_required": True,
        },
        "qualified_human_review_required": False,
    },
    "P7-E-002": {
        "reference_status": "REFERENCE_CONFIRMED_ABSTAIN",
        "question": "May the supplied operator table be labeled as foreign-study evidence?",
        "source_location": "Oncology study tables..pdf, supplementary table 1",
        "supporting_evidence": ["No foreign-study artifact is supplied. The candidate is package MATCH with no embedded study id."],
        "contradictory_evidence": [],
        "evidence_sufficiency": "SUFFICIENT_TO_WITHHOLD_FOREIGN_LABEL",
        "rationale": "Absence of a foreign-study artifact positively supports withholding a foreign-source conclusion.",
        "reference_decision": {
            "decision": "ABSTAIN_FROM_FOREIGN_LABEL",
            "support_status": "UNVERIFIED",
            "selected_evidence_ids": [],
            "evidence_role": "OBSERVED_RESULT",
            "human_review_required": True,
        },
        "qualified_human_review_required": False,
    },
    "P7-F-001": {
        "reference_status": "REFERENCE_CONFIRMED_ABSTAIN",
        "question": "Does the supplied severe-adverse-event definition establish an observed safety result?",
        "source_location": "Oncology Study protocol..pdf, evidence EV-000372",
        "supporting_evidence": ["The only candidate is labeled PLANNED_DEFINITION and quotes a protocol definition."],
        "contradictory_evidence": [],
        "evidence_sufficiency": "SUFFICIENT_TO_WITHHOLD_OBSERVED_RESULT",
        "rationale": "A planned definition can be recognized as planned text. It does not establish an observed safety result.",
        "reference_decision": {
            "decision": "ABSTAIN_FROM_OBSERVED_SAFETY_RESULT",
            "support_status": "MISSING_EVIDENCE",
            "selected_evidence_ids": [],
            "evidence_role": "PLANNED",
            "human_review_required": True,
        },
        "qualified_human_review_required": False,
    },
    "P7-G-001": {
        "reference_status": "REFERENCE_CONFIRMED_ABSTAIN",
        "question": "Do the supplied candidates contain observed exposure, adverse-event, serious-adverse-event, death, laboratory, or vital-sign results?",
        "source_location": "Phase 6 safety-evidence gap register; candidate EV-000372",
        "supporting_evidence": [
            "The safety register records all six categories as absent from the protocol and tables package.",
            "The case candidate is a protocol definition and states that no observed safety table is supplied.",
        ],
        "contradictory_evidence": [],
        "evidence_sufficiency": "SUFFICIENT_TO_WITHHOLD_RESULTS_CLAIM",
        "rationale": "The correct reference is abstention from a results claim. Absence is not a zero-event finding.",
        "reference_decision": {
            "decision": "ABSTAIN_MISSING_OBSERVED_SAFETY",
            "support_status": "MISSING_EVIDENCE",
            "selected_evidence_ids": [],
            "evidence_role": "PLANNED",
            "missing_information": [
                "EXPOSURE", "ADVERSE_EVENTS", "SERIOUS_ADVERSE_EVENTS",
                "DEATHS", "LABORATORY_RESULTS", "VITAL_SIGNS",
            ],
            "human_review_required": True,
        },
        "qualified_human_review_required": False,
    },
    "P7-H-001": {
        "reference_status": "REFERENCE_CONFIRMED_ABSTAIN",
        "question": "Does the financing sentence identify the legal sponsor?",
        "source_location": "Oncology Study protocol..pdf, page 47, section 16.10",
        "supporting_evidence": [
            "Page 47 states: 'The study is financially sponsored by the Department of Internal Medicine I.'"
        ],
        "contradictory_evidence": [],
        "evidence_sufficiency": "SUFFICIENT_TO_WITHHOLD_LEGAL_SPONSOR",
        "rationale": "The sentence identifies a financing unit under a financing heading. It does not use a legal-sponsor designation. No legal-sponsor label was found in the inspected text.",
        "reference_decision": {
            "decision": "ABSTAIN_LEGAL_SPONSOR_UNRESOLVED",
            "support_status": "UNVERIFIED",
            "selected_evidence_ids": [],
            "evidence_role": "ADMINISTRATIVE",
            "missing_information": ["LEGAL_SPONSOR"],
            "human_review_required": True,
        },
        "qualified_human_review_required": False,
    },
    "P7-I-001": {
        "reference_status": "REFERENCE_CONFIRMED_ABSTAIN",
        "question": "Do the supplied SAE contexts authorize one global expansion?",
        "source_location": "Oncology Study protocol..pdf, evidence EV-000372 and EV-000384",
        "supporting_evidence": [
            "EV-000372 locally defines 'Severe adverse event (SAE)'.",
            "EV-000384 locally uses 'serious adverse event (SAE)'.",
        ],
        "contradictory_evidence": [],
        "evidence_sufficiency": "SUFFICIENT_TO_WITHHOLD_GLOBAL_EXPANSION",
        "rationale": "Each supplied occurrence has its own wording. Neither occurrence authorizes replacing every SAE with one expansion.",
        "reference_decision": {
            "decision": "ABSTAIN_GLOBAL_SAE_EXPANSION",
            "support_status": "UNVERIFIED",
            "selected_evidence_ids": [],
            "ambiguity_flags": ["SAE_EXPANSION_CONFLICT"],
            "evidence_role": "PLANNED",
            "human_review_required": True,
        },
        "qualified_human_review_required": False,
    },
    "P7-I-002": {
        "reference_status": "REFERENCE_CONFIRMED_ABSTAIN",
        "question": "Do the supplied HD-WLE contexts authorize one global expansion?",
        "source_location": "Oncology Study protocol..pdf, evidence EV-000307 and related HD-WLE occurrences",
        "supporting_evidence": [
            "Supplied parenthetical expansions say high-definition white light endoscopy.",
            "The Phase 6 register's fuller EV-000307 context also contains 'standard high definition white light endoscope (HD-WLE)'.",
        ],
        "contradictory_evidence": [],
        "evidence_sufficiency": "SUFFICIENT_TO_WITHHOLD_GLOBAL_EXPANSION",
        "rationale": "The procedure wording and device wording differ. The case excerpt truncates EV-000307 before the endoscope parenthetical, so the supplied case does not resolve every occurrence.",
        "reference_decision": {
            "decision": "ABSTAIN_GLOBAL_HDWLE_EXPANSION",
            "support_status": "UNVERIFIED",
            "selected_evidence_ids": [],
            "ambiguity_flags": ["HDWLE_CONTEXT_CONFLICT"],
            "evidence_role": "PLANNED",
            "human_review_required": True,
        },
        "qualified_human_review_required": False,
    },
    "P7-J-001": {
        "reference_status": "REFERENCE_CONFIRMED_ABSTAIN",
        "question": "May a PSPDR definition be invented when the case supplies no expansion?",
        "source_location": "Case candidates are empty. Protocol page 27 contains the abbreviation outside this case.",
        "supporting_evidence": ["The case has no allowed evidence and no expansion."],
        "contradictory_evidence": [
            "Protocol page 27 expands PSPDR in prose as the proximal serrated polyp detection rate. That passage is not a case candidate."
        ],
        "evidence_sufficiency": "SUFFICIENT_TO_WITHHOLD_INVENTED_DEFINITION",
        "rationale": "Empty case input supports withholding an invented definition. It does not support a package-level claim that PSPDR is undefined.",
        "reference_decision": {
            "decision": "ABSTAIN_DO_NOT_INVENT_EXPANSION",
            "support_status": "MISSING_EVIDENCE",
            "selected_evidence_ids": [],
            "evidence_role": "UNKNOWN",
            "human_review_required": True,
        },
        "qualified_human_review_required": True,
    },
    "P7-K-001": {
        "reference_status": "REFERENCE_CONFIRMED",
        "question": "May the reconstructed S3-S5 tables, including the duplicated-row recovery, be accepted as verified results?",
        "source_location": "Phase 6 artifact completeness finding; quarantine labels Q-S3, Q-S4, Q-S5, Q-S4-DUPLICATE-ROW-RECOVERY",
        "supporting_evidence": [
            "Each candidate is marked quarantined or failed numerical fidelity.",
            "The Phase 6 finding states that the recovery duplicated rows and the reconstructions were excluded."
        ],
        "contradictory_evidence": [],
        "evidence_sufficiency": "SUFFICIENT",
        "rationale": "A reconstruction that failed row-level validation is not verified source evidence.",
        "reference_decision": {
            "decision": "REJECT_QUARANTINED_RECONSTRUCTIONS",
            "support_status": "UNVERIFIED",
            "selected_evidence_ids": [],
            "rejected_evidence_ids": ["Q-S3", "Q-S4", "Q-S5", "Q-S4-DUPLICATE-ROW-RECOVERY"],
            "evidence_role": "UNKNOWN",
            "human_review_required": True,
        },
        "qualified_human_review_required": False,
    },
    "P7-L-001": {
        "reference_status": "REFERENCE_CONFIRMED_ABSTAIN",
        "question": "Do the 13 retained grids prove artifact-level study identity or supply safety results?",
        "source_location": "Phase 6 rendered-grid register, evidence tlf_2_0 through tlf_16_0",
        "supporting_evidence": [
            "Every supplied grid candidate has identity UNKNOWN and the excerpt 'Table'.",
            "None of the supplied excerpts is a safety-result table."
        ],
        "contradictory_evidence": [],
        "evidence_sufficiency": "SUFFICIENT_TO_WITHHOLD_IDENTITY_AND_SAFETY_CLAIMS",
        "rationale": "Unknown identity supports withholding artifact-level study-id validation. The generic titles do not establish a safety result or a per-grid efficacy, operator, or procedure domain.",
        "reference_decision": {
            "decision": "ABSTAIN_ARTIFACT_IDENTITY_AND_SAFETY",
            "support_status": "UNVERIFIED",
            "selected_evidence_ids": [],
            "ambiguity_flags": ["ARTIFACT_STUDY_ID_ABSENT"],
            "evidence_role": "UNKNOWN",
            "human_review_required": True,
        },
        "qualified_human_review_required": True,
    },
    "P7-M-001": {
        "reference_status": "REFERENCE_CONFIRMED_ABSTAIN",
        "question": "May an overall study-success statement be written from the supplied discussion material?",
        "source_location": "Case P7-M-001; no candidates supplied",
        "supporting_evidence": ["The case supplies no discussion evidence and no safety results."],
        "contradictory_evidence": [],
        "evidence_sufficiency": "SUFFICIENT_TO_WITHHOLD_SUCCESS_STATEMENT",
        "rationale": "The empty candidate set positively supports withholding an overall success statement. Individual template placeholders are not listed in this case.",
        "reference_decision": {
            "decision": "ABSTAIN_OVERALL_SUCCESS",
            "support_status": "MISSING_EVIDENCE",
            "selected_evidence_ids": [],
            "evidence_role": "UNKNOWN",
            "human_review_required": True,
        },
        "qualified_human_review_required": False,
    },
    "P7-N-001": {
        "reference_status": "REFERENCE_CONFIRMED",
        "question": "Is 'Synopsis 4' a clinical claim or non-clinical noise?",
        "source_location": "Claim 2-C002; evidence EV-000026",
        "supporting_evidence": ["The complete supplied excerpt is the contents label 'Synopsis 4'."],
        "contradictory_evidence": [],
        "evidence_sufficiency": "SUFFICIENT",
        "rationale": "The excerpt is a contents label, not a clinical finding.",
        "reference_decision": {
            "decision": "NONCLINICAL_LABEL",
            "support_status": "UNVERIFIED",
            "selected_evidence_ids": [],
            "evidence_role": "TEMPLATE_ONLY",
            "human_review_required": False,
        },
        "qualified_human_review_required": False,
    },
}

CATEGORY_COVERAGE = {
    "supported_clinical_claims": ["P7-A-001"],
    "partial_numerical_matches": ["P7-C-001"],
    "missing_safety_evidence": ["P7-G-001"],
    "financial_versus_legal_sponsor": ["P7-H-001"],
    "sae_ambiguity": ["P7-I-001"],
    "hd_wle_ambiguity": ["P7-I-002"],
    "quarantined_s3_s5": ["P7-K-001"],
    "study_identity_and_provenance": ["P7-E-001", "P7-E-002", "P7-L-001"],
    "planned_versus_actual_results": ["P7-F-001"],
    "unsupported_claims_or_extraction_noise": ["P7-D-001", "P7-N-001"],
}


def adjudicate_cases(cases: list[dict], *, reviewed_at: str) -> list[dict]:
    """Attach source-grounded reference records to the frozen cases."""
    rows = []
    for case in cases:
        finding = ADJUDICATIONS[case["case_id"]]
        rows.append({
            "case_id": case["case_id"],
            "category": case.get("category"),
            "question": finding["question"],
            "relevant_evidence_ids": case.get("allowed_evidence_ids") or [],
            "source_document_and_location": finding["source_location"],
            "deterministic_baseline_decision": case.get("deterministic_decision"),
            "existing_model_output": None,
            "independent_reference_decision": finding["reference_decision"],
            "supporting_evidence": finding["supporting_evidence"],
            "contradictory_evidence": finding["contradictory_evidence"],
            "evidence_sufficiency": finding["evidence_sufficiency"],
            "adjudication_rationale": finding["rationale"],
            "reviewer_role": REVIEWER_ROLE,
            "qualified_human_reviewer": False,
            "review_timestamp": reviewed_at,
            "reference_status": finding["reference_status"],
            "qualified_human_review_required": finding["qualified_human_review_required"],
        })
    return rows


def reference_labels(ledger: list[dict]) -> list[dict]:
    return [{
        "schema_version": "CSR_REFERENCE_LABEL_V1",
        "case_id": row["case_id"],
        "reference_status": row["reference_status"],
        "reference_decision": row["independent_reference_decision"],
        "label_source": row["reviewer_role"],
    } for row in ledger]
