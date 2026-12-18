"""MCP server exposing the dynamic CSR rule engine (csr_dynamic_rules).

Any MCP client -- Claude Desktop, Claude Code, an agentic QA layer, or the tool's own review
assistant -- can now inspect the CSR rules, see which fire for a given section/table/figure, add
new rules at runtime, and resolve routing/contracts. The rules stay declarative YAML; this server
is just the MCP surface over the engine.

Run (stdio transport):
    PYTHONPATH=<venv site-packages> <uv python> csr_rules_mcp.py

Register with an MCP client, e.g. Claude Desktop claude_desktop_config.json:
    "csr-rules": { "command": "<uv python>", "args": ["<path>/csr_rules_mcp.py"],
                   "env": { "PYTHONPATH": "<venv site-packages>" } }
"""
from __future__ import annotations

# ---- pywin32 DLL bootstrap (the MCP SDK's win32 utils import pywintypes; under the uv python the
#      venv's pywin32.pth never runs, so replay it before importing mcp). Same fix as csr_export. ----
import os as _os
import sys as _sys
for _base in list(_sys.path):
    if _base and _os.path.isdir(_os.path.join(_base, "pywin32_system32")):
        for _sub in ("win32", _os.path.join("win32", "lib"), "Pythonwin", "pywin32_system32"):
            _d = _os.path.join(_base, _sub)
            if _os.path.isdir(_d) and _d not in _sys.path:
                _sys.path.append(_d)
        try:
            _os.add_dll_directory(_os.path.join(_base, "pywin32_system32"))
        except Exception as _csr_exc:
            swallow(_csr_exc, "csr_rules_mcp")
        break
try:
    import pywin32_bootstrap  # noqa: F401
except Exception as _csr_exc:
    swallow(_csr_exc, "csr_rules_mcp")

from typing import Any

from mcp.server.fastmcp import FastMCP

import csr_dynamic_rules as cdr
from csr_exc import swallow

mcp = FastMCP("csr-rules")


@mcp.tool()
def rule_categories() -> dict:
    """Count of loaded rules per category (routing, contract, completeness, display, gate, lift)."""
    return cdr.engine().categories()


@mcp.tool()
def list_rules(category: str | None = None) -> list[dict]:
    """List the CSR rules (optionally filtered by category), highest priority first."""
    return cdr.engine().list_rules(category)


@mcp.tool()
def evaluate(section: str = "", name: str = "", role: str = "TLF",
             content_type: str = "TABLE", study_match: bool = True) -> list[dict]:
    """Fire every rule that matches this context and return them, highest priority first.
    `section` = CSR section ("12.2.2"); `name` = table/figure/heading name; `role` = PROTOCOL|SAP|TLF."""
    ctx = {"section": section, "name": name, "evidence_role": role,
           "content_type": content_type, "study_match": study_match}
    return [f.to_dict() for f in cdr.engine().evaluate(ctx)]


@mcp.tool()
def route_item(name: str, role: str = "TLF", content_type: str = "TABLE",
               study_match: bool = True) -> dict:
    """Resolve the target CSR section(s) for a table/figure (or 'rejected' if foreign-study)."""
    return cdr.engine().resolve_routing(
        {"name": name, "role": role, "content_type": content_type, "study_match": study_match})


@mcp.tool()
def get_contract(section: str) -> dict:
    """The highest-priority content contract for a CSR section (expected content, source, action)."""
    return cdr.engine().resolve_contract(section)


@mcp.tool()
def add_rule(id: str, category: str, priority: int, when: dict[str, Any],
             action: dict[str, Any], enabled: bool = True) -> dict:
    """Add (or replace by id) a CSR rule at runtime -- persisted to csr_rules/user_rules.yaml and
    hot-reloaded. `when` = match conditions (section/evidence_role/content_type/name_matches/
    study_match); `action` = {type, ...}. Fires immediately on the next evaluate/route call."""
    return cdr.engine().add_rule({
        "id": id, "category": category, "priority": priority,
        "when": when, "action": action, "enabled": enabled})


@mcp.tool()
def reload_rules() -> dict:
    """Re-read every YAML rule file from disk (after manual edits). Returns the new rule count."""
    return {"total_rules": cdr.engine().reload()}


if __name__ == "__main__":
    mcp.run()
