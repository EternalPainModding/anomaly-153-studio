#!/usr/bin/env python3
"""Project summary model: manifest plus autosave/snapshot statistics."""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any, Dict

import autosave_service as autosave

from project_manifest import _project_dir_at, sanitize_project_id


def compute_project_summary(
    project_id: str,
    active_project_id: str = "default",
    *,
    projects_dir: Path,
    load_manifest,
    manifest_corrupt_reason,
    logger,
) -> Dict[str, Any]:
    pid = sanitize_project_id(project_id)
    manifest = load_manifest(pid)  # read-only (B07)
    pdir = _project_dir_at(pid, False, projects_dir)
    state_file = pdir / "autosave" / "state_latest.json"
    placed_count = 0
    quest_count = 0
    dialog_count = 0
    graph_count = 0
    stats_warning = None
    with autosave._STATE_LOCK:
        live_state = (
            copy.deepcopy(autosave.CURRENT_STATE)
            if pid == active_project_id
            and autosave.CURRENT_STATE.get("project") == pid
            else None
        )
    if live_state is not None:
        placed_count = len(live_state.get("placed_objects") or [])
        quest_count = len(live_state.get("quest_edits") or {})
        dialog_count = len(live_state.get("dialog_edits") or {})
        graph_count = len(live_state.get("graphs") or {})
    elif state_file.is_file():
        try:
            st = json.loads(state_file.read_text(encoding="utf-8"))
            placed_count = len(st.get("placed_objects") or [])
            quest_count = len(st.get("quest_edits") or {})
            dialog_count = len(st.get("dialog_edits") or {})
            graph_count = len(st.get("graphs") or {})
        except Exception as exc:
            # Paket AS: corrupt autosave read as "0 objects /
            # 0 quests" in the project list (debug log only).
            logger.warning(
                "Autosave %s unreadable for project summary", state_file,
                exc_info=True,
            )
            stats_warning = (
                f"autosave unreadable ({type(exc).__name__}: {exc}); "
                "counts below are not the real project size")
    snap_dir = pdir / "snapshots"
    snapshots = sorted([p.name for p in snap_dir.glob("*.json")], reverse=True) if snap_dir.is_dir() else []
    slug = re.sub(r"[^a-z0-9_]", "_", pid.lower()).strip("_") or "default"
    lua_file = pdir / "gamedata" / "scripts" / f"mod_studio_spawns_{slug}.script"
    return {
        "project_id": pid,
        "is_active": pid == active_project_id,
        "manifest_path": str(pdir / "project.anomaly"),
        "gamedata_path": str(pdir / "gamedata"),
        "lua_script_path": str(lua_file),
        "lua_script_exists": lua_file.is_file(),
        "manifest": manifest,
        "stats": {
            "placed_objects_count": placed_count,
            "quest_edits_count": quest_count,
            "dialog_edits_count": dialog_count,
            "graphs_count": graph_count,
            "snapshots_count": len(snapshots),
        },
        # Paket AS: name the 15-entry cap instead of looking
        # complete (stats.snapshots_count carries the total).
        "snapshots": snapshots[:15],
        "snapshots_returned": min(len(snapshots), 15),
        "snapshots_truncated": len(snapshots) > 15,
        "stats_warning": stats_warning,
        "manifest_warning": (
            f"project.anomaly corrupt ({_mc}); title/version/entry "
            "points shown are defaults, not the saved manifest, "
            "and saving the manifest is refused until it is fixed"
            if (_mc := manifest_corrupt_reason(pid)) else None),
    }