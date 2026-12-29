"""Launch-plan construction for Play-in-Engine.

Extracted from play_in_engine.py: binary selection, runner resolution
delegation and the human-readable command/cwd plan.  Process execution
stays in the facade so its stale-hook guards stay explicit.
"""
from __future__ import annotations

from pathlib import Path


def select_binary(anomaly_dir: Path | None, which):
    """Return ``(bin_candidates, chosen_bin, native_xr)`` for *anomaly_dir*."""
    if anomaly_dir is None:
        return [], None, None
    candidates = [
        anomaly_dir / "bin" / "AnomalyDX11AVX.exe",
        anomaly_dir / "bin" / "AnomalyDX11.exe",
        anomaly_dir / "bin" / "VerifiedDX11.exe",
        anomaly_dir / "bin" / "AnomalyDX10AVX.exe",
        anomaly_dir / "bin" / "AnomalyDX9AVX.exe",
        anomaly_dir / "bin" / "AnomalyDX9.exe",
        anomaly_dir / "bin" / "xr_3da",
    ]
    chosen = next((b for b in candidates if b.is_file()),
                  candidates[0] if candidates else None)
    native_xr = which("xr_3da")
    return candidates, chosen, native_xr


def build_launch_plan(
    *,
    launch_mode: str,
    mo2_available: bool,
    mo2_dir: Path,
    mo2_exe: Path,
    anomaly_dir: Path | None,
    selected_profile: str,
    mo2_exec_title: str,
    chosen_bin: Path | None,
    native_xr: str | None,
    px: float,
    py: float,
    pz: float,
    lvid: int,
    live_mod_name: str,
    preferred_runner: str,
    resolve_runner,
    platform: str,
    which,
    studio_root: Path,
) -> dict:
    """Build the runner/command/cwd plan for the selected launch mode."""
    start_args = ["-dbg", "-start", "server(all/single/alife/new)", "client(localhost)"]

    runner = None
    runner_available = False
    cmd_list = []
    cli_command = ""
    work_cwd = str(studio_root)
    target_exists = False

    if launch_mode == "mo2" and mo2_available:
        mo2_args = ["-p", selected_profile, f"moshortcut://:{mo2_exec_title}"]
        runner, cmd_list, runner_available = resolve_runner(
            mo2_exe, mo2_args, preferred_runner=preferred_runner, is_mo2=True
        )
        if runner == "flatpak":
            cli_command = (
                f'flatpak run ru.linux_gaming.PortProton "{mo2_exe}" '
                f'# MO2 Live-Mod: +{live_mod_name} -> [{px:.2f}, {py:.2f}, {pz:.2f}] (LVID {lvid})'
            )
        elif runner == "native":
            cli_command = (
                f'cd "{mo2_dir}" && "{mo2_exe}" -p "{selected_profile}" '
                f'"moshortcut://:{mo2_exec_title}" '
                f'# MO2 Live-Mod: +{live_mod_name} -> [{px:.2f}, {py:.2f}, {pz:.2f}] (LVID {lvid})'
            )
        else:
            cli_command = (
                f'cd "{mo2_dir}" && {runner} "{mo2_exe}" -p "{selected_profile}" '
                f'"moshortcut://:{mo2_exec_title}" '
                f'# MO2 Live-Mod: +{live_mod_name} -> [{px:.2f}, {py:.2f}, {pz:.2f}] (LVID {lvid})'
            )
        work_cwd = str(mo2_dir)
        target_exists = mo2_exe.is_file()
    elif launch_mode == "direct":
        if (chosen_bin is not None and chosen_bin.name == "xr_3da"
                or (native_xr and not (chosen_bin and chosen_bin.is_file()))):
            exe_str = str(chosen_bin if (chosen_bin and chosen_bin.is_file()) else (native_xr or ""))
            cmd_list = [exe_str] + start_args if exe_str else []
            runner = "native"
            runner_available = bool(exe_str)
        elif chosen_bin is not None:
            runner, cmd_list, runner_available = resolve_runner(
                chosen_bin, start_args, preferred_runner=preferred_runner, is_mo2=False
            )
        else:
            runner = ("native" if platform == "win32"
                      else (which("wine") or which("wine64") or "wine"))
            runner_available = False
        if chosen_bin is not None:
            if runner == "flatpak":
                cli_prefix = f'flatpak run ru.linux_gaming.PortProton "{chosen_bin}"'
            elif runner == "native":
                cli_prefix = f'"{chosen_bin}"'
            else:
                cli_prefix = f'{runner} "{chosen_bin}"'
            cli_command = (
                f'cd "{anomaly_dir}" && {cli_prefix} '
                f'-dbg -start "server(all/single/alife/new)" "client(localhost)" '
                f'# Teleport -> [{px:.2f}, {py:.2f}, {pz:.2f}] (LVID {lvid})'
            )
            work_cwd = str(anomaly_dir)
            target_exists = chosen_bin.is_file()
    else:
        # launch_mode == "mo2" but MO2 is not installed: never build a
        # direct-launch plan (it would skip the live teleport hook).
        runner = None
        runner_available = False
        cmd_list = []
        cli_command = ""
        work_cwd = str(studio_root)
        target_exists = False

    return {
        "runner": runner,
        "runner_available": runner_available,
        "cmd_list": cmd_list,
        "command": cli_command,
        "work_cwd": work_cwd,
        "target_exists": target_exists,
        "chosen_bin": chosen_bin,
    }