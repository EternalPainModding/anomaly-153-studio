"""Export completeness: spawn overrides, quest items, LTX overrides.

Audit P0: the .db0/MO2 export contained quests and placed objects
but neither the level spawn overrides (``*_spawns.json`` cache) nor
cloned quest items (LTX/DLTX/strings/mesh), so an exported quest
could reference a section that does not exist in the archive.

Data-format assumptions (from the existing code, no new formats):
- A spawn override file is the *complete* spawn list for a level
  (``save_spawns`` writes the frontend's ``currentSpawns``; the
  parsed base file in ``index/spawns_parsed/`` is what it replaced).
  There is no all.spawn compiler in this repo, so the exportable
  delta (added/changed spawns vs. the base file) is emitted as a Lua
  ``alife_create`` script using the same pattern as the placed-object
  script.  Deletions of vanilla spawns cannot be expressed that way;
  they are reported as explicit warnings, never silently dropped or
  faked.  Without a base file every override spawn is treated as
  added (with a warning), which can duplicate vanilla spawns.
- Cloned quest items already carry rendered ``ltx_block`` /
  ``dltx_block`` / string XML in ``index/custom_quest_items.json``;
  the bundle re-renders from the stored fields when blocks are
  missing and copies the mesh from the VFS mount when present.  A
  missing mesh copy is a warning: ``visual`` points at a vanilla
  mesh the game archives provide.
- LTX-editor saves (Paket U) are project overrides under
  ``projects/<id>/ltx_overrides/configs/<rel>.ltx`` and ship as
  ``gamedata/configs/<rel>.ltx``.  Before Paket U they were written
  only into the VFS mount cache, so an export silently shipped
  without the edit (and a mount refresh moved it to a backup dir).
"""
from __future__ import annotations

import difflib
import json
import logging
import math
import os
import re
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import project_scope  # noqa: E402
from export_db0 import (  # noqa: E402
    _nonempty_xml_string_text,
    append_string_table_xml_lines,
    is_exportable_string_id,
)
from parser_caps import scan_tree_capped  # noqa: E402
from atomic_io import (
    atomic_copy_file,
    atomic_write_bytes,
    backup_path_for,
)  # noqa: E402
from path_security import (  # noqa: E402
    PathTraversalError,
    escape_lua_string,
    safe_join,
    sanitize_component,
)

logger = logging.getLogger(__name__)


def _warn(code: str, message: str) -> Dict[str, Any]:
    return {"severity": "WARN", "code": code, "message_en": message,
            "message_ru": message}


def _error(code: str, message: str) -> Dict[str, Any]:
    return {"severity": "ERROR", "code": code, "message_en": message,
            "message_ru": message}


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
        try:
            out = float(value)
        except (TypeError, ValueError):
            return 0.0
        return round(out, 3) if math.isfinite(out) else 0.0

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
                try:
                    value = float(seq[i]) if len(seq) > i else 0.0
                except (TypeError, ValueError):
                    return 0.0
                return round(value, 3) if math.isfinite(value) else 0.0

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


def collect_quest_items(root: Path, project: str) -> Dict[str, Any]:
    """This project's cloned quest items from the index store."""
    root = Path(root)
    warnings: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    store = root / "index" / "custom_quest_items.json"
    items: List[Dict[str, Any]] = []
    if store.is_file():
        try:
            data = json.loads(store.read_text(encoding="utf-8"))
            raw_items = data.get("items") if isinstance(data, dict) else data
            if not isinstance(raw_items, list):
                raise ValueError("custom quest items store has no items list")
        except Exception as exc:
            errors.append(_error(
                "QUEST_ITEMS_CORRUPT",
                f"Custom quest items store is corrupt "
                f"({type(exc).__name__}: {exc}); export blocked so "
                "quest items are not lost silently"))
            return {"items": [], "warnings": warnings, "errors": errors}
        is_active = project == project_scope.active_project_id()
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            if project_scope.belongs_to(item, project, legacy=is_active):
                items.append(item)
            elif project_scope.entry_project(item) is None and not is_active:
                warnings.append(_warn(
                    "QUEST_ITEM_LEGACY_UNCLAIMED",
                    f"Legacy quest item '{item.get('section_id')}' has "
                    "no project claim and was excluded from the "
                    f"non-active project '{project}' export"))
    return {"items": items, "warnings": warnings, "errors": errors}


# --- LTX-editor overrides (Paket U) -----------------------------------
# Caps mirror parser_caps.MAX_TEXT_BYTES (16 MiB per LTX file); the
# count/total caps keep a hand-filled override tree from turning an
# export into an unbounded copy job.  Exceeding them is an export
# error, never a silent truncation.
LTX_OVERRIDE_MAX_FILE_BYTES = 16 * 1024 * 1024
LTX_OVERRIDE_MAX_FILES = 512
LTX_OVERRIDE_MAX_TOTAL_BYTES = 64 * 1024 * 1024


def ltx_override_dir(root: Path, project: str) -> Path:
    return safe_join(Path(root), "projects", sanitize_component(project),
                     "ltx_overrides", "configs")


def _ltx_project_dir(root: Path, project: str, name: str) -> Path:
    return safe_join(Path(root), "projects",
                     sanitize_component(project), name, "configs")


def ltx_original_dir(root: Path, project: str) -> Path:
    """Pre-edit mount snapshots (Paket V), outside the export tree."""
    return _ltx_project_dir(root, project, "ltx_override_originals")


def ltx_trash_dir(root: Path, project: str) -> Path:
    """Soft-deleted overrides (Paket V): moved, never unlinked."""
    return safe_join(Path(root), "projects",
                     sanitize_component(project), "ltx_overrides_trash")


def _validate_ltx_rel(rel: str) -> str:
    raw = str(rel or "")
    if "\x00" in raw:
        raise ValueError("Invalid LTX path: NUL byte")
    normalized = raw.replace("\\", "/").strip()
    if not normalized:
        raise ValueError("Invalid LTX path: empty")
    if normalized.startswith("/") or normalized.startswith("//") \
            or re.match(r"^[A-Za-z]:", normalized):
        raise ValueError(f"Absolute LTX paths are not allowed: {raw!r}")
    parts = normalized.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError(f"Invalid LTX path: {raw!r}")
    rel = "/".join(parts)
    if not rel.lower().endswith(".ltx"):
        raise ValueError("Only .ltx files can be saved here")
    if not rel[:-4] or rel.lower().endswith("/.ltx") or rel == ".ltx":
        raise ValueError(f"Invalid LTX path: {rel!r}")
    return rel


def save_ltx_override(root: Path, project: str, rel: str,
                      data: bytes,
                      original: Optional[bytes] = None) -> Dict[str, Any]:
    """Persist one LTX-editor save as a project override.

    *original* is the pre-edit mount content, passed by the server
    only when no override existed yet; the first snapshot wins and
    lets a later delete restore the mount cache exactly (Paket V)
    instead of leaving the edit behind as fake "mounted" content.

    Returns {path, export_path, bytes, project, has_original};
    raises ValueError for a bad path/oversize and
    PathTraversalError for escapes."""
    rel = _validate_ltx_rel(rel)
    if len(data) > LTX_OVERRIDE_MAX_FILE_BYTES:
        raise ValueError(
            f"LTX content exceeds {LTX_OVERRIDE_MAX_FILE_BYTES} bytes")
    if original is not None:
        if len(original) > LTX_OVERRIDE_MAX_FILE_BYTES:
            raise ValueError(
                "Original LTX content exceeds "
                f"{LTX_OVERRIDE_MAX_FILE_BYTES} bytes")
        snap = safe_join(ltx_original_dir(root, project), rel)
        if not snap.exists():
            snap.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(snap, original)
    target = safe_join(ltx_override_dir(root, project), rel)
    target.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(target, data, backup=True)
    return {"path": rel, "export_path": f"gamedata/configs/{rel}",
            "bytes": len(data), "project": project,
            "has_original": load_ltx_original(root, project, rel)
            is not None}


def load_ltx_original(root: Path, project: str,
                      rel: str) -> Optional[bytes]:
    """Pre-edit snapshot bytes for *rel*, or None if none stored."""
    try:
        rel = _validate_ltx_rel(rel)
        target = _ltx_file_path(ltx_original_dir(root, project), rel)
    except (ValueError, PathTraversalError, LtxOverrideNotFound):
        return None
    if target.is_file():
        return target.read_bytes()
    return None


def load_ltx_override(root: Path, project: str,
                      rel: str) -> Optional[bytes]:
    """Project override bytes for *rel*, or None if none saved."""
    try:
        rel = _validate_ltx_rel(rel)
        target = _ltx_file_path(ltx_override_dir(root, project), rel)
    except (ValueError, PathTraversalError, LtxOverrideNotFound):
        return None
    if target.is_file():
        return target.read_bytes()
    return None


def collect_ltx_overrides(root: Path, project: str) -> Dict[str, Any]:
    """List this project's LTX overrides (sorted, capped, honest)."""
    warnings: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    files: List[Dict[str, Any]] = []
    base = ltx_override_dir(root, project)
    if base.is_dir():
        total = 0
        for fp in sorted(base.rglob("*.ltx")):
            rel = fp.relative_to(base).as_posix()
            if fp.is_symlink() or not fp.is_file():
                errors.append(_error(
                    "LTX_OVERRIDE_NOT_REGULAR",
                    f"LTX override '{rel}' is not a regular file; "
                    "export blocked instead of following it"))
                continue
            size = fp.stat().st_size
            if size > LTX_OVERRIDE_MAX_FILE_BYTES:
                errors.append(_error(
                    "LTX_OVERRIDE_TOO_LARGE",
                    f"LTX override '{rel}' is {size} bytes "
                    f"(cap {LTX_OVERRIDE_MAX_FILE_BYTES}); "
                    "export blocked"))
                continue
            total += size
            files.append({"path": rel,
                          "export_path": f"gamedata/configs/{rel}",
                          "bytes": size, "_src": fp,
                          "has_original": load_ltx_original(
                              root, project, rel) is not None})
        if len(files) > LTX_OVERRIDE_MAX_FILES:
            errors.append(_error(
                "LTX_OVERRIDE_TOO_MANY",
                f"{len(files)} LTX overrides exceed the cap of "
                f"{LTX_OVERRIDE_MAX_FILES}; export blocked"))
        if total > LTX_OVERRIDE_MAX_TOTAL_BYTES:
            errors.append(_error(
                "LTX_OVERRIDE_TOTAL_TOO_LARGE",
                f"LTX overrides total {total} bytes (cap "
                f"{LTX_OVERRIDE_MAX_TOTAL_BYTES}); export blocked"))
    return {"files": files, "warnings": warnings, "errors": errors}


# Diff view (Paket W): unified diff of a project override against
# its pre-edit snapshot.  The output is capped so a hand-filled
# 16 MiB override cannot turn the LTX tab into an unbounded render
# job; counts stay exact for every diff we do compute, and the
# cases we refuse (no snapshot, binary content, absurd line counts)
# say so instead of faking a diff against the mount cache -- the
# cache may already contain the edit, so diffing against it would
# lie about what changed.
LTX_DIFF_MAX_LINES = 2000
LTX_DIFF_MAX_INPUT_LINES = 50000


def ltx_override_diff(root: Path, project: str,
                      rel: str) -> Dict[str, Any]:
    """Unified diff: pre-edit snapshot (original) vs. override.

    Raises ValueError for a bad path and LtxOverrideNotFound when
    no override exists.  A legacy override without a snapshot
    returns ``diff_available: False`` with the reason -- never a
    diff against the mount cache.  Text is decoded as cp1251 with
    replacement, exactly like the editor load path."""
    rel = _validate_ltx_rel(rel)
    override = load_ltx_override(root, project, rel)
    if override is None:
        raise LtxOverrideNotFound(f"No LTX override saved for {rel}")
    result: Dict[str, Any] = {
        "path": rel,
        "export_path": f"gamedata/configs/{rel}",
        "project": project,
        "override_bytes": len(override),
        "has_original": False,
        "diff_available": False,
        "identical": False,
        "added_lines": None,
        "removed_lines": None,
        "diff": "",
        "diff_truncated": False,
        "reason": "",
    }
    original = load_ltx_original(root, project, rel)
    if original is None:
        result["reason"] = (
            "No pre-edit snapshot exists for this legacy override "
            "(saved before snapshots were taken), so there is no "
            "honest original to diff against. The mount cache is "
            "not used as a substitute: it may already contain "
            "this edit.")
        return result
    result["has_original"] = True
    result["original_bytes"] = len(original)
    result["identical"] = original == override
    if b"\x00" in original or b"\x00" in override:
        result["reason"] = (
            "Original or override contains NUL bytes (not plain "
            "LTX text); no text diff is shown.")
        return result
    orig_lines = original.decode("cp1251", "replace").splitlines()
    over_lines = override.decode("cp1251", "replace").splitlines()
    result["original_lines"] = len(orig_lines)
    result["override_lines"] = len(over_lines)
    if max(len(orig_lines), len(over_lines)) > LTX_DIFF_MAX_INPUT_LINES:
        result["reason"] = (
            f"File has more than {LTX_DIFF_MAX_INPUT_LINES} lines; "
            "diff refused instead of risking a pathological "
            "comparison. Byte counts and identity above are exact.")
        return result
    added = removed = 0
    shown: List[str] = []
    truncated = False
    for line in difflib.unified_diff(
            orig_lines, over_lines,
            fromfile=f"original (pre-edit snapshot) configs/{rel}",
            tofile=f"project override configs/{rel}",
            lineterm="", n=3):
        if line.startswith("+") and not line.startswith("+++"):
            added += 1
        elif line.startswith("-") and not line.startswith("---"):
            removed += 1
        if len(shown) < LTX_DIFF_MAX_LINES:
            shown.append(line)
        else:
            truncated = True
    result.update({
        "diff_available": True,
        "added_lines": added,
        "removed_lines": removed,
        "diff": "\n".join(shown),
        "diff_truncated": truncated,
    })
    if truncated:
        result["reason"] = (
            f"Diff display truncated to the first "
            f"{LTX_DIFF_MAX_LINES} lines; the added/removed counts "
            "cover the whole file.")
    return result


def _ltx_tree_stats(base: Path, cap: int = 10000) -> Dict[str, Any]:
    """File/byte totals under *base* without following symlinks.

    Paket W: trash and originals grow without rotation by design
    (nothing is auto-deleted); making the growth visible is the
    honest half of that decision.  The scan is capped and says so
    instead of walking an unbounded hand-filled tree."""
    files = total = 0
    truncated = False
    if base.is_dir() and not base.is_symlink():
        for dirpath, dirnames, filenames in os.walk(
                base, followlinks=False):
            dirnames[:] = [d for d in dirnames
                           if not (Path(dirpath) / d).is_symlink()]
            for name in filenames:
                fp = Path(dirpath) / name
                if fp.is_symlink() or not fp.is_file():
                    continue
                if files >= cap:
                    truncated = True
                    break
                files += 1
                total += fp.stat().st_size
            if truncated:
                break
    return {"files": files, "bytes": total, "truncated": truncated}


def ltx_override_storage(root: Path, project: str) -> Dict[str, Any]:
    """Sizes of the override side trees (trash + originals)."""
    return {
        "trash": _ltx_tree_stats(ltx_trash_dir(root, project)),
        "originals": _ltx_tree_stats(
            ltx_original_dir(root, project).parent),
    }


_LTX_TRASH_TOKEN_RE = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{8}$")


class LtxOverrideNotFound(FileNotFoundError):
    """Delete/restore target does not exist (honest 404, no fake ok)."""


class LtxOverrideConflict(FileExistsError):
    """Restore would overwrite a newer override (honest 409)."""


def delete_ltx_override(root: Path, project: str,
                        rel: str) -> Dict[str, Any]:
    """Soft-delete one override: move it (and its .bak) to the
    project trash ``ltx_overrides_trash/<token>/configs/<rel>``.

    Nothing is unlinked; the returned token is the Undo handle for
    :func:`restore_ltx_override`.  Symlinks are refused instead of
    followed.  Raises LtxOverrideNotFound if there is no override."""
    rel = _validate_ltx_rel(rel)
    src = _ltx_file_path(ltx_override_dir(root, project), rel)
    if not src.is_file():
        raise LtxOverrideNotFound(f"No LTX override saved for {rel}")
    size = src.stat().st_size
    token = (datetime.now().strftime("%Y%m%d-%H%M%S")
             + "-" + uuid.uuid4().hex[:8])
    dest = safe_join(ltx_trash_dir(root, project), token, "configs", rel)
    dest.parent.mkdir(parents=True, exist_ok=True)
    os.replace(src, dest)
    bak = backup_path_for(src)
    if bak.is_file() and not bak.is_symlink():
        os.replace(bak, backup_path_for(dest))
    return {"path": rel, "export_path": f"gamedata/configs/{rel}",
            "bytes": size, "project": project, "trash_token": token,
            "has_original": load_ltx_original(root, project, rel)
            is not None}


def restore_ltx_override(root: Path, project: str, rel: str,
                         trash_token: str) -> Dict[str, Any]:
    """Undo a soft-delete: move the trashed override back.

    Refuses (LtxOverrideConflict) when a newer override for the same
    path was saved meanwhile -- Undo must never silently clobber it.
    Raises ValueError for a malformed token and
    LtxOverrideNotFound when the trash entry is gone."""
    rel = _validate_ltx_rel(rel)
    token = str(trash_token or "")
    if not _LTX_TRASH_TOKEN_RE.match(token):
        raise ValueError(f"Invalid trash token: {token!r}")
    src = _ltx_file_path(
        safe_join(ltx_trash_dir(root, project), token, "configs"), rel)
    if not src.is_file():
        raise LtxOverrideNotFound(
            f"No trashed LTX override for {rel} (token {token})")
    dest = _ltx_file_path(ltx_override_dir(root, project), rel)
    if dest.exists() or dest.is_symlink():
        raise LtxOverrideConflict(
            f"A newer LTX override for {rel} already exists; "
            "restore refused instead of overwriting it")
    dest.parent.mkdir(parents=True, exist_ok=True)
    os.replace(src, dest)
    bak = backup_path_for(src)
    if bak.is_file() and not bak.is_symlink() \
            and not backup_path_for(dest).exists():
        os.replace(bak, backup_path_for(dest))
    return {"path": rel, "export_path": f"gamedata/configs/{rel}",
            "bytes": dest.stat().st_size, "project": project,
            "trash_token": token}



def _ltx_file_path(base: Path, rel: str) -> Path:
    """*rel* under *base* without resolving a final symlink.

    ``safe_join`` resolves symlinks that stay inside the base, so a
    hand-planted ``link.ltx -> x.ltx`` would make delete/restore act
    on ``x.ltx``.  Refuse any symlink component below the base."""
    resolved_base = Path(base).resolve()
    raw = str(rel or "")
    if "\x00" in raw:
        raise PathTraversalError("LTX path contains a NUL byte")
    normalized = raw.replace("\\", "/")
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        raise PathTraversalError(
            f"Absolute LTX path not allowed: {raw!r}")
    parts = normalized.split("/")
    if not parts or any(part in ("", ".", "..") for part in parts):
        raise PathTraversalError(
            f"Unsafe or empty LTX path segment in {raw!r}")
    candidate = resolved_base
    for part in parts:
        # Reject traversal segments explicitly (defense in depth even
        # if a caller skipped _validate_ltx_rel).
        if part in ("", ".", ".."):
            raise PathTraversalError(f"Path escapes {resolved_base}: {rel}")
        candidate = candidate / part
        if candidate.is_symlink():
            raise LtxOverrideNotFound(
                f"LTX path '{rel}' contains a symlink; refused")
    # Resolve any symlink ancestors too and require the result to stay
    # inside the base.  candidate itself was checked for a symlink above.
    resolved_candidate = candidate.resolve()
    if (resolved_candidate != resolved_base
            and resolved_base not in resolved_candidate.parents):
        raise PathTraversalError(f"Path escapes {resolved_base}: {rel}")
    return candidate

def bundle_into_gamedata(root: Path, project: str,
                         gd_dir: Path) -> Dict[str, Any]:
    """Write spawn-override script + quest items into *gd_dir*.

    Returns a report with counts, warnings, errors and the list of
    written gamedata-relative files.  Errors mean the export gate
    must block (unless force)."""
    root, gd_dir = Path(root), Path(gd_dir)
    warnings: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    written: List[str] = []

    spawns = collect_spawn_overrides(root, project)
    warnings.extend(spawns["warnings"])
    errors.extend(spawns["errors"])
    spawn_count = sum(
        len(d["added"]) + len(d["changed"])
        for d in spawns["levels"].values())
    if spawn_count:
        slug = re.sub(r"[^a-z0-9_]", "_", project.lower()).strip("_") or "default"
        rel = f"scripts/mod_studio_spawn_overrides_{slug}.script"
        target = safe_join(gd_dir, rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_bytes(
            target,
            render_spawn_override_lua(spawns["levels"], project).encode(
                "cp1251", errors="replace"))
        written.append(rel)

    quest_items = collect_quest_items(root, project)
    warnings.extend(quest_items["warnings"])
    errors.extend(quest_items["errors"])
    items = quest_items["items"]
    missing_meshes: List[str] = []
    if items:
        import quest_item_cloner_service as cloner
        ltx_blocks, dltx_blocks = [], []
        strings: Dict[str, Dict[str, str]] = {"eng": {}, "rus": {}}
        for item in items:
            try:
                ltx_blocks.append(item.get("ltx_block")
                                  or cloner._render_item_ltx_block(item))
                dltx_blocks.append(item.get("dltx_block")
                                   or cloner._render_item_dltx_block(item))
            except Exception as exc:
                errors.append(_error(
                    "QUEST_ITEM_RENDER_FAILED",
                    f"Quest item '{item.get('section_id')}' could not "
                    f"be rendered ({type(exc).__name__}: {exc})"))
                continue
            for lang, name_key, descr_key in (
                    ("eng", "name_en", "descr_en"),
                    ("rus", "name_ru", "descr_ru")):
                # String ids must be non-blank: an id that is only
                # whitespace would emit a crash-inducing <text> node
                # (the writer's id fallback would reuse the blank id).
                inv_name_id = str(item.get("inv_name") or "").strip()
                if is_exportable_string_id(inv_name_id):
                    strings[lang][inv_name_id] = str(
                        item.get(name_key) or item.get("name_en")
                        or item.get("section_id") or "")
                description_id = str(item.get("description") or "").strip()
                if is_exportable_string_id(description_id):
                    strings[lang][description_id] = str(
                        item.get(descr_key) or item.get("descr_en") or "")
            mesh_rel = str(item.get("mesh_rel_posix")
                           or item.get("visual") or "").replace("\\", "/").lstrip("/")
            if mesh_rel:
                try:
                    src = safe_join(root / ".studio_cache" / "vfs_mount"
                                    / "meshes", mesh_rel)
                    dst = safe_join(gd_dir / "meshes", mesh_rel)
                except PathTraversalError:
                    warnings.append(_warn(
                        "QUEST_ITEM_MESH_TRAVERSAL",
                        f"Quest item '{item.get('section_id')}' mesh "
                        f"path {mesh_rel!r} escapes the meshes dir; skipped"))
                    continue
                if src.is_file():
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    atomic_copy_file(src, dst)
                    written.append(f"meshes/{mesh_rel}")
                else:
                    missing_meshes.append(mesh_rel)
        if missing_meshes:
            warnings.append(_warn(
                "QUEST_ITEM_MESH_NOT_BUNDLED",
                "Quest item mesh(es) not copied (not materialized in "
                "the VFS mount; the vanilla visual from the game "
                "archives is used): " + ", ".join(sorted(set(missing_meshes)))))
        header = ("; Anomaly Studio custom quest items "
                  f"(project: {project})\n\n")
        for rel, blocks in (
                ("configs/items/items/items_studio_custom.ltx", ltx_blocks),
                ("configs/mod_system_studio_quest_items.ltx", dltx_blocks)):
            if blocks:
                target = safe_join(gd_dir, rel)
                target.parent.mkdir(parents=True, exist_ok=True)
                atomic_write_bytes(
                    target,
                    (header + "\n\n".join(blocks) + "\n").encode(
                        "cp1251", errors="replace"))
                written.append(rel)
        for lang in ("eng", "rus"):
            if strings[lang]:
                xml_lines = ['<?xml version="1.0" encoding="windows-1251" ?>',
                             "<string_table>"]
                for sid, text in sorted(strings[lang].items()):
                    # Never emit an empty <text> (X-Ray 1.5.3 crash):
                    # fall back to the string id when the localized text is blank.
                    safe_text = _nonempty_xml_string_text(text, sid)
                    append_string_table_xml_lines(xml_lines, sid, safe_text)
                xml_lines.append("</string_table>")
                rel = f"configs/text/{lang}/st_studio_quest_items.xml"
                target = safe_join(gd_dir, rel)
                target.parent.mkdir(parents=True, exist_ok=True)
                atomic_write_bytes(
                    target,
                    "\n".join(xml_lines).encode("cp1251", errors="replace"))
                written.append(rel)
    # LTX-editor overrides (Paket U): the user's explicit edit of a
    # config file ships at its real gamedata path in both export
    # routes (.db0 and MO2 zip share this bundle).  If a generated
    # file already sits at that path with different content, the
    # explicit edit wins and the overwrite is a loud warning --
    # never silent either way.
    ltx = collect_ltx_overrides(root, project)
    warnings.extend(ltx["warnings"])
    errors.extend(ltx["errors"])
    ltx_files: List[str] = []
    if not ltx["errors"]:
        for entry in ltx["files"]:
            rel = f"configs/{entry['path']}"
            target = safe_join(gd_dir, rel)
            data = entry["_src"].read_bytes()
            if target.is_file() and target.read_bytes() != data:
                warnings.append(_warn(
                    "LTX_OVERRIDE_OVERWRITES_GENERATED",
                    f"LTX override '{entry['path']}' overwrites a "
                    f"different generated/existing '{rel}' in the "
                    "export; your LTX-editor version ships. Rename "
                    "or remove the override if that is not intended"))
            target.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(target, data)
            written.append(rel)
            ltx_files.append(rel)

    return {
        "ltx_override_count": len(ltx_files),
        "ltx_override_files": ltx_files,
        "spawn_override_levels": {
            lvl: {"added": len(d["added"]), "changed": len(d["changed"]),
                  "deleted": len(d["deleted"]), "total": d["total"]}
            for lvl, d in spawns["levels"].items()},
        "spawn_override_count": spawn_count,
        "quest_item_count": len(items),
        "quest_item_sections": [str(i.get("section_id")) for i in items],
        "missing_meshes": sorted(set(missing_meshes)),
        "written_files": written,
        "warnings": warnings,
        "errors": errors,
    }


# Typechecker checks whose errors are reference-integrity problems
# (broken string/mesh/dialog/callback/GVID references) and therefore
# block the export.  Pickup-callback and ALAO style checks are
# advisory: the generated spawn scripts legitimately have no
# actor_on_item_take handler.
_BLOCKING_TYPECHECKS = {
    "gvid_check", "dialog_xml_include_check", "lua_callback_check",
    "string_table_check", "ogf_visual_check",
}


def reference_validation(gd_dir: Path, level: str = "l01_escape",
                         vfs: Any = None) -> Dict[str, Any]:
    """Typechecker reference-integrity gate over a staged gamedata.

    OGF visuals that exist in the packed .db0 VFS are downgraded to
    warnings (the game provides the mesh; only the bundle copy is
    missing).  Returns {errors, warnings, typechecker}."""
    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    staged_files, staged_truncated, staged_reason = scan_tree_capped(
        Path(gd_dir))
    if staged_truncated:
        return {"errors": [_error(
                    "TYPECHECK_SCAN_LIMIT_EXCEEDED",
                    (staged_reason or "staged gamedata scan exceeded")
                    + "; export blocked instead of validating an "
                    "incomplete tree")],
                "warnings": warnings, "typechecker": None}
    if not staged_files:
        # Nothing staged: the export itself already warns about the
        # empty content; reference checks have nothing to verify.
        return {"errors": [], "warnings": [_warn(
                    "TYPECHECK_SKIPPED_EMPTY",
                    "Reference checks skipped: staged gamedata is empty")],
                "typechecker": None}
    try:
        import xray_typechecker_service as typechecker
        # Performance: the gate only needs the reference-integrity
        # checks.  The advisory pickup/ALAO checks (the expensive
        # Lua stripping over every script) stay available through
        # the full typechecker endpoint; gate outcome is unchanged.
        checks = [
            typechecker.gvid_check(gd_dir, level_name=level),
            typechecker.dialog_xml_include_check(gd_dir, level_name=level),
            typechecker.lua_callback_check(gd_dir, level_name=level),
            typechecker.string_table_check(gd_dir, level_name=level),
            typechecker.ogf_visual_check(gd_dir, level_name=level),
        ]
        result = {
            "ok": all(c.get("ok") for c in checks),
            "checks": checks,
            "summary": {
                "total_checks": len(checks),
                "passed_checks": sum(1 for c in checks if c.get("ok")),
                "failed_checks": sum(1 for c in checks if not c.get("ok")),
                "error_count": sum(len(c.get("errors", [])) for c in checks),
                "warning_count": sum(len(c.get("warnings", [])) for c in checks),
            },
        }
    except Exception as exc:
        logger.warning("Typechecker failed during export gate",
                       exc_info=True)
        return {"errors": [_error(
                    "TYPECHECKER_FAILED",
                    f"Typechecker could not run ({type(exc).__name__}: "
                    f"{exc}); export blocked instead of faking ok")],
                "warnings": warnings, "typechecker": None}
    for check in result.get("checks", []):
        for message in check.get("errors", []):
            if check.get("id") == "ogf_visual_check":
                m = re.search(
                    r"OGF[- ]mesh '([^']+)'",
                    str(message),
                    re.IGNORECASE,
                )
                # Curated quest-item templates use verified vanilla
                # visuals: the game archives provide the mesh even
                # when no installation is indexed here.
                vanilla_visuals = set()
                try:
                    import quest_item_cloner_service as _cloner
                    vanilla_visuals = {
                        t["mesh_rel_posix"]
                        for t in _cloner.VANILLA_QUEST_ITEM_TEMPLATES}
                except Exception:
                    # Paket AQ: was silent -- vanilla-template
                    # visuals then blocked the export as missing
                    # with no hint the template list failed.
                    logger.warning(
                        "Quest-item template list unavailable in "
                        "export gate", exc_info=True)
                if m and m.group(1) in vanilla_visuals:
                    warnings.append(_warn(
                        "OGF_VISUAL_VANILLA_TEMPLATE",
                        f"{message} (verified vanilla template visual; "
                        "the game archives provide the mesh)"))
                    continue
                if m and vfs is not None and vfs.exists(f"meshes/{m.group(1)}"):
                    warnings.append(_warn(
                        "OGF_VISUAL_IN_VFS_ONLY",
                        f"{message} (mesh exists in the packed .db0 "
                        "archives, so the game can load it)"))
                    continue
            if check.get("id") in _BLOCKING_TYPECHECKS:
                errors.append(_error(
                    f"TYPECHECK_{str(check.get('id')).upper()}",
                    str(message)))
            else:
                warnings.append(_warn(
                    f"TYPECHECK_{str(check.get('id')).upper()}",
                    str(message)))
        for message in check.get("warnings", []):
            warnings.append(_warn(
                f"TYPECHECK_{str(check.get('id')).upper()}", str(message)))
    return {"errors": errors, "warnings": warnings,
            "typechecker": {
                "ok": result.get("ok"),
                "summary": result.get("summary"),
                "checks": [{"id": c.get("id"), "ok": c.get("ok"),
                            "error_count": len(c.get("errors", [])),
                            "warning_count": len(c.get("warnings", []))}
                           for c in result.get("checks", [])],
            }}
