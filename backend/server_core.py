"""Shared backend support for the Studio HTTP server.

This module owns the process-wide imports, locks, caches and small
helpers that the request handler and the in-process adapter need.
server.py stays a thin shell that re-exports this surface.
"""
from __future__ import annotations
import hmac
import logging
import io
import json
import os
import re
import subprocess
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse


import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from atomic_io import atomic_write_bytes, atomic_write_text  # noqa: E402
from path_security import (  # noqa: E402
    PathTraversalError,
    is_within,
    safe_join,
    sanitize_component,
)
import project_scope
import quest_logic_service
import settings_service
import db0_vfs
import v010_core_service
import project_service
import spawn_data_service
import config_index_service
try:
    import level_details_grass_service
except Exception as _exc:  # present in repo: surface real errors
    print(f'[studio] WARNING: level_details_grass_service failed to import: {_exc}', file=sys.stderr)
    level_details_grass_service = None
try:
    import smart_terrain_waypoint_service
except Exception as _exc:  # present in repo: surface real errors
    print(f'[studio] WARNING: smart_terrain_waypoint_service failed to import: {_exc}', file=sys.stderr)
    smart_terrain_waypoint_service = None

try:
    import xray_typechecker_service
except Exception as _exc:  # present in repo: surface real errors
    print(f'[studio] WARNING: xray_typechecker_service failed to import: {_exc}', file=sys.stderr)
    xray_typechecker_service = None
try:
    import story_campaign_presets_service
except Exception as _exc:  # present in repo: surface real errors
    print(f'[studio] WARNING: story_campaign_presets_service failed to import: {_exc}', file=sys.stderr)
    story_campaign_presets_service = None
try:
    import spawn_catalog_service
except Exception as _exc:  # present in repo: surface real errors
    print(f'[studio] WARNING: spawn_catalog_service failed to import: {_exc}', file=sys.stderr)
    spawn_catalog_service = None

# --- Phase 1 backend split -------------------------------------------------
# Paths/security constants/indexes: studio_context.  DDS/terrain:
# texture_pipeline.  OGF parsing: ogf_geometry.  Native cform:
# cform_service.  Level geometry/atlas: level_geometry.  level.ai graph:
# ai_graph.  Play-in-engine: play_in_engine.  Names are re-exported here
# so ``import server`` keeps exposing the same surface as before; the
# request handler (incl. auth/host/origin/token/QA gate) stays below.
from studio_context import (  # noqa: E402,F401
    ADDONS_DIR,
    FRONTEND_DIR,
    INDEX_DIR,
    LEVELS_BY_ADDON,
    LEVELS_SUMMARY,
    LTX_FILES,
    MAX_BODY_BYTES,
    OGF_FILES,
    QA_ENABLED,
    ROOT,
    SESSION_TOKEN,
    SPAWNS_CACHE_DIR,
    SPAWNS_PARSED_DIR,
    SPAWNS_SUMMARY,
    STUDIO_DIR,
    TEXTURE_CACHE_DIR,
    TOKEN_COOKIE,
    UNAVAILABLE_FEATURES,
    UNPACKED_DIR,
    _BOOT_VFS,
    _contained,
    _load_spawns_summary,
    get_addons_status,
    merged_levels_summary,
    resolve_level_dir,
)
from texture_pipeline import (  # noqa: E402,F401
    Image,
    MEM_TERRAIN_RGBA_CACHE,
    MEM_TEX_CACHE,
    build_level_terrain_splat_png,
    load_level_terrain_dds,
    load_texture_bytes,
    open_dds_fast,
    resolve_dds_path,
    terrain_texture_set,
)
from ogf_geometry import (  # noqa: E402,F401
    load_ogf_mesh,
    parse_Vertex_buffer,
    parse_single_mesh_chunks,
)
from cform_service import (  # noqa: E402,F401
    FAST_CFORM_LIB,
    FAST_CFORM_SO,
    _CFORM_NAME,
    load_cform_binary_payload,
)
from level_geometry import (  # noqa: E402,F401
    MEM_LEVEL_GEOM_CACHE,
    MEM_LEVEL_GEOM_TEX_LIST,
    MEM_LEVEL_GEOM_TEX_STATS,
    build_level_geom_atlas_png,
    load_level_geom_binary_payload,
)
from ai_graph import (  # noqa: E402,F401
    MEM_AI_RAW_CACHE,
    _GAME_GRAPH_GVID_CACHE,
    _get_level_ai_raw,
    find_nearest_ai_node,
    load_ai_point_cloud,
    lookup_exact_game_vertex_id,
)
from play_in_engine import handle_play_in_engine  # noqa: E402,F401

import routes  # noqa: E402  (M2.2: delegate route groups to backend/routes/*)

_SPAWN_WRITE_LOCK = threading.RLock()
# Performance: serialized /api/level_spawns responses cached by the
# source files' (mtime_ns, size); a save_spawns changes mtime and
# therefore invalidates naturally.
_SPAWN_RESPONSE_CACHE = {}


def _spawns_studio_root(cache_dir=None, root=None) -> Path:
    """Studio root for project spawn files.

    Derived from SPAWNS_CACHE_DIR when it has been redirected (tests)
    so no test ever writes into the real projects/ tree."""
    cache = Path(cache_dir if cache_dir is not None else SPAWNS_CACHE_DIR)
    root_path = Path(root if root is not None else ROOT)
    if cache.name == "spawns_parsed" and cache.parent.name == ".studio_cache":
        return cache.parent.parent
    if cache.resolve() == (root_path / ".studio_cache" / "spawns_parsed").resolve():
        return root_path
    return cache.parent


def _project_spawns_file(file_key: str, project: str,
                         cache_dir=None, root=None) -> Path:
    return safe_join(_spawns_studio_root(cache_dir, root), "projects",
                     sanitize_component(project), "spawns",
                     f"{file_key}_spawns.json")


def _legacy_spawn_claim(file_key: str, cache_dir=None):
    """(claim, corrupt_reason) for the legacy global spawn cache.

    Paket AT: Paket AS fixed the export path, but this read path
    still counted a corrupt claim file as "unclaimed" and served
    the legacy cache to whichever project was active -- another
    project's spawns on screen, then saved under the active
    project.  Only a genuinely missing meta (or one without a
    project claim) keeps the legacy migration assumption; corrupt
    meta excludes the legacy cache and warns (owner unknown).
    """
    meta = safe_join(cache_dir if cache_dir is not None else SPAWNS_CACHE_DIR,
                    f"{file_key}_spawns.meta.json")
    if not meta.is_file():
        return None, None
    try:
        data = json.loads(meta.read_text(encoding="utf-8"))
    except Exception as exc:
        reason = f"{type(exc).__name__}: {exc}"
        logging.getLogger(__name__).warning(
            "Legacy spawn claim %s corrupt (%s); legacy cache "
            "excluded, owner unknown", meta, reason)
        return None, reason
    if not isinstance(data, dict):
        reason = "meta is not a JSON object"
        logging.getLogger(__name__).warning(
            "Legacy spawn claim %s corrupt (%s); legacy cache "
            "excluded, owner unknown", meta, reason)
        return None, reason
    claim = data.get("project")
    return (claim if isinstance(claim, str) and claim else None), None


def _service_status(payload) -> int:
    """HTTP status for a service result dict.

    Services report failures as {"ok": False, "code": ..., optionally
    "http_status": ...}.  Mapping that to a real HTTP status (instead of
    always 200) lets the frontend distinguish "empty" from "failed"
    (bug hunt B15/B16).  Success and non-dict payloads stay 200.
    """
    if not isinstance(payload, dict) or payload.get("ok") is not False:
        return 200
    explicit = payload.get("http_status")
    if isinstance(explicit, int) and 400 <= explicit <= 599:
        return explicit
    code = str(payload.get("code") or "")
    if code.endswith("_NOT_FOUND") or code == "NOT_FOUND":
        return 404
    if code.endswith(("_EXISTS", "_COLLISION", "_NOT_ACTIVE")):
        return 409
    return 400


def _particles_catalog_payload(index_dir=None):
    """Particle catalog + saved preview-preset overrides.

    Paket AP: a corrupt/non-object particles_custom.json used to be
    swallowed (except: pass) -- saved presets silently vanished and
    the catalog looked like the plain index.  The catalog still
    loads (it is a preview), but the payload now carries
    ``custom_overrides_warning`` so the UI can name it.  Saving
    already refuses to overwrite a corrupt store (POST handler).
    """
    idx = Path(index_dir) if index_dir is not None else INDEX_DIR
    p_idx = idx / "particles_index.json"
    data = (json.loads(p_idx.read_text(encoding="utf-8"))
            if p_idx.is_file()
            else {"total": 0, "categories": [], "particles": []})
    if not isinstance(data, dict) or not isinstance(
            data.get("particles"), list):
        raise ValueError("particles_index.json is not a catalog object")
    custom_p = idx / "particles_custom.json"
    if custom_p.is_file():
        try:
            ov = json.loads(custom_p.read_text(encoding="utf-8"))
            if not isinstance(ov, dict):
                raise ValueError("particles_custom.json is not an object")
            ov = project_scope.scoped_mapping(
                ov, project_scope.active_project_id())
            for particle in data["particles"]:
                if not isinstance(particle, dict):
                    continue
                name = particle.get("name")
                if name in ov and isinstance(ov[name], dict):
                    merged = {k: v for k, v in ov[name].items()
                              if k != project_scope.PROJECT_TAG}
                    particle.update(merged)
        except Exception as exc:
            data["custom_overrides_warning"] = (
                "Saved particle preview presets could not be loaded "
                f"({type(exc).__name__}: {exc}); showing the plain "
                "catalog without them. The preset file was not "
                "changed.")
    return data
