#!/usr/bin/env python3
"""Quest task extraction from persisted authoring graphs (export parity)."""
from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Tuple

import graph_persistence
import project_scope
import quest_pin_schema


def _is_quest_task_node(node: Dict[str, Any]) -> bool:
    if not isinstance(node, dict):
        return False
    kind = quest_pin_schema.node_kind(node)
    if kind in quest_pin_schema.KIND_NODE_KINDS:
        return False
    if kind == "dialog":
        return False
    nid = str(node.get("id") or "")
    if nid.startswith("phr_"):
        return False
    return kind == "quest" or node.get("node_kind") in (None, "", "quest")


def _node_to_task_data(node: Dict[str, Any]) -> Dict[str, Any]:
    tid = str(node.get("task_id") or node.get("quest_id") or node.get("id") or "").strip()
    if not tid:
        return {}
    out = copy.deepcopy(node)
    out["task_id"] = tid
    out["quest_id"] = tid
    return out


def quest_tasks_from_graph_entry(entry: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    if not isinstance(entry, dict):
        return {}
    nodes = entry.get("nodes")
    if not isinstance(nodes, list):
        return {}
    edges = entry.get("edges") if isinstance(entry.get("edges"), list) else []
    tasks: Dict[str, Dict[str, Any]] = {}
    for node in nodes:
        if not _is_quest_task_node(node):
            continue
        tdata = _node_to_task_data(node)
        tid = tdata.get("task_id")
        if not tid:
            continue
        tasks[tid] = tdata
    # Kind wiring tokens should already be on quest fields in saved graphs;
    # ensure desired compiles are present for validation-oriented exports.
    try:
        for want in quest_pin_schema.desired_kind_compiles(nodes, edges):
            tid = str(want.get("node_id") or "")
            field = str(want.get("field") or "")
            token = str(want.get("token") or "")
            if tid not in tasks or not field or not token:
                continue
            cur = str(tasks[tid].get(field) or "")
            if token not in cur:
                tasks[tid][field] = f"{token} {cur}".strip()
    except Exception:
        pass
    return tasks


def quest_tasks_from_state(
    state: Dict[str, Any],
    project: str,
    *,
    legacy_quest_edits: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
    """Merge quest tasks: overrides store, persisted graphs, legacy quest_edits."""
    warnings: List[str] = []
    merged: Dict[str, Dict[str, Any]] = {}

    import json
    from pathlib import Path
    from studio_root import get_studio_root

    root = get_studio_root()
    overrides_path = root / "index" / "quests_custom_overrides.json"
    if overrides_path.is_file():
        try:
            ov = json.loads(overrides_path.read_text(encoding="utf-8"))
            tasks_map = ov.get("tasks") if isinstance(ov, dict) else None
            if isinstance(tasks_map, dict):
                scoped = project_scope.scoped_mapping(tasks_map, project)
                for tid, tdata in scoped.items():
                    if isinstance(tdata, dict):
                        merged[str(tid)] = copy.deepcopy(tdata)
        except Exception as exc:
            warnings.append(
                f"Quest overrides unreadable ({type(exc).__name__}: {exc})")

    graphs = state.get("graphs")
    if isinstance(graphs, dict):
        for key, entry in graphs.items():
            if not isinstance(key, str) or not key.startswith("quest:"):
                continue
            if not isinstance(entry, dict):
                continue
            if not project_scope.belongs_to(entry, project):
                continue
            for tid, tdata in quest_tasks_from_graph_entry(entry).items():
                prev = merged.get(tid)
                if isinstance(prev, dict):
                    combined = dict(prev)
                    combined.update(tdata)
                    merged[tid] = combined
                else:
                    merged[tid] = tdata

    if isinstance(legacy_quest_edits, dict):
        for tid, tdata in legacy_quest_edits.items():
            if not isinstance(tdata, dict):
                continue
            if tid not in merged:
                merged[str(tid)] = copy.deepcopy(tdata)

    return merged, warnings