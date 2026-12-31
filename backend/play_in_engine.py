"""Play-in-engine: teleport script generation and Anomaly/MO2 launch.

Thin facade over the focused play_in_engine_* modules.  ``server.py`` /
``server_handler.py`` re-export ``handle_play_in_engine``; the facade owns
the patchable globals (ROOT, UNPACKED_DIR, ZONA_FORBIDDEN, sys, shutil,
Path, subprocess) so existing tests and the CLI keep working, while the
flag parsing, MO2 profile discovery, payload builders, file sync and launch
plan live in their own modules.
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ai_graph import find_nearest_ai_node  # noqa: E402
from path_security import is_system_path, path_is_resolvable, sanitize_component  # noqa: E402
from studio_context import ROOT, UNPACKED_DIR  # noqa: E402
import settings_service  # noqa: E402

import play_in_engine_content as _content  # noqa: E402
import play_in_engine_flags as _flags  # noqa: E402
import play_in_engine_launch as _launch  # noqa: E402
import play_in_engine_paths as _paths  # noqa: E402
import play_in_engine_runner as _runner  # noqa: E402
import play_in_engine_sync as _sync  # noqa: E402

logger = logging.getLogger(__name__)

# Forbidden game tree: configurable so the guard is portable; defaults to a
# directory named "Zona" in the user's home. Never read, stage or launch it.
ZONA_FORBIDDEN = Path(
    os.environ.get("STUDIO_FORBIDDEN_GAME_ROOT", str(Path.home() / "Zona")))

# Re-exports for CLI/tests that import the helpers from the facade.
_parse_launch_flag = _flags._parse_launch_flag
_resolve_mo2_dir = _paths._resolve_mo2_dir
_resolve_windows_exe_runner = _runner._resolve_windows_exe_runner


def _forbidden_path_rejection(path: Path | None, label: str) -> dict | None:
    """Refuse Studio repo writes and the protected Zona game tree."""
    if path is None:
        return None
    try:
        resolved = path.expanduser().resolve()
    except OSError:
        resolved = path.expanduser()
    try:
        studio_root = ROOT.resolve()
    except OSError:
        studio_root = ROOT
    try:
        zona_root = ZONA_FORBIDDEN.resolve()
    except OSError:
        zona_root = ZONA_FORBIDDEN
    candidates = [resolved]
    p = path.expanduser()
    if p.is_symlink():
        try:
            candidates.append(Path(os.readlink(p)).expanduser().resolve())
        except OSError:
            pass
    for candidate in candidates:
        try:
            if candidate == studio_root or studio_root in candidate.parents:
                return {
                    "ok": False,
                    "code": "FORBIDDEN_PATH",
                    "error": f"Refusing {label}: path is inside the Studio repository",
                }
            if candidate == zona_root or zona_root in candidate.parents:
                return {
                    "ok": False,
                    "code": "FORBIDDEN_PATH",
                    "error": f"Refusing {label}: path is under forbidden Zona install ({zona_root})",
                }
        except (TypeError, ValueError):
            continue
    return None


def handle_play_in_engine(body: dict) -> dict:
    """Generate auto-teleport/debug startup script and optionally launch S.T.A.L.K.E.R. Anomaly directly or via Mod Organizer 2 (MO2 USVFS).

    The configured ``anomaly_path`` / ``mo2_path`` from settings are the
    authoritative installation roots.  Teleport files are always written
    to a Studio cache first and only then mirrored into the configured
    MO2 live mod or configured direct-install ``gamedata`` -- never into
    the Studio source tree.
    """
    if not isinstance(body, dict):
        body = {}
    raw_level = str(body.get("level") or "l01_escape")
    addon = str(body.get("addon") or "anomaly153")
    if ":" in raw_level:
        addon_prefix, clean_level = raw_level.split(":", 1)
        if addon in ("", "all", "anomaly153"):
            addon = addon_prefix
    else:
        clean_level = raw_level
    # Level/addon end up in LTX, Lua, engine args and paths: bare names only.
    clean_level = sanitize_component(clean_level, fallback="l01_escape")
    addon = sanitize_component(addon, fallback="anomaly153")

    pos = body.get("position") if isinstance(body.get("position"), (list, tuple)) else []
    px, py, pz = (_flags._coerce_float(pos[i]) if len(pos) > i else 0.0 for i in range(3))
    direction = body.get("direction") if isinstance(body.get("direction"), (list, tuple)) else []
    dx = _flags._coerce_float(direction[0]) if len(direction) > 0 else 0.0
    dy = _flags._coerce_float(direction[1]) if len(direction) > 1 else 0.0
    dz = _flags._coerce_float(direction[2], 1.0) if len(direction) > 2 else 1.0

    launch_mode = str(body.get("launch_mode") or "mo2").strip().lower()
    if launch_mode not in ("mo2", "direct"):
        launch_mode = "mo2"

    # Strict boolean parsing: bool("false") is True and would launch the
    # game / deploy the hook when the caller asked for a preview only.
    launch, launch_flag_error = _parse_launch_flag(body.get("launch", False))
    if launch_flag_error is not None:
        return {
            "ok": False,
            "code": "INVALID_LAUNCH_FLAG",
            "error": ("launch must be a boolean or one of "
                      "true/false/1/0/yes/no/on/off, got "
                      f"{body.get('launch')!r}"),
            "launched": False,
        }

    st = settings_service.load_settings()
    anomaly_raw = str(st.get("anomaly_path") or "").strip()
    if anomaly_raw and not path_is_resolvable(anomaly_raw):
        return {"ok": False, "code": "INVALID_PATH",
                "error": f"Invalid anomaly_path (unresolvable/NUL): {anomaly_raw}"}
    anomaly_dir = None
    if anomaly_raw:
        anomaly_dir = Path(anomaly_raw).expanduser()
        if anomaly_dir.is_file():
            anomaly_dir = anomaly_dir.parent
    if anomaly_dir is not None:
        blocked = _forbidden_path_rejection(anomaly_dir, "anomaly_path")
        if blocked:
            return blocked

    # Resolve MO2: configured settings first, an explicit body override only
    # when unconfigured (system/path-checked), then safe auto-discovery.
    configured_mo2 = str(st.get("mo2_path") or "").strip()
    custom_mo2 = str(body.get("mo2_path") or "").strip()
    if custom_mo2 and not path_is_resolvable(custom_mo2):
        return {"ok": False, "code": "INVALID_PATH",
                "error": f"Invalid mo2_path (unresolvable/NUL): {custom_mo2}"}
    if custom_mo2 and is_system_path(custom_mo2):
        return {"ok": False, "code": "WRITE_TARGET_REJECTED",
                "error": f"Refusing MO2 path inside a system directory: {custom_mo2}"}
    if configured_mo2:
        mo2_dir = _resolve_mo2_dir(configured_mo2)
        if custom_mo2:
            custom_dir = _resolve_mo2_dir(custom_mo2)
            try:
                same = custom_dir.resolve() == mo2_dir.resolve()
            except OSError:
                same = False
            if not same:
                return {
                    "ok": False, "code": "MO2_PATH_MISMATCH",
                    "error": (
                        f"Requested mo2_path '{custom_mo2}' differs from the "
                        f"configured MO2 path '{configured_mo2}'. Update "
                        "Settings to use another MO2 installation."),
                }
    elif custom_mo2:
        mo2_dir = _resolve_mo2_dir(custom_mo2)
    else:
        candidates = [
            ROOT.parent / "Mod.Organizer-2.5.2",
            ROOT / "MO2",
            ROOT.parent / "MO2",
        ]
        mo2_dir = next(
            (d for d in candidates if (d / "ModOrganizer.exe").is_file()),
            candidates[0])
    blocked_mo2 = _forbidden_path_rejection(mo2_dir, "mo2_path")
    if blocked_mo2:
        return blocked_mo2

    mo2_exe = mo2_dir / "ModOrganizer.exe"
    mo2_available = mo2_exe.is_file()

    # Discover MO2 profiles; an unreadable ini/profiles dir must not 500 (mo2_sync_error).
    selected_profile = str(body.get("mo2_profile") or "").strip()
    mo2_profiles, selected_profile, profile_problem = _paths.resolve_mo2_profile(
        mo2_dir, selected_profile, launch_mode)

    mo2_exec_title = str(body.get("mo2_executable") or "Anomaly (DX11-AVX)").strip()

    ai_info = find_nearest_ai_node(clean_level, px, py, pz, addon_id=addon if addon != "all" else None)
    lvid = ai_info.get("level_vertex_id", 0) if isinstance(ai_info, dict) else 0

    ltx_content = _content.build_ltx_content(
        clean_level, addon, px, py, pz, dx, dy, dz, lvid)
    lua_content = _content.build_lua_content(clean_level, px, py, pz)
    meta_content = _content.build_mo2_meta_content()

    # Always stage in the Studio cache (never ROOT/gamedata).
    studio_cache = UNPACKED_DIR.parent / "play_in_engine"
    cache_ltx, cache_lua = _sync.stage_scripts(
        studio_cache, ltx_content, lua_content)

    mo2_live_mod_name = _content.LIVE_MOD_NAME
    mo2_live_mod_dir = mo2_dir / "mods" / mo2_live_mod_name
    mo2_synced = False
    mo2_sync_error = None
    gamedata_synced = False
    gamedata_sync_error = None
    active_ltx = cache_ltx
    active_lua = cache_lua

    if launch_mode == "mo2" and mo2_available and profile_problem is None:
        mo2_synced, mo2_sync_error, active_ltx, active_lua = _sync.sync_mo2_live_mod(
            mo2_dir, selected_profile, ltx_content, lua_content, meta_content,
            cache_ltx, cache_lua)

    if launch_mode == "mo2" and mo2_available and profile_problem is not None:
        # The ini exists but is unreadable: the selected profile is unknown.
        # Do not guess "Default" and enable the live mod there.
        mo2_sync_error = profile_problem

    if launch_mode == "direct" and anomaly_dir is not None:
        gamedata_synced, gamedata_sync_error, active_ltx, active_lua = _sync.sync_direct_gamedata(
            anomaly_dir, ltx_content, lua_content, cache_ltx, cache_lua)

    bin_candidates, chosen_bin, native_xr = _launch.select_binary(
        anomaly_dir, shutil.which)
    preferred_runner = str(
        body.get("linux_runner")
        or os.environ.get("ANOMALY_LINUX_RUNNER")
        or "auto"
    ).strip()

    plan = _launch.build_launch_plan(
        launch_mode=launch_mode,
        mo2_available=mo2_available,
        mo2_dir=mo2_dir,
        mo2_exe=mo2_exe,
        anomaly_dir=anomaly_dir,
        selected_profile=selected_profile,
        mo2_exec_title=mo2_exec_title,
        chosen_bin=chosen_bin,
        native_xr=native_xr,
        px=px,
        py=py,
        pz=pz,
        lvid=lvid,
        live_mod_name=mo2_live_mod_name,
        preferred_runner=preferred_runner,
        resolve_runner=_resolve_windows_exe_runner,
        platform=sys.platform,
        which=shutil.which,
        studio_root=ROOT,
    )
    runner = plan["runner"]
    runner_available = plan["runner_available"]
    cmd_list = plan["cmd_list"]
    cli_command = plan["command"]
    work_cwd = plan["work_cwd"]
    target_exists = plan["target_exists"]
    chosen_bin = plan["chosen_bin"]

    launched = False
    pid = None
    launch_error = None
    if launch:
        if launch_mode == "mo2" and not mo2_available:
            launch_error = (
                "Not launched: MO2 is not available "
                f"(ModOrganizer.exe not found under {mo2_dir}). Refusing to "
                "launch directly: a direct launch does not load the MO2 live "
                "mod, so the teleport hook would not run. Use "
                "launch_mode='direct' to run Anomaly without MO2.")
        elif launch_mode == "mo2" and mo2_available and mo2_sync_error:
            # Launching now would run a stale/missing teleport hook
            # while looking like a fresh Play-in-Engine start.
            launch_error = (
                f"Not launched: MO2 live-mod sync failed "
                f"({mo2_sync_error}); launching would use a stale "
                "teleport hook. Fix the MO2 folder/profile and retry.")
        elif launch_mode == "direct" and anomaly_dir is None:
            launch_error = (
                "Not launched: anomaly_path is not configured in Settings; "
                "fix the game installation path and retry.")
        elif launch_mode == "direct" and gamedata_sync_error:
            launch_error = (
                f"Not launched: direct gamedata sync failed "
                f"({gamedata_sync_error}); launching would use a stale "
                "teleport hook.")
        elif launch_mode == "direct" and gamedata_synced is False and anomaly_dir is not None:
            launch_error = (
                "Not launched: direct gamedata teleport hook was not synchronized.")
        if launch_error is None:
            try:
                if runner_available and target_exists and cmd_list:
                    env_launch = os.environ.copy()
                    proc = subprocess.Popen(
                        cmd_list,
                        cwd=work_cwd,
                        env=env_launch,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        start_new_session=True,
                    )
                    launched = True
                    pid = proc.pid
                else:
                    launch_error = (
                        "Configured Anomaly binary or Wine not found"
                        + (f" under {anomaly_dir}" if anomaly_dir else "")
                        + "; command & teleport script generated.")
            except Exception as e:
                launch_error = str(e)

    result = {
        "ok": True,
        "level": clean_level,
        "addon": addon,
        "launch_mode": launch_mode,
        "anomaly_path": str(anomaly_dir) if anomaly_dir is not None else "",
        "mo2_available": mo2_available,
        "mo2_dir": str(mo2_dir),
        "mo2_exe": str(mo2_exe),
        "mo2_profiles": mo2_profiles,
        "mo2_profile": selected_profile,
        "mo2_executable": mo2_exec_title,
        "mo2_live_mod": str(mo2_live_mod_dir),
        "mo2_synced": mo2_synced,
        "mo2_sync_error": mo2_sync_error,
        "gamedata_synced": gamedata_synced,
        "gamedata_sync_error": gamedata_sync_error,
        "position": [round(px, 3), round(py, 3), round(pz, 3)],
        "direction": [round(dx, 3), round(dy, 3), round(dz, 3)],
        "level_vertex_id": lvid,
        "script_path": _content.REL_SCRIPT_PATH,
        "gamedata_script_path": str(active_ltx),
        "lua_script_path": str(active_lua),
        "cache_script_path": str(cache_ltx),
        "cache_lua_path": str(cache_lua),
        "script_content": ltx_content,
        "binary_path": (
            "" if launch_mode == "mo2" and not mo2_available
            else str(mo2_exe if (launch_mode == "mo2" and mo2_available)
                     else (chosen_bin or ""))
        ),
        "runner": runner,
        "command": cli_command,
        "launched": launched,
        "pid": pid,
        "launch_error": launch_error,
    }

    if launch_mode == "mo2" and not mo2_available:
        # Never present a direct-launch plan as an MO2 launch: the live
        # teleport hook is only applied through MO2.
        reason = (
            f"MO2 is not available: ModOrganizer.exe not found under "
            f"{mo2_dir}. Refusing to fall back to a direct launch because "
            "it would skip the MO2 live teleport hook; use "
            "launch_mode='direct' to run Anomaly without MO2.")
        result.update({
            "ok": False,
            "code": "MO2_NOT_AVAILABLE",
            "error": reason,
            "launch_error": reason,
            "launched": False,
            "pid": None,
            "command": "",
            "binary_path": "",
            "runner": None,
            "runner_available": False,
            "mo2_synced": False,
            "mo2_sync_error": mo2_sync_error or reason,
        })
    if launch_mode == "mo2" and mo2_available and profile_problem is not None:
        # MO2 is installed but the active profile cannot be determined
        # (missing/unreadable ini or unverifiable profiles directory).
        # Never advertise a plan for a profile we did not use.
        launch_note = (
            "Not launched: MO2 live-mod profile could not be determined "
            f"({profile_problem}); launching would use a stale teleport "
            "hook. Fix the MO2 profile configuration and retry."
            if launch else profile_problem
        )
        result.update({
            "ok": False,
            "code": "MO2_PROFILE_UNKNOWN",
            "error": profile_problem,
            "launch_error": launch_note,
            "launched": False,
            "pid": None,
            "command": "",
            "binary_path": "",
            "runner": None,
            "runner_available": False,
            "mo2_synced": False,
            "mo2_sync_error": profile_problem,
        })
    return result
