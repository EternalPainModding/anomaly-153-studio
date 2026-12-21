#!/usr/bin/env python3
"""Spawn data service: locate, parse and serve all.spawn/level.spawn.

Read-only bridge between :mod:`spawn_parser` (pure byte parsing) and
the studio API.  Files are resolved the way the game resolves them:
a loose ``gamedata/`` file wins over the packed ``.db0`` entry.

* ``spawns/all.spawn`` and ``levels/<level>/level.spawn`` are looked
  up loose under ``<anomaly_path>/gamedata/`` first, then in the
  db0 VFS.  Nothing is materialized into the mount cache and no
  original file is ever written.
* Parsed results are cached in memory keyed by (path, mtime_ns,
  size) for loose files and (archive, offset, size, crc) for packed
  entries, so repeat requests do not re-parse a 120 MB all.spawn.
  The cache is small and bounded; a changed file re-parses.
* Every failure is an honest ``{"ok": False, "code": ..., "error":
  ...}`` dict (the server maps codes to HTTP statuses).  A missing
  all.spawn is ``ALL_SPAWN_NOT_FOUND``, a corrupt one is the parser's
  code with byte offset -- never an empty fake-success list.
"""
from __future__ import annotations

import collections
import logging
import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import db0_vfs
import spawn_parser
from path_security import PathTraversalError, is_within, safe_join

logger = logging.getLogger(__name__)

_CACHE: Dict[Tuple[Any, ...], Any] = {}
_CACHE_LOCK = threading.RLock()
_CACHE_MAX_ENTRIES = 24
_REGISTRY_CACHE: Dict[str, Any] = {}
# Serializes cold parses: without it, N parallel validate_graph
# requests each parsed the ~115 MB all.spawn at once (Paket H
# registry enrichment made validate_graph a parse trigger) and
# timed out under GIL contention.  RLock: level_spawns calls
# _parsed twice sequentially, never nested, but stay safe.
_PARSE_LOCK = threading.RLock()

_LEVEL_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]*$")


def _cache_get(key: Tuple[Any, ...]) -> Optional[Any]:
    with _CACHE_LOCK:
        return _CACHE.get(key)


def _cache_put(key: Tuple[Any, ...], value: Any) -> None:
    # Do not retain huge raw byte strings (all.spawn is ~120 MB)
    # next to their parsed form; re-reading on a cold parse is
    # cheaper than the RAM.  Parsed results are cached as before.
    if isinstance(value, (bytes, bytearray)) and len(value) > 16 * 1024 * 1024:
        return
    with _CACHE_LOCK:
        if len(_CACHE) >= _CACHE_MAX_ENTRIES:
            _CACHE.clear()
        _CACHE[key] = value


def clear_cache() -> None:
    with _CACHE_LOCK:
        _CACHE.clear()
    _REGISTRY_CACHE.clear()


def _loose_file(anomaly_path: str, rel: str) -> Optional[Path]:
    if not anomaly_path:
        return None
    base = Path(anomaly_path) / "gamedata"
    if not base.is_dir():
        return None
    try:
        cand = safe_join(base, rel)
    except (PathTraversalError, ValueError):
        return None
    if cand.is_file() and is_within(cand, base):
        return cand
    return None


def _read_spawn_bytes(rel: str) -> Tuple[Optional[bytes], Dict[str, Any]]:
    """Return (bytes, source_info) or (None, error_dict)."""
    vfs = db0_vfs.get_global_vfs()
    loose = _loose_file(vfs.anomaly_path, rel)
    if loose is not None:
        try:
            stat = loose.stat()
        except OSError as exc:
            return None, {"ok": False, "code": "SPAWN_READ_FAILED",
                          "error": f"cannot stat {rel}: {exc}"}
        if stat.st_size > spawn_parser.MAX_SPAWN_FILE_BYTES:
            return None, {
                "ok": False, "code": "FILE_TOO_LARGE",
                "error": f"{rel} is {stat.st_size} bytes "
                         f"(cap {spawn_parser.MAX_SPAWN_FILE_BYTES})"}
        key = ("loose", str(loose), stat.st_mtime_ns, stat.st_size)
        cached = _cache_get(key)
        if cached is not None:
            return cached, {"source": "loose", "path": str(loose),
                            "cache_key": key}
        try:
            with loose.open("rb") as fh:
                data = fh.read(spawn_parser.MAX_SPAWN_FILE_BYTES + 1)
        except OSError as exc:
            return None, {"ok": False, "code": "SPAWN_READ_FAILED",
                          "error": f"cannot read {rel}: {exc}"}
        if len(data) > spawn_parser.MAX_SPAWN_FILE_BYTES:
            return None, {"ok": False, "code": "FILE_TOO_LARGE",
                          "error": f"{rel} grew past the size cap "
                                   "while reading"}
        _cache_put(key, data)
        return data, {"source": "loose", "path": str(loose),
                      "cache_key": key}
    norm = db0_vfs.normalize_vfs_path(rel)
    with vfs._lock:
        entry = vfs.entries.get(norm)
    if entry is None:
        return None, {"ok": False, "code": "SPAWN_NOT_FOUND",
                      "error": f"{rel} not found loose in gamedata/ "
                               "or in packed .db0 archives"}
    if entry.size_real > spawn_parser.MAX_SPAWN_FILE_BYTES:
        return None, {
            "ok": False, "code": "FILE_TOO_LARGE",
            "error": f"{rel} in {Path(entry.archive_path).name} is "
                     f"{entry.size_real} bytes "
                     f"(cap {spawn_parser.MAX_SPAWN_FILE_BYTES})"}
    key = ("db0", entry.archive_path, entry.offset, entry.size_real,
           entry.crc)
    cached = _cache_get(key)
    if cached is not None:
        return cached, {"source": "db0",
                        "archive": Path(entry.archive_path).name,
                        "cache_key": key}
    try:
        data = db0_vfs.extract_db0_entry(entry)
    except Exception as exc:  # decompression failure: honest error
        logger.exception("extracting %s failed", rel)
        return None, {"ok": False, "code": "SPAWN_READ_FAILED",
                      "error": f"cannot extract {rel} from "
                               f"{Path(entry.archive_path).name}: {exc}"}
    _cache_put(key, data)
    return data, {"source": "db0",
                  "archive": Path(entry.archive_path).name,
                  "cache_key": key}


def _parsed(rel: str, kind: str,
            level_name: Optional[str] = None) -> Tuple[Optional[Dict[str, Any]], Dict[str, Any]]:
    """Parse (cached) or return (None, error_dict)."""
    with _PARSE_LOCK:
        return _parsed_locked(rel, kind, level_name)


def _parsed_locked(rel: str, kind: str,
                   level_name: Optional[str] = None
                   ) -> Tuple[Optional[Dict[str, Any]], Dict[str, Any]]:
    data, info = _read_spawn_bytes(rel)
    if data is None:
        return None, info
    parse_key = ("parsed", kind, level_name, info["cache_key"])
    cached = _cache_get(parse_key)
    if cached is not None:
        return cached, info
    started = time.perf_counter()
    try:
        if kind == "all.spawn":
            result = spawn_parser.parse_all_spawn(data)
        else:
            result = spawn_parser.parse_level_spawn(data, level_name)
    except spawn_parser.SpawnParseError as exc:
        err = exc.to_dict()
        err["file"] = rel
        err["source"] = info["source"]
        return None, err
    result["parse_ms"] = round((time.perf_counter() - started) * 1000, 1)
    result["source"] = {k: v for k, v in info.items()
                        if k != "cache_key"}
    _cache_put(parse_key, result)
    return result, info


def get_all_spawn() -> Tuple[Optional[Dict[str, Any]], Dict[str, Any]]:
    result, info = _parsed("spawns/all.spawn", "all.spawn")
    if result is None and info.get("code") == "SPAWN_NOT_FOUND":
        info = dict(info, code="ALL_SPAWN_NOT_FOUND")
    return result, info


def _valid_level(level_name: str) -> Optional[str]:
    name = str(level_name or "").strip().lower()
    if ":" in name:
        name = name.split(":", 1)[1]
    if not name or not _LEVEL_RE.match(name) or ".." in name:
        return None
    return name


# ---------------------------------------------------------------------------
# API payloads
# ---------------------------------------------------------------------------

def _entity_summary(entity: Dict[str, Any]) -> Dict[str, Any]:
    """Spawn dict in the shape the existing 3D UI already consumes,
    plus the parsed ALife fields (GVID/LVID/level/changer)."""
    out = {
        "idx": entity["index"],
        "source_index": entity["index"],
        "spawn_id": entity.get("spawn_id"),
        "object_id": entity.get("object_id"),
        "entity_name": entity["name"],
        "name": entity["name"],
        "section_name": entity["section"],
        "section": entity["section"],
        "position": entity["position"],
        "rotation": entity["angle"],
        "angle": entity["angle"],
        "game_vertex_id": entity.get("game_vertex_id"),
        "level_vertex_id": entity.get("level_vertex_id"),
        "level": entity.get("level"),
        "level_id": entity.get("level_id"),
        "story_id": entity.get("story_id"),
        "custom_data": entity.get("custom_data", ""),
        "source": entity.get("source_kind"),
        "read_only": True,
    }
    if entity["section"] == "level_changer":
        out["level_changer"] = entity.get("level_changer")
    return out


def _section_counts(entities: List[Dict[str, Any]]) -> Dict[str, int]:
    return dict(collections.Counter(e["section"] for e in entities)
                .most_common())


def inspect_all_spawn(patrol_query: str = "",
                      patrol_limit: int = 50) -> Dict[str, Any]:
    """Summary of the mounted all.spawn (no entity dump)."""
    result, info = get_all_spawn()
    if result is None:
        return info
    graph = result.get("graph") or {}
    per_level = collections.Counter(
        e.get("level") or "(unresolved)" for e in result["entities"])
    changers = [e for e in result["entities"]
                if e["section"] == "level_changer"]
    payload: Dict[str, Any] = {
        "ok": True,
        "kind": "all.spawn",
        "size_bytes": result["size_bytes"],
        "parse_ms": result.get("parse_ms"),
        "source": result.get("source"),
        "header": result["header"],
        "chunks": result["chunks"],
        "entity_count": len(result["entities"]),
        "entities_per_level": dict(per_level.most_common()),
        "section_counts": _section_counts(result["entities"]),
        "level_changer_count": len(changers),
        "level_changers_with_destination": sum(
            1 for e in changers
            if (e.get("level_changer") or {}).get("dest_level")),
        "patrol_count": len(result["patrols"]),
        "patrol_total_points": result.get("patrol_total_points"),
        "position_records": result.get("position_records"),
        "warnings": result["warnings"],
        "graph": {
            "version": graph.get("version"),
            "guid": graph.get("guid"),
            "vertex_count": graph.get("vertex_count"),
            "edge_count": graph.get("edge_count"),
            "death_point_count_raw": graph.get("death_point_count_raw"),
            "undecoded_tail_bytes": graph.get("undecoded_tail_bytes"),
            "levels": graph.get("levels", []),
        } if graph else None,
    }
    if patrol_query:
        query = patrol_query.lower()
        matches = [p for p in result["patrols"]
                   if query in p["name"].lower()]
        payload["patrol_search"] = {
            "query": patrol_query,
            "total_matches": len(matches),
            "returned": min(len(matches), patrol_limit),
            "patrols": matches[:patrol_limit],
        }
    return payload


def level_transitions(level_name: str) -> Dict[str, Any]:
    """Level changers leaving/entering a level + its graph vertices."""
    level = _valid_level(level_name)
    if level is None:
        return {"ok": False, "code": "INVALID_LEVEL",
                "error": f"invalid level name: {level_name!r}"}
    result, info = get_all_spawn()
    if result is None:
        return info
    graph = result.get("graph") or {}
    graph_level = next((lvl for lvl in graph.get("levels", [])
                        if lvl["name"] == level), None)
    outgoing, incoming = [], []
    for entity in result["entities"]:
        if entity["section"] != "level_changer":
            continue
        dest = entity.get("level_changer") or {}
        entry = {
            "name": entity["name"],
            "from_level": entity.get("level"),
            "position": entity["position"],
            "game_vertex_id": entity.get("game_vertex_id"),
            "level_vertex_id": entity.get("level_vertex_id"),
            "dest_level": dest.get("dest_level"),
            "dest_graph_point": dest.get("dest_graph_point"),
            "dest_game_vertex_id": dest.get("dest_game_vertex_id"),
            "dest_level_vertex_id": dest.get("dest_level_vertex_id"),
            "dest_position": dest.get("dest_position"),
        }
        if entity.get("level") == level:
            outgoing.append(entry)
        if dest.get("dest_level") == level:
            incoming.append(entry)
    vertices = [v for v in graph.get("vertices", [])
                if v.get("level") == level]
    return {
        "ok": True,
        "level": level,
        "in_game_graph": graph_level is not None,
        "graph_level": graph_level,
        "graph_vertex_count": len(vertices),
        "graph_vertices": vertices,
        "outgoing": outgoing,
        "incoming": incoming,
        "warnings": result["warnings"],
    }


def level_spawns(level_name: str) -> Dict[str, Any]:
    """Parsed spawns for one level.

    Primary source is all.spawn (entities resolved to this level via
    the game graph, with GVID/LVID and changer destinations).
    ``level.spawn`` entities for the same level are merged in as a
    second, clearly-labelled source for sections all.spawn does not
    carry for the level (notably graph_point vertices); duplicates
    by (section, name) keep the all.spawn record.  If all.spawn is
    missing but level.spawn exists, level.spawn alone is served and
    the payload says so.  If neither exists, an honest error.
    """
    level = _valid_level(level_name)
    if level is None:
        return {"ok": False, "code": "INVALID_LEVEL",
                "error": f"invalid level name: {level_name!r}"}
    warnings: List[str] = []
    entities: List[Dict[str, Any]] = []
    patrols: List[Dict[str, Any]] = []
    sources: Dict[str, Any] = {}

    all_result, all_info = get_all_spawn()
    if all_result is not None:
        level_entities = [e for e in all_result["entities"]
                          if e.get("level") == level]
        for entity in level_entities:
            entity = dict(entity, source_kind="all.spawn")
            entities.append(entity)
        sources["all.spawn"] = {
            **(all_result.get("source") or {}),
            "entities_for_level": len(level_entities),
            "parse_ms": all_result.get("parse_ms"),
        }
        warnings.extend(all_result["warnings"])
        graph_levels = {lvl["name"] for lvl in
                        (all_result.get("graph") or {}).get("levels", [])}
        if graph_levels and level not in graph_levels:
            warnings.append(
                f"level {level!r} is not in the all.spawn game graph "
                f"({len(graph_levels)} levels); no all.spawn entities "
                "can belong to it")
        # Patrols referenced by this level's entities via custom_data
        # (path = <patrol>) -- deterministic, no name-prefix guessing.
        referenced = set()
        for entity in level_entities:
            for line in (entity.get("custom_data") or "").splitlines():
                if "=" in line:
                    key, _, value = line.partition("=")
                    if key.strip().lower() == "path":
                        referenced.add(value.strip())
        by_name = all_result.get("_patrol_by_name")
        if by_name is None:
            by_name = {p["name"]: p for p in all_result["patrols"]}
            all_result["_patrol_by_name"] = by_name
        patrols = [by_name[name] for name in sorted(referenced)
                   if name in by_name]
        missing_patrols = sorted(referenced - set(by_name))
        if missing_patrols:
            warnings.append(
                "custom_data references patrols not in all.spawn: "
                + ", ".join(missing_patrols[:10]))
    else:
        warnings.append(
            f"all.spawn unavailable ({all_info.get('code')}): "
            f"{all_info.get('error')}")

    level_result, level_info = _parsed(
        f"levels/{level}/level.spawn", "level.spawn", level)
    if level_result is not None:
        seen = {(e["section"], e["name"]) for e in entities}
        added = 0
        for entity in level_result["entities"]:
            if (entity["section"], entity["name"]) in seen:
                continue
            entities.append(dict(entity, source_kind="level.spawn"))
            added += 1
        sources["level.spawn"] = {
            **(level_result.get("source") or {}),
            "entities_total": len(level_result["entities"]),
            "entities_added": added,
            "parse_ms": level_result.get("parse_ms"),
        }
    elif all_result is None:
        # Neither source: surface the all.spawn error (primary) with
        # the level.spawn failure attached, never an empty success.
        return {**all_info,
                "level_spawn_error": level_info.get("error"),
                "level": level}
    else:
        warnings.append(
            f"level.spawn unavailable ({level_info.get('code')}): "
            f"{level_info.get('error')}")

    changers = [e for e in entities if e["section"] == "level_changer"]
    return {
        "ok": True,
        "level": level,
        "spawns": [dict(_entity_summary(e), idx=i)
                   for i, e in enumerate(entities)],
        "spawn_count": len(entities),
        "section_counts": _section_counts(entities),
        "level_changers": [
            {"name": e["name"], "position": e["position"],
             "game_vertex_id": e.get("game_vertex_id"),
             "level_vertex_id": e.get("level_vertex_id"),
             **(e.get("level_changer") or {})}
            for e in changers],
        "patrols": patrols,
        "patrols_source": ("all.spawn custom_data references"
                           if patrols else "none referenced"),
        "sources": sources,
        "warnings": warnings,
        "read_only": True,
    }


# ---------------------------------------------------------------------------
# Paket H: level-crossing quest reference registry from all.spawn
# ---------------------------------------------------------------------------


def reference_registry() -> Dict[str, Any]:
    """Cross-level name registry for quest reference validation.

    Built from the parsed all.spawn: every entity name/section,
    smart-terrain names, game-graph level names, patrol names and
    numeric story ids, across *all* levels (the Paket G registry
    only knew placed objects + the current level's spawns, so a
    quest bound to an NPC on another level looked deleted).

    Completeness is honest and per kind: all.spawn *proves* the
    smart_terrain and level namespaces (554 smarts / 39 levels in
    the New Levels test data, count-verified by the parser), so a
    missing smart/level is a real error when the parse is clean.
    It does NOT prove npc/item/squad/target: NPC character ids
    (e.g. ``esc_2_12_stalker_wolf``), item sections and squad
    sections live in configs and simulation, not in all.spawn, so
    those kinds resolve when present but never error when absent.
    Any parser warning (GUID/level-count mismatch, unknown chunks,
    missing graph) or unresolved entity level downgrades the whole
    registry to incomplete instead of claiming proof it lacks.
    """
    result, info = get_all_spawn()
    if result is None:
        return {"ok": False, "available": False,
                "code": info.get("code"),
                "error": info.get("error"),
                "refs_complete_kinds": [],
                "incomplete_reasons": [
                    f"all.spawn unavailable: {info.get('error')}"]}
    header = result.get("header") or {}
    cache_key = (header.get("spawn_guid"), header.get("entity_count"),
                 result.get("size_bytes"))
    cached = _REGISTRY_CACHE.get("registry")
    if cached is not None and _REGISTRY_CACHE.get("key") == cache_key:
        return cached

    entities = result["entities"]
    graph = result.get("graph") or {}
    levels = [lvl["name"] for lvl in graph.get("levels", [])]
    names = sorted({e["name"] for e in entities if e.get("name")})
    sections = sorted({e["section"] for e in entities
                       if e.get("section")})
    smarts = sorted({e["name"] for e in entities
                     if e.get("section") == "smart_terrain"
                     and e.get("name")})
    patrols = sorted({p["name"] for p in result.get("patrols", [])
                      if p.get("name")})
    story_ids = sorted({str(e["story_id"]) for e in entities
                        if e.get("story_id") is not None})
    unresolved = sum(1 for e in entities if not e.get("level"))

    reasons: List[str] = []
    if not graph:
        reasons.append("all.spawn has no game graph chunk; level "
                       "names cannot be proven")
    reasons.extend(result.get("warnings") or [])
    if unresolved:
        reasons.append(
            f"{unresolved} entities have no resolved level "
            "(GVID outside the game graph); spawn/graph mismatch")
    if header.get("entity_count") != len(entities):
        reasons.append(
            f"header entity_count={header.get('entity_count')} but "
            f"{len(entities)} entities parsed")
    if graph and header.get("level_count") != len(levels):
        reasons.append(
            f"header level_count={header.get('level_count')} but "
            f"graph lists {len(levels)} levels")
    complete = not reasons
    registry = {
        "ok": True,
        "available": True,
        "source": result.get("source"),
        "entity_count": len(entities),
        "level_count": len(levels),
        "unresolved_level_entities": unresolved,
        "counts": {"names": len(names), "sections": len(sections),
                   "smart_terrains": len(smarts),
                   "levels": len(levels), "patrols": len(patrols),
                   "story_ids": len(story_ids)},
        "known_refs": {
            "smart_terrain": smarts,
            "level": levels,
            "npc": names,
            "target": names,
            "section": sections,
            "patrol": patrols,
            "story_id": story_ids,
        },
        # Only these kinds may become MISSING_REFERENCE errors.
        "refs_complete_kinds": (["smart_terrain", "level"]
                                if complete else []),
        "complete": complete,
        "incomplete_reasons": reasons,
        "not_proven_kinds": {
            "npc": "character ids live in configs/simulation, "
                   "not only in all.spawn",
            "item": "item sections live in configs",
            "squad": "squad sections live in configs",
            "target": "plain targets mix NPC/smart/item names",
        },
        "warnings": result.get("warnings") or [],
    }
    _REGISTRY_CACHE["key"] = cache_key
    _REGISTRY_CACHE["registry"] = registry
    return registry


def registry_summary(registry: Dict[str, Any]) -> Dict[str, Any]:
    """Registry without the (large) name lists, for API responses."""
    return {k: v for k, v in registry.items() if k != "known_refs"}


def combined_reference_registry() -> Dict[str, Any]:
    """all.spawn registry merged with the Paket J config index.

    all.spawn proves smart_terrain/level; the config index proves
    npc/item/squad/task/dialog/string/profile/section only when the
    mount is a full installation (core vanilla anchors present, no
    skipped files -- see config_index_service).  Either source may be
    unavailable; the other still resolves what it can, and
    completeness never exceeds what a source actually proved.
    """
    registry = reference_registry()
    try:
        import config_index_service
        config = config_index_service.config_index()
        config_summary = config_index_service.index_summary(config)
    except Exception as exc:  # index must never break validation
        logger.warning("config index unavailable", exc_info=True)
        config = {"available": False, "known_refs": {},
                  "refs_complete_kinds": [], "info_producers": []}
        config_summary = {"available": False, "error": str(exc)}
    known: Dict[str, List[str]] = {}
    for source in (registry, config):
        for kind, values in (source.get("known_refs") or {}).items():
            merged = set(known.get(kind, [])) | set(values)
            known[kind] = sorted(merged)
    complete_kinds = sorted(
        set(registry.get("refs_complete_kinds") or [])
        | set(config.get("refs_complete_kinds") or []))
    summary = registry_summary(registry)
    summary["config_index"] = config_summary
    summary["refs_complete_kinds"] = complete_kinds
    summary["combined_counts"] = {k: len(v) for k, v in known.items()}
    not_proven = dict(registry.get("not_proven_kinds") or {})
    for kind in complete_kinds:
        not_proven.pop(kind, None)
    if config.get("available") and not config.get(
            "refs_complete_kinds"):
        for kind in ("npc", "item", "squad", "task", "dialog",
                     "string"):
            not_proven.setdefault(
                kind, "config index present but mount is not a "
                      "proven full installation")
    summary["not_proven_kinds"] = not_proven
    return {
        "available": bool(registry.get("available")
                          or config.get("available")),
        "known_refs": known,
        "refs_complete_kinds": complete_kinds,
        "external_info_producers": config.get("info_producers", []),
        "summary": summary,
    }


def enrich_validation_payload(body: Any) -> Any:
    """Attach the combined reference registry to a validate payload.

    Caller-supplied ``known_refs``/``refs_complete`` always win;
    ``use_spawn_registry: false`` opts out.  When neither all.spawn
    nor configs are available the payload still validates, with the
    registry honestly reported as unavailable (partial-registry
    semantics from Paket G: unresolved refs are reported, not
    errors).  Config info-portion producers ride along so the
    simulation can label external infos that a mounted dialog/config
    actually grants.
    """
    if not isinstance(body, dict):
        return body
    if body.get("use_spawn_registry") is False:
        return body
    if "known_refs" in body or body.get("refs_complete"):
        return body
    combined = combined_reference_registry()
    enriched = dict(body)
    enriched["reference_registry"] = combined["summary"]
    if combined["available"]:
        enriched["known_refs"] = combined["known_refs"]
        if "refs_complete_kinds" not in enriched:
            enriched["refs_complete_kinds"] = \
                combined["refs_complete_kinds"]
        if "external_info_producers" not in enriched:
            enriched["external_info_producers"] = \
                combined["external_info_producers"]
    return enriched


# Paket X: join the central invalidation registry (B17).  The
# caches are keyed by file signature, but a path/project switch
# must still drop parsed spawns/registry from the old mount.
from cache_registry import register_cache_invalidator as _reg_cache  # noqa: E402
_reg_cache("spawn_data", clear_cache)
