#!/usr/bin/env python3
"""
Anomaly Studio v0.2.0-alpha — Persistent Settings, Path Setup Wizard & MO2/Addon Importer (English UI)
===================================================================================================
Author / Credits: EternalPain

Thin, backward-compatible facade for the settings service.

The implementation lives in focused modules so no single file owns the
whole settings/path/import workflow:

  settings_state.py    settings lock, caches and TTL shared by the implementations
  settings_paths.py    auto-detection, normalisation, ensure_dirs, validation
  settings_core.py     load/save, the settings cache and the write path
  settings_import.py   mod listing and staged/rollback import
  settings_dialogs.py  native folder picker and directory browser

All historical public/private names remain importable from this facade and
live code (``backend/server.py``, routes, exports, tests) keeps importing
``settings_service``.  The facade is the patch boundary: public functions
bind the live configuration roots and the current patched helper functions
at call time, so ``mock.patch.object(settings_service, "SETTINGS_FILE")``
and the existing ``patch.object(settings_service, ...)`` tests behave
exactly as before.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))

from studio_root import get_studio_root  # noqa: E402
from atomic_io import atomic_copy_file, atomic_write_bytes, atomic_write_text  # noqa: E402

import settings_core  # noqa: E402
import settings_dialogs  # noqa: E402
import settings_import  # noqa: E402
import settings_paths  # noqa: E402
import settings_state  # noqa: E402

logger = logging.getLogger("settings_service")

# Live configuration roots and caps.  The implementation modules receive
# these values (and the patched helpers below) at call time, so rebinding
# them here is the supported patch point.
STUDIO_ROOT = get_studio_root()
CONFIG_DIR = STUDIO_ROOT / "config"
SETTINGS_TEMPLATE_FILE = CONFIG_DIR / "studio_settings.json"
SETTINGS_FILE = CONFIG_DIR / "studio_settings.local.json"
CACHE_DIR = STUDIO_ROOT / ".studio_cache"
PROJECTS_DIR = STUDIO_ROOT / "projects"
EXPORTS_DIR = STUDIO_ROOT / "exports"
ADDONS_INPUT_DIR = STUDIO_ROOT / "addons_input"

MAX_IMPORT_FILES = 20000
MAX_IMPORT_BYTES = 4 * 1024 * 1024 * 1024

DEFAULT_SETTINGS: Dict[str, Any] = {
    "anomaly_path": "",
    "mo2_path": "",
    "addons_input_path": str(ADDONS_INPUT_DIR),
    "mods_output_path": str(EXPORTS_DIR),
    "active_project": "default",
    "language": "en",
    "autosave_interval_sec": 15,
    "strict_db0_only": True,
    "first_run_completed": False,
}

# Re-exported shared state (the same objects settings_state owns).
_SETTINGS_LOCK = settings_state._SETTINGS_LOCK
_SETTINGS_CACHE = settings_state._SETTINGS_CACHE
_AUTO_DETECT_CACHE = settings_state._AUTO_DETECT_CACHE
_NORMALIZE_CACHE = settings_state._NORMALIZE_CACHE
_CACHE_TTL_SEC = settings_state._CACHE_TTL_SEC
_DB0_NAME_RE = settings_paths._DB0_NAME_RE


def local_settings_path() -> Path:
    """Active local settings file (E2E may override via ANOMALY_STUDIO_E2E_SETTINGS)."""
    return settings_paths.local_settings_path_impl(SETTINGS_FILE)


def _auto_detect_paths_uncached(
    addons_input_dir: Path | None = None,
    exports_dir: Path | None = None,
) -> Dict[str, str]:
    if addons_input_dir is None:
        addons_input_dir = ADDONS_INPUT_DIR
    if exports_dir is None:
        exports_dir = EXPORTS_DIR
    return settings_paths._auto_detect_paths_uncached_impl(
        addons_input_dir, exports_dir)


def auto_detect_paths() -> Dict[str, str]:
    return settings_paths.auto_detect_paths_impl(
        ADDONS_INPUT_DIR,
        EXPORTS_DIR,
        _AUTO_DETECT_CACHE,
        _CACHE_TTL_SEC,
        _auto_detect_paths_uncached,
    )


def ensure_dirs() -> None:
    settings_paths.ensure_dirs_impl(
        CONFIG_DIR,
        CACHE_DIR,
        PROJECTS_DIR,
        EXPORTS_DIR,
        ADDONS_INPUT_DIR,
    )


def _settings_cache_key():
    return settings_core._settings_cache_key_impl(
        local_settings_path, SETTINGS_TEMPLATE_FILE)


def load_settings() -> Dict[str, Any]:
    return settings_core.load_settings_impl(
        auto_detect_paths=auto_detect_paths,
        default_settings=DEFAULT_SETTINGS,
        local_settings_path=local_settings_path,
        template_file=SETTINGS_TEMPLATE_FILE,
        addons_input_dir=ADDONS_INPUT_DIR,
        exports_dir=EXPORTS_DIR,
        cache=_SETTINGS_CACHE,
        lock=_SETTINGS_LOCK,
    )


def _load_settings_uncached() -> Dict[str, Any]:
    return settings_core._load_settings_uncached_impl(
        auto_detect_paths=auto_detect_paths,
        default_settings=DEFAULT_SETTINGS,
        local_settings_path=local_settings_path,
        template_file=SETTINGS_TEMPLATE_FILE,
        addons_input_dir=ADDONS_INPUT_DIR,
        exports_dir=EXPORTS_DIR,
    )


def _invalidate_settings_cache() -> None:
    settings_state.invalidate_all()


def _is_db0_archive_name(name: str) -> bool:
    return settings_paths._is_db0_archive_name_impl(name)


def _find_db0_archives(base: Path) -> List[Path]:
    return settings_paths._find_db0_archives_impl(base, _is_db0_archive_name)


def _normalize_anomaly_root_uncached(raw_path: str) -> str:
    return settings_paths._normalize_anomaly_root_uncached_impl(
        raw_path, _find_db0_archives)


def _normalize_anomaly_root(raw_path: str) -> str:
    return settings_paths._normalize_anomaly_root_impl(
        raw_path,
        _NORMALIZE_CACHE,
        _CACHE_TTL_SEC,
        _normalize_anomaly_root_uncached,
    )


def resolve_mods_output_path(
    raw: object,
    studio_root: Path | str,
    *,
    default: Path | str | None = None,
) -> Path:
    """Resolve configured mods output dir relative to *studio_root*, not cwd."""
    return settings_paths.resolve_mods_output_path_impl(
        raw, studio_root, default=default)


def validate_paths(
    anomaly_path: str,
    mo2_path: str,
    addons_input_path: str = "",
    mods_output_path: str = "",
    *,
    create_dirs: bool = False,
) -> Dict[str, Any]:
    """Validate configured paths.

    Read-only by default (B07): GET routes must not create directories.
    Only explicit write operations (``save_settings``) pass
    ``create_dirs=True``.  Empty values stay unset and are never
    interpreted as ``Path("")`` (the current working directory)."""
    return settings_paths.validate_paths_impl(
        anomaly_path,
        mo2_path,
        addons_input_path,
        mods_output_path,
        create_dirs=create_dirs,
        addons_input_dir=ADDONS_INPUT_DIR,
        exports_dir=EXPORTS_DIR,
        normalize_anomaly_root=_normalize_anomaly_root,
        find_db0_archives=_find_db0_archives,
    )


def save_settings(updates: Dict[str, Any] | None = None, **kwargs: Any) -> Dict[str, Any]:
    with _SETTINGS_LOCK:
        return _save_settings_locked(updates, **kwargs)


def _save_settings_locked(updates: Dict[str, Any] | None = None, **kwargs: Any) -> Dict[str, Any]:
    return settings_core.save_settings_impl(
        updates,
        kwargs,
        ensure_dirs=ensure_dirs,
        load_settings=load_settings,
        auto_detect_paths=auto_detect_paths,
        normalize_anomaly_root=_normalize_anomaly_root,
        local_settings_path=local_settings_path,
        invalidate_settings_cache=_invalidate_settings_cache,
        validate_paths=validate_paths,
        atomic_write_text=atomic_write_text,
    )


def _is_cache_folder_name(name: str) -> bool:
    return settings_import._is_cache_folder_name_impl(name)


def list_importable_mods() -> Dict[str, Any]:
    return settings_import.list_importable_mods_impl(
        load_settings=load_settings,
        validate_paths=validate_paths,
        is_cache_folder_name=_is_cache_folder_name,
    )


def import_mod_into_project(payload: Dict[str, Any]) -> Dict[str, Any]:
    return settings_import.import_mod_into_project_impl(
        payload,
        projects_dir=PROJECTS_DIR,
        load_settings=load_settings,
        max_import_files=MAX_IMPORT_FILES,
        max_import_bytes=MAX_IMPORT_BYTES,
        atomic_copy_file=atomic_copy_file,
        atomic_write_bytes=atomic_write_bytes,
        is_cache_folder_name=_is_cache_folder_name,
    )


def browse_directory_dialog(
    title: str = "Select Directory",
    initial_dir: str = "",
) -> Dict[str, Any]:
    """Opens a native OS folder selection dialog on Windows (WinForms FolderBrowserDialog) and Linux (zenity/kdialog/tkinter)."""
    return settings_dialogs.browse_directory_dialog_impl(
        title,
        initial_dir,
        list_dirs=list_filesystem_dirs,
        fallback=_browse_dir_list_dirs_fallback,
    )


def _browse_dir_list_dirs_fallback(
    title: str,
    initial_dir: str,
    reason: str = "",
) -> Dict[str, Any]:
    return settings_dialogs._browse_dir_list_dirs_fallback_impl(
        title, initial_dir, reason, list_dirs=list_filesystem_dirs)


def list_filesystem_dirs(current_path: str = "") -> Dict[str, Any]:
    """
    Cross-platform directory browser API (works identically on Windows C:\\/D:\\, Linux /, and macOS
    inside both the Native Zero-Socket Desktop App and the Web Edition).
    """
    return settings_dialogs.list_filesystem_dirs_impl(current_path)