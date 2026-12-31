"""Level spawn-override export: collect per-level diffs and emit Lua.

A spawn override file is the *complete* spawn list for a level (the
frontend's ``currentSpawns``; the parsed base file in
``index/spawns_parsed/`` is what it replaced).  There is no all.spawn
compiler in this repo, so the exportable delta (added/changed spawns
vs. the base file) is emitted as a Lua ``alife_create`` script using
the same pattern as the placed-object script.  Deletions of vanilla
spawns cannot be expressed that way; they are reported as explicit
warnings, never silently dropped or faked.  Without a base file every
override spawn is treated as added (with a warning), which can
duplicate vanilla spawns.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import project_scope
from export_diagnostics import _error, _warn, logger
from path_security import escape_lua_string, safe_join, sanitize_component
from spawn_numbers import finite_number, reject_invalid_number


def _level_from_file_key(file_key: str) -> str:
    """``anomaly153_l01_escape`` -> ``l01_escape``; plain keys pass."""
    m = re.search(r"([a-z]\d{2}u?_[a-z0-9_]+)$", file_key)
    return m.group(1) if m else file_key


def _spawn_identity(spawn: Dict[str, Any]) -> Tuple[str, str]:
    name = str(spawn.get("entity_name") or spawn.get("name") or "")
    section = str(spawn.get("section_name") or spawn.get("section") or "")
    return (name, section)


def _spawn_signature(spawn: Dict[str, Any]) -> Tuple[Any, ...]:
    def num(value: Any) -> float:
        return finite_number(value)

    pos = spawn.get("position") if isinstance(spawn.get("position"), (list, tuple)) else []
    rot = spawn.get("rotation") or spawn.get("angle")
    rot = rot if isinstance(rot, (list, tuple)) else []
    return (
        tuple(num(pos[i]) if len(pos) > i else 0.0 for i in range(3)),
        tuple(num(rot[i]) if len(rot) > i else 0.0 for i in range(3)),
        int(num(spawn.get("level_vertex_id", spawn.get("node_id", 0)))),
        int(num(spawn.get("game_vertex_id", spawn.get("graph_id", 0)))),
        str(spawn.get("visual") or ""),
        str(spawn.get("story_id") or ""),
    )


def collect_spawn_overrides(root: Path, project: str) -> Dict[str, Any]:
    """Read this project's spawn overrides and diff them vs. base.

    Returns {levels: {level: {added, changed, deleted, total}},
    warnings, errors}.  Corrupt override files are errors (the
    export must not silently ship without them)."""
    root = Path(root)
    warnings: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    sources: Dict[str, Path] = {}
    project_dir = safe_join(root, "projects", sanitize_component(project),
                            "spawns")
    if project_dir.is_dir():
        for fp in sorted(project_dir.glob("*_spawns.json")):
            sources[fp.name[:-len("_spawns.json")]] = fp
    # Legacy global cache: only files claimed by this project, or
    # unclaimed ones when exporting the active project (migration
    # assumption, warned about).
    legacy_dir = root / ".studio_cache" / "spawns_parsed"
    is_active = project == project_scope.active_project_id()
    if legacy_dir.is_dir():
        for fp in sorted(legacy_dir.glob("*_spawns.json")):
            key = fp.name[:-len("_spawns.json")]
            if key in sources:
                continue
            claim = None
            meta = legacy_dir / f"{key}_spawns.meta.json"
            # Paket AS: a corrupt claim file is not "unclaimed".
            # Treating it as unclaimed shipped the override into
            # the active project's export even if it belonged to
            # another project.  Only a genuinely missing meta (or
            # one without a project claim) keeps the legacy
            # migration assumption; corrupt meta excludes + warns.
            meta_corrupt = None
            if meta.is_file():
                try:
                    meta_data = json.loads(
                        meta.read_text(encoding="utf-8"))
                    if isinstance(meta_data, dict):
                        claim = meta_data.get("project")
                    else:
                        meta_corrupt = "meta is not a JSON object"
                except Exception as exc:
                    meta_corrupt = f"{type(exc).__name__}: {exc}"
            if meta_corrupt is not None:
                warnings.append(_warn(
                    "SPAWN_OVERRIDE_LEGACY_META_CORRUPT",
                    f"Legacy spawn override '{fp.name}' claim file "
                    f"'{meta.name}' is corrupt ({meta_corrupt}); "
                    f"excluded from project '{project}' export "
                    "because its owner is unknown"))
                continue
            if claim == project:
                sources[key] = fp
            elif claim is None and is_active:
                sources[key] = fp
                warnings.append(_warn(
                    "SPAWN_OVERRIDE_LEGACY_UNCLAIMED",
                    f"Legacy spawn override '{fp.name}' has no project "
                    f"claim; included in active project '{project}' export"))
    levels: Dict[str, Any] = {}
    for key, fp in sorted(sources.items()):
        level = _level_from_file_key(key)
        try:
            overrides = json.loads(fp.read_text(encoding="utf-8"))
            if not isinstance(overrides, list):
                raise ValueError("spawn override is not a list")
        except Exception as exc:
            errors.append(_error(
                "SPAWN_OVERRIDE_CORRUPT",
                f"Spawn override {fp.name} is corrupt "
                f"({type(exc).__name__}: {exc}); export blocked so "
                "spawns are not lost silently"))
            continue
        if reject_invalid_number(errors, fp.name, overrides):
            continue
        overrides = [s for s in overrides if isinstance(s, dict)]
        base_file = root / "index" / "spawns_parsed" / f"{key}_spawns.json"
        base: Optional[List[Dict[str, Any]]] = None
        if base_file.is_file() and base_file.resolve() != fp.resolve():
            try:
                loaded_base = json.loads(base_file.read_text(encoding="utf-8"))
                if isinstance(loaded_base, list):
                    base = [s for s in loaded_base if isinstance(s, dict)]
            except Exception:
                logger.warning("Base spawns %s unreadable", base_file,
                               exc_info=True)
        if base is not None and reject_invalid_number(
                errors, f"parsed base spawns for level '{level}'", base):
            continue
        if base is None:
            warnings.append(_warn(
                "SPAWN_OVERRIDE_NO_BASE",
                f"No parsed base spawns for level '{level}'; all "
                f"{len(overrides)} override spawn(s) are exported as "
                "added (vanilla duplicates possible)"))
            levels[level] = {"added": overrides, "changed": [],
                             "deleted": [], "total": len(overrides)}
            continue
        base_by_id = {_spawn_identity(s): s for s in base}
        override_ids = {_spawn_identity(s) for s in overrides}
        added, changed = [], []
        for spawn in overrides:
            ident = _spawn_identity(spawn)
            if ident not in base_by_id:
                added.append(spawn)
            elif _spawn_signature(spawn) != _spawn_signature(base_by_id[ident]):
                changed.append(spawn)
        deleted = [s for s in base if _spawn_identity(s) not in override_ids]
        if deleted:
            warnings.append(_warn(
                "SPAWN_DELETIONS_NOT_EXPORTABLE",
                f"{len(deleted)} vanilla spawn(s) deleted on level "
                f"'{level}' cannot be removed by a Lua spawn script "
                "(no all.spawn compiler); they will still exist "
                "in-game: " + ", ".join(
                    str(s.get('entity_name') or s.get('name') or '?')
                    for s in deleted[:10])))
        if changed:
            warnings.append(_warn(
                "SPAWN_CHANGES_AS_NEW_SPAWNS",
                f"{len(changed)} changed spawn(s) on level '{level}' "
                "are exported as additional spawns at the new "
                "position; the vanilla originals remain (no "
                "all.spawn compiler)"))
        levels[level] = {"added": added, "changed": changed,
                         "deleted": deleted, "total": len(overrides)}
    return {"levels": levels, "warnings": warnings, "errors": errors}


def render_spawn_override_lua(levels: Dict[str, Any], project: str) -> str:
    """Lua alife_create script for added/changed override spawns."""
    slug = re.sub(r"[^a-z0-9_]", "_", project.lower()).strip("_") or "default"
    lines = [
        "-- Anomaly Studio: level spawn overrides (added/changed vs. base)",
        f"-- Project: {project}",
        f"local STORAGE_KEY = 'studio_spawn_overrides_{slug}_v1'",
        "local SPAWN_TABLE = {",
    ]
    idx = 0
    for level in sorted(levels):
        data = levels[level]
        for spawn in list(data.get("added", [])) + list(data.get("changed", [])):
            idx += 1
            name, section = _spawn_identity(spawn)
            pos = spawn.get("position") if isinstance(
                spawn.get("position"), (list, tuple)) else [0, 0, 0]
            rot = spawn.get("rotation") or spawn.get("angle") or [0, 0, 0]
            if not isinstance(rot, (list, tuple)):
                rot = [0, 0, 0]

            def num(seq: Any, i: int) -> float:
                if len(seq) <= i:
                    return 0.0
                return finite_number(seq[i])

            yaw = num(rot, 1)
            # Frontend stores rotation in radians (normalizeSpawnObject
            # passes engine angles through); values beyond 2*pi are
            # treated as degrees defensively.
            yaw_rad = math.radians(yaw) if abs(yaw) > 2 * math.pi else yaw
            lines.append(
                '    [%d] = { id = "%s", section = "%s", level = "%s", '
                "x = %s, y = %s, z = %s, lvid = %d, gvid = %d, "
                'yaw_rad = %s, story_id = "%s" },' % (
                    idx,
                    escape_lua_string(f"{level}:{name or idx}"),
                    escape_lua_string(section or "stalker"),
                    escape_lua_string(level),
                    num(pos, 0), num(pos, 1), num(pos, 2),
                    int(num([spawn.get("level_vertex_id",
                                       spawn.get("node_id", 0))], 0)),
                    int(num([spawn.get("game_vertex_id",
                                       spawn.get("graph_id", 0))], 0)),
                    round(yaw_rad, 4),
                    escape_lua_string(str(spawn.get("story_id") or "")),
                ))
    lines.extend([
        "}",
        "function spawn_override_entities(force_respawn)",
        "    if not alife then return 0 end",
        "    local m_data = alife_storage_manager and alife_storage_manager.get_state and alife_storage_manager.get_state() or nil",
        "    if m_data then m_data[STORAGE_KEY] = m_data[STORAGE_KEY] or {} end",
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
        "    return spawned_now",
        "end",
        "function on_game_start()",
        "    RegisterScriptCallback('actor_on_first_update', function()",
        "        spawn_override_entities(false)",
        "    end)",
        "end",
        "",
    ])
    return "\r\n".join(lines)
