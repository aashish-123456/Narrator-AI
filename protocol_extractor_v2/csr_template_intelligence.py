"""CSR template tree and versioned expected-content contracts.

Heading identity is the title path, not the printed number. Two templates can use
"9.1" for different topics; the contract follows the heading text and its parent.
Contracts are derived from the existing semantic family engine and stored for reuse.
GPT-OSS is not called here unless a caller passes use_llm=True to the optional refine hook.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

CONTRACT_VERSION = "expected-contract-1"

_SEMANTIC_PROFILES = {
    "table of contents": {
        "purpose": "Deterministic navigation generated from the preserved template hierarchy.",
        "types": ["METADATA"], "sources": [], "statuses": [], "domain": "frontmatter",
        "artifacts": [], "narrative": "NONE", "missing": "GENERATE_FROM_TEMPLATE",
        "rules": ["must contain every required template heading", "must not be populated from study evidence"]},
    "list of abbreviations and definition of terms": {
        "purpose": "Define abbreviations and terms used in the rendered CSR and required artifacts.",
        "types": ["TABLE"], "sources": ["PROTOCOL", "SAP", "TLF"], "statuses": ["MIXED"],
        "domain": "abbreviations", "artifacts": ["TABLE"], "narrative": "NONE",
        "missing": "EMPTY_VALIDATED_LIST",
        "rules": ["every expansion requires source provenance", "unresolved meanings remain flagged"]},
    "patient information and consent": {
        "purpose": "Describe patient information and informed-consent requirements and documented conduct.",
        "types": ["TEXT"], "sources": ["PROTOCOL"], "statuses": ["PLANNED"], "domain": "ethics",
        "artifacts": [], "missing": "NOT_AVAILABLE",
        "rules": ["do not turn a planned consent requirement into evidence of actual conduct"]},
    "therapeutic area": {
        "purpose": "Summarize the disease or clinical setting relevant to the study.",
        "types": ["TEXT"], "sources": ["PROTOCOL"], "statuses": ["PLANNED"], "domain": "introduction",
        "artifacts": [], "missing": "NOT_AVAILABLE", "rules": ["exclude observed efficacy and safety results"]},
    "rationale for the study": {
        "purpose": "Explain the scientific and clinical reason for conducting the study.",
        "types": ["TEXT"], "sources": ["PROTOCOL"], "statuses": ["PLANNED"], "domain": "introduction",
        "artifacts": [], "missing": "NOT_AVAILABLE", "rules": ["retain cited protocol references", "exclude observed results"]},
    "withdrawal of patients from therapy or assessment": {
        "purpose": "Report protocol-defined withdrawal criteria and procedures, not actual discontinuation counts.",
        "types": ["TEXT"], "sources": ["PROTOCOL"], "statuses": ["PLANNED"], "domain": "eligibility",
        "artifacts": [], "missing": "NOT_AVAILABLE", "rules": ["actual disposition belongs in Study Population"]},
    "changes in the conduct of the study or planned analyses": {
        "purpose": "Describe documented departures from planned conduct or analyses and their rationale.",
        "types": ["TEXT", "TABLE"], "sources": ["PROTOCOL", "SAP", "TLF"], "statuses": ["MIXED"],
        "domain": "amendments", "artifacts": ["TABLE"], "missing": "NOT_AVAILABLE",
        "rules": ["distinguish protocol amendments, SAP changes, and observed deviations"]},
    "data sets analysed": {
        "purpose": "Identify actual analysis populations and the participants included in each.",
        "types": ["TEXT", "TABLE"], "sources": ["SAP", "TLF"], "statuses": ["PLANNED_METHOD", "ACTUAL"],
        "domain": "population", "artifacts": ["TABLE"], "missing": "NOT_AVAILABLE",
        "rules": ["SAP defines populations", "TLF establishes actual analysed counts"]},
    "handling of dropouts or missing data": {
        "purpose": "Describe missing-data methodology and report relevant dropout or missingness results.",
        "types": ["TEXT", "TABLE"], "sources": ["SAP", "TLF"], "statuses": ["PLANNED_METHOD", "ACTUAL"],
        "domain": "statistics", "artifacts": ["TABLE"], "missing": "NOT_AVAILABLE",
        "rules": ["do not infer imputation from result values"]},
    "tabulation of individual response data": {
        "purpose": "Reference or present validated patient-level efficacy response listings.",
        "types": ["TEXT", "LISTING"], "sources": ["TLF"], "statuses": ["ACTUAL"],
        "domain": "efficacy", "artifacts": ["LISTING"], "narrative": "REFERENCE_ONLY",
        "missing": "NOT_AVAILABLE", "rules": ["do not reconstruct patient-level rows from summaries"]},
    "by patient displays": {
        "purpose": "Reference validated individual-patient efficacy displays or trajectories.",
        "types": ["TEXT", "TABLE", "FIGURE", "LISTING"], "sources": ["TLF"], "statuses": ["ACTUAL"],
        "domain": "efficacy", "artifacts": ["TABLE", "FIGURE", "LISTING"],
        "narrative": "REFERENCE_ONLY", "missing": "NOT_AVAILABLE",
        "rules": ["group summaries are not by-patient displays"]},
    "drug dose and relationship to response": {
        "purpose": "Present dose- or exposure-response analyses that link dose or exposure to an efficacy response.",
        "types": ["TEXT", "TABLE", "FIGURE"], "sources": ["TLF", "SAP", "PROTOCOL"],
        "statuses": ["ACTUAL", "PLANNED_METHOD"], "domain": "efficacy",
        "artifacts": ["TABLE", "FIGURE"], "narrative": "REFERENCE_ONLY",
        "missing": "NOT_APPLICABLE",
        "rules": ["a regimen or pharmacokinetic table without a response linkage is not sufficient",
                  "do not use this heading for planned dosing instructions"]},
    "statistical and analytical issues": {
        "purpose": "Describe analytical issues such as sensitivity, multiplicity, assumptions, or estimand changes.",
        "types": ["TEXT", "TABLE"], "sources": ["SAP", "TLF"],
        "statuses": ["PLANNED_METHOD", "ACTUAL"], "domain": "statistics",
        "artifacts": ["TABLE"], "missing": "NOT_APPLICABLE",
        "rules": ["ordinary efficacy result tables are not analytical-issue evidence merely because they contain a p-value"]},
    "adverse events": {
        "purpose": "Introduce the adverse-event framework and direct detailed results to the adverse-event subsections.",
        "types": ["TEXT"], "sources": ["PROTOCOL", "SAP", "TLF"], "statuses": ["MIXED"],
        "domain": "ae", "artifacts": [], "missing": "CHILD_SECTION_STATUS",
        "rules": ["do not place incidence, serious-event, death, or listing tables in the parent heading"]},
    "incidence of adverse events": {
        "purpose": "Report actual adverse-event incidence by the template's requested groupings.",
        "types": ["TEXT", "TABLE"], "sources": ["TLF", "SAP", "PROTOCOL"], "statuses": ["ACTUAL"],
        "domain": "ae", "artifacts": ["TABLE"], "missing": "NOT_AVAILABLE",
        "rules": ["serious-event, death, laboratory, and exposure tables require their own headings"]},
    "treatment related adverse events": {
        "purpose": "Report adverse events classified by the study's causal-relationship criteria.",
        "types": ["TEXT", "TABLE"], "sources": ["TLF", "SAP", "PROTOCOL"], "statuses": ["ACTUAL"],
        "domain": "ae", "artifacts": ["TABLE"], "missing": "NOT_AVAILABLE",
        "rules": ["all-event incidence is not a substitute for a relationship-classified display"]},
    "references": {
        "purpose": "List references actually cited by the generated CSR or required by the template.",
        "types": ["REFERENCE"], "sources": ["PROTOCOL", "SAP"], "statuses": ["MIXED"],
        "domain": "references", "artifacts": [], "narrative": "REFERENCE_LIST",
        "missing": "EMPTY_VALIDATED_LIST", "rules": ["do not fabricate bibliographic entries"]},
    "title page": {
        "purpose": "Identify the study, protocol, sponsor, report and required signatories.",
        "types": ["METADATA", "TEXT"], "sources": ["PROTOCOL"], "statuses": ["PLANNED"],
        "domain": "identity", "artifacts": [], "missing": "FIELD_LEVEL_NOT_AVAILABLE",
        "rules": ["protocol identity is authoritative", "do not invent study dates or signatories"]},
    "synopsis": {
        "purpose": "Summarize planned design, methods and supported actual results using source ownership.",
        "types": ["TEXT", "TABLE"], "sources": ["PROTOCOL", "SAP", "TLF"], "statuses": ["MIXED"],
        "domain": "synopsis", "artifacts": ["TABLE"], "missing": "FIELD_LEVEL_NOT_AVAILABLE",
        "rules": ["planned and analysed populations remain distinct", "objectives and endpoints remain distinct"]},
    "study population": {
        "purpose": "Report actual participant disposition, analysed populations and protocol deviations.",
        "types": ["TEXT", "TABLE", "FIGURE", "LISTING"], "sources": ["PROTOCOL", "SAP", "TLF"],
        "statuses": ["MIXED"], "domain": "population", "artifacts": ["TABLE", "FIGURE", "LISTING"],
        "missing": "CHILD_SECTION_STATUS", "rules": ["actual counts require TLF evidence"]},
    "selection of study population": {
        "purpose": "Describe the planned population and protocol-defined eligibility and withdrawal framework.",
        "types": ["TEXT"], "sources": ["PROTOCOL"], "statuses": ["PLANNED"],
        "domain": "eligibility", "artifacts": [], "missing": "CHILD_SECTION_STATUS",
        "rules": ["do not replace planned eligibility with actual disposition"]},
    "determination of sample size": {
        "purpose": "Describe the planned sample-size assumptions, method and resulting target.",
        "types": ["TEXT"], "sources": ["PROTOCOL", "SAP"], "statuses": ["PLANNED", "PLANNED_METHOD"],
        "domain": "statistics", "artifacts": [], "missing": "NOT_AVAILABLE",
        "rules": ["actual enrolment must not replace planned sample size"]},
    "safety evaluation": {
        "purpose": "Organize actual safety results by the template's independent safety subdomains.",
        "types": ["TEXT", "TABLE", "FIGURE", "LISTING"], "sources": ["PROTOCOL", "SAP", "TLF"],
        "statuses": ["MIXED"], "domain": "safety", "artifacts": ["TABLE", "FIGURE", "LISTING"],
        "missing": "CHILD_SECTION_STATUS",
        "rules": ["each child safety subdomain requires independently relevant evidence"]},
    "concomittant medication": {
        "purpose": "Document concomitant medications reported during the study safety evaluation.",
        "types": ["TEXT", "TABLE"], "sources": ["PROTOCOL", "SAP", "TLF"], "statuses": ["MIXED"],
        "domain": "safety", "artifacts": ["TABLE"], "missing": "NOT_APPLICABLE",
        "rules": ["prior and concomitant therapy rules live in Section 9.4.7"]},
    "concomitant medication": {
        "purpose": "Document concomitant medications reported during the study safety evaluation.",
        "types": ["TEXT", "TABLE"], "sources": ["PROTOCOL", "SAP", "TLF"], "statuses": ["MIXED"],
        "domain": "safety", "artifacts": ["TABLE"], "missing": "NOT_APPLICABLE",
        "rules": ["prior and concomitant therapy rules live in Section 9.4.7"]},
    "safety conclusions": {
        "purpose": "Synthesize only validated safety findings already presented in Section 12.",
        "types": ["TEXT"], "sources": ["TLF", "SAP", "PROTOCOL"], "statuses": ["MIXED"],
        "domain": "safety", "artifacts": [], "missing": "NOT_AVAILABLE",
        "rules": ["introduce no new result", "do not claim well tolerated without direct support"]},
    "discussion and overall conclusions": {
        "purpose": "Interpret validated efficacy and safety findings against objectives, with limitations.",
        "types": ["TEXT"], "sources": ["PROTOCOL", "SAP", "TLF"], "statuses": ["MIXED"],
        "domain": "discussion", "artifacts": [], "missing": "REVIEW_REQUIRED",
        "rules": ["introduce no new numerical result", "preserve uncertainty", "do not infer study success"]},
    "tables figures and graphs": {
        "purpose": "Provide the complete validated study-specific artifact registry required by the template.",
        "types": ["TABLE", "FIGURE", "LISTING"], "sources": ["TLF"], "statuses": ["ACTUAL"],
        "domain": "artifact_registry", "artifacts": ["TABLE", "FIGURE", "LISTING"],
        "narrative": "NONE", "missing": "EMPTY_VALIDATED_REGISTRY",
        "rules": ["include all validated artifacts, including those used in body sections", "deduplicate by source artifact identity"]},
    "appendices": {
        "purpose": "Preserve required supporting documents, listings and template-mandated appendices.",
        "types": ["REFERENCE", "LISTING", "TABLE", "FIGURE"], "sources": ["PROTOCOL", "SAP", "TLF"],
        "statuses": ["MIXED"], "domain": "appendices", "artifacts": ["LISTING", "TABLE", "FIGURE"],
        "narrative": "REFERENCE_ONLY", "missing": "REVIEW_REQUIRED",
        "rules": ["include only available and required supporting material"]},
}


def _profile_for_title(title: str) -> dict | None:
    """Match a semantic profile without changing the displayed heading or its stable ID."""
    from csr_contract_coverage import normalize_title
    observed = normalize_title(title)
    exact = [profile for key, profile in _SEMANTIC_PROFILES.items()
             if normalize_title(key)["spaced"] == observed["spaced"]]
    if len(exact) == 1:
        return exact[0]
    compact = [profile for key, profile in _SEMANTIC_PROFILES.items()
               if normalize_title(key)["compact"] == observed["compact"]]
    return compact[0] if len(compact) == 1 else None


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return s[:80] or "untitled"


def stable_heading_id(title: str, parent_id: str = "") -> str:
    slug = _slug(title)
    return f"{parent_id}/{slug}" if parent_id else slug


def hierarchy_level(number: str) -> int:
    parts = [p for p in (number or "").split(".") if p.strip()]
    return max(1, len(parts))


@dataclass
class TemplateNode:
    heading_id: str
    heading_number: str
    heading_title: str
    parent_heading_id: str = ""
    hierarchy_level: int = 1
    children: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "heading_id": self.heading_id,
            "heading_number": self.heading_number,
            "heading_title": self.heading_title,
            "parent_heading_id": self.parent_heading_id,
            "hierarchy_level": self.hierarchy_level,
            "children": [c.to_dict() for c in self.children],
        }


@dataclass
class ExpectedContentContract:
    heading_id: str
    heading_number: str
    heading_title: str
    parent_heading_id: str = ""
    hierarchy_level: int = 1
    heading_purpose: str = ""
    expected_questions: list = field(default_factory=list)
    expected_content_types: list = field(default_factory=list)
    required_content_concepts: list = field(default_factory=list)
    optional_content_concepts: list = field(default_factory=list)
    expected_source_types: list = field(default_factory=list)
    preferred_fact_statuses: list = field(default_factory=list)
    required_evidence_types: list = field(default_factory=list)
    preferred_artifact_types: list = field(default_factory=list)
    excluded_content_concepts: list = field(default_factory=list)
    source_priority: list = field(default_factory=list)
    narrative_mode: str = ""
    table_policy: str = "OPTIONAL"
    figure_policy: str = "OPTIONAL"
    citation_policy: str = "TRACE_SELECTED_EVIDENCE"
    cross_section_dependencies: list = field(default_factory=list)
    missing_evidence_behavior: str = "NOT_AVAILABLE"
    validation_rules: list = field(default_factory=list)
    contract_version: str = CONTRACT_VERSION
    contract_confidence: float = 0.0
    human_review_required: bool = True
    domain: str = ""
    legacy_heading_key: str = ""

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}


def build_template_tree(headings=None) -> list[TemplateNode]:
    """Build a forest. `headings` rows are (number, title, parent_number)."""
    import csr_content_contracts as cc
    rows = list(headings or cc.CSR_HEADINGS)
    nodes: dict[str, TemplateNode] = {}
    stable_by_number: dict[str, str] = {}
    ordered = []
    for row in rows:
        number, title = row[0], row[1]
        parent_number = row[2] if len(row) > 2 else ""
        parent_stable = stable_by_number.get(parent_number, "")
        hid = stable_heading_id(title, parent_stable)
        if hid in nodes:
            hid = f"{hid}-{_slug(number)}"
        node = TemplateNode(
            heading_id=hid, heading_number=str(number), heading_title=title,
            parent_heading_id=parent_stable, hierarchy_level=hierarchy_level(str(number)),
        )
        nodes[hid] = node
        stable_by_number[str(number)] = hid
        ordered.append(node)
        if parent_stable and parent_stable in nodes:
            nodes[parent_stable].children.append(node)
    return ordered


def contract_for_heading(number: str, title: str, parent_number: str = "",
                         parent_stable: str = "") -> ExpectedContentContract:
    """Interpret one heading from its title and parent, using the existing family engine."""
    import csr_content_contracts as cc
    legacy = cc.build_content_contract(str(number), f"{number} {title}", parent_number)
    sig = cc.concept_signature(legacy.domain)
    hid = stable_heading_id(title, parent_stable)
    types = legacy.expected_content_types()
    confidence = 0.85 if legacy.domain else 0.45
    review = confidence < 0.6 or legacy.primary_evidence_status == cc.MIXED
    questions = [legacy.purpose] if legacy.purpose else []
    rules = [
        "selected evidence ids must exist in the registry",
        "do not fabricate missing facts",
        f"preferred fact status {legacy.primary_evidence_status}",
    ]
    if str(number) == "9.7.1" or legacy.domain == "statistics":
        rules.append("actual TLF results are not statistical methodology")
    if legacy.domain == "objectives":
        rules.append("do not infer an objective from an endpoint or a result table")
    contract = ExpectedContentContract(
        heading_id=hid,
        heading_number=str(number),
        heading_title=legacy.heading_title or title,
        parent_heading_id=parent_stable,
        hierarchy_level=hierarchy_level(str(number)),
        heading_purpose=legacy.purpose,
        expected_questions=questions,
        expected_content_types=types,
        required_content_concepts=[sig["accept"]] if sig.get("accept") else [],
        optional_content_concepts=[],
        expected_source_types=list(legacy.expected_source_types),
        preferred_fact_statuses=[legacy.primary_evidence_status],
        required_evidence_types=list(legacy.expected_source_types),
        preferred_artifact_types=[t for t in types if t in ("TABLE", "FIGURE", "LISTING")],
        excluded_content_concepts=[sig["reject"]] if sig.get("reject") else [],
        source_priority=list(legacy.expected_source_types),
        narrative_mode=legacy.writing_style if legacy.expected_text else "NONE",
        table_policy="REQUIRED" if legacy.expected_tables else "OPTIONAL",
        figure_policy="REQUIRED" if legacy.expected_figures else "OPTIONAL",
        missing_evidence_behavior=legacy.fallback_behavior,
        validation_rules=rules,
        contract_confidence=confidence,
        human_review_required=review,
        domain=legacy.domain,
        legacy_heading_key=str(number),
    )
    profile = _profile_for_title(title)
    if profile:
        contract.heading_purpose = profile["purpose"]
        contract.expected_questions = [profile["purpose"]]
        contract.expected_content_types = list(profile["types"])
        contract.expected_source_types = list(profile["sources"])
        contract.source_priority = list(profile["sources"])
        contract.required_evidence_types = list(profile["sources"])
        contract.preferred_fact_statuses = list(profile["statuses"])
        contract.preferred_artifact_types = list(profile["artifacts"])
        contract.domain = profile["domain"]
        contract.narrative_mode = profile.get("narrative", "concise_cs_report_prose")
        contract.table_policy = "REQUIRED" if "TABLE" in profile["artifacts"] else "OPTIONAL"
        contract.figure_policy = "REQUIRED" if "FIGURE" in profile["artifacts"] else "OPTIONAL"
        contract.missing_evidence_behavior = profile["missing"]
        contract.validation_rules = [
            "selected evidence ids must exist in the current package",
            "foreign-study evidence is prohibited",
            *profile["rules"],
        ]
        contract.contract_confidence = 0.95
        contract.human_review_required = contract.missing_evidence_behavior == "REVIEW_REQUIRED"
    return contract


def build_contracts(headings=None) -> dict:
    """{stable_heading_id: ExpectedContentContract}. Same title path is reused; the number is display only."""
    import csr_content_contracts as cc
    rows = list(headings or cc.CSR_HEADINGS)
    stable_by_number: dict[str, str] = {}
    out = {}
    for row in rows:
        number, title = row[0], row[1]
        parent_number = row[2] if len(row) > 2 else ""
        parent_stable = stable_by_number.get(parent_number, "")
        contract = contract_for_heading(str(number), title, parent_number, parent_stable)
        if contract.heading_id in out:
            contract.heading_id = f"{contract.heading_id}-{_slug(str(number))}"
        stable_by_number[str(number)] = contract.heading_id
        out[contract.heading_id] = contract
    _link_dependencies(out)
    return out


def _link_dependencies(contracts: dict) -> None:
    """Point result headings at the planned-objective and statistical-method nodes in this template."""
    by_domain: dict[str, list] = {}
    for contract in contracts.values():
        by_domain.setdefault(contract.domain or "", []).append(contract.heading_id)
    for contract in contracts.values():
        deps = []
        if contract.domain in ("efficacy", "ae", "sae", "death", "labs", "vitals", "exposure", "disposition"):
            deps.extend(by_domain.get("objectives", [])[:1])
            deps.extend(by_domain.get("statistics", [])[:1])
        if contract.domain in ("efficacy", "ae", "sae", "death", "labs", "vitals"):
            deps.extend(by_domain.get("exposure", [])[:1])
        contract.cross_section_dependencies = list(dict.fromkeys(d for d in deps if d != contract.heading_id))


def refine_contracts_with_model(contracts: dict, *, use_llm: bool = False) -> dict:
    """Optional GPT-OSS refinement. Off unless the caller sets use_llm and the reasoning client is up.
    A model response cannot replace a stored contract with invented required facts."""
    if not use_llm:
        return {"refined": False, "reason": "llm_population_disabled", "contracts": contracts}
    try:
        import csr_reasoning
        rc = csr_reasoning.client()
        if not rc.available():
            return {"refined": False, "reason": "CSR_REASONING_UNAVAILABLE", "contracts": contracts}
    except Exception:
        return {"refined": False, "reason": "CSR_REASONING_UNAVAILABLE", "contracts": contracts}
    return {"refined": False, "reason": "model_refine_not_applied_without_schema_change",
            "contracts": contracts}
