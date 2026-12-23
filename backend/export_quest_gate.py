#!/usr/bin/env python3
"""
backend/export_quest_gate.py — Quest-graph validation gate for .db0 export.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

from path_security import validate_identifier

def _validate_quest_edits_for_export(quest_edits: Dict[str, Any]) -> Dict[str, Any]:
    """Quest-graph validation gate for the .db0 export (audit fix).

    Builds a graph from the edited quests (edges = give_task(...) to other
    *edited* quests; references to vanilla quests are not dangling) and runs
    validate_quest_or_dialog_graph on it.
    Condlist syntax errors and exit-less cycles are real ERRORs that block the
    export; invalid quest ids / non-object entries (which the exporter skips)
    are reported as WARNings instead of being dropped silently."""
    issues: List[Dict[str, Any]] = []
    nodes: List[Dict[str, Any]] = []
    edges: List[Dict[str, Any]] = []
    valid_ids = set()
    for tid, tdata in quest_edits.items():
        try:
            valid_ids.add(validate_identifier(tid, "quest id"))
        except (ValueError, TypeError):
            issues.append({
                "severity": "WARN", "code": "INVALID_QUEST_ID",
                "node_id": str(tid),
                "message_en": f"Quest edit with invalid id {tid!r} is skipped in the export.",
                "message_ru": f"Правка квеста с некорректным id {tid!r} пропущена при экспорте.",
            })
            continue
        if not isinstance(tdata, dict):
            issues.append({
                "severity": "WARN", "code": "INVALID_QUEST_EDIT",
                "node_id": str(tid),
                "message_en": f"Quest edit '{tid}' is not an object; exported with defaults.",
                "message_ru": f"Правка квеста '{tid}' не является объектом; экспортируется со значениями по умолчанию.",
            })
            tdata = {}
        nodes.append({
            "id": tid,
            # Paket K: kind-node edits validate as kind nodes
            # (expression grammar), not as empty quests.
            "node_kind": str(tdata.get("node_kind") or ""),
            "condition_expr": str(tdata.get("condition_expr") or ""),
            "action_expr": str(tdata.get("action_expr") or ""),
            "on_complete": str(tdata.get("on_complete") or ""),
            "on_init": str(tdata.get("on_init") or ""),
            "precondition": str(tdata.get("precondition") or ""),
            "cond_0": str(tdata.get("condlist_0") or tdata.get("cond_0") or ""),
            "target_functor": str(tdata.get("target") or ""),
        })
    for node in nodes:
        for field in ("on_complete", "on_init"):
            for target in re.findall(r"give_task\(([A-Za-z0-9_]+)\)", node[field]):
                if target in valid_ids:
                    edges.append({"from": node["id"], "to": target, "label": "give_task"})
    # Deferred import to avoid a circular import with v010_core_service
    # (v010 imports this module lazily inside its shims).
    from v010_core_service import validate_quest_or_dialog_graph  # noqa: E402
    graph = validate_quest_or_dialog_graph(
        {"id": "export_quest_edits", "nodes": nodes, "edges": edges})
    issues.extend(graph.get("issues", []))
    errors = [i for i in issues if i.get("severity") == "ERROR"]
    warnings = [i for i in issues if i.get("severity") != "ERROR"]
    return {
        "ok": not errors,
        "error_count": len(errors),
        "warn_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "issues": issues,
    }
