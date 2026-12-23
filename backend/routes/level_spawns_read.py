"""Level spawn cache read route (M2.2).

Owns GET /api/level_spawns/<level> including project scope, legacy claim,
response caching, and parsed-spawn fallback.
"""
from __future__ import annotations

import json
import os
from urllib.parse import unquote

from path_security import safe_join, sanitize_component
import project_scope
import spawn_data_service


def _server_spawn_helpers():
    """Spawn file helpers and cache live in server.py; lazy import so tests
    that patch ``server.SPAWNS_CACHE_DIR`` / ``_SPAWN_RESPONSE_CACHE`` win."""
    import server as _server  # noqa: PLC0415  (deferred until first call)

    return (
        _server.SPAWNS_CACHE_DIR,
        _server.SPAWNS_PARSED_DIR,
        _server._SPAWN_WRITE_LOCK,
        _server._SPAWN_RESPONSE_CACHE,
        _server._project_spawns_file,
        _server._legacy_spawn_claim,
    )


def handle_get(handler, path, qs) -> bool:
    if not path.startswith("/api/level_spawns/"):
        return False

    (
        spawns_cache_dir,
        spawns_parsed_dir,
        spawn_write_lock,
        spawn_response_cache,
        project_spawns_file,
        legacy_spawn_claim,
    ) = _server_spawn_helpers()

    lvl = unquote(path.split("/api/level_spawns/")[1])
    file_key = sanitize_component(lvl.replace(":", "_"), fallback="level")
    sp_cache = safe_join(spawns_cache_dir, f"{file_key}_spawns.json")
    sp_base = safe_join(spawns_parsed_dir, f"{file_key}_spawns.json")
    active_project = project_scope.active_project_id()
    sp_project = project_spawns_file(file_key, active_project)
    legacy_claim, legacy_claim_corrupt = legacy_spawn_claim(file_key)
    legacy_claim_warning = None
    if legacy_claim_corrupt is not None:
        legacy_claim_warning = (
            f"Legacy spawn cache for {lvl} excluded: its "
            f"project claim file is corrupt "
            f"({legacy_claim_corrupt}), so its owner is "
            "unknown; fix or remove the claim file to use it")
    spawn_candidates = [sp_project]
    if legacy_claim_corrupt is None and (
            legacy_claim is None or legacy_claim == active_project):
        spawn_candidates.append(sp_cache)
    if os.path.abspath(sp_base) != os.path.abspath(sp_cache):
        spawn_candidates.append(sp_base)
    pt_cache = safe_join(spawns_cache_dir, f"{file_key}_patrols.json")
    pt_file = (
        pt_cache if pt_cache.is_file()
        else safe_join(spawns_parsed_dir, f"{file_key}_patrols.json"))
    cache_key = None
    try:
        key_parts = []
        claim_meta = safe_join(
            spawns_cache_dir, f"{file_key}_spawns.meta.json")
        for cand in spawn_candidates + [pt_file, claim_meta]:
            try:
                stat = cand.stat()
                key_parts.append((str(cand), stat.st_mtime_ns, stat.st_size))
            except OSError:
                key_parts.append((str(cand), None, None))
        cache_key = (lvl, active_project, qs.get("source", [""])[0],
                     tuple(key_parts))
        cached_body = spawn_response_cache.get(cache_key)
        if cached_body is not None:
            handler.send_json_bytes(cached_body)
            return True
    except Exception:
        cache_key = None
    spawns = []
    with spawn_write_lock:
        for cand in spawn_candidates:
            if cand.is_file():
                try:
                    loaded = json.loads(cand.read_text(encoding="utf-8"))
                except Exception:
                    if cand is not sp_base:
                        handler.send_json(
                            {"ok": False, "code": "SPAWN_CACHE_CORRUPT",
                             "error": f"Spawn cache for {lvl} is corrupt; "
                                      "fix or delete it instead of silently "
                                      "restoring base spawns"}, 500)
                        return True
                    continue
                if isinstance(loaded, list):
                    spawns = loaded
                    break
        try:
            patrols = (
                json.loads(pt_file.read_text(encoding="utf-8"))
                if pt_file.is_file() else [])
        except Exception:
            handler.send_json(
                {"ok": False, "code": "PATROL_CACHE_CORRUPT",
                 "error": f"Patrol data for {lvl} is corrupt"}, 500)
            return True
    if isinstance(patrols, dict):
        patrols = list(patrols.values())
    payload = {"level": lvl, "spawns": spawns, "patrols": patrols}
    if legacy_claim_warning:
        payload["legacy_spawn_claim_warning"] = legacy_claim_warning
        payload["warning"] = legacy_claim_warning
    has_cache_file = any(cand.is_file() for cand in spawn_candidates)
    if not has_cache_file or qs.get("source", [""])[0] == "parsed":
        parsed_spawns = spawn_data_service.level_spawns(lvl)
        if parsed_spawns.get("ok"):
            payload["spawns"] = parsed_spawns["spawns"]
            if not patrols:
                payload["patrols"] = parsed_spawns["patrols"]
            payload["spawns_source"] = "parsed_spawn_files"
            payload["parsed_sources"] = parsed_spawns["sources"]
            payload["level_changers"] = parsed_spawns["level_changers"]
            payload["section_counts"] = parsed_spawns["section_counts"]
            payload["read_only"] = True
            _warns = list(parsed_spawns["warnings"])
            if legacy_claim_warning:
                _warns.append(legacy_claim_warning)
            if _warns:
                payload["warning"] = "; ".join(_warns)
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            handler.send_json_bytes(body)
            return True
        payload["spawns_source"] = "none"
        payload["warning"] = (
            f"No spawn data for {lvl}: "
            f"{parsed_spawns.get('error', 'unknown error')}"
        )
        if legacy_claim_warning:
            payload["warning"] += f"; {legacy_claim_warning}"
        if parsed_spawns.get("level_spawn_error"):
            payload["warning"] += (
                f" (level.spawn: {parsed_spawns['level_spawn_error']})")
    else:
        payload["spawns_source"] = "parsed_cache"
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if cache_key is not None:
        if len(spawn_response_cache) >= 64:
            spawn_response_cache.clear()
        spawn_response_cache[cache_key] = body
    handler.send_json_bytes(body)
    return True


def handle_post(handler, path, body) -> bool:
    """This group is read-only; no POST routes."""
    return False