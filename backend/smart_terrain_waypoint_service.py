#!/usr/bin/env python3
"""
Anomaly 1.5.3 Studio — Smart-Terrain, Gulag-Job & 3D-Waypoint-Chain Generator
Provides SDK 0.7 LevelEditor parity for Smart Terrains + Waypoint Chains:
1. list_level_smart_terrains(level_name="l01_escape") -> dict
2. generate_smart_terrain_and_waypoints(payload) -> dict
"""
import ctypes
import json
import logging
import math
import os
import re
import struct
import sys
import threading
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from studio_root import get_studio_root  # noqa: E402
from atomic_io import atomic_write_bytes  # noqa: E402
from smart_terrain_payload import (  # noqa: E402
    coerce_int,
    coerce_number,
    coerce_vector3,
    invalid_payload,
    validate_chains_payload,
    validate_respawn_params,
)

# Historical call sites use the private name; keep it an alias of the
# public helper so malformed payloads return a structured 400, never a 500.
_invalid_payload = invalid_payload
from path_security import (  # noqa: E402
    PathTraversalError,
    WriteTargetError,
    safe_join,
    validate_write_target,
    sanitize_component,
    sanitize_ltx_value,
)

logger = logging.getLogger(__name__)

_CACHE_LOCK = threading.RLock()

# LTX section/chain names: word chars plus the @ . - used by X-Ray
# logic sections ([walker@job], respawn@smart).  Anything else -
# notably newlines, brackets and '=' - would inject LTX structure.
_LTX_NAME_CLEAN_RX = re.compile(r"[^A-Za-z0-9_@.\-]+")


def _safe_ltx_name(raw: Any, fallback: str) -> str:
    cleaned = _LTX_NAME_CLEAN_RX.sub("_", str(raw or "")).strip("._")
    return cleaned or fallback

ROOT = get_studio_root()
STUDIO_DIR = ROOT
RE_INDEX_DIR = ROOT / "index"
UNPACKED_DIR = ROOT / ".studio_cache" / "vfs_mount"
CONFIGS_DIR = UNPACKED_DIR / "configs"
SCRIPTS_DIR = CONFIGS_DIR / "scripts"

LEVEL_SCRIPT_FOLDER_ALIASES = {
    "k00_marsh": "marsh",
    "k01_darkscape": "darkscape",
    "k02_trucks_cemetery": "trucks_cemetery",
    "l01_escape": "escape",
    "l02_garbage": "garbage",
    "l03_agroprom": "agroprom",
    "l03u_agr_underground": "agroprom_underground",
    "l04_darkvalley": "darkvalley",
    "l04u_labx18": "labx18",
    "l05_bar": "bar",
    "l06_rostok": "rostok",
    "l07_military": "military",
    "l08_yantar": "yantar",
    "l08u_brainlab": "brainlab",
    "l09_deadcity": "dead_city",
    "l10_limansk": "limansk",
    "l10_radar": "radar",
    "l10_red_forest": "red_forest",
    "l10u_bunker": "bunker",
    "l11_hospital": "hospital",
    "l11_pripyat": "pripyat",
    "l12_stancia": "stancia_1",
    "l12_stancia_2": "stancia_2",
    "l12u_control_monolith": "control_monolith",
    "l12u_sarcofag": "sarcofag",
    "l13_generators": "generators",
    "l13u_warlab": "warlab",
    "zaton": "zaton",
    "jupiter": "jupiter",
    "jupiter_underground": "jupiter_underground",
    "pripyat": "pripyat",
    "labx8": "labx8",
}

_FAST_CFORM_LIB = None
_FAST_CFORM_NAME = (
    "fast_cform.dll" if os.name == "nt"
    else "libfast_cform.dylib" if sys.platform == "darwin"
    else "libfast_cform.so"
)
_FAST_CFORM_SO = Path(__file__).resolve().parent / _FAST_CFORM_NAME
if _FAST_CFORM_SO.is_file():
    try:
        _FAST_CFORM_LIB = ctypes.CDLL(str(_FAST_CFORM_SO))
        _FAST_CFORM_LIB.find_nearest_ai_node.argtypes = [
            ctypes.c_char_p,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_float),
        ]
        _FAST_CFORM_LIB.find_nearest_ai_node.restype = ctypes.c_uint32
    except Exception:
        logger.warning(
            "Native fast_cform helper %s not loadable, using Python fallback",
            _FAST_CFORM_SO, exc_info=True,
        )
        _FAST_CFORM_LIB = None

_GVID_CACHE: dict[str, list[dict[str, Any]]] | None = None
_LEVEL_AI_CACHE: dict[str, bytes] = {}


def _load_gvid_table() -> dict[str, list[dict[str, Any]]]:
    global _GVID_CACHE
    with _CACHE_LOCK:
        return _load_gvid_table_locked()


def _load_gvid_table_locked() -> dict[str, list[dict[str, Any]]]:
    global _GVID_CACHE
    if _GVID_CACHE is not None:
        return _GVID_CACHE
    for candidate in (
        STUDIO_DIR / "index" / "game_graph_gvids.json",
        RE_INDEX_DIR / "game_graph_gvids.json",
    ):
        if candidate.is_file():
            try:
                raw = json.loads(candidate.read_text(encoding="utf-8"))
                _GVID_CACHE = raw.get("by_level", raw if isinstance(raw, dict) else {})
                return _GVID_CACHE
            except Exception:
                logger.debug(
                    "Could not read GVID table %s", candidate, exc_info=True
                )
    _GVID_CACHE = {}
    return _GVID_CACHE


def _load_level_ai_bytes(level_name: str) -> bytes | None:
    safe_level = sanitize_component(str(level_name), fallback="l01_escape")
    with _CACHE_LOCK:
        if safe_level in _LEVEL_AI_CACHE:
            return _LEVEL_AI_CACHE[safe_level]
    for base in (UNPACKED_DIR / "levels", ROOT / "gamedata" / "levels"):
        try:
            candidate = safe_join(base, safe_level, "level.ai")
        except PathTraversalError:
            logger.warning("Blocked level.ai path escaping %s: %r", base, level_name)
            continue
        if candidate.is_file():
            try:
                if candidate.stat().st_size > 512 * 1024 * 1024:
                    logger.warning("level.ai too large, refusing: %s", candidate)
                    return None
            except OSError:
                continue
            data = candidate.read_bytes()
            if len(data) >= 56:
                with _CACHE_LOCK:
                    if len(_LEVEL_AI_CACHE) >= 8:
                        _LEVEL_AI_CACHE.clear()
                    _LEVEL_AI_CACHE[safe_level] = data
                return data
    return None


def resolve_lvid_and_gvid(level_name: str, pos: list[float] | tuple[float, float, float]) -> dict[str, Any]:
    """Resolves exact level_vertex_id (level.ai) and game_vertex_id (game_graph_gvids.json) for a 3D point."""
    qx = float(pos[0]) if len(pos) > 0 else 0.0
    qy = float(pos[1]) if len(pos) > 1 else 0.0
    qz = float(pos[2]) if len(pos) > 2 else 0.0

    # 1. Resolve GVID
    gvid = 0
    gvid_min = 0
    gvid_max = 0
    gvid_table = _load_gvid_table()
    verts = gvid_table.get(level_name, [])
    if verts:
        gvid_min = int(verts[0]["gvid"])
        gvid_max = int(verts[-1]["gvid"])
        best_v = min(
            verts,
            key=lambda v: (
                (float(v["local_pos"][0]) - qx) ** 2
                + (float(v["local_pos"][1]) - qy) ** 2
                + (float(v["local_pos"][2]) - qz) ** 2
            ),
        )
        gvid = int(best_v["gvid"])

    # 2. Resolve LVID
    lvid = 0
    node_pos = [round(qx, 4), round(qy, 4), round(qz, 4)]
    dist = 0.0
    ai_data = _load_level_ai_bytes(level_name)
    if ai_data is not None:
        version, vertex_count, cell_size, factor_y, min_x, min_y, min_z, max_x, max_y, max_z = struct.unpack_from(
            "<IIffffffff", ai_data, 0
        )
        # Validate before the native scan: vertex_count must fit in
        # the bytes present (native OOB read otherwise), cell_size /
        # AABB finite and sane, row_length >= 1.
        _ai_ok = (
            0 < vertex_count <= 10_000_000
            and all(math.isfinite(v) for v in (cell_size, factor_y, min_x, min_y, min_z, max_x, max_y, max_z))
            and cell_size > 0 and factor_y >= 0
            and max_x >= min_x and max_y >= min_y and max_z >= min_z
        )
        rec_size = 0
        row_length = 0
        if _ai_ok:
            rec_size = (len(ai_data) - 56) // vertex_count
            if rec_size not in (21, 23, 25):
                rec_size = 25 if version == 13 else (21 if version <= 8 else 23)
            row_length = int((max_z - min_z) / cell_size + 1.5001)
            _ai_ok = (
                vertex_count <= (len(ai_data) - 56) // rec_size
                and 1 <= row_length <= 1_000_000
            )
        if not _ai_ok:
            logger.warning(
                "Rejecting malformed level.ai for %s (vertex_count=%r cell_size=%r)",
                level_name, vertex_count, cell_size,
            )
        if _ai_ok:
            nodes_bytes = ai_data[56:56 + vertex_count * rec_size]

            if _FAST_CFORM_LIB is not None:
                out_pos = (ctypes.c_float * 3)()
                out_dist = ctypes.c_float()
                best_id = int(
                    _FAST_CFORM_LIB.find_nearest_ai_node(
                        nodes_bytes,
                        vertex_count,
                        rec_size,
                        row_length,
                        cell_size,
                        factor_y,
                        min_x,
                        min_y,
                        min_z,
                        qx,
                        qy,
                        qz,
                        out_pos,
                        ctypes.byref(out_dist),
                    )
                )
                if 0 <= best_id < vertex_count and math.isfinite(float(out_dist.value)):
                    lvid = best_id
                else:
                    logger.warning("Native AI search implausible result %r", best_id)
                node_pos = [round(float(out_pos[0]), 4), round(float(out_pos[1]), 4), round(float(out_pos[2]), 4)]
                dist = round(float(out_dist.value), 4)
            else:
                pxz_off = 19 if rec_size == 25 else (rec_size - 5)
                inv_65535 = factor_y / 65535.0
                best_d2 = 1e30
                for i in range(vertex_count):
                    off = i * rec_size + pxz_off
                    if off + 5 > len(nodes_bytes):
                        break
                    b0, b1, b2, b3, b4 = nodes_bytes[off : off + 5]
                    packed_xz = b0 | (b1 << 8) | (b2 << 16)
                    packed_y = b3 | (b4 << 8)
                    row = packed_xz // row_length
                    col = packed_xz % row_length
                    nx = row * cell_size + min_x
                    ny = packed_y * inv_65535 + min_y
                    nz = col * cell_size + min_z
                    d2 = (nx - qx) ** 2 + (ny - qy) ** 2 + (nz - qz) ** 2
                    if d2 < best_d2:
                        best_d2 = d2
                        lvid = i
                        node_pos = [round(nx, 4), round(ny, 4), round(nz, 4)]
                dist = round(best_d2 ** 0.5, 4)

    return {
        "level_vertex_id": lvid,
        "game_vertex_id": gvid,
        "gvid_min": gvid_min,
        "gvid_max": gvid_max,
        "node_pos": node_pos,
        "distance": dist,
    }


def _find_spawns_parsed_file(level_name: str, suffix: str) -> Path | None:
    file_key = sanitize_component(
        str(level_name).replace(":", "_"), fallback="l01_escape"
    )
    safe_suffix = sanitize_component(str(suffix), fallback="spawns")
    for base in (STUDIO_DIR / ".studio_cache" / "spawns_parsed", RE_INDEX_DIR / "spawns_parsed"):
        candidate = safe_join(base, f"{file_key}_{safe_suffix}.json")
        if candidate.is_file():
            return candidate
    return None


def _find_smart_script_dirs(level_name: str) -> list[Path]:
    dirs = []
    safe_level = sanitize_component(str(level_name), fallback="l01_escape")
    short_alias = LEVEL_SCRIPT_FOLDER_ALIASES.get(
        safe_level, re.sub(r"^[kl]\d+u?_", "", safe_level)
    )
    for folder in dict.fromkeys([safe_level, sanitize_component(short_alias, fallback=safe_level)]):
        d = safe_join(SCRIPTS_DIR, folder, "smart")
        if d.is_dir():
            dirs.append(d)
    return dirs


def _parse_smart_ltx_file(ltx_path: Path) -> dict[str, Any]:
    raw = ltx_path.read_bytes().decode("cp1251", errors="ignore")
    sections: dict[str, dict[str, str]] = {}
    exclusive_jobs: list[dict[str, str]] = []
    current_sec = None

    for line in raw.splitlines():
        clean = line.split(";")[0].strip()
        if not clean:
            continue
        if clean.startswith("[") and "]" in clean:
            current_sec = clean[1 : clean.index("]")].strip()
            sections.setdefault(current_sec, {})
            continue
        if current_sec is not None:
            if "=" in clean:
                k, v = clean.split("=", 1)
                k, v = k.strip(), v.strip()
                sections[current_sec][k] = v
                if current_sec == "exclusive":
                    exclusive_jobs.append({"job": k, "logic_cfg": v})
            else:
                sections[current_sec][clean] = ""

    st_sec = sections.get("smart_terrain", {})
    respawn_sec_name = st_sec.get("respawn_params", "")
    respawn_Squad_blocks = []
    if respawn_sec_name and respawn_sec_name in sections:
        for sub_sec in sections[respawn_sec_name]:
            if sub_sec in sections:
                respawn_Squad_blocks.append(
                    {
                        "section": sub_sec,
                        "spawn_squads": sections[sub_sec].get("spawn_squads", ""),
                        "spawn_num": sections[sub_sec].get("spawn_num", "1"),
                    }
                )

    return {
        "name": ltx_path.stem,
        "file": str(ltx_path.relative_to(CONFIGS_DIR)) if ltx_path.is_relative_to(CONFIGS_DIR) else str(ltx_path),
        "squad_id": int(st_sec["squad_id"]) if st_sec.get("squad_id", "").isdigit() else st_sec.get("squad_id", 1),
        "max_population": int(st_sec["max_population"]) if st_sec.get("max_population", "").isdigit() else st_sec.get("max_population", 3),
        "respawn_params": respawn_sec_name,
        "respawn_idle": int(st_sec["respawn_idle"]) if st_sec.get("respawn_idle", "").isdigit() else st_sec.get("respawn_idle", 86400),
        "safe_restr": st_sec.get("safe_restr", ""),
        "def_restr": st_sec.get("def_restr", ""),
        "respawn_squad_blocks": respawn_Squad_blocks,
        "exclusive_jobs": exclusive_jobs,
    }


def list_level_smart_terrains(level_name: str = "l01_escape") -> dict[str, Any]:
    """
    Reads existing Smart Terrains and Patrol-Paths of a level from:
    - .studio_cache/spawns_parsed/<level>_spawns.json (or index/spawns_parsed/<level>_spawns.json)
    - <level>_patrols.json
    - .studio_cache/vfs_mount/configs/scripts/<level>/smart/*.ltx
    """
    sp_file = _find_spawns_parsed_file(level_name, "spawns")
    pt_file = _find_spawns_parsed_file(level_name, "patrols")

    spawns = json.loads(sp_file.read_text(encoding="utf-8")) if sp_file else []
    patrols = json.loads(pt_file.read_text(encoding="utf-8")) if pt_file else []

    smart_configs_by_name: dict[str, dict[str, Any]] = {}
    for sdir in _find_smart_script_dirs(level_name):
        for ltx_file in sorted(sdir.glob("*.ltx")):
            parsed_cfg = _parse_smart_ltx_file(ltx_file)
            smart_configs_by_name[parsed_cfg["name"]] = parsed_cfg

    smart_terrains = []
    seen_names = set()
    for sp in spawns:
        sec = sp.get("section") or sp.get("section_name") or ""
        name = sp.get("name") or sp.get("entity_name") or ""
        if sec == "smart_terrain":
            seen_names.add(name)
            cfg_info = smart_configs_by_name.get(name, {})
            # Match patrol paths belonging to this smart terrain
            matched_patrols = [
                p["name"]
                for p in patrols
                if isinstance(p, dict) and p.get("name", "").startswith(name)
            ]
            smart_terrains.append(
                {
                    "name": name,
                    "spawn_id": sp.get("spawn_id", sp.get("idx", -1)),
                    "section": sec,
                    "position": sp.get("position", [0.0, 0.0, 0.0]),
                    "rotation": sp.get("rotation", sp.get("angle", [0.0, 0.0, 0.0])),
                    "level_vertex_id": sp.get("level_vertex_id", sp.get("node_id", 0)),
                    "game_vertex_id": sp.get("game_vertex_id", sp.get("graph_id", 0)),
                    "custom_data": sp.get("custom_data", ""),
                    "squad_id": cfg_info.get("squad_id", 1),
                    "max_population": cfg_info.get("max_population", 3),
                    "respawn_params": cfg_info.get("respawn_params", ""),
                    "respawn_idle": cfg_info.get("respawn_idle", 86400),
                    "respawn_squad_blocks": cfg_info.get("respawn_squad_blocks", []),
                    "exclusive_jobs": cfg_info.get("exclusive_jobs", []),
                    "cfg_file": cfg_info.get("file", ""),
                    "patrol_names": matched_patrols,
                }
            )

    # Also include any smart terrain LTX configs that did not have a direct spawn match
    for cfg_name, cfg_info in smart_configs_by_name.items():
        if cfg_name not in seen_names:
            smart_terrains.append(
                {
                    "name": cfg_name,
                    "spawn_id": -1,
                    "section": "smart_terrain",
                    "position": [0.0, 0.0, 0.0],
                    "rotation": [0.0, 0.0, 0.0],
                    "level_vertex_id": 0,
                    "game_vertex_id": 0,
                    "custom_data": f"[smart_terrain]\ncfg = {cfg_info.get('file', '')}",
                    **cfg_info,
                }
            )

    return {
        "ok": True,
        "level": level_name,
        "total_smart_terrains": len(smart_terrains),
        "total_patrols": len(patrols),
        "total_smart_configs": len(smart_configs_by_name),
        "smart_terrains": smart_terrains,
        "patrols": patrols,
    }


def _normalize_chains(payload: dict[str, Any], smart_name: str, center_pos: list[float]) -> list[dict[str, Any]]:
    """
    Normalizes waypoint chains from payload into a structured list supporting:
    guard_walk, guard_look, patrol_walk, sniper_walk, camp_work.
    """
    raw_chains = payload.get("waypoint_chains") or payload.get("chains") or payload.get("waypoints") or []
    cx, cy, cz = float(center_pos[0]), float(center_pos[1]), float(center_pos[2])

    normalized: list[dict[str, Any]] = []

    if isinstance(raw_chains, dict):
        for role_key, pts in raw_chains.items():
            if isinstance(pts, list):
                normalized.append({"role": role_key, "name": f"{smart_name}_{role_key}", "points": pts})
            elif isinstance(pts, dict):
                normalized.append(
                    {
                        "role": pts.get("role", role_key),
                        "name": pts.get("name", f"{smart_name}_{role_key}"),
                        "points": pts.get("points", []),
                    }
                )
    elif isinstance(raw_chains, list):
        for item in raw_chains:
            if isinstance(item, dict):
                role = item.get("role") or item.get("type") or item.get("chain_type") or item.get("name", "patrol_walk")
                cname = item.get("name") or f"{smart_name}_{role}"
                if not cname.startswith(smart_name) and role in (
                    "guard_walk",
                    "guard_look",
                    "patrol_walk",
                    "sniper_walk",
                    "camp_work",
                ):
                    cname = f"{smart_name}_{role}"
                normalized.append(
                    {
                        "role": role,
                        "name": cname,
                        "points": item.get("points", []),
                        "prior": item.get("prior"),
                        "move_state": item.get("move_state"),
                    }
                )

    # Also check direct top-level keys (`guard_walk`, `guard_look`, `patrol_walk`, `sniper_walk`, `camp_work`)
    for key in ("guard_walk", "guard_look", "patrol_walk", "sniper_walk", "camp_work"):
        if key in payload and not any(c["role"] == key for c in normalized):
            val = payload[key]
            pts = val if isinstance(val, list) else (val.get("points", []) if isinstance(val, dict) else [])
            normalized.append({"role": key, "name": f"{smart_name}_{key}", "points": pts})

    # Default complete 5-chain layout around center_pos if caller passed empty chains
    if not normalized:
        # Defaults are generated by the service, not supplied by the
        # caller.  They are still snapped to the level graph (that is the
        # documented fallback), but they must not be rejected by the
        # caller-position bounds check: a default layout can legitimately
        # extend past a small level.ai box.
        normalized = [
            {
                "role": "guard_walk",
                "name": f"{smart_name}_guard_1_walk",
                "points": [{"name": "wp00", "position": [cx + 3.5, cy, cz + 2.0], "flags": 1}],
                "_generated": True,
            },
            {
                "role": "guard_look",
                "name": f"{smart_name}_guard_1_look",
                "points": [{"name": "look00", "position": [cx + 12.0, cy, cz + 8.0], "flags": 1}],
                "_generated": True,
            },
            {
                "role": "patrol_walk",
                "name": f"{smart_name}_patrol_1_walk",
                "points": [
                    {"name": "wp00", "position": [cx - 6.0, cy, cz - 4.0], "flags": 0},
                    {"name": "wp01", "position": [cx + 6.0, cy, cz - 4.0], "flags": 0},
                    {"name": "wp02", "position": [cx + 6.0, cy, cz + 6.0], "flags": 0},
                ],
                "_generated": True,
            },
            {
                "role": "sniper_walk",
                "name": f"{smart_name}_sniper_1_walk",
                "points": [
                    {"name": "sn00", "position": [cx - 4.0, cy + 1.5, cz + 5.0], "flags": 1},
                    {"name": "sn01", "position": [cx + 18.0, cy, cz + 22.0], "flags": 1},
                ],
                "_generated": True,
            },
            {
                "role": "camp_work",
                "name": f"{smart_name}_camp_work_1",
                "points": [{"name": "camp00", "position": [cx, cy, cz], "flags": 0}],
                "_generated": True,
            },
        ]

    # Chain names/roles land in LTX section headers ([<name>],
    # path_walk = <name>): strip anything that could inject LTX
    # structure (newlines, brackets, '=').
    for chain in normalized:
        chain["role"] = _safe_ltx_name(chain.get("role"), "patrol_walk")
        chain["name"] = _safe_ltx_name(
            chain.get("name"), f"{smart_name}_{chain['role']}"
        )
    return normalized


# Payload validation helpers live in smart_terrain_payload.py.


def _level_position_bounds(
        level_name: str) -> tuple[
            tuple[list[float], list[float]] | None, str | None]:
    """Return the authored LVID box of *level_name*.

    ``(bounds, None)`` when level.ai is mounted and usable,
    ``(None, None)`` when neither level.ai nor game-graph data is
    available (a synthetic design artifact or a completely unmounted
    level: positions cannot be bounds-checked, so the caller skips that
    check), or ``(None, reason)`` when the data is present but cannot be
    used (level.ai missing while the graph has vertices, a malformed
    level.ai, or a game graph with no vertices for the level; emitting
    LVID/GVID 0 would be a silent failure).
    """
    ai_data = _load_level_ai_bytes(level_name)
    if ai_data is None or len(ai_data) < 56:
        if _load_gvid_table().get(level_name):
            return None, (f"level.ai for {level_name!r} not found or "
                          f"unreadable but the game graph has vertices; "
                          f"cannot resolve LVID")
        # Neither source is available (synthetic design artifact or
        # unmounted level): the caller skips the bounds check.
        return None, None
    try:
        (_version, vertex_count, cell_size, factor_y,
         min_x, min_y, min_z, max_x, max_y, max_z) = struct.unpack_from(
            "<IIffffffff", ai_data, 0)
    except struct.error:
        return None, f"level.ai for {level_name!r} has a truncated header"
    if not (
        0 < vertex_count <= 10_000_000
        and all(math.isfinite(v) for v in (
            cell_size, factor_y, min_x, min_y, min_z,
            max_x, max_y, max_z))
        and cell_size > 0
        and factor_y >= 0
        and max_x >= min_x and max_y >= min_y and max_z >= min_z
    ):
        return None, f"level.ai for {level_name!r} has malformed bounds"
    if not (_load_gvid_table().get(level_name) or []):
        return None, (f"game graph has no vertices for {level_name!r}; "
                      f"cannot resolve a GVID")
    return ([min_x, min_y, min_z], [max_x, max_y, max_z]), None


def _position_inside_bounds(
        point: list[float], min_xyz: list[float],
        max_xyz: list[float], tolerance: float = 1.0) -> bool:
    """True when *point* lies inside the level box (1 m tolerance)."""
    return all(
        lo - tolerance <= value <= hi + tolerance
        for value, lo, hi in zip(point, min_xyz, max_xyz))


def generate_smart_terrain_and_waypoints(payload: dict[str, Any]) -> dict[str, Any]:
    """
    Generates a complete S.T.A.L.K.E.R. Anomaly 1.5.3 Smart-Terrain + Gulag-Job + 3D-Waypoint-Chain bundle:
    - Resolves exact LVID (level.ai) and GVID (game_graph_gvids.json) for center_pos and every waypoint.
    - Generates:
      a) configs/scripts/<level>/smart/<smart_name>.ltx ([smart_terrain], squad_id, max_population, [exclusive] jobs)
      b) configs/scripts/<level>/<smart_name>_logic.ltx ([logic@...], [walker@...], [camper@...], [animpoint@...])
      c) Waypoint definitions (SDK 0.7 / all.spawn patrol format + JSON patrol graph) and Lua registration script.
    """
    level_name = sanitize_component(str(payload.get("level_name") or payload.get("level") or "l01_escape").strip(), fallback="l01_escape")
    smart_name = sanitize_component(str(payload.get("smart_name") or payload.get("name") or "esc_smart_terrain_convoy_outpost").strip(), fallback="esc_smart_terrain")
    problems = []
    max_population = coerce_int(payload, "max_population", 5, problems, minimum=0)
    squad_id = coerce_int(payload, "squad_id", 55, problems)
    respawn_idle = coerce_int(payload, "respawn_idle", 86400, problems, minimum=0)
    arrival_dist = coerce_int(payload, "arrive_dist", 45, problems, minimum=0)

    if "center_pos" in payload:
        center_raw = payload["center_pos"]
    elif "position" in payload:
        center_raw = payload["position"]
    else:
        center_raw = [-145.0, -12.0, -110.0]
    center_pos = coerce_vector3(center_raw, problems, "center_pos")

    validate_chains_payload(payload, problems)

    respawn_params = validate_respawn_params(payload, problems)
    if isinstance(respawn_params, str):
        respawn_sec_name = respawn_params.strip() or f"respawn@{smart_name}"
        spawn_subsec = "spawn_stalker@advanced"
        spawn_squads = payload.get("spawn_squads", "stalker_sim_squad_novice, stalker_sim_squad_advanced")
        spawn_num = coerce_int(payload, "spawn_num", 2, problems, minimum=0)
    elif isinstance(respawn_params, dict):
        respawn_sec_name = respawn_params.get("section_name") or f"respawn@{smart_name}"
        spawn_subsec = respawn_params.get("preset") or "spawn_stalker@advanced"
        spawn_squads = respawn_params.get("spawn_squads") or "stalker_sim_squad_novice, stalker_sim_squad_advanced"
        spawn_num = coerce_int(respawn_params, "spawn_num", 2, problems, minimum=0,
                                     label="respawn_params.spawn_num")
        if "respawn_idle" in respawn_params:
            respawn_idle = coerce_int(
                respawn_params, "respawn_idle", respawn_idle, problems, minimum=0,
                label="respawn_params.respawn_idle")
    else:
        respawn_sec_name = f"respawn@{smart_name}"
        spawn_subsec = "spawn_stalker@advanced"
        spawn_squads = "stalker_sim_squad_novice, stalker_sim_squad_advanced"
        spawn_num = 2

    # Reject positions outside the level before resolving them: the
    # resolver always snaps to the nearest vertex, so an out-of-bounds
    # point would otherwise be silently moved and reported ok=True.
    bounds: tuple[list[float], list[float]] | None = None
    if center_pos is not None:
        bounds, bounds_error = _level_position_bounds(level_name)
        if bounds_error is not None:
            problems.append(bounds_error)
        elif (bounds is not None
              and not _position_inside_bounds(center_pos, *bounds)):
            problems.append(
                f"center_pos {center_pos} is outside the bounds of level "
                f"{level_name!r} (x [{bounds[0][0]:.3f}..{bounds[1][0]:.3f}], "
                f"y [{bounds[0][1]:.3f}..{bounds[1][1]:.3f}], "
                f"z [{bounds[0][2]:.3f}..{bounds[1][2]:.3f}]); "
                f"refusing to snap to a vertex")
    if problems:
        return _invalid_payload(problems)

    respawn_sec_name = _safe_ltx_name(respawn_sec_name, f"respawn@{smart_name}")
    spawn_subsec = _safe_ltx_name(spawn_subsec, "spawn_stalker@advanced")
    spawn_squads = sanitize_ltx_value(spawn_squads)

    # Resolve center_pos LVID & GVID
    center_resolved = resolve_lvid_and_gvid(level_name, center_pos)

    # Normalize & resolve all waypoint chains
    chains = _normalize_chains(payload, smart_name, center_pos)

    # Validate every waypoint before resolving/building anything: a malformed
    # point must be a structured 400, not an IndexError/ValueError/TypeError
    # that would surface as HTTP 500 (and never write half a bundle).
    for c_idx, chain in enumerate(chains):
        raw_pts = chain.get("points", [])
        if not isinstance(raw_pts, list):
            problems.append(f"waypoint_chains[{c_idx}].points must be a list")
            continue
        # Defaults synthesised by _normalize_chains are generated layout,
        # not caller positions: skip the caller-bounds check for them
        # (they still get resolved/snapped like any generated chain).
        generated = bool(chain.get("_generated"))
        for p_idx, pt in enumerate(raw_pts):
            label = f"waypoint_chains[{c_idx}].points[{p_idx}]"
            if isinstance(pt, (list, tuple)):
                coords = coerce_vector3(pt, problems, label)
                if (coords is not None and not generated
                        and bounds is not None
                        and not _position_inside_bounds(coords, *bounds)):
                    problems.append(
                        f"{label} {coords} is outside the bounds of level "
                        f"{level_name!r}; refusing to snap to a vertex")
            elif isinstance(pt, dict):
                pos = pt.get("position")
                if pos is None:
                    pos = pt.get("pos")
                if pos is None:
                    if all(key in pt for key in ("x", "y", "z")):
                        pos = [pt["x"], pt["y"], pt["z"]]
                    else:
                        problems.append(
                            f"{label} must provide a position/pos list "
                            f"or x/y/z coordinates")
                        continue
                coords = coerce_vector3(pos, problems, f"{label}.position")
                if (coords is not None and not generated
                        and bounds is not None
                        and not _position_inside_bounds(coords, *bounds)):
                    problems.append(
                        f"{label} {coords} is outside the bounds of level "
                        f"{level_name!r}; refusing to snap to a vertex")
                if "flags" in pt:
                    coerce_int(
                        pt, "flags", 0, problems,
                        label=f"{label}.flags")
            else:
                problems.append(
                    f"{label} must be a coordinate list or an object")
    if problems:
        return _invalid_payload(problems)

    resolved_chains = []
    patrol_json_entries = []
    way_ltx_blocks = []

    for c_idx, chain in enumerate(chains):
        chain.pop("_generated", None)
        role = chain.get("role", "patrol_walk")
        cname = chain.get("name", f"{smart_name}_{role}_{c_idx + 1}")
        raw_pts = chain.get("points", [])
        if not raw_pts:
            raw_pts = [{"name": "wp00", "position": center_pos, "flags": 0}]

        res_pts = []
        edges = []
        for p_idx, pt in enumerate(raw_pts):
            if isinstance(pt, (list, tuple)):
                p_pos = [float(pt[0]), float(pt[1]), float(pt[2])]
                p_name = f"wp{p_idx:02d}|a=patrol"
                p_flags = 0
            else:
                p_pos = pt.get("position") or pt.get("pos") or [pt.get("x", center_pos[0]), pt.get("y", center_pos[1]), pt.get("z", center_pos[2])]
                p_pos = [float(p_pos[0]), float(p_pos[1]), float(p_pos[2])]
                # Waypoint names may carry flags (wp00|a=patrol) but
                # never newlines: name = <value> is a single LTX line.
                p_name = sanitize_ltx_value(pt.get("name") or f"wp{p_idx:02d}")
                p_flags = int(pt.get("flags", 1 if "look" in role or "sniper" in role else 0))

            nav = resolve_lvid_and_gvid(level_name, p_pos)
            pt_obj = {
                "id": p_idx,
                "name": p_name,
                "position": [round(p_pos[0], 4), round(p_pos[1], 4), round(p_pos[2], 4)],
                "snapped_node_pos": nav["node_pos"],
                "lvid": nav["level_vertex_id"],
                "gvid": nav["game_vertex_id"],
                "flags": p_flags,
            }
            res_pts.append(pt_obj)
            if p_idx + 1 < len(raw_pts):
                edges.append({"from": p_idx, "to": p_idx + 1, "probability": 1.0})
            elif len(raw_pts) > 2 and "walk" in role:
                edges.append({"from": p_idx, "to": 0, "probability": 1.0})

        resolved_chains.append(
            {
                "role": role,
                "name": cname,
                "points": res_pts,
                "edges": edges,
            }
        )
        patrol_json_entries.append(
            {
                "name": cname,
                "role": role,
                "points": [
                    {
                        "id": p["id"],
                        "name": p["name"],
                        "position": p["position"],
                        "flags": p["flags"],
                        "lvid": p["lvid"],
                        "gvid": p["gvid"],
                    }
                    for p in res_pts
                ],
                "edges": edges,
            }
        )

        # Build SDK 0.7 / all.spawn compatible .way / LTX representation
        way_lines = [
            f"[{cname}]",
            "points = " + ", ".join("p" + str(p["id"]) for p in res_pts),
        ]
        for p in res_pts:
            links_for_p = [f"p{e['to']}(1)" for e in edges if e["from"] == p["id"]]
            way_lines.extend(
                [
                    f"[p{p['id']}]",
                    f"name = {p['name']}",
                    f"flags = {hex(p['flags'])}",
                    f"position = {p['position'][0]:.4f}, {p['position'][1]:.4f}, {p['position'][2]:.4f}",
                    f"level_vertex_id = {p['lvid']}",
                    f"game_vertex_id = {p['gvid']}",
                ]
            )
            if links_for_p:
                way_lines.append(f"links = {', '.join(links_for_p)}")
        way_ltx_blocks.append("\n".join(way_lines))

    # Build Gulag Jobs & Logic Sections from resolved chains
    logic_rel_path = f"{level_name}\\{smart_name}_logic.ltx"
    exclusive_lines = []
    logic_blocks = [
        "; ============================================================================",
        f"; Smart-Terrain Exclusive Gulag Logic: {smart_name} ({level_name})",
        f"; Center LVID={center_resolved['level_vertex_id']}, GVID={center_resolved['game_vertex_id']}",
        "; ============================================================================",
        "",
    ]

    # Lookup helper for guard_look chain if paired with guard_walk
    look_chains = {c["role"]: c["name"] for c in resolved_chains if "look" in c["role"]}
    default_look_path = look_chains.get("guard_look")

    job_definitions = []
    guard_idx = 0
    patrol_idx = 0
    sniper_idx = 0
    camp_idx = 0

    for c in resolved_chains:
        role = c["role"]
        cname = c["name"]
        first_pt = c["points"][0]

        if role == "guard_look":
            # Look chain is paired with guard_walk or sniper_walk
            continue

        if role == "guard_walk" or role.startswith("guard"):
            guard_idx += 1
            job_sec = f"{smart_name}_guard_{guard_idx}"
            look_path = default_look_path or f"{cname}_look"
            exclusive_lines.append(f"{job_sec} = {logic_rel_path}")
            logic_blocks.extend(
                [
                    f"[logic@{job_sec}]",
                    f"active = walker@{job_sec}",
                    "prior = 110",
                    "",
                    f"[walker@{job_sec}]",
                    f"path_walk = {cname}",
                    f"path_look = {look_path}",
                    "def_state_standing = guard",
                    "def_state_moving = patrol",
                    f"meet = meet@{smart_name}",
                    "",
                ]
            )
            job_definitions.append(
                {
                    "job_section": job_sec,
                    "scheme": "walker",
                    "role": "guard_walk",
                    "prior": 110,
                    "path_walk": cname,
                    "path_look": look_path,
                    "lvid": first_pt["lvid"],
                    "gvid": first_pt["gvid"],
                    "position": first_pt["position"],
                }
            )

        elif role == "sniper_walk" or role.startswith("sniper"):
            sniper_idx += 1
            job_sec = f"{smart_name}_sniper_{sniper_idx}"
            look_path = default_look_path or f"{cname}_look"
            exclusive_lines.append(f"{job_sec} = {logic_rel_path}")
            logic_blocks.extend(
                [
                    f"[logic@{job_sec}]",
                    f"active = camper@{job_sec}",
                    "prior = 120",
                    "",
                    f"[camper@{job_sec}]",
                    f"path_walk = {cname}",
                    f"path_look = {look_path}",
                    "radius = 25",
                    "def_state_moving = sneak",
                    "def_state_campering = hide_na",
                    "def_state_campering_fire = hide_sniper_fire",
                    "sniper = true",
                    "",
                ]
            )
            job_definitions.append(
                {
                    "job_section": job_sec,
                    "scheme": "camper",
                    "role": "sniper_walk",
                    "prior": 120,
                    "path_walk": cname,
                    "path_look": look_path,
                    "lvid": first_pt["lvid"],
                    "gvid": first_pt["gvid"],
                    "position": first_pt["position"],
                }
            )

        elif role == "camp_work" or role.startswith("camp") or role.startswith("animpoint"):
            camp_idx += 1
            job_sec = f"{smart_name}_camp_work_{camp_idx}"
            cover_name = f"{smart_name}_animpoint_kamp{camp_idx}"
            exclusive_lines.append(f"{job_sec} = {logic_rel_path}")
            logic_blocks.extend(
                [
                    f"[logic@{job_sec}]",
                    f"active = animpoint@{job_sec}",
                    "prior = 75",
                    "",
                    f"[animpoint@{job_sec}]",
                    f"cover_name = {cover_name}",
                    "use_camp = true",
                    f"meet = meet@{smart_name}",
                    "",
                ]
            )
            job_definitions.append(
                {
                    "job_section": job_sec,
                    "scheme": "animpoint",
                    "role": "camp_work",
                    "prior": 75,
                    "cover_name": cover_name,
                    "lvid": first_pt["lvid"],
                    "gvid": first_pt["gvid"],
                    "position": first_pt["position"],
                }
            )

        else:
            patrol_idx += 1
            job_sec = f"{smart_name}_patrol_{patrol_idx}"
            exclusive_lines.append(f"{job_sec} = {logic_rel_path}")
            logic_blocks.extend(
                [
                    f"[logic@{job_sec}]",
                    f"active = walker@{job_sec}",
                    "prior = 95",
                    "",
                    f"[walker@{job_sec}]",
                    f"path_walk = {cname}",
                    *([f"path_look = {default_look_path}"] if default_look_path else []),
                    "def_state_moving1 = patrol",
                    "def_state_moving2 = assault",
                    f"meet = meet@{smart_name}",
                    "",
                ]
            )
            job_definitions.append(
                {
                    "job_section": job_sec,
                    "scheme": "walker",
                    "role": "patrol_walk",
                    "prior": 95,
                    "path_walk": cname,
                    "path_look": default_look_path or "",
                    "lvid": first_pt["lvid"],
                    "gvid": first_pt["gvid"],
                    "position": first_pt["position"],
                }
            )

    logic_blocks.extend(
        [
            f"[meet@{smart_name}]",
            "close_anim = nil",
            "close_victim = nil",
            "far_anim = nil",
            "far_victim = nil",
            "close_distance = 0",
            "far_distance = 0",
            "use = true",
            "allow_break = true",
            "meet_on_talking = false",
            "",
        ]
    )

    smart_ltx_lines = [
        "[smart_terrain]",
        f"squad_id = {squad_id}",
        f"max_population = {max_population}",
        f"respawn_params = {respawn_sec_name}",
        f"respawn_idle = {respawn_idle}",
        f"arrive_dist = {arrival_dist}",
        "",
        f"[{respawn_sec_name}]",
        f"{spawn_subsec}",
        "",
        f"[{spawn_subsec}]",
        f"spawn_squads = {spawn_squads}",
        f"spawn_num = {spawn_num}",
        "",
        "[exclusive]",
        *exclusive_lines,
        "",
    ]

    smart_ltx_content = "\n".join(smart_ltx_lines)
    logic_ltx_content = "\n".join(logic_blocks)
    waypoints_ltx_content = "\n\n".join(way_ltx_blocks) + "\n"

    # Build Lua registration & runtime patrol/gulag spawner script
    lua_waypoints_entries = []
    for c in resolved_chains:
        pts_lua = ", ".join(
            f"{{name={json.dumps(p['name'])}, pos={{x={p['position'][0]:.3f}, y={p['position'][1]:.3f}, z={p['position'][2]:.3f}}}, lvid={p['lvid']}, gvid={p['gvid']}, flags={p['flags']}}}"
            for p in c["points"]
        )
        lua_waypoints_entries.append(f"    [{json.dumps(c['name'])}] = {{ role = {json.dumps(c['role'])}, points = {{ {pts_lua} }} }}")

    lua_chains_joined = ",\n".join(lua_waypoints_entries)
    lua_script_content = f"""-- ============================================================================
-- Anomaly 1.5.3 Studio — Smart-Terrain & 3D Waypoint Registration Script
-- Smart Terrain: {smart_name} ({level_name})
-- Center Pos   : ({center_pos[0]:.3f}, {center_pos[1]:.3f}, {center_pos[2]:.3f})
-- Center LVID  : {center_resolved['level_vertex_id']} | Center GVID: {center_resolved['game_vertex_id']}
-- ============================================================================

local SMART_NAME = {json.dumps(smart_name)}
local LEVEL_NAME = {json.dumps(level_name)}
local CENTER_POS = vector():set({center_pos[0]:.3f}, {center_pos[1]:.3f}, {center_pos[2]:.3f})
local CENTER_LVID = {center_resolved['level_vertex_id']}
local CENTER_GVID = {center_resolved['game_vertex_id']}
local MAX_POPULATION = {max_population}

SMART_WAYPOINT_CHAINS = {{
{lua_chains_joined}
}}

function get_smart_terrain_descriptor()
    return {{
        name = SMART_NAME,
        level = LEVEL_NAME,
        lvid = CENTER_LVID,
        gvid = CENTER_GVID,
        max_population = MAX_POPULATION,
        chains = SMART_WAYPOINT_CHAINS,
    }}
end

local function on_game_load()
    if level.name() ~= LEVEL_NAME then return end
    printf("[Anomaly Studio] Registered Smart Terrain %s on %s (LVID=%s, GVID=%s, chains=%s)",
        SMART_NAME, LEVEL_NAME, tostring(CENTER_LVID), tostring(CENTER_GVID), tostring(#SMART_WAYPOINT_CHAINS))
end

function on_game_start()
    RegisterScriptCallback("on_game_load", on_game_load)
end
"""

    smart_rel = f"configs/scripts/{level_name}/smart/{smart_name}.ltx"
    logic_rel = f"configs/scripts/{level_name}/{smart_name}_logic.ltx"
    waypoints_rel = f"configs/scripts/{level_name}/{smart_name}_waypoints.ltx"
    lua_rel = f"scripts/{smart_name}_register.script"

    written_files = []
    if payload.get("write_files", True):
        try:
            export_root = validate_write_target(
                payload.get("output_dir")
                or (STUDIO_DIR / "exports" / f"SmartTerrain_{smart_name}_{level_name}" / "gamedata"),
                allowed_roots=[ROOT], purpose="smart terrain output_dir")
        except WriteTargetError as exc:
            return {"ok": False, "code": "WRITE_TARGET_REJECTED",
                    "error": str(exc), "written_files": []}
        for rel_p, text_content, enc in (
            (smart_rel, smart_ltx_content, "cp1251"),
            (logic_rel, logic_ltx_content, "cp1251"),
            (waypoints_rel, waypoints_ltx_content, "cp1251"),
            (lua_rel, lua_script_content, "utf-8"),
        ):
            target = safe_join(export_root, rel_p)
            atomic_write_bytes(target, text_content.encode(enc, errors="replace"))
            written_files.append(str(target))

        # Also mirror into .studio_cache/vfs_mount/configs/scripts/<level>/smart/ so list_level_smart_terrains sees it
        unpacked_smart = safe_join(UNPACKED_DIR, smart_rel)
        unpacked_logic = safe_join(UNPACKED_DIR, logic_rel)
        atomic_write_bytes(unpacked_smart, smart_ltx_content.encode("cp1251", errors="replace"))
        atomic_write_bytes(unpacked_logic, logic_ltx_content.encode("cp1251", errors="replace"))

    return {
        "ok": True,
        "level_name": level_name,
        "smart_name": smart_name,
        "center_pos": [round(float(center_pos[0]), 4), round(float(center_pos[1]), 4), round(float(center_pos[2]), 4)],
        "center_lvid": center_resolved["level_vertex_id"],
        "center_gvid": center_resolved["game_vertex_id"],
        "gvid_range": [center_resolved["gvid_min"], center_resolved["gvid_max"]],
        "max_population": max_population,
        "squad_id": squad_id,
        "jobs": job_definitions,
        "waypoint_chains": resolved_chains,
        "patrols_json": patrol_json_entries,
        "files": {
            smart_rel: smart_ltx_content,
            logic_rel: logic_ltx_content,
            waypoints_rel: waypoints_ltx_content,
            lua_rel: lua_script_content,
        },
        "smart_ltx_path": smart_rel,
        "logic_ltx_path": logic_rel,
        "waypoints_ltx_path": waypoints_rel,
        "lua_script_path": lua_rel,
        "smart_ltx": smart_ltx_content,
        "logic_ltx": logic_ltx_content,
        "waypoints_ltx": waypoints_ltx_content,
        "lua_script": lua_script_content,
        "written_files": written_files,
    }


def invalidate_smart_terrain_caches() -> None:
    global _GVID_CACHE
    with _CACHE_LOCK:
        _GVID_CACHE = None
        _LEVEL_AI_CACHE.clear()


from cache_registry import register_cache_invalidator as _reg_cache  # noqa: E402
_reg_cache("smart_terrain", invalidate_smart_terrain_caches)
