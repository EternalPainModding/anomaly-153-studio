#!/usr/bin/env python3
"""Global VFS lifecycle and on-demand mount orchestration for .db0."""
from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path
from typing import Optional

from atomic_io import atomic_copy_file, atomic_write_text
from db0_levels import _loose_gamedata_file
from db0_limits import MAX_ENTRY_SIZE
from db0_toc import normalize_vfs_path, read_db0_toc
from db0_vfs_core import AnomalyDb0VFS
from path_security import PathTraversalError, safe_join, sanitize_component

import db0_mount_io as _io
from db0_mount_io import _clear_ensured_levels  # re-exported for the facade

# Keep the public facade logger name so log filters and existing
# assertions continue to see mount diagnostics under "db0_vfs".
logger = logging.getLogger("db0_vfs")

_GLOBAL_VFS: Optional[AnomalyDb0VFS] = None
# Serializes creation/reload of the global VFS.  RLock: get_global_vfs
# -> ensure_core_configs_mounted -> (only with vfs=None) get_global_vfs.
_GLOBAL_VFS_LOCK = threading.RLock()


def global_vfs_snapshot() -> Optional[AnomalyDb0VFS]:
    """Return the already-published global VFS without rebuilding it.

    Invalidation must stay cheap: cache invalidators only drop
    in-memory caches and read the published VFS TOC; calling
    get_global_vfs() here would rebuild the index whenever the mounted
    installation has no packed .db0 archives (hermetic E2E fixture) and
    re-schedule invalidation forever.
    """
    return _GLOBAL_VFS


def get_global_vfs(anomaly_path: Optional[str] = None, mo2_path: Optional[str] = None) -> AnomalyDb0VFS:
    global _GLOBAL_VFS
    from settings_service import load_settings, _normalize_anomaly_root
    st = load_settings()
    if not anomaly_path:
        anomaly_path = st.get("anomaly_path", "")
    if mo2_path is None:
        mo2_path = st.get("mo2_path", "")
    anomaly_path = _normalize_anomaly_root(anomaly_path) if anomaly_path else ""
    rebuilt = False
    with _GLOBAL_VFS_LOCK:
        if _GLOBAL_VFS is None or _GLOBAL_VFS.anomaly_path != anomaly_path or _GLOBAL_VFS.mo2_path != (mo2_path or "") or (_GLOBAL_VFS.total_archives == 0 and anomaly_path):
            vfs = AnomalyDb0VFS(anomaly_path, mo2_path or "")
            vfs.build_index(force_rescan=False)
            # Publish only after the index is built so concurrent
            # readers never see a half-initialized VFS.
            _GLOBAL_VFS = vfs
            _io._MOUNT_VERSION_CURRENT = _io.mount_version(vfs)
            ensure_core_configs_mounted(vfs)
            rebuilt = True
        vfs_out = _GLOBAL_VFS
    if rebuilt:
        # Schedule outside _GLOBAL_VFS_LOCK: invalidators run while the
        # debounce timer holds cache_registry._LOCK, and
        # schedule_invalidate_caches needs that same lock -- scheduling
        # inside the VFS lock inverted the lock order and deadlocked
        # request threads against the debounce flush (M5.1 E2E hang).
        from cache_registry import schedule_invalidate_caches
        schedule_invalidate_caches("vfs_path_change")
    return vfs_out


def reload_global_vfs(anomaly_path: Optional[str] = None, mo2_path: Optional[str] = None, force_rescan: bool = False) -> AnomalyDb0VFS:
    global _GLOBAL_VFS
    from settings_service import load_settings, _normalize_anomaly_root
    st = load_settings()
    if not anomaly_path:
        anomaly_path = st.get("anomaly_path", "")
    if mo2_path is None:
        mo2_path = st.get("mo2_path", "")
    anomaly_path = _normalize_anomaly_root(anomaly_path) if anomaly_path else ""
    with _GLOBAL_VFS_LOCK:
        vfs = AnomalyDb0VFS(anomaly_path, mo2_path or "")
        vfs.build_index(force_rescan=force_rescan)
        _GLOBAL_VFS = vfs
        _io._MOUNT_VERSION_CURRENT = _io.mount_version(vfs)
        ensure_core_configs_mounted(vfs)
    # Invalidate outside _GLOBAL_VFS_LOCK (lock order: VFS lock before
    # cache_registry._LOCK); invalidators call get_global_vfs() and must
    # never run while a caller waits on the VFS lock from inside
    # cache_registry.
    from cache_registry import _LOCAL, invalidate_caches
    _LOCAL.immediate_vfs_invalidate = True
    try:
        invalidate_caches("vfs_reload")
    finally:
        _LOCAL.immediate_vfs_invalidate = False
    return vfs


def ensure_core_configs_mounted(vfs: Optional[AnomalyDb0VFS] = None) -> Path:
    """
    Ensures configs/, scripts/, and ai/ are materialized from packed .db0 archives
    into .studio_cache/vfs_mount/ so all legacy & SDK 0.7 services work with zero
    dependency on any external unpacked directory.  Refreshes the
    mount when its version marker no longer matches the current
    installation (B17), backing up differing files first.
    """
    
    mount = _io.get_vfs_mount_dir().resolve()
    if vfs is None and _io._core_configs_mounted(mount) and (mount / "configs" / "system.ltx").is_file():
        return mount
    # Resolve the VFS before taking _MOUNT_LOCK (lock ordering, see above).
    if vfs is None:
        vfs = get_global_vfs()
    version = _io.mount_version(vfs)
    _io._MOUNT_VERSION_CURRENT = version
    if _io._core_configs_mounted(mount, vfs) and (mount / "configs" / "system.ltx").is_file():
        return mount
    anom_db = Path(vfs.anomaly_path) / "db" / "configs"
    if not anom_db.is_dir():
        # Addon-only installation (no db/configs core archives, e.g.
        # a New-Levels test mount): there is nothing to mount, but
        # the version marker must still be written.  Without it
        # _mount_is_current() stayed False forever and every
        # ensure_vfs_file/ensure_vfs_level call re-extracted and
        # byte-compared already-materialised files (Paket O:
        # collaider atlas page 0 took ~9 s cold, mostly re-extracting
        # 207 textures).  "core_archives": false keeps a stale
        # system.ltx from a previous installation from counting as
        # mounted core configs above.
        with _io._MOUNT_LOCK:
            if not _io._mount_is_current(mount, vfs):
                mount.mkdir(parents=True, exist_ok=True)
                atomic_write_text(
                    mount / _io._MOUNT_MARKER_NAME,
                    json.dumps({
                        "version": version,
                        "anomaly_path": vfs.anomaly_path,
                        "mo2_path": vfs.mo2_path,
                        "mounted_files": 0,
                        "core_archives": False,
                        "mounted_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                    }, indent=2),
                    encoding="utf-8")
                _io._MARKER_CACHE.pop(str(mount / _io._MOUNT_MARKER_NAME), None)
        return mount
    with _io._MOUNT_LOCK:
        if _io._core_configs_mounted(mount, vfs) and (mount / "configs" / "system.ltx").is_file():
            return mount
        refresh = bool(_io._read_mount_marker(mount)) or (mount / ".core_mounted_v1").is_file()
        count = 0
        # Paket Q: extraction runs parallel inside the batch (capped,
        # see _MountBatch); planning/repair/budget stay sequential
        # here under _MOUNT_LOCK, marker semantics unchanged.
        batch = _io._MountBatch("core", refresh)
        for arc_name in ("configs.db0", "scripts.db0", "ai.db0", "files.db0"):
            arc = anom_db / arc_name
            if arc.is_file():
                for e in read_db0_toc(str(arc)):
                    if batch.budget_exceeded(count, max(0, e.size_real)):
                        logger.warning("Core mount budget exhausted at %r", e.vfs_path)
                        break
                    try:
                        dest = safe_join(mount, e.vfs_path)
                    except PathTraversalError:
                        logger.warning(
                            "Skipping archive entry escaping mount dir: %r",
                            e.vfs_path,
                        )
                        continue
                    if _io._repair_mount_dest(mount, dest):
                        def _job(dest=dest, e=e):
                            if _io._materialize_entry(mount, dest, e,
                                                  refresh=refresh):
                                return max(0, e.size_real)
                            return 0
                        batch.add(dest, e.size_real, _job)
                    count += 1
                batch.flush()
        atomic_write_text(
            mount / _io._MOUNT_MARKER_NAME,
            json.dumps({
                "version": version,
                "anomaly_path": vfs.anomaly_path,
                "mo2_path": vfs.mo2_path,
                "mounted_files": count,
                "core_archives": True,
                "mounted_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            }, indent=2),
            encoding="utf-8")
        _io._MARKER_CACHE.pop(str(mount / _io._MOUNT_MARKER_NAME), None)
    return mount


def ensure_vfs_file(rel_path: str, vfs: Optional[AnomalyDb0VFS] = None) -> Path:
    """
    On-demand materializes a single file (e.g. `meshes/...`, `textures/...`, `levels/...`, `spawns/all.spawn`)
    from the packed .db0 archives into `.studio_cache/vfs_mount/<rel_path>` and returns its Path.
    A stale mount (version mismatch) refreshes the file, backing up a
    differing existing copy first.
    """
    norm = normalize_vfs_path(rel_path)
    mount = _io.get_vfs_mount_dir().resolve()
    dest = safe_join(mount, norm)
    if dest.is_file() and dest.stat().st_size > 0 and _io._mount_is_current(mount, vfs):
        return dest
    if vfs is None:
        vfs = get_global_vfs()
    with vfs._lock:
        entry = vfs.entries.get(norm)
    if entry is not None and not norm.endswith("/"):
        # Includes zero-byte entries: materialize an empty file so
        # existence checks downstream tell the truth.  Repair stays
        # under the global mount lock (it unlinks shared parent
        # blockers); extraction runs outside it under the per-dest
        # stripe (Paket P), so parallel tiles extract concurrently.
        with _io._MOUNT_LOCK:
            repaired = _io._repair_mount_dest(mount, dest)
        if repaired:
            _io._materialize_entry(
                mount, dest, entry,
                refresh=not _io._mount_is_current(mount, vfs))
        return dest
    # Loose gamedata fallback (addon data shipped unpacked).
    loose = _loose_gamedata_file(vfs, norm)
    if loose is not None and loose.stat().st_size <= MAX_ENTRY_SIZE:
        with _io._MOUNT_LOCK:
            repaired = _io._repair_mount_dest(mount, dest)
        if repaired:
            with _io._dest_lock(dest):
                if not dest.is_file() or dest.stat().st_size == 0:
                    atomic_copy_file(loose, dest)
    return dest


def ensure_vfs_level(level_id: str, vfs: Optional[AnomalyDb0VFS] = None) -> Path:
    """
    On-demand materializes all level files (`level`, `level.cform`, `level.ai`, `level.details`,
    `level.hom`, `level.snd_env`, `level.ps_static`, `level.ltx`) for `level_id` directly from
    the packed `db/levels/level_*.db0` archive into `.studio_cache/vfs_mount/levels/<level_id>/`.
    Refreshes stale files on mount-version change (with backups).
    """
    mount = _io.get_vfs_mount_dir().resolve()
    safe_level = sanitize_component(level_id, fallback="level")
    lvl_dir = safe_join(mount, "levels", safe_level)
    version_token = _io.mount_version(vfs) if vfs is not None else _io._MOUNT_VERSION_CURRENT
    ensured_key = (safe_level.lower(), version_token)
    if (ensured_key in _io._ENSURED_LEVELS
            and (lvl_dir / "level.cform").is_file()
            and (lvl_dir / "level.ai").is_file()):
        return lvl_dir
    if ((lvl_dir / "level.cform").is_file() and (lvl_dir / "level.ai").is_file()
            and (lvl_dir / "terrain").is_dir() and _io._mount_is_current(mount, vfs)):
        _io._ENSURED_LEVELS.add(ensured_key)
        return lvl_dir
    if vfs is None:
        vfs = get_global_vfs()
    refresh = not _io._mount_is_current(mount, vfs)
    items = vfs.level_entries(safe_level.lower())
    mounted = 0
    with _io._MOUNT_LOCK:
        # A previous broken mount may have left lvl_dir as a 0-byte
        # file (directory TOC entry); repair before writing into it.
        _io._repair_mount_dest(mount, lvl_dir / ".keep")
        # Paket Q: extraction parallel inside the batch (capped,
        # see _MountBatch); planning/repair/budget sequential here.
        batch = _io._MountBatch(f"level {safe_level}", refresh)
        for k, entry in items:
            if not k.endswith("/"):
                if batch.budget_exceeded(mounted, max(0, entry.size_real)):
                    logger.warning("Level mount budget exhausted at %r", k)
                    break
                # Extract terrain/*.dds and build_details.dds, skip only lmap# lightmaps and level_lods
                if k.endswith(".dds") and ("/lmap#" in k or "level_lods" in k):
                    continue
                try:
                    dest = safe_join(mount, k)
                except PathTraversalError:
                    logger.warning(
                        "Skipping archive entry escaping mount dir: %r", k
                    )
                    continue
                if _io._repair_mount_dest(mount, dest):
                    def _job(dest=dest, entry=entry):
                        if _io._materialize_entry(mount, dest, entry,
                                              refresh=refresh):
                            return max(0, entry.size_real)
                        return 0
                    batch.add(dest, entry.size_real, _job)
                mounted += 1
        # Packed files must be on disk before the loose phase checks
        # what is still missing (packed wins, as sequentially).
        batch.flush()
        # Loose gamedata/levels/<level> fallback: some addon levels
        # exist only unpacked (bunker_a1), others ship loose
        # overrides next to the packed archive.  Copy what is still
        # missing; packed files already materialized win here (the
        # mount-cache invalidation concept is a separate topic).
        if vfs.anomaly_path:
            loose_dir = (
                Path(vfs.anomaly_path) / "gamedata" / "levels" / safe_level.lower()
            )
            if loose_dir.is_dir() and not loose_dir.is_symlink():
                for src in sorted(loose_dir.rglob("*")):
                    if not src.is_file() or src.is_symlink():
                        continue
                    rel = src.relative_to(loose_dir).as_posix().lower()
                    if rel.endswith(".dds") and (
                        "/lmap#" in f"/{rel}" or "level_lods" in rel
                    ):
                        continue
                    size = src.stat().st_size
                    if batch.budget_exceeded(mounted, size) \
                            or size > MAX_ENTRY_SIZE:
                        logger.warning(
                            "Loose level mount budget exhausted at %r", rel
                        )
                        break
                    try:
                        dest = safe_join(lvl_dir, rel)
                    except PathTraversalError:
                        continue
                    if not dest.is_file() and _io._repair_mount_dest(mount, dest):
                        def _loose_job(src=src, dest=dest, size=size):
                            # Re-check under the dest stripe: a
                            # concurrent ensure_vfs_file may have
                            # materialised it since planning.
                            with _io._dest_lock(dest):
                                if dest.is_file():
                                    return 0
                                atomic_copy_file(src, dest)
                                return size
                        batch.add(dest, size, _loose_job)
                    mounted += 1
                batch.flush()
    # Remember under the now-current mount version (get_global_vfs
    # above may have published it); a version change misses the key
    # and re-mounts, exactly like the on-disk fast path.
    _io._ENSURED_LEVELS.add(
        (safe_level.lower(),
         _io.mount_version(vfs) if vfs is not None else _io._MOUNT_VERSION_CURRENT))
    return lvl_dir
