"""Local versus hosted model routing.

``CSR_LLM_ROUTING=local`` refuses a hosted endpoint and does not substitute one
when the local daemon is down. The default remains the existing application
behavior when this variable is unset.
"""
from __future__ import annotations

import os
from urllib.parse import urlparse

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


def is_local_url(url: str) -> bool:
    parsed = urlparse((url or "").strip())
    return parsed.scheme in {"http", "https"} and (parsed.hostname or "").lower() in LOCAL_HOSTS


def routing_mode() -> str:
    mode = os.getenv("CSR_LLM_ROUTING", "").strip().lower()
    return mode if mode in {"local", "hosted"} else "application_default"


def resolve_route(local_url: str, *, local_reachable: bool, hosted_url: str = "https://ollama.com") -> dict:
    """Choose an endpoint. Local mode never returns the hosted URL."""
    mode = routing_mode()
    if mode == "local":
        if not is_local_url(local_url):
            return {
                "status": "BLOCKED",
                "endpoint_type": "refused",
                "url": None,
                "fallback": None,
                "reason": "CSR_LLM_ROUTING=local refused a non-local URL.",
            }
        if not local_reachable:
            return {
                "status": "BLOCKED",
                "endpoint_type": "local",
                "url": local_url,
                "fallback": None,
                "reason": "The local endpoint is unavailable. Hosted fallback is disabled.",
            }
        return {"status": "LOCAL", "endpoint_type": "local", "url": local_url, "fallback": None, "reason": ""}
    if mode == "hosted":
        return {"status": "HOSTED", "endpoint_type": "hosted", "url": hosted_url, "fallback": None, "reason": "explicit hosted mode"}
    return {
        "status": "APPLICATION_DEFAULT",
        "endpoint_type": "unchanged",
        "url": None,
        "fallback": None,
        "reason": "CSR_LLM_ROUTING is unset. pip_bridge keeps its existing key-based assignment.",
    }


def hosted_call_blocked() -> bool:
    """True when a hosted vision call must not leave this process."""
    if routing_mode() != "local":
        return False
    return not is_local_url(os.getenv("OLLAMA_BASE_URL", ""))
