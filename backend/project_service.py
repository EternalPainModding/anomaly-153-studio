#!/usr/bin/env python3
"""Anomaly Studio — Godot-Style Project System (`project.anomaly`) & Lua Spawn Generator

Thin, backward-compatible facade for the project service.

The implementation lives in focused modules so no single file owns the
whole project/manifest/spawn workflow:

  project_manifest.py    ids, defaults, corruption checks, atomic load/save
  project_summary.py     per-project summary + autosave/snapshot statistics
  project_lua.py         Lua spawn-script generation
  project_lua_sim.py     deterministic Lua VM simulation of the script
  project_ops.py         create / switch / save+snapshot / list operations

All historical public names remain importable from this facade and live
code (``backend/server.py``, routes, exports, tests) keeps importing
``project_service``.  The facade is the patch boundary: public functions
bind the live ``PROJECTS_DIR`` and the current patched helper functions
at call time, so ``mock.patch.object(project_service, "PROJECTS_DIR")``
and the existing ``patch.object(project_service, ...)`` tests behave
exactly as before.
"""
from __future__ import annotations

import logging
import sys
import threading
from pathlib import Path
from typing import Any, Dict, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

from studio_root import get_studio_root  # noqa: E402

logger = logging.getLogger(__name__)

# Serializes manifest read-modify-write cycles.  RLock: save_manifest
# re-enters via load_manifest.
_MANIFEST_LOCK = threading.RLock()

STUDIO_ROOT = get_studio_root()
PROJECTS_DIR = STUDIO_ROOT / "projects"

from project_manifest import (  # noqa: E402
    _load_manifest_locked as _load_manifest_locked_impl,
    _manifest_file_at,
    _project_dir_at,
    _project_error,
    _project_exists_at,
    _resolve_project_id,
    _save_manifest_locked as _save_manifest_locked_impl,
    _validate_explicit_project_id,
    default_manifest,
    manifest_corrupt_reason_at,
    sanitize_project_id,
)
from project_lua import generate_lua_script_impl  # noqa: E402
from project_lua_sim import simulate_lua_spawn_script_impl  # noqa: E402
from text_encoding import TextEncodingError  # noqa: E402
from project_ops import (  # noqa: E402
    create_project_impl,
    list_projects_impl,
    save_project_and_snapshot_impl,
    switch_project_impl,
)
from project_summary import compute_project_summary  # noqa: E402


def _project_dir(project_id: str, create: bool = True) -> Path:
    """Project directory path; only creates the tree when create=True."""
    return _project_dir_at(project_id, create, PROJECTS_DIR)


def _manifest_file(project_id: str) -> Path:
    return _manifest_file_at(project_id, PROJECTS_DIR)


def _project_exists(project_id: str) -> bool:
    """A project exists iff its manifest exists (not just a directory
    left behind by an old read-side-effect)."""
    return _project_exists_at(project_id, PROJECTS_DIR)


def manifest_corrupt_reason(project_id: str):
    """Why project.anomaly is unreadable, or None if fine/missing."""
    return manifest_corrupt_reason_at(project_id, PROJECTS_DIR)


def load_manifest(project_id: str, create: bool = False) -> Dict[str, Any]:
    """Read a manifest.  Read-only by default (B07): a missing project
    yields the default manifest in memory without creating the tree
    or file.  Only explicit write operations pass create=True."""
    with _MANIFEST_LOCK:
        return _load_manifest_locked_impl(
            project_id, create=create, projects_dir=PROJECTS_DIR)


def _load_manifest_locked(project_id: str, create: bool = False) -> Dict[str, Any]:
    return load_manifest(project_id, create=create)


def save_manifest(project_id: str, updates: Optional[Dict[str, Any]] = None, projects_dir: Optional[Path] = None) -> Dict[str, Any]:
    with _MANIFEST_LOCK:
        return _save_manifest_locked_impl(
            project_id,
            updates=updates,
            projects_dir=PROJECTS_DIR if projects_dir is None else projects_dir,
            load_manifest=load_manifest,
            manifest_corrupt_reason=manifest_corrupt_reason,
        )


def _save_manifest_locked(project_id: str, updates: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return save_manifest(project_id, updates)


def get_project_summary(project_id: str, active_project_id: str = "default") -> Dict[str, Any]:
    return compute_project_summary(
        project_id,
        active_project_id,
        projects_dir=PROJECTS_DIR,
        load_manifest=load_manifest,
        manifest_corrupt_reason=manifest_corrupt_reason,
        logger=logger,
    )


def generate_lua_spawn_script(project_id: Optional[str] = None, write_to_disk: bool = True) -> Dict[str, Any]:
    try:
        return generate_lua_script_impl(project_id, write_to_disk=write_to_disk, projects_dir=PROJECTS_DIR, load_manifest=load_manifest)
    except TextEncodingError as exc:
        return {"ok": False, "code": "LUA_ENCODING_NOT_REPRESENTABLE",
                "http_status": 400, "error": str(exc), "entity_count": 0, "lua_code": ""}


def list_projects() -> Dict[str, Any]:
    return list_projects_impl(
        projects_dir=PROJECTS_DIR,
        generate_lua_spawn_script=generate_lua_spawn_script,
        get_project_summary=get_project_summary,
    )


def create_project(payload: Dict[str, Any]) -> Dict[str, Any]:
    return create_project_impl(
        payload,
        projects_dir=PROJECTS_DIR,
        switch_project=switch_project,
        list_projects=list_projects,
    )


def switch_project(payload: Dict[str, Any]) -> Dict[str, Any]:
    return switch_project_impl(
        payload,
        projects_dir=PROJECTS_DIR,
        load_manifest=load_manifest,
        generate_lua_spawn_script=generate_lua_spawn_script,
        list_projects=list_projects,
    )


def save_project_and_snapshot(payload: Dict[str, Any]) -> Dict[str, Any]:
    return save_project_and_snapshot_impl(
        payload,
        projects_dir=PROJECTS_DIR,
        save_manifest=save_manifest,
        generate_lua_spawn_script=generate_lua_spawn_script,
        list_projects=list_projects,
    )


def simulate_lua_spawn_script(project_id: Optional[str] = None) -> Dict[str, Any]:
    return simulate_lua_spawn_script_impl(
        project_id,
        generate_lua_spawn_script=generate_lua_spawn_script,
    )


__all__ = [
    "STUDIO_ROOT",
    "PROJECTS_DIR",
    "logger",
    "sanitize_project_id",
    "default_manifest",
    "manifest_corrupt_reason",
    "load_manifest",
    "save_manifest",
    "get_project_summary",
    "generate_lua_spawn_script",
    "list_projects",
    "create_project",
    "switch_project",
    "save_project_and_snapshot",
    "simulate_lua_spawn_script",
    "_project_dir",
    "_manifest_file",
    "_project_exists",
    "_load_manifest_locked",
    "_save_manifest_locked",
    "_project_error",
    "_validate_explicit_project_id",
    "_resolve_project_id",
]