#!/usr/bin/env python3
"""Strict, all-or-nothing commit of a generated smart-terrain bundle.

Encodes the generated files before writing and writes the export tree plus
the two VFS-mirror copies.  A character the target encoding cannot
represent is refused before any write; an I/O failure restores every file
that was created or replaced, so a failed commit never leaves a partial
bundle behind.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from atomic_io import atomic_write_bytes
from path_security import safe_join
from smart_terrain_encoding import encode_bundle

_REL_CONTENT = (
    ("smart_rel", "smart_ltx"),
    ("logic_rel", "logic_ltx"),
    ("waypoints_rel", "waypoints_ltx"),
    ("lua_rel", "lua_script"),
)
_MIRROR = (
    ("smart_rel", "smart_ltx"),
    ("logic_rel", "logic_ltx"),
)


def _snapshot(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except OSError:
        return None


def _restore(path: Path, original: bytes | None) -> None:
    try:
        if original is None:
            path.unlink(missing_ok=True)
        else:
            atomic_write_bytes(path, original)
    except OSError:
        pass


def write_encoded_bundle(
        export_root: Path,
        contents: dict[str, Any],
        unpacked_root: Path,
) -> tuple[list[str], dict[str, Any] | None]:
    """Write the bundle and mirror, rolling back any partial writes.

    Returns ``(written_export_paths, None)`` on success or
    ``([], rejection)`` on an encoding refusal / I/O failure.
    """
    encoded, rejection = encode_bundle(contents)
    if rejection is not None:
        return [], rejection

    written: list[tuple[Path, bytes | None]] = []
    export_paths: list[str] = []
    try:
        for rel_key, content_key in _REL_CONTENT:
            target = safe_join(export_root, contents[rel_key])
            written.append((target, _snapshot(target)))
            atomic_write_bytes(target, encoded[content_key])
            export_paths.append(str(target))
        for rel_key, content_key in _MIRROR:
            target = safe_join(unpacked_root, contents[rel_key])
            written.append((target, _snapshot(target)))
            atomic_write_bytes(target, encoded[content_key])
    except OSError as exc:
        for target, original in reversed(written):
            _restore(target, original)
        return [], {
            "ok": False,
            "code": "WRITE_FAILED",
            "http_status": 500,
            "error": (f"failed to write the smart-terrain bundle: {exc}; "
                      "partial files were restored"),
            "written_files": [],
        }
    return export_paths, None