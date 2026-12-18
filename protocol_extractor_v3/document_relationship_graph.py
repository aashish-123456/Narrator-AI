"""Engine 6 – Document relationship graph (deterministic edges from classifications)."""
from __future__ import annotations


def build_relationship_graph(classifications: list[dict]) -> dict:
    nodes = []
    edges = []
    by_type = {}
    for c in classifications or []:
        nid = c.get("component_id") or ""
        nodes.append({"id": nid, "type": c.get("document_type"), "label": c.get("version") or nid})
        by_type.setdefault(c.get("document_type"), []).append(c)
    protos = by_type.get("CLINICAL_PROTOCOL") or []
    amends = by_type.get("PROTOCOL_AMENDMENT") or []
    saps = by_type.get("STATISTICAL_ANALYSIS_PLAN") or []
    supps = by_type.get("SUPPLEMENTARY_APPENDIX") or []

    for p in protos:
        for a in amends:
            edges.append({
                "from": p["component_id"], "to": a["component_id"],
                "type": "AMENDED_BY", "evidence": ["co-located protocol version segments"],
            })
    for s in saps:
        for a in amends + protos:
            for ev in s.get("supporting_evidence") or []:
                if "Amendment" in ev:
                    edges.append({
                        "from": s["component_id"], "to": a["component_id"],
                        "type": "BASED_ON", "evidence": [ev],
                    })
    canon = (protos[0].get("protocol_number") if protos else "") or (
        amends[0].get("protocol_number") if amends else "")
    for sup in supps:
        edges.append({
            "from": sup["component_id"], "to": canon or "CANONICAL_STUDY",
            "type": "REPORTS_RESULTS_FOR",
            "evidence": ["supplementary appendix region"],
        })
    return {"nodes": nodes, "edges": edges}
