#!/usr/bin/env python3
"""Smart-terrain / waypoint-chain service -- gated file writing.

Owns the output-directory validation, the atomic writes of the four
generated files and the VFS-mount mirror.  Returns the list of written
paths plus a structured rejection payload (or ``None``) so the caller
never has to duplicate the write-target logic.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from atomic_io import atomic_write_bytes  # noqa: E402
from path_security import (  # noqa: E402
    WriteTargetError,
    safe_join,
    validate_write_target,
)
from smart_terrain_paths import (  # noqa: E402
    ROOT,
    STUDIO_DIR,
    UNPACKED_DIR,
)


def _resolve_output_root(
        payload: dict[str, Any],
        smart_name: str,
        level_name: str,
) -> tuple[Path | None, dict[str, Any] | None]:
    """Validate the requested output directory (or the default export).

    Returns ``(root, None)`` when writing is allowed or disabled, or
    ``(None, rejection)`` when the target is disallowed.  Kept separate
    from the atomic writes so callers can enforce the allowlist before
    spending time resolving a level (and even when the level is not
    installed at all).
    """
    if not payload.get("write_files", True):
        return None, None
    try:
        root = validate_write_target(
            payload.get("output_dir")
            or (STUDIO_DIR / "exports" / f"SmartTerrain_{smart_name}_{level_name}" / "gamedata"),
            allowed_roots=[ROOT], purpose="smart terrain output_dir")
    except WriteTargetError as exc:
        return None, {"ok": False, "code": "WRITE_TARGET_REJECTED",
                    "error": str(exc), "written_files": []}
    return root, None


def _write_bundle_files(
        contents: dict[str, Any],
        payload: dict[str, Any],
        level_name: str,
        smart_name: str,
) -> tuple[list[str], dict[str, Any] | None]:
    """Write the bundle (and mirror it into the VFS mount).

    Returns ``(written_files, error_payload)``; ``error_payload`` is a
    structured rejection when the requested output directory is not
    allowed, otherwise ``None``.
    """
    if not payload.get("write_files", True):
        return [], None
    export_root, rejection = _resolve_output_root(
        payload, smart_name, level_name)
    if rejection is not None:
        return [], rejection

    written_files: list[str] = []
    for rel_key, content_key, enc in (
        ("smart_rel", "smart_ltx", "cp1251"),
        ("logic_rel", "logic_ltx", "cp1251"),
        ("waypoints_rel", "waypoints_ltx", "cp1251"),
        ("lua_rel", "lua_script", "utf-8"),
    ):
        target = safe_join(export_root, contents[rel_key])
        atomic_write_bytes(target, contents[content_key].encode(enc, errors="replace"))
        written_files.append(str(target))

    # Also mirror into .studio_cache/vfs_mount/configs/scripts/<level>/smart/ so list_level_smart_terrains sees it
    unpacked_smart = safe_join(UNPACKED_DIR, contents["smart_rel"])
    unpacked_logic = safe_join(UNPACKED_DIR, contents["logic_rel"])
    atomic_write_bytes(unpacked_smart, contents["smart_ltx"].encode("cp1251", errors="replace"))
    atomic_write_bytes(unpacked_logic, contents["logic_ltx"].encode("cp1251", errors="replace"))
    return written_files, None