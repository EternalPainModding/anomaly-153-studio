#!/usr/bin/env python3
"""
backend/export_service.py — Facade over export_quest_gate and export_db0 (M2.1 split).

Existing imports and v010 shims keep working; patchable names live on this module.
"""
from __future__ import annotations

import copy
import json
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from autosave_service import CURRENT_STATE, EXPORTS_DIR, PROJECTS_DIR, _STATE_LOCK
from console_log import append_log  # noqa: F401
from db0_vfs import get_global_vfs  # noqa: F401
from path_security import sanitize_component, safe_join, validate_write_target  # noqa: F401
from spawn_check_service import run_spawn_and_load_check  # noqa: F401

from export_quest_gate import _validate_quest_edits_for_export
from export_db0 import export_project_to_db0


def run_preflight_check(
    payload: Optional[Dict[str, Any]] = None,
    state: Optional[Dict[str, Any]] = None,
    projects_dir: Optional[Path] = None,
    exports_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Unified pre-flight check across Quests, Dialogs, Spawns,
    LTX/DLTX overrides, and Assets.

    Runs the full export validation gate against a temp staging tree
    WITHOUT writing to the project tree and WITHOUT packing an archive.
    Use it to surface blockers (quest-graph errors, corrupt spawn
    overrides, unresolved references, failed spawn/load check) before the
    user commits to an export.

    Returns:
        {
            "ok": bool,
            "checks": [
                {"domain": "quests"|"spawns"|"bundle"|"assets",
                 "ok": bool, "error_count": int, "warn_count": int,
                 "errors": [...], "warnings": [...]},
                ...
            ],
            "summary": {"error_count": int, "warn_count": int,
                        "checks_run": int, "checks_passed": int},
            "errors": [...],
            "warnings": [...],
        }
    """
    payload = dict(payload or {})
    state_was_explicit = state is not None
    if state is None:
        state = CURRENT_STATE
    if projects_dir is None:
        projects_dir = PROJECTS_DIR
    if exports_dir is None:
        exports_dir = EXPORTS_DIR

    with _STATE_LOCK:
        state_project = str(state.get("project") or "default")
    project = sanitize_component(
        payload.get("project") or str(state.get("project") or "default"))
    level = str(payload.get("level") or state.get("active_level")
                or "l01_escape")

    # Non-active project requested: validate it exists (project.anomaly
    # manifest) and use *its* autosave state, never the active project's
    # in-memory quest edits (data leak). Matches the export gate in
    # export_db0.py (export_project_to_db0, lines ~88-133).
    quest_edits_snapshot: Optional[Dict[str, Any]] = None
    spawn_check_state: Optional[Dict[str, Any]] = None
    # The state the requested project actually ships: the active project's
    # in-memory state, or a non-active project's own autosave (empty when it
    # has none -- never the active project's state).
    project_state: Dict[str, Any] = state
    if project != state_project:
        manifest_file = safe_join(projects_dir, project, "project.anomaly")
        if not manifest_file.is_file():
            return {
                "ok": False,
                "code": "PROJECT_NOT_FOUND",
                "error": f"Project '{project}' does not exist (no "
                         f"projects/{project}/project.anomaly manifest "
                         f"and it is not the active project "
                         f"'{state_project}'); refusing to pre-flight an "
                         "empty archive. Create or switch to the project "
                         "first.",
                "project": project,
                "active_project": state_project,
            }
        state_file = safe_join(projects_dir, project, "autosave",
                               "state_latest.json")
        quest_edits_snapshot = {}
        project_state = {}
        if state_file.is_file():
            try:
                loaded_state = json.loads(
                    state_file.read_text(encoding="utf-8"))
                if not isinstance(loaded_state, dict):
                    raise ValueError("autosave state is not an object")
                quest_edits_snapshot = loaded_state.get("quest_edits") or {}
                level = str(loaded_state.get("active_level") or level)
                project_state = loaded_state
                spawn_check_state = loaded_state
            except Exception as exc:
                return {
                    "ok": False, "code": "CORRUPT_AUTOSAVE_STATE",
                    "error": f"Autosave state of project '{project}' is "
                             f"corrupt ({type(exc).__name__}: {exc}); "
                             "pre-flight aborted",
                }

    checks: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []

    def _merge(domain: str, report: Dict[str, Any]) -> None:
        checks.append({
            "domain": domain,
            "ok": bool(report.get("ok")),
            "error_count": len(report.get("errors", [])),
            "warn_count": len(report.get("warnings", [])),
            "errors": list(report.get("errors", [])),
            "warnings": list(report.get("warnings", [])),
        })
        errors.extend(report.get("errors", []))
        warnings.extend(report.get("warnings", []))

    # --- 1. Quests: merged quest-graph validation gate ----------------------
    # Validate the same source set the export ships (persisted graphs,
    # project-scoped overrides, legacy edits, inline single node) so broken
    # new-format quests/graphs can never pass the gate.  No context ==
    # the exact legacy quest_edits-only gate.
    overrides_path = projects_dir.parent / "index" / "quests_custom_overrides.json"
    if quest_edits_snapshot is None:
        with _STATE_LOCK:
            quest_edits_snapshot = copy.deepcopy(
                state.get("quest_edits", {}))
    if not isinstance(quest_edits_snapshot, dict):
        quest_edits_snapshot = {}
    quest_report = _validate_quest_edits_for_export(
        quest_edits_snapshot,
        state=project_state,
        project=project,
        overrides_path=overrides_path,
        single_quest_id=payload.get("single_quest_id"),
        single_quest_node=payload.get("single_quest_node"),
    )
    _merge("quests", quest_report)

    # --- 2, 3 & 4. Staging tree + bundle + reference checks -----------
    staging_ok = False
    try:
        with tempfile.TemporaryDirectory(
                prefix="anomaly_preflight_stage_") as stage_tmp:
            staging_gd = Path(stage_tmp) / "gamedata"
            staging_gd.mkdir(parents=True, exist_ok=True)
            gd_dir = safe_join(projects_dir, project, "gamedata")
            if gd_dir.is_dir():
                shutil.copytree(gd_dir, staging_gd, symlinks=True,
                                dirs_exist_ok=True)

            mod_name = str(payload.get("mod_name") or "Anomaly_Studio_Custom_Mod")
            try:
                import export_collector  # deferred
                ep = export_collector.collect_project_export_payload(
                    project=project,
                    state=project_state,
                    projects_dir=projects_dir,
                    mod_name=mod_name,
                    level=level,
                    quest_edits_legacy=quest_edits_snapshot,
                    root_dir=projects_dir.parent,
                )
                for w in ep.get("warnings") or []:
                    warnings.append(w)
                for e in ep.get("errors") or []:
                    errors.append(e)
                export_collector.apply_export_payload_to_gamedata(staging_gd, ep)
            except Exception as exc:  # pragma: no cover - defensive
                _merge("bundle", {
                    "ok": False,
                    "errors": [{"severity": "ERROR",
                                "code": "PREFLIGHT_COLLECTOR_FAILED",
                                "message_en": f"Export collector failed: {exc}",
                                "message_ru": f"Export collector failed: {exc}"}],
                    "warnings": [],
                })

            # 3. Bundle: spawn overrides + quest items + LTX/DLTX overrides
            try:
                import export_bundle  # deferred: avoids circular import
                br = export_bundle.bundle_into_gamedata(
                    projects_dir.parent, project, staging_gd)
                _merge("bundle", {
                    "ok": not br.get("errors"),
                    "errors": list(br.get("errors", [])),
                    "warnings": list(br.get("warnings", [])),
                })
            except Exception as exc:  # pragma: no cover - defensive
                _merge("bundle", {
                    "ok": False,
                    "errors": [{"severity": "ERROR",
                                "code": "PREFLIGHT_BUNDLE_FAILED",
                                "message_en": f"Bundle check failed: {exc}",
                                "message_ru": f"Проверка комплекта не удалась: {exc}"}],
                    "warnings": [],
                })

            # 4. Assets (incl. Dialogs): reference/typechecker validation
            try:
                import export_bundle  # deferred
                vfs = get_global_vfs()
                ar = export_bundle.reference_validation(
                    staging_gd, level=level, vfs=vfs)
                _merge("assets", {
                    "ok": not ar.get("errors"),
                    "errors": list(ar.get("errors", [])),
                    "warnings": list(ar.get("warnings", [])),
                })
            except Exception as exc:  # pragma: no cover - defensive
                _merge("assets", {
                    "ok": False,
                    "errors": [{"severity": "ERROR",
                                "code": "PREFLIGHT_ASSETS_FAILED",
                                "message_en": f"Asset/reference check failed: {exc}",
                                "message_ru": f"Проверка ресурсов не удалась: {exc}"}],
                    "warnings": [],
                })
            staging_ok = True
    except Exception as exc:  # pragma: no cover - defensive
        staging_err = {
            "severity": "ERROR",
            "code": "PREFLIGHT_STAGING_FAILED",
            "message_en": f"Could not build pre-flight staging tree: {exc}",
            "message_ru": f"Не удалось создать дерево проверки: {exc}",
        }
        _merge("bundle", {"ok": False, "errors": [staging_err],
                          "warnings": []})
        _merge("assets", {"ok": False, "errors": [staging_err],
                          "warnings": []})

    # --- 5. Spawns: spawn/load check against the indexed Anomaly install
    try:
        if project != state_project:
            spawn_check_state = project_state
        elif spawn_check_state is None and state_was_explicit:
            spawn_check_state = state
        if spawn_check_state is None:
            sr = run_spawn_and_load_check({"level": level})
        else:
            sr = run_spawn_and_load_check(
                {"level": level},
                state=spawn_check_state,
            )
        spawn_errors = []
        spawn_warnings = []
        for check in sr.get("checks", []) or []:
            status = check.get("status")
            entry = {
                "severity": "ERROR" if status == "FAIL" else "WARN",
                "code": check.get("code", "SPAWN_CHECK"),
                "message_en": check.get("msg_en", ""),
                "message_ru": check.get("msg_ru", check.get("msg_en", "")),
            }
            if status == "FAIL":
                spawn_errors.append(entry)
            elif status == "WARN":
                spawn_warnings.append(entry)
            # PASS checks are healthy: never counted as a warning or error.
        _merge("spawns", {
            "ok": bool(sr.get("ok")) and not spawn_errors,
            "errors": spawn_errors,
            "warnings": spawn_warnings,
        })
    except Exception as exc:  # pragma: no cover - defensive
        _merge("spawns", {
            "ok": False,
            "errors": [{"severity": "ERROR",
                        "code": "PREFLIGHT_SPAWNS_FAILED",
                        "message_en": f"Spawn/load check failed: {exc}",
                        "message_ru": f"Проверка спавна не удалась: {exc}"}],
            "warnings": [],
        })

    ok = not errors
    return {
        "ok": ok,
        "checks": checks,
        "summary": {
            "error_count": len(errors),
            "warn_count": len(warnings),
            "checks_run": len(checks),
            "checks_passed": sum(1 for c in checks if c["ok"]),
        },
        "errors": errors,
        "warnings": warnings,
    }
