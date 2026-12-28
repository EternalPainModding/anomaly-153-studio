#!/usr/bin/env python3
"""Indexed .db0 virtual file system (VFS) over packed Anomaly archives."""
from __future__ import annotations

import glob
import json
import logging
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from atomic_io import atomic_write_text
from db0_limits import MAX_VFS_ENTRIES
from db0_paths import CACHE_DIR
from db0_toc import (
    Db0Entry,
    extract_db0_entry,
    normalize_vfs_path,
    read_db0_toc,
)
from path_security import PathTraversalError, safe_join

logger = logging.getLogger(__name__)

_DB0_NAME_RE = re.compile(r"^.+\.db\d+$", re.IGNORECASE)


def is_db0_archive_path(path: Any) -> bool:
    """True only for real Anomaly archive names such as ``configs.db0``.

    The old ``*.db*`` glob also indexed ``foo.db0.tmp``, ``x.dbx`` and
    backups.  Require a numeric archive suffix and a regular file."""
    name = Path(path).name
    if not name or name.startswith(".") or not _DB0_NAME_RE.match(name):
        return False
    try:
        return Path(path).is_file()
    except OSError:
        return False

class AnomalyDb0VFS:
    """
    High-speed indexed VFS over all packed Anomaly `.db0` archives + project overrides.
    Never touches or requires any `unpacked/` folder.
    """

    def __init__(self, anomaly_path: str, mo2_path: str = "", log_fn: Optional[Callable[[str, str, str], None]] = None):
        self.anomaly_path = anomaly_path
        self.mo2_path = mo2_path
        self.log_fn = log_fn
        self.entries: Dict[str, Db0Entry] = {}
        self.archive_counts: Dict[str, int] = {}
        self.total_archives = 0
        self.scan_ms = 0.0
        self._text_cache: Dict[str, str] = {}
        # Derived lookup indexes (level -> entries, texture suffix ->
        # entry), built lazily once per index generation.  Without
        # them ensure_vfs_level() and the texture fallback scanned
        # every VFS entry per call: at vanilla scale (~100k entries)
        # one texture miss cost ~19 ms, so an atlas build with 256
        # mostly-missing textures burned ~5 s on pure scanning.
        self._generation = 0
        self._derived_key: Optional[Tuple[int, int]] = None
        self._level_map: Dict[str, List[Tuple[str, Db0Entry]]] = {}
        self._tex_suffix_map: Dict[str, str] = {}
        self._archive_sig: list = []
        # Guards entries/archive_counts/_text_cache.  RLock because
        # read_text() re-enters via read_bytes() on the same thread.
        self._lock = threading.RLock()

    def _log(self, level: str, msg_en: str, msg_ru: str = "") -> None:
        if self.log_fn:
            self.log_fn(level, msg_en, msg_ru or msg_en)

    def build_index(self, force_rescan: bool = False) -> Dict[str, Any]:
        # Serialize index rebuilds; readers snapshot entries under the
        # same lock and decompress outside it.
        with self._lock:
            return self._build_index_locked(force_rescan=force_rescan)

    def _build_index_locked(self, force_rescan: bool = False) -> Dict[str, Any]:
        t0 = time.time()
        self.entries.clear()
        self.archive_counts.clear()
        self._text_cache.clear()
        self._generation += 1
        self._derived_key = None

        from settings_service import _normalize_anomaly_root
        if self.anomaly_path:
            self.anomaly_path = _normalize_anomaly_root(self.anomaly_path)
        anom_root = Path(self.anomaly_path) if self.anomaly_path else Path("")
        db_dir = anom_root / "db"
        mods_dir = anom_root / "mods"
        if not self.anomaly_path or (
            not db_dir.is_dir()
            and not any(is_db0_archive_path(p)
                        for p in anom_root.glob("*.db*"))
            and not (anom_root / "gamedata").is_dir()
        ):
            self._log(
                "ERROR",
                f"Anomaly db/ directory not found at: {db_dir}",
                f"Папка db/ Anomaly не найдена по пути: {db_dir}",
            )
            return {"ok": False, "archives": 0, "files": 0}

        # Collect archives in Anomaly load priority order: db/** (or direct *.db*) then mods/**
        if db_dir.is_dir():
            db_files = sorted(
                p for p in glob.glob(str(db_dir / "**" / "*.db*"), recursive=True)
                if is_db0_archive_path(p))
        else:
            db_files = sorted(
                p for p in glob.glob(str(anom_root / "**" / "*.db*"), recursive=True)
                if is_db0_archive_path(p))
        if mods_dir.is_dir():
            db_files.extend(sorted(
                p for p in glob.glob(str(mods_dir / "**" / "*.db*"), recursive=True)
                if is_db0_archive_path(p)))

        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        cache_file = CACHE_DIR / "db0_vfs_index.json"

        # Check fast signature cache
        sig = [(p, os.path.getsize(p), os.stat(p).st_mtime_ns) for p in db_files if os.path.isfile(p)]
        self._archive_sig = sig
        if sig and not force_rescan and cache_file.is_file():
            try:
                cached = json.loads(cache_file.read_text(encoding="utf-8"))
                if cached.get("sig") == [list(x) for x in sig]:
                    for item in cached.get("entries", [])[:MAX_VFS_ENTRIES]:
                        e = Db0Entry(*item)
                        # Caches written before directory entries were
                        # filtered still contain them; never resurrect
                        # a "levels/<name>/" pseudo-file from cache.
                        if not e.vfs_path or e.vfs_path.endswith("/"):
                            continue
                        self.entries[e.vfs_path] = e
                    self.archive_counts = cached.get("archive_counts", {})
                    self.total_archives = len(sig)
                    self.scan_ms = round((time.time() - t0) * 1000.0, 1)
                    self._log(
                        "INFO",
                        f"Loaded .db0 VFS index from cache: {len(self.entries)} files across {self.total_archives} packed .db0 archives ({self.scan_ms} ms, 0 unpacked dependencies).",
                        f"Индекс .db0 VFS загружен из кэша: {len(self.entries)} файлов в {self.total_archives} архивах .db0 ({self.scan_ms} мс, без папки unpacked).",
                    )
                    return {"ok": True, "archives": self.total_archives, "files": len(self.entries), "scan_ms": self.scan_ms, "cached": True}
            except Exception:
                logger.warning(
                    "VFS index cache %s unreadable, rescanning archives",
                    cache_file, exc_info=True,
                )

        for p in db_files:
            if not os.path.isfile(p):
                continue
            ents = read_db0_toc(p)
            self.archive_counts[os.path.basename(p)] = len(ents)
            for e in ents:
                # Zero-byte files are real entries: exists()/read
                # must not pretend they are missing.
                if len(self.entries) >= MAX_VFS_ENTRIES and e.vfs_path not in self.entries:
                    logger.warning("VFS entry cap (%d) reached", MAX_VFS_ENTRIES)
                    break
                self.entries[e.vfs_path] = e

        self.total_archives = len(sig)
        self.scan_ms = round((time.time() - t0) * 1000.0, 1)

        try:
            serializable = [
                [e.vfs_path, e.archive_path, e.offset, e.size_real, e.size_compr, e.crc, e.prefix]
                for e in self.entries.values()
            ]
            atomic_write_text(
                cache_file,
                json.dumps({"sig": [list(x) for x in sig], "archive_counts": self.archive_counts, "entries": serializable}),
                encoding="utf-8",
            )
        except Exception:
            logger.warning(
                "Could not write VFS index cache %s", cache_file, exc_info=True
            )

        self._log(
            "INFO",
            f"Indexed {len(self.entries)} files directly from {self.total_archives} packed .db0 archives in {self.scan_ms} ms.",
            f"Проиндексировано {len(self.entries)} файлов напрямую из {self.total_archives} архивов .db0 за {self.scan_ms} мс.",
        )
        return {"ok": True, "archives": self.total_archives, "files": len(self.entries), "scan_ms": self.scan_ms, "cached": False}

    def _project_candidate(self, norm: str, project_gamedata: Path) -> Optional[Path]:
        # norm comes from callers/archives: never let ../ escape the
        # project gamedata directory.
        try:
            return safe_join(project_gamedata, norm)
        except PathTraversalError:
            logger.warning("Blocked VFS path escaping project gamedata: %r", norm)
            return None

    def entries_snapshot(self) -> Dict[str, Db0Entry]:
        """Shallow copy of the indexed entry table, taken under the lock.

        Callers that iterate or look up many entries outside a single
        VFS method (config index, file listings, diagnostics) must use
        this instead of reading ``self.entries`` directly: a concurrent
        ``build_index()`` clears and refills that dict, which used to
        raise ``RuntimeError: dictionary changed size during iteration``
        or ``KeyError`` mid-scan.  Entries themselves are immutable.
        """
        with self._lock:
            return dict(self.entries)

    def exists(self, vfs_path: str, project_gamedata: Optional[Path] = None) -> bool:
        norm = normalize_vfs_path(vfs_path)
        if project_gamedata:
            cand = self._project_candidate(norm, project_gamedata)
            if cand is not None and cand.is_file():
                return True
        with self._lock:
            return norm in self.entries

    def read_bytes(self, vfs_path: str, project_gamedata: Optional[Path] = None) -> bytes:
        norm = normalize_vfs_path(vfs_path)
        if project_gamedata:
            cand = self._project_candidate(norm, project_gamedata)
            if cand is not None and cand.is_file():
                return cand.read_bytes()
        with self._lock:
            entry = self.entries.get(norm)
        if not entry:
            raise FileNotFoundError(f"VFS file not found in .db0 archives: {norm}")
        # Decompress outside the lock: entries are immutable snapshots.
        return extract_db0_entry(entry)

    def read_text(self, vfs_path: str, project_gamedata: Optional[Path] = None, encoding: str = "cp1251") -> str:
        norm = normalize_vfs_path(vfs_path)
        if project_gamedata:
            cand = self._project_candidate(norm, project_gamedata)
            if cand is not None and cand.is_file():
                raw = cand.read_bytes()
                try:
                    return raw.decode("utf-8")
                except UnicodeDecodeError:
                    return raw.decode(encoding, errors="replace")
        cache_key = f"{norm}:{encoding}"
        with self._lock:
            cached = self._text_cache.get(cache_key)
        if cached is not None:
            return cached
        raw = self.read_bytes(norm)
        try:
            txt = raw.decode("utf-8")
        except UnicodeDecodeError:
            txt = raw.decode(encoding, errors="replace")
        with self._lock:
            if len(self._text_cache) < 2048:
                self._text_cache[cache_key] = txt
        return txt

    def _derived_indexes(self) -> None:
        """Build level/texture lookup maps once per index generation.

        Caller must hold ``self._lock``.  First entry wins for texture
        suffixes, matching the old linear-scan order exactly.
        """
        key = (self._generation, len(self.entries))
        if self._derived_key == key:
            return
        level_map: Dict[str, List[Tuple[str, Db0Entry]]] = {}
        tex_map: Dict[str, str] = {}
        for k, entry in self.entries.items():
            if k.startswith("levels/"):
                parts = k.split("/", 2)
                if len(parts) == 3 and parts[1]:
                    level_map.setdefault(parts[1], []).append((k, entry))
            elif k.startswith("textures/") and k.endswith(".dds"):
                rel = k[len("textures/"):]
                tex_map.setdefault("/" + rel, k)
                tex_map.setdefault("/" + rel.rsplit("/", 1)[-1], k)
        self._level_map = level_map
        self._tex_suffix_map = tex_map
        self._derived_key = key

    def level_entries(self, level_lower: str) -> List[Tuple[str, Db0Entry]]:
        with self._lock:
            self._derived_indexes()
            return list(self._level_map.get(level_lower, ()))

    def find_texture_entry(self, clean_lower: str) -> Optional[str]:
        """VFS key for a texture rel-path, full-path match preferred
        over a bare basename match (same order as the old scan)."""
        with self._lock:
            self._derived_indexes()
            hit = self._tex_suffix_map.get("/" + clean_lower + ".dds")
            if hit is not None:
                return hit
            return self._tex_suffix_map.get(
                "/" + clean_lower.rsplit("/", 1)[-1] + ".dds"
            )

    def list_matching(self, prefix: str = "", suffix: str = "", limit: int = 5000) -> List[str]:
        pref = normalize_vfs_path(prefix)
        suf = suffix.lower()
        out: List[str] = []
        with self._lock:
            keys = list(self.entries.keys())
        for k in keys:
            if pref and not k.startswith(pref):
                continue
            if suf and not k.endswith(suf):
                continue
            out.append(k)
            if len(out) >= limit:
                break
        out.sort()
        return out
