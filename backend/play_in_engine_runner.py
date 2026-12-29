"""Cross-platform Windows launcher resolution for Play-in-Engine.

Extracted from play_in_engine.py: how an .exe is executed on Windows
(native) or Linux (PortProton CLI/Flatpak, umu-run, wine/wine64, or an
explicit/custom runner).  Pure command construction; no process starts.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path


def _resolve_windows_exe_runner(
    exe_path: Path,
    extra_args: list[str],
    preferred_runner: str = "auto",
    *,
    is_mo2: bool = False,
) -> tuple[str, list[str], bool]:
    """Resolve how to launch a Windows ``.exe`` cross-platform.

    - Windows: native direct execution.
    - Linux (``auto``): PortProton (native CLI or Flatpak) -> ``umu-run`` -> ``wine``/``wine64``.
    - Explicit ``preferred_runner`` (``portproton``, ``umu-run``, ``wine``, or custom command) overrides auto-detection.
    """
    if sys.platform == "win32":
        return "native", [str(exe_path)] + list(extra_args), True

    pref = (preferred_runner or "auto").strip()
    pref_l = pref.lower()
    flatpak_bin = shutil.which("flatpak")
    portproton_cli = shutil.which("portproton")
    portproton_flatpak = bool(
        flatpak_bin and (Path.home() / ".var" / "app" / "ru.linux_gaming.PortProton").is_dir()
    )
    umu_bin = shutil.which("umu-run")
    wine_bin = shutil.which("wine") or shutil.which("wine64")

    if pref_l not in ("", "auto"):
        if pref_l == "portproton":
            if portproton_cli:
                cmd = [portproton_cli, str(exe_path)] + ([] if is_mo2 else list(extra_args))
                return "portproton", cmd, True
            if portproton_flatpak:
                cmd = ["flatpak", "run", "ru.linux_gaming.PortProton", str(exe_path)] + ([] if is_mo2 else list(extra_args))
                return "flatpak", cmd, True
            return "portproton", ["portproton", str(exe_path)], False
        if pref_l in ("umu", "umu-run"):
            if umu_bin:
                return "umu-run", [umu_bin, str(exe_path)] + list(extra_args), True
            return "umu-run", ["umu-run", str(exe_path)] + list(extra_args), False
        if pref_l in ("wine", "wine64"):
            if wine_bin:
                return wine_bin, [wine_bin, str(exe_path)] + list(extra_args), True
            return "wine", ["wine", str(exe_path)] + list(extra_args), False
        custom_bin = shutil.which(pref)
        if custom_bin:
            return custom_bin, [custom_bin, str(exe_path)] + list(extra_args), True
        return pref, [pref, str(exe_path)] + list(extra_args), False

    if portproton_cli:
        cmd = [portproton_cli, str(exe_path)] + ([] if is_mo2 else list(extra_args))
        return "portproton", cmd, True
    if portproton_flatpak:
        cmd = ["flatpak", "run", "ru.linux_gaming.PortProton", str(exe_path)] + ([] if is_mo2 else list(extra_args))
        return "flatpak", cmd, True
    if umu_bin:
        return "umu-run", [umu_bin, str(exe_path)] + list(extra_args), True
    if wine_bin:
        return wine_bin, [wine_bin, str(exe_path)] + list(extra_args), True
    return "wine", ["wine", str(exe_path)] + list(extra_args), False