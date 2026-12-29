#!/usr/bin/env python3
"""Project lifecycle operations: create, switch, save/snapshot and list."""
from __future__ import annotations

import copy
import json
import re
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

import autosave_service as autosave
import settings_service
import v010_core_service
from atomic_io import atomic_write_text

from project_manifest import (
    _project_dir_at,
    _project_error,
    _project_exists_at,
    _resolve_project_id,
    _validate_explicit_project_id,
    default_manifest,
    sanitize_project_id,
)


def list_projects_impl(
    projects_dir: Path,
    generate_lua_spawn_script,
    get_project_summary,
) -> Dict[str, Any]:
    """List existing projects.  Strictly read-only (B07): no project
    tree, manifest or Lua file is created by listing; the Lua script
    is an in-memory preview (write_to_disk=False).  A project counts
    as existing only with a manifest, so empty trees left behind by
    older versions are not listed as switchable projects."""
    st = settings_service.load_settings()
    active_pid = sanitize_project_id(st.get("active_project") or "default")

    pids = []
    if projects_dir.is_dir():
        pids = sorted({
            p.name for p in projects_dir.iterdir()
            if p.is_dir() and not p.name.startswith(".")
            and (p / "project.anomaly").is_file()
        })
    items = [get_project_summary(pid, active_pid) for pid in pids]
    active_summary = next((x for x in items if x["project_id"] == active_pid), None)
    lua_preview = generate_lua_spawn_script(active_pid, write_to_disk=False)
    return {
        "ok": True,
        "active_project": active_pid,
        "project_generation": autosave.get_project_generation(),
        "active_summary": active_summary,
        "projects": items,
        "lua_spawn_script": lua_preview,
    }


def create_project_impl(
    payload: Dict[str, Any],
    projects_dir: Path,
    switch_project,
    list_projects,
) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        return _project_error("BAD_REQUEST", "Project payload must be an object", 400)
    explicit_id = payload.get("project_id")
    if explicit_id is not None and (not isinstance(explicit_id, str)
                                    or not explicit_id.strip()):
        if isinstance(explicit_id, str) and not explicit_id.strip():
            explicit_id = None  # empty/whitespace = omitted (use title)
        else:
            # Truthy non-string ids are malformed; refusing here keeps
            # the error a 400 instead of an AttributeError 500 in
            # sanitize_project_id (which would otherwise guess "123").
            return _project_error(
                "INVALID_PROJECT_ID",
                f"project_id must be a string, got "
                f"{type(explicit_id).__name__}", 400)
    if explicit_id is not None:
        # Lossy ids ("a b" -> "a_b", >64 chars truncated) collide
        # with other projects: reject instead of silently rewriting.
        err = _validate_explicit_project_id(explicit_id)
        if err is not None:
            return err
    raw_id = explicit_id or payload.get("title") or f"mod_{int(time.time())}"
    pid = sanitize_project_id(raw_id)
    title = str(payload.get("title") or pid.replace("_", " ").title()).strip()
    version = str(payload.get("version") or "0.1.0").strip()
    description = str(payload.get("description") or "").strip()

    # Case-collision first: on Windows/macOS _project_exists("alpha")
    # already sees the "Alpha" directory, which would mask the
    # collision as a plain PROJECT_EXISTS.
    if projects_dir.is_dir():
        for existing in projects_dir.iterdir():
            if existing.is_dir() and existing.name != pid and existing.name.lower() == pid.lower():
                return _project_error(
                    "PROJECT_ID_COLLISION",
                    f"Project id '{pid}' collides with existing project "
                    f"'{existing.name}' (case-insensitive filesystems)",
                    409,
                )
    # Never overwrite an existing project (B04).
    if _project_exists_at(pid, projects_dir):
        return _project_error(
            "PROJECT_EXISTS",
            f"Project '{pid}' already exists; refusing to overwrite its manifest",
            409,
        )
    pdir = _project_dir_at(pid, False, projects_dir)
    if pdir.is_dir() and any(f.is_file() for f in pdir.rglob("*")):
        # A directory with content but no manifest is not ours to
        # adopt/overwrite.  An empty tree (old GET side effect) is fine.
        return _project_error(
            "PROJECT_EXISTS",
            f"Directory projects/{pid} already contains files but no "
            "project.anomaly manifest; refusing to overwrite it",
            409,
        )

    pdir = _project_dir_at(pid, True, projects_dir)
    manifest = default_manifest(pid, title=title, version=version, description=description)
    atomic_write_text(pdir / "project.anomaly", json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8", backup=True)

    state_file = pdir / "autosave" / "state_latest.json"
    if not state_file.is_file():
        init_state = {
            "project": pid,
            "active_level": manifest["entry_level"],
            "active_campaign": manifest["entry_campaign"],
            "active_dialog": manifest["entry_dialog"],
            "placed_objects": [],
            "quest_edits": {},
            "dialog_edits": {},
            "graphs": {},
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        atomic_write_text(state_file, json.dumps(init_state, indent=2, ensure_ascii=False), encoding="utf-8")

    if payload.get("switch_to", True):
        return switch_project({"project_id": pid})

    v010_core_service.append_log(
        "INFO",
        f"Created project '{title}' ({pid}) -> {pdir / 'project.anomaly'}",
        f"Создан проект '{title}' ({pid}) -> {pdir / 'project.anomaly'}",
        category="project",
    )
    return list_projects()


def switch_project_impl(
    payload: Dict[str, Any],
    projects_dir: Path,
    load_manifest,
    generate_lua_spawn_script,
    list_projects,
) -> Dict[str, Any]:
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

    settings_service.save_settings({"active_project": target_pid})
    # Invalidate any in-flight mutating request composed for the
    # previous project (generation token, Phase 1.6).
    autosave.bump_project_generation()
    _project_dir_at(target_pid, True, projects_dir)
    manifest = load_manifest(target_pid)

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
    autosave._persist_autosave()
    # Project switch: project-scoped caches must not leak the previous
    # project's data into the new one (B17).
    from cache_registry import invalidate_caches
    invalidate_caches("project_switch")
    lua_res = generate_lua_spawn_script(target_pid, write_to_disk=True)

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

def save_project_and_snapshot_impl(
    payload: Dict[str, Any],
    projects_dir: Path,
    save_manifest,
    generate_lua_spawn_script,
    list_projects,
) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        return _project_error("BAD_REQUEST", "Project payload must be an object", 400)
    st = settings_service.load_settings()
    active_pid = sanitize_project_id(st.get("active_project") or "default")
    pid, err = _resolve_project_id(payload, active_pid)
    if err is not None:
        return err
    # Only the active project may be saved (B05): saving a foreign
    # project used to repoint CURRENT_STATE at it and persist the
    # active project's in-memory state into the foreign autosave.
    if pid != active_pid:
        return _project_error(
            "PROJECT_NOT_ACTIVE",
            f"Project '{pid}' is not the active project ('{active_pid}'); "
            "switch to it before saving",
            409,
        )
    with autosave._STATE_LOCK:
        state_pid = autosave.CURRENT_STATE.get("project")
    if state_pid and state_pid != pid:
        return _project_error(
            "STATE_PROJECT_MISMATCH",
            f"In-memory state belongs to project '{state_pid}', not "
            f"'{pid}'; refusing to persist it into '{pid}'",
            409,
        )
    manifest = save_manifest(pid, payload)
    with autosave._STATE_LOCK:
        autosave.CURRENT_STATE["project"] = pid
    autosave._persist_autosave("Project Save", "Сохранение проекта")
    lua_res = generate_lua_spawn_script(pid, write_to_disk=True)
    if not lua_res.get("ok"):
        return {"ok": False, "code": lua_res.get("code") or "LUA_GENERATION_FAILED", "http_status": 400, "error": lua_res.get("error") or "Lua spawn script generation failed", "project_id": pid, "lua_spawn_script": lua_res}
    snap_file = None
    if payload.get("create_snapshot", False):
        snap_dir = _project_dir_at(pid, True, projects_dir) / "snapshots"
        # Millisecond + UUID suffix (audit fix: second-resolution
        # names collided for two snapshots within the same second,
        # silently overwriting the first).
        ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
        label = re.sub(r"[^a-zA-Z0-9_\-]", "_", str(payload.get("snapshot_label") or "snapshot")).strip("_")[:32]
        snap_path = snap_dir / f"{ts}_{uuid.uuid4().hex[:8]}_{label or 'snap'}.json"
        while snap_path.exists():
            snap_path = snap_dir / f"{ts}_{uuid.uuid4().hex[:8]}_{label or 'snap'}.json"
        with autosave._STATE_LOCK:
            state_snapshot = copy.deepcopy(autosave.CURRENT_STATE)
        snap_payload = {
            "manifest": manifest,
            "state": state_snapshot,
            "saved_at": datetime.now().isoformat(),
        }
        atomic_write_text(snap_path, json.dumps(snap_payload, indent=2, ensure_ascii=False), encoding="utf-8")
        snap_file = snap_path.name

    v010_core_service.append_log(
        "INFO",
        f"Saved project '{manifest['title']}' ({pid}/project.anomaly) + generated {lua_res['script_rel']} ({lua_res['entity_count']} entities).",
        f"Проект '{manifest['title']}' ({pid}/project.anomaly) сохранён + сгенерирован {lua_res['script_rel']} (объектов: {lua_res['entity_count']}).",
        category="project",
    )
    res = list_projects()
    res["snapshot_created"] = snap_file
    res["lua_spawn_script"] = lua_res
    return res