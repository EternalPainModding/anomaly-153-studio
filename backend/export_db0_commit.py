#!/usr/bin/env python3
"""backend/export_db0_commit.py — Pack, commit and deploy a built .db0 export.
Extracted from backend/export_db0.py (R1 monolith split); expects a fully
validated staging tree, writes it to the project gamedata folder, packs the
archive, optionally deploys, and returns the monolith's result/error dicts.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

import db0_vfs
import export_access as exa
import settings_service
from atomic_io import atomic_copy_file, backup_existing_file
from path_security import (
    WriteTargetError,
    is_within,
    safe_join,
    sanitize_component,
)
from export_db0_context import ExportContext

logger = logging.getLogger(__name__)


def commit_and_deploy(
    ctx: ExportContext,
    copy_file=None,
) -> Dict[str, Any]:
    """Pack ctx.staging_gd, commit it, deploy it and return the result."""
    copy_file = copy_file or atomic_copy_file

    exports_dir = ctx.exports_dir
    exports_dir.mkdir(parents=True, exist_ok=True)
    studio_root = ctx.projects_dir.parent
    resolved_out = settings_service.resolve_mods_output_path(
        ctx.st.get("mods_output_path"), studio_root, default=exports_dir)
    if (not is_within(resolved_out, studio_root)
            and resolved_out.resolve() == settings_service.EXPORTS_DIR.resolve()):
        resolved_out = exports_dir
    try:
        custom_out_dir = exa.validate_write_target(
            resolved_out,
            allowed_roots=[exports_dir, studio_root],
            purpose="mods_output_path")
    except WriteTargetError as exc:
        ctx.validation_final["warnings"].append({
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
            custom_out_dir, exports_dir, exc_info=True)
        custom_out_dir = exports_dir
    ctx.custom_out_dir = custom_out_dir

    out_db0 = safe_join(custom_out_dir, ctx.archive_name)
    ctx.out_db0 = out_db0
    backup_existing_file(out_db0)
    pack_res = db0_vfs.pack_directory_to_db0(ctx.staging_gd, out_db0)
    ctx.pack_res = pack_res
    if not pack_res.get("ok"):
        # Fail closed: never commit/deploy a tree whose archive could not be
        # packed (e.g. a cp1251-unrepresentable file name).
        return {"ok": False, "code": pack_res.get("code", "DB0_PACK_FAILED"),
                "http_status": 400, "error": pack_res.get("error", ".db0 pack failed"),
                "archive_name": ctx.archive_name, "output_db0": str(out_db0),
                "pack": pack_res}
    if custom_out_dir.resolve() != exports_dir.resolve():
        copy_file(out_db0, safe_join(exports_dir, ctx.archive_name), backup=True)

    # Verify TOC readability immediately
    toc_entries = db0_vfs.read_db0_toc(str(out_db0))
    ctx.toc_entries = toc_entries
    deployed_paths: List[str] = [str(out_db0)]

    # Commit the validated staging tree into projects/<p>/gamedata
    # and only then persist the manifest.  Old tracked generated
    # files are removed; unknown/user files already in gamedata are
    # preserved by the staging copy.
    gd_dir = ctx.gd_dir
    if gd_dir is None:
        raise RuntimeError("gd_dir is not set by preflight/staging")
    gd_dir.mkdir(parents=True, exist_ok=True)
    for rel in ctx.previous_generated:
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
    for src_file in sorted(ctx.staging_gd.rglob("*")):
        if src_file.is_symlink() or not src_file.is_file():
            continue
        rel = src_file.relative_to(ctx.staging_gd).as_posix()
        try:
            dst_file = safe_join(gd_dir, rel)
        except Exception:
            logger.warning("Skipping unsafe staged export path %s", rel)
            continue
        atomic_copy_file(src_file, dst_file)
    try:
        import config_index_service as _ci
        _ci.clear_cache()
    except Exception:
        logger.warning(
            "Could not clear config index after export commit",
            exc_info=True)
    # Deferred import (project_service imports v010_core_service at module
    # top level; importing it here avoids a cycle at module load).
    import project_service  # noqa: E402
    project_service.save_manifest(ctx.project, {
        "archive_name": ctx.archive_name,
        "generated_gamedata_files": sorted(ctx.generated_files),
    }, projects_dir=ctx.projects_dir)

    exports_archive_path = safe_join(exports_dir, ctx.archive_name)
    ctx.exports_archive_path = exports_archive_path
    if not exports_archive_path.is_file():
        copy_file(out_db0, exports_archive_path, backup=True)

    # Optional deploy to Anomaly /mods/ or MO2 /mods/<mod>/db/
    # (target_mode and paths were validated before anything was written)
    deploy_failures: List[Dict[str, str]] = []
    if ctx.target_mode in ("anomaly_mods", "both") and ctx.st.get("anomaly_path"):
        anom_mods = Path(ctx.st["anomaly_path"]) / "mods"
        if anom_mods.is_dir():
            dest = safe_join(anom_mods, ctx.archive_name)
            try:
                copy_file(out_db0, dest, backup=True)
                deployed_paths.append(str(dest))
            except OSError as exc:
                deploy_failures.append({
                    "target": "anomaly_mods",
                    "dest": str(dest),
                    "error": f"{type(exc).__name__}: {exc}",
                })
    if ctx.target_mode in ("mo2_mod", "both") and ctx.st.get("mo2_path"):
        mo2_base = Path(ctx.st["mo2_path"])
        mo2_mods = mo2_base / "mods" if (mo2_base / "mods").is_dir() else mo2_base
        if mo2_mods.is_dir():
            mod_dir = safe_join(mo2_mods, sanitize_component(ctx.mod_name), "db")
            try:
                mod_dir.mkdir(parents=True, exist_ok=True)
                dest = safe_join(mod_dir, ctx.archive_name)
                copy_file(out_db0, dest, backup=True)
                deployed_paths.append(str(dest))
            except OSError as exc:
                deploy_failures.append({
                    "target": "mo2_mod",
                    "dest": str(mod_dir / ctx.archive_name),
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
        ctx.validation_final["warnings"].append({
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
        ctx.validation_final["warn_count"] = len(ctx.validation_final["warnings"])
        return {
            "ok": False,
            "code": "DEPLOY_COPY_FAILED",
            "http_status": 200,
            "error": (
                f".db0 archive was written and verified under exports/ "
                f"({exports_archive_path}) but deploy copy failed: "
                f"{reasons}"
            ),
            "archive_name": ctx.archive_name,
            "output_db0": str(out_db0),
            "exports_archive": str(exports_archive_path),
            "deployed_paths": deployed_paths,
            "deploy_failures": deploy_failures,
            "size_bytes": ctx.pack_res["size_bytes"],
            "verified_toc_count": len(toc_entries),
            "verified_files": [e.vfs_path for e in toc_entries],
            "elapsed_ms": ctx.pack_res["elapsed_ms"],
            "validation": ctx.validation_final,
            "validation_warnings": ctx.validation_final["warnings"],
            "warnings": ctx.validation_final["warnings"],
            "spawn_override_count": ctx.bundle_report["spawn_override_count"],
            "quest_item_count": ctx.bundle_report["quest_item_count"],
            "bundle_files": ctx.bundle_report["written_files"],
        }

    exa.append_log(
        "INFO",
        f"Exported valid .db0 archive '{ctx.archive_name}' "
        f"({ctx.pack_res['size_bytes']:,} B, {len(toc_entries)} verified "
        f"TOC entries) -> {', '.join(deployed_paths)}",
        f"Экспортирован архив .db0 '{ctx.archive_name}' "
        f"({ctx.pack_res['size_bytes']:,} Б, {len(toc_entries)} проверенных "
        f"файлов в TOC) -> {', '.join(deployed_paths)}",
        category="export",
    )
    return {
        "ok": True,
        "archive_name": ctx.archive_name,
        "output_db0": str(out_db0),
        "deployed_paths": deployed_paths,
        "size_bytes": ctx.pack_res["size_bytes"],
        "verified_toc_count": len(toc_entries),
        "verified_files": [e.vfs_path for e in toc_entries],
        "elapsed_ms": ctx.pack_res["elapsed_ms"],
        "validation": ctx.validation_final,
        "validation_warnings": ctx.validation_final["warnings"],
        "warnings": ctx.validation_final["warnings"],
        "spawn_override_count": ctx.bundle_report["spawn_override_count"],
        "quest_item_count": ctx.bundle_report["quest_item_count"],
        "bundle_files": ctx.bundle_report["written_files"],
    }