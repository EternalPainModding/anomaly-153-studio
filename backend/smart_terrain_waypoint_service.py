#!/usr/bin/env python3
"""
Anomaly 1.5.3 Studio — Smart-Terrain, Gulag-Job & 3D-Waypoint-Chain Generator
Provides SDK 0.7 LevelEditor parity for Smart Terrains + Waypoint Chains:
1. list_level_smart_terrains(level_name="l01_escape") -> dict
2. generate_smart_terrain_and_waypoints(payload) -> dict
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from smart_terrain_build import (  # noqa: E402
    _resolve_chains,
    generate_smart_terrain_and_waypoints,
)
from smart_terrain_chains import _normalize_chains  # noqa: E402
from smart_terrain_payload import (  # noqa: E402
    coerce_int,
    coerce_number,
    coerce_vector3,
    invalid_payload,
    validate_chains_payload,
    validate_respawn_params,
)
from smart_terrain_paths import (  # noqa: E402
    CONFIGS_DIR,
    LEVEL_SCRIPT_FOLDER_ALIASES,
    RE_INDEX_DIR,
    ROOT,
    SCRIPTS_DIR,
    STUDIO_DIR,
    UNPACKED_DIR,
    _LTX_NAME_CLEAN_RX,
    _safe_ltx_name,
)
from smart_terrain_read import (  # noqa: E402
    _find_spawns_parsed_file,
    _find_smart_script_dirs,
    _parse_smart_ltx_file,
    list_level_smart_terrains,
)
from smart_terrain_render import (  # noqa: E402
    _build_ltx_contents,
    _build_jobs_and_logic,
    _build_lua_script,
    _build_smart_ltx,
    _build_waypoints_ltx,
)
from smart_terrain_resolution import (  # noqa: E402
    _CACHE_LOCK,
    _FAST_CFORM_LIB,
    _FAST_CFORM_NAME,
    _FAST_CFORM_SO,
    _GVID_CACHE,
    _LEVEL_AI_CACHE,
    _level_position_bounds,
    _load_gvid_table,
    _load_gvid_table_locked,
    _load_level_ai_bytes,
    _position_inside_bounds,
    invalidate_smart_terrain_caches,
    resolve_lvid_and_gvid,
)
from smart_terrain_write import _write_bundle_files  # noqa: E402

# Historical helper aliases: callers/tests that imported these from the
# monolithic service module must keep working after the split.
from atomic_io import atomic_write_bytes  # noqa: E402,F401
from cache_registry import register_cache_invalidator as _reg_cache  # noqa: E402,F401
from path_security import (  # noqa: E402,F401
    PathTraversalError,
    WriteTargetError,
    safe_join,
    sanitize_component,
    sanitize_ltx_value,
    validate_write_target,
)
from studio_root import get_studio_root  # noqa: E402,F401

# Historical alias: malformed payloads return a structured 400, never a 500.
_invalid_payload = invalid_payload

__all__ = [
    "CONFIGS_DIR",
    "LEVEL_SCRIPT_FOLDER_ALIASES",
    "RE_INDEX_DIR",
    "ROOT",
    "SCRIPTS_DIR",
    "STUDIO_DIR",
    "UNPACKED_DIR",
    "generate_smart_terrain_and_waypoints",
    "invalidate_smart_terrain_caches",
    "list_level_smart_terrains",
    "resolve_lvid_and_gvid",
]