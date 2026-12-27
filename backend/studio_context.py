"""Shared studio context: paths, local-API security constants, indexes.

Extracted verbatim from server.py (Phase 1 backend split).  This module is
the canonical home of these values; server.py re-exports them so existing
imports (``server.ROOT``, ``server.SESSION_TOKEN``, ...) keep working.
Importing it performs the same boot work server.py used to do inline:
creating the texture cache dir, minting the session token, loading the
level/spawn indexes and building the OGF/LTX lists from the .db0 VFS TOC.

Phase 1.6: that boot work is failure-tolerant. A missing/corrupt index
file, an unwritable cache dir or a VFS that fails to build must degrade
to empty indexes with a logged warning, never crash the import (and
with it every tool/test that touches the server module).
"""
from __future__ import annotations

import json
import logging
import os
import secrets
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from studio_root import get_studio_root  # noqa: E402
import db0_vfs  # noqa: E402
from path_security import (  # noqa: E402
    PathTraversalError,
    safe_join,
    sanitize_component,
)

ROOT = get_studio_root()
INDEX_DIR = ROOT / "index"
UNPACKED_DIR = ROOT / ".studio_cache" / "vfs_mount"
ADDONS_DIR = ROOT / "addons"
STUDIO_DIR = ROOT
FRONTEND_DIR = STUDIO_DIR / "frontend"
TEXTURE_CACHE_DIR = STUDIO_DIR / "_tex_cache"
logger = logging.getLogger(__name__)
try:
    TEXTURE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
except OSError:
    logger.warning("Texture cache dir %s not creatable", TEXTURE_CACHE_DIR,
                   exc_info=True)

# --- Local API security (Phase 0) -------------------------------------------
# The web UI and the API share one origin on 127.0.0.1.  A random per-start
# session token is handed to the UI as an HttpOnly SameSite=Strict cookie
# when index.html is served; every /api/* request must present it (cookie
# or X-Studio-Token header).  Together with the Host allowlist, the Origin
# check on POST and the removal of CORS wildcards, this stops arbitrary
# websites in the user's browser from reading or driving the local API.
# ANOMALY_STUDIO_TOKEN pins the token (tests / scripted local use).
SESSION_TOKEN = os.environ.get("ANOMALY_STUDIO_TOKEN") or secrets.token_urlsafe(32)
TOKEN_COOKIE = "anomaly_studio_token"
MAX_BODY_BYTES = 64 * 1024 * 1024  # generous for base64 OGF/heightmap uploads
# QA/debug endpoints (thread-blocking holds, browser report file, debug
# console exec) are off unless explicitly enabled for local QA runs.
QA_ENABLED = os.environ.get("ANOMALY_STUDIO_QA", "") == "1"
# Features whose backend modules are not part of this repository.  Their
# routes stay registered so the UI gets a clear 503 instead of a crash.
UNAVAILABLE_FEATURES = {
    "landscape", "sdk07", "xrai_navmesh", "static_prop_placer",
    "hom_snd_env", "ogf_actor_editor", "dds_thm_pipeline",
    "all_spawn_compiler", "xr_binary_compiler", "level_5layer_patcher",
    "alao_lua_optimizer", "navmesh_cform_sync",
}

def _load_levels_index(index_dir: Path = INDEX_DIR) -> list:
    """Pre-built master level index as a list of level dicts.

    The shipped index files are JSON lists; dict shapes ({"levels": [...]})
    are normalized too.  [] (with warning) if missing/corrupt -- never
    a dict, because merged_levels_summary() iterates level entries."""
    for name in ("levels_index_anomaly153.json", "levels_index.json"):
        candidate = index_dir / name
        if not candidate.is_file():
            continue
        try:
            data = json.loads(candidate.read_text(encoding="utf-8"))
        except Exception:
            logger.warning("Levels index %s unreadable, trying fallback",
                           candidate, exc_info=True)
            continue
        if isinstance(data, list):
            return [e for e in data if isinstance(e, dict)]
        if isinstance(data, dict):
            levels = data.get("levels")
            if isinstance(levels, list):
                return [e for e in levels if isinstance(e, dict)]
            if isinstance(levels, dict):
                return [e for e in levels.values() if isinstance(e, dict)]
        logger.warning("Levels index %s has unexpected shape %s",
                       candidate, type(data).__name__)
    logger.warning("No usable levels index in %s; starting with none", index_dir)
    return []


LEVELS_BY_ADDON = {"anomaly153": _load_levels_index()}
LEVELS_SUMMARY = LEVELS_BY_ADDON["anomaly153"]
SPAWNS_PARSED_DIR = INDEX_DIR / "spawns_parsed" if (INDEX_DIR / "spawns_parsed").is_dir() else (STUDIO_DIR / ".studio_cache" / "spawns_parsed")
SPAWNS_CACHE_DIR = STUDIO_DIR / ".studio_cache" / "spawns_parsed"


def _load_spawns_summary() -> dict:
    for p in (SPAWNS_PARSED_DIR / "_summary.json", SPAWNS_CACHE_DIR / "_summary.json"):
        if p.is_file():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(data, dict) and isinstance(data.get("levels"), dict):
                    return data
            except Exception:
                logger.warning("Spawns summary %s unreadable", p, exc_info=True)
    # Build summary dynamically from *_spawns.json if _summary.json is missing
    levels_map = {}
    total_sp = 0
    truncated_files = 0
    for d in (SPAWNS_PARSED_DIR, SPAWNS_CACHE_DIR):
        if d.is_dir():
            # Paket AS: the 512-file cap was silent -- levels past
            # it simply vanished from the summary counts.
            spawn_files = sorted(d.glob("*_spawns.json"))
            if len(spawn_files) > 512:
                truncated_files += len(spawn_files) - 512
                logger.warning(
                    "Spawns summary: %d *_spawns.json in %s, only "
                    "first 512 counted", len(spawn_files), d)
            for fp in spawn_files[:512]:
                lvl_key = fp.name[:-len("_spawns.json")]
                if lvl_key not in levels_map:
                    try:
                        arr = json.loads(fp.read_text(encoding="utf-8"))
                        if isinstance(arr, list):
                            cnt = len(arr)
                        else:
                            # Paket AQ: non-list read as 0 spawns
                            # silently; name it in the log.
                            logger.warning(
                                "Spawns file %s is not a list; "
                                "counted as 0", fp)
                            cnt = 0
                    except Exception:
                        logger.warning(
                            "Spawns file %s unreadable; counted as 0",
                            fp, exc_info=True)
                        cnt = 0
                    levels_map[lvl_key] = {"spawns": cnt}
                    total_sp += cnt
    out = {"total_spawns": total_sp, "levels": levels_map}
    if truncated_files:
        out["truncated_files"] = truncated_files
    return out


SPAWNS_SUMMARY = _load_spawns_summary()


def _contained(base: Path, rel: str):
    """safe_join that returns None instead of raising (read-path lookups)."""
    try:
        return safe_join(base, rel)
    except (PathTraversalError, ValueError):
        return None


def resolve_level_dir(level_name: str, addon_id: str = None) -> Path:
    """Resolve a level directory from S.T.A.L.K.E.R. Anomaly 1.5.3 (on-demand mounted from packed .db0)."""
    level_name = str(level_name or "")
    if ":" in level_name:
        _, level_name = level_name.split(":", 1)
    level_name = sanitize_component(level_name, fallback="l01_escape")
    try:
        db0_vfs.ensure_vfs_level(level_name)
    except Exception:
        # Never swallow silently: a failed mount used to surface only
        # as an unexplained 404 for every level file (Promzone).
        logger.exception("ensure_vfs_level failed for %s", level_name)
    return safe_join(UNPACKED_DIR, "levels", level_name)

# Build fast OGF & LTX file lists directly from packed .db0 VFS TOC index.
# A VFS build failure at import time degrades to empty lists; the lists
# are rebuilt on settings save / hot reload in the running server.
try:
    _BOOT_VFS = db0_vfs.get_global_vfs()
    _BOOT_VFS_ENTRIES = _BOOT_VFS.entries
except Exception:
    logger.warning("Boot VFS unavailable; OGF/LTX lists start empty",
                   exc_info=True)
    _BOOT_VFS = None
    _BOOT_VFS_ENTRIES = {}
OGF_FILES = sorted(
    k[len("meshes/"):]
    for k in _BOOT_VFS_ENTRIES.keys()
    if k.startswith("meshes/") and k.endswith(".ogf")
)
LTX_FILES = sorted(
    k[len("configs/"):]
    for k in _BOOT_VFS_ENTRIES.keys()
    if k.startswith("configs/") and k.endswith(".ltx")
)


def merged_levels_summary():
    """Static base-level index merged with levels actually present.

    The shipped index knows only the 34 base levels; addon levels in
    ``db/mods/*.db0`` or loose ``gamedata/levels/`` (New Levels:
    promzona, collaider, grimwood, poselok_ug, bunker_a1) never
    appeared in the UI and could not be selected.  Static entries get
    an honest ``available`` flag for the current installation.
    """
    try:
        discovered = {d["level"]: d for d in db0_vfs.discover_levels()}
    except Exception:
        logger.exception("discover_levels failed")
        discovered = {}
    merged = []
    seen = set()
    for entry in LEVELS_SUMMARY:
        name = str(entry.get("level", "")).lower()
        seen.add(name)
        merged.append(
            dict(entry, available=name in discovered,
                 sources=discovered.get(name, {}).get("sources", []))
        )
    for name in sorted(discovered):
        if name not in seen:
            merged.append(
                {"level": name, "addon": "anomaly153", "available": True,
                 "discovered": True,
                 "sources": discovered[name].get("sources", [])}
            )
    return merged


# Loose level-file markers that make an unpacked / hermetic installation
# count as mounted even when there are no packed .db0 archives.
_LOOSE_LEVEL_MARKERS = ("level.cform", "level.ai", "level.geom", "level")


def _mounted_db0_vfs_has_game_data() -> bool:
    """True when packed .db0 archives are indexed with a non-empty VFS,
    or when loose gamedata (hermetic fixture / unpacked install) is present.

    The hermetic E2E fixture ships loose ``gamedata/levels/l01_escape`` with
    no .db0 archives, so the archive-only gate previously reported the
    installation as unmounted and the level never loaded.
    """
    try:
        vfs = db0_vfs.get_global_vfs()
        archives = int(getattr(vfs, "total_archives", 0) or 0)
        entries = getattr(vfs, "entries", None) or {}
        if archives > 0 and len(entries) > 0:
            return True
        anomaly_path = getattr(vfs, "anomaly_path", "") or ""
        if anomaly_path:
            loose_root = Path(anomaly_path) / "gamedata" / "levels"
            if loose_root.is_dir():
                for child in loose_root.iterdir():
                    if child.is_dir() and not child.is_symlink():
                        if any((child / m).is_file() for m in _LOOSE_LEVEL_MARKERS):
                            return True
    except Exception:
        logger.warning("Could not read global .db0 VFS for addons status",
                       exc_info=True)
    return False


def get_addons_status():
    """Return S.T.A.L.K.E.R. Anomaly 1.5.3 installation status."""
    vfs_ready = _mounted_db0_vfs_has_game_data()
    return [
        {
            "id": "anomaly153",
            "name": "S.T.A.L.K.E.R. Anomaly 1.5.3",
            "type": "base",
            "path": str(UNPACKED_DIR),
            "ready": vfs_ready,
            "levels_count": len(LEVELS_SUMMARY) if vfs_ready else 0,
            "ogf_count": len(OGF_FILES) if vfs_ready else 0,
            "ltx_count": len(LTX_FILES) if vfs_ready else 0,
        }
    ]


def refresh_file_indexes() -> None:
    """Rebuild OGF/LTX lists + spawn/level summaries in place (B17).

    In-place mutation matters: server.py imported these objects by
    reference, so rebinding here would leave the server serving the
    stale lists.  Reads only the already-built VFS TOC dict and the
    index JSON files -- no archive rescan (performance: invalidation
    must stay cheap; the expensive VFS rebuild happens once in
    reload_global_vfs, not per cache)."""
    vfs = db0_vfs.global_vfs_snapshot()
    if vfs is None:
        vfs = db0_vfs.get_global_vfs()
    snap = getattr(vfs, "entries_snapshot", None)
    entries = snap() if callable(snap) else dict(vfs.entries)
    ogf = sorted(
        k[len("meshes/"):]
        for k in entries
        if k.startswith("meshes/") and k.endswith(".ogf")
    )
    ltx = sorted(
        k[len("configs/"):]
        for k in entries
        if k.startswith("configs/") and k.endswith(".ltx")
    )
    OGF_FILES[:] = ogf
    LTX_FILES[:] = ltx
    summary = _load_spawns_summary()
    SPAWNS_SUMMARY.clear()
    SPAWNS_SUMMARY.update(summary)
    levels = _load_levels_index()
    if levels:
        LEVELS_BY_ADDON["anomaly153"] = levels
        LEVELS_SUMMARY[:] = levels
    # Empty result keeps previous levels rather than emptying the UI.


from cache_registry import register_cache_invalidator as _reg_cache  # noqa: E402
_reg_cache("studio_file_indexes", refresh_file_indexes)
