#!/usr/bin/env python3
"""Lua 3D spawn-script generation for a project.

Reads the autosave/placed objects and writes the Anomaly 1.5.3
``mod_studio_spawns_<slug>.script`` (or returns the generated source for
a preview).  Scale handling is deliberately honest: the engine spawn
record carries position/angle only, so non-default editor scales are
reported instead of silently dropped.
"""
from __future__ import annotations

import copy
import json
import logging
import math
import re
from pathlib import Path
from typing import Any, Dict, List

import autosave_service as autosave
import settings_service
from atomic_io import atomic_write_bytes
from path_security import escape_lua_string
from text_encoding import cp1251_bytes

from project_manifest import _project_dir_at, sanitize_project_id

logger = logging.getLogger(__name__)


def generate_lua_script_impl(
    project_id: Any = None,
    write_to_disk: bool = True,
    *,
    projects_dir: Path,
    load_manifest,
) -> Dict[str, Any]:
    """Build the spawn script for *project_id* (or the active project)."""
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
    pdir = _project_dir_at(pid, write_to_disk, projects_dir)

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
        except (TypeError, ValueError, OverflowError):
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
            except (TypeError, ValueError, OverflowError):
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
    lua_bytes = cp1251_bytes(lua_code, context="Lua spawn script")
    if write_to_disk: atomic_write_bytes(script_path, lua_bytes)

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