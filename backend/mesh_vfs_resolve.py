#!/usr/bin/env python3
"""VFS-aware mesh path resolution for catalog, cloner, bundler, and typechecker."""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any, Optional, Tuple

from path_security import PathTraversalError, safe_join

logger = logging.getLogger(__name__)

_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_MAX_QUOTE_LAYERS = 4


def _strip_quotes_and_padding(value: str) -> str:
    """Remove repeatedly-nested outer quotes and surrounding whitespace.

    LTX/XML visual strings are frequently quoted, and editors/import
    wizards often add padding inside the quotes (``" models/foo.ogf "``).
    The old implementation stripped quotes once and then appended
    ``.ogf`` to the padded result, producing a bogus name that never
    resolved.  Strip in a small loop so nested/ mixed quote layers and
    padding introduced by the quote removal are handled too.
    """
    text = value.strip()
    for _ in range(_MAX_QUOTE_LAYERS):
        stripped = text.strip('"').strip("'").strip()
        if stripped == text:
            break
        text = stripped
    return text


def normalize_mesh_rel_path(raw_visual: str) -> str:
    """Return a canonical, meshes-relative ``.ogf`` path or ``""``.

    The result is safe to hand to filesystem APIs and exporters: separators
    are POSIX, duplicate slashes and ``.`` segments are collapsed,
    quotes/padding are removed, and a missing extension is appended.
    Paths with a Windows drive prefix or UNC prefix are rejected with
    ``""`` instead of being returned for a later caller to misinterpret;
    a single leading slash is tolerated and treated as relative for
    compatibility with older LTX values.  Any ``..`` segment is rejected
    as well: it is either redundant or traversal, and rejecting it avoids
    symlink/``..`` resolution order surprises where ``a/../b`` is not
    necessarily ``b`` when ``a`` is a symlink.
    """
    if not isinstance(raw_visual, str):
        return ""
    cleaned = _strip_quotes_and_padding(raw_visual)
    if not cleaned or "\x00" in cleaned:
        return ""
    # Drive/UNC paths are not meshes-relative; rejecting them is
    # safer than silently rerooting them (and matches safe_join's rules).
    # A single leading slash is tolerated and rerooted for compatibility
    # with older LTX values.
    if _DRIVE_RE.match(cleaned):
        return ""
    cleaned = cleaned.replace("\\", "/")
    if cleaned.startswith("//"):
        return ""
    cleaned = cleaned.lstrip("/")
    # A drive prefix after a tolerated leading slash ("/C:/...") is still
    # a Windows absolute path, not a meshes-relative one.
    if _DRIVE_RE.match(cleaned):
        return ""
    # A trailing separator names a directory, not a mesh file; drop it so
    # "models/foo.ogf/" does not become "models/foo.ogf/.ogf".
    cleaned = cleaned.rstrip("/")
    if not cleaned:
        return ""
    parts: list[str] = []
    for part in cleaned.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            # Reject redundant and escaping parent segments alike.  A
            # lexical ".." collapse would also change meaning when an
            # intermediate component is a symlink ("a/../b" != "b" then),
            # and mesh-relative paths should not traverse at all.
            return ""
        parts.append(part)
    if not parts:
        return ""
    rel = "/".join(parts)
    if not rel.lower().endswith(".ogf"):
        rel += ".ogf"
    return rel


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