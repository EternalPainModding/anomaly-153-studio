#!/usr/bin/env python3
"""Native folder picker and cross-platform directory browsing.

Focused implementation module for the M3d split of
``backend/settings_service.py``.  The facade passes the current
directory-listing/fallback helpers at call time so patching the facade
globals still reaches this code.
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Dict

logger = logging.getLogger("settings_service")


def browse_directory_dialog_impl(
    title: str = "Select Directory",
    initial_dir: str = "",
    *,
    list_dirs: Callable[..., Dict[str, Any]] | None = None,
    fallback: Callable[..., Dict[str, Any]] | None = None,
) -> Dict[str, Any]:
    """Opens a native OS folder selection dialog on Windows (WinForms FolderBrowserDialog) and Linux (zenity/kdialog/tkinter)."""
    if list_dirs is None:
        list_dirs = list_filesystem_dirs_impl
    if fallback is None:
        fallback = _browse_dir_list_dirs_fallback_impl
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
        return fallback(title, initial_dir, str(e))


def _browse_dir_list_dirs_fallback_impl(
    title: str,
    initial_dir: str,
    reason: str = "",
    *,
    list_dirs: Callable[..., Dict[str, Any]] | None = None,
) -> Dict[str, Any]:
    """Structured fallback when no native OS folder dialog is available."""
    if list_dirs is None:
        list_dirs = list_filesystem_dirs_impl
    listing = list_dirs(initial_dir)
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


def list_filesystem_dirs_impl(current_path: str = "") -> Dict[str, Any]:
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
    roots: list[str] = []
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

    subdirs: list[dict[str, Any]] = []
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