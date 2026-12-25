#!/usr/bin/env python3
"""VFS-aware mesh path resolution for catalog, cloner, bundler, and typechecker."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Optional, Tuple

from path_security import PathTraversalError, safe_join

logger = logging.getLogger(__name__)


def normalize_mesh_rel_path(raw_visual: str) -> str:
    cleaned = (raw_visual or "").strip().strip('"').strip("'").replace("\\", "/").lstrip("/")
    if not cleaned:
        return ""
    if not cleaned.lower().endswith(".ogf"):
        cleaned = f"{cleaned}.ogf"
    return cleaned


def mesh_vfs_rel(norm_path: str) -> str:
    """Path relative to game archives / VFS (meshes/<rel>)."""
    norm = normalize_mesh_rel_path(norm_path)
    if not norm:
        return ""
    return f"meshes/{norm}"


def mesh_exists_anywhere(
    raw_visual: str,
    *,
    unpacked_meshes_dir: Optional[Path] = None,
    project_gamedata_dir: Optional[Path] = None,
    vfs: Any = None,
) -> Tuple[str, bool]:
    """Return (normalized meshes-relative .ogf path, exists).

    Checks, in order: project ``gamedata/meshes/``, unpacked mount
    ``meshes/``, then ``get_global_vfs().exists('meshes/<rel>')``.
    """
    norm = normalize_mesh_rel_path(raw_visual)
    if not norm:
        return "", False

    if project_gamedata_dir is not None:
        try:
            mod_path = safe_join(project_gamedata_dir, "meshes", norm)
            if mod_path.is_file():
                return norm, True
        except PathTraversalError:
            logger.warning("Blocked project mesh path: %r", raw_visual)

    if unpacked_meshes_dir is not None:
        try:
            mount_path = safe_join(unpacked_meshes_dir, norm)
            if mount_path.is_file():
                return norm, True
        except PathTraversalError:
            logger.warning("Blocked mount mesh path: %r", raw_visual)

    if vfs is not None:
        vfs_rel = mesh_vfs_rel(norm)
        try:
            if vfs.exists(vfs_rel):
                return norm, True
        except Exception:
            logger.debug("VFS mesh exists check failed for %s", vfs_rel, exc_info=True)

    return norm, False