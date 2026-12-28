#!/usr/bin/env python3
"""Project manifest model: ids, defaults, corruption checks and atomic load/save.

This module owns the ``project.anomaly`` schema helpers and the locked
load/save pair.  It has no dependency on the service facade so the
manifest logic can be tested and reused on its own.

All path-taking helpers receive the projects directory explicitly; the
service facade passes its live ``PROJECTS_DIR`` at call time so tests and
callers that rebind that attribute keep working.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from atomic_io import atomic_write_text
from path_security import safe_join

logger = logging.getLogger(__name__)


def sanitize_project_id(raw: Any) -> str:
    """Reduce *raw* to one safe project directory component.

    Public API handlers reject non-string ids with HTTP 400; this helper
    also tolerates non-strings from legacy/internal callers (e.g. a
    corrupt ``active_project`` setting) by stringifying them, so an
    untyped value can never raise AttributeError/TypeError and surface
    as an HTTP 500.
    """
    if raw is None:
        return "default"
    if not isinstance(raw, str):
        raw = str(raw)
    s = re.sub(r"[^a-zA-Z0-9_\-]", "_", raw.strip()).strip("_")
    return s[:64] if s else "default"


def default_manifest(project_id: str, title: str = "", version: str = "0.1.0", description: str = "") -> Dict[str, Any]:
    pid = sanitize_project_id(project_id)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    nice_title = title.strip() or ("Default Anomaly Mod Project" if pid == "default" else pid.replace("_", " ").title())
    return {
        "schema_version": "1.0.0",
        "format": "project.anomaly",
        "project_id": pid,
        "title": nice_title,
        "version": version.strip() or "0.1.0",
        "author": "EternalPain",
        "target_engine": "S.T.A.L.K.E.R. Anomaly 1.5.3",
        "archive_name": f"zzz_{pid.lower()}.db0",
        "description": description.strip() or "Standalone Anomaly 1.5.3 mod project with read-only base .db0 VFS.",
        "created_at": now,
        "updated_at": now,
        "entry_level": "l01_escape",
        "entry_campaign": "tm_escape.ltx",
        "entry_dialog": "inf_trader_buy_transitions",
    }


def _project_error(code: str, message: str, http_status: int) -> Dict[str, Any]:
    return {
        "ok": False,
        "code": code,
        "error": message,
        "message_en": message,
        "http_status": http_status,
    }


def _validate_explicit_project_id(raw: Any) -> Optional[Dict[str, Any]]:
    """Reject ids that sanitising would silently rewrite (B04).

    "a b" -> "a_b" and over-long ids truncated to 64 chars collide
    with other projects; the caller must pick the exact id instead.
    Returns an error dict, or None when the id is exact.
    """
    text = str(raw or "").strip()
    if not text:
        return _project_error("INVALID_PROJECT_ID", "project_id must not be empty", 400)
    if len(text) > 64:
        return _project_error(
            "INVALID_PROJECT_ID",
            f"project_id '{text[:32]}...' is longer than 64 characters and would be truncated",
            400,
        )
    if sanitize_project_id(text) != text:
        return _project_error(
            "INVALID_PROJECT_ID",
            f"project_id '{text}' contains characters that would be rewritten to "
            f"'{sanitize_project_id(text)}'; use that exact id or pick another",
            400,
        )
    return None


def _resolve_project_id(
    payload: Dict[str, Any], default: str,
) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    """Resolve/validate an optional payload ``project_id``.

    Returns ``(project_id, None)`` on success, where an omitted or empty
    id means *default*.  A truthy non-string id (``123``, ``True``,
    ``[]``, ...) used to reach :func:`sanitize_project_id` and raise
    AttributeError/TypeError -> HTTP 500; it is now rejected with 400
    instead of silently guessing a project.
    """
    raw = payload.get("project_id")
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return default, None
    if not isinstance(raw, str):
        return None, _project_error(
            "INVALID_PROJECT_ID",
            f"project_id must be a string, got {type(raw).__name__}", 400)
    err = _validate_explicit_project_id(raw)
    if err is not None:
        return None, err
    return raw, None


def _project_dir_at(project_id: str, create: bool, projects_dir: Path) -> Path:
    """Project directory under *projects_dir*; creates the tree when create=True.

    Read paths (list/load/summary) must pass create=False so a plain
    GET never materialises project trees (B07).  Explicit write
    operations keep the historic lazy-create behaviour.
    """
    pid = sanitize_project_id(project_id)
    d = safe_join(projects_dir, pid)
    if create:
        for sub in ("gamedata/configs/misc/task", "gamedata/configs/text/eng", "gamedata/configs/text/rus", "gamedata/scripts", "autosave", "snapshots", "builds"):
            (d / sub).mkdir(parents=True, exist_ok=True)
    return d


def _manifest_file_at(project_id: str, projects_dir: Path) -> Path:
    return _project_dir_at(project_id, False, projects_dir) / "project.anomaly"


def _project_exists_at(project_id: str, projects_dir: Path) -> bool:
    """A project exists iff its manifest exists (not just a directory
    left behind by an old read-side-effect)."""
    return _manifest_file_at(project_id, projects_dir).is_file()


def manifest_corrupt_reason_at(project_id: str, projects_dir: Path):
    """Why project.anomaly is unreadable, or None if fine/missing.

    Paket AT: a corrupt manifest silently read as defaults (fake
    title/version/entry points in the project list), and the next
    save_manifest overwrote it with those defaults.  The summary
    surfaces this; save_manifest refuses instead of overwriting.
    """
    pid = sanitize_project_id(project_id)
    mfile = _manifest_file_at(pid, projects_dir)
    if not mfile.is_file():
        return None
    try:
        loaded = json.loads(mfile.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            return "manifest is not a JSON object"
    except Exception as exc:
        return f"{type(exc).__name__}: {exc}"
    return None


def _load_manifest_locked(
    project_id: str, *, projects_dir: Path, create: bool = False,
) -> Dict[str, Any]:
    pid = sanitize_project_id(project_id)
    pdir = _project_dir_at(pid, create, projects_dir)
    mfile = pdir / "project.anomaly"
    manifest = default_manifest(pid)
    if mfile.is_file():
        try:
            loaded = json.loads(mfile.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                manifest.update(loaded)
            else:
                logger.warning(
                    "Project manifest %s is not a JSON object, "
                    "using defaults", mfile)
        except Exception:
            logger.warning(
                "Project manifest %s unreadable, using defaults", mfile,
                exc_info=True,
            )
    manifest["project_id"] = pid
    manifest["author"] = "EternalPain"
    if create and not mfile.is_file():
        atomic_write_text(mfile, json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest


def _save_manifest_locked(
    project_id: str,
    projects_dir: Path,
    load_manifest,
    manifest_corrupt_reason,
    updates: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    pid = sanitize_project_id(project_id)
    corrupt = manifest_corrupt_reason(pid)
    if corrupt is not None:
        raise ValueError(
            f"Project manifest for '{pid}' is corrupt ({corrupt}); "
            "refusing to overwrite it with defaults -- fix or "
            "remove projects/"
            f"{pid}/project.anomaly first")
    manifest = load_manifest(pid)
    if updates:
        for k in ("title", "version", "description", "archive_name", "entry_level", "entry_campaign", "entry_dialog"):
            if k in updates and updates[k] is not None:
                manifest[k] = str(updates[k]).strip()
        if "generated_gamedata_files" in updates \
                and updates["generated_gamedata_files"] is not None:
            raw_files = updates["generated_gamedata_files"]
            if isinstance(raw_files, (list, tuple)):
                cleaned_files = []
                for item in raw_files:
                    text = str(item or "").replace("\\", "/").strip().lstrip("/")
                    if text and ".." not in text.split("/") and text not in cleaned_files:
                        cleaned_files.append(text)
                manifest["generated_gamedata_files"] = cleaned_files
    manifest["author"] = "EternalPain"
    manifest["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    # Explicit write operation: lazy-create the tree here (B07).
    mfile = _project_dir_at(pid, True, projects_dir) / "project.anomaly"
    atomic_write_text(
        mfile, json.dumps(manifest, indent=2, ensure_ascii=False),
        encoding="utf-8", backup=True,
    )
    return manifest