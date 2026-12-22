#!/usr/bin/env python3
"""
backend/export_service.py — .db0 Export Service (extracted from v010_core_service, M2.1).

Extracted from backend/v010_core_service.py (M2.1 slice: export_service).
Provides:

1. `_validate_quest_edits_for_export(quest_edits)` — quest-graph validation gate
   for the .db0 export: condlist syntax, give_task edges between edited quests,
   softlock / orphan / infinite-loop checks via `validate_quest_or_dialog_graph`.
   Condlist syntax errors and exit-less cycles are real ERRORs that block the
   export; invalid quest ids / non-object entries are WARNs (exported with
   defaults, never dropped silently).

2. `export_project_to_db0(payload, state=None, projects_dir=None, exports_dir=None)`
   — compiles active project quests, string tables, and placed 3D objects into a
   `tempfile.TemporaryDirectory` staging tree copied from the project gamedata,
   packs a valid Anomaly 1.5.3 `.db0` archive into `exports/`, optionally deploys
   directly to `<anomaly_path>/mods/` or `<mo2_path>/mods/<mod>/db/`, and verifies
   the packed archive by reading back its TOC via `db0_vfs.read_db0_toc`.

   The whole export is built in staging *before* any project file or archive is
   touched: validation (quest graph + bundle + typechecker references + spawn/
   load check) runs strictly before the gate, and a blocked export leaves
   `projects/<p>/gamedata`, the manifest and any previous `.db0` byte-identical.

This module closes over `autosave_service`'s module-level `CURRENT_STATE` /
`_STATE_LOCK` (default level/campaign/dialog and the placed-objects snapshot)
and logs via `console_log.append_log` (category="export").

`state`, `projects_dir` and `exports_dir` default to `autosave_service`'s
module bindings but may be overridden (the v010 backward-compat shim injects
v010's own bindings so tests patching `v010.<name>` keep working).

`v010_core_service` keeps its own backward-compatible `_validate_quest_edits_for_export`
and `export_project_to_db0` shims closing over v010's own module-level globals,
so existing importers and tests keep working through the `v010` namespace.
"""

from __future__ import annotations

import copy
import json
import logging
import re
import shutil
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import autosave_service  # noqa: E402
from autosave_service import (  # noqa: E402
    CURRENT_STATE,
    _STATE_LOCK,
    PROJECTS_DIR,
    EXPORTS_DIR,
)
import console_log  # noqa: E402
from console_log import append_log  # noqa: E402
import db0_vfs  # noqa: E402
import settings_service  # noqa: E402
import spawn_check_service  # noqa: E402
from spawn_check_service import run_spawn_and_load_check  # noqa: E402
from path_security import (  # noqa: E402
    escape_xml_attr,
    escape_xml_text,
    safe_join,
    sanitize_component,
    sanitize_ltx_value,
    validate_identifier,
    WriteTargetError,
    validate_write_target,
)
from atomic_io import (  # noqa: E402
    atomic_copy_file,
    atomic_write_bytes,
    backup_existing_file,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Locking model note (HTTP server and native IPC pool call these services from
# several threads):
# - _STATE_LOCK guards the snapshot of `state` (CURRENT_STATE by default).
# - Foreign callbacks (project service, VFS, bundle, spawn check) are never
#   called under _STATE_LOCK; the state snapshot is taken first, then released.
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# 1. QUEST-GRAPH VALIDATION GATE FOR THE .DB0 EXPORT
# ---------------------------------------------------------------------------
def _validate_quest_edits_for_export(quest_edits: Dict[str, Any]) -> Dict[str, Any]:
    """Quest-graph validation gate for the .db0 export (audit fix).

    Builds a graph from the edited quests (edges = give_task(...) to other
    *edited* quests; references to vanilla quests are not dangling) and runs
    validate_quest_or_dialog_graph on it.
    Condlist syntax errors and exit-less cycles are real ERRORs that block the
    export; invalid quest ids / non-object entries (which the exporter skips)
    are reported as WARNings instead of being dropped silently."""
    issues: List[Dict[str, Any]] = []
    nodes: List[Dict[str, Any]] = []
    edges: List[Dict[str, Any]] = []
    valid_ids = set()
    for tid, tdata in quest_edits.items():
        try:
            valid_ids.add(validate_identifier(tid, "quest id"))
        except (ValueError, TypeError):
            issues.append({
                "severity": "WARN", "code": "INVALID_QUEST_ID",
                "node_id": str(tid),
                "message_en": f"Quest edit with invalid id {tid!r} is skipped in the export.",
                "message_ru": f"Правка квеста с некорректным id {tid!r} пропущена при экспорте.",
            })
            continue
        if not isinstance(tdata, dict):
            issues.append({
                "severity": "WARN", "code": "INVALID_QUEST_EDIT",
                "node_id": str(tid),
                "message_en": f"Quest edit '{tid}' is not an object; exported with defaults.",
                "message_ru": f"Правка квеста '{tid}' не является объектом; экспортируется со значениями по умолчанию.",
            })
            tdata = {}
        nodes.append({
            "id": tid,
            # Paket K: kind-node edits validate as kind nodes
            # (expression grammar), not as empty quests.
            "node_kind": str(tdata.get("node_kind") or ""),
            "condition_expr": str(tdata.get("condition_expr") or ""),
            "action_expr": str(tdata.get("action_expr") or ""),
            "on_complete": str(tdata.get("on_complete") or ""),
            "on_init": str(tdata.get("on_init") or ""),
            "precondition": str(tdata.get("precondition") or ""),
            "cond_0": str(tdata.get("condlist_0") or tdata.get("cond_0") or ""),
            "target_functor": str(tdata.get("target") or ""),
        })
    for node in nodes:
        for field in ("on_complete", "on_init"):
            for target in re.findall(r"give_task\(([A-Za-z0-9_]+)\)", node[field]):
                if target in valid_ids:
                    edges.append({"from": node["id"], "to": target, "label": "give_task"})
    # Deferred import to avoid a circular import with v010_core_service
    # (v010 imports this module lazily inside its shims).
    from v010_core_service import validate_quest_or_dialog_graph  # noqa: E402
    graph = validate_quest_or_dialog_graph(
        {"id": "export_quest_edits", "nodes": nodes, "edges": edges})
    issues.extend(graph.get("issues", []))
    errors = [i for i in issues if i.get("severity") == "ERROR"]
    warnings = [i for i in issues if i.get("severity") != "ERROR"]
    return {
        "ok": not errors,
        "error_count": len(errors),
        "warn_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "issues": issues,
    }


# ---------------------------------------------------------------------------
# 2. WORKING .DB0 EXPORT FOR USER INSTALLS (Anomaly /mods/ + MO2 /mods/<mod>/db/)
# ---------------------------------------------------------------------------
def export_project_to_db0(
    payload: Dict[str, Any],
    state: Optional[Dict[str, Any]] = None,
    projects_dir: Optional[Path] = None,
    exports_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Compiles active project quests, string tables, and placed 3D objects into
    `projects/<project>/gamedata/` and packs a valid Anomaly 1.5.3 `.db0`
    archive:
    - Always writes `exports/<archive_name>.db0`
    - Optionally deploys directly to `<anomaly_path>/mods/<archive_name>.db0` or
      `<mo2_path>/mods/<mod_name>/db/<archive_name>.db0`
    - Verifies the packed `.db0` by reading back its TOC via `db0_vfs.read_db0_toc`!

    `state`, `projects_dir` and `exports_dir` default to autosave_service's
    module bindings but may be overridden (the v010 backward-compat shim
    injects v010's own bindings so tests patching `v010.<name>` keep working).
    """
    if state is None:
        state = CURRENT_STATE
    if projects_dir is None:
        projects_dir = PROJECTS_DIR
    if exports_dir is None:
        exports_dir = EXPORTS_DIR

    st = settings_service.load_settings()
    project = sanitize_component(payload.get("project") or st.get("active_project") or "default")
    # Paket R audit: an unbounded mod_name became a >255-byte file
    # name (tm_<mod>.ltx / MO2 dir) and an uncaught OSError (500).
    # Reject honestly instead of truncating silently.
    if len(str(payload.get("mod_name") or "")) > 128:
        return {"ok": False, "code": "INVALID_MOD_NAME",
                "http_status": 400,
                "error": "'mod_name' must be at most 128 characters; "
                         "nothing was exported"}
    mod_name = re.sub(r"[^a-zA-Z0-9_\-]", "_", str(payload.get("mod_name", "Anomaly_Studio_Custom_Mod")))
    # archive_name is user input: reduce to a bare file name so it can
    # never contain path separators or traversal segments.
    archive_name = sanitize_component(payload.get("archive_name") or f"zzz_{mod_name.lower()}.db0")
    if not archive_name.endswith(".db0"):
        archive_name += ".db0"

    with _STATE_LOCK:
        state_project = str(state.get("project") or "default")
        quest_edits_snapshot = copy.deepcopy(state.get("quest_edits", {}))
        active_level = str(state.get("active_level") or "l01_escape")
    # Export project gate (Paket L): an unknown project (no
    # project.anomaly manifest and not the active in-memory project)
    # is an honest error, never a silently created project tree with
    # an empty export.  force=true overrides validation, not this.
    # The active project may export before its first manifest save
    # (first-run "default"); save_manifest below materialises it.
    manifest_file = safe_join(projects_dir, project, "project.anomaly")
    if project != state_project and not manifest_file.is_file():
        append_log(
            "ERROR",
            f"Export refused: project '{project}' does not exist "
            f"(no project.anomaly manifest; active project is "
            f"'{state_project}'). Create or switch to it first.",
            f"Экспорт отклонён: проект '{project}' не существует.",
            category="export",
        )
        return {
            "ok": False,
            "code": "PROJECT_NOT_FOUND",
            "http_status": 404,
            "error": f"Project '{project}' does not exist (no "
                     f"projects/{project}/project.anomaly manifest "
                     f"and it is not the active project "
                     f"'{state_project}'); refusing to create it "
                     "silently and export an empty archive. Create "
                     "the project first or export the active one.",
            "project": project,
            "active_project": state_project,
        }
    if project != state_project:
        # Exporting a non-active project must use *its* autosave, not
        # the active project's in-memory quest edits (data leak).
        state_file = safe_join(projects_dir, project, "autosave",
                               "state_latest.json")
        quest_edits_snapshot = {}
        if state_file.is_file():
            try:
                loaded_state = json.loads(state_file.read_text(encoding="utf-8"))
                if not isinstance(loaded_state, dict):
                    raise ValueError("autosave state is not an object")
                quest_edits_snapshot = loaded_state.get("quest_edits") or {}
                active_level = str(loaded_state.get("active_level")
                                   or active_level)
            except Exception as exc:
                return {
                    "ok": False, "code": "CORRUPT_AUTOSAVE_STATE",
                    "error": f"Autosave state of project '{project}' is "
                             f"corrupt ({type(exc).__name__}: {exc}); "
                             "export aborted",
                }
    if not isinstance(quest_edits_snapshot, dict):
        quest_edits_snapshot = {}

    # Export gate (audit fix): validate the quest graph BEFORE writing
    # anything; real errors block the export unless force=true.
    validation = _validate_quest_edits_for_export(quest_edits_snapshot)
    if validation["error_count"] and not payload.get("force"):
        append_log(
            "ERROR",
            f"Export blocked by quest-graph validation: "
            f"{validation['error_count']} error(s), {validation['warn_count']} warning(s). "
            "Fix them or export with force=true.",
            f"Экспорт заблокирован проверкой графа квестов: "
            f"{validation['error_count']} ошибок, {validation['warn_count']} предупреждений.",
            category="export",
        )
        return {
            "ok": False,
            "code": "EXPORT_VALIDATION_FAILED",
            "error": "Quest-graph validation failed; export blocked "
                     "(pass force=true to export anyway)",
            "validation": validation,
            "validation_warnings": validation["warnings"],
            "warnings": validation["warnings"],
        }

    # M-1: normalise non-dict quest entries once, before any export
    # loop touches them (previously task-LTX defaulted locally but the
    # string-table loop crashed with AttributeError/HTTP 500).
    quest_edits_snapshot = {
        tid: (tdata if isinstance(tdata, dict) else {})
        for tid, tdata in quest_edits_snapshot.items()
    }

    # Deploy targets are validated up front too: requesting a deploy
    # without a valid target path is an error, never a silent ok:true
    # that deployed nowhere.
    target_mode = payload.get("deploy_target", "exports")
    if target_mode not in ("exports", "anomaly_mods", "mo2_mod", "both"):
        return {
            "ok": False, "code": "INVALID_DEPLOY_TARGET",
            "error": f"Unknown deploy_target: {target_mode!r}",
            "validation": validation,
            "validation_warnings": validation["warnings"],
            "warnings": validation["warnings"],
        }
    deploy_problems: List[str] = []
    if target_mode in ("anomaly_mods", "both"):
        anom_path = st.get("anomaly_path") or ""
        if not anom_path or not (Path(anom_path) / "mods").is_dir():
            deploy_problems.append(
                f"anomaly_mods deploy requested but "
                f"'{anom_path or '(unset)'}/mods' is not an existing directory")
    if target_mode in ("mo2_mod", "both"):
        mo2_path = st.get("mo2_path") or ""
        mo2_ok = bool(mo2_path) and (
            (Path(mo2_path) / "mods").is_dir() or Path(mo2_path).is_dir())
        if not mo2_ok:
            deploy_problems.append(
                f"mo2_mod deploy requested but MO2 path "
                f"'{mo2_path or '(unset)'}' is not an existing directory")
    if deploy_problems:
        return {
            "ok": False, "code": "DEPLOY_TARGET_INVALID",
            "error": "; ".join(deploy_problems),
            "validation": validation,
            "validation_warnings": validation["warnings"],
            "warnings": validation["warnings"],
        }

    # Deferred imports (kept local to avoid top-level circular imports:
    # project_service imports v010_core_service at module top level).
    import project_service  # noqa: E402
    import export_bundle  # noqa: E402

    manifest_before = project_service.load_manifest(project)
    previous_generated = []
    raw_previous = manifest_before.get("generated_gamedata_files") or []
    if isinstance(raw_previous, (list, tuple)):
        for item in raw_previous:
            text = str(item or "").replace("\\", "/").strip().lstrip("/")
            if text and ".." not in text.split("/") and text not in previous_generated:
                previous_generated.append(text)
    gd_dir = safe_join(projects_dir, project, "gamedata")

    # H-2: build the whole export in a fresh staging tree copied from
    # existing project gamedata (so hand-added files stay visible to
    # the validator), after removing files generated by the previous
    # export.  Validation runs against staging; project gamedata,
    # manifest and existing .db0 are only touched after the gate passes.
    with tempfile.TemporaryDirectory(prefix="anomaly_export_stage_") as stage_tmp:
        staging_gd = Path(stage_tmp) / "gamedata"
        if gd_dir.is_dir():
            shutil.copytree(gd_dir, staging_gd, symlinks=True)
        staging_gd.mkdir(parents=True, exist_ok=True)
        for rel in previous_generated:
            try:
                stale = safe_join(staging_gd, rel)
            except Exception:
                continue
            if stale.is_file() or stale.is_symlink():
                try:
                    stale.unlink()
                except OSError:
                    logger.warning("Could not remove stale generated file %s in export staging", stale, exc_info=True)
        for dirname in (
                ("configs", "misc", "task"),
                ("configs", "text", "eng"),
                ("configs", "text", "rus"),
                ("scripts",)):
            (staging_gd.joinpath(*dirname)).mkdir(parents=True, exist_ok=True)
        generated_files = set()

        # 1. Write metadata & custom task LTX
        tasks_rel = f"configs/misc/task/tm_{mod_name.lower()}.ltx"
        tasks_ltx = staging_gd / "configs" / "misc" / "task" / f"tm_{mod_name.lower()}.ltx"
        ltx_lines = [
            f"; Generated by Anomaly Studio v0.1.1-alpha (Author/Credits: EternalPain)",
            f"; Timestamp: {datetime.now().isoformat()}",
            "",
        ]
        for tid, tdata in quest_edits_snapshot.items():
            try:
                tid = validate_identifier(tid, "quest id")
            except ValueError:
                logger.warning("Skipping quest edit with invalid id %r in export", tid)
                continue  # never emit a section header we cannot validate
            try:
                prior = int(tdata.get("prior", 100))
            except (TypeError, ValueError):
                prior = 100
            ltx_lines.append(f"[{tid}]")
            ltx_lines.append(f"icon = {sanitize_ltx_value(tdata.get('icon', 'ui_inGame2_Mesta_evakuatsii'))}")
            ltx_lines.append(f"prior = {prior}")
            ltx_lines.append(f"storyline = {'true' if tdata.get('storyline') else 'false'}")
            ltx_lines.append(f"title = {sanitize_ltx_value(tdata.get('title_id', tid + '_title'))}")
            ltx_lines.append(f"descr = {sanitize_ltx_value(tdata.get('descr_id', tid + '_descr'))}")
            if tdata.get("target"):
                ltx_lines.append(f"target = {sanitize_ltx_value(tdata['target'])}")
            if tdata.get("on_init"):
                ltx_lines.append(f"on_init = {sanitize_ltx_value(tdata['on_init'])}")
            if tdata.get("on_complete"):
                ltx_lines.append(f"on_complete = {sanitize_ltx_value(tdata['on_complete'])}")
            ltx_lines.append("")
        atomic_write_bytes(tasks_ltx, "\r\n".join(ltx_lines).encode("cp1251", errors="replace"))
        generated_files.add(tasks_rel)

        # 2. Build placed-object spawn script in memory and stage it;
        # the manifest is not saved until the export gate has passed.
        lua_gen = project_service.generate_lua_spawn_script(project, write_to_disk=False)
        if lua_gen.get("ok") and lua_gen.get("lua_code"):
            lua_rel = str(lua_gen.get("script_rel") or "").replace("\\", "/")
            if lua_rel.startswith("gamedata/"):
                lua_rel = lua_rel[len("gamedata/"):]
            if lua_rel:
                lua_target = safe_join(staging_gd, lua_rel)
                lua_bytes = lua_gen["lua_code"].replace("\r\n", "\n").replace("\n", "\r\n").encode("cp1251", errors="replace")
                atomic_write_bytes(lua_target, lua_bytes)
                generated_files.add(lua_rel)

        # 3. String tables (quest edits already normalised to dicts)
        for lang in ("eng", "rus"):
            string_rel = f"configs/text/{lang}/st_{mod_name.lower()}.xml"
            st_xml = staging_gd / "configs" / "text" / lang / f"st_{mod_name.lower()}.xml"
            xml_lines = [
                '<?xml version="1.0" encoding="windows-1251" ?>',
                "<string_table>",
                f'  <string id="st_{mod_name.lower()}_credit">',
                f"    <text>Created with Anomaly Studio v0.1.1-alpha (EternalPain)</text>",
                "  </string>",
            ]
            for tid, tdata in quest_edits_snapshot.items():
                t_id = tdata.get("title_id") or f"{tid}_title"
                d_id = tdata.get("descr_id") or f"{tid}_descr"
                t_val = tdata.get("title_ru" if lang == "rus" else "title_text") or tdata.get("title_text") or tid
                d_val = tdata.get("descr_ru" if lang == "rus" else "descr_text") or tdata.get("descr_text") or ""
                for sid, sval in ((t_id, t_val), (d_id, d_val)):
                    xml_lines.append(
                        f'  <string id="{escape_xml_attr(sid)}"><text>{escape_xml_text(sval)}</text></string>'
                    )
            xml_lines.append("</string_table>")
            atomic_write_bytes(st_xml, "\r\n".join(xml_lines).encode("cp1251", errors="replace"))
            generated_files.add(string_rel)

        # Export completeness (Phase 1.6): spawn overrides + cloned
        # quest items into staging, then the extended validation gate
        # (bundle errors, typechecker reference checks, spawn/load
        # check when an installation is present) BEFORE the archive is
        # packed or project files are changed.
        bundle_root = projects_dir.parent
        bundle_report = export_bundle.bundle_into_gamedata(
            bundle_root, project, staging_gd)
        generated_files.update(
            str(p).replace("\\", "/").lstrip("/")
            for p in (bundle_report.get("written_files") or []) if p)
        pre_reference_files = {
            p.relative_to(staging_gd).as_posix()
            for p in staging_gd.rglob("*") if p.is_file()
        }
        gate_errors = list(bundle_report["errors"])
        gate_warnings = list(bundle_report["warnings"])
        for lua_warning in lua_gen.get("warnings") or []:
            gate_warnings.append({
                "severity": "WARN",
                "code": ("PLACED_SCALE_NOT_EXPORTABLE"
                         if lua_gen.get("scale_not_exported_count")
                         and "scale" in str(lua_warning)
                         else "PLACED_LUA_WARNING"),
                "message_en": str(lua_warning),
                "message_ru": str(lua_warning),
            })
        vfs = db0_vfs.get_global_vfs()
        reference = export_bundle.reference_validation(
            staging_gd, level=active_level, vfs=vfs)
        gate_errors.extend(reference["errors"])
        gate_warnings.extend(reference["warnings"])
        post_reference_files = {
            p.relative_to(staging_gd).as_posix()
            for p in staging_gd.rglob("*") if p.is_file()
        }
        generated_files.update(post_reference_files - pre_reference_files)
        spawn_check_report = None
        if vfs.total_archives > 0 and len(vfs.entries) > 1000:
            spawn_check_report = run_spawn_and_load_check(
                {"level": active_level})
            for check in spawn_check_report.get("checks", []):
                if check.get("status") == "FAIL":
                    gate_errors.append({
                        "severity": "ERROR",
                        "code": f"SPAWN_CHECK_{check.get('code')}",
                        "message_en": check.get("msg_en", ""),
                        "message_ru": check.get("msg_ru", check.get("msg_en", "")),
                    })
                elif check.get("status") == "WARN":
                    gate_warnings.append({
                        "severity": "WARN",
                        "code": f"SPAWN_CHECK_{check.get('code')}",
                        "message_en": check.get("msg_en", ""),
                        "message_ru": check.get("msg_ru", check.get("msg_en", "")),
                    })
        else:
            gate_warnings.append({
                "severity": "WARN", "code": "SPAWN_CHECK_SKIPPED",
                "message_en": "Spawn/load check skipped: no Anomaly "
                              "installation indexed (set anomaly_path in "
                              "Settings to enable it)",
                "message_ru": "Проверка спавна пропущена: установка "
                              "Anomaly не проиндексирована",
            })
        validation = {
            **validation,
            "ok": not validation["errors"] and not gate_errors,
            "error_count": validation["error_count"] + len(gate_errors),
            "warn_count": validation["warn_count"] + len(gate_warnings),
            "errors": validation["errors"] + gate_errors,
            "warnings": validation["warnings"] + gate_warnings,
            "bundle": {k: bundle_report[k] for k in (
                "spawn_override_levels", "spawn_override_count",
                "quest_item_count", "quest_item_sections", "missing_meshes",
                "ltx_override_count", "ltx_override_files",
                "written_files")},
            "typechecker": reference["typechecker"],
            "spawn_check": (
                {k: spawn_check_report[k] for k in (
                    "ok", "pass_count", "warn_count", "fail_count")}
                if spawn_check_report else None),
        }
        if gate_errors and not payload.get("force"):
            append_log(
                "ERROR",
                f"Export blocked by validation gate: {len(gate_errors)} "
                "error(s) (spawn overrides/quest items/references). "
                "Fix them or export with force=true.",
                f"Экспорт заблокирован проверкой: {len(gate_errors)} ошибок.",
                category="export",
            )
            return {
                "ok": False,
                "code": "EXPORT_VALIDATION_FAILED",
                "error": "Export validation failed (spawn overrides / "
                         "quest items / reference checks); export blocked "
                         "(pass force=true to export anyway)",
                "validation": validation,
                "validation_warnings": validation["warnings"],
                "warnings": validation["warnings"],
            }

        exports_dir.mkdir(parents=True, exist_ok=True)
        try:
            custom_out_dir = validate_write_target(
                st.get("mods_output_path") or exports_dir,
                allowed_roots=[exports_dir, projects_dir.parent],
                purpose="mods_output_path")
        except WriteTargetError as exc:
            validation["warnings"].append({
                "severity": "WARN", "code": "MODS_OUTPUT_REJECTED",
                "message_en": f"{exc}; falling back to {exports_dir}",
                "message_ru": f"{exc}; используется {exports_dir}",
            })
            custom_out_dir = exports_dir
        try:
            custom_out_dir.mkdir(parents=True, exist_ok=True)
        except Exception:
            logger.warning(
                "Custom mods output dir %s not usable, falling back to %s",
                custom_out_dir, exports_dir, exc_info=True,
            )
            custom_out_dir = exports_dir
        out_db0 = safe_join(custom_out_dir, archive_name)
        # Keep the previous export as <stem>.bak before overwriting it;
        # the pack itself is atomic (tmp file + os.replace in db0_vfs).
        backup_existing_file(out_db0)
        pack_res = db0_vfs.pack_directory_to_db0(staging_gd, out_db0)
        if custom_out_dir.resolve() != exports_dir.resolve():
            atomic_copy_file(out_db0, safe_join(exports_dir, archive_name), backup=True)

        # Verify TOC readability immediately
        toc_entries = db0_vfs.read_db0_toc(str(out_db0))
        deployed_paths = [str(out_db0)]

        # Commit the validated staging tree into projects/<p>/gamedata
        # and only then persist the manifest.  Old tracked generated
        # files are removed; unknown/user files already in gamedata are
        # preserved by the staging copy.
        gd_dir.mkdir(parents=True, exist_ok=True)
        for rel in previous_generated:
            try:
                stale = safe_join(gd_dir, rel)
            except Exception:
                continue
            if stale.is_file() or stale.is_symlink():
                try:
                    stale.unlink()
                except OSError:
                    logger.warning(
                        "Could not remove stale generated file %s",
                        stale, exc_info=True)
        for src_file in sorted(staging_gd.rglob("*")):
            if src_file.is_symlink() or not src_file.is_file():
                continue
            rel = src_file.relative_to(staging_gd).as_posix()
            try:
                dst_file = safe_join(gd_dir, rel)
            except Exception:
                logger.warning("Skipping unsafe staged export path %s", rel)
                continue
            atomic_copy_file(src_file, dst_file)
        project_service.save_manifest(project, {
            "archive_name": archive_name,
            "generated_gamedata_files": sorted(generated_files),
        })

        # Optional deploy to Anomaly /mods/ or MO2 /mods/<mod>/db/
        # (target_mode and paths were validated before anything was written)
        if target_mode in ("anomaly_mods", "both") and st.get("anomaly_path"):
            anom_mods = Path(st["anomaly_path"]) / "mods"
            if anom_mods.is_dir():
                dest = safe_join(anom_mods, archive_name)
                atomic_copy_file(out_db0, dest, backup=True)
                deployed_paths.append(str(dest))
        if target_mode in ("mo2_mod", "both") and st.get("mo2_path"):
            mo2_base = Path(st["mo2_path"])
            mo2_mods = mo2_base / "mods" if (mo2_base / "mods").is_dir() else mo2_base
            if mo2_mods.is_dir():
                mod_dir = safe_join(mo2_mods, sanitize_component(mod_name), "db")
                mod_dir.mkdir(parents=True, exist_ok=True)
                dest = safe_join(mod_dir, archive_name)
                atomic_copy_file(out_db0, dest, backup=True)
                deployed_paths.append(str(dest))

        append_log(
            "INFO",
            f"Exported valid .db0 archive '{archive_name}' ({pack_res['size_bytes']:,} B, {len(toc_entries)} verified TOC entries) -> {', '.join(deployed_paths)}",
            f"Экспортирован архив .db0 '{archive_name}' ({pack_res['size_bytes']:,} Б, {len(toc_entries)} проверенных файлов в TOC) -> {', '.join(deployed_paths)}",
            category="export",
        )
        return {
            "ok": True,
            "archive_name": archive_name,
            "output_db0": str(out_db0),
            "deployed_paths": deployed_paths,
            "size_bytes": pack_res["size_bytes"],
            "verified_toc_count": len(toc_entries),
            "verified_files": [e.vfs_path for e in toc_entries],
            "elapsed_ms": pack_res["elapsed_ms"],
            "validation": validation,
            "validation_warnings": validation["warnings"],
            "warnings": validation["warnings"],
            "spawn_override_count": bundle_report["spawn_override_count"],
            "quest_item_count": bundle_report["quest_item_count"],
            "bundle_files": bundle_report["written_files"],
        }
