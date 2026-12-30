#!/usr/bin/env python3
"""Path detection, normalisation and validation for the settings service.

M3d split of ``backend/settings_service.py``; facade forwards live roots
at call time (pure w.r.t. arguments).
"""
from __future__ import annotations

import logging
import os
import re
import time
from pathlib import Path
from typing import Any, Callable, Dict, List

from path_security import path_is_resolvable

logger = logging.getLogger("settings_service")

_DB0_NAME_RE = re.compile(r"^.+\.db\d+$", re.IGNORECASE)


def local_settings_path_impl(settings_file: Path) -> Path:
    """Active local settings file (E2E may override via ANOMALY_STUDIO_E2E_SETTINGS)."""
    override = os.environ.get("ANOMALY_STUDIO_E2E_SETTINGS", "").strip()
    if override:
        return Path(override).expanduser()
    return settings_file


def _auto_detect_paths_uncached_impl(
    addons_input_dir: Path,
    exports_dir: Path,
) -> Dict[str, str]:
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
    default_input = str(( Path(detected_mo2) / "mods" ) if (detected_mo2 and (Path(detected_mo2) / "mods").is_dir()) else addons_input_dir)
    default_output = str(exports_dir)
    return {
        "anomaly_path": detected_anom,
        "mo2_path": detected_mo2,
        "addons_input_path": default_input,
        "mods_output_path": default_output,
    }


def auto_detect_paths_impl(
    addons_input_dir: Path,
    exports_dir: Path,
    cache: Dict[str, Any],
    ttl_sec: float,
    uncached: Callable[[Path, Path], Dict[str, str]],
) -> Dict[str, str]:
    now = time.monotonic()
    cached = cache.get("value")
    if cached is not None and now - cache.get("ts", 0) < ttl_sec:
        return dict(cached)
    result = uncached(addons_input_dir, exports_dir)
    cache["value"] = dict(result)
    cache["ts"] = now
    return result


def ensure_dirs_impl(
    config_dir: Path,
    cache_dir: Path,
    projects_dir: Path,
    exports_dir: Path,
    addons_input_dir: Path,
) -> None:
    for d in (config_dir, cache_dir, projects_dir, exports_dir, addons_input_dir,
              projects_dir / "default" / "gamedata"):
        d.mkdir(parents=True, exist_ok=True)


def _is_db0_archive_name_impl(name: str) -> bool:
    return bool(_DB0_NAME_RE.match(str(name or ""))) and not str(name).startswith(".")


def _find_db0_archives_impl(
    base: Path,
    is_db0_archive_name: Callable[[str], bool],
) -> List[Path]:
    if not base.is_dir():
        return []
    return [
        p for p in base.rglob("*.db*")
        if p.is_file() and is_db0_archive_name(p.name)
    ]


def _normalize_anomaly_root_uncached_impl(
    raw_path: str,
    find_db0_archives: Callable[[Path], List[Path]],
) -> str:
    if not raw_path:
        return ""
    try:
        p = Path(raw_path).expanduser()
        if "\x00" in str(raw_path):
            raise ValueError("NUL byte")
    except (RuntimeError, OSError, ValueError):
        return str(raw_path)  # unknown ~user / NUL: unchanged, never raise
    if p.is_file():
        p = p.parent
    # Walk up ancestors if the user selected db/, db/configs/, db/levels/, bin/, gamedata/, etc.
    for anc in [p] + list(p.parents)[:4]:
        if (anc / "db").is_dir() and find_db0_archives(anc / "db"):
            return str(anc)
    # Check immediate child folders if user selected a parent directory like Downloads/
    if p.is_dir():
        for sub in (p / "Anomaly-1.5.3-Full.2", p / "Anomaly"):
            if sub.is_dir() and (sub / "db").is_dir():
                return str(sub)
        try:
            for child in sorted(p.iterdir()):
                if child.is_dir() and (child / "db").is_dir() and find_db0_archives(child / "db"):
                    return str(child)
        except Exception:
            logger.debug(
                "Could not scan %s for an Anomaly install", p, exc_info=True
            )
    return str(p)


def _normalize_anomaly_root_impl(
    raw_path: str,
    cache: Dict[str, Any],
    ttl_sec: float,
    uncached: Callable[[str], str],
) -> str:
    # Cached (TTL): the uncached version rglobs db/**/*.db* per request.
    if raw_path:
        now = time.monotonic()
        cached = cache.get(raw_path)
        if cached and now - cached[0] < ttl_sec:
            return cached[1]
        result = uncached(raw_path)
        cache[raw_path] = (now, result)
        return result
    return uncached(raw_path)


def resolve_mods_output_path_impl(
    raw: object,
    studio_root: Path | str,
    *,
    default: Path | str | None = None,
) -> Path:
    """Resolve configured mods output dir relative to *studio_root*, not cwd."""
    base = Path(studio_root).resolve()
    fallback = Path(default).resolve() if default is not None else (base / "exports")
    text = str(raw or "").strip()
    if not text:
        return fallback
    p = Path(text).expanduser()
    if not p.is_absolute():
        p = (base / p).resolve()
    else:
        p = p.resolve()
    return p


def validate_paths_impl(
    anomaly_path: str,
    mo2_path: str,
    addons_input_path: str = "",
    mods_output_path: str = "",
    *,
    create_dirs: bool = False,
    addons_input_dir: Path,
    exports_dir: Path,
    normalize_anomaly_root: Callable[[str], str],
    find_db0_archives: Callable[[Path], List[Path]],
) -> Dict[str, Any]:
    """Validate configured paths (read-only unless create_dirs=True).

    Empty values stay unset; an unresolvable path (NUL/unknown ~user)
    is reported invalid instead of raising.
    """
    raw_paths = (str(anomaly_path or "").strip(), str(mo2_path or "").strip(),
                 str(addons_input_path or "").strip(), str(mods_output_path or "").strip())
    if any(p and not path_is_resolvable(p) for p in raw_paths):
        return {"anomaly_path": raw_paths[0], "anomaly_valid": False,
                "anomaly_db_dir": "", "anomaly_db0_count": 0, "db0_count": 0,
                "mo2_path": raw_paths[1], "mo2_valid": False,
                "mo2_mods_dir": "", "mo2_mod_count": 0, "mo2_mods_Count": 0,
                "addons_input_path": raw_paths[2], "addons_input_valid": False,
                "addons_input_count": 0,
                "mods_output_path": raw_paths[3], "mods_output_valid": False}
    anomaly_path = normalize_anomaly_root(raw_paths[0])
    mo2_path, addons_input_path, mods_output_path = raw_paths[1:]
    anom_p = Path(anomaly_path).expanduser() if anomaly_path else None
    mo2_p = Path(mo2_path).expanduser() if mo2_path else None
    in_p = Path(addons_input_path).expanduser() if addons_input_path else addons_input_dir
    out_p = Path(mods_output_path).expanduser() if mods_output_path else exports_dir
    anom_db = anom_p / "db" if anom_p is not None else None
    db0_files = find_db0_archives(anom_db) if anom_db is not None else []
    anom_valid = bool(anom_p is not None and anom_p.is_dir()
                      and anom_db is not None and anom_db.is_dir()
                      and len(db0_files) > 0)

    if mo2_p is None:
        mo2_mods, mo2_valid = None, False
    else:
        mo2_mods = mo2_p / "mods" if (mo2_p / "mods").is_dir() else (mo2_p if mo2_p.is_dir() else None)
        mo2_valid = mo2_p.is_dir() and ((mo2_p / "ModOrganizer.exe").is_file()
                                        or (mo2_p / "mods").is_dir()
                                        or mo2_p.name.lower() == "mods")
    mo2_mod_count = 0
    if mo2_mods and mo2_mods.is_dir():
        mo2_mod_count = sum(1 for x in mo2_mods.iterdir() if x.is_dir() and not x.name.startswith("."))

    if create_dirs:
        for directory, label in ((in_p, "addons input"), (out_p, "mods output")):
            try:
                directory.mkdir(parents=True, exist_ok=True)
            except Exception:
                logger.debug("Could not create %s dir %s", label, directory, exc_info=True)

    input_valid = in_p.is_dir()
    output_valid = out_p.is_dir() and os.access(str(out_p), os.W_OK)

    return {
        "anomaly_path": str(anom_p) if anom_p is not None else "",
        "anomaly_valid": anom_valid,
        "anomaly_db_dir": str(anom_db) if anom_db is not None and anom_db.is_dir() else "",
        "anomaly_db0_count": len(db0_files), "db0_count": len(db0_files),
        "mo2_path": str(mo2_p) if mo2_p is not None else "",
        "mo2_valid": mo2_valid,
        "mo2_mods_dir": str(mo2_mods) if mo2_mods else "",
        "mo2_mod_count": mo2_mod_count, "mo2_mods_Count": mo2_mod_count,
        "addons_input_path": str(in_p), "addons_input_valid": input_valid,
        "addons_input_count": sum(1 for x in in_p.iterdir() if not x.name.startswith(".")) if in_p.is_dir() else 0,
        "mods_output_path": str(out_p), "mods_output_valid": output_valid,
    }
