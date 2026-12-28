#!/usr/bin/env python3
"""Mount batching, materialization, marker and version helpers for .db0."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from atomic_io import atomic_write_bytes
from cache_registry import register_cache_invalidator as _reg_cache
from db0_limits import MAX_MOUNT_FILES, MAX_MOUNT_TOTAL_BYTES
from db0_paths import CACHE_DIR
from db0_toc import extract_db0_entry
from db0_vfs_core import AnomalyDb0VFS

# Keep the public facade logger name so log filters and existing
# assertions continue to see mount diagnostics under "db0_vfs".
logger = logging.getLogger("db0_vfs")

VFS_MOUNT_DIR = CACHE_DIR / "vfs_mount"
# Serializes materialization into the shared vfs_mount cache dir.
# Lock ordering: _GLOBAL_VFS_LOCK before _MOUNT_LOCK; the ensure_*
# helpers resolve the VFS *before* taking _MOUNT_LOCK to keep it so.
_MOUNT_LOCK = threading.RLock()
# Paket P cold start: the global mount lock also serialised the
# archive extraction of *different* files, which is the cold atlas
# bottleneck (collaider: ~14 s for two pages of packed textures,
# unchanged by parallel tile preparation because every tile waited
# on this lock to extract).  Extraction itself is thread-safe (own
# file handle/buffers per entry), so materialisation now serialises
# per destination via striped locks: same dest = same stripe (no
# duplicate extract/backup race), different dests extract in
# parallel.  _MOUNT_LOCK still guards mount repair and the batch
# mounts (core configs / whole level) as a whole, so marker and
# fast-path semantics are unchanged; Paket Q parallelises the
# extraction *inside* a batch mount (see _MountBatch).  Lock
# ordering: _MOUNT_LOCK before a dest stripe, never the reverse.
_DEST_LOCKS = [threading.Lock() for _ in range(64)]
# Paket Q batch mounts: extraction/copy jobs inside one batch mount
# run in parallel under a hard worker cap, with a global semaphore
# so concurrent batch mounts (core + level) cannot multiply it.
MOUNT_BATCH_WORKERS = min(4, os.cpu_count() or 1)
_MOUNT_BATCH_SEMAPHORE = threading.BoundedSemaphore(MOUNT_BATCH_WORKERS)
# Jobs are planned and flushed in chunks: the byte budget keeps its
# historic meaning (bytes actually written) because each chunk's
# results are known before the next chunk is planned, and archive
# override order across chunks is preserved by the chunk barrier.
_MOUNT_BATCH_CHUNK = 128


def _dest_lock(dest: Path) -> threading.Lock:
    return _DEST_LOCKS[hash(str(dest)) % len(_DEST_LOCKS)]


class _MountBatch:
    """Parallel extraction jobs for one batch mount (Paket Q).

    Planning (budget accounting, mount repair, destination dedupe)
    stays sequential in the caller under _MOUNT_LOCK; only the
    extraction/copy work runs in worker threads, capped by
    MOUNT_BATCH_WORKERS and the global batch semaphore.  Each job
    returns the bytes it actually wrote (0 when the destination was
    already current), which is what the mount byte budget counts --
    exactly as the sequential loop counted it, chunk by chunk.

    A destination planned twice in one chunk (the same vfs_path in
    two core archives) keeps only the winning job: the first when
    refresh is off (existing/first file wins), the last when
    refresh is on (later archive overrides).  Across chunks the
    barrier preserves archive order.  Job failures are logged per
    file and the first one is re-raised after the chunk finishes,
    so a failed batch mount never writes its marker / ensured memo
    and never reports fake success; files already written stay
    (the sequential loop left the same partial state)."""

    def __init__(self, label: str, refresh: bool):
        self.label = label
        self.refresh = refresh
        self.written_bytes = 0
        self._jobs: List[Tuple[Path, int, Callable[[], int]]] = []
        self._by_dest: Dict[Path, int] = {}
        self._planned_bytes = 0

    def budget_exceeded(self, count: int, size: int) -> bool:
        return (count >= MAX_MOUNT_FILES
                or self.written_bytes + self._planned_bytes + size
                > MAX_MOUNT_TOTAL_BYTES)

    def add(self, dest: Path, size: int, job: Callable[[], int]) -> None:
        size = max(0, size)
        idx = self._by_dest.get(dest)
        if idx is not None:
            if not self.refresh:
                return  # first archive wins, as sequentially
            old_size = self._jobs[idx][1]
            self._planned_bytes += size - old_size
            self._jobs[idx] = (dest, size, job)
            return
        self._by_dest[dest] = len(self._jobs)
        self._jobs.append((dest, size, job))
        self._planned_bytes += size
        if len(self._jobs) >= _MOUNT_BATCH_CHUNK:
            self.flush()

    def flush(self) -> None:
        if not self._jobs:
            return
        jobs, self._jobs = self._jobs, []
        self._by_dest = {}
        self._planned_bytes = 0

        def run(job):
            with _MOUNT_BATCH_SEMAPHORE:
                return job()

        results: List[Optional[int]] = [None] * len(jobs)
        errors: List[Tuple[Path, BaseException]] = []
        if MOUNT_BATCH_WORKERS > 1 and len(jobs) > 1:
            with ThreadPoolExecutor(
                    max_workers=MOUNT_BATCH_WORKERS) as pool:
                futures = [pool.submit(run, job) for _d, _s, job in jobs]
                for i, fut in enumerate(futures):
                    try:
                        results[i] = fut.result()
                    except BaseException as exc:  # noqa: BLE001
                        errors.append((jobs[i][0], exc))
        else:
            for i, (_d, _s, job) in enumerate(jobs):
                try:
                    results[i] = run(job)
                except BaseException as exc:  # noqa: BLE001
                    errors.append((jobs[i][0], exc))
        self.written_bytes += sum(r or 0 for r in results)
        if errors:
            for dest, exc in errors:
                logger.error("%s mount failed for %s: %r",
                             self.label, dest, exc)
            logger.error("%s mount: %d of %d files failed in this "
                         "chunk; aborting without success marker",
                         self.label, len(errors), len(jobs))
            raise errors[0][1]


def get_vfs_mount_dir() -> Path:
    VFS_MOUNT_DIR.mkdir(parents=True, exist_ok=True)
    return VFS_MOUNT_DIR


def _repair_mount_dest(mount: Path, dest: Path) -> bool:
    """Repair a broken materialization below the managed mount dir.

    Directory TOC entries used to be written as 0-byte files, so e.g.
    ``vfs_mount/levels/promzona`` can exist as a file where a directory
    belongs (and vice versa an empty directory where a file belongs).
    The mount dir is a pure cache, so removing such blockers is safe.
    Returns False when a non-empty directory blocks a file path.
    """
    # Resolve both sides: dest comes from safe_join (resolved, long
    # names) while mount may carry a Windows 8.3 short name
    # (RUNNER~1); relative_to on the raw pair then fails and every
    # materialisation silently no-ops.
    mount = Path(mount).resolve()
    dest = Path(dest).resolve()
    try:
        rel = dest.relative_to(mount)
    except ValueError:
        return False
    cur = mount
    for part in rel.parts[:-1]:
        cur = cur / part
        if cur.is_symlink() or cur.is_file():
            logger.warning("Removing broken mount blocker file %s", cur)
            cur.unlink()
    if dest.is_dir() and not dest.is_symlink():
        try:
            dest.rmdir()  # only succeeds when empty
        except OSError:
            logger.warning("Mount dest %s is a non-empty directory", dest)
            return False
    return True



# --- Mount versioning (B17) -------------------------------------------------
# The materialized mount (.studio_cache/vfs_mount) is a cache of one
# specific installation.  Its marker records a version hash of the
# archive signature (paths+sizes+mtime_ns); when the Anomaly/MO2 path
# or the archives change, the version changes and materialized files
# are refreshed instead of shadowing the new installation forever.
# Files that differ from the archive (user edits via save_ltx etc.)
# are copied to vfs_mount_backups/<ts>/ first -- never deleted.
_MOUNT_MARKER_NAME = ".core_mounted_v2.json"
_MOUNT_VERSION_CURRENT: Optional[str] = None
_MARKER_CACHE: Dict[str, Any] = {}
# Paket D: levels already materialized in this process, keyed by
# (level, mount version).  The on-disk fast path below requires a
# terrain/ directory, which addon levels like promzona do not have
# (terrain_*.dds files instead), so every resolve_level_dir() call
# rescanned the archive entries + loose tree (~0.57 s measured) --
# on every geometry/CFORM/texture request.
_ENSURED_LEVELS: set = set()


def mount_version(vfs: "AnomalyDb0VFS") -> str:
    """Cheap version token for a VFS/mount pair (no archive rescan)."""
    sig = getattr(vfs, "_archive_sig", None) or []
    payload = json.dumps(
        [vfs.anomaly_path, vfs.mo2_path, sig, len(vfs.entries)],
        sort_keys=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _read_mount_marker(mount: Path) -> Dict[str, Any]:
    marker = mount / _MOUNT_MARKER_NAME
    try:
        stat = marker.stat()
    except OSError:
        return {}
    key = str(marker)
    cached = _MARKER_CACHE.get(key)
    if cached and cached[0] == stat.st_mtime_ns and cached[1] == stat.st_size:
        return cached[2]
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            # Paket AS: corrupt marker silently forced a full
            # remount with no explanation.  The cache below keys
            # on (mtime, size), so this logs once per marker
            # version, not per request.
            logger.warning(
                "Mount marker %s is not a JSON object; mount "
                "counts as stale and will be rebuilt", marker)
            data = {}
    except Exception:
        logger.warning(
            "Mount marker %s unreadable; mount counts as stale "
            "and will be rebuilt", marker, exc_info=True)
        data = {}
    _MARKER_CACHE[key] = (stat.st_mtime_ns, stat.st_size, data)
    return data


def _mount_is_current(mount: Path, vfs: Optional["AnomalyDb0VFS"] = None) -> bool:
    marker = _read_mount_marker(mount)
    if not marker.get("version"):
        return False
    current = mount_version(vfs) if vfs is not None else _MOUNT_VERSION_CURRENT
    # No known current version (fresh process, nothing loaded yet):
    # trust the marker until a VFS is built and proves otherwise.
    return current is None or marker["version"] == current


def _core_configs_mounted(mount: Path,
                          vfs: Optional["AnomalyDb0VFS"] = None) -> bool:
    """Mount current AND core archives were actually mounted.

    Addon-only installations get a marker with core_archives=False
    (Paket O); a system.ltx left over from a previous installation
    must not count as mounted core configs for them.  Markers
    written before the flag existed count as mounted."""
    if not _mount_is_current(mount, vfs):
        return False
    return _read_mount_marker(mount).get("core_archives") is not False


def _backup_mount_file(mount: Path, dest: Path) -> Optional[Path]:
    """Preserve a mount file that is about to be refreshed."""
    try:
        rel = dest.resolve().relative_to(mount.resolve())
    except ValueError:
        rel = Path(dest.name)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    backup = mount.parent / "vfs_mount_backups" / stamp / rel
    try:
        backup.parent.mkdir(parents=True, exist_ok=True)
        if backup.exists():
            backup = backup.with_name(
                f"{backup.name}.{int(time.time() * 1000) % 100000}")
        backup.write_bytes(dest.read_bytes())
        logger.warning(
            "Mount file %s differed from the current installation; "
            "preserved as %s before refresh", dest, backup)
        return backup
    except Exception:
        logger.error("Could not back up mount file %s", dest, exc_info=True)
        return None


def _materialize_entry(mount: Path, dest: Path, entry: "Db0Entry",
                       refresh: bool) -> bool:
    """Write *entry* to *dest*; returns True if bytes were written.

    With refresh=False an existing file wins (historic behaviour).
    With refresh=True (mount version changed) a differing existing
    file is backed up and replaced; identical files are left alone
    so a version bump does not rewrite the whole mount.

    Serialised per destination (Paket P striped dest locks) so
    parallel atlas tiles extract different textures concurrently
    while same-file callers cannot race extract/backup/write."""
    with _dest_lock(dest):
        return _materialize_entry_locked(mount, dest, entry, refresh)


def _materialize_entry_locked(mount: Path, dest: Path,
                              entry: "Db0Entry", refresh: bool) -> bool:
    if dest.is_file() and not refresh and dest.stat().st_size > 0:
        return False
    data = extract_db0_entry(entry)
    if dest.is_file() and not refresh and dest.stat().st_size == 0 and not data:
        return False
    if dest.is_file():
        try:
            if dest.read_bytes() == data:
                return False
        except OSError:
            pass
        if _backup_mount_file(mount, dest) is None:
            # Never destroy the only copy of a user edit.
            logger.error("Keeping %s: backup failed, refresh skipped", dest)
            return False
    atomic_write_bytes(dest, data)
    return True




def _clear_ensured_levels() -> None:
    _ENSURED_LEVELS.clear()


# Keep the ensured-level memo in sync with cache invalidation no matter
# which module imports the toolchain (db0_vfs facade or this module).
_reg_cache("vfs_ensured_levels", _clear_ensured_levels)
