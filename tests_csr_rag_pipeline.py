"""Unit and regression tests for csr_rag_pipeline.py (The 7-Phase Architecture).
"""
import os
import json
import pytest
from csr_rag_pipeline import (
    VectorDB,
    VectorChunk,
    JevClient,
    GemmaClient,
    classify_and_store,
    generate_search_intents,
    retrieve_and_gatekeep,
    generate_csr_draft,
    inject_raw_tables,
    verify_hallucinations,
    compile_final_csr,
    run_csr_pipeline,
    NOT_FOUND_MESSAGE,
    JEV_DROP_THRESHOLD
)

SAMPLE_RAW_CHUNKS = [
    {
        "text": "Protocol Section 4.1 Study Objectives: The primary objective is to evaluate efficacy of Drug X 50mg compared to placebo in patients with advanced solid tumors.",
        "document_name": "Protocol.pdf",
        "original_heading": "4.1 Objectives",
        "raw_markdown": "Protocol Section 4.1 Study Objectives"
    },
    {
        "text": "SAP Section 8.2 Statistical Methodology: The primary endpoint analysis will be conducted on the Intent-to-Treat (ITT) population using a stratified proportional hazards model. Missing data will be handled via MMRM.",
        "document_name": "SAP.pdf",
        "original_heading": "8.2 Statistical Model",
        "raw_markdown": "SAP Section 8.2 Statistical Methodology"
    },
    {
        "text": "Table 14.2.1 Primary Efficacy Analysis: Treatment Arm (n=150) vs Placebo (n=150). Hazard Ratio 0.68, 95% CI (0.52, 0.89), p=0.0042. Objective response rate was 42.0% vs 21.3%.",
        "document_name": "TLF_Efficacy.pdf",
        "original_heading": "Table 14.2.1 Primary Efficacy",
        "raw_markdown": "| Treatment Arm | n | Response Rate | Hazard Ratio | p-value |\n|---|---|---|---|---|\n| Drug X 50mg | 150 | 42.0% | 0.68 (0.52, 0.89) | 0.0042 |\n| Placebo | 150 | 21.3% | Reference | - |"
    },
    {
        "text": "Confidential. Page 1 of 45. All rights reserved by Acme Biopharma GmbH.",
        "document_name": "Header_Footer.pdf",
        "original_heading": "Footer",
        "raw_markdown": "Confidential footer text"
    }
]


def test_phase1_classify_and_store():
    """Phase 1: Ingest, Jev Choice triage, and store in Vector DB."""
    vdb = VectorDB("test_collection")
    chunks = classify_and_store(SAMPLE_RAW_CHUNKS, vector_db=vdb)
    
    assert len(chunks) == 4
    # Check Jev Choice classifications
    types = [c.source_type for c in chunks]
    assert "Protocol" in types
    assert "SAP" in types
    assert "TLF" in types
    assert "Irrelevant" in types

    # Check vector DB storage
    assert len(vdb.chunks) == 4
    tlf_chunk = next(c for c in vdb.chunks if c.source_type == "TLF")
    assert "Table 14.2.1" in tlf_chunk.text
    assert "Drug X 50mg" in tlf_chunk.raw_markdown


def test_phase2_generate_search_intents():
    """Phase 2: Gemma 3 12B Intent Generation (The Asthra Method)."""
    heading = "11.4.1 Primary Efficacy Results"
    intents = generate_search_intents(heading)

    assert isinstance(intents, dict)
    assert "protocol_intent" in intents
    assert "sap_intent" in intents
    assert "tlf_intent" in intents
    assert len(intents["protocol_intent"]) > 10
    assert len(intents["sap_intent"]) > 10
    assert len(intents["tlf_intent"]) > 10


def test_phase3_retrieve_and_gatekeep_pass():
    """Phase 3: Beseek Retrieval and Jev Score Gatekeeper (Passed threshold >= 0.85)."""
    vdb = VectorDB("test_collection_p3")
    classify_and_store(SAMPLE_RAW_CHUNKS, vector_db=vdb)

    intents = {
        "protocol_intent": "primary objective study design efficacy",
        "sap_intent": "statistical methodology proportional hazards model",
        "tlf_intent": "Primary Efficacy Analysis Hazard Ratio p-value"
    }

    heading = "11.4.1 Primary Efficacy Results"
    passed, bundle = retrieve_and_gatekeep(intents, heading, vector_db=vdb)

    assert passed is True
    assert isinstance(bundle, dict)
    assert "protocol_chunks" in bundle
    assert "sap_chunks" in bundle
    assert "tlf_chunks" in bundle
    assert bundle["score"] >= JEV_DROP_THRESHOLD
    assert bundle["top_tlf_chunk"].source_type == "TLF"


def test_phase3_retrieve_and_gatekeep_drop_rule():
    """Phase 3: The Drop Rule - if top TLF score < 0.85, return False and NOT_FOUND_MESSAGE."""
    vdb = VectorDB("test_collection_drop")
    # Only store irrelevant or non-matching chunks
    classify_and_store([
        {"text": "Random non-clinical remark", "document_name": "memo.txt", "raw_markdown": "none"}
    ], vector_db=vdb)

    intents = {
        "protocol_intent": "non-existent",
        "sap_intent": "non-existent",
        "tlf_intent": "non-existent"
    }

    heading = "12.4 Deaths and Fatal Events"
    passed, msg = retrieve_and_gatekeep(intents, heading, vector_db=vdb)

    assert passed is False
    assert msg == NOT_FOUND_MESSAGE


def test_phase4_generate_csr_draft():
    """Phase 4: RxCSR Gemma Drafting with 10-15 line rule and [Insert Markdown Table]."""
    heading = "11.4.1 Primary Efficacy Results"
    p_chunks = ["Primary objective is efficacy of Drug X [Protocol: Section 4.1]."]
    s_chunks = ["Primary analysis model: Cox proportional hazards on ITT [SAP: Section 8.2]."]
    t_chunks = ["HR 0.68, p=0.0042, response rate 42% [TLF: Table 14.2.1]."]

    draft = generate_csr_draft(heading, p_chunks, s_chunks, t_chunks)

    assert isinstance(draft, str)
    assert "[Insert Markdown Table]" in draft
    assert "**Summary:**" in draft or "Summary" in draft
    assert "**Caption:**" in draft or "Caption" in draft


def test_phase5_inject_raw_tables():
    """Phase 5: Quarto Method programmatic unaltered raw table injection."""
    drafted_text = (
        "**Table 11.4.1 Efficacy**\n\n"
        "**Summary:** Triangulated clinical summary [Protocol: Section 4.1].\n\n"
        "[Insert Markdown Table]\n\n"
        "**Caption:** Primary analysis set."
    )
    raw_table = "| Arm | n | p-value |\n|---|---|---|\n| Drug X | 150 | 0.0042 |"

    assembled = inject_raw_tables(drafted_text, raw_table)

    assert "[Insert Markdown Table]" not in assembled
    assert raw_table in assembled
    assert "0.0042" in assembled


def test_phase6_verify_hallucinations():
    """Phase 6: Jev Noul verification checks claims against source chunks."""
    source_chunks = [
        "Patient count n=150 in Drug X arm. Hazard ratio was 0.68 with p=0.0042."
    ]

    # Clean text: numbers are present in source
    clean_text = "Analysis of n=150 patients demonstrated hazard ratio 0.68 (p=0.0042)."
    is_hallucination = verify_hallucinations(clean_text, source_chunks)
    assert is_hallucination is False

    # Hallucinated text: introduces completely fabricated patient count and p-values
    hallucinated_text = "Analysis of n=987 patients demonstrated cure rate 99.4% with p=0.000001."
    is_hallucination_detected = verify_hallucinations(hallucinated_text, source_chunks)
    assert is_hallucination_detected is True


def test_phase7_compile_final_csr(tmp_path):
    """Phase 7: Sequential stitching and export to .docx and .md."""
    sections = {
        "11.4.1 Efficacy Results": "Summary of efficacy.\n\n| Arm | p-value |\n|---|---|\n| A | 0.01 |",
        "10.1 Patient Disposition": "Disposition summary.",
        "12.2.1 Adverse Events Overview": "Safety summary."
    }
    
    out_docx = str(tmp_path / "test_csr.docx")
    result_path = compile_final_csr(sections, output_format="docx", output_path=out_docx)
    
    assert os.path.exists(result_path)
    assert os.path.getsize(result_path) > 1000


def test_end_to_end_run_csr_pipeline(tmp_path):
    """End-to-End Orchestrator testing Phase 1 through Phase 7."""
    out_docx = str(tmp_path / "pipeline_final.docx")
    result = run_csr_pipeline(
        raw_chunks_list=SAMPLE_RAW_CHUNKS,
        target_headings=["11.4.1 Primary Efficacy Results", "99.9 Nonexistent Section"],
        output_docx_path=out_docx
    )

    assert result["status"] == "SUCCESS"
    assert os.path.exists(result["output_file"])
    # 11.4.1 should be populated with table injected
    assert "11.4.1 Primary Efficacy Results" in result["sections"]
    # 99.9 should hit the drop rule and output the required message
    assert result["sections"]["99.9 Nonexistent Section"] == NOT_FOUND_MESSAGE
