#!/usr/bin/env python3
"""Settings loading, caching and persistence for the settings service.

Focused implementation module for the M3d split of
``backend/settings_service.py``.  The facade (:mod:`settings_service`)
owns the live configuration roots and forwards them at call time.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Callable, Dict

from path_security import is_system_path

logger = logging.getLogger("settings_service")


def _load_settings_uncached_impl(
    auto_detect_paths: Callable[[], Dict[str, str]],
    default_settings: Dict[str, Any],
    local_settings_path: Callable[[], Path],
    template_file: Path,
    addons_input_dir: Path,
    exports_dir: Path,
) -> Dict[str, Any]:
    # Read-only (B07): no ensure_dirs() here, so GETs that load
    # settings (project list, settings page, SDK manifest) create no
    # directories.  save_settings() ensures them on explicit writes.
    detected = auto_detect_paths()
    data = dict(default_settings)
    for k, v in detected.items():
        if v:
            data[k] = v
    warnings: list[str] = []
    # Local (user-saved) file first; if it is corrupt, fall back to the
    # shipped template instead of silently using bare defaults (B18).
    local_file = local_settings_path()
    candidates = [f for f in (local_file, template_file) if f.is_file()]
    loaded_any = False
    for src_file in candidates:
        try:
            loaded = json.loads(src_file.read_text(encoding="utf-8"))
            if not isinstance(loaded, dict):
                raise ValueError("settings file is not a JSON object")
        except Exception as exc:
            logger.warning(
                "Settings file %s unreadable, trying next source/defaults",
                src_file, exc_info=True,
            )
            warnings.append(
                f"Settings file {src_file.name} is corrupt/unreadable "
                f"({type(exc).__name__}: {exc}); fell back to "
                + ("the template settings" if src_file == local_file and len(candidates) > 1 else "default settings")
            )
            continue
        is_local = src_file == local_file
        for k, v in loaded.items():
            if k in ("anomaly_path", "mo2_path") and not v and is_local:
                # Explicitly cleared by the user in their saved
                # settings: respect the empty value instead of
                # force-refilling it via auto-detect (B18).  In the
                # shipped template "" just means "unset".
                data[k] = ""
                continue
            if k in ("anomaly_path", "mo2_path", "addons_input_path", "mods_output_path") and not v:
                continue
            data[k] = v
        if "first_run_completed" in loaded:
            data["first_run_completed"] = bool(loaded["first_run_completed"])
        elif "setup_completed" in loaded:
            data["first_run_completed"] = bool(loaded["setup_completed"])
        else:
            data["first_run_completed"] = False
        loaded_any = True
        break
    if not loaded_any:
        data["first_run_completed"] = False
    if warnings:
        data["settings_warnings"] = warnings
    if not data.get("addons_input_path"):
        data["addons_input_path"] = detected.get("addons_input_path") or str(addons_input_dir)
    if not data.get("mods_output_path"):
        data["mods_output_path"] = str(exports_dir)
    if data.get("language") not in ("en", "ru"):
        data["language"] = "en"
    return data


def _settings_cache_key_impl(
    local_settings_path: Callable[[], Path],
    template_file: Path,
) -> tuple:
    key = []
    for path in (local_settings_path(), template_file):
        try:
            stat = path.stat()
            key.append((str(path), stat.st_mtime_ns, stat.st_size))
        except OSError:
            key.append((str(path), None, None))
    return tuple(key)


def load_settings_impl(
    auto_detect_paths: Callable[[], Dict[str, str]],
    default_settings: Dict[str, Any],
    local_settings_path: Callable[[], Path],
    template_file: Path,
    addons_input_dir: Path,
    exports_dir: Path,
    cache: Dict[str, Any],
    lock: "Any",
) -> Dict[str, Any]:
    key = _settings_cache_key_impl(local_settings_path, template_file)
    with lock:
        if cache.get("key") == key and "value" in cache:
            return dict(cache["value"])
    result = _load_settings_uncached_impl(
        auto_detect_paths=auto_detect_paths,
        default_settings=default_settings,
        local_settings_path=local_settings_path,
        template_file=template_file,
        addons_input_dir=addons_input_dir,
        exports_dir=exports_dir,
    )
    with lock:
        cache["key"] = key
        cache["value"] = dict(result)
    return result


def save_settings_impl(
    updates: Dict[str, Any] | None,
    kwargs: Dict[str, Any],
    *,
    ensure_dirs: Callable[[], None],
    load_settings: Callable[[], Dict[str, Any]],
    auto_detect_paths: Callable[[], Dict[str, str]],
    normalize_anomaly_root: Callable[[str], str],
    local_settings_path: Callable[[], Path],
    invalidate_settings_cache: Callable[[], None],
    validate_paths: Callable[..., Dict[str, Any]],
    atomic_write_text: Callable[..., Any],
) -> Dict[str, Any]:
    updates = dict(updates or {})
    updates.update(kwargs)
    ensure_dirs()  # explicit write operation (see load_settings)
    current = load_settings()
    # Load warnings are reported to the caller, never persisted.
    load_warnings = current.pop("settings_warnings", [])
    if updates.get("auto_detect"):
        for dk, dv in auto_detect_paths().items():
            if dv:
                current[dk] = dv
    for k in (
        "anomaly_path",
        "mo2_path",
        "addons_input_path",
        "mods_output_path",
        "active_project",
        "language",
        "autosave_interval_sec",
        "strict_db0_only",
        "first_run_completed",
    ):
        if k in updates and updates[k] is not None:
            current[k] = updates[k]
    if current.get("anomaly_path"):
        current["anomaly_path"] = normalize_anomaly_root(str(current["anomaly_path"]))
    # Configured paths become deploy/write targets later: never let a
    # settings payload point them into a system directory.
    for key in ("anomaly_path", "mo2_path", "addons_input_path",
                "mods_output_path"):
        value = str(current.get(key) or "").strip()
        if value and is_system_path(value):
            return {"ok": False, "code": "WRITE_TARGET_REJECTED",
                    "error": f"Refusing {key} inside a system directory: {value}",
                    "settings": current}
    # No auto-detect refill here (B18): load_settings() already
    # pre-fills a detected path when none was ever saved, so an empty
    # anomaly_path at this point means the user explicitly cleared it
    # (or nothing was detected).  Refilling would undo the clearing on
    # any unrelated save (e.g. switching projects).  Explicit
    # auto_detect above remains available.
    if current.get("anomaly_path"):
        current["first_run_completed"] = True
    if current.get("language") not in ("en", "ru"):
        current["language"] = "en"
    atomic_write_text(
        local_settings_path(), json.dumps(current, indent=2, ensure_ascii=False),
        encoding="utf-8", backup=True,
    )
    invalidate_settings_cache()
    val = validate_paths(
        current.get("anomaly_path", ""),
        current.get("mo2_path", ""),
        current.get("addons_input_path", ""),
        current.get("mods_output_path", ""),
        create_dirs=True,
    )
    result: Dict[str, Any] = {"ok": True, "settings": current, "validation": val}
    if load_warnings:
        result["settings_warnings"] = load_warnings
    return result