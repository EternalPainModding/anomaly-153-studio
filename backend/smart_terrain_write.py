#!/usr/bin/env python3
"""Smart-terrain / waypoint-chain service -- gated file writing.

Owns the output-directory validation and delegates the strict,
all-or-nothing commit to ``smart_terrain_commit``.  Returns the list of
written paths plus a structured rejection payload (or ``None``) so the
caller never has to duplicate the write-target logic.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from atomic_io import atomic_write_bytes  # noqa: E402,F401
from path_security import (  # noqa: E402
    WriteTargetError,
    safe_join,  # noqa: F401
    validate_write_target,
)
from smart_terrain_commit import write_encoded_bundle  # noqa: E402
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
    from the commit so the allowlist is enforced before level resolution
    (and even when the level is not installed).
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
    """Validate the target and commit the bundle strictly (see commit)."""
    if not payload.get("write_files", True):
        return [], None
    export_root, rejection = _resolve_output_root(
        payload, smart_name, level_name)
    if rejection is not None:
        return [], rejection
    return write_encoded_bundle(export_root, contents, UNPACKED_DIR)
