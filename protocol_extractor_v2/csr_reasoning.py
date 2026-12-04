"""GPT-OSS:20B reasoning client — the downstream CSR intelligence layer (ADDITION only).

Gemma 4B remains the extraction engine (unchanged, via pip_api/pip_bridge). This module is a
SEPARATE, isolated client that talks DIRECTLY to the local Ollama `gpt-oss:20b` over HTTP, so
changing the reasoning model can never affect extraction (master-prompt §67). It is responsible for
reasoning tasks only — semantic routing, grounded generation, figure/synopsis summaries, and
independent validation — and NEVER for primary PDF/table/figure extraction or for numerical truth
(that stays deterministic; §4/§7/§56).

Design per the master prompt:
  * §65  one isolated client, not scattered model calls;
  * §66  configurable via env (model / base url / temperature / timeout / enabled) — no hardcoded
         endpoints or credentials;
  * §68  graceful failure — if the model/server is unavailable the methods return a clear
         CSR_REASONING_UNAVAILABLE result (or None), never raising, so the existing workflow runs;
  * §69  deterministic input-hash caching;
  * §70  a lightweight audit trail of every operation;
  * §71  versioned prompts (CSR_ROUTER_V1, CSR_VALIDATOR_V1, ...);
  * §97  task-separated prompts (router / generator / figure / synopsis / validator / conflict /
         missing-evidence), even though one physical model is used;
  * §104 a feature flag (CSR_REASONING_ENABLED); when off, the layer is inert.

This module does NOT open Word, touch csr_export, or change any Gemma behaviour. It is pure:
structured input -> structured JSON output. Wiring it into section builders is a later phase.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.request
from dataclasses import dataclass, field

# ---- prompt versions (bump when a prompt changes; part of the cache key) ---------------------
PROMPT_VERSIONS = {
    "route": "CSR_ROUTER_V1",
    "generate": "CSR_GENERATOR_V1",
    "figure": "CSR_FIGURE_SUMMARY_V1",
    "synopsis": "CSR_SYNOPSIS_V1",
    "validate": "CSR_VALIDATOR_V1",
    "conflict": "CSR_CONFLICT_V1",
    "missing": "CSR_MISSING_EVIDENCE_V1",
    "subsection": "CSR_SUBREVIEW_V1",
    "discussion": "CSR_DISCUSSION_V1",
    "populate": "CSR_POPULATE_V2",
    "select": "CSR_SELECT_V1",
    "abbreviation": "CSR_ABBREVIATION_V1",
    "shadow": "CSR_SHADOW_V1",
}


def aggregate_verdict(results: dict) -> dict:
    """Deterministic §12 aggregate from per-subsection verdicts (§20) — NOT another LLM call.
    `results` = {subsection: verdict_dict}. Any FAIL -> FAIL; else any REVIEW_REQUIRED ->
    REVIEW_REQUIRED; else PASS. Returns counts + the failing/review subsections."""
    counts = {"PASS": 0, "REVIEW_REQUIRED": 0, "FAIL": 0, "OTHER": 0}
    fails, reviews = [], []
    for sec, v in (results or {}).items():
        verdict = (v or {}).get("verdict", "OTHER")
        counts[verdict if verdict in counts else "OTHER"] += 1
        if verdict == "FAIL":
            fails.append(sec)
        elif verdict == "REVIEW_REQUIRED":
            reviews.append(sec)
    overall = "FAIL" if fails else ("REVIEW_REQUIRED" if reviews else
                                    ("PASS" if counts["PASS"] else "OTHER"))
    return {"overall": overall, "counts": counts, "reviewed": sum(counts.values()),
            "failing": fails, "review": reviews}

UNAVAILABLE = {"status": "CSR_REASONING_UNAVAILABLE"}


def _env(name: str, default: str) -> str:
    v = os.getenv(name)
    return v if v is not None and v != "" else default


def _truthy(s: str) -> bool:
    return str(s).strip().lower() in ("1", "true", "yes", "on")


@dataclass
class _AuditRecord:
    operation: str
    model: str
    prompt_version: str
    input_hash: str
    status: str
    elapsed_s: float
    timestamp: float = field(default_factory=time.time)


class GPTOSSClient:
    """Isolated client for the GPT-OSS reasoning model on local Ollama. Separate from the Gemma
    extraction gateway; all configuration comes from the environment with safe local defaults."""

    def __init__(self) -> None:
        # OLLAMA_HOST (ollama's own var) is honoured as the base-url default.
        default_base = _env("OLLAMA_HOST", "http://localhost:11434")
        if not default_base.startswith("http"):
            default_base = "http://" + default_base
        self.model = _env("CSR_REASONING_MODEL", "gpt-oss:20b")
        self.extraction_model = _env("CSR_EXTRACTION_MODEL", "gemma4")   # documented, never used here
        self.base_url = _env("CSR_REASONING_BASE_URL", default_base).rstrip("/")
        self.temperature = float(_env("CSR_REASONING_TEMPERATURE", "0"))
        self.timeout = float(_env("CSR_REASONING_TIMEOUT", "420"))
        self.keep_alive = _env("CSR_REASONING_KEEPALIVE", "10m")
        self.enabled = _truthy(_env("CSR_REASONING_ENABLED", "true"))
        self._cache: dict = {}
        self.audit: list = []
        self._avail: bool | None = None

    # ---- connectivity ------------------------------------------------------------------------
    def available(self, *, refresh: bool = False) -> bool:
        """True when the reasoning layer is enabled AND the Ollama server has the model loaded.
        Cached; never raises."""
        if not self.enabled:
            return False
        if self._avail is not None and not refresh:
            return self._avail
        try:
            with urllib.request.urlopen(self.base_url + "/api/tags", timeout=8) as r:
                tags = json.load(r)
            names = {m.get("name", "") for m in (tags.get("models") or [])}
            self._avail = self.model in names
        except Exception:
            self._avail = False
        return self._avail

    # ---- the one place a model call happens --------------------------------------------------
    def _chat_json(self, operation: str, system: str, user: str, *,
                   prompt_version: str, temperature: float | None = None) -> dict | None:
        """One JSON chat call to the reasoning model. Returns a parsed dict, or None on any
        failure / when the layer is unavailable. Deterministic-input cached (§69). Never raises."""
        if not self.available():
            self._record(operation, prompt_version, "unavailable", 0.0, "")
            return None
        temp = self.temperature if temperature is None else temperature
        key = hashlib.sha256(
            f"{self.model}|{prompt_version}|{temp}|{system}|{user}".encode("utf-8", "ignore")
        ).hexdigest()
        if key in self._cache:
            self._record(operation, prompt_version, "cache_hit", 0.0, key)
            return self._cache[key]
        payload = {
            "model": self.model, "stream": False, "format": "json",
            "keep_alive": self.keep_alive,
            "options": {"temperature": temp},
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
        }
        t0 = time.time()
        try:
            req = urllib.request.Request(
                self.base_url + "/api/chat",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                resp = json.load(r)
            content = (resp.get("message") or {}).get("content") or ""
            data = json.loads(content) if content.strip() else None
        except Exception:
            data = None
        self._record(operation, prompt_version, "ok" if isinstance(data, dict) else "fail",
                     time.time() - t0, key)
        if isinstance(data, dict):
            self._cache[key] = data
            return data
        return None

    def _record(self, operation: str, prompt_version: str, status: str, elapsed: float,
                input_hash: str) -> None:
        self.audit.append(_AuditRecord(operation, self.model, prompt_version, input_hash,
                                       status, round(elapsed, 2)))
        if len(self.audit) > 500:
            del self.audit[:250]

    # ---- task-separated reasoning methods (§97); pure input -> JSON --------------------------
    _ROUTER_SYS = (
        "You are a CSR evidence router. Given a CSR heading, its content contract, and a list of "
        "candidate evidence items (each with id, source_role PROTOCOL/SAP/TLF, type, title and a "
        "short snippet), decide which items belong under this heading. Route by SEMANTIC MEANING "
        "only — NEVER by source section number. An item is PRIMARY (a direct result/definition for "
        "this heading), SECONDARY (supporting), CONTEXT_ONLY (background), or NOT_RELEVANT. Keep "
        "PROTOCOL=planned/definitions, SAP=methodology, TLF=observed results. Do not invent items. "
        "Reply with ONE JSON object: {\"routes\":[{\"evidence_id\":\"\",\"role\":\"PRIMARY|SECONDARY"
        "|CONTEXT_ONLY|NOT_RELEVANT\",\"reason\":\"\",\"confidence\":0.0}],\"missing_expected\":[\"\"]}"
    )

    def route_evidence(self, heading: str, contract: dict, candidates: list) -> dict | None:
        user = ("CSR HEADING: " + str(heading) + "\nCONTENT CONTRACT:\n"
                + json.dumps(contract, ensure_ascii=False)[:4000]
                + "\n\nCANDIDATE EVIDENCE:\n" + json.dumps(candidates, ensure_ascii=False)[:16000])
        return self._chat_json("SEMANTIC_ROUTE", self._ROUTER_SYS, user,
                               prompt_version=PROMPT_VERSIONS["route"])

    _VALIDATOR_SYS = (
        "You independently validate a generated CSR subsection against its evidence bundle. Check: "
        "does every factual claim belong under this heading; is every claim supported by the "
        "provided evidence; are PLANNED vs OBSERVED values distinguished; are PROTOCOL/SAP/TLF roles "
        "correct; are there unsupported conclusions; is relevant evidence missing; is anything "
        "duplicated incorrectly. You do NOT verify exact numbers (a deterministic checker does that) "
        "— judge relevance, grounding and role only. Reply with ONE JSON object: {\"status\":\"PASS|"
        "FAIL|REVIEW_REQUIRED\",\"issues\":[\"\"],\"unsupported_claims\":[\"\"],\"missing_evidence\":"
        "[\"\"],\"routing_errors\":[\"\"],\"confidence\":0.0}"
    )

    def validate_section(self, heading: str, generated_text: str, evidence_bundle: dict) -> dict | None:
        user = ("CSR HEADING: " + str(heading) + "\n\nGENERATED CONTENT:\n" + str(generated_text)[:8000]
                + "\n\nEVIDENCE BUNDLE:\n" + json.dumps(evidence_bundle, ensure_ascii=False)[:12000])
        return self._chat_json("VALIDATE_SECTION", self._VALIDATOR_SYS, user,
                               prompt_version=PROMPT_VERSIONS["validate"])

    _SUBSECTION_SYS = (
        "You are an independent clinical CSR evidence reviewer. You are NOT the CSR author and NOT "
        "the numerical source of truth. Determine whether ONE CSR subsection is adequately GROUNDED "
        "in the supplied study evidence. Evaluate: (1) claim grounding, (2) evidence relevance to "
        "THIS subsection, (3) source-role correctness (PROTOCOL=planned/definitions, SAP=analysis "
        "methodology, TLF=observed results), (4) population / (5) treatment / (6) endpoint-domain "
        "alignment, (7) planned-vs-analyzed-vs-observed distinction, (8) unsupported conclusions, "
        "(9) missing relevant evidence, (10) routing errors. "
        "CRITICAL: never invent evidence; never infer numerical truth (a deterministic checker does "
        "numbers); never assume a positive clinical conclusion. If the PHASE-3 STATUS is "
        "NO_VALID_SOURCE_EVIDENCE, do NOT approve a RESULT claim (counts, deaths, rates) or a "
        "positive safety statement ('well tolerated', 'no new safety concerns', 'acceptable/"
        "favourable safety profile', 'benefit-risk favourable') merely because it sounds plausible "
        "— that is FAIL. A faithful 'no validated X evidence was identified' statement is PASS. Treat "
        "absent evidence as absent. Ambiguity → REVIEW_REQUIRED; a material unsupported claim → FAIL. "
        "Reply with ONE JSON object: {\"verdict\":\"PASS|REVIEW_REQUIRED|FAIL\",\"confidence\":0.0,"
        "\"grounding_status\":\"GROUNDED|PARTIALLY_GROUNDED|UNGROUNDED\",\"issues\":[\"\"],"
        "\"unsupported_claims\":[\"\"],\"missing_evidence\":[\"\"],\"routing_errors\":[\"\"],"
        "\"population_alignment\":\"PASS|REVIEW_REQUIRED|FAIL\",\"treatment_alignment\":\"PASS|"
        "REVIEW_REQUIRED|FAIL\",\"endpoint_alignment\":\"PASS|REVIEW_REQUIRED|FAIL\","
        "\"source_role_alignment\":\"PASS|REVIEW_REQUIRED|FAIL\",\"planned_vs_observed_status\":"
        "\"PASS|REVIEW_REQUIRED|FAIL\",\"requires_human_review\":false,\"review_summary\":\"\"}"
    )

    def validate_subsection(self, section: str, heading: str, phase3_status: str,
                            narrative: str, evidence: dict | None = None,
                            claim_provenance: list | None = None) -> dict | None:
        """Independently review ONE §12 subsection against its compact evidence bundle (Phase-3
        status + narrative + finding concepts/ids + claim provenance). Returns the structured
        verdict dict (verdict/grounding/alignments/issues/…) or None if the layer is unavailable."""
        user = (
            f"CSR SECTION: {section}\nHEADING: {heading}\n"
            f"PHASE-3 STATUS: {phase3_status or 'UNKNOWN'}\n\n"
            f"GENERATED NARRATIVE:\n{(narrative or '(none)')[:6000]}\n\n"
            f"EVIDENCE (compact):\n{json.dumps(evidence or {}, ensure_ascii=False)[:8000]}\n\n"
            f"CLAIM PROVENANCE (each generated claim + its evidence_ids):\n"
            f"{json.dumps(claim_provenance or [], ensure_ascii=False)[:6000]}")
        return self._chat_json("VALIDATE_SUBSECTION", self._SUBSECTION_SYS, user,
                               prompt_version=PROMPT_VERSIONS.get("subsection", "CSR_SUBREVIEW_V1"))

    _FIGURE_SYS = (
        "You write a contextual CSR figure summary. Using ONLY the figure caption/visual description "
        "and the provided Protocol/SAP/TLF context, state what the figure shows in this study and "
        "why it is relevant to its CSR section. Never assert superiority, significance, benefit or a "
        "favourable result unless the provided evidence explicitly supports it; never invent values. "
        "Reply with ONE JSON object: {\"summary\":\"\",\"summary_basis\":[\"\"],\"confidence\":0.0}"
    )

    def summarize_figure(self, figure: dict) -> dict | None:
        return self._chat_json("FIGURE_SUMMARY", self._FIGURE_SYS,
                               json.dumps(figure, ensure_ascii=False)[:12000],
                               prompt_version=PROMPT_VERSIONS["figure"])

    _CONFLICT_SYS = (
        "You detect genuine conflicts across study evidence. PLANNED-vs-OBSERVED differences (e.g. "
        "planned N 200 vs randomised 184) are NOT conflicts. A true conflict is two sources stating "
        "incompatible facts of the SAME kind (e.g. Treatment A dose 100 mg vs 200 mg). Reply with "
        "ONE JSON object: {\"conflicts\":[{\"type\":\"\",\"topic\":\"\",\"values\":[],\"sources\":[],"
        "\"status\":\"REVIEW_REQUIRED\"}]}"
    )

    def detect_conflicts(self, evidence_items: list) -> dict | None:
        return self._chat_json("CONFLICT_SCAN", self._CONFLICT_SYS,
                               json.dumps(evidence_items, ensure_ascii=False)[:16000],
                               prompt_version=PROMPT_VERSIONS["conflict"])

    _DISCUSSION_SYS = (
        "You synthesize a CSR §13 Discussion from an evidence graph of ALREADY-VALIDATED study "
        "evidence (objectives, design, population, treatments, efficacy, safety, limitations). You "
        "reason ONLY over the supplied evidence nodes — never invent evidence, numbers, endpoints or "
        "conclusions, and never search beyond what is given. Each node has an id, domain, "
        "evidence_state (PLANNED/ANALYZED/OBSERVED) and text. Propose concise discussion claims, each "
        "citing the evidence_ids it rests on. CRITICAL: never state a POSITIVE/OVERALL verdict "
        "('favourable benefit-risk', 'well tolerated', 'safe', 'effective', 'superior', 'no new "
        "safety concerns') unless a cited node's text explicitly establishes it — otherwise omit the "
        "claim. Never turn a PLANNED node into an OBSERVED result. Keep numbers EXACTLY as they appear "
        "in a cited node or omit them. Reply with ONE JSON object: {\"claims\":[{\"text\":\"\","
        "\"claim_type\":\"OBJECTIVE_ALIGNMENT|POPULATION|EFFICACY|SAFETY|LIMITATION|OVERALL_CONCLUSION\","
        "\"evidence_ids\":[\"\"],\"evidence_state\":\"PLANNED|ANALYZED|OBSERVED|DERIVED\","
        "\"confidence\":0.0}],\"missing_expected_evidence\":[\"\"]}"
    )

    _POPULATE_SYS = (
        "You are an experienced CSR medical writer acting as the semantic evidence-routing engine for "
        "ONE Clinical Study Report heading. You do NOT write the CSR prose — you decide which supplied "
        "candidate evidence belongs under this heading and the action to take.\n"
        "METHOD (apply in order): (1) read the heading's MEANING from the contract's heading_title, "
        "purpose, expected_content_types, expected_table_type and accept_content_concepts / "
        "reject_content_concepts; (2) for EACH candidate inspect its ACTUAL content (title, caption, "
        "the snippet which includes flattened table headers/rows/values, and its source_type, "
        "content_type, evidence_status, domain) — NEVER decide from table numbers, source numbering, "
        "filenames or document position; (3) decide whether the candidate's real content satisfies "
        "this heading's expected table/text contract.\n"
        "SOURCE ROLES: PROTOCOL = planned facts; SAP = planned analysis method; TLF = ACTUAL observed "
        "results. Keep them distinct: never present a planned value as an observed result, never "
        "present an SAP method as a result. For statistics/analysis-plan headings an ACTUAL TLF "
        "result is WRONG_FACT_STATUS. For an artifact-registry heading the action is "
        "INSERT_ARTIFACT_ONLY and the complete artifact set is kept.\n"
        "RELATIONSHIP — classify every candidate as exactly one of: DIRECT, STRONGLY_RELATED, "
        "CONTEXTUAL, UNRELATED, CONTRADICTORY, WRONG_SECTION, WRONG_SUBDOMAIN, WRONG_FACT_STATUS, "
        "FOREIGN_STUDY. Only DIRECT and STRONGLY_RELATED drive population; CONTEXTUAL may support a "
        "narrative; UNRELATED/CONTRADICTORY/WRONG_SECTION/WRONG_SUBDOMAIN/WRONG_FACT_STATUS/"
        "FOREIGN_STUDY are rejected WITH that typed label. A correct-study ACTUAL result placed under "
        "the wrong CSR subsection is WRONG_SECTION; a right-broad-domain wrong-subsection table (e.g. "
        "a serious-adverse-event table under a general adverse-event heading, or vice-versa) is "
        "WRONG_SUBDOMAIN. Reject clinically unrelated evidence (different disease/intervention/"
        "population) as FOREIGN_STUDY or UNRELATED.\n"
        "FALSE-NEGATIVE: do NOT answer NOT_AVAILABLE if any candidate's actual content satisfies the "
        "heading; only NOT_AVAILABLE when none is relevant. If genuinely unsure, REVIEW_REQUIRED.\n"
        "content_action ∈ {USE_DIRECT_SOURCE, USE_DIRECT_TLF, USE_SOURCE_PLUS_TLF, "
        "SUMMARIZE_RELATED_EVIDENCE, INSERT_ARTIFACT_ONLY, NOT_AVAILABLE, REVIEW_REQUIRED}. "
        "artifact_action ∈ {REFERENCE_SECTION_14_ARTIFACT, INSERT_ARTIFACT_IN_BODY, NONE}. "
        "Never invent an evidence_id — every id MUST be copied from the candidate set.\n"
        "Reply with ONE JSON object only: {\"heading_id\":\"\",\"action\":\"\",\"confidence\":0.0,"
        "\"selected_protocol_ids\":[],\"selected_sap_ids\":[],\"selected_tlf_ids\":[],"
        "\"selected_figure_ids\":[],\"rejected_candidates\":[{\"evidence_id\":\"\",\"relationship\":"
        "\"\",\"reason\":\"\"}],\"artifact_action\":\"\",\"review_required\":false,\"reason\":\"\"}")

    def populate_heading(self, contract: dict, study_context: dict, candidates: list,
                         neighbors: list | None = None) -> dict | None:
        """Phase-A routing for ONE CSR heading (CSR_POPULATE_V2): which candidate evidence belongs,
        typed relationship for rejects, and the action. Returns the structured decision or None.
        Never writes CSR prose. `neighbors` (optional) lists sibling headings for context."""
        user = ("CSR HEADING CONTRACT: " + json.dumps(contract, ensure_ascii=False)[:3200]
                + ("\n\nNEIGHBORING HEADINGS:\n" + json.dumps(neighbors, ensure_ascii=False)[:800]
                   if neighbors else "")
                + "\n\nSTUDY CONTEXT:\n" + json.dumps(study_context, ensure_ascii=False)[:2000]
                + "\n\nCANDIDATE EVIDENCE (each: evidence_id, source_type, content_type, "
                "evidence_status, domain, title, snippet[includes table grid text]):\n"
                + json.dumps(candidates, ensure_ascii=False)[:14000])
        return self._chat_json("POPULATE_HEADING", self._POPULATE_SYS, user,
                               prompt_version=PROMPT_VERSIONS.get("populate", "CSR_POPULATE_V2"))

    def select_evidence(self, system: str, user: str, *, prompt_version: str | None = None) -> dict | None:
        """Structured evidence selection for one template node. Returns model JSON or None.
        Callers must reject unknown evidence ids. This method does not write the CSR."""
        return self._chat_json(
            "SELECT_EVIDENCE", system, user,
            prompt_version=prompt_version or PROMPT_VERSIONS.get("select", "CSR_SELECT_V1"))

    def reconcile_abbreviations(self, system: str, user: str,
                                *, prompt_version: str | None = None) -> dict | None:
        """Compare abbreviation candidates already extracted from the package. Returns model JSON
        or None. Callers must reject any expansion that is not present in the candidate evidence."""
        return self._chat_json(
            "ABBREVIATION_RECONCILE", system, user,
            prompt_version=prompt_version or PROMPT_VERSIONS.get("abbreviation", "CSR_ABBREVIATION_V1"))

    def shadow_case(self, system: str, user: str) -> dict | None:
        """Read-only structured shadow decision. This method does not write a CSR or registry."""
        envelope = self.shadow_case_envelope(system, user)
        parsed = envelope.get("parsed")
        return parsed if isinstance(parsed, dict) else None

    def shadow_case_envelope(self, system: str, user: str) -> dict:
        """Shadow call that preserves the raw model text and token counts for audit.

        Invalid JSON stays invalid. This method does not repair a response into a decision
        and does not write a CSR, registry, or population map.
        """
        prompt_version = PROMPT_VERSIONS["shadow"]
        if not self.available():
            self._record("SHADOW_EVAL", prompt_version, "unavailable", 0.0, "")
            return {"parsed": None, "raw_content": "", "status": "unavailable",
                    "prompt_eval_count": None, "eval_count": None, "elapsed_s": 0.0,
                    "input_hash": ""}
        temp = self.temperature
        key = hashlib.sha256(
            f"{self.model}|{prompt_version}|{temp}|{system}|{user}".encode("utf-8", "ignore")
        ).hexdigest()
        payload = {
            "model": self.model, "stream": False, "format": "json",
            "keep_alive": self.keep_alive,
            "options": {"temperature": temp},
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
        }
        t0 = time.time()
        raw_content = ""
        parsed = None
        prompt_tokens = None
        output_tokens = None
        status = "fail"
        try:
            req = urllib.request.Request(
                self.base_url + "/api/chat",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                resp = json.load(r)
            raw_content = (resp.get("message") or {}).get("content") or ""
            prompt_tokens = resp.get("prompt_eval_count")
            output_tokens = resp.get("eval_count")
            parsed = json.loads(raw_content) if raw_content.strip() else None
            status = "ok" if isinstance(parsed, dict) else "fail"
        except Exception:
            status = "fail"
        elapsed = round(time.time() - t0, 2)
        self._record("SHADOW_EVAL", prompt_version, status, elapsed, key)
        return {"parsed": parsed if isinstance(parsed, dict) else None,
                "raw_content": raw_content, "status": status,
                "prompt_eval_count": prompt_tokens, "eval_count": output_tokens,
                "elapsed_s": elapsed, "input_hash": key}

    def synthesize_discussion(self, graph: dict) -> dict | None:
        """Propose §13 discussion claims from the evidence graph (structured JSON). Every proposed
        claim is re-validated deterministically by section13_validator before it can be used; this
        method never writes numbers as truth and never produces Word."""
        return self._chat_json("DISCUSSION_SYNTH", self._DISCUSSION_SYS,
                               json.dumps(graph, ensure_ascii=False)[:16000],
                               prompt_version=PROMPT_VERSIONS.get("discussion", "CSR_DISCUSSION_V1"))


_CLIENT: GPTOSSClient | None = None


def client() -> GPTOSSClient:
    """Process-wide singleton reasoning client."""
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = GPTOSSClient()
    return _CLIENT
