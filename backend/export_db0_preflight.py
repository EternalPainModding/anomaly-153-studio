#!/usr/bin/env python3
"""
backend/export_db0_preflight.py — Resolve and validate a .db0 export request.

Extracted from backend/export_db0.py (R1 monolith split).  Every early return
keeps its original code / http_status / message so callers see the same report.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import export_access as exa
from export_quest_gate import _validate_quest_edits_for_export
from path_security import (
    _UNSAFE_COMPONENT_CHARS,
    safe_join,
    sanitize_component,
)
from export_db0_context import ExportContext


def _archive_basename_before_cap(name: str, fallback: str) -> str:
    """Same rules as ``sanitize_component`` before the 128-character cap."""
    text = str(name or "").replace("\\", "/").split("/")[-1].strip()
    text = _UNSAFE_COMPONENT_CHARS.sub("_", text).strip("._")
    if not text or text in (".", ".."):
        return fallback
    return text


def build_request(
    payload: Dict[str, Any],
    state: Optional[Dict[str, Any]],
    projects_dir: Path,
    exports_dir: Path,
    st: Dict[str, Any],
) -> Tuple[Optional[ExportContext], Optional[Dict[str, Any]]]:
    """Resolve defaults, validate names/project/deploy targets, return (ctx, error)."""
    if state is None:
        state = exa.CURRENT_STATE
    if projects_dir is None:
        projects_dir = exa.PROJECTS_DIR
    if exports_dir is None:
        exports_dir = exa.EXPORTS_DIR

    ctx = ExportContext(
        payload=payload, state=state, projects_dir=projects_dir,
        exports_dir=exports_dir, st=st,
    )

    ctx.project = sanitize_component(
        payload.get("project") or st.get("active_project") or "default")
    # Paket R audit: an unbounded mod_name became a >255-byte file
    # name (tm_<mod>.ltx / MO2 dir) and an uncaught OSError (500).
    # Reject honestly instead of truncating silently.
    if len(str(payload.get("mod_name") or "")) > 128:
        return None, {
            "ok": False, "code": "INVALID_MOD_NAME",
            "http_status": 400,
            "error": "'mod_name' must be at most 128 characters; "
                     "nothing was exported",
        }
    ctx.mod_name = re.sub(
        r"[^a-zA-Z0-9_\-]", "_",
        str(payload.get("mod_name", "Anomaly_Studio_Custom_Mod")))
    # archive_name is user input: reduce to a bare file name so it can
    # never contain path separators or traversal segments.
    archive_fallback = f"zzz_{ctx.mod_name.lower()}.db0"
    raw_archive_name = payload.get("archive_name") or archive_fallback
    archive_basename_full = _archive_basename_before_cap(
        raw_archive_name, archive_fallback)
    ctx.archive_name = sanitize_component(raw_archive_name or archive_fallback)
    if not ctx.archive_name.endswith(".db0"):
        ctx.archive_name += ".db0"
    ctx.archive_name_truncated = len(archive_basename_full) > 128

    with exa._STATE_LOCK:
        ctx.state_project = str(state.get("project") or "default")
        ctx.quest_edits_snapshot = copy.deepcopy(state.get("quest_edits", {}))
        ctx.active_level = str(state.get("active_level") or "l01_escape")
    # Export project gate (Paket L): an unknown project (no
    # project.anomaly manifest and not the active in-memory project)
    # is an honest error, never a silently created project tree with
    # an empty export.  force=true overrides validation, not this.
    # The active project may export before its first manifest save
    # (first-run "default"); save_manifest below materialises it.
    manifest_file = safe_join(projects_dir, ctx.project, "project.anomaly")
    if ctx.project != ctx.state_project and not manifest_file.is_file():
        exa.append_log(
            "ERROR",
            f"Export refused: project '{ctx.project}' does not exist "
            f"(no project.anomaly manifest; active project is "
            f"'{ctx.state_project}'). Create or switch to it first.",
            f"Экспорт отклонён: проект '{ctx.project}' не существует.",
            category="export",
        )
        return None, {
            "ok": False,
            "code": "PROJECT_NOT_FOUND",
            "http_status": 404,
            "error": f"Project '{ctx.project}' does not exist (no "
                     f"projects/{ctx.project}/project.anomaly manifest "
                     f"and it is not the active project "
                     f"'{ctx.state_project}'); refusing to create it "
                     "silently and export an empty archive. Create "
                     "the project first or export the active one.",
            "project": ctx.project,
            "active_project": ctx.state_project,
        }
    # State used for both the export gate and the collector: the active
    # project's in-memory state, or the non-active project's own autosave
    # (never the active project's state, which would leak its graphs and
    # dialogs into this export).
    ctx.project_state = state
    if ctx.project != ctx.state_project:
        # Exporting a non-active project must use *its* autosave, not
        # the active project's in-memory quest edits (data leak).
        state_file = safe_join(projects_dir, ctx.project, "autosave",
                               "state_latest.json")
        ctx.quest_edits_snapshot = {}
        ctx.project_state = {}
        if state_file.is_file():
            try:
                loaded_state = json.loads(state_file.read_text(encoding="utf-8"))
                if not isinstance(loaded_state, dict):
                    raise ValueError("autosave state is not an object")
                ctx.quest_edits_snapshot = loaded_state.get("quest_edits") or {}
                ctx.project_state = loaded_state
                ctx.active_level = str(loaded_state.get("active_level")
                                       or ctx.active_level)
            except Exception as exc:
                return None, {
                    "ok": False, "code": "CORRUPT_AUTOSAVE_STATE",
                    "error": f"Autosave state of project '{ctx.project}' is "
                             f"corrupt ({type(exc).__name__}: {exc}); "
                             "export aborted",
                }
    if not isinstance(ctx.quest_edits_snapshot, dict):
        ctx.quest_edits_snapshot = {}

    # Export gate (audit fix): validate the merged quest source set the
    # export ships (persisted graphs, project-scoped overrides, legacy
    # edits) BEFORE writing anything; real errors block the export unless
    # force=true.  No context == the exact legacy quest_edits-only gate.
    ctx.validation = _validate_quest_edits_for_export(
        ctx.quest_edits_snapshot,
        state=ctx.project_state,
        project=ctx.project,
        overrides_path=projects_dir.parent
        / "index" / "quests_custom_overrides.json",
    )
    if ctx.validation["error_count"] and not payload.get("force"):
        exa.append_log(
            "ERROR",
            f"Export blocked by quest-graph validation: "
            f"{ctx.validation['error_count']} error(s), "
            f"{ctx.validation['warn_count']} warning(s). "
            "Fix them or export with force=true.",
            f"Экспорт заблокирован проверкой графа квестов: "
            f"{ctx.validation['error_count']} ошибок, "
            f"{ctx.validation['warn_count']} предупреждений.",
            category="export",
        )
        return None, {
            "ok": False,
            "code": "EXPORT_VALIDATION_FAILED",
            "error": "Quest-graph validation failed; export blocked "
                     "(pass force=true to export anyway)",
            "validation": ctx.validation,
            "validation_warnings": ctx.validation["warnings"],
            "warnings": ctx.validation["warnings"],
        }

    # M-1: legacy quest_edits fallback only; primary sources are
    # persisted graphs + quests_custom_overrides (export_collector).
    ctx.quest_edits_snapshot = {
        tid: (tdata if isinstance(tdata, dict) else {})
        for tid, tdata in ctx.quest_edits_snapshot.items()
    }

    # Deploy targets are validated up front too: requesting a deploy
    # without a valid target path is an error, never a silent ok:true
    # that deployed nowhere.
    ctx.target_mode = payload.get("deploy_target", "exports")
    if ctx.target_mode not in ("exports", "anomaly_mods", "mo2_mod", "both"):
        return None, {
            "ok": False, "code": "INVALID_DEPLOY_TARGET",
            "error": f"Unknown deploy_target: {ctx.target_mode!r}",
            "validation": ctx.validation,
            "validation_warnings": ctx.validation["warnings"],
            "warnings": ctx.validation["warnings"],
        }
    deploy_problems: List[str] = []
    if ctx.target_mode in ("anomaly_mods", "both"):
        anom_path = st.get("anomaly_path") or ""
        if not anom_path or not (Path(anom_path) / "mods").is_dir():
            deploy_problems.append(
                f"anomaly_mods deploy requested but "
                f"'{anom_path or '(unset)'}/mods' is not an existing directory")
    if ctx.target_mode in ("mo2_mod", "both"):
        mo2_path = st.get("mo2_path") or ""
        mo2_ok = bool(mo2_path) and (
            (Path(mo2_path) / "mods").is_dir() or Path(mo2_path).is_dir())
        if not mo2_ok:
            deploy_problems.append(
                f"mo2_mod deploy requested but MO2 path "
                f"'{mo2_path or '(unset)'}' is not an existing directory")
    if deploy_problems:
        return None, {
            "ok": False, "code": "DEPLOY_TARGET_INVALID",
            "error": "; ".join(deploy_problems),
            "validation": ctx.validation,
            "validation_warnings": ctx.validation["warnings"],
            "warnings": ctx.validation["warnings"],
        }

    return ctx, None