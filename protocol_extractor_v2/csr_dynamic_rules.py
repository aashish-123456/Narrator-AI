"""Dynamic CSR rule engine.

Rules live as DECLARATIVE YAML in ./csr_rules/*.yaml (see rulebook.yaml). This engine loads them,
matches each rule's `when` conditions against an evaluation context, and FIRES the matching actions
in priority order -- at runtime. New rules are added by dropping a YAML file in the folder (or via
the MCP `add_rule` tool) and calling reload(); no code change, no restart.

This externalises the logic that was hardcoded across csr_content_contracts / evidence_router /
section12_contracts / csr_assembly routing, so the rule SET can grow without touching the engine.

Design: the engine is pure + dependency-light (pyyaml + stdlib). It decides WHAT should happen
(route here, require a summary, enforce a format, reject a foreign artifact); the existing builders
remain responsible for DOING it. That keeps the deterministic, regulated build intact while making
its rules inspectable, dynamic, and MCP-exposable.
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

RULES_DIR = Path(__file__).resolve().parent / "csr_rules"
_USER_RULES_FILE = "user_rules.yaml"   # where add_rule() appends


@dataclass
class Rule:
    id: str
    category: str
    priority: int
    enabled: bool
    when: dict
    action: dict
    source_file: str = ""

    def matches(self, ctx: dict) -> bool:
        """True iff EVERY `when` condition is satisfied by ctx. Empty `when` = matches all."""
        for key, cond in (self.when or {}).items():
            val = ctx.get(key)
            if key == "section":
                if not _section_matches(str(cond), str(val or "")):
                    return False
            elif key == "name_matches":
                # the regex is matched against the item's NAME in ctx (not a "name_matches" key)
                name = ctx.get("name") or ""
                if not re.search(str(cond), str(name)):
                    return False
            elif key in ("evidence_role", "content_type"):
                if str(val or "").upper() != str(cond).upper():
                    return False
            elif key == "study_match":
                if bool(val) != bool(cond):
                    return False
            else:  # generic equality for any future key
                if val != cond:
                    return False
        return True


@dataclass
class FiredRule:
    rule_id: str
    category: str
    priority: int
    action: dict

    def to_dict(self) -> dict:
        return {"rule_id": self.rule_id, "category": self.category,
                "priority": self.priority, "action": self.action}


def _section_matches(cond: str, val: str) -> bool:
    """`cond` matches `val` exactly, or as a dotted prefix ("12." matches "12.2.2"; "12" matches "12.x")."""
    if cond == "" or val == "":
        return cond == "" or cond == val or val.startswith(cond)
    if cond == val:
        return True
    pref = cond if cond.endswith(".") else cond + "."
    return val.startswith(pref)


class RuleEngine:
    def __init__(self, rules_dir: Path | str = RULES_DIR):
        self.rules_dir = Path(rules_dir)
        self._rules: list[Rule] = []
        self._lock = threading.RLock()
        self.reload()

    # ---- loading -----------------------------------------------------------
    def reload(self) -> int:
        """(Re)load every *.yaml in the rules dir. Returns the rule count. Hot-reloadable."""
        loaded: list[Rule] = []
        if self.rules_dir.is_dir():
            for yf in sorted(self.rules_dir.glob("*.yaml")):
                try:
                    doc = yaml.safe_load(yf.read_text(encoding="utf-8")) or {}
                except Exception:
                    continue
                for r in (doc.get("rules") or []):
                    try:
                        loaded.append(Rule(
                            id=str(r["id"]), category=str(r.get("category", "")),
                            priority=int(r.get("priority", 0)), enabled=bool(r.get("enabled", True)),
                            when=dict(r.get("when") or {}), action=dict(r.get("action") or {}),
                            source_file=yf.name,
                        ))
                    except Exception:
                        continue
        with self._lock:
            self._rules = loaded
        return len(loaded)

    # ---- evaluation --------------------------------------------------------
    def evaluate(self, ctx: dict, *, category: str | None = None) -> list[FiredRule]:
        """Fire every enabled rule whose `when` matches ctx, highest priority first."""
        with self._lock:
            rules = list(self._rules)
        fired = [
            FiredRule(r.id, r.category, r.priority, r.action)
            for r in rules
            if r.enabled and (category is None or r.category == category) and r.matches(ctx)
        ]
        fired.sort(key=lambda f: f.priority, reverse=True)
        return fired

    def resolve_routing(self, item: dict) -> dict:
        """For a TLF/evidence item, return its target section(s) + whether it's rejected."""
        ctx = {"evidence_role": item.get("role", "TLF"),
               "content_type": item.get("content_type", "TABLE"),
               "name": item.get("name", ""),
               "study_match": item.get("study_match", True)}
        fired = self.evaluate(ctx)
        if any(f.action.get("type") == "REJECT" for f in fired):
            return {"rejected": True, "reason": next(f.action.get("reason") for f in fired
                                                     if f.action.get("type") == "REJECT"), "targets": []}
        targets = [f.action["target"] for f in fired if f.action.get("type") == "ROUTE_TO_SECTION"]
        return {"rejected": False, "targets": targets,
                "fired": [f.to_dict() for f in fired]}

    def resolve_contract(self, section: str) -> dict:
        """The highest-priority content contract that applies to a section."""
        fired = self.evaluate({"section": section}, category="contract")
        return fired[0].action if fired else {}

    # ---- dynamic add -------------------------------------------------------
    def add_rule(self, rule: dict) -> dict:
        """Append a rule to the user rules file and hot-reload. Returns a status dict."""
        required = {"id", "category", "priority", "when", "action"}
        missing = required - set(rule)
        if missing:
            return {"ok": False, "error": f"missing fields: {sorted(missing)}"}
        rule.setdefault("enabled", True)
        self.rules_dir.mkdir(parents=True, exist_ok=True)
        path = self.rules_dir / _USER_RULES_FILE
        existing = {}
        if path.is_file():
            try:
                existing = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            except Exception:
                existing = {}
        bag = existing.get("rules") or []
        bag = [r for r in bag if r.get("id") != rule["id"]]   # replace same-id
        bag.append(rule)
        path.write_text(yaml.safe_dump({"rules": bag}, sort_keys=False, allow_unicode=True),
                        encoding="utf-8")
        n = self.reload()
        return {"ok": True, "rule_id": rule["id"], "total_rules": n, "file": _USER_RULES_FILE}

    def list_rules(self, category: str | None = None) -> list[dict]:
        with self._lock:
            return [
                {"id": r.id, "category": r.category, "priority": r.priority,
                 "enabled": r.enabled, "when": r.when, "action_type": r.action.get("type"),
                 "source_file": r.source_file}
                for r in sorted(self._rules, key=lambda x: (-x.priority, x.category))
                if category is None or r.category == category
            ]

    def categories(self) -> dict:
        with self._lock:
            out: dict[str, int] = {}
            for r in self._rules:
                out[r.category] = out.get(r.category, 0) + 1
            return out


# process-wide singleton (the MCP server + the pipeline share one engine)
_ENGINE: RuleEngine | None = None


def engine() -> RuleEngine:
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = RuleEngine()
    return _ENGINE


if __name__ == "__main__":
    e = engine()
    print(f"loaded {len(e.list_rules())} rules from {e.rules_dir}")
    print("categories:", e.categories())
    print("\n-- route an AE incidence TLF table --")
    print(e.resolve_routing({"role": "TLF", "content_type": "TABLE",
                             "name": "Table 14.3.1 Incidence of Treatment-Emergent Adverse Events"}))
    print("\n-- route a FOREIGN-study table (should be rejected) --")
    print(e.resolve_routing({"role": "TLF", "content_type": "TABLE",
                             "name": "Summary of Deaths", "study_match": False}))
    print("\n-- contract for section 7 --")
    print(e.resolve_contract("7"))
