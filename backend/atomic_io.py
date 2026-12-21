#!/usr/bin/env python3
"""Atomic file writes for Anomaly Studio.

Every write goes to a temporary file in the *same directory* as the
target and is then moved over the target with :func:`os.replace`, so a
crash or power loss mid-write can never leave a truncated autosave,
manifest, settings file or export archive behind: readers either see
the complete old file or the complete new one.

``backup=True`` additionally keeps the previous version as
``<name>.bak`` next to the target (written atomically itself, before
the target is replaced).  Appending (Paket V) instead of replacing
the suffix: ``state.json``/``state.txt`` used to share ``state.bak``
and clobber each other's backup.  Sole exception: game archives
``mod.db0`` become ``mod.bak``, because ``mod.db0.bak`` would still
match the game's ``*.db*`` glob.
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import stat
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Union

logger = logging.getLogger(__name__)

__all__ = [
    "atomic_write_bytes",
    "atomic_write_text",
    "atomic_copy_file",
    "atomic_output_path",
    "backup_path_for",
    "backup_existing_file",
]

PathLike = Union[str, os.PathLike]


_DB_ARCHIVE_SUFFIX = re.compile(r"^\.db\d+$", re.IGNORECASE)


def backup_path_for(path: PathLike) -> Path:
    """Return the ``.bak`` sibling used for *path* backups."""
    target = Path(path)
    if _DB_ARCHIVE_SUFFIX.match(target.suffix):
        return target.with_suffix(".bak")
    return target.with_name(target.name + ".bak")


def _fsync_dir(directory: Path) -> None:
    """Best-effort fsync of *directory* so the rename itself is durable."""
    if os.name == "nt":
        return
    try:
        fd = os.open(str(directory), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        logger.debug("Could not fsync directory %s", directory, exc_info=True)
    finally:
        os.close(fd)


def _make_tmp(target: Path) -> Path:
    """Create a unique temp file next to *target* and return its path."""
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target.name}.",
        suffix=f".{os.getpid()}.{threading.get_ident()}.tmp",
        dir=str(target.parent),
    )
    os.close(fd)
    tmp = Path(tmp_name)
    # mkstemp creates 0600; match the replaced file's mode, or use a
    # plain readable default for new files (exports land in game dirs).
    try:
        if target.is_file():
            os.chmod(tmp, stat.S_IMODE(target.stat().st_mode))
        else:
            os.chmod(tmp, 0o644)
    except OSError:
        logger.debug("Could not set mode on temp file %s", tmp, exc_info=True)
    return tmp


def _replace_tmp(tmp: Path, target: Path, backup: bool) -> Path:
    """fsync *tmp*, optionally back up *target*, then os.replace."""
    try:
        with open(tmp, "rb") as fh:
            os.fsync(fh.fileno())
    except OSError:
        logger.debug("Could not fsync temp file %s", tmp, exc_info=True)
    if backup:
        backup_existing_file(target)
    os.replace(tmp, target)
    _fsync_dir(target.parent)
    return target


def backup_existing_file(path: PathLike) -> Path | None:
    """Copy *path* to its ``.bak`` sibling if it exists; else return None.

    The backup itself is written atomically.  Failures propagate so a
    caller that asked for a backup never silently overwrites the only
    copy of a file.
    """
    target = Path(path)
    if not target.is_file():
        return None
    dest = backup_path_for(target)
    tmp = _make_tmp(dest)
    try:
        shutil.copy2(target, tmp)
        _replace_tmp(tmp, dest, backup=False)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return dest


def atomic_write_bytes(path: PathLike, data: bytes, *, backup: bool = False) -> Path:
    """Atomically write *data* to *path* (tmp file + os.replace)."""
    target = Path(path)
    tmp = _make_tmp(target)
    try:
        tmp.write_bytes(data)
        return _replace_tmp(tmp, target, backup)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def atomic_write_text(
    path: PathLike, text: str, encoding: str = "utf-8", *, backup: bool = False
) -> Path:
    """Atomically write *text* to *path* (tmp file + os.replace)."""
    return atomic_write_bytes(path, text.encode(encoding), backup=backup)


def atomic_copy_file(src: PathLike, dst: PathLike, *, backup: bool = False) -> Path:
    """Atomically copy *src* to *dst*, preserving file metadata."""
    target = Path(dst)
    tmp = _make_tmp(target)
    try:
        shutil.copy2(src, tmp)
        return _replace_tmp(tmp, target, backup)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


@contextmanager
def atomic_output_path(path: PathLike, *, backup: bool = False) -> Iterator[Path]:
    """Yield a temp path to write to; replace *path* with it on success.

    For writers that need a real file handle/path (zipfile, the .db0
    packer).  On exception the temp file is removed and *path* keeps
    its previous contents.
    """
    target = Path(path)
    tmp = _make_tmp(target)
    try:
        yield tmp
        _replace_tmp(tmp, target, backup)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
