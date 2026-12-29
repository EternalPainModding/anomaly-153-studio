#!/usr/bin/env python3
"""Strict, all-or-nothing writer for generated dialog bundles (R1 fix).

``save_project_dialog`` used to write the bundle with
``content.encode(enc, errors="replace")`` and return ``ok=True`` even when a
write failed, so characters cp1251 cannot represent (emoji, CJK, ...) were
silently rewritten as ``?`` and the dialog still looked saved.  This helper
pre-encodes every payload before touching disk, snapshots the previous bytes
of every target and rolls them back if a write fails, returning a typed error
instead of a half-written or corrupted bundle.

It also rejects malformed bundle entries (non-string paths/text, duplicate
targets and traversal attempts) before anything is written.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from atomic_io import atomic_write_bytes
from path_security import PathTraversalError, safe_join


Error = Dict[str, str]


def _encode_bundle(
    files: Dict[str, str], target_root: Path
) -> Tuple[Optional[List[Tuple[Path, bytes]]], Optional[Error]]:
    """Validate and pre-encode every target; return ``(encoded, error)``."""
    encoded: List[Tuple[Path, bytes]] = []
    seen = set()
    for rel_path, content in files.items():
        if not isinstance(rel_path, str) or not rel_path.strip():
            return None, {
                "ok": False,
                "code": "DIALOG_BUNDLE_INVALID",
                "error": "bundle entry path must be a non-empty string",
            }
        if not isinstance(content, str):
            return None, {
                "ok": False,
                "code": "DIALOG_BUNDLE_INVALID",
                "error": f"bundle entry {rel_path!r} must be a string",
            }
        rel = rel_path.replace("\\", "/")
        if rel.startswith("gamedata/"):
            rel = rel[len("gamedata/"):]
        try:
            target = safe_join(target_root, rel)
        except PathTraversalError as exc:
            return None, {
                "ok": False,
                "code": "DIALOG_PATH_REJECTED",
                "error": str(exc),
            }
        if target in seen:
            return None, {
                "ok": False,
                "code": "DIALOG_BUNDLE_INVALID",
                "error": f"duplicate bundle target: {target}",
            }
        seen.add(target)
        encoding = "utf-8" if rel.endswith(".script") else "cp1251"
        try:
            data = content.encode(encoding)
        except UnicodeEncodeError as exc:
            char = content[exc.start] if 0 <= exc.start < len(content) else ""
            return None, {
                "ok": False,
                "code": "DIALOG_ENCODING_NOT_REPRESENTABLE",
                "error": f"{target.name} is not representable in {encoding} "
                         f"(U+{ord(char):04X} at offset {exc.start})",
            }
        encoded.append((target, data))
    return encoded, None


def _rollback(snapshots: List[Tuple[Path, Optional[bytes], bool]]) -> None:
    """Restore previous bytes (or remove new files) for *snapshots*."""
    for target, old, existed in reversed(snapshots):
        try:
            if existed and old is not None:
                atomic_write_bytes(target, old)
            elif not existed:
                target.unlink(missing_ok=True)
        except OSError:
            pass


def write_verified_dialog_bundle(
    bundle: Optional[Dict[str, Any]], target_root: Path
) -> Optional[Error]:
    """Write *bundle* only when the linker verified it; typed error otherwise.

    The linker can return ``ok: False`` with a populated ``files`` map (strict
    verification failed).  Persisting that would write an incomplete bundle
    and must never be reported as a successful save.
    """
    if not isinstance(bundle, dict) or not bundle.get("ok"):
        info = bundle if isinstance(bundle, dict) else {}
        return {
            "ok": False,
            "code": info.get("code") or "DIALOG_BUNDLE_UNVERIFIED",
            "error": info.get("error")
                     or "Generated dialog bundle failed verification; nothing was written.",
        }
    files = bundle.get("files")
    if not isinstance(files, dict) or not files:
        return {
            "ok": False,
            "code": "DIALOG_BUNDLE_INVALID",
            "error": "Generated dialog bundle has no file map; nothing was written.",
        }
    return write_dialog_bundle(files, target_root)


def write_dialog_bundle(files: Dict[str, str], target_root: Path) -> Optional[Error]:
    """Write a dialog bundle with strict encoding; ``None`` on success.

    Returns a typed error dict (``DIALOG_ENCODING_NOT_REPRESENTABLE``,
    ``DIALOG_PATH_REJECTED``, ``DIALOG_BUNDLE_INVALID`` or
    ``DIALOG_WRITE_FAILED``) and leaves the targets untouched when anything
    cannot be fully written.  ``.script`` files are UTF-8, everything else
    cp1251, matching the bundle layout.
    """
    encoded, error = _encode_bundle(files, target_root)
    if error is not None:
        return error

    snapshots: List[Tuple[Path, Optional[bytes], bool]] = []
    try:
        for target, data in encoded:
            existed = target.exists()
            old = target.read_bytes() if existed else None
            snapshots.append((target, old, existed))
            target.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(target, data)
    except Exception as exc:  # pragma: no cover - disk failures
        _rollback(snapshots)
        return {"ok": False, "code": "DIALOG_WRITE_FAILED", "error": str(exc)}
    return None
