#!/usr/bin/env python3
"""
backend/export_quest_gate.py — Quest-graph validation gate for .db0 export.

The gate validates the same sources the export actually ships, with the
same precedence the export collector uses (graph > overrides > legacy):

  1. the persisted authoring graphs of the project (state["graphs"]),
  2. the project-scoped custom-quest overrides store
     (index/quests_custom_overrides.json, compiled LTX blocks),
  3. the legacy quest_edits map (older projects / fallback),
  4. an inline single-quest node from the export payload (single-quest
     exports), which is the exact content that archive ships.

When called with only `quest_edits` (no context) the function keeps the
exact legacy behaviour for backwards compatibility.  With context it
validates the merged source set so a broken graph/overrides entry can
never slip through the pre-flight or the .db0 export gate.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import project_scope
import quest_pin_schema
from path_security import validate_identifier


def _validate_graph(graph: Dict[str, Any]) -> Dict[str, Any]:
    """Run the shared quest/dialog validator on one graph dict."""
    # Deferred import to avoid a circular import with v010_core_service
    # (v010 imports this module lazily inside its shims).
    from v010_core_service import validate_quest_or_dialog_graph  # noqa: E402
    res = validate_quest_or_dialog_graph(graph)
    return res if isinstance(res, dict) else {}


def _node_from_quest_edit(tid: str, tdata: Dict[str, Any]) -> Dict[str, Any]:
    """Map one legacy quest_edits entry to a validator node."""
    return {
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
    }


def _ltx_block_value(block: str, key: str) -> str:
    m = re.search(
        rf"(?m)^[ \t]*{re.escape(key)}[ \t]*=[ \t]*(.*?)[ \t]*$", block)
    return m.group(1).strip() if m else ""


def _node_from_ltx_block(block: str, tid: str) -> Optional[Dict[str, Any]]:
    """Parse one compiled task LTX block into a validator node.

    Returns None when the block carries no compiled quest content
    (e.g. a kind-node stub), so callers can skip it.
    """
    cond = _ltx_block_value(block, "condlist_0") or _ltx_block_value(block, "cond_0")
    on_complete = _ltx_block_value(block, "on_complete")
    on_init = _ltx_block_value(block, "on_init")
    if not cond and not on_complete and not on_init:
        return None
    return {
        "id": tid,
        "node_kind": "",
        "condition_expr": "",
        "action_expr": "",
        "on_complete": on_complete,
        "on_init": on_init,
        "on_fail": _ltx_block_value(block, "on_fail"),
        "precondition": _ltx_block_value(block, "precondition"),
        "cond_0": cond,
        "target_functor": _ltx_block_value(block, "target"),
    }


def _node_from_single_quest(single_qid: str,
                            node: Dict[str, Any]) -> Dict[str, Any]:
    """Map the payload's inline single_quest_node to a validator node."""
    return {
        "id": single_qid,
        "node_kind": str(node.get("node_kind") or ""),
        "condition_expr": str(node.get("condition_expr") or node.get("cond") or ""),
        "action_expr": str(node.get("action_expr") or ""),
        "on_complete": str(node.get("on_complete") or ""),
        "on_init": str(node.get("on_init") or ""),
        "on_fail": str(node.get("on_fail") or ""),
        "precondition": str(node.get("precondition") or ""),
        "cond_0": str(node.get("condlist_0") or node.get("cond_0")
                      or node.get("cond") or ""),
        "target_functor": str(node.get("target_functor") or node.get("target") or ""),
    }


def _load_overrides_store(
    overrides_path: Any,
) -> Tuple[Dict[str, Any], Optional[str]]:
    """Read the custom-quest overrides store.

    Returns (tasks_map, problem_or_None).  A present-but-unreadable store
    is a problem: exporting without it would silently omit custom quests.
    A missing store is not a problem (nothing custom was saved).
    """
    if overrides_path is None:
        return {}, None
    try:
        path = Path(overrides_path)
    except Exception:
        return {}, None
    if not path.is_file():
        return {}, None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {}, (f"Quest overrides store {path.name} is unreadable "
                    f"({type(exc).__name__}: {exc}); refusing to export "
                    "so custom quests are not silently omitted")
    tasks = data.get("tasks") if isinstance(data, dict) else None
    if not isinstance(tasks, dict):
        return {}, (f"Quest overrides store {path.name} has no 'tasks' "
                    "object; refusing to export so custom quests are "
                    "not silently omitted")
    return tasks, None


def _summarize_issues(issues: List[Any]) -> Dict[str, Any]:
    """Dedupe validator issues and aggregate the report shape."""
    unique: List[Dict[str, Any]] = []
    seen = set()
    for issue in issues:
        if not isinstance(issue, dict):
            continue
        key = (issue.get("severity"), issue.get("code"),
               issue.get("node_id"), issue.get("message_en"))
        if key in seen:
            continue
        seen.add(key)
        unique.append(issue)
    errors = [i for i in unique if i.get("severity") == "ERROR"]
    warnings = [i for i in unique if i.get("severity") != "ERROR"]
    return {
        "ok": not errors,
        "error_count": len(errors),
        "warn_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "issues": unique,
    }


def _validate_legacy_quest_edits(
    quest_edits: Dict[str, Any],
) -> Dict[str, Any]:
    """Legacy gate: build a graph from the edited quests (edges =
    give_task(...) to other *edited* quests; references to vanilla
    quests are not dangling) and run validate_quest_or_dialog_graph on
    it.  Kept as the exact no-context behaviour."""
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
        nodes.append(_node_from_quest_edit(str(tid), tdata))
    for node in nodes:
        for field in ("on_complete", "on_init"):
            for target in re.findall(r"give_task\(([A-Za-z0-9_]+)\)", node[field]):
                if target in valid_ids:
                    edges.append({"from": node["id"], "to": target,
                                  "label": "give_task"})
    graph = _validate_graph(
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


def _validate_quest_sources_for_export(
    quest_edits: Dict[str, Any],
    *,
    state: Optional[Dict[str, Any]] = None,
    project: Optional[str] = None,
    overrides_path: Any = None,
    single_quest_id: Optional[str] = None,
    single_quest_node: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Validate the merged quest source set (see module docstring).

    Precedence mirrors the export collector: persisted graphs win, then
    overrides-store entries, then legacy quest_edits, then the inline
    single-quest payload node (always validated because it is the exact
    content of a single-quest export).
    """
    if not isinstance(quest_edits, dict):
        quest_edits = {}

    issues: List[Dict[str, Any]] = []
    nodes_by_id: Dict[str, Dict[str, Any]] = {}
    covered: set = set()

    # 1. Persisted authoring graphs (project-scoped), each validated
    #    separately so campaigns/levels can never create cross-graph
    #    false positives.
    graphs = state.get("graphs") if isinstance(state, dict) else None
    if isinstance(graphs, dict):
        for key, entry in graphs.items():
            if not isinstance(key, str) or not key.startswith(("quest:", "dialog:")):
                continue
            if not isinstance(entry, dict):
                continue
            if not project_scope.belongs_to(entry, project or ""):
                continue
            # Validate every persisted node, including id-less ones (a corrupt graph must not pass while the export drops it).
            all_nodes = [n for n in (entry.get("nodes") or [])
                         if isinstance(n, dict)]
            if not all_nodes:
                continue
            ids = {str(n["id"]) for n in all_nodes if n.get("id")}
            covered |= ids
            internal_edges = [
                {"from": e.get("from"), "to": e.get("to"),
                 "label": e.get("label") or "give_task"}
                for e in (entry.get("edges") or [])
                if isinstance(e, dict)
                and e.get("from") in ids and e.get("to") in ids]
            res = _validate_graph(
                {"id": str(key), "nodes": all_nodes,
                 "edges": internal_edges})
            issues.extend(res.get("issues") or [])

    # 2. Project-scoped overrides store (compiled LTX blocks), for
    #    quests not covered by a graph (graph wins on conflict).
    overrides_tasks, overrides_problem = _load_overrides_store(overrides_path)
    if overrides_problem:
        issues.append({
            "severity": "ERROR", "code": "QUEST_OVERRIDES_UNREADABLE",
            "node_id": "",
            "message_en": overrides_problem,
            "message_ru": overrides_problem,
        })
    if overrides_tasks and project:
        for tid, tdata in project_scope.scoped_mapping(
                overrides_tasks, project).items():
            if tid in covered or not isinstance(tdata, dict):
                continue
            try:
                validate_identifier(tid, "quest id")
            except (ValueError, TypeError):
                issues.append({
                    "severity": "WARN", "code": "INVALID_QUEST_ID",
                    "node_id": str(tid),
                    "message_en": f"Quest edit with invalid id {tid!r} is skipped in the export.",
                    "message_ru": f"Правка квеста с некорректным id {tid!r} пропущена при экспорте.",
                })
                continue
            # Kind nodes compile into neighbouring quest fields and have
            # no task section; the quest/graph entry carries the tokens.
            if tdata.get("node_kind") in quest_pin_schema.KIND_NODE_KINDS:
                continue
            node = None
            block = tdata.get("compiled_ltx")
            if isinstance(block, str) and block.strip():
                node = _node_from_ltx_block(block, tid)
            if node is None:
                node = _node_from_quest_edit(tid, tdata)
            if node is not None:
                nodes_by_id[tid] = node

    # 3. Legacy quest_edits for quests not covered by a graph/overrides.
    for tid, tdata in quest_edits.items():
        if tid in covered:
            continue
        try:
            validate_identifier(tid, "quest id")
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
        node = _node_from_quest_edit(str(tid), tdata)
        if node is not None:
            nodes_by_id[str(tid)] = node

    # 4. Inline single-quest node: always validate, it is the exact
    #    content a single-quest export ships.
    if (single_quest_id and isinstance(single_quest_node, dict)
            and single_quest_node.get("node_kind")
            not in quest_pin_schema.KIND_NODE_KINDS):
        nodes_by_id[str(single_quest_id)] = _node_from_single_quest(
            str(single_quest_id), single_quest_node)

    nodes = list(nodes_by_id.values())
    edges: List[Dict[str, str]] = []
    for node in nodes:
        for field in ("on_complete", "on_init"):
            for target in re.findall(
                    r"give_task\(([A-Za-z0-9_]+)\)", node.get(field) or ""):
                if target in nodes_by_id:
                    edges.append({"from": node["id"], "to": target,
                                  "label": "give_task"})
    deduped_edges: List[Dict[str, str]] = []
    seen_edges = set()
    for edge in edges:
        key = (edge["from"], edge["to"], edge["label"])
        if key not in seen_edges:
            seen_edges.add(key)
            deduped_edges.append(edge)

    if nodes:
        res = _validate_graph(
            {"id": "export_quest_sources", "nodes": nodes,
             "edges": deduped_edges})
        issues.extend(res.get("issues") or [])

    return _summarize_issues(issues)


def _validate_quest_edits_for_export(
    quest_edits: Dict[str, Any],
    *,
    state: Optional[Dict[str, Any]] = None,
    project: Optional[str] = None,
    overrides_path: Any = None,
    single_quest_id: Optional[str] = None,
    single_quest_node: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Quest-graph validation gate for the .db0 / MO2 export.

    With no context this is the legacy quest_edits-only gate (exact
    previous behaviour).  With state/project/overrides_path/single
    context it validates the merged source set the export ships —
    persisted graphs, the project-scoped overrides store, the legacy
    edits and the inline single-quest node — so broken new-format
    quests/graphs can never pass pre-flight or the export gate.
    """
    if (state is None and project is None and overrides_path is None
            and single_quest_node is None):
        return _validate_legacy_quest_edits(quest_edits)
    return _validate_quest_sources_for_export(
        quest_edits,
        state=state,
        project=project,
        overrides_path=overrides_path,
        single_quest_id=single_quest_id,
        single_quest_node=single_quest_node,
    )
