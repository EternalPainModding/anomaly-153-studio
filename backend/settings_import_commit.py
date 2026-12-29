#!/usr/bin/env python3
"""Staged mod-archive commit with all-or-nothing rollback (R1 bughunt).

The commit used to live inline in ``settings_import.import_mod_into_project_impl``.
A destination that existed but was not a regular file (a directory or a
symlink) was treated as an "added" file; the failed commit then aborted
its rollback on ``Path.unlink()`` for that directory before restoring
files that had already been overwritten, leaving the project modified
and reporting failure.  This module keeps the same staged->commit flow
but:

* pre-flights every destination before the first write and refuses the
  whole import (nothing modified) when any destination is not a regular
  file.  The unresolved path is checked too: ``safe_join`` resolves a
  final symlink, so writing through it would modify the target instead
  of replacing the link;
* rolls back defensively: it removes only regular files/symlinks the
  import created and always restores every overwritten file, even if
  one cleanup fails (a directory appearing during the commit is a race
  and must not block restoration).

The caller (settings_import.py) owns staging cleanup and project
creation rollback.
"""
from __future__ import annotations

import logging
import shutil
from pathlib import Path
from typing import Any, Callable, Dict, List, Sequence, Tuple

from path_security import PathTraversalError, safe_join

logger = logging.getLogger("settings_service")


def _destination_conflict(dest_gamedata: Path, rel: str) -> bool:
    """True when *rel* cannot be replaced as a regular file.

    Covers an absent path (fine), a regular file (fine), a directory,
    a FIFO/socket/device, and a symlink (either dangling or pointing
    anywhere).  A symlink is a conflict even when it points inside the
    project: replacing it must not silently rewrite its target.
    """
    try:
        dest = safe_join(dest_gamedata, rel)
    except PathTraversalError:
        return True
    # safe_join() resolves the final symlink; inspect the unresolved
    # path as well so a link is never written through.
    raw_dest = Path(dest_gamedata).joinpath(
        *rel.replace("\\", "/").split("/"))
    return (raw_dest.is_symlink()
            or (raw_dest.exists() and not raw_dest.is_file())
            or dest.is_symlink()
            or (dest.exists() and not dest.is_file()))


def commit_staged_import(
    *,
    staging_gamedata: Path,
    dest_gamedata: Path,
    copied_files: Sequence[str],
    atomic_copy_file: Callable[..., Any],
) -> Dict[str, Any]:
    """Commit staged files into the project gamedata tree.

    Returns ``{"ok": True}`` on success or a typed refusal before any
    write when a destination is not a regular file.  Any commit failure
    restores the previous state (added files removed, overwritten files
    restored) and re-raises.
    """
    conflicts = [rel for rel in copied_files
                 if _destination_conflict(dest_gamedata, rel)]
    if conflicts:
        shown = ", ".join(conflicts[:5])
        more = "" if len(conflicts) <= 5 else f" (+{len(conflicts) - 5} more)"
        logger.warning(
            "Mod import aborted before commit: destination is not a "
            "regular file: %s%s", shown, more)
        return {
            "ok": False,
            "code": "IMPORT_DESTINATION_NOT_A_FILE",
            "error": ("Cannot import: destination is not a regular "
                      f"file: {shown}{more}"),
            "conflicting_paths": conflicts,
        }

    dest_gamedata.mkdir(parents=True, exist_ok=True)
    backup_dir = staging_gamedata.parent / "rollback"
    added: List[Path] = []
    overwritten: List[Tuple[Path, Path]] = []  # (dest_path, backup_path)

    def _rollback_commit() -> None:
        # Remove only regular files/symlinks this import created.  Never
        # unlink a directory (unlink cannot) and never let one bad
        # cleanup abort restoring overwritten files.
        for dest in added:
            try:
                if dest.is_symlink() or dest.is_file():
                    dest.unlink()
            except OSError:
                logger.error(
                    "Import rollback could not remove %s", dest,
                    exc_info=True)
        for dest, backup in overwritten:
            try:
                atomic_copy_file(backup, dest)
            except Exception:
                logger.error(
                    "Import rollback failed restoring %s", dest,
                    exc_info=True)

    try:
        for rel in copied_files:
            staged = safe_join(staging_gamedata, rel)
            if _destination_conflict(dest_gamedata, rel):
                # A directory/symlink appeared after the pre-flight
                # (race).  Abort before replacing or writing through
                # it; the rollback restores any overwrites.
                raise ValueError(
                    f"destination is not a regular file: {rel}")
            dest = safe_join(dest_gamedata, rel)
            if dest.is_file():
                backup = safe_join(backup_dir, rel)
                backup.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dest, backup)
                overwritten.append((dest, backup))
            else:
                # Non-regular destinations are rejected by the
                # pre-flight; a race is handled above.
                added.append(dest)
            atomic_copy_file(staged, dest)
    except Exception:
        _rollback_commit()
        raise
    return {"ok": True}