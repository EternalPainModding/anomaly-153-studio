#!/usr/bin/env python3
"""Loose gamedata level discovery helpers for the .db0 VFS."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from db0_vfs_core import AnomalyDb0VFS
from path_security import PathTraversalError, is_within, safe_join

def _loose_gamedata_file(vfs: AnomalyDb0VFS, norm: str) -> Optional[Path]:
    """Loose ``<anomaly>/gamedata/<norm>`` file, contained, or None.

    Addons such as New Levels ship part of their data loose next to
    ``db/mods/*.db0`` (e.g. ``gamedata/levels/bunker_a1`` exists only
    loose).  The VFS index only covers packed archives, so without
    this fallback those levels/textures were invisible to the studio
    even though the game loads them.
    """
    if not vfs.anomaly_path or not norm or norm.endswith("/"):
        return None
    base = Path(vfs.anomaly_path) / "gamedata"
    if not base.is_dir():
        return None
    try:
        cand = safe_join(base, norm)
    except PathTraversalError:
        return None
    if cand.is_file() and is_within(cand, base):
        return cand
    return None


_LEVEL_MARKERS = ("level", "level.cform", "level.ai", "level.geom")


def _default_vfs() -> AnomalyDb0VFS:
    # Lazy import avoids a cycle with the mount module that owns the
    # global VFS singleton while this module stays import-safe on its own.
    from db0_mount import get_global_vfs
    return get_global_vfs()


def loose_level_dirs(vfs: Optional[AnomalyDb0VFS] = None) -> List[Path]:
    """Level directories present loose under ``gamedata/levels``.

    Addon levels ship loose next to packed archives (or instead of them in an
    unpacked / hermetic installation); a level counts when at least one core
    level marker file exists in its directory.
    """
    if vfs is None:
        vfs = _default_vfs()
    if not vfs.anomaly_path:
        return []
    loose_root = Path(vfs.anomaly_path) / "gamedata" / "levels"
    found: List[Path] = []
    if not loose_root.is_dir():
        return found
    for child in sorted(loose_root.iterdir()):
        if not child.is_dir() or child.is_symlink():
            continue
        if any((child / m).is_file() for m in _LEVEL_MARKERS):
            found.append(child)
    return found


def discover_levels(
    vfs: Optional[AnomalyDb0VFS] = None,
) -> List[Dict[str, Any]]:
    """Levels actually present in the mounted installation.

    The shipped ``levels_index_*.json`` only knows the 34 base levels;
    addon levels from ``db/mods/*.db0`` (Promzone & co.) or loose
    ``gamedata/levels/`` never appeared in the level list and could
    not be selected at all.  A level counts as present when at least
    one core level file exists packed or loose.
    """
    if vfs is None:
        vfs = _default_vfs()
    found: Dict[str, set] = {}
    with vfs._lock:
        vfs._derived_indexes()
        level_map = dict(vfs._level_map)
    for name, items in level_map.items():
        if any(k.rsplit("/", 1)[-1] in _LEVEL_MARKERS and k.count("/") == 2
               for k, _e in items):
            found.setdefault(name, set()).add("db0")
    for child in loose_level_dirs(vfs):
        found.setdefault(child.name.lower(), set()).add("loose")
    return [
        {"level": name, "sources": sorted(found[name])}
        for name in sorted(found)
    ]
