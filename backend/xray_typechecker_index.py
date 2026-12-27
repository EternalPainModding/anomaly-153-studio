#!/usr/bin/env python3
"""Shared paths, caches and index loaders for the X-Ray mod typechecker."""
from __future__ import annotations

import json
import logging
import re
import sys
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple, Union

sys.path.insert(0, str(Path(__file__).resolve().parent))
from studio_root import get_studio_root  # noqa: E402
from parser_caps import glob_capped, read_text_capped, scan_tree_capped  # noqa: E402
from path_security import PathTraversalError, safe_join, sanitize_component  # noqa: E402

logger = logging.getLogger(__name__)

ROOT_DIR = get_studio_root()
GVID_INDEX_PATH = ROOT_DIR / "index" / "game_graph_gvids.json"
UNPACKED_DIR = ROOT_DIR / ".studio_cache" / "vfs_mount"
UNPACKED_MESHES_DIR = UNPACKED_DIR / "meshes"
UNPACKED_CONFIGS_DIR = UNPACKED_DIR / "configs"
UNPACKED_SCRIPTS_DIR = UNPACKED_DIR / "scripts"

_GVID_CACHE: Optional[Dict[str, Any]] = None
_VANILLA_ENG_STRINGS_CACHE: Optional[Set[str]] = None
_CACHE_LOCK = threading.RLock()


def _contained(base: Path, rel: str) -> Optional[Path]:
    """safe_join that returns None (and logs) instead of raising."""
    try:
        return safe_join(base, rel)
    except PathTraversalError:
        logger.warning("Blocked path escaping %s: %r", base, rel)
        return None


def _resolve_gamedata_dir(gamedata_dir: Union[str, Path]) -> Path:
    """Accepts either a direct `gamedata` path or a parent directory containing `gamedata/`."""
    p = Path(gamedata_dir)
    if p.name != "gamedata" and (p / "gamedata").is_dir():
        return p / "gamedata"
    return p


def _load_gvid_index() -> Dict[str, Any]:
    """Loads and caches `game_graph_gvids.json`."""
    with _CACHE_LOCK:
        return _load_gvid_index_locked()


def _load_gvid_index_locked() -> Dict[str, Any]:
    global _GVID_CACHE
    if _GVID_CACHE is not None:
        return _GVID_CACHE

    candidates = [GVID_INDEX_PATH]
    raw_data: Dict[str, Any] = {"by_level": {}, "vertices": []}
    for cand in candidates:
        if cand.is_file():
            try:
                raw_data = json.loads(read_text_capped(cand, encoding="utf-8") or "{}")
                break
            except Exception:
                logger.debug(
                    "Could not read GVID index %s", cand, exc_info=True
                )

    by_level_ranges: Dict[str, Tuple[int, int]] = {}
    by_level_sets: Dict[str, Set[int]] = {}
    gvid_to_level: Dict[int, str] = {}

    by_level = raw_data.get("by_level", {})
    if isinstance(by_level, dict):
        for lvl, entries in by_level.items():
            gset: Set[int] = set()
            if isinstance(entries, list):
                for item in entries:
                    if isinstance(item, dict) and "gvid" in item:
                        g = int(item["gvid"])
                        gset.add(g)
                        gvid_to_level[g] = lvl
                    elif isinstance(item, int):
                        gset.add(item)
                        gvid_to_level[item] = lvl
            elif isinstance(entries, dict) and "min_gvid" in entries and "max_gvid" in entries:
                mn, mx = int(entries["min_gvid"]), int(entries["max_gvid"])
                gset = set(range(mn, mx + 1))
                for g in gset:
                    gvid_to_level[g] = lvl
            if gset:
                by_level_sets[lvl] = gset
                by_level_ranges[lvl] = (min(gset), max(gset))

    for v in raw_data.get("vertices", []):
        if isinstance(v, dict) and "gvid" in v and "level" in v:
            g = int(v["gvid"])
            lvl = str(v["level"])
            gvid_to_level[g] = lvl
            by_level_sets.setdefault(lvl, set()).add(g)

    for lvl, gset in by_level_sets.items():
        if gset and lvl not in by_level_ranges:
            by_level_ranges[lvl] = (min(gset), max(gset))

    _GVID_CACHE = {
        "by_level_ranges": by_level_ranges,
        "by_level_sets": by_level_sets,
        "gvid_to_level": gvid_to_level,
    }
    return _GVID_CACHE


def _resolve_level_name(level_name: str, by_level_ranges: Dict[str, Tuple[int, int]]) -> str:
    """Resolves either full level name (`l01_escape`) or short name (`escape`)."""
    if level_name in by_level_ranges:
        return level_name
    short = re.sub(r"^[kluy]\d+[u]?_", "", level_name)
    for k in by_level_ranges:
        if k == short or re.sub(r"^[kluy]\d+[u]?_", "", k) == short:
            return k
    return level_name


def _level_short_name(level_name: str) -> str:
    """Converts e.g. `l01_escape` -> `escape`, `k00_marsh` -> `marsh` for `dialogs_<level>.xml`."""
    # The result becomes part of a file name: strip any separators.
    return sanitize_component(
        re.sub(r"^[kluy]\d+[u]?_", "", str(level_name)), fallback="escape"
    )


def _load_vanilla_eng_string_ids() -> Set[str]:
    with _CACHE_LOCK:
        return _load_vanilla_eng_string_ids_locked()


def _load_vanilla_eng_string_ids_locked() -> Set[str]:
    global _VANILLA_ENG_STRINGS_CACHE
    if _VANILLA_ENG_STRINGS_CACHE is not None:
        return _VANILLA_ENG_STRINGS_CACHE
    ids: Set[str] = set()
    eng_dir = UNPACKED_CONFIGS_DIR / "text" / "eng"
    if eng_dir.is_dir():
        rx = re.compile(r'<string\s+id\s*=\s*["\']([^"\']+)["\']')
        for xf in glob_capped(eng_dir, "*.xml"):
            try:
                raw = (read_text_capped(xf, encoding="cp1251") or "")
                ids.update(m.strip() for m in rx.findall(raw))
            except Exception:
                logger.debug(
                    "Could not read vanilla string table %s", xf, exc_info=True
                )
    _VANILLA_ENG_STRINGS_CACHE = ids
    return ids


def invalidate_typechecker_caches() -> None:
    global _GVID_CACHE, _VANILLA_ENG_STRINGS_CACHE
    with _CACHE_LOCK:
        _GVID_CACHE = None
        _VANILLA_ENG_STRINGS_CACHE = None


from cache_registry import register_cache_invalidator as _reg_cache  # noqa: E402
_reg_cache("xray_typechecker", invalidate_typechecker_caches)



from cache_registry import register_cache_invalidator as _reg_cache  # noqa: E402
_reg_cache("xray_typechecker", invalidate_typechecker_caches)
