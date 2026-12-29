#!/usr/bin/env python3
"""Project switch orchestration (R1 split from project_ops.py).

The switch is commit-last: the target project's cp1251 spawn script is
generated while the target state is loaded, and settings/autosave/generation
are only committed after that succeeds.  If generation refuses unencodable
characters, the incoming state and undo stacks are rolled back and a typed
error is returned without changing the active project.  Kept out of
project_ops.py so neither file grows past its monolith-guard baseline.
"""
from __future__ import annotations

import copy
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

import autosave_service as _autosave
import settings_service as _settings_service
import v010_core_service as _v010_core_service
from project_manifest import (
    _project_dir_at,
    _project_error,
    _project_exists_at,
    _resolve_project_id,
)


def switch_project_impl(
    payload: Dict[str, Any],
    projects_dir: Path,
    load_manifest,
    generate_lua_spawn_script,
    list_projects,
    *,
    settings_service=None,
    autosave=None,
    v010_core_service=None,
) -> Dict[str, Any]:
    # Defaults are the live modules; the optional overrides let the
    # project_ops facade keep its historical patch seams working after
    # the split (tests/monkeypatch project_ops.settings_service etc.).
    settings_service = settings_service or _settings_service
    autosave = autosave or _autosave
    v010_core_service = v010_core_service or _v010_core_service
    if not isinstance(payload, dict):
        return _project_error("BAD_REQUEST", "Project payload must be an object", 400)
    target_pid, err = _resolve_project_id(payload, "default")
    if err is not None:
        return err
    # Switching to a nonexistent project is an error, not a silent
    # create (B04) -- check before mutating settings/state/autosave.
    if not _project_exists_at(target_pid, projects_dir):
        return _project_error(
            "PROJECT_NOT_FOUND",
            f"Project '{target_pid}' does not exist; create it first",
            404,
        )
    # Audit fix: a corrupt target state_latest.json must be preserved
    # as .corrupt-<ts> BEFORE the switch resets state and persists an
    # empty default over it.  If the backup itself fails, abort the
    # switch instead of destroying the only copy.
    corrupt_info = autosave.quarantine_corrupt_autosave(target_pid)
    switch_warnings: List[str] = []
    if corrupt_info is not None:
        if not corrupt_info.get("backup_path"):
            return _project_error(
                "CORRUPT_AUTOSAVE_STATE",
                f"Autosave state of project '{target_pid}' is corrupt "
                f"({corrupt_info['problem']}) and could not be backed up; "
                "switch aborted so it is not overwritten",
                409,
            )
        switch_warnings.append(
            f"Autosave state of project '{target_pid}' was corrupt "
            f"({corrupt_info['problem']}); original preserved as "
            f"{corrupt_info['backup_path']} and defaults were loaded")
    autosave._persist_autosave("Pre-switch autosave", "Автосохранение перед переключением")

    _project_dir_at(target_pid, True, projects_dir)
    manifest = load_manifest(target_pid)

    # Snapshot the incoming project so a failed spawn-script generation
    # can roll the switch back before any committed state changes.
    previous_state = copy.deepcopy(autosave.CURRENT_STATE)
    previous_undo = list(autosave.UNDO_STACK)
    previous_redo = list(autosave.REDO_STACK)

    with autosave._STATE_LOCK:
        autosave.UNDO_STACK.clear()
        autosave.REDO_STACK.clear()
        autosave.CURRENT_STATE.clear()
        autosave.CURRENT_STATE.update({
            "project": target_pid,
            "active_level": manifest.get("entry_level", "l01_escape"),
            "active_campaign": manifest.get("entry_campaign", "tm_escape.ltx"),
            "active_dialog": manifest.get("entry_dialog", "inf_trader_buy_transitions"),
            "placed_objects": [],
            "quest_edits": {},
            "dialog_edits": {},
            "graphs": {},
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        # Re-entrant: load_autosave_state re-acquires _STATE_LOCK for
        # the update; holding it across the reset+load keeps another
        # thread from mutating the half-switched state.
        autosave.load_autosave_state(
            target_pid, apply_to_current=True, _quarantine_corrupt=False)
        autosave.CURRENT_STATE["project"] = target_pid
        placed_count = len(autosave.CURRENT_STATE.get("placed_objects", []))

    # Generate the target's spawn script BEFORE committing the switch.
    # Strict cp1251 generation can refuse unencodable names; a switch
    # must not report success while the new project has no script.
    lua_res = generate_lua_spawn_script(target_pid, write_to_disk=True)
    if not lua_res.get("ok"):
        with autosave._STATE_LOCK:
            autosave.UNDO_STACK.clear()
            autosave.UNDO_STACK.extend(previous_undo)
            autosave.REDO_STACK.clear()
            autosave.REDO_STACK.extend(previous_redo)
            autosave.CURRENT_STATE.clear()
            autosave.CURRENT_STATE.update(copy.deepcopy(previous_state))
        return {
            "ok": False,
            "code": lua_res.get("code") or "LUA_GENERATION_FAILED",
            "http_status": 400,
            "error": (lua_res.get("error")
                      or "Lua spawn script generation failed; "
                         "project switch aborted"),
            "project_id": target_pid,
            "active_project": previous_state.get("project", "default"),
            "lua_spawn_script": lua_res,
            "warnings": switch_warnings,
        }

    # Commit only after the script is ready.
    settings_service.save_settings({"active_project": target_pid})
    # Invalidate any in-flight mutating request composed for the
    # previous project (generation token, Phase 1.6).
    autosave.bump_project_generation()
    autosave._persist_autosave()
    # Project switch: project-scoped caches must not leak the previous
    # project's data into the new one (B17).
    from cache_registry import invalidate_caches
    invalidate_caches("project_switch")

    v010_core_service.append_log(
        "INFO",
        f"Switched active project to '{manifest.get('title', target_pid)}' ({target_pid}/project.anomaly, {placed_count} placed 3D objects).",
        f"Активный проект переключён на '{manifest.get('title', target_pid)}' ({target_pid}/project.anomaly, 3D объектов: {placed_count}).",
        category="project",
    )
    res = list_projects()
    res["state"] = autosave.CURRENT_STATE
    res["lua_spawn_script"] = lua_res
    if switch_warnings:
        res["warnings"] = switch_warnings
    return res
