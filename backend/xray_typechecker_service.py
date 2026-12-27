#!/usr/bin/env python3
"""
S.T.A.L.K.E.R. Anomaly 1.5.3 Studio — 7-Stage X-Ray Mod Typechecker Service
(`xray_typechecker_service.py`)

Validates a `gamedata/` mod directory across 7 stages before export to prevent
common X-Ray Monolith 1.5.3 engine crashes and quest/logic bugs:
  1. gvid_check: Validates all GVID values in scripts & LTX against level_name range
     in `index/game_graph_gvids.json` (e.g. l01_escape = 362..640).
  2. dialog_xml_include_check: Verifies all dialog IDs added via
     `on_specific_character_dialog_list` (`dialog_list:add("...")`) are reachable
     via `gamedata/configs/gameplay/dialogs_<level>.xml` (including `#include` resolution)
     for `CXML_IdToIndex<CPhraseDialog>::GetById`.
  3. lua_callback_check: Verifies all `<action>` and `<precondition>` references
     (`module.func_name`) in dialog XMLs exist as `function func_name(` in
     `gamedata/scripts/module.script` (or vanilla unpacked scripts).
  4. string_table_check: Verifies all `<text>` IDs in dialog XMLs and `title`, `descr`,
     `inv_name`, `description` keys in mod LTX files against `gamedata/configs/text/eng/*.xml`.
  5. ogf_visual_check: Verifies all `visual = ...` paths in `gamedata/configs/**/*.ltx`
     exist in `.studio_cache/vfs_mount/meshes/` and/or `gamedata/meshes/`, and automatically
     copies missing meshes from `.studio_cache/vfs_mount/meshes/` into `gamedata/meshes/`.
  6. pickup_callback_check: Checks quest scripts for `actor_on_item_take` and
     `story_objects.register` usage so quest item pickups advance reliably across levels.
  7. alao_lua_check: Runs an ALAO-style static Lua analyzer (`db.actor` caching,
     `table.insert` usage, and bracket/block syntax balance) over `gamedata/scripts/*.script`.

The individual checks live in `xray_typechecker_checks_*.py`; shared cache and
path helpers live in `xray_typechecker_index.py`; Lua source sanitizing lives in
`xray_typechecker_lua_source.py`. This module keeps the public entry point and
re-exports the historical names used by callers and tests.
"""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from typing import Any, Dict, List, Union

sys.path.insert(0, str(Path(__file__).resolve().parent))
from parser_caps import scan_tree_capped  # noqa: E402
from path_security import WriteTargetError, validate_gamedata_target  # noqa: E402
from xray_typechecker_index import (  # noqa: E402
    GVID_INDEX_PATH,
    ROOT_DIR,
    UNPACKED_CONFIGS_DIR,
    UNPACKED_DIR,
    UNPACKED_MESHES_DIR,
    UNPACKED_SCRIPTS_DIR,
    _GVID_CACHE,
    _VANILLA_ENG_STRINGS_CACHE,
    _CACHE_LOCK,
    _contained,
    _level_short_name,
    _load_gvid_index,
    _load_vanilla_eng_string_ids,
    _resolve_gamedata_dir,
    _resolve_level_name,
    invalidate_typechecker_caches,
)
from xray_typechecker_lua_source import (  # noqa: E402
    _script_has_function,
    _strip_lua_comments,
    _strip_lua_comments_and_strings,
    _strip_lua_long_brackets,
)
from xray_typechecker_checks_xml import (  # noqa: E402
    _collect_dialogs_from_xml_with_includes,
    _extract_ltx_string_ids,
    dialog_xml_include_check,
    lua_callback_check,
    string_table_check,
)
from xray_typechecker_checks_lua import (  # noqa: E402
    alao_lua_check,
    gvid_check,
    pickup_callback_check,
)
from xray_typechecker_checks_asset import ogf_visual_check  # noqa: E402

logger = logging.getLogger(__name__)


def _typechecker_blocked_result(
    gd_dir: Path,
    level_name: str,
    reason: str,
    code: str,
) -> Dict[str, Any]:
    """Uniform FAIL result for missing/empty/capped gamedata trees."""
    check_defs = [
        ("gvid_check", "Check 1: Game Graph GVID Range Verification"),
        ("dialog_xml_include_check", "Check 2: Dialog XML & #include Reachability (CXML_IdToIndex<CPhraseDialog>::GetById)"),
        ("lua_callback_check", "Check 3: Dialog XML <action> & <precondition> Lua Callback Verification"),
        ("string_table_check", "Check 4: String Table ID Verification (Dialog XMLs & LTX -> text/eng/*.xml)"),
        ("ogf_visual_check", "Check 5: OGF Visual Mesh Verification & Auto-Bundle into gamedata/meshes/"),
        ("pickup_callback_check", "Check 6: Quest Item Pickup Callback (actor_on_item_take & story_objects.register)"),
        ("alao_lua_check", "Check 7: ALAO Static Lua Check (Syntax Balance, db.actor Caching, table.insert)"),
    ]
    checks = [
        {
            "id": cid,
            "name": name,
            "ok": False,
            "status": "failed",
            "errors": [f"[{cid}] Not run: {reason}"],
            "warnings": [],
        }
        for cid, name in check_defs
    ]
    return {
        "ok": False,
        "code": code,
        "error": reason,
        "level_name": level_name,
        "gamedata_dir": str(gd_dir),
        "checks": checks,
        "errors": [reason],
        "warnings": [],
        "summary": {
            "total_checks": len(checks),
            "passed_checks": 0,
            "failed_checks": len(checks),
            "error_count": 1,
            "warning_count": 0,
        },
    }


def run_xray_mod_typechecker(
    gamedata_dir: Union[str, Path],
    level_name: str = "l01_escape",
) -> Dict[str, Any]:
    """
    Runs all 7 X-Ray Anomaly 1.5.3 pre-export validation checks on `gamedata_dir`
    and returns `{"ok": bool, "checks": [...], "errors": [...], "warnings": [...]}`.
    """
    gd_dir = _resolve_gamedata_dir(gamedata_dir)
    try:
        # The OGF check copies meshes into gamedata: a payload-chosen
        # directory is a write target and must be an explicit project/
        # export gamedata directory -- never $HOME, /tmp or an arbitrary
        # path inside the Studio tree.
        active_project = None
        try:
            import project_scope
            active_project = project_scope.active_project_id()
        except Exception:
            logger.debug("Could not resolve active project for typechecker",
                         exc_info=True)
        gd_dir = validate_gamedata_target(
            gd_dir, root=ROOT_DIR, project=active_project,
            purpose="typechecker gamedata_dir")
    except WriteTargetError as exc:
        return {
            "ok": False, "code": "WRITE_TARGET_REJECTED", "error": str(exc),
            "level_name": level_name, "gamedata_dir": str(gd_dir),
            "checks": [], "errors": [str(exc)], "warnings": [],
            "summary": {"total_checks": 0, "passed_checks": 0,
                        "failed_checks": 0, "error_count": 1,
                        "warning_count": 0},
        }

    # A missing or empty gamedata must FAIL, not vacuously pass all
    # seven checks because there was nothing to check (B11).  The tree
    # scan is file- and depth-capped (M-5): a giant/deep directory must
    # abort loudly with an error instead of blocking the server.
    if not gd_dir.is_dir():
        reason = f"gamedata directory does not exist: {gd_dir}"
        logger.warning("X-Ray typechecker: %s", reason)
        return _typechecker_blocked_result(
            gd_dir, level_name, reason, "GAMEDATA_MISSING_OR_EMPTY")

    scan_files, scan_truncated, scan_reason = scan_tree_capped(gd_dir)
    if scan_truncated:
        reason = (
            "gamedata scan limit exceeded: "
            + (scan_reason or "scan cap reached"))
        logger.warning("X-Ray typechecker: %s", reason)
        return _typechecker_blocked_result(
            gd_dir, level_name, reason, "GAMEDATA_SCAN_LIMIT_EXCEEDED")
    if not scan_files:
        reason = f"gamedata directory is empty (no files): {gd_dir}"
        logger.warning("X-Ray typechecker: %s", reason)
        return _typechecker_blocked_result(
            gd_dir, level_name, reason, "GAMEDATA_MISSING_OR_EMPTY")

    checks = [
        gvid_check(gd_dir, level_name=level_name),
        dialog_xml_include_check(gd_dir, level_name=level_name),
        lua_callback_check(gd_dir, level_name=level_name),
        string_table_check(gd_dir, level_name=level_name),
        ogf_visual_check(gd_dir, level_name=level_name),
        pickup_callback_check(gd_dir, level_name=level_name),
        alao_lua_check(gd_dir, level_name=level_name),
    ]

    all_errors: List[str] = []
    all_warnings: List[str] = []
    for chk in checks:
        all_errors.extend(chk.get("errors", []))
        all_warnings.extend(chk.get("warnings", []))

    return {
        "ok": len(all_errors) == 0,
        "level_name": level_name,
        "gamedata_dir": str(gd_dir),
        "checks": checks,
        "errors": all_errors,
        "warnings": all_warnings,
        "summary": {
            "total_checks": len(checks),
            "passed_checks": sum(1 for c in checks if c.get("ok")),
            "failed_checks": sum(1 for c in checks if not c.get("ok")),
            "error_count": len(all_errors),
            "warning_count": len(all_warnings),
        },
    }


if __name__ == "__main__":
    import sys

    target_dir = sys.argv[1] if len(sys.argv) > 1 else str(ROOT_DIR / "gamedata")
    target_lvl = sys.argv[2] if len(sys.argv) > 2 else "l01_escape"
    res = run_xray_mod_typechecker(target_dir, target_lvl)
    print(json.dumps(res, indent=2, ensure_ascii=False))



if __name__ == "__main__":
    target_dir = sys.argv[1] if len(sys.argv) > 1 else str(ROOT_DIR / "gamedata")
    target_lvl = sys.argv[2] if len(sys.argv) > 2 else "l01_escape"
    res = run_xray_mod_typechecker(target_dir, target_lvl)
    print(json.dumps(res, indent=2, ensure_ascii=False))
