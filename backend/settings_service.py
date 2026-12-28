#!/usr/bin/env python3
"""
Anomaly Studio v0.2.0-alpha — Persistent Settings, Path Setup Wizard & MO2/Addon Importer (English UI)
====================================================================================================
Author / Credits: EternalPain
"""
from __future__ import annotations
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
from studio_root import get_studio_root  # noqa: E402
from path_security import PathTraversalError, is_system_path, is_within, safe_join  # noqa: E402
from atomic_io import atomic_copy_file, atomic_write_bytes, atomic_write_text  # noqa: E402

logger = logging.getLogger(__name__)

# Serializes settings read-modify-write cycles.
_SETTINGS_LOCK = threading.RLock()

# Performance: load_settings() is called on hot paths (every VFS
# access, project-scope check, settings GET).  Cache the parsed
# result keyed by the settings files' (mtime_ns, size); any external
# edit or save_settings() invalidates it.  Callers get a copy.
_SETTINGS_CACHE: Dict[str, Any] = {}
_AUTO_DETECT_CACHE: Dict[str, Any] = {}
_NORMALIZE_CACHE: Dict[str, Any] = {}
_CACHE_TTL_SEC = 5.0

# Caps against zip bombs / runaway imports from untrusted mod archives.
MAX_IMPORT_FILES = 20000
MAX_IMPORT_BYTES = 4 * 1024 * 1024 * 1024

STUDIO_ROOT = get_studio_root()
CONFIG_DIR = STUDIO_ROOT / "config"
SETTINGS_TEMPLATE_FILE = CONFIG_DIR / "studio_settings.json"
SETTINGS_FILE = CONFIG_DIR / "studio_settings.local.json"
CACHE_DIR = STUDIO_ROOT / ".studio_cache"


def local_settings_path() -> Path:
    """Active local settings file (E2E may override via ANOMALY_STUDIO_E2E_SETTINGS)."""
    override = os.environ.get("ANOMALY_STUDIO_E2E_SETTINGS", "").strip()
    if override:
        return Path(override).expanduser()
    return SETTINGS_FILE
PROJECTS_DIR = STUDIO_ROOT / "projects"
EXPORTS_DIR = STUDIO_ROOT / "exports"
ADDONS_INPUT_DIR = STUDIO_ROOT / "addons_input"


def _auto_detect_paths_uncached() -> Dict[str, str]:
    """Scans common user directories to pre-fill Anomaly 1.5.3, MO2, Addons Input, and Mods Output paths on first start."""
    home = Path.home()
    anom_candidates = [
        home / "Downloads" / "Anomaly-1.5.3-Full.2",
        home / "Games" / "Anomaly",
        home / "Anomaly",
        Path.home() / "Games" / "Anomaly",
        Path("C:/Games/Anomaly"),
        Path("D:/Games/Anomaly"),
    ]
    mo2_candidates = [
        home / "Downloads" / "Mod.Organizer-2.5.2",
        home / "Games" / "MO2",
        home / "ModOrganizer2",
        Path("C:/Modding/MO2"),
    ]
    detected_anom = ""
    for c in anom_candidates:
        if c.is_dir() and (c / "db").is_dir():
            detected_anom = str(c)
            break
    detected_mo2 = ""
    for c in mo2_candidates:
        if c.is_dir() and ((c / "mods").is_dir() or (c / "ModOrganizer.exe").is_file()):
            detected_mo2 = str(c)
            break
    default_input = str(( Path(detected_mo2) / "mods" ) if (detected_mo2 and (Path(detected_mo2) / "mods").is_dir()) else ADDONS_INPUT_DIR)
    default_output = str(EXPORTS_DIR)
    return {
        "anomaly_path": detected_anom,
        "mo2_path": detected_mo2,
        "addons_input_path": default_input,
        "mods_output_path": default_output,
    }


def auto_detect_paths() -> Dict[str, str]:
    now = time.monotonic()
    cached = _AUTO_DETECT_CACHE.get("value")
    if cached is not None and now - _AUTO_DETECT_CACHE.get("ts", 0) < _CACHE_TTL_SEC:
        return dict(cached)
    result = _auto_detect_paths_uncached()
    _AUTO_DETECT_CACHE["value"] = dict(result)
    _AUTO_DETECT_CACHE["ts"] = now
    return result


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


def ensure_dirs() -> None:
    for d in (CONFIG_DIR, CACHE_DIR, PROJECTS_DIR, EXPORTS_DIR, ADDONS_INPUT_DIR, PROJECTS_DIR / "default" / "gamedata"):
        d.mkdir(parents=True, exist_ok=True)


def _load_settings_uncached() -> Dict[str, Any]:
    # Read-only (B07): no ensure_dirs() here, so GETs that load
    # settings (project list, settings page, SDK manifest) create no
    # directories.  save_settings() ensures them on explicit writes.
    detected = auto_detect_paths()
    data = dict(DEFAULT_SETTINGS)
    for k, v in detected.items():
        if v:
            data[k] = v
    warnings: List[str] = []
    # Local (user-saved) file first; if it is corrupt, fall back to the
    # shipped template instead of silently using bare defaults (B18).
    local_file = local_settings_path()
    candidates = [f for f in (local_file, SETTINGS_TEMPLATE_FILE) if f.is_file()]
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
        data["addons_input_path"] = detected.get("addons_input_path") or str(ADDONS_INPUT_DIR)
    if not data.get("mods_output_path"):
        data["mods_output_path"] = str(EXPORTS_DIR)
    if data.get("language") not in ("en", "ru"):
        data["language"] = "en"
    return data


def _settings_cache_key():
    key = []
    for path in (local_settings_path(), SETTINGS_TEMPLATE_FILE):
        try:
            stat = path.stat()
            key.append((str(path), stat.st_mtime_ns, stat.st_size))
        except OSError:
            key.append((str(path), None, None))
    return tuple(key)


def load_settings() -> Dict[str, Any]:
    key = _settings_cache_key()
    with _SETTINGS_LOCK:
        if _SETTINGS_CACHE.get("key") == key and "value" in _SETTINGS_CACHE:
            return dict(_SETTINGS_CACHE["value"])
    result = _load_settings_uncached()
    with _SETTINGS_LOCK:
        _SETTINGS_CACHE["key"] = key
        _SETTINGS_CACHE["value"] = dict(result)
    return result


_DB0_NAME_RE = re.compile(r"^.+\.db\d+$", re.IGNORECASE)


def _is_db0_archive_name(name: str) -> bool:
    return bool(_DB0_NAME_RE.match(str(name or ""))) and not str(name).startswith(".")


def _find_db0_archives(base: Path) -> List[Path]:
    if not base.is_dir():
        return []
    return [
        p for p in base.rglob("*.db*")
        if p.is_file() and _is_db0_archive_name(p.name)
    ]


def _invalidate_settings_cache() -> None:
    with _SETTINGS_LOCK:
        _SETTINGS_CACHE.clear()
        _AUTO_DETECT_CACHE.clear()
        _NORMALIZE_CACHE.clear()


def _normalize_anomaly_root(raw_path: str) -> str:
    # Cached (TTL): the uncached version rglobs db/**/*.db* on every
    # call, which get_global_vfs() does per request.
    if raw_path:
        now = time.monotonic()
        cached = _NORMALIZE_CACHE.get(raw_path)
        if cached and now - cached[0] < _CACHE_TTL_SEC:
            return cached[1]
        result = _normalize_anomaly_root_uncached(raw_path)
        _NORMALIZE_CACHE[raw_path] = (now, result)
        return result
    return _normalize_anomaly_root_uncached(raw_path)


def _normalize_anomaly_root_uncached(raw_path: str) -> str:
    if not raw_path:
        return ""
    p = Path(raw_path).expanduser()
    if p.is_file():
        p = p.parent
    # Walk up ancestors if the user selected db/, db/configs/, db/levels/, bin/, gamedata/, etc.
    for anc in [p] + list(p.parents)[:4]:
        if (anc / "db").is_dir() and _find_db0_archives(anc / "db"):
            return str(anc)
    # Check immediate child folders if user selected a parent directory like Downloads/
    if p.is_dir():
        for sub in (p / "Anomaly-1.5.3-Full.2", p / "Anomaly"):
            if sub.is_dir() and (sub / "db").is_dir():
                return str(sub)
        try:
            for child in sorted(p.iterdir()):
                if child.is_dir() and (child / "db").is_dir() and _find_db0_archives(child / "db"):
                    return str(child)
        except Exception:
            logger.debug(
                "Could not scan %s for an Anomaly install", p, exc_info=True
            )
    return str(p)


def resolve_mods_output_path(
    raw: object,
    studio_root: Path | str,
    *,
    default: Path | str | None = None,
) -> Path:
    """Resolve configured mods output dir relative to *studio_root*, not cwd."""
    base = Path(studio_root).resolve()
    fallback = (
        Path(default).resolve() if default is not None else (base / "exports")
    )
    text = str(raw or "").strip()
    if not text:
        return fallback
    p = Path(text).expanduser()
    if not p.is_absolute():
        p = (base / p).resolve()
    else:
        p = p.resolve()
    return p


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
    anomaly_path = _normalize_anomaly_root(str(anomaly_path or "").strip())
    mo2_path = str(mo2_path or "").strip()
    anom_p = Path(anomaly_path).expanduser() if anomaly_path else None
    mo2_p = Path(mo2_path).expanduser() if mo2_path else None
    in_p = Path(addons_input_path).expanduser() if addons_input_path else ADDONS_INPUT_DIR
    out_p = Path(mods_output_path).expanduser() if mods_output_path else EXPORTS_DIR

    anom_db = anom_p / "db" if anom_p is not None else None
    db0_files = _find_db0_archives(anom_db) if anom_db is not None else []
    anom_valid = bool(
        anom_p is not None and anom_p.is_dir()
        and anom_db is not None and anom_db.is_dir()
        and len(db0_files) > 0)

    if mo2_p is None:
        mo2_mods = None
        mo2_valid = False
    else:
        mo2_mods = mo2_p / "mods" if (mo2_p / "mods").is_dir() else (mo2_p if mo2_p.is_dir() else None)
        mo2_valid = mo2_p.is_dir() and (
            (mo2_p / "ModOrganizer.exe").is_file()
            or (mo2_p / "mods").is_dir()
            or mo2_p.name.lower() == "mods"
        )
    mo2_mod_count = 0
    if mo2_mods and mo2_mods.is_dir():
        mo2_mod_count = sum(1 for x in mo2_mods.iterdir() if x.is_dir() and not x.name.startswith("."))

    if create_dirs:
        for directory, label in ((in_p, "addons input"), (out_p, "mods output")):
            try:
                directory.mkdir(parents=True, exist_ok=True)
            except Exception:
                logger.debug("Could not create %s dir %s", label, directory,
                             exc_info=True)

    input_valid = in_p.is_dir()
    output_valid = out_p.is_dir() and os.access(str(out_p), os.W_OK)

    return {
        "anomaly_path": str(anom_p) if anom_p is not None else "",
        "anomaly_valid": anom_valid,
        "anomaly_db_dir": str(anom_db) if anom_db is not None and anom_db.is_dir() else "",
        "anomaly_db0_count": len(db0_files),
        "db0_count": len(db0_files),
        "mo2_path": str(mo2_p) if mo2_p is not None else "",
        "mo2_valid": mo2_valid,
        "mo2_mods_dir": str(mo2_mods) if mo2_mods else "",
        "mo2_mod_count": mo2_mod_count,
        "mo2_mods_Count": mo2_mod_count,
        "addons_input_path": str(in_p),
        "addons_input_valid": input_valid,
        "addons_input_count": sum(1 for x in in_p.iterdir() if not x.name.startswith(".")) if in_p.is_dir() else 0,
        "mods_output_path": str(out_p),
        "mods_output_valid": output_valid,
    }


def save_settings(updates: Dict[str, Any] | None = None, **kwargs: Any) -> Dict[str, Any]:
    with _SETTINGS_LOCK:
        return _save_settings_locked(updates, **kwargs)


def _save_settings_locked(updates: Dict[str, Any] | None = None, **kwargs: Any) -> Dict[str, Any]:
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
        current["anomaly_path"] = _normalize_anomaly_root(str(current["anomaly_path"]))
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
    _invalidate_settings_cache()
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


def browse_directory_dialog(title: str = "Select Directory", initial_dir: str = "") -> Dict[str, Any]:
    """Opens a native OS folder selection dialog on Windows (WinForms FolderBrowserDialog) and Linux (zenity/kdialog/tkinter)."""
    if not isinstance(title, str) or not isinstance(initial_dir, str):
        # Non-string values would reach subprocess/tkinter as arguments
        # and crash with a 500; reject them with a structured result
        # (the route maps INVALID_INPUT to HTTP 400).
        return {
            "ok": False,
            "code": "INVALID_INPUT",
            "error": "title and initial_dir must be strings",
        }
    init_p = str(Path(initial_dir).expanduser()) if initial_dir and Path(initial_dir).expanduser().is_dir() else str(Path.home())
    if os.name == "nt":
        try:
            # Title/path travel via the environment, never interpolated
            # into the script text (json.dumps is not PowerShell escaping;
            # "$(...)" in a title would otherwise execute).
            ps_script = (
                "Add-Type -AssemblyName System.Windows.Forms; "
                "$f = New-Object System.Windows.Forms.FolderBrowserDialog; "
                "$f.Description = $env:ANOMALY_STUDIO_DIALOG_TITLE; "
                "$f.SelectedPath = $env:ANOMALY_STUDIO_DIALOG_INIT; "
                "$f.ShowNewFolderButton = $true; "
                "if ($f.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $f.SelectedPath }"
            )
            ps_env = os.environ.copy()
            ps_env["ANOMALY_STUDIO_DIALOG_TITLE"] = str(title)
            ps_env["ANOMALY_STUDIO_DIALOG_INIT"] = str(init_p)
            res = subprocess.run(
                ["powershell", "-NoProfile", "-STA", "-Command", ps_script],
                env=ps_env,
                capture_output=True,
                text=True, encoding="utf-8", errors="replace",
                timeout=120,
            )
            chosen = (res.stdout or "").strip()
            if chosen:
                return {"ok": True, "path": chosen}
            return {"ok": False, "cancelled": True}
        except Exception as e:
            logger.warning("Directory dialog failed: %s", e, exc_info=True)
            return {"ok": False, "error": str(e)}
    env = os.environ.copy()
    if not env.get("DISPLAY"):
        env["DISPLAY"] = ":0"
    if shutil.which("zenity"):
        try:
            res = subprocess.run(
                ["zenity", "--file-selection", "--directory", f"--title={title}", f"--filename={init_p}/"],
                env=env,
                capture_output=True,
                text=True, encoding="utf-8", errors="replace",
                timeout=120,
            )
            if res.returncode == 0 and res.stdout.strip():
                return {"ok": True, "path": res.stdout.strip()}
            return {"ok": False, "cancelled": True}
        except Exception as e:
            logger.warning("Directory dialog failed: %s", e, exc_info=True)
            return {"ok": False, "error": str(e)}
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        selected = filedialog.askdirectory(title=title, initialdir=init_p)
        root.destroy()
        if selected:
            return {"ok": True, "path": selected}
        return {"ok": False, "cancelled": True}
    except Exception as e:
        logger.warning("Directory dialog failed: %s", e, exc_info=True)
        return _browse_dir_list_dirs_fallback(title, initial_dir, str(e))


def _browse_dir_list_dirs_fallback(
    title: str, initial_dir: str, reason: str = "",
) -> Dict[str, Any]:
    """Structured fallback when no native OS folder dialog is available."""
    listing = list_filesystem_dirs(initial_dir)
    listing.update({
        "ok": True,
        "picker_mode": "list_dirs",
        "use_list_dirs": True,
        "cancelled": False,
        "native_dialog": False,
        "message": reason or "Native folder dialog unavailable; use in-app picker.",
        "title": title,
    })
    return listing


def _is_cache_folder_name(name: str) -> bool:
    """B-06: MO2/cache helper folders ([MO2]_tex_cache, *_cache,
    overwrite, separators) are not importable mods."""
    n = (name or "").strip().lower()
    return (
        n.startswith("[mo2]")
        or n.endswith("_cache")
        or n in ("cache", "_tex_cache", "tex_cache", "overwrite")
        or n.endswith("_separator")
    )


def list_importable_mods() -> Dict[str, Any]:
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
                if _is_cache_folder_name(item.name):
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


def import_mod_into_project(payload: Dict[str, Any]) -> Dict[str, Any]:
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
    if src.is_dir() and _is_cache_folder_name(src.name):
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

    dest_gamedata = safe_join(PROJECTS_DIR, proj_id, "gamedata")
    copied_files: List[str] = []
    total_bytes = 0
    staging_dir = safe_join(
        PROJECTS_DIR, f".import-staging-{uuid.uuid4().hex}")
    staging_gamedata = staging_dir / "gamedata"

    def _budget_file() -> bool:
        return len(copied_files) < MAX_IMPORT_FILES

    def _budget_bytes(nbytes: int) -> bool:
        nonlocal total_bytes
        total_bytes += max(0, nbytes)
        return total_bytes <= MAX_IMPORT_BYTES

    def _rollback_created_project() -> None:
        if created_project:
            shutil.rmtree(safe_join(PROJECTS_DIR, proj_id), ignore_errors=True)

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


def list_filesystem_dirs(current_path: str = "") -> Dict[str, Any]:
    """
    Cross-platform directory browser API (works identically on Windows C:\\/D:\\, Linux /, and macOS
    inside both the Native Zero-Socket Desktop App and the Web Edition).
    """
    if not isinstance(current_path, str):
        # Reject non-string paths (int/float/bool/list/dict/bytes) with a
        # structured result instead of letting Path() raise TypeError and
        # turn the route into HTTP 500.  Empty string still means "home".
        return {
            "ok": False,
            "code": "INVALID_INPUT",
            "error": "path must be a string",
        }
    is_win = os.name == "nt"
    roots: List[str] = []
    if is_win:
        for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ":
            drv = f"{letter}:\\"
            if Path(drv).is_dir():
                roots.append(drv)
    else:
        roots = [str(Path.home()), "/media", "/mnt", "/"]

    target = Path(current_path).expanduser() if current_path else Path.home()
    if not target.is_dir():
        target = Path.home()
    target = target.resolve()

    subdirs: List[Dict[str, Any]] = []
    try:
        for child in sorted(target.iterdir(), key=lambda p: p.name.lower()):
            if child.is_dir() and not child.name.startswith("."):
                has_db0 = (child / "db").is_dir()
                has_mo2 = (child / "mods").is_dir() or (child / "ModOrganizer.exe").is_file()
                subdirs.append({
                    "name": child.name,
                    "path": str(child),
                    "is_anomaly_candidate": has_db0,
                    "is_mo2_candidate": has_mo2,
                })
    except Exception:
        logger.debug("Could not list directory %s", target, exc_info=True)

    parent = str(target.parent) if target.parent != target else str(target)
    return {
        "ok": True,
        "platform": "windows" if is_win else sys.platform,
        "current_path": str(target),
        "parent_path": parent,
        "roots": roots,
        "subdirs": subdirs[:250],
        # Paket AM: the 250 cap was silent -- the picker looked
        # complete in a folder with more subdirectories.
        "total_subdirs": len(subdirs),
        "truncated": len(subdirs) > 250,
    }
