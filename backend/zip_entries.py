#!/usr/bin/env python3
"""Zip entry name validation and duplicate-member guards.

Python's :mod:`zipfile` silently accepts duplicate member names (and
emits a ``UserWarning``).  Some archive tools then resolve duplicates
arbitrarily, and a studio export can silently lose the content the
user asked for.  Studio exporters should either resolve a collision
with explicit, documented precedence or fail before writing.

The helpers here are pure and deterministic; :func:`build_zip_entries`
is the single choke point used by the quest/MO2 exporter so a duplicate
cannot reach the archive by accident.
"""
from __future__ import annotations

import re
from typing import Iterable, Iterator

__all__ = [
    "ZipEntryError",
    "ZipEntryCollisionError",
    "normalize_zip_entry_name",
    "build_zip_entries",
    "zip_entry_names",
]

_DRIVE_RE = re.compile(r"^[A-Za-z]:")


class ZipEntryError(ValueError):
    """Raised when a zip member name is not safe/valid."""


class ZipEntryCollisionError(ZipEntryError):
    """Raised when two sources map to the same archive member name."""


def normalize_zip_entry_name(name: str) -> str:
    """Return a normalized POSIX zip member name or raise :class:`ZipEntryError`.

    Rejects empty names, NUL bytes, absolute paths, Windows drive
    letters, backslash tricks and ``..`` segments.  Duplicate slashes
    and ``.`` segments are collapsed; the result is what should be
    written to the archive.
    """
    if not isinstance(name, str):
        raise ZipEntryError(f"Zip entry name must be a string, got {type(name).__name__}")
    text = name.replace("\\", "/")
    if not text or text in (".", ".."):
        raise ZipEntryError(f"Invalid zip entry name: {name!r}")
    if "\x00" in text:
        raise ZipEntryError("Zip entry name contains a NUL byte")
    if text.startswith("/") or _DRIVE_RE.match(text):
        raise ZipEntryError(f"Absolute zip entry name not allowed: {name!r}")
    parts: list[str] = []
    for part in text.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            raise ZipEntryError(f"Zip entry name contains '..': {name!r}")
        parts.append(part)
    if not parts:
        raise ZipEntryError(f"Invalid zip entry name: {name!r}")
    return "/".join(parts)


def build_zip_entries(
    entries: Iterable[tuple[str, bytes]],
    *,
    on_duplicate: str = "error",
) -> list[tuple[str, bytes]]:
    """Build a validated, duplicate-free list of ``(arc_name, data)``.

    ``on_duplicate="error"`` (default) raises
    :class:`ZipEntryCollisionError` on the first duplicate.  The
    exporter resolves known collisions with explicit precedence before
    calling this; callers must not rely on silent last-writer-wins.

    ``on_duplicate="last"`` deterministically replaces the earlier
    payload in place (same member position) and is intended only for
    callers that have already documented the precedence.
    """
    if on_duplicate not in ("error", "last"):
        raise ValueError("on_duplicate must be 'error' or 'last'")
    result: list[tuple[str, bytes]] = []
    index: dict[str, int] = {}
    for name, data in entries:
        if not isinstance(data, (bytes, bytearray, memoryview)):
            raise ZipEntryError(
                f"Zip entry {name!r} payload must be bytes, got {type(data).__name__}")
        arc = normalize_zip_entry_name(name)
        payload = bytes(data)
        if arc in index:
            if on_duplicate == "error":
                raise ZipEntryCollisionError(f"Duplicate zip entry: {arc!r}")
            result[index[arc]] = (arc, payload)
        else:
            index[arc] = len(result)
            result.append((arc, payload))
    return result


def zip_entry_names(entries: Iterable[tuple[str, bytes]]) -> list[str]:
    """Return member names in order (validated, normalized)."""
    return [normalize_zip_entry_name(name) for name, _data in entries]
