#!/usr/bin/env python3
"""
backend/export_db0.py — Pack and deploy project .db0 archives.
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

import export_access as exa
import db0_vfs
import settings_service
from path_security import (
    WriteTargetError,
    _UNSAFE_COMPONENT_CHARS,
    escape_xml_attr,
    escape_xml_text,
    safe_join,
    sanitize_component,
    sanitize_ltx_value,
    validate_identifier,
)
from atomic_io import atomic_copy_file, atomic_write_bytes, backup_existing_file

from export_quest_gate import _validate_quest_edits_for_export

logger = logging.getLogger(__name__)

# X-Ray Monolith CStringTable::Load hard-crashes on empty <text></text> nodes.
_EMPTY_TEXT_RE = re.compile(r"<text>\s*</text>", re.IGNORECASE)


def _nonempty_xml_string_text(value: Any, *fallbacks: Any) -> str:
    """Return stripped text for a string-table <text> node; never whitespace-only."""
    if value is not None:
        text = str(value).strip()
        if text:
            return text
    for fb in fallbacks:
        if fb is None:
            continue
        text = str(fb).strip()
        if text:
            return text
    return " "


def quest_string_table_entries(
    quest_tid: str,
    tdata: Dict[str, Any],
    lang: str,
) -> List[tuple[str, str]]:
    """Resolve quest title/descr string ids and non-empty texts for *lang*."""
    t_id = str(tdata.get("title_id") or f"{quest_tid}_title")
    d_id = str(tdata.get("descr_id") or f"{quest_tid}_descr")
    if lang == "rus":
        title = _nonempty_xml_string_text(
            tdata.get("title_ru"),
            tdata.get("title_en"),
            tdata.get("title_text"),
            quest_tid,
        )
        title_en = _nonempty_xml_string_text(
            tdata.get("title_en"), tdata.get("title_text"), quest_tid)
        descr = _nonempty_xml_string_text(
            tdata.get("descr_ru"),
            tdata.get("descr_en"),
            tdata.get("descr_text"),
            title,
            title_en,
            quest_tid,
        )
    else:
        title = _nonempty_xml_string_text(
            tdata.get("title_en"), tdata.get("title_text"), quest_tid)
        descr = _nonempty_xml_string_text(
            tdata.get("descr_en"),
            tdata.get("descr_text"),
            title,
            quest_tid,
        )
    return [(t_id, title), (d_id, descr)]


def append_string_table_xml_lines(
    xml_lines: List[str],
    string_id: str,
    text_value: str,
    *,
    indent: str = "  ",
) -> None:
    """Append one <string> row; *text_value* is coerced to non-empty."""
    safe_text = _nonempty_xml_string_text(text_value, string_id)
    xml_lines.append(
        f'{indent}<string id="{escape_xml_attr(string_id)}">'
        f"<text>{escape_xml_text(safe_text)}</text></string>"
    )


def string_table_xml_has_empty_text_nodes(xml_text: str) -> bool:
    """True when *xml_text* contains whitespace-only <text></text> (X-Ray crash)."""
    return _EMPTY_TEXT_RE.search(xml_text) is not None


def _archive_basename_before_cap(name: str, fallback: str) -> str:
    """Same rules as ``sanitize_component`` before the 128-character cap."""
    text = str(name or "").replace("\\", "/").split("/")[-1].strip()
    text = _UNSAFE_COMPONENT_CHARS.sub("_", text).strip("._")
    if not text or text in (".", ".."):
        return fallback
    return text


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
        state = exa.CURRENT_STATE
    if projects_dir is None:
        projects_dir = exa.PROJECTS_DIR
    if exports_dir is None:
        exports_dir = exa.EXPORTS_DIR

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
    archive_fallback = f"zzz_{mod_name.lower()}.db0"
    raw_archive_name = payload.get("archive_name") or archive_fallback
    archive_basename_full = _archive_basename_before_cap(
        raw_archive_name, archive_fallback)
    archive_name = sanitize_component(raw_archive_name or archive_fallback)
    if not archive_name.endswith(".db0"):
        archive_name += ".db0"
    archive_name_truncated = len(archive_basename_full) > 128

    with exa._STATE_LOCK:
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
        exa.append_log(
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
        exa.append_log(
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
            f"; Generated by Anomaly Studio v0.2.0-alpha (Author/Credits: EternalPain)",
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
        if not lua_gen.get("ok"):
            code = str(lua_gen.get("code") or "PLACED_LUA_GENERATION_FAILED")
            err = (
                lua_gen.get("error")
                or "Placed-object Lua spawn script generation failed; "
                   "export aborted so the .db0 is not incomplete."
            )
            exa.append_log(
                "ERROR",
                f"Export blocked: {err}",
                f"Экспорт заблокирован: {err}",
                category="export",
            )
            return {
                "ok": False,
                "code": code,
                "http_status": int(lua_gen.get("http_status") or 400),
                "error": err,
                "lua_generation": lua_gen,
                "validation": validation,
                "validation_warnings": validation["warnings"],
                "warnings": validation["warnings"],
            }
        if lua_gen.get("lua_code"):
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
            ]
            append_string_table_xml_lines(
                xml_lines,
                f"st_{mod_name.lower()}_credit",
                "Created with Anomaly Studio v0.2.0-alpha (EternalPain)",
            )
            for tid, tdata in quest_edits_snapshot.items():
                for sid, sval in quest_string_table_entries(tid, tdata, lang):
                    append_string_table_xml_lines(xml_lines, sid, sval)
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
        if archive_name_truncated:
            trunc_msg = (
                f"archive_name exceeded 128 characters and was truncated "
                f"to '{archive_name}'"
            )
            gate_warnings.append({
                "severity": "WARN",
                "code": "ARCHIVE_NAME_TRUNCATED",
                "message_en": trunc_msg,
                "message_ru": trunc_msg,
            })
            exa.append_log(
                "WARN",
                f"Export warning: {trunc_msg}",
                f"Предупреждение экспорта: {trunc_msg}",
                category="export",
            )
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
            spawn_check_report = exa.run_spawn_and_load_check(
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
            exa.append_log(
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
            custom_out_dir = exa.validate_write_target(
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

        exports_archive_path = safe_join(exports_dir, archive_name)
        if not exports_archive_path.is_file():
            atomic_copy_file(out_db0, exports_archive_path, backup=True)

        # Optional deploy to Anomaly /mods/ or MO2 /mods/<mod>/db/
        # (target_mode and paths were validated before anything was written)
        deploy_failures: List[Dict[str, str]] = []
        if target_mode in ("anomaly_mods", "both") and st.get("anomaly_path"):
            anom_mods = Path(st["anomaly_path"]) / "mods"
            if anom_mods.is_dir():
                dest = safe_join(anom_mods, archive_name)
                try:
                    atomic_copy_file(out_db0, dest, backup=True)
                    deployed_paths.append(str(dest))
                except OSError as exc:
                    deploy_failures.append({
                        "target": "anomaly_mods",
                        "dest": str(dest),
                        "error": f"{type(exc).__name__}: {exc}",
                    })
        if target_mode in ("mo2_mod", "both") and st.get("mo2_path"):
            mo2_base = Path(st["mo2_path"])
            mo2_mods = mo2_base / "mods" if (mo2_base / "mods").is_dir() else mo2_base
            if mo2_mods.is_dir():
                mod_dir = safe_join(mo2_mods, sanitize_component(mod_name), "db")
                try:
                    mod_dir.mkdir(parents=True, exist_ok=True)
                    dest = safe_join(mod_dir, archive_name)
                    atomic_copy_file(out_db0, dest, backup=True)
                    deployed_paths.append(str(dest))
                except OSError as exc:
                    deploy_failures.append({
                        "target": "mo2_mod",
                        "dest": str(mod_dir / archive_name),
                        "error": f"{type(exc).__name__}: {exc}",
                    })

        if deploy_failures:
            reasons = "; ".join(
                f"{d['target']} ({d['error']})" for d in deploy_failures)
            exa.append_log(
                "WARN",
                f"Export archive written to exports/ but deploy copy failed: "
                f"{reasons}",
                f"Архив записан в exports/, но копирование не удалось: {reasons}",
                category="export",
            )
            validation["warnings"].append({
                "severity": "WARN",
                "code": "DEPLOY_COPY_FAILED",
                "message_en": (
                    f"Archive verified at {exports_archive_path}; deploy "
                    f"copy failed: {reasons}"
                ),
                "message_ru": (
                    f"Архив проверен: {exports_archive_path}; ошибка "
                    f"копирования: {reasons}"
                ),
            })
            validation["warn_count"] = len(validation["warnings"])
            return {
                "ok": False,
                "code": "DEPLOY_COPY_FAILED",
                "http_status": 200,
                "error": (
                    f".db0 archive was written and verified under exports/ "
                    f"({exports_archive_path}) but deploy copy failed: "
                    f"{reasons}"
                ),
                "archive_name": archive_name,
                "output_db0": str(out_db0),
                "exports_archive": str(exports_archive_path),
                "deployed_paths": deployed_paths,
                "deploy_failures": deploy_failures,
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

        exa.append_log(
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
