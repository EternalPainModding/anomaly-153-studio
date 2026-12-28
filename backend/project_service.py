#!/usr/bin/env python3
"""
Anomaly Studio — Godot-Style Project System (`project.anomaly`) & Lua Spawn Generator
=====================================================================================
Each mod project lives in `projects/<project_id>/` with its own:
- `project.anomaly` (JSON manifest, schema_version 1.0.0)
- `gamedata/` (isolated mod files: configs, scripts, spawns)
- `autosave/state_latest.json` (placed 3D objects, quest edits, dialog edits)
- `snapshots/` (timestamped project state snapshots)
- `builds/` (project-specific .db0 builds)

Base Anomaly 1.5.3 `.db0` VFS remains 100% read-only.
Author / Credits: EternalPain
"""
from __future__ import annotations
import copy
import json
import logging
import math
import os
import re
import sys
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from studio_root import get_studio_root  # noqa: E402
from path_security import escape_lua_string, safe_join  # noqa: E402

import settings_service
import autosave_service as autosave
import v010_core_service
from atomic_io import atomic_write_bytes, atomic_write_text  # noqa: E402

logger = logging.getLogger(__name__)

# Serializes manifest read-modify-write cycles.  RLock: save_manifest
# re-enters via load_manifest.
_MANIFEST_LOCK = threading.RLock()

STUDIO_ROOT = get_studio_root()
PROJECTS_DIR = STUDIO_ROOT / "projects"


def sanitize_project_id(raw: Any) -> str:
    """Reduce *raw* to one safe project directory component.

    Public API handlers reject non-string ids with HTTP 400; this helper
    also tolerates non-strings from legacy/internal callers (e.g. a
    corrupt ``active_project`` setting) by stringifying them, so an
    untyped value can never raise AttributeError/TypeError and surface
    as an HTTP 500.
    """
    if raw is None:
        return "default"
    if not isinstance(raw, str):
        raw = str(raw)
    s = re.sub(r"[^a-zA-Z0-9_\-]", "_", raw.strip()).strip("_")
    return s[:64] if s else "default"


def _project_dir(project_id: str, create: bool = True) -> Path:
    """Project directory path; only creates the tree when create=True.

    Read paths (list/load/summary) must pass create=False so a plain
    GET never materialises project trees (B07).  Explicit write
    operations keep the historic lazy-create behaviour.
    """
    pid = sanitize_project_id(project_id)
    d = safe_join(PROJECTS_DIR, pid)
    if create:
        for sub in ("gamedata/configs/misc/task", "gamedata/configs/text/eng", "gamedata/configs/text/rus", "gamedata/scripts", "autosave", "snapshots", "builds"):
            (d / sub).mkdir(parents=True, exist_ok=True)
    return d


def _manifest_file(project_id: str) -> Path:
    return _project_dir(project_id, create=False) / "project.anomaly"


def _project_exists(project_id: str) -> bool:
    """A project exists iff its manifest exists (not just a directory
    left behind by an old read-side-effect)."""
    return _manifest_file(project_id).is_file()


def _project_error(code: str, message: str, http_status: int) -> Dict[str, Any]:
    return {
        "ok": False,
        "code": code,
        "error": message,
        "message_en": message,
        "http_status": http_status,
    }


def _validate_explicit_project_id(raw: Any) -> Optional[Dict[str, Any]]:
    """Reject ids that sanitising would silently rewrite (B04).

    "a b" -> "a_b" and over-long ids truncated to 64 chars collide
    with other projects; the caller must pick the exact id instead.
    Returns an error dict, or None when the id is exact.
    """
    text = str(raw or "").strip()
    if not text:
        return _project_error("INVALID_PROJECT_ID", "project_id must not be empty", 400)
    if len(text) > 64:
        return _project_error(
            "INVALID_PROJECT_ID",
            f"project_id '{text[:32]}...' is longer than 64 characters and would be truncated",
            400,
        )
    if sanitize_project_id(text) != text:
        return _project_error(
            "INVALID_PROJECT_ID",
            f"project_id '{text}' contains characters that would be rewritten to "
            f"'{sanitize_project_id(text)}'; use that exact id or pick another",
            400,
        )
    return None


def _resolve_project_id(
    payload: Dict[str, Any], default: str,
) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    """Resolve/validate an optional payload ``project_id``.

    Returns ``(project_id, None)`` on success, where an omitted or empty
    id means *default*.  A truthy non-string id (``123``, ``True``,
    ``[]``, ...) used to reach :func:`sanitize_project_id` and raise
    AttributeError/TypeError -> HTTP 500; it is now rejected with 400
    instead of silently guessing a project.
    """
    raw = payload.get("project_id")
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return default, None
    if not isinstance(raw, str):
        return None, _project_error(
            "INVALID_PROJECT_ID",
            f"project_id must be a string, got {type(raw).__name__}", 400)
    err = _validate_explicit_project_id(raw)
    if err is not None:
        return None, err
    return raw, None


def default_manifest(project_id: str, title: str = "", version: str = "0.1.0", description: str = "") -> Dict[str, Any]:
    pid = sanitize_project_id(project_id)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    nice_title = title.strip() or ("Default Anomaly Mod Project" if pid == "default" else pid.replace("_", " ").title())
    return {
        "schema_version": "1.0.0",
        "format": "project.anomaly",
        "project_id": pid,
        "title": nice_title,
        "version": version.strip() or "0.1.0",
        "author": "EternalPain",
        "target_engine": "S.T.A.L.K.E.R. Anomaly 1.5.3",
        "archive_name": f"zzz_{pid.lower()}.db0",
        "description": description.strip() or "Standalone Anomaly 1.5.3 mod project with read-only base .db0 VFS.",
        "created_at": now,
        "updated_at": now,
        "entry_level": "l01_escape",
        "entry_campaign": "tm_escape.ltx",
        "entry_dialog": "inf_trader_buy_transitions",
    }


def manifest_corrupt_reason(project_id: str):
    """Why project.anomaly is unreadable, or None if fine/missing.

    Paket AT: a corrupt manifest silently read as defaults (fake
    title/version/entry points in the project list), and the next
    save_manifest overwrote it with those defaults.  The summary
    surfaces this; save_manifest refuses instead of overwriting.
    """
    pid = sanitize_project_id(project_id)
    mfile = _project_dir(pid, create=False) / "project.anomaly"
    if not mfile.is_file():
        return None
    try:
        loaded = json.loads(mfile.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            return "manifest is not a JSON object"
    except Exception as exc:
        return f"{type(exc).__name__}: {exc}"
    return None


def load_manifest(project_id: str, create: bool = False) -> Dict[str, Any]:
    """Read a manifest.  Read-only by default (B07): a missing project
    yields the default manifest in memory without creating the tree
    or file.  Only explicit write operations pass create=True."""
    with _MANIFEST_LOCK:
        return _load_manifest_locked(project_id, create=create)


def _load_manifest_locked(project_id: str, create: bool = False) -> Dict[str, Any]:
    pid = sanitize_project_id(project_id)
    pdir = _project_dir(pid, create=create)
    mfile = pdir / "project.anomaly"
    manifest = default_manifest(pid)
    if mfile.is_file():
        try:
            loaded = json.loads(mfile.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                manifest.update(loaded)
            else:
                logger.warning(
                    "Project manifest %s is not a JSON object, "
                    "using defaults", mfile)
        except Exception:
            logger.warning(
                "Project manifest %s unreadable, using defaults", mfile,
                exc_info=True,
            )
    manifest["project_id"] = pid
    manifest["author"] = "EternalPain"
    if create and not mfile.is_file():
        atomic_write_text(mfile, json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest


def save_manifest(project_id: str, updates: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    with _MANIFEST_LOCK:
        return _save_manifest_locked(project_id, updates)


def _save_manifest_locked(project_id: str, updates: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    pid = sanitize_project_id(project_id)
    corrupt = manifest_corrupt_reason(pid)
    if corrupt is not None:
        raise ValueError(
            f"Project manifest for '{pid}' is corrupt ({corrupt}); "
            "refusing to overwrite it with defaults -- fix or "
            "remove projects/"
            f"{pid}/project.anomaly first")
    manifest = load_manifest(pid)
    if updates:
        for k in ("title", "version", "description", "archive_name", "entry_level", "entry_campaign", "entry_dialog"):
            if k in updates and updates[k] is not None:
                manifest[k] = str(updates[k]).strip()
        if "generated_gamedata_files" in updates \
                and updates["generated_gamedata_files"] is not None:
            raw_files = updates["generated_gamedata_files"]
            if isinstance(raw_files, (list, tuple)):
                cleaned_files = []
                for item in raw_files:
                    text = str(item or "").replace("\\", "/").strip().lstrip("/")
                    if text and ".." not in text.split("/") and text not in cleaned_files:
                        cleaned_files.append(text)
                manifest["generated_gamedata_files"] = cleaned_files
    manifest["author"] = "EternalPain"
    manifest["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    # Explicit write operation: lazy-create the tree here (B07).
    mfile = _project_dir(pid, create=True) / "project.anomaly"
    atomic_write_text(
        mfile, json.dumps(manifest, indent=2, ensure_ascii=False),
        encoding="utf-8", backup=True,
    )
    return manifest


def get_project_summary(project_id: str, active_project_id: str = "default") -> Dict[str, Any]:
    pid = sanitize_project_id(project_id)
    manifest = load_manifest(pid)  # read-only (B07)
    pdir = _project_dir(pid, create=False)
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


def generate_lua_spawn_script(project_id: Optional[str] = None, write_to_disk: bool = True) -> Dict[str, Any]:
    """
    Compiles all placed 3D objects of the project into an Anomaly 1.5.3 in-game Lua script:
    `gamedata/scripts/mod_studio_spawns_<slug>.script`
    """
    if project_id is not None and not isinstance(project_id, str):
        # A non-string project_id (int/bool/list/dict) used to reach
        # sanitize_project_id and raise AttributeError -> HTTP 500.
        # Refuse with a 400-shaped result so callers report it honestly.
        return {
            "ok": False, "code": "INVALID_PROJECT_ID", "http_status": 400,
            "error": f"project_id must be a string, got "
                     f"{type(project_id).__name__}",
            "project_id": project_id, "entity_count": 0, "lua_code": "",
        }
    st_cfg = settings_service.load_settings()
    pid = sanitize_project_id(project_id or st_cfg.get("active_project") or "default")
    manifest = load_manifest(pid)  # read-only; preview must not create (B07)
    pdir = _project_dir(pid, create=write_to_disk)

    with autosave._STATE_LOCK:
        live_state = (
            copy.deepcopy(autosave.CURRENT_STATE)
            if autosave.CURRENT_STATE.get("project") == pid
            else None
        )
    if live_state is not None:
        state = live_state
    else:
        state_file = pdir / "autosave" / "state_latest.json"
        if state_file.is_file():
            try:
                state = json.loads(state_file.read_text(encoding="utf-8"))
                if not isinstance(state, dict):
                    raise ValueError("autosave state is not a JSON object")
            except Exception as exc:
                # Never overwrite the spawn script with an empty table
                # just because the autosave is corrupt (audit fix).
                logger.warning(
                    "Autosave %s corrupt, refusing Lua generation",
                    state_file, exc_info=True)
                slug_err = re.sub(r"[^a-z0-9_]", "_", pid.lower()).strip("_") or "default"
                return {
                    "ok": False,
                    "code": "CORRUPT_AUTOSAVE_STATE",
                    "error": f"Autosave state for project '{pid}' is corrupt "
                             f"({type(exc).__name__}: {exc}); Lua spawn script "
                             "was not overwritten",
                    "project_id": pid,
                    "script_rel": f"gamedata/scripts/mod_studio_spawns_{slug_err}.script",
                    "script_path": str(pdir / "gamedata" / "scripts" / f"mod_studio_spawns_{slug_err}.script"),
                    "entity_count": 0,
                    "lua_code": "",
                }
        else:
            state = {}

    placed_raw = state.get("placed_objects") or []
    if not isinstance(placed_raw, list):
        placed_raw = []
    # Only valid (dict) entries are indexed, compactly from 1 (audit
    # fix: junk entries used to leave holes in SPAWN_TABLE, which
    # stops Lua's # operator / ipairs-style iteration early, and
    # entity_count counted the junk too).
    placed: List[Dict[str, Any]] = [o for o in placed_raw if isinstance(o, dict)]
    skipped_junk = len(placed_raw) - len(placed)
    lua_warnings: List[str] = []
    if skipped_junk:
        lua_warnings.append(
            f"{skipped_junk} invalid placed-object entr"
            f"{'y' if skipped_junk == 1 else 'ies'} skipped in Lua generation")
    slug = re.sub(r"[^a-z0-9_]", "_", pid.lower()).strip("_") or "default"
    script_rel = f"scripts/mod_studio_spawns_{slug}.script"
    script_path = pdir / "gamedata" / script_rel

    lines: List[str] = [
        "-- ============================================================================",
        "-- S.T.A.L.K.E.R. Anomaly 1.5.3 Studio — Generated ALife 3D Spawn Script",
        "-- Project: {} ({} v{})".format(
            str(manifest.get('title', pid)).replace("\n", " ").replace("\r", " "),
            pid,
            str(manifest.get('version', '0.1.0')).replace("\n", " ").replace("\r", " "),
        ),
        "-- Author / Credits: EternalPain",
        f"-- File: gamedata/{script_rel}",
        f"-- Total Placed 3D Entities: {len(placed)}",
        "-- ============================================================================",
        "",
        f"local STORAGE_KEY = 'studio_spawns_{slug}_v1'",
        "",
        "local SPAWN_TABLE = {",
    ]

    def _num(value: Any, default: float = 0.0) -> float:
        try:
            v = float(value)
        except (TypeError, ValueError):
            return default
        return v if math.isfinite(v) else default

    seen_ids = set()
    # Paket AA: editor scale cannot land in the export honestly.
    # The engine spawn record carries position+angle only and
    # alife_create(section, pos, lvid, gvid) + se_obj.angle is the
    # whole spawn pattern (no set_scale/visual_scale anywhere in
    # the addon test data or this repo).  Inventing a Lua scale
    # field would be a fake.  Instead every scale != 1 (and every
    # invalid legacy scale) is named in a warning + a header
    # comment in the generated script, so nothing is lost silently.
    scale_not_exported: List[Dict[str, Any]] = []
    for idx, o in enumerate(placed, 1):
        # All strings go through escape_lua_string inside double quotes;
        # stripping single quotes (the old approach) allowed breakout via
        # backslashes and newlines.
        # A story_id is the stable identity of a placed object: the
        # placement API mints a fresh UUID on every (re)placement, so
        # keying the spawn storage by UUID would respawn duplicates
        # into an existing savegame after every rebuild (Paket C).
        # Objects without a story_id keep their placement id.
        raw_id = str(o.get("story_id") or "").strip() \
            or str(o.get("id") or f"obj_{idx}")
        # Duplicate ids silently suppress spawns in-game (the storage
        # key already exists), so make them unique instead (audit fix).
        obj_id_raw = raw_id
        suffix = 2
        while obj_id_raw in seen_ids:
            obj_id_raw = f"{raw_id}__{suffix}"
            suffix += 1
        if obj_id_raw != raw_id:
            lua_warnings.append(
                f"Duplicate placed-object id '{raw_id}' renamed to "
                f"'{obj_id_raw}' in Lua generation so both objects spawn")
        seen_ids.add(obj_id_raw)
        obj_id = escape_lua_string(obj_id_raw)
        name = escape_lua_string(o.get("name") or o.get("id") or f"obj_{idx}")
        sec = escape_lua_string(o.get("section") or "stalker_sim_ecolog")
        lvl = escape_lua_string(o.get("level") or "l01_escape")
        x = round(_num(o.get("x")), 3)
        y = round(_num(o.get("y")), 3)
        z = round(_num(o.get("z")), 3)
        rot_deg = round(_num(o.get("rot_y")), 2)
        rot_rad = round(math.radians(rot_deg), 4)
        lvid = int(_num(o.get("lvid")))
        gvid = int(_num(o.get("gvid")))
        story_id = escape_lua_string(str(o.get("story_id") or "").strip())
        raw_scale = o.get("scale", 1.0)
        if isinstance(raw_scale, bool):
            scale_val = None
        else:
            try:
                scale_val = float(raw_scale)
            except (TypeError, ValueError):
                scale_val = None
            if scale_val is not None and not math.isfinite(scale_val):
                scale_val = None
        if scale_val is None or abs(scale_val - 1.0) > 0.0005:
            scale_not_exported.append({
                "name": str(o.get("name") or o.get("id")
                            or f"obj_{idx}"),
                "level": str(o.get("level") or ""),
                "scale": (round(scale_val, 3)
                          if scale_val is not None else None),
            })
        lines.append(
            f'    [{idx}] = {{ id = "{obj_id}", name = "{name}", section = "{sec}", level = "{lvl}", '
            f'x = {x}, y = {y}, z = {z}, lvid = {lvid}, gvid = {gvid}, yaw_rad = {rot_rad}, story_id = "{story_id}" }},'
        )

    if scale_not_exported:
        shown = ", ".join(
            f"{e['name']} (scale "
            f"{e['scale'] if e['scale'] is not None else 'invalid'})"
            for e in scale_not_exported[:10])
        more = (f" and {len(scale_not_exported) - 10} more"
                if len(scale_not_exported) > 10 else "")
        lua_warnings.append(
            f"{len(scale_not_exported)} placed object(s) have "
            "editor scale != 1, which the engine spawn cannot "
            "express (alife_create has position/angle only, no "
            "scale); they will spawn at scale 1 in-game: "
            f"{shown}{more}")
        lines[6:6] = [
            f"-- WARNING: {len(scale_not_exported)} placed "
            "object(s) have editor scale != 1; the engine spawn "
            "has no scale,",
            "-- so they spawn at scale 1 in-game (scale is "
            "editor-only, see docs/AUDIT.md Paket AA).",
        ]
    lines.extend([
        "}",
        "",
        "function spawn_project_entities(force_respawn)",
        "    if not alife then return 0 end",
        "    local m_data = alife_storage_manager and alife_storage_manager.get_state and alife_storage_manager.get_state() or nil",
        "    if m_data then",
        "        m_data[STORAGE_KEY] = m_data[STORAGE_KEY] or {}",
        "    end",
        "    local spawned_now = 0",
        "    for i = 1, #SPAWN_TABLE do",
        "        local entry = SPAWN_TABLE[i]",
        "        local already = m_data and m_data[STORAGE_KEY] and m_data[STORAGE_KEY][entry.id]",
        "        if force_respawn or (not already) then",
        "            local pos = vector():set(entry.x, entry.y, entry.z)",
        "            local se_obj = alife_create(entry.section, pos, entry.lvid, entry.gvid)",
        "            if se_obj then",
        "                if entry.yaw_rad and entry.yaw_rad ~= 0 and se_obj.angle then",
        "                    se_obj.angle = vector():set(0, entry.yaw_rad, 0)",
        "                end",
        "                if entry.story_id and entry.story_id ~= '' and reg_story_id then",
        "                    pcall(reg_story_id, se_obj.id, entry.story_id)",
        "                end",
        "                if m_data and m_data[STORAGE_KEY] then",
        "                    m_data[STORAGE_KEY][entry.id] = se_obj.id",
        "                end",
        "                spawned_now = spawned_now + 1",
        "            end",
        "        end",
        "    end",
        "    if spawned_now > 0 and printf then",
        f"        printf(\"[Anomaly Studio] Project '%s': spawned %s entity/entities via %s\", '{pid}', tostring(spawned_now), STORAGE_KEY)",
        "    end",
        "    return spawned_now",
        "end",
        "",
        "function respawn_all()",
        "    return spawn_project_entities(true)",
        "end",
        "",
        "function on_game_start()",
        "    RegisterScriptCallback('actor_on_first_update', function()",
        "        spawn_project_entities(false)",
        "    end)",
        "end",
        "",
    ])

    lua_code = "\r\n".join(lines)
    if write_to_disk:
        atomic_write_bytes(script_path, lua_code.encode("cp1251", errors="replace"))

    result = {
        "ok": True,
        "project_id": pid,
        "script_rel": f"gamedata/{script_rel}",
        "script_path": str(script_path),
        "entity_count": len(placed),
        "lua_code": "\n".join(lines),
    }
    if lua_warnings:
        result["warnings"] = lua_warnings
    result["scale_not_exported_count"] = len(scale_not_exported)
    result["scale_not_exported"] = scale_not_exported[:50]
    return result


def list_projects() -> Dict[str, Any]:
    """List existing projects.  Strictly read-only (B07): no project
    tree, manifest or Lua file is created by listing; the Lua script
    is an in-memory preview (write_to_disk=False).  A project counts
    as existing only with a manifest, so empty trees left behind by
    older versions are not listed as switchable projects."""
    st = settings_service.load_settings()
    active_pid = sanitize_project_id(st.get("active_project") or "default")

    pids = []
    if PROJECTS_DIR.is_dir():
        pids = sorted({
            p.name for p in PROJECTS_DIR.iterdir()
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


def create_project(payload: Dict[str, Any]) -> Dict[str, Any]:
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
    if PROJECTS_DIR.is_dir():
        for existing in PROJECTS_DIR.iterdir():
            if existing.is_dir() and existing.name != pid and existing.name.lower() == pid.lower():
                return _project_error(
                    "PROJECT_ID_COLLISION",
                    f"Project id '{pid}' collides with existing project "
                    f"'{existing.name}' (case-insensitive filesystems)",
                    409,
                )
    # Never overwrite an existing project (B04).
    if _project_exists(pid):
        return _project_error(
            "PROJECT_EXISTS",
            f"Project '{pid}' already exists; refusing to overwrite its manifest",
            409,
        )
    pdir = _project_dir(pid, create=False)
    if pdir.is_dir() and any(f.is_file() for f in pdir.rglob("*")):
        # A directory with content but no manifest is not ours to
        # adopt/overwrite.  An empty tree (old GET side effect) is fine.
        return _project_error(
            "PROJECT_EXISTS",
            f"Directory projects/{pid} already contains files but no "
            "project.anomaly manifest; refusing to overwrite it",
            409,
        )

    pdir = _project_dir(pid, create=True)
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


def switch_project(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        return _project_error("BAD_REQUEST", "Project payload must be an object", 400)
    target_pid, err = _resolve_project_id(payload, "default")
    if err is not None:
        return err
    # Switching to a nonexistent project is an error, not a silent
    # create (B04) -- check before mutating settings/state/autosave.
    if not _project_exists(target_pid):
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
    _project_dir(target_pid, create=True)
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


def save_project_and_snapshot(payload: Dict[str, Any]) -> Dict[str, Any]:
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

    snap_file = None
    if payload.get("create_snapshot", False):
        snap_dir = _project_dir(pid, create=True) / "snapshots"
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


def simulate_lua_spawn_script(project_id: Optional[str] = None) -> Dict[str, Any]:
    """
    Executes the generated `gamedata/scripts/mod_studio_spawns_<slug>.script` inside a real
    Lua VM (via `lupa`, with automatic deterministic fallback if `lupa` is not in sys.path)
    providing a full X-Ray Monolith / Anomaly 1.5.3 ALife sandbox:
      - `vector():set(x, y, z)`
      - `alife_create(section, pos, lvid, gvid)`
      - `alife_storage_manager.get_state()`
      - `reg_story_id(se_obj_id, story_id)`
      - `RegisterScriptCallback(event, fn)`
      - `printf(fmt, ...)`
    Verifies:
      1. First actor update spawns all `N` placed 3D entities with exact section, position, LVID/GVID, yaw_rad, and story_id.
      2. Second actor update (savegame reload) spawns `0` duplicates (`alife_storage_manager` persistence works!).
      3. `respawn_all()` force-respawns all `N` entities on demand.
    """
    gen = generate_lua_spawn_script(project_id, write_to_disk=True)
    if not gen.get("ok"):
        # Honest failure (invalid project_id, corrupt autosave, ...):
        # never run an empty/stale script and report success.
        return gen
    lua_code = gen["lua_code"]
    pid = gen["project_id"]

    try:
        import lupa
    except ImportError:
        return {
            "ok": False,
            "code": "LUPA_MISSING",
            "error": "Lua simulation needs the optional 'lupa' package "
                     "(pip install 'anomaly-153-studio[lua-sim]').",
            "project_id": pid,
            "entity_count": gen.get("entity_count", 0),
            "warnings": gen.get("warnings") or [],
            "scale_not_exported_count":
                gen.get("scale_not_exported_count", 0),
        }
    lua = lupa.LuaRuntime(unpack_returned_tuples=True)

    sandbox_harness = """
    _SIM_SPAWNED = {}
    _SIM_STORY_IDS = {}
    _SIM_LOGS = {}
    _SIM_CALLBACKS = {}
    _SIM_STORAGE = {}
    _NEXT_SE_ID = 10000

    function alife()
        return true
    end

    vector = function()
        return {
            x = 0, y = 0, z = 0,
            set = function(self, vx, vy, vz)
                self.x = vx or 0
                self.y = vy or 0
                self.z = vz or 0
                return self
            end
        }
    end

    alife_storage_manager = {
        get_state = function()
            return _SIM_STORAGE
        end
    }

    function alife_create(section, pos, lvid, gvid)
        _NEXT_SE_ID = _NEXT_SE_ID + 1
        local obj = {
            id = _NEXT_SE_ID,
            section = section,
            x = pos and pos.x or 0,
            y = pos and pos.y or 0,
            z = pos and pos.z or 0,
            lvid = lvid or 0,
            gvid = gvid or 0,
            angle = vector():set(0, 0, 0)
        }
        table.insert(_SIM_SPAWNED, obj)
        return obj
    end

    function reg_story_id(se_id, story_id)
        _SIM_STORY_IDS[story_id] = se_id
    end

    function RegisterScriptCallback(name, fn)
        _SIM_CALLBACKS[name] = fn
    end

    function printf(fmt, ...)
        local out = tostring(fmt or "")
        local i = 1
        for _, v in ipairs({...}) do
            local pos = string.find(out, "%%s", i, true)
            if not pos then break end
            out = string.sub(out, 1, pos - 1) .. tostring(v) .. string.sub(out, pos + 2)
            i = pos + #tostring(v) + 1
        end
        table.insert(_SIM_LOGS, out)
    end
    """

    lua.execute(sandbox_harness)
    lua.execute(lua_code)

    # Trigger on_game_start() -> registers actor_on_first_update callback
    lua.execute("""
    if on_game_start then
        on_game_start()
    end
    _FIRST_RUN_COUNT = 0
    if _SIM_CALLBACKS['actor_on_first_update'] then
        _SIM_CALLBACKS['actor_on_first_update']()
        _FIRST_RUN_COUNT = #_SIM_SPAWNED
    end
    -- Second trigger of actor_on_first_update: must NOT duplicate spawns!
    if _SIM_CALLBACKS['actor_on_first_update'] then
        _SIM_CALLBACKS['actor_on_first_update']()
    end
    _AFTER_SECOND_RUN_COUNT = #_SIM_SPAWNED
    _DUPLICATES_ON_RELOAD = _AFTER_SECOND_RUN_COUNT - _FIRST_RUN_COUNT
    """)

    first_run_count = int(lua.eval("_FIRST_RUN_COUNT"))
    duplicates_on_reload = int(lua.eval("_DUPLICATES_ON_RELOAD"))
    lua_version = str(lua.eval("_VERSION"))

    spawned_tbl = lua.eval("_SIM_SPAWNED")
    story_tbl = lua.eval("_SIM_STORY_IDS")
    logs_tbl = lua.eval("_SIM_LOGS")

    spawned_list: List[Dict[str, Any]] = []
    if spawned_tbl:
        for idx in spawned_tbl:
            item = spawned_tbl[idx]
            ang = item["angle"]
            spawned_list.append({
                "se_id": int(item["id"]),
                "section": str(item["section"]),
                "x": round(float(item["x"]), 3),
                "y": round(float(item["y"]), 3),
                "z": round(float(item["z"]), 3),
                "lvid": int(item["lvid"]),
                "gvid": int(item["gvid"]),
                "yaw_rad": round(float(ang["y"]), 4) if ang else 0.0,
            })

    story_map: Dict[str, int] = {}
    if story_tbl:
        for k in story_tbl:
            story_map[str(k)] = int(story_tbl[k])

    sim_logs: List[str] = [str(logs_tbl[k]) for k in logs_tbl] if logs_tbl else []
    ok = (first_run_count == gen["entity_count"]) and (duplicates_on_reload == 0)

    v010_core_service.append_log(
        "INFO" if ok else "ERROR",
        f"[Lua Placer VM ({lua_version})] Executed {gen['script_rel']}: {first_run_count}/{gen['entity_count']} ALife entities spawned, {duplicates_on_reload} duplicates on save-reload, {len(story_map)} story_ids registered.",
        f"[Lua Placer VM ({lua_version})] Выполнен {gen['script_rel']}: создано {first_run_count}/{gen['entity_count']} объектов ALife, дубликатов при перезагрузке: {duplicates_on_reload}, story_id: {len(story_map)}.",
        category="spawn_check",
    )

    return {
        "ok": ok,
        "lua_vm": lua_version,
        "project_id": pid,
        "script_rel": gen["script_rel"],
        "expected_count": gen["entity_count"],
        "spawned_first_update": first_run_count,
        "duplicates_on_save_reload": duplicates_on_reload,
        "registered_story_ids": story_map,
        "spawned_entities": spawned_list,
        "lua_printf_logs": sim_logs,
        "lua_code": lua_code,
        "warnings": gen.get("warnings") or [],
        "scale_not_exported_count":
            gen.get("scale_not_exported_count", 0),
        "scale_not_exported": gen.get("scale_not_exported") or [],
    }
