"""Export-gate typechecker reference-integrity validation.

OGF visuals that exist in the packed .db0 VFS are downgraded to
warnings (the game provides the mesh; only the bundle copy is missing).
Returns {errors, warnings, typechecker}.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List

from export_diagnostics import _error, _warn, logger
from parser_caps import scan_tree_capped


# Typechecker checks whose errors are reference-integrity problems
# (broken string/mesh/dialog/callback/GVID references) and therefore
# block the export.  Pickup-callback and ALAO style checks are
# advisory: the generated spawn scripts legitimately have no
# actor_on_item_take handler.
_BLOCKING_TYPECHECKS = {
    "gvid_check", "dialog_xml_include_check", "lua_callback_check",
    "string_table_check", "ogf_visual_check",
}


def reference_validation(gd_dir: Path, level: str = "l01_escape",
                         vfs: Any = None) -> Dict[str, Any]:
    """Typechecker reference-integrity gate over a staged gamedata.

    OGF visuals that exist in the packed .db0 VFS are downgraded to
    warnings (the game provides the mesh; only the bundle copy is
    missing).  Returns {errors, warnings, typechecker}."""
    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    staged_files, staged_truncated, staged_reason = scan_tree_capped(
        Path(gd_dir))
    if staged_truncated:
        return {"errors": [_error(
                    "TYPECHECK_SCAN_LIMIT_EXCEEDED",
                    (staged_reason or "staged gamedata scan exceeded")
                    + "; export blocked instead of validating an "
                    "incomplete tree")],
                "warnings": warnings, "typechecker": None}
    if not staged_files:
        # Nothing staged: the export itself already warns about the
        # empty content; reference checks have nothing to verify.
        return {"errors": [], "warnings": [_warn(
                    "TYPECHECK_SKIPPED_EMPTY",
                    "Reference checks skipped: staged gamedata is empty")],
                "typechecker": None}
    try:
        import xray_typechecker_service as typechecker
        # Performance: the gate only needs the reference-integrity
        # checks.  The advisory pickup/ALAO checks (the expensive
        # Lua stripping over every script) stay available through
        # the full typechecker endpoint; gate outcome is unchanged.
        checks = [
            typechecker.gvid_check(gd_dir, level_name=level),
            typechecker.dialog_xml_include_check(gd_dir, level_name=level),
            typechecker.lua_callback_check(gd_dir, level_name=level),
            typechecker.string_table_check(gd_dir, level_name=level),
            typechecker.ogf_visual_check(gd_dir, level_name=level),
        ]
        result = {
            "ok": all(c.get("ok") for c in checks),
            "checks": checks,
            "summary": {
                "total_checks": len(checks),
                "passed_checks": sum(1 for c in checks if c.get("ok")),
                "failed_checks": sum(1 for c in checks if not c.get("ok")),
                "error_count": sum(len(c.get("errors", [])) for c in checks),
                "warning_count": sum(len(c.get("warnings", [])) for c in checks),
            },
        }
    except Exception as exc:
        logger.warning("Typechecker failed during export gate",
                       exc_info=True)
        return {"errors": [_error(
                    "TYPECHECKER_FAILED",
                    f"Typechecker could not run ({type(exc).__name__}: "
                    f"{exc}); export blocked instead of faking ok")],
                "warnings": warnings, "typechecker": None}
    for check in result.get("checks", []):
        for message in check.get("errors", []):
            if check.get("id") == "ogf_visual_check":
                m = re.search(
                    r"OGF[- ]mesh '([^']+)'",
                    str(message),
                    re.IGNORECASE,
                )
                # Curated quest-item templates use verified vanilla
                # visuals: the game archives provide the mesh even
                # when no installation is indexed here.
                vanilla_visuals = set()
                try:
                    import quest_item_cloner_service as _cloner
                    vanilla_visuals = {
                        t["mesh_rel_posix"]
                        for t in _cloner.VANILLA_QUEST_ITEM_TEMPLATES}
                except Exception:
                    # Paket AQ: was silent -- vanilla-template
                    # visuals then blocked the export as missing
                    # with no hint the template list failed.
                    logger.warning(
                        "Quest-item template list unavailable in "
                        "export gate", exc_info=True)
                if m and m.group(1) in vanilla_visuals:
                    warnings.append(_warn(
                        "OGF_VISUAL_VANILLA_TEMPLATE",
                        f"{message} (verified vanilla template visual; "
                        "the game archives provide the mesh)"))
                    continue
                if m and vfs is not None and vfs.exists(f"meshes/{m.group(1)}"):
                    warnings.append(_warn(
                        "OGF_VISUAL_IN_VFS_ONLY",
                        f"{message} (mesh exists in the packed .db0 "
                        "archives, so the game can load it)"))
                    continue
            if check.get("id") in _BLOCKING_TYPECHECKS:
                errors.append(_error(
                    f"TYPECHECK_{str(check.get('id')).upper()}",
                    str(message)))
            else:
                warnings.append(_warn(
                    f"TYPECHECK_{str(check.get('id')).upper()}",
                    str(message)))
        for message in check.get("warnings", []):
            warnings.append(_warn(
                f"TYPECHECK_{str(check.get('id')).upper()}", str(message)))
    return {"errors": errors, "warnings": warnings,
            "typechecker": {
                "ok": result.get("ok"),
                "summary": result.get("summary"),
                "checks": [{"id": c.get("id"), "ok": c.get("ok"),
                            "error_count": len(c.get("errors", [])),
                            "warning_count": len(c.get("warnings", []))}
                           for c in result.get("checks", [])],
            }}
