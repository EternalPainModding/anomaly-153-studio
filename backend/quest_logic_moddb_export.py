"""MO2/ModDB addon zip export for quests, dialogs, strings and bundles."""
from __future__ import annotations

import json
import logging
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import loadscreen_export  # noqa: E402
import project_scope  # noqa: E402
import quest_pin_schema  # noqa: E402
from atomic_io import atomic_copy_file
from export_db0 import (  # noqa: E402
    _nonempty_xml_string_text,
    append_string_table_xml_lines,
    is_exportable_string_id,
)
from path_security import (  # noqa: E402
    WriteTargetError,
    is_within,
    safe_join,
    sanitize_component,
    sanitize_ltx_value,
    validate_identifier,
    validate_write_target,
)
from quest_logic_moddb_archive import (  # noqa: E402
    MAX_MO2_ZIP_FILENAME_LEN,
    ArchiveCollisionError,
    build_meta_ini,
    build_moddb_zip_filename,
    build_readme,
    resolve_archive_entries,
    write_archive,
)

logger = logging.getLogger(__name__)

def _service():
    """Resolve the live service module for shared paths and the quest store."""
    import quest_logic_service
    return quest_logic_service

def build_moddb_addon_zip(payload: dict) -> dict:
    """
    Packages all custom quests, dialogs, string tables, loading screen tips, and modified LTX/Spawn files
    into a clean ModDB / Mod Organizer 2 (MO2) / JSGME ready .zip archive with gamedata/ hierarchy.

    Audit fix: everything is validated and collected BEFORE the zip is
    opened.  Previously an error return inside the atomic_output_path
    block (e.g. an invalid single_quest_id) exited the context
    normally and replaced a good previous export with an empty zip,
    and corrupt quest overrides silently produced a quest-less zip
    with ok:true.  Now corrupt quest sources abort with ok:false
    before anything is written, failures during writing propagate as
    exceptions (atomic_output_path then keeps the old export), and
    warnings are reported in the result.
    """
    if not isinstance(payload, dict):
        return {"ok": False, "error": "Export payload must be an object"}
    for field in ("mod_name", "version", "author", "description",
                  "single_quest_id", "compiled_ltx"):
        if payload.get(field) is not None and not isinstance(payload[field], str):
            return {"ok": False, "error": f"'{field}' must be a string"}
    # Paket R audit: unbounded mod_name/author/description became
    # a >255-byte zip file name (uncaught OSError, 500) or bloated
    # the readme; reject honestly instead of truncating silently.
    for field, limit in (("mod_name", 128), ("author", 4096),
                         ("description", 4096)):
        if len(payload.get(field) or "") > limit:
            return {"ok": False, "code": "INVALID_EXPORT_FIELD",
                    "error": f"'{field}' must be at most {limit} "
                             "characters; nothing was exported"}
    mod_name = (payload.get("mod_name") or "Anomaly_Studio_Custom_Addon").strip()
    safe_name = re.sub(r'[^A-Za-z0-9_\-]+', '_', mod_name).strip('_') or "Anomaly_Studio_Addon"
    version = (payload.get("version") or "1.0.0").strip()
    author = (payload.get("author") or "EternalPain / EternalPain  / Anomaly Studio 1.5.3").strip()
    description = (payload.get("description") or "Created with S.T.A.L.K.E.R. Anomaly 1.5.3 Studio").strip()

    svc = _service()
    import settings_service as _settings
    st_cfg = _settings.load_settings()
    exports_dir = svc.ROOT / "exports"
    version = sanitize_component(version, fallback="1.0.0")
    zip_filename = build_moddb_zip_filename(safe_name, version)
    resolved_out = _settings.resolve_mods_output_path(
        st_cfg.get("mods_output_path"), svc.ROOT, default=exports_dir)
    # Cached settings may still reference the real studio exports dir while
    # Tests patch the service ROOT; remap so MO2 zips stay under the active studio tree.
    if (not is_within(resolved_out, svc.ROOT)
            and resolved_out.resolve() == _settings.EXPORTS_DIR.resolve()):
        resolved_out = exports_dir
    try:
        custom_out = validate_write_target(
            resolved_out,
            allowed_roots=[exports_dir, svc.ROOT],
            purpose="mods_output_path")
    except WriteTargetError:
        custom_out = exports_dir
    custom_out.mkdir(parents=True, exist_ok=True)
    zip_path = safe_join(custom_out, zip_filename)

    warnings = []
    # ---- Collect & validate everything before opening the zip ----
    custom_ltx_blocks = []
    single_qid = (payload.get("single_quest_id") or "").strip()
    single_qnode = payload.get("single_quest_node")
    if single_qid:
        try:
            single_qid = validate_identifier(single_qid, "quest id")
        except ValueError:
            return {"ok": False, "error": "Invalid single_quest_id"}
        if not isinstance(single_qnode, dict):
            return {"ok": False,
                    "error": "single_quest_node must be an object when "
                             "single_quest_id is given"}
    if single_qid and isinstance(single_qnode, dict):
        # Export strictly the requested single quest (plus its inline string table & custom 3D spawns)
        t_id = single_qnode.get("title") or f"st_{single_qid}_title"
        d_id = single_qnode.get("descr") or f"st_{single_qid}_descr"
        t_en = single_qnode.get("title_text") or single_qnode.get("title") or single_qid
        t_ru = single_qnode.get("title_ru") or t_en
        d_en = single_qnode.get("descr_text") or single_qnode.get("descr") or ""
        d_ru = single_qnode.get("descr_ru") or d_en
        icon = single_qnode.get("icon") or "ui_inGame2_Put_v_pripyat"
        prior = single_qnode.get("prior", 25)
        storyline = "true" if single_qnode.get("storyline") else "false"
        target = single_qnode.get("target_functor") or "esc_smart_terrain_7_11"
        status_f = single_qnode.get("status_functor") or "fetch_task_Need_return"
        cond0 = single_qnode.get("condlist_0") or "complete"
        on_init = single_qnode.get("on_init") or ""
        on_comp = single_qnode.get("on_complete") or "%=reward_random_money(4500:6000)%"
        on_fail = single_qnode.get("on_fail") or ""
        try:
            prior = int(prior)
        except (TypeError, ValueError):
            prior = 25
        compiled_ltx = (
            f"[{single_qid}]\n"
            f"icon = {sanitize_ltx_value(icon)}\n"
            f"storyline = {storyline}\n"
            f"prior = {prior}\n"
            f"title = {sanitize_ltx_value(t_id)}\n"
            f"descr = {sanitize_ltx_value(d_id)}\n"
            f"target = {sanitize_ltx_value(target)}\n"
            f"status_functor = {sanitize_ltx_value(status_f)}\n"
            f"condlist_0 = {sanitize_ltx_value(cond0)}\n"
            + (f"on_init = {sanitize_ltx_value(on_init)}\n" if on_init else "")
            + f"on_complete = {sanitize_ltx_value(on_comp)}\n"
            + (f"on_fail = {sanitize_ltx_value(on_fail)}\n" if on_fail else "")
        )
        save_res = svc.save_quest_and_text({
            "task_id": single_qid,
            "title_id": t_id,
            "descr_id": d_id,
            "title_text": t_en,
            "descr_text": d_en,
            "title_ru": t_ru,
            "descr_ru": d_ru,
            "compiled_ltx": compiled_ltx,
        })
        if not save_res.get("ok"):
            return {"ok": False,
                    "error": "Saving the quest before export failed: "
                             + str(save_res.get("error", save_res))}
        warnings.extend(save_res.get("warnings", []))
        custom_ltx_blocks.append(compiled_ltx)
    else:
        # Canonical store written by save_quest_and_text (B02):
        # quests_custom_overrides.json {"tasks": {id: {...}}}.
        # The legacy quests_custom.json ({id: {...}} at top level)
        # is still read for old installs; overrides win per quest.
        # A corrupt quest source aborts the export (ok:false) instead
        # of silently shipping a zip without those quests.
        custom_tasks: dict = {}
        legacy_q_file = svc.INDEX_DIR / "quests_custom.json"
        if legacy_q_file.is_file():
            try:
                legacy = json.loads(legacy_q_file.read_text(encoding="utf-8"))
                if not isinstance(legacy, dict):
                    raise ValueError("legacy quests file is not a JSON object")
                custom_tasks.update(legacy)
            except Exception as exc:
                logger.warning(
                    "Legacy custom quests file %s unreadable, aborting export",
                    legacy_q_file, exc_info=True,
                )
                return {"ok": False,
                        "error": f"Custom quests file {legacy_q_file.name} is "
                                 f"corrupt ({type(exc).__name__}: {exc}); "
                                 "export aborted so no quests are lost silently"}
        custom_q_file = svc.INDEX_DIR / "quests_custom_overrides.json"
        if custom_q_file.is_file():
            try:
                q_ov = json.loads(custom_q_file.read_text(encoding="utf-8"))
                tasks_map = q_ov.get("tasks") if isinstance(q_ov, dict) else None
                if not isinstance(tasks_map, dict):
                    raise ValueError("overrides file has no 'tasks' object")
                custom_tasks.update(tasks_map)
            except Exception as exc:
                logger.warning(
                    "Custom quests file %s unreadable, aborting export",
                    custom_q_file, exc_info=True,
                )
                return {"ok": False,
                        "error": f"Custom quest overrides {custom_q_file.name} "
                                 f"are corrupt ({type(exc).__name__}: {exc}); "
                                 "export aborted so no quests are lost silently"}
        active_project = project_scope.active_project_id()
        scoped_tasks = project_scope.scoped_mapping(custom_tasks, active_project)
        skipped_other = len(custom_tasks) - len(scoped_tasks)
        if skipped_other:
            warnings.append(
                f"{skipped_other} quest(s) from other projects were "
                "excluded from the export (project scope)")
        for qid, qdata in scoped_tasks.items():
            if isinstance(qdata, dict) and qdata.get("compiled_ltx"):
                block = str(qdata["compiled_ltx"]).strip()
                if block and block not in custom_ltx_blocks:
                    custom_ltx_blocks.append(block)
            elif isinstance(qdata, dict) and \
                    qdata.get("node_kind") not in \
                    quest_pin_schema.KIND_NODE_KINDS:
                warnings.append(
                    f"Quest '{qid}' has no compiled_ltx and is not "
                    "included in the export")
        if payload.get("compiled_ltx"):
            block = payload["compiled_ltx"].strip()
            if block and block not in custom_ltx_blocks:
                custom_ltx_blocks.append(block)
    if not custom_ltx_blocks:
        warnings.append("No quest LTX blocks were included in the export")

    # Files to copy verbatim, collected (and readability-checked)
    # before the zip is opened.  Project scope (Phase 1.6): string
    # tables, loadscreen tips, zone scripts and particles are filtered
    # to the active project instead of shipping every project's data.
    active_project = project_scope.active_project_id()
    files_to_include = []  # (source_path, arcname)
    generated_to_include = []  # (arcname, bytes)

    # Unified export collector (.db0 / pre-flight parity)
    if not single_qid:
        try:
            import autosave_service as _as
            import export_collector as _ec
            with _as._STATE_LOCK:
                st_export = dict(_as.CURRENT_STATE)
            export_level = str(payload.get("level") or st_export.get("active_level") or "l01_escape")
            ep = _ec.collect_project_export_payload(
                project=active_project,
                state=st_export,
                projects_dir=svc.ROOT / "projects",
                mod_name=safe_name,
                level=export_level,
                root_dir=svc.ROOT,
            )
            if ep.get("errors"):
                return {"ok": False, "code": "EXPORT_ENCODING_NOT_REPRESENTABLE", "error": "; ".join(f"{e.get('code')}: {e.get('message_en', str(e))}" for e in ep["errors"]), "warnings": warnings}
            warnings.extend(
                w.get("message_en", str(w)) for w in (ep.get("warnings") or []) if isinstance(w, dict))
            gfiles = ep.get("gamedata_files") or {}
            if isinstance(gfiles, dict):
                arc_index = {arc: data for arc, data in generated_to_include}
                tasks_rel = ep.get("tasks_ltx_rel")
                for rel, data in gfiles.items():
                    if rel == tasks_rel and not custom_ltx_blocks:
                        continue
                    arc = f"gamedata/{rel}".replace("\\", "/")
                    arc_index[arc] = data
                generated_to_include = list(arc_index.items())
        except Exception as exc:
            warnings.append(f"Unified export collector failed ({type(exc).__name__}: {exc})")
    # Scoped string tables generated from the overrides store (the
    # mount XML is a global cache and may hold other projects' ids).
    overrides_file = svc.INDEX_DIR / "quests_custom_overrides.json"
    scoped_strings = {}
    if overrides_file.is_file():
        try:
            ov_data = json.loads(overrides_file.read_text(encoding="utf-8"))
            all_strings = ov_data.get("strings") if isinstance(ov_data, dict) else {}
            string_projects = ov_data.get("string_projects") if isinstance(ov_data, dict) else {}
            if isinstance(all_strings, dict):
                scoped_strings = {
                    sid: vals for sid, vals in all_strings.items()
                    if isinstance(vals, dict) and is_exportable_string_id(sid)
                    and (not isinstance(string_projects, dict)
                         or string_projects.get(sid, active_project) == active_project)
                }
        except Exception as exc:
            warnings.append(
                f"Quest string overrides unreadable ({type(exc).__name__}: "
                f"{exc}); string tables may be missing from the export")
    if scoped_strings:
        for lang, other_lang in (("eng", "rus"), ("rus", "eng")):
            xml_lines = ['<?xml version="1.0" encoding="windows-1251" ?>',
                         "<string_table>"]
            for sid, vals in sorted(scoped_strings.items()):
                if not isinstance(vals, dict):
                    continue
                # X-Ray 1.5.3 hard-crashes on empty/whitespace-only
                # <text> nodes.  A missing/blank translation falls back
                # to the other language and finally to the string id, so
                # a legacy/corrupt override can never ship a crash node.
                text = _nonempty_xml_string_text(
                    vals.get(lang), vals.get(other_lang), sid)
                append_string_table_xml_lines(xml_lines, sid, text)
            xml_lines.append("</string_table>")
            generated_to_include.append((
                f"gamedata/configs/text/{lang}/st_anomaly_studio_custom.xml",
                "\n".join(xml_lines).encode("cp1251", "replace")))
    custom_ls = svc.INDEX_DIR / "loadscreen_custom.json"
    scoped_tips = {}
    if custom_ls.is_file():
        try:
            ls_data = json.loads(custom_ls.read_text(encoding="utf-8"))
            if isinstance(ls_data, dict):
                scoped_tips = project_scope.scoped_mapping(
                    ls_data, active_project)
        except Exception as exc:
            warnings.append(
                f"Loadscreen overrides {custom_ls.name} are corrupt "
                f"({type(exc).__name__}: {exc}); loadscreen tips may be stale")
    if scoped_tips:
        # Never write a partial ui_st_loadscreen.xml: X-Ray merges every
        # text/<lang>/*.xml into one table and later files win, so a
        # custom-only file would shadow all 103 vanilla strings.  Merge
        # into a complete vanilla base when one can be found; otherwise
        # ship a separate non-shadowing override file instead.
        game_root = str(st_cfg.get("anomaly_path") or "")
        for lang in ("eng", "rus"):
            try:
                base = loadscreen_export.find_full_loadscreen_base(
                    svc.CONFIGS, game_root, lang)
                data, mode = loadscreen_export.build_loadscreen_export(
                    base, scoped_tips, lang)
            except Exception as exc:
                # Fail closed before any zip member is written: a partial
                # or unwritable table must never reach the archive.
                return {"ok": False,
                        "code": "LOADSCREEN_EXPORT_FAILED",
                        "error": f"Could not export loadscreen tips "
                                 f"for {lang}: {exc}"}
            generated_to_include.append((
                loadscreen_export.loadscreen_arc(mode, lang), data))
            if mode == "override":
                warnings.append(
                    f"No full vanilla ui_st_loadscreen.xml base for {lang}; "
                    "custom tips shipped in a separate non-shadowing "
                    "override file instead of a partial shadow")
    zd_scripts_root = svc.INDEX_DIR / "zone_director_scripts"
    if zd_scripts_root.is_dir():
        # Only levels whose zone campaign belongs to this project.
        scoped_levels = set()
        zd_file = svc.INDEX_DIR / "zone_director_campaigns.json"
        if zd_file.is_file():
            try:
                zd_data = json.loads(zd_file.read_text(encoding="utf-8"))
                if isinstance(zd_data, dict):
                    scoped_levels = {
                        lvl for lvl, camp in zd_data.items()
                        if project_scope.belongs_to(camp, active_project)}
            except Exception:
                logger.warning("Zone campaigns unreadable for export",
                               exc_info=True)
        generated_arc_names = {arc for arc, _ in generated_to_include}
        for lf in sorted(zd_scripts_root.glob("*/*.ltx")):
            if lf.parent.name in scoped_levels:
                arc = f"gamedata/configs/scripts/{lf.parent.name}/{lf.name}"
                if arc in generated_arc_names:
                    continue
                files_to_include.append((lf, arc))
    custom_ls_root = svc.INDEX_DIR / "custom_landscapes"
    if custom_ls_root.is_dir():
        for cf in sorted(custom_ls_root.glob("*/level.cform")):
            if cf.parent.name != "l99_test_valley":
                files_to_include.append(
                    (cf, f"gamedata/levels/{cf.parent.name}/level.cform"))
    # Export completeness (Phase 1.6): spawn overrides + cloned quest
    # items, validated by the same reference gate as the .db0 export.
    # Staged in a temp gamedata together with the quest LTX/strings so
    # the typechecker sees the exact tree that ships.
    import tempfile
    import export_bundle
    bundle_report = None
    with tempfile.TemporaryDirectory() as staging_tmp:
        staging_gd = Path(staging_tmp) / "gamedata"
        staging_gd.mkdir(parents=True)
        if custom_ltx_blocks:
            tm_path = staging_gd / "configs/misc/task/tm_anomaly_studio_custom.ltx"
            tm_path.parent.mkdir(parents=True, exist_ok=True)
            tm_path.write_bytes(
                ("\n\n".join(custom_ltx_blocks) + "\n").encode(
                    "cp1251", "replace"))
        for arc_name, data in generated_to_include:
            if arc_name.startswith("gamedata/"):
                staged = staging_gd / arc_name[len("gamedata/"):]
                staged.parent.mkdir(parents=True, exist_ok=True)
                staged.write_bytes(data)
        bundle_report = export_bundle.bundle_into_gamedata(
            svc.ROOT, active_project, staging_gd)
        # Gate against the level the export actually targets (payload
        # level, else the editor's active level) -- the default
        # l01_escape made every non-Cordon spawn GVID a false error
        # (Paket C: promzona GVIDs blocked by the Cordon range).
        export_level = str(payload.get("level") or "").strip()
        if not export_level:
            try:
                import v010_core_service as _v010
                with _v010._STATE_LOCK:
                    export_level = str(
                        _v010.CURRENT_STATE.get("active_level")
                        or "l01_escape")
            except Exception as exc:
                # Paket AS: validating against the wrong level
                # silently turns real GVID errors into passes (or
                # vice versa) -- name the fallback in the export
                # warnings instead of hiding it.
                export_level = "l01_escape"
                logger.warning(
                    "Active level unreadable; export gate falls "
                    "back to l01_escape", exc_info=True)
                warnings.append(
                    "Could not determine the active level "
                    f"({type(exc).__name__}: {exc}); export "
                    "validation ran against l01_escape -- GVID "
                    "checks may not match your level")
        reference = export_bundle.reference_validation(
            staging_gd, level=export_level)
        gate_errors = bundle_report["errors"] + reference["errors"]
        for issue in bundle_report["warnings"] + reference["warnings"]:
            warnings.append(issue["message_en"])
        if gate_errors and not payload.get("force"):
            return {
                "ok": False, "code": "EXPORT_VALIDATION_FAILED",
                "error": "Export validation failed (spawn overrides / "
                         "quest items / reference checks); export "
                         "blocked (pass force=true to export anyway): "
                         + "; ".join(e["message_en"] for e in gate_errors[:5]),
                "validation_errors": gate_errors,
                "warnings": warnings,
            }
        for rel in bundle_report["written_files"]:
            staged = staging_gd / rel
            if staged.is_file():
                generated_to_include.append(
                    (f"gamedata/{rel}", staged.read_bytes()))
    for src_file, _arc in files_to_include:
        try:
            with open(src_file, "rb") as fh:
                fh.read(1)
        except Exception as exc:
            return {"ok": False,
                    "error": f"Export source file unreadable: {src_file} ({exc})"}

    included_files: list[str] = []
    exports_dir.mkdir(parents=True, exist_ok=True)
    try:
        # Assemble the archive member list with explicit precedence before
        # writing anything: custom compiled LTX blocks and explicit export
        # files win over generated collector entries.  Any duplicate that
        # survives that resolution (e.g. two explicit sources) is a hard
        # error, so zipfile's silent duplicate-member behaviour cannot
        # ship a zip that loses the user's content.
        custom_arc = "gamedata/configs/misc/task/tm_anomaly_studio_custom.ltx"
        custom_pairs: list[tuple[str, bytes]] = []
        if custom_ltx_blocks:
            ltx_content = "; =========================================================================\n"
            ltx_content += f"; {sanitize_ltx_value(mod_name)} v{version} — Generated by Anomaly 1.5.3 Studio\n"
            ltx_content += "; =========================================================================\n\n"
            ltx_content += "\n\n".join(custom_ltx_blocks) + "\n"
            custom_pairs = [(custom_arc, ltx_content.encode("cp1251", "replace"))]

        explicit_pairs = [
            (arc_name, Path(src_file).read_bytes())
            for src_file, arc_name in files_to_include
        ]
        try:
            merged, merge_warnings = resolve_archive_entries(
                explicit_pairs=explicit_pairs,
                custom_pairs=custom_pairs,
                generated_pairs=generated_to_include,
            )
        except ArchiveCollisionError as exc:
            return {"ok": False, "code": "ZIP_ENTRY_COLLISION",
                    "error": f"Export contains duplicate archive entries: {exc}"}
        warnings.extend(merge_warnings)
        meta_ini = build_meta_ini(
            version=version, zip_filename=zip_filename,
            description=description, author=author)
        readme = build_readme(
            mod_name=mod_name, version=version, author=author,
            description=description, zip_filename=zip_filename,
            member_names=list(merged))
        try:
            included_files = write_archive(
                zip_path=zip_path, merged=merged,
                meta_ini=meta_ini, readme=readme)
        except ArchiveCollisionError as exc:
            return {"ok": False, "code": "ZIP_ENTRY_COLLISION",
                    "error": f"Export contains duplicate archive entries: {exc}"}
    except Exception as exc:
        logger.warning("ModDB zip export failed: %s", exc, exc_info=True)
        return {"ok": False, "error": f"Zip export failed: {exc}",
                "warnings": warnings}

    if custom_out.resolve() != exports_dir.resolve():
        try:
            atomic_copy_file(zip_path, safe_join(exports_dir, zip_filename), backup=True)
        except OSError:
            logger.warning("Could not mirror MO2 zip to exports/", exc_info=True)

    result = {
        "ok": True,
        "zip_filename": zip_filename,
        "zip_path": str(zip_path),
        "output_zip": str(zip_path),
        "download_url": f"/api/quests/download_mod/{zip_filename}",
        "size_bytes": zip_path.stat().st_size,
        "included_files": included_files,
        "quest_blocks_included": len(custom_ltx_blocks),
        "spawn_override_count": bundle_report["spawn_override_count"] if bundle_report else 0,
        "quest_item_count": bundle_report["quest_item_count"] if bundle_report else 0,
        "bundle_files": bundle_report["written_files"] if bundle_report else [],
    }
    if warnings:
        result["warnings"] = warnings
    return result

