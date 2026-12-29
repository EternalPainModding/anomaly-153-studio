"""Mounted-data collection and cache for the config index (Paket J).

Extracted from ``config_index_service.py``: the process cache and its
build lock, the VFS/loose/configs readers, the active-project path
resolution and the cached ``config_index()`` orchestration.  Pure
parsing/classification lives in ``config_index_builder.py``; the text
corpus build/completeness logic lives in ``config_index_texts.py``.
"""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import parser_caps
from path_security import is_within, safe_join

from config_index_builder import (
    MAX_CONFIG_FILES,
    MAX_FILE_BYTES,
    MAX_SKIPPED_STORED,
    MAX_TOTAL_BYTES,
    _CORE_ANCHORS,
    _KIND_ANCHORS,
)
from config_index_texts import build_index_from_texts

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Mounted-data collection (LTX overrides > project > loose > VFS), cached
# ---------------------------------------------------------------------------

_CACHE: Dict[str, Any] = {}
_CACHE_LOCK = threading.RLock()
# Serializes full index builds.  Two cold requests used to scan every
# config twice and race the cache publish; a build now runs once and
# waiters reuse its result.  RLock because build helpers never call
# config_index(), but keep re-entrancy safe for future callers.
_BUILD_LOCK = threading.RLock()


def clear_cache() -> None:
    with _CACHE_LOCK:
        _CACHE.clear()


def _vfs_entries_snapshot(vfs: Any) -> Dict[Any, Any]:
    """Copy of the VFS entry table without racing a concurrent rebuild.

    ``_collect_vfs`` and the cache key used to iterate the live dict
    directly; while another thread called ``vfs.build_index()`` (hot
    reload / settings save), that could raise RuntimeError/KeyError or
    index a torn table.  Prefer the VFS's own locked snapshot and fall
    back to its lock for simple test doubles.
    """
    snapshot = getattr(vfs, "entries_snapshot", None)
    if callable(snapshot):
        try:
            got = snapshot()
            if isinstance(got, dict):
                return got
        except Exception:
            logger.warning("VFS entries_snapshot failed; using raw entries",
                           exc_info=True)
    lock = getattr(vfs, "_lock", None)
    if lock is not None:
        with lock:
            entries = getattr(vfs, "entries", {}) or {}
            return dict(entries) if isinstance(entries, dict) else {}
    entries = getattr(vfs, "entries", {}) or {}
    return dict(entries) if isinstance(entries, dict) else {}


def _note_skipped(skipped: List[str], counter: List[int],
                  message: str) -> None:
    """Exact skipped count, bounded stored names (fuzz cap)."""
    counter[0] += 1
    if len(skipped) < MAX_SKIPPED_STORED:
        skipped.append(message)


def _collect_loose(root: Path, origin: str,
                   texts: Dict[str, str], origins: Dict[str, str],
                   skipped: List[str], budget: List[int],
                   skipped_counter: Optional[List[int]] = None) -> None:
    """Read configs/** (+ scripts/*.script) under a gamedata root."""
    if skipped_counter is None:
        skipped_counter = [len(skipped)]
    if not root.is_dir():
        return
    candidates: List[Tuple[str, Path]] = []
    for sub, pattern in (("configs", "*.ltx"), ("configs", "*.xml"),
                         ("scripts", "*.script")):
        base = root / sub
        if not base.is_dir():
            continue
        for path in parser_caps.glob_capped(
                base, pattern, recursive=True,
                limit=MAX_CONFIG_FILES):
            rel = path.relative_to(root).as_posix()
            if sub == "configs":
                rel = rel[len("configs/"):]
            candidates.append((rel, path))
    for rel, path in sorted(candidates):
        if rel in texts:
            continue  # shadowed by a higher-priority origin
        if len(texts) >= MAX_CONFIG_FILES or budget[0] <= 0:
            _note_skipped(skipped, skipped_counter,
                          f"{rel} (index file/byte cap)")
            continue
        if not is_within(path, root):
            _note_skipped(skipped, skipped_counter,
                          f"{rel} (escapes gamedata root)")
            continue
        text = parser_caps.read_text_capped(
            path, max_bytes=min(MAX_FILE_BYTES, budget[0]))
        if text is None:
            _note_skipped(skipped, skipped_counter, rel)
            continue
        budget[0] -= len(text.encode("utf-8", "ignore"))
        texts[rel] = text
        origins[rel] = origin


def _priority_vfs_config_keys(vfs: Any,
                              entries: Optional[Dict[Any, Any]] = None) -> List[str]:
    """Core vanilla anchors first so completeness is honest on full mounts."""
    keys: List[str] = []
    for anchor in _CORE_ANCHORS:
        keys.append(f"configs/{anchor}")
    for kind_anchors in _KIND_ANCHORS.values():
        for anchor in kind_anchors:
            keys.append(f"configs/{anchor}")
    if entries is None:
        entries = _vfs_entries_snapshot(vfs)
    present = {k for k in keys if k in entries}
    return sorted(present)


def _collect_vfs(vfs: Any, texts: Dict[str, str],
                 origins: Dict[str, str], skipped: List[str],
                 budget: List[int],
                 skipped_counter: Optional[List[int]] = None,
                 only_keys: Optional[List[str]] = None,
                 entries: Optional[Dict[Any, Any]] = None) -> None:
    if skipped_counter is None:
        skipped_counter = [len(skipped)]
    if entries is None:
        entries = _vfs_entries_snapshot(vfs)
    if not isinstance(entries, dict):
        _note_skipped(skipped, skipped_counter,
                      "VFS entry table is not an object")
        return
    if only_keys is not None:
        vfs_keys = [k for k in only_keys if k in entries]
    else:
        vfs_keys = sorted(k for k in entries if isinstance(k, str))
    for key in vfs_keys:
        if key.startswith("configs/") and \
                key.endswith((".ltx", ".xml")):
            rel = key[len("configs/"):]
        elif key.startswith("scripts/") and key.endswith(".script"):
            rel = key
        else:
            continue
        if rel in texts:
            continue
        entry = entries[key]
        try:
            size = int(getattr(entry, "size_real", 0) or 0)
        except (TypeError, ValueError):
            size = MAX_FILE_BYTES + 1  # unreadable size: skip honestly
        if size < 0:
            size = MAX_FILE_BYTES + 1
        if len(texts) >= MAX_CONFIG_FILES or budget[0] <= 0 or \
                size > MAX_FILE_BYTES or size > budget[0]:
            _note_skipped(skipped, skipped_counter,
                          f"{rel} (index file/byte cap)")
            continue
        try:
            raw = vfs.read_bytes(key)
        except Exception:
            logger.warning("config index: cannot read VFS %s", key,
                           exc_info=True)
            _note_skipped(skipped, skipped_counter, rel)
            continue
        if not isinstance(raw, (bytes, bytearray)) \
                or len(raw) > MAX_FILE_BYTES:
            _note_skipped(skipped, skipped_counter, rel)
            continue
        budget[0] -= len(raw)
        try:
            texts[rel] = raw.decode("utf-8")
        except UnicodeDecodeError:
            texts[rel] = raw.decode("cp1251", errors="replace")
        origins[rel] = "vfs"


def _active_project_dir() -> Optional[Path]:
    try:
        import settings_service
        from studio_root import get_studio_root
        active = settings_service.load_settings().get(
            "active_project") or "default"
        return safe_join(get_studio_root() / "projects", active)
    except Exception:
        logger.warning("config index: project dir unresolved",
                       exc_info=True)
        return None


def _project_gamedata() -> Optional[Path]:
    base = _active_project_dir()
    if base is None:
        return None
    root = base / "gamedata"
    return root if root.is_dir() else None


def _project_ltx_overrides() -> Optional[Path]:
    """LTX-editor overrides root (gamedata-shaped: configs/ inside).

    Paket X: highest index priority, mirroring the export bundle
    where an explicit LTX edit wins over generated/existing files.
    """
    base = _active_project_dir()
    if base is None:
        return None
    root = base / "ltx_overrides"
    return root if root.is_dir() else None


def config_index(force: bool = False,
                 include_project: bool = True) -> Dict[str, Any]:
    """Cached index over the currently mounted data.

    Cache key: anomaly path + VFS generation/entry count + loose and
    project config mtimes are *not* tracked file-by-file (that would
    be the scan itself); the cache lives for the process and is
    cleared by hot reload / clear_cache().  A changed mount path or
    VFS rescan rebuilds.
    """
    import db0_vfs
    with _BUILD_LOCK:
        vfs = db0_vfs.get_global_vfs()
        project = _project_gamedata() if include_project else None
        overrides = _project_ltx_overrides() if include_project else None
        entries = _vfs_entries_snapshot(vfs)
        key = (vfs.anomaly_path, getattr(vfs, "_generation", 0),
               len(entries),
               str(project) if project else "",
               str(overrides) if overrides else "", include_project)
        with _CACHE_LOCK:
            if not force and _CACHE.get("key") == key and \
                    _CACHE.get("index") is not None:
                return _CACHE["index"]
        t0 = time.time()
        texts: Dict[str, str] = {}
        origins: Dict[str, str] = {}
        skipped: List[str] = []
        skipped_counter = [0]
        budget = [MAX_TOTAL_BYTES]
        if overrides is not None:
            _collect_loose(overrides, "project_override", texts,
                           origins, skipped, budget, skipped_counter)
        if project is not None:
            _collect_loose(project, "project", texts, origins, skipped,
                           budget, skipped_counter)
        if vfs.anomaly_path:
            _collect_loose(Path(vfs.anomaly_path) / "gamedata", "loose",
                           texts, origins, skipped, budget,
                           skipped_counter)
        # Always read vanilla anchor configs before the bulk VFS walk so a
        # full Anomaly install is not mislabeled addon/partial when the file
        # cap is hit mid-scan.
        _collect_vfs(
            vfs, texts, origins, skipped, budget, skipped_counter,
            only_keys=_priority_vfs_config_keys(vfs, entries),
            entries=entries,
        )
        _collect_vfs(vfs, texts, origins, skipped, budget,
                     skipped_counter, entries=entries)
        index = build_index_from_texts(
            texts, origins, skipped,
            skipped_total=skipped_counter[0])
        index["anomaly_path"] = vfs.anomaly_path
        index["build_ms"] = round((time.time() - t0) * 1000.0, 1)
        with _CACHE_LOCK:
            _CACHE["key"] = key
            _CACHE["index"] = index
        return index
