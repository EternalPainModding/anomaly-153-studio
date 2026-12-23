#!/usr/bin/env python3
"""
backend/autosave_graph.py — Quest/dialog whole-graph persistence (Paket L).

save_graph_payload / load_graph_payload / reset_graph_payload.
"""
from __future__ import annotations

import copy
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from path_security import sanitize_component
import graph_persistence

import autosave_access as ag

from autosave_state import (
    _autosave_dir,
    check_payload_project_guard,
    get_project_generation,
)
from autosave_persistence import (
    _persist_autosave,
    push_undo_snapshot,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 2b. WHOLE-GRAPH PERSISTENCE (Paket L)
# ---------------------------------------------------------------------------
def save_graph_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Persist one quest/dialog authoring graph for the active project.

    The graph (node kinds, positions, typed wires, compiled_into /
    edge-compiled provenance) lands in ag.CURRENT_STATE["graphs"] and
    in the project autosave state file (atomic write + .bak backup
    via _persist_autosave), so a browser reload -- or a server
    restart -- restores exactly this graph.  Structurally invalid
    payloads are rejected with every problem listed and nothing is
    written; semantic authoring errors (invalid expressions) are
    stored verbatim for the validator to flag.  No backend undo
    snapshot: graph undo/redo lives in the frontend history, whose
    restores re-save through here.
    """
    if not isinstance(payload, dict):
        return {"ok": False, "code": "BAD_REQUEST", "http_status": 400,
                "error": "Graph payload must be an object"}
    guard_error = check_payload_project_guard(payload)
    if guard_error is not None:
        guard_error.setdefault("http_status", 409)
        return guard_error
    entry = {
        "schema_version": graph_persistence.GRAPH_SCHEMA_VERSION,
        "kind": payload.get("kind"),
        "graph_id": payload.get("graph_id"),
        "label": payload.get("label") or "",
        "layout_mode": payload.get("layout_mode") or "serpentine",
        "selected_id": payload.get("selected_id"),
        "nodes": payload.get("nodes"),
        "edges": payload.get("edges"),
    }
    problems = graph_persistence.validate_graph_entry(entry)
    if problems:
        return {
            "ok": False, "code": "INVALID_GRAPH", "http_status": 400,
            "error": "Graph not saved: " + "; ".join(problems),
            "problems": problems,
        }
    with ag._STATE_LOCK:
        project = str(ag.CURRENT_STATE.get("project") or "default")
        graphs = ag.CURRENT_STATE.get("graphs")
        if not isinstance(graphs, dict):
            graphs = {}
        key = graph_persistence.graph_key(entry["kind"], entry["graph_id"])
        if key not in graphs and len(graphs) >= \
                graph_persistence.MAX_GRAPHS_PER_PROJECT:
            # Paket R: same cap the autosave payload enforces;
            # updating an existing graph is always allowed.
            return {
                "ok": False, "code": "GRAPH_LIMIT", "http_status": 400,
                "error": f"Project already stores {len(graphs)} graphs "
                         f"(limit "
                         f"{graph_persistence.MAX_GRAPHS_PER_PROJECT}); "
                         f"reset an unused graph before saving "
                         f"'{key}'. Nothing was written.",
            }
        previous = graphs.get(key)
        previous_problems = (
            graph_persistence.validate_graph_entry(previous)
            if previous is not None else [])
        stored = graph_persistence.normalize_graph_entry(
            entry, project=project,
            updated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        graphs[key] = stored
        ag.CURRENT_STATE["graphs"] = graphs
        generation = get_project_generation()
    _persist_autosave("Save quest/dialog graph", "Сохранение графа")
    result = {
        "ok": True,
        "project": project,
        "project_generation": generation,
        "graph": stored,
        "summary": graph_persistence.entry_summary(stored),
    }
    if previous_problems:
        # The corrupt entry is replaced only now, explicitly, and
        # the pre-write state survives as state_latest.json.bak.
        result["warnings"] = [
            "Previously stored graph was corrupt ("
            + "; ".join(previous_problems)
            + "); it was replaced and the old autosave state is kept "
              "as state_latest.json.bak"]
    return result


def load_graph_payload(kind: Any, graph_id: Any,
                       project: Any = None) -> Dict[str, Any]:
    """Persisted graph for the active project, read from disk.

    Reading the autosave file (not just memory) proves the graph
    survived persistence and surfaces on-disk corruption honestly:
    a corrupt entry yields CORRUPT_GRAPH_STATE with the problems
    and is left untouched on disk.  No entry (including pre-Paket-L
    states) is a clean ``found: False``.
    """
    problems = graph_persistence.validate_graph_identity(kind, graph_id)
    if problems:
        return {"ok": False, "code": "BAD_REQUEST", "http_status": 400,
                "error": "; ".join(problems), "problems": problems}
    with ag._STATE_LOCK:
        active_project = str(ag.CURRENT_STATE.get("project") or "default")
        generation = get_project_generation()
    if project and sanitize_component(str(project)) != \
            sanitize_component(active_project):
        return {
            "ok": False, "code": "PROJECT_MISMATCH", "http_status": 409,
            "error": f"Graph request is for project '{project}' but "
                     f"the active project is '{active_project}'; "
                     "switch projects before loading its graphs",
            "active_project": active_project,
            "project_generation": generation,
        }
    state_file = _autosave_dir(active_project, create=False) / \
        "state_latest.json"
    if not state_file.is_file():
        return {"ok": True, "found": False, "graph": None,
                "project": active_project,
                "project_generation": generation,
                "kind": kind, "graph_id": graph_id}
    try:
        state = json.loads(state_file.read_text(encoding="utf-8"))
    except Exception as exc:
        return {
            "ok": False, "code": "CORRUPT_GRAPH_STATE",
            "http_status": 409,
            "error": f"Autosave state of project '{active_project}' "
                     f"is corrupt ({type(exc).__name__}: {exc}); "
                     "persisted graph not loaded and file left "
                     "untouched",
            "problems": [f"{type(exc).__name__}: {exc}"],
            "project": active_project,
        }
    entry, problems = graph_persistence.extract_entry(state, kind, graph_id)
    if problems:
        return {
            "ok": False, "code": "CORRUPT_GRAPH_STATE",
            "http_status": 409,
            "error": f"Persisted {kind} graph '{graph_id}' of project "
                     f"'{active_project}' is corrupt: "
                     + "; ".join(problems)
                     + ". It was not loaded or overwritten; use "
                       "Reset Graph in the Quests tab to remove it "
                       "(the previous state is kept as "
                       "state_latest.json.bak), or fix it in "
                       "state_latest.json.",
            "problems": problems,
            "project": active_project,
            "kind": kind, "graph_id": graph_id,
        }
    return {
        "ok": True, "found": entry is not None, "graph": entry,
        "summary": (graph_persistence.entry_summary(entry)
                    if entry is not None else None),
        "project": active_project,
        "project_generation": generation,
        "kind": kind, "graph_id": graph_id,
    }


def reset_graph_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Remove one persisted graph so the fresh config graph loads again.

    Paket M: until now a persisted campaign/dialog graph always won
    over the fresh config graph and the only way back was hand-editing
    ``state_latest.json``.  Reset is explicit and guarded:

    * ``confirm`` must be literally ``True`` (the UI asks first);
      anything else is refused and nothing is touched.
    * Only the one ``kind:graph_id`` entry of the *active* project is
      removed; other graphs/projects and ``quest_edits``/
      ``dialog_edits`` (individually saved nodes) stay untouched --
      the caller/UI must say so, reset is not a project wipe.
    * A backend undo snapshot is pushed before removal and the
      autosave write keeps the previous state as ``state_latest.json.bak``,
      so the removed graph is recoverable twice over.
    * A structurally corrupt entry can be reset too (that is the
      recovery path the corrupt-load error now points at); its
      problems are reported in the result instead of blocking.
    * No persisted entry is an honest no-op (``reset: False``,
      nothing written), so the UI can still reload the fresh graph.
    """
    if not isinstance(payload, dict):
        return {"ok": False, "code": "BAD_REQUEST", "http_status": 400,
                "error": "Graph reset payload must be an object"}
    guard_error = check_payload_project_guard(payload)
    if guard_error is not None:
        guard_error.setdefault("http_status", 409)
        return guard_error
    kind, graph_id = payload.get("kind"), payload.get("graph_id")
    problems = graph_persistence.validate_graph_identity(kind, graph_id)
    if problems:
        return {"ok": False, "code": "BAD_REQUEST", "http_status": 400,
                "error": "; ".join(problems), "problems": problems}
    if payload.get("confirm") is not True:
        return {
            "ok": False, "code": "CONFIRM_REQUIRED", "http_status": 400,
            "error": f"Resetting the saved {kind} graph '{graph_id}' "
                     "needs explicit confirmation (confirm: true); "
                     "nothing was changed",
        }
    key = graph_persistence.graph_key(kind, graph_id)
    with ag._STATE_LOCK:
        project = str(ag.CURRENT_STATE.get("project") or "default")
        generation = get_project_generation()
        graphs = ag.CURRENT_STATE.get("graphs")
        if not isinstance(graphs, dict):
            graphs = {}
        previous = graphs.get(key)
        if previous is None:
            # The entry may exist only on disk (state file edited or
            # written after this process loaded it).  load_graph reads
            # disk, so reset must see the same entry -- otherwise it
            # would claim "nothing to reset" while the corrupt/saved
            # graph keeps winning on every load.  Adopt the on-disk
            # graphs (only that key) and remove from there; a wholly
            # unreadable state file cannot lose a single entry and is
            # reported untouched instead.
            state_file = _autosave_dir(project, create=False) / \
                "state_latest.json"
            if state_file.is_file():
                try:
                    disk_state = json.loads(
                        state_file.read_text(encoding="utf-8"))
                except Exception as exc:
                    return {
                        "ok": False, "code": "CORRUPT_GRAPH_STATE",
                        "http_status": 409,
                        "error": f"Autosave state of project "
                                 f"'{project}' is corrupt "
                                 f"({type(exc).__name__}: {exc}); a "
                                 "single graph cannot be reset from "
                                 "it and the file was left untouched "
                                 "(state_latest.json.bak holds the "
                                 "previous state)",
                        "problems": [f"{type(exc).__name__}: {exc}"],
                        "project": project,
                        "kind": kind, "graph_id": graph_id,
                    }
                disk_graphs = (disk_state.get("graphs")
                               if isinstance(disk_state, dict) else None)
                if isinstance(disk_graphs, dict) \
                        and disk_graphs.get(key) is not None:
                    graphs = copy.deepcopy(disk_graphs)
                    ag.CURRENT_STATE["graphs"] = graphs
                    previous = graphs.get(key)
        if previous is None:
            return {
                "ok": True, "reset": False, "found": False,
                "project": project, "project_generation": generation,
                "kind": kind, "graph_id": graph_id,
                "message": f"No saved {kind} graph '{graph_id}' in "
                           f"project '{project}'; nothing to reset, "
                           "the fresh config graph already loads",
            }
        previous_problems = graph_persistence.validate_graph_entry(previous)
        summary = (graph_persistence.entry_summary(previous)
                   if not previous_problems else None)
        # Undo first (snapshot of the state *with* the graph), then
        # remove exactly this entry.
        push_undo_snapshot(
            f"Reset saved {kind} graph '{graph_id}'",
            f"Сброс сохранённого графа '{graph_id}'")
        graphs = dict(graphs)
        del graphs[key]
        ag.CURRENT_STATE["graphs"] = graphs
        undo_count = len(ag.UNDO_STACK)
    _persist_autosave(
        f"Reset saved {kind} graph '{graph_id}'",
        f"Сброс сохранённого графа '{graph_id}'")
    result = {
        "ok": True, "reset": True, "found": True,
        "project": project, "project_generation": generation,
        "kind": kind, "graph_id": graph_id,
        "summary": summary,
        "backup": "state_latest.json.bak",
        "undo_count": undo_count,
        "message": f"Saved {kind} graph '{graph_id}' removed from "
                   f"project '{project}'; the previous autosave state "
                   "is kept as state_latest.json.bak and backend Undo "
                   "restores it",
    }
    if previous_problems:
        result["warnings"] = [
            "Previously stored graph was corrupt ("
            + "; ".join(previous_problems)
            + "); the reset removed it and the old autosave state is "
              "kept as state_latest.json.bak"]
    return result

