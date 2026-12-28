#!/usr/bin/env python3
"""
Anomaly Studio v0.2.0-alpha — Direct .db0 Virtual File System (VFS) & Packer
===========================================================================
Reads and packs S.T.A.L.K.E.R. Anomaly 1.5.3 `.db0` archives directly from the
user's installation (`<anomaly_path>/db/**/*.db*` and `<anomaly_path>/mods/*.db*`)
plus active project overrides (`projects/<project>/gamedata/`), with ZERO
dependency on any `unpacked/` directory.

This module is a thin, backward-compatible facade.  The implementation lives in
cohesive modules so no single file owns the whole VFS:

  db0_limits.py   shared size/count caps for untrusted archive metadata
  db0_paths.py    studio/native/cache paths
  db0_lzo.py      optional native loaders + LZO1X/LZHUF decompression
  db0_toc.py      TOC parsing and entry extraction
  db0_vfs_core.py AnomalyDb0VFS index/read layer
  db0_pack.py     directory -> .db0 packing
  db0_levels.py   loose gamedata level discovery
  db0_mount.py    mount materialization and global VFS lifecycle

All historical names remain importable from ``db0_vfs`` so production routes and
existing tests keep working without dead sidecar copies.

Author / Credits: EternalPain
"""
from __future__ import annotations

import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import db0_mount as _mount  # noqa: E402
import db0_mount_io as _io  # noqa: E402
from db0_lzo import NATIVE_WARNINGS, lzo1x_decompress_py  # noqa: E402
from db0_levels import _loose_gamedata_file, discover_levels, loose_level_dirs  # noqa: E402
from db0_limits import (  # noqa: E402
    MAX_ENTRY_SIZE,
    MAX_TOC_ENTRIES,
    MAX_TOC_SIZE,
    MAX_VFS_ENTRIES,
)
from db0_pack import pack_directory_to_db0  # noqa: E402
from db0_paths import CACHE_DIR, NATIVE_DIR, STUDIO_ROOT  # noqa: E402
from db0_toc import (  # noqa: E402
    Db0Entry,
    extract_db0_entry,
    infer_archive_prefix,
    normalize_vfs_path,
    parse_toc_bytes,
    read_archive_header_prefix,
    read_db0_toc,
)
from db0_mount import global_vfs_snapshot  # noqa: E402
from db0_vfs_core import AnomalyDb0VFS, is_db0_archive_path  # noqa: E402


def ensure_vfs_level(level_id: str, vfs=None):
    """Materialize a level directory on demand (see db0_mount)."""
    return _mount.ensure_vfs_level(level_id, vfs)


def ensure_vfs_file(rel_path: str, vfs=None):
    """Materialize one file on demand (see db0_mount)."""
    return _mount.ensure_vfs_file(rel_path, vfs)


def ensure_core_configs_mounted(vfs=None):
    """Ensure core configs/scripts/ai are mounted (see db0_mount)."""
    return _mount.ensure_core_configs_mounted(vfs)


def get_global_vfs(anomaly_path=None, mo2_path=None):
    """Return the process-wide VFS, rebuilding it when needed (db0_mount)."""
    return _mount.get_global_vfs(anomaly_path, mo2_path)


def reload_global_vfs(anomaly_path=None, mo2_path=None, force_rescan=False):
    """Replace the global VFS and invalidate caches (db0_mount)."""
    return _mount.reload_global_vfs(anomaly_path, mo2_path, force_rescan)


def __getattr__(name: str):
    """Delegate mutable/internal state to its owning module.

    Kept for compatibility with callers that inspect private state (tests and
    diagnostics).  Public functions above stay explicit so patching either the
    facade or its owner is unambiguous.
    """
    mapping = {
        "_ENSURED_LEVELS": _io._ENSURED_LEVELS,
        "_GLOBAL_VFS": _mount._GLOBAL_VFS,
        "_MARKER_CACHE": _io._MARKER_CACHE,
        "_MOUNT_MARKER_NAME": _io._MOUNT_MARKER_NAME,
        "_MOUNT_VERSION_CURRENT": _io._MOUNT_VERSION_CURRENT,
        "_MountBatch": _io._MountBatch,
        "MOUNT_BATCH_WORKERS": _io.MOUNT_BATCH_WORKERS,
        "MAX_MOUNT_FILES": _io.MAX_MOUNT_FILES,
        "MAX_MOUNT_TOTAL_BYTES": _io.MAX_MOUNT_TOTAL_BYTES,
        "VFS_MOUNT_DIR": _io.VFS_MOUNT_DIR,
        "get_vfs_mount_dir": _io.get_vfs_mount_dir,
        "_read_mount_marker": _io._read_mount_marker,
        "_mount_is_current": _io._mount_is_current,
        "_core_configs_mounted": _io._core_configs_mounted,
        "_backup_mount_file": _io._backup_mount_file,
        "_materialize_entry": _io._materialize_entry,
        "_materialize_entry_locked": _io._materialize_entry_locked,
        "mount_version": _io.mount_version,
        "_clear_ensured_levels": _io._clear_ensured_levels,
        "atomic_copy_file": _mount.atomic_copy_file,
        "extract_db0_entry": _io.extract_db0_entry,
        "normalize_vfs_path": _mount.normalize_vfs_path,
        "read_db0_toc": _mount.read_db0_toc,
    }
    if name in mapping:
        return mapping[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "AnomalyDb0VFS",
    "CACHE_DIR",
    "Db0Entry",
    "MAX_ENTRY_SIZE",
    "MAX_MOUNT_FILES",
    "MAX_MOUNT_TOTAL_BYTES",
    "MAX_TOC_ENTRIES",
    "MAX_TOC_SIZE",
    "MAX_VFS_ENTRIES",
    "NATIVE_DIR",
    "NATIVE_WARNINGS",
    "STUDIO_ROOT",
    "VFS_MOUNT_DIR",
    "discover_levels",
    "ensure_core_configs_mounted",
    "ensure_vfs_file",
    "ensure_vfs_level",
    "extract_db0_entry",
    "get_global_vfs",
    "global_vfs_snapshot",
    "infer_archive_prefix",
    "is_db0_archive_path",
    "lzo1x_decompress_py",
    "loose_level_dirs",
    "normalize_vfs_path",
    "pack_directory_to_db0",
    "read_archive_header_prefix",
    "read_db0_toc",
    "reload_global_vfs",
]