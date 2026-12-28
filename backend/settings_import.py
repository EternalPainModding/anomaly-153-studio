#!/usr/bin/env python3
"""Mod listing and staged/rollback import into a Studio project.

Focused implementation module for the M3d split of
``backend/settings_service.py``.  The facade (:mod:`settings_service`)
owns the live project root, import caps and copy primitive and
forwards them at call time.
"""
from __future__ import annotations

import logging
import shutil
import uuid
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List

from path_security import PathTraversalError, is_within, safe_join

logger = logging.getLogger("settings_service")


def _is_cache_folder_name_impl(name: str) -> bool:
    """B-06: MO2/cache helper folders ([MO2]_tex_cache, *_cache,
    overwrite, separators) are not importable mods."""
    n = (name or "").strip().lower()
    return (
        n.startswith("[mo2]")
        or n.endswith("_cache")
        or n in ("cache", "_tex_cache", "tex_cache", "overwrite")
        or n.endswith("_separator")
    )


def list_importable_mods_impl(
    load_settings: Callable[[], Dict[str, Any]],
    validate_paths: Callable[..., Dict[str, Any]],
    is_cache_folder_name: Callable[[str], bool],
) -> Dict[str, Any]:
    """
    Lists all importable mods from:
    1. Mod Organizer 2 `mods/` folder (`mo2_path/mods/*`)
    2. Configured `addons_input_path` (folders, `.zip`, `.db0`)
    """
    st = load_settings()
    val = validate_paths(
        st.get("anomaly_path", ""),
        st.get("mo2_path", ""),
        st.get("addons_input_path", ""),
        st.get("mods_output_path", ""),
    )
    mods: List[Dict[str, Any]] = []
    seen_paths = set()

    def _scan_dir(base_dir: Path, source_tag: str) -> None:
        if not base_dir or not base_dir.is_dir():
            return
        for item in sorted(base_dir.iterdir(), key=lambda p: p.name.lower()):
            if item.name.startswith("."):
                continue
            rp = str(item.resolve())
            if rp in seen_paths:
                continue
            seen_paths.add(rp)
            if item.is_dir():
                if is_cache_folder_name(item.name):
                    continue
                gd = item / "gamedata" if (item / "gamedata").is_dir() else item
                files_count = 0
                exts = set()
                for f in gd.rglob("*"):
                    if f.is_file() and not f.name.startswith("."):
                        files_count += 1
                        exts.add(f.suffix.lower())
                # A folder without any game content is not a mod
                # (cache/log leftovers, empty separators, ...).
                if not exts.intersection(
                        {".ltx", ".script", ".ogf", ".dds", ".xml", ".db0", ".db"}):
                    continue
                mods.append({
                    "name": item.name,
                    "source": source_tag,
                    "type": "folder",
                    "path": str(item),
                    "files_count": files_count,
                    "tags": [t for t, cond in [
                        ("LTX", ".ltx" in exts),
                        ("Lua", ".script" in exts),
                        ("3D/OGF", ".ogf" in exts),
                    ] if cond],
                })
            elif item.is_file() and item.suffix.lower() in (".zip", ".db0", ".db"):
                mods.append({
                    "name": item.name,
                    "source": source_tag,
                    "type": item.suffix.lower().lstrip("."),
                    "path": str(item),
                    "size_bytes": item.stat().st_size,
                    "tags": [item.suffix.upper().lstrip(".")],
                })

    if val.get("mo2_mods_dir"):
        _scan_dir(Path(val["mo2_mods_dir"]), "MO2")
    if val.get("addons_input_path"):
        _scan_dir(Path(val["addons_input_path"]), "Addons Input")

    return {
        "ok": True,
        "count": len(mods),
        "mods": mods,
        "mo2_mods_dir": val.get("mo2_mods_dir", ""),
        "addons_input_path": val.get("addons_input_path", ""),
        "mods_output_path": val.get("mods_output_path", ""),
    }


def import_mod_into_project_impl(
    payload: Dict[str, Any],
    *,
    projects_dir: Path,
    load_settings: Callable[[], Dict[str, Any]],
    max_import_files: int,
    max_import_bytes: int,
    atomic_copy_file: Callable[..., Any],
    atomic_write_bytes: Callable[..., Any],
    is_cache_folder_name: Callable[[str], bool],
) -> Dict[str, Any]:
    """
    Imports an existing MO2 mod or Addon (folder, .zip, or .db0) into a Studio project's `gamedata/`
    workspace (either into the currently active project or as a newly created project).

    Safety (audit fix): the format is validated *before* any project is
    created, a failed create_project aborts the import (never overwrites
    an existing project), the import never switches the active project,
    and all files are first extracted into a staging directory.  Only
    when staging succeeded completely are files committed into the
    project gamedata, with overwritten files backed up so a commit
    failure rolls back to the exact previous state.  ZIP members are
    streamed in chunks and the size budget counts actual bytes read,
    never the (forgeable) header sizes, and nothing is loaded whole
    into RAM.
    """
    import project_service
    import v010_core_service
    import db0_vfs

    if not isinstance(payload, dict):
        return {"ok": False, "error": "Import payload must be an object"}
    mod_path_str = payload.get("mod_path")
    if not isinstance(mod_path_str, str) or not mod_path_str.strip():
        return {"ok": False, "error": "Missing mod_path"}
    src = Path(mod_path_str.strip()).expanduser().resolve()
    if not src.exists():
        return {"ok": False, "error": f"Mod path not found: {src}"}
    if src.is_dir() and is_cache_folder_name(src.name):
        return {"ok": False, "code": "NOT_A_MOD",
                "error": f"'{src.name}' is a cache/helper folder, not a mod."}

    # 1. Validate the format (and that the archive is readable) BEFORE
    # creating/switching anything, so a bad archive cannot leave a
    # half-created project behind or hijack the active project.
    fmt = None
    db0_entries = None
    if src.is_dir():
        fmt = "folder"
    elif src.is_file() and src.suffix.lower() == ".zip":
        fmt = "zip"
        try:
            with zipfile.ZipFile(src, "r") as zf:
                zf.infolist()
        except Exception as exc:
            return {"ok": False, "error": f"Invalid zip archive: {exc}"}
    elif src.is_file() and src.suffix.lower().startswith(".db"):
        fmt = "db0"
        try:
            db0_entries = db0_vfs.read_db0_toc(str(src))
        except Exception as exc:
            return {"ok": False, "error": f"Invalid .db0 archive: {exc}"}
        if not db0_entries:
            return {"ok": False, "error": f"No readable entries in .db0 archive: {src}"}
    else:
        return {"ok": False, "error": f"Unsupported mod format: {src}"}

    create_new = bool(payload.get("create_new_project", False))
    st = load_settings()
    created_project = False
    if create_new:
        proj_id = project_service.sanitize_project_id(src.stem)
        # switch_to=False: importing must not change the active
        # project; check the result and abort instead of importing
        # into (overwriting) an existing project on failure.
        create_res = project_service.create_project({
            "project_id": proj_id,
            "title": src.stem.replace("_", " "),
            "description": f"Imported from {src}",
            "switch_to": False,
        })
        if not create_res.get("ok"):
            return {
                "ok": False,
                "code": create_res.get("code", "PROJECT_CREATE_FAILED"),
                "error": create_res.get(
                    "error", f"Could not create project '{proj_id}' for import"),
                "project_id": proj_id,
            }
        created_project = True
    else:
        requested = payload.get("project_id")
        if requested is not None and (not isinstance(requested, str)
                                      or not requested.strip()):
            if isinstance(requested, str) and not requested.strip():
                requested = None
            else:
                # Non-string ids used to reach sanitize_project_id and
                # raise AttributeError -> HTTP 500; reject as 400.
                return {
                    "ok": False, "code": "INVALID_PROJECT_ID",
                    "error": f"project_id must be a string, got "
                             f"{type(requested).__name__}",
                }
        proj_id = project_service.sanitize_project_id(
            requested or st.get("active_project") or "default")

    dest_gamedata = safe_join(projects_dir, proj_id, "gamedata")
    copied_files: List[str] = []
    total_bytes = 0
    staging_dir = safe_join(
        projects_dir, f".import-staging-{uuid.uuid4().hex}")
    staging_gamedata = staging_dir / "gamedata"

    def _budget_file() -> bool:
        return len(copied_files) < max_import_files

    def _budget_bytes(nbytes: int) -> bool:
        nonlocal total_bytes
        total_bytes += max(0, nbytes)
        return total_bytes <= max_import_bytes

    def _rollback_created_project() -> None:
        if created_project:
            shutil.rmtree(safe_join(projects_dir, proj_id), ignore_errors=True)

    try:
        staging_gamedata.mkdir(parents=True, exist_ok=True)
        if fmt == "folder":
            src_root = src / "gamedata" if (src / "gamedata").is_dir() else src
            for f in sorted(src_root.rglob("*")):
                if f.is_file() and not f.name.startswith(".") and f.name != "meta.ini":
                    # Never follow symlinks out of the mod folder.
                    if not is_within(f, src_root):
                        continue
                    rel = f.relative_to(src_root)
                    if not _budget_file():
                        raise ValueError("Import exceeds size/file-count limit")
                    try:
                        target = safe_join(staging_gamedata, rel.as_posix())
                    except PathTraversalError:
                        logger.warning("Skipping import file escaping gamedata: %s", rel)
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True)
                    # Streamed copy; budget on actual bytes copied.
                    written = 0
                    with open(f, "rb") as fin, open(target, "wb") as fout:
                        while True:
                            chunk = fin.read(1024 * 1024)
                            if not chunk:
                                break
                            written += len(chunk)
                            if not _budget_bytes(len(chunk)):
                                raise ValueError("Import exceeds size/file-count limit")
                            fout.write(chunk)
                    copied_files.append(rel.as_posix())
        elif fmt == "zip":
            with zipfile.ZipFile(src, "r") as zf:
                for member in zf.infolist():
                    if member.is_dir():
                        continue
                    norm = member.filename.replace("\\", "/").lstrip("/")
                    if norm.lower().startswith("gamedata/"):
                        norm = norm[len("gamedata/"):]
                    if not norm or norm.startswith(".") or norm == "meta.ini":
                        continue
                    if not _budget_file():
                        raise ValueError("Import exceeds size/file-count limit")
                    try:
                        target = safe_join(staging_gamedata, norm)
                    except PathTraversalError:
                        logger.warning("Skipping zip member escaping gamedata: %s", norm)
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True)
                    # Stream the member; the budget counts bytes
                    # actually decompressed, so a lying header
                    # (zip bomb) aborts mid-stream instead of
                    # filling RAM/disk via zf.read().
                    with zf.open(member, "r") as fin, open(target, "wb") as fout:
                        while True:
                            chunk = fin.read(1024 * 1024)
                            if not chunk:
                                break
                            if not _budget_bytes(len(chunk)):
                                raise ValueError("Import exceeds size/file-count limit")
                            fout.write(chunk)
                    copied_files.append(norm)
        else:  # db0
            for e in db0_entries or []:
                if e.size_real > 0:
                    if not _budget_file() or not _budget_bytes(e.size_real):
                        raise ValueError("Import exceeds size/file-count limit")
                    try:
                        target = safe_join(staging_gamedata, e.vfs_path)
                    except PathTraversalError:
                        logger.warning(
                            "Skipping db0 entry escaping gamedata: %r", e.vfs_path
                        )
                        continue
                    data = db0_vfs.extract_db0_entry(e)
                    if len(data) != e.size_real and not _budget_bytes(
                            max(0, len(data) - e.size_real)):
                        raise ValueError("Import exceeds size/file-count limit")
                    atomic_write_bytes(target, data)
                    copied_files.append(e.vfs_path)

        # 2. Commit staging -> project gamedata with rollback: every
        # overwritten file is backed up first, every newly added file
        # is tracked, so any failure restores the previous state.
        dest_gamedata.mkdir(parents=True, exist_ok=True)
        backup_dir = staging_dir / "rollback"
        added: List[Path] = []
        overwritten: List = []  # (dest_path, backup_path)
        try:
            for rel in copied_files:
                staged = safe_join(staging_gamedata, rel)
                dest = safe_join(dest_gamedata, rel)
                if dest.is_file():
                    backup = safe_join(backup_dir, rel)
                    backup.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(dest, backup)
                    overwritten.append((dest, backup))
                else:
                    added.append(dest)
                atomic_copy_file(staged, dest)
        except Exception:
            for dest in added:
                dest.unlink(missing_ok=True)
            for dest, backup in overwritten:
                try:
                    atomic_copy_file(backup, dest)
                except Exception:
                    logger.error(
                        "Import rollback failed restoring %s", dest, exc_info=True)
            raise
    except Exception as exc:
        logger.warning("Mod import failed, rolled back: %s", exc, exc_info=True)
        _rollback_created_project()
        return {"ok": False, "error": f"Import failed: {exc}", "project_id": proj_id}
    finally:
        shutil.rmtree(staging_dir, ignore_errors=True)

    v010_core_service.append_log(
        "INFO",
        f"Imported mod '{src.name}' -> project '{proj_id}' ({len(copied_files)} files copied into gamedata/).",
        f"Импортирован мод '{src.name}' -> проект '{proj_id}' ({len(copied_files)} файлов скопировано в gamedata/).",
        category="mod_import",
    )
    return {
        "ok": True,
        "project_id": proj_id,
        "source_name": src.name,
        "source_mod_name": src.name,
        "imported_count": len(copied_files),
        "copied_files": len(copied_files),
        "sample_files": copied_files[:25],
    }