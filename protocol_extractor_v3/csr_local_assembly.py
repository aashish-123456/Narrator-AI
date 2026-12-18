"""Local CSR assembly client.

Calls ``OllamaProvider.complete`` only when ``CSR_ASSEMBLY_MODEL`` is an exact
installed identifier whose runtime metadata includes text completion. A missing
model or a non-local endpoint fails closed. This module does not change
``extract_pdf``.
"""
from __future__ import annotations

import asyncio
import json
import os
import urllib.error
import urllib.request

import csr_llm_routing as routing

LOCAL_URL = "http://127.0.0.1:11434"


def assembly_model() -> str:
    return os.getenv("CSR_ASSEMBLY_MODEL", "").strip()


def assembly_endpoint() -> str:
    return os.getenv("OLLAMA_LOCAL_URL", LOCAL_URL).strip() or LOCAL_URL


def _local_json(base: str, path: str, payload: dict | None = None) -> dict:
    data = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(base.rstrip("/") + path, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=8) as response:
        return json.loads(response.read().decode())


def installed_names(base: str) -> set[str]:
    body = _local_json(base, "/api/tags")
    return {item.get("name") or "" for item in body.get("models") or []}


def completion_supported(base: str, model: str) -> tuple[bool, list[str]]:
    """Capability comes from /api/show. A name is not evidence of support."""
    body = _local_json(base, "/api/show", {"name": model})
    capabilities = list(body.get("capabilities") or [])
    return "completion" in capabilities, capabilities


def _allowed_ids(packet: dict) -> set[str]:
    allowed = set()
    for key in ("protocol", "sap", "tables"):
        for item in packet.get(key) or []:
            identifier = str(item.get("evidence_id") or "").strip()
            if identifier:
                allowed.add(identifier)
    return allowed


def _cited_id(raw, allowed: set[str]) -> str:
    """Keep the identifier before the prompt's bar when it is a selected id."""
    text = str(raw or "").strip()
    head = text.split("|", 1)[0].strip()
    if head in allowed:
        return head
    return text


def _evidence_lines(packet: dict) -> list[str]:
    lines = []
    for role, key in (("PROTOCOL", "protocol"), ("SAP", "sap"), ("TLF", "tables")):
        for item in packet.get(key) or []:
            text = " ".join(str(item.get("text") or "").split())[:300]
            lines.append(f"{item.get('evidence_id')} | {role} | {text}")
    return lines


def _prompt(packet: dict) -> tuple[str, str]:
    system = (
        "Return one JSON object and no other text. "
        "Keys: status, candidate_text, claims. "
        "status is CANDIDATE. "
        "Each claim has text and evidence_ids. "
        "evidence_ids must be copied exactly from the identifier before the first vertical bar. "
        "candidate_text must include the planned endpoint and, when a TLF line contains a rate, that observed rate. "
        "A claim that copies the rate must list the TLF identifier. "
        "Use only numbers that appear in the evidence lines. "
        "A PROTOCOL or SAP line is planned. A TLF line is an observed result. "
        "Do not write zero events, no deaths, or no serious adverse events. "
        "Do not approve the section."
    )
    missing = ", ".join(packet.get("missing_evidence") or []) or "none"
    user = "Missing evidence: " + missing + "\n" + "\n".join(_evidence_lines(packet))
    return system, user


class LocalAssemblyClient:
    """Existing ``draft_packet`` interface backed by the local Ollama client."""

    def __init__(self, model: str | None = None, base_url: str | None = None, timeout: float | None = None):
        self.model = model if model is not None else assembly_model()
        self.base_url = base_url if base_url is not None else assembly_endpoint()
        self.timeout = float(timeout if timeout is not None else os.getenv("CSR_ASSEMBLY_TIMEOUT_SECONDS", "180"))

    def draft_packet(self, packet: dict) -> dict:
        failure = {
            "status": "MODEL_MISSING",
            "candidate_text": "",
            "claims": [],
            "attempted": False,
            "completed": False,
            "validated_output": False,
            "model_identifier": self.model,
            "endpoint_type": "local" if routing.is_local_url(self.base_url) else "refused",
            "fallback": None,
        }
        if not routing.is_local_url(self.base_url):
            failure["status"] = "FAILED_CLOSED"
            failure["detail"] = "Assembly refused a non-local endpoint."
            return failure
        if not self.model:
            failure["detail"] = "CSR_ASSEMBLY_MODEL is unset. No model was substituted."
            return failure
        try:
            names = installed_names(self.base_url)
        except (OSError, urllib.error.URLError, TimeoutError):
            failure["status"] = "FAILED_CLOSED"
            failure["detail"] = "The local endpoint is unavailable."
            return failure
        if self.model not in names:
            failure["detail"] = "The exact model identifier is not installed."
            failure["installed_identifiers"] = sorted(name for name in names if name)
            return failure
        try:
            supported, capabilities = completion_supported(self.base_url, self.model)
        except (OSError, urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            failure["status"] = "MODEL_CAPABILITY_UNVERIFIED"
            failure["detail"] = "Runtime metadata did not confirm text completion."
            return failure
        if not supported:
            failure["status"] = "MODEL_CAPABILITY_UNVERIFIED"
            failure["capabilities"] = capabilities
            failure["detail"] = "The installed model metadata does not include completion."
            return failure
        system, user = _prompt(packet)
        failure["attempted"] = True
        try:
            text, response_model = asyncio.run(self._complete(system, user))
        except TimeoutError:
            raise
        except Exception as exc:
            message = type(exc).__name__
            if "not found" in str(exc).lower() or "NotFound" in message:
                failure["status"] = "MODEL_MISSING"
                failure["detail"] = "The local runtime rejected the exact model identifier."
                return failure
            failure["status"] = "FAILED_CLOSED"
            failure["detail"] = message
            return failure
        from pip_api.adapters.llm import _coerce_json
        parsed = _coerce_json(text or "")
        if not isinstance(parsed, dict):
            return {
                "status": "MODEL_INVALID",
                "candidate_text": "",
                "claims": [],
                "attempted": True,
                "completed": True,
                "validated_output": False,
                "model_identifier": response_model or self.model,
                "endpoint_type": "local",
                "output_chars": len(text or ""),
                "fallback": None,
            }
        parsed["attempted"] = True
        parsed["completed"] = True
        parsed["model_identifier"] = response_model or self.model
        parsed["endpoint_type"] = "local"
        parsed["configured_model"] = self.model
        parsed["fallback"] = None
        parsed.setdefault("candidate_text", "")
        allowed = _allowed_ids(packet)
        claims = []
        for claim in parsed.get("claims") or []:
            if not isinstance(claim, dict):
                continue
            identifiers = claim.get("evidence_ids")
            if not identifiers and claim.get("evidence_id"):
                identifiers = [claim.get("evidence_id")]
            claims.append({
                "text": claim.get("text") or "",
                "evidence_ids": [_cited_id(identifier, allowed) for identifier in (identifiers or [])],
            })
        parsed["claims"] = claims
        return parsed

    async def _complete(self, system: str, user: str) -> tuple[str, str]:
        from pip_api.adapters.llm import OllamaProvider
        from pip_api.config import get_settings
        get_settings.cache_clear()
        provider = OllamaProvider(self.model, self.base_url, None)
        response = await asyncio.wait_for(
            provider.complete(system=system, prompt=user, max_tokens=280, think=False, json_object=True),
            timeout=self.timeout,
        )
        return response.text or "", response.model or self.model
