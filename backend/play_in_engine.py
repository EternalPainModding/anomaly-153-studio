"""Play-in-engine: teleport script generation and Anomaly/MO2 launch.

Extracted verbatim from server.py (Phase 1 backend split); server.py
re-exports ``handle_play_in_engine``.
"""
from __future__ import annotations

import logging
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ai_graph import find_nearest_ai_node  # noqa: E402
from atomic_io import atomic_write_text  # noqa: E402
from path_security import is_system_path, safe_join, sanitize_component  # noqa: E402
from studio_context import ROOT, UNPACKED_DIR  # noqa: E402
import settings_service  # noqa: E402

logger = logging.getLogger(__name__)

ZONA_FORBIDDEN = Path("/media/SanDisk/Zona")

_TRUTHY_LAUNCH_STRINGS = frozenset(
    {"true", "1", "yes", "y", "on"})
_FALSY_LAUNCH_STRINGS = frozenset(
    {"false", "0", "no", "n", "off"})


def _parse_launch_flag(value):
    """Strictly coerce the request's ``launch`` value.

    bool() is intentionally not used: JSON strings such as "false" are
    truthy and would silently launch the game (and deploy the teleport
    hook) when the caller asked not to.  Returns (parsed, None) or
    (None, "INVALID_LAUNCH_FLAG") for anything ambiguous.
    """
    if isinstance(value, bool):
        return value, None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if value in (0, 1) and math.isfinite(float(value)):
            return bool(value), None
        return None, "INVALID_LAUNCH_FLAG"
    if isinstance(value, str):
        token = value.strip().lower()
        if token in _TRUTHY_LAUNCH_STRINGS:
            return True, None
        if token in _FALSY_LAUNCH_STRINGS:
            return False, None
    return None, "INVALID_LAUNCH_FLAG"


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

def _resolve_mo2_dir(raw: str) -> Path:
    p = Path(raw).expanduser()
    if p.is_file():
        p = p.parent
    return p


def handle_play_in_engine(body: dict) -> dict:
    """Generate auto-teleport/debug startup script and optionally launch S.T.A.L.K.E.R. Anomaly directly or via Mod Organizer 2 (MO2 USVFS).

    The configured ``anomaly_path`` / ``mo2_path`` from settings are the
    authoritative installation roots.  Teleport files are always written
    to a Studio cache first and only then mirrored into the configured
    MO2 live mod or configured direct-install ``gamedata`` -- never into
    the Studio source tree."""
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

    def _f(v, default=0.0):
        try:
            out = float(v)
        except (TypeError, ValueError):
            return default
        return out if out == out and abs(out) != float("inf") else default

    pos = body.get("position") if isinstance(body.get("position"), (list, tuple)) else []
    px, py, pz = (_f(pos[i]) if len(pos) > i else 0.0 for i in range(3))
    direction = body.get("direction") if isinstance(body.get("direction"), (list, tuple)) else []
    dx = _f(direction[0]) if len(direction) > 0 else 0.0
    dy = _f(direction[1]) if len(direction) > 1 else 0.0
    dz = _f(direction[2], 1.0) if len(direction) > 2 else 1.0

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
    anomaly_dir = None
    if anomaly_raw:
        anomaly_dir = Path(anomaly_raw).expanduser()
        if anomaly_dir.is_file():
            anomaly_dir = anomaly_dir.parent
    if anomaly_dir is not None:
        blocked = _forbidden_path_rejection(anomaly_dir, "anomaly_path")
        if blocked:
            return blocked

    # Resolve MO2 installation: configured settings first, an explicit
    # body override only when no MO2 path is configured (and always
    # checked against system directories/path shape), then safe
    # auto-discovery of common sibling locations.
    configured_mo2 = str(st.get("mo2_path") or "").strip()
    custom_mo2 = str(body.get("mo2_path") or "").strip()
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

    # Discover available MO2 profiles.  An unreadable ini/profiles
    # directory must not escape as an unhandled PermissionError (HTTP 500):
    # it is reported through mo2_sync_error and blocks the launch.  An
    # explicit body profile does not need the ini, but the modlist check
    # below still gates it.
    mo2_profiles = ["Default"]
    selected_profile = str(body.get("mo2_profile") or "").strip()
    explicit_profile = bool(selected_profile)
    profile_read_error = None
    profiles_root = mo2_dir / "profiles"
    try:
        if profiles_root.is_dir():
            found_profs = sorted(
                p.name for p in profiles_root.iterdir() if p.is_dir())
            if found_profs:
                mo2_profiles = found_profs
    except OSError as exc:
        profile_read_error = (
            f"cannot list MO2 profiles directory {profiles_root}: {exc}")

    ini_path = mo2_dir / "ModOrganizer.ini"
    ini_read_error = None
    ini_missing = False
    if not explicit_profile:
        try:
            if ini_path.is_file():
                m_prof = re.search(
                    r"selected_profile=@ByteArray\(([^)]+)\)",
                    ini_path.read_text(encoding="utf-8", errors="ignore"))
                if m_prof:
                    selected_profile = m_prof.group(1).strip()
            else:
                ini_missing = True
        except OSError as exc:
            ini_read_error = (
                f"cannot read ModOrganizer.ini {ini_path}: {exc}")
        if not selected_profile:
            selected_profile = mo2_profiles[0]
        elif profile_read_error is None and selected_profile not in mo2_profiles:
            selected_profile = mo2_profiles[0]

    # Without a readable ini we cannot know which profile MO2 would use.
    # Refuse to prepare a live mod in a guessed profile instead of silently
    # enabling it in "Default" or in an arbitrary alphabetically-first
    # profile.  An explicit body profile does not need the ini.  When the
    # ini is unreadable that error is reported; otherwise an unverifiable
    # profiles listing is used, and a missing ini is reported last.
    profile_problem = None
    if launch_mode == "mo2" and not explicit_profile:
        if ini_read_error:
            profile_problem = ini_read_error
        elif profile_read_error:
            profile_problem = profile_read_error
        elif ini_missing:
            profile_problem = (
                f"ModOrganizer.ini not found: {ini_path}; refusing to guess "
                "the MO2 profile (pass mo2_profile explicitly)")
        if profile_problem:
            selected_profile = ""

    mo2_exec_title = str(body.get("mo2_executable") or "Anomaly (DX11-AVX)").strip()

    ai_info = find_nearest_ai_node(clean_level, px, py, pz, addon_id=addon if addon != "all" else None)
    lvid = ai_info.get("level_vertex_id", 0) if isinstance(ai_info, dict) else 0

    ltx_content = "\n".join([
        "; Auto-generated by Anomaly 1.5.3 Studio — Play in Engine (PIE)",
        "[studio_play_here]",
        f"level = {clean_level}",
        f"addon = {addon}",
        f"position = {px:.3f}, {py:.3f}, {pz:.3f}",
        f"direction = {dx:.3f}, {dy:.3f}, {dz:.3f}",
        f"level_vertex_id = {lvid}",
        f"startup_args = -dbg -start server(all/single/alife/new) client(localhost)",
        "",
        "[logic]",
        "active = sr_idle@teleport",
        "",
        "[sr_idle@teleport]",
        f"on_info = {{=actor_on_level({clean_level})}} %=teleport_actor({px:.3f}:{py:.3f}:{pz:.3f})% nil",
        "",
    ])

    rel_script_path = "configs/scripts/studio_play_here.ltx"
    lua_content = "\n".join([
        "-- Auto-generated by Anomaly 1.5.3 Studio (Play Here Teleport Hook)",
        f'local TARGET_LEVEL = "{clean_level}"',
        f"local TARGET_POS = vector():set({px:.3f}, {py:.3f}, {pz:.3f})",
        "local teleported = false",
        "local function actor_on_first_update()",
        "    if teleported or not db or not db.actor then return end",
        "    if level and level.name() == TARGET_LEVEL then",
        "        teleported = true",
        "        db.actor:set_actor_position(TARGET_POS)",
        "    end",
        "end",
        "function on_game_start()",
        "    if RegisterScriptCallback then",
        '        RegisterScriptCallback("actor_on_first_update", actor_on_first_update)',
        "    end",
        "end",
        "",
    ])

    # Always stage in the Studio cache (never ROOT/gamedata).
    studio_cache = UNPACKED_DIR.parent / "play_in_engine"
    cache_ltx = studio_cache / "configs" / "scripts" / "studio_play_here.ltx"
    cache_lua = studio_cache / "scripts" / "studio_play_here.script"
    atomic_write_text(cache_ltx, ltx_content, encoding="utf-8")
    atomic_write_text(cache_lua, lua_content, encoding="utf-8")

    mo2_live_mod_name = "ZZZ_Anomaly_Studio_Live_PIE"
    mo2_live_mod_dir = mo2_dir / "mods" / mo2_live_mod_name
    mo2_synced = False
    mo2_sync_error = None
    gamedata_synced = False
    gamedata_sync_error = None
    active_ltx = cache_ltx
    active_lua = cache_lua

    if launch_mode == "mo2" and mo2_available and profile_problem is None:
        try:
            mo2_ltx = safe_join(
                mo2_live_mod_dir, "gamedata", "configs", "scripts",
                "studio_play_here.ltx")
            mo2_lua = safe_join(
                mo2_live_mod_dir, "gamedata", "scripts",
                "studio_play_here.script")
            mo2_meta = safe_join(mo2_live_mod_dir, "meta.ini")
            atomic_write_text(mo2_ltx, ltx_content, encoding="utf-8")
            atomic_write_text(mo2_lua, lua_content, encoding="utf-8")
            atomic_write_text(
                mo2_meta,
                "\n".join([
                    "[General]",
                    "gameName=STALKER Anomaly",
                    "modid=0",
                    "version=1.5.3.0",
                    "newestVersion=1.5.3.0",
                    'category="-1,"',
                    "installationFile=",
                    "notes=Auto-generated Live Play-in-Engine Teleport Hook from Anomaly 1.5.3 Studio",
                    "",
                ]),
                encoding="utf-8",
            )
            modlist_file = safe_join(mo2_dir, "profiles",
                                     sanitize_component(selected_profile, fallback="Default"),
                                     "modlist.txt")
            if not modlist_file.is_file():
                mo2_sync_error = (
                    f"modlist.txt not found for profile "
                    f"'{selected_profile}' -- the live mod files were "
                    "written but the mod is not enabled in MO2")
            else:
                lines = modlist_file.read_text(encoding="utf-8", errors="ignore").splitlines()
                entry = f"+{mo2_live_mod_name}"
                found_idx = next(
                    (idx for idx, ln in enumerate(lines)
                     if ln.strip().lstrip("+-") == mo2_live_mod_name),
                    None)
                if found_idx is None:
                    insert_idx = 0
                    while insert_idx < len(lines) and lines[insert_idx].startswith("#"):
                        insert_idx += 1
                    lines.insert(insert_idx, entry)
                elif not lines[found_idx].lstrip().startswith("+"):
                    lines[found_idx] = entry
                else:
                    entry = None
                if entry is not None:
                    atomic_write_text(
                        modlist_file,
                        "\r\n".join(lines) + "\r\n",
                        encoding="utf-8", backup=True)
                mo2_synced = True
                active_ltx, active_lua = mo2_ltx, mo2_lua
        except Exception as exc:
            mo2_sync_error = f"{type(exc).__name__}: {exc}"
            logger.warning("MO2 live-mod sync failed for %s",
                           mo2_live_mod_dir, exc_info=True)

    if launch_mode == "mo2" and mo2_available and profile_problem is not None:
        # The ini exists but is unreadable: the selected profile is unknown.
        # Do not guess "Default" and enable the live mod there.
        mo2_sync_error = profile_problem

    if launch_mode == "direct" and anomaly_dir is not None:
        try:
            gd_target = safe_join(anomaly_dir, "gamedata")
            if anomaly_dir.is_dir():
                direct_ltx = safe_join(
                    gd_target, "configs", "scripts", "studio_play_here.ltx")
                direct_lua = safe_join(
                    gd_target, "scripts", "studio_play_here.script")
                atomic_write_text(direct_ltx, ltx_content, encoding="utf-8")
                atomic_write_text(direct_lua, lua_content, encoding="utf-8")
                gamedata_synced = True
                active_ltx, active_lua = direct_ltx, direct_lua
            else:
                gamedata_sync_error = (
                    f"Configured anomaly_path does not exist: {anomaly_dir}")
        except Exception as exc:
            gamedata_sync_error = f"{type(exc).__name__}: {exc}"
            logger.warning("Direct-launch gamedata sync failed under %s",
                           anomaly_dir, exc_info=True)

    bin_candidates = []
    if anomaly_dir is not None:
        bin_candidates = [
            anomaly_dir / "bin" / "AnomalyDX11AVX.exe",
            anomaly_dir / "bin" / "AnomalyDX11.exe",
            anomaly_dir / "bin" / "VerifiedDX11.exe",
            anomaly_dir / "bin" / "AnomalyDX10AVX.exe",
            anomaly_dir / "bin" / "AnomalyDX9AVX.exe",
            anomaly_dir / "bin" / "AnomalyDX9.exe",
            anomaly_dir / "bin" / "xr_3da",
        ]
    chosen_bin = next((b for b in bin_candidates if b.is_file()),
                      bin_candidates[0] if bin_candidates else None)
    native_xr = shutil.which("xr_3da")
    preferred_runner = str(
        body.get("linux_runner")
        or os.environ.get("ANOMALY_LINUX_RUNNER")
        or "auto"
    ).strip()

    start_args = ["-dbg", "-start", "server(all/single/alife/new)", "client(localhost)"]

    runner = None
    runner_available = False
    cmd_list = []
    cli_command = ""
    work_cwd = str(ROOT)
    target_exists = False
    if launch_mode == "mo2" and mo2_available:
        mo2_args = ["-p", selected_profile, f"moshortcut://:{mo2_exec_title}"]
        runner, cmd_list, runner_available = _resolve_windows_exe_runner(
            mo2_exe, mo2_args, preferred_runner=preferred_runner, is_mo2=True
        )
        if runner == "flatpak":
            cli_command = (
                f'flatpak run ru.linux_gaming.PortProton "{mo2_exe}" '
                f'# MO2 Live-Mod: +{mo2_live_mod_name} -> [{px:.2f}, {py:.2f}, {pz:.2f}] (LVID {lvid})'
            )
        elif runner == "native":
            cli_command = (
                f'cd "{mo2_dir}" && "{mo2_exe}" -p "{selected_profile}" '
                f'"moshortcut://:{mo2_exec_title}" '
                f'# MO2 Live-Mod: +{mo2_live_mod_name} -> [{px:.2f}, {py:.2f}, {pz:.2f}] (LVID {lvid})'
            )
        else:
            cli_command = (
                f'cd "{mo2_dir}" && {runner} "{mo2_exe}" -p "{selected_profile}" '
                f'"moshortcut://:{mo2_exec_title}" '
                f'# MO2 Live-Mod: +{mo2_live_mod_name} -> [{px:.2f}, {py:.2f}, {pz:.2f}] (LVID {lvid})'
            )
        work_cwd = str(mo2_dir)
        target_exists = mo2_exe.is_file()
    elif launch_mode == "direct":
        if chosen_bin is not None and chosen_bin.name == "xr_3da" or (native_xr and not (chosen_bin and chosen_bin.is_file())):
            exe_str = str(chosen_bin if (chosen_bin and chosen_bin.is_file()) else (native_xr or ""))
            cmd_list = [exe_str] + start_args if exe_str else []
            runner = "native"
            runner_available = bool(exe_str)
        elif chosen_bin is not None:
            runner, cmd_list, runner_available = _resolve_windows_exe_runner(
                chosen_bin, start_args, preferred_runner=preferred_runner, is_mo2=False
            )
        else:
            runner = "native" if sys.platform == "win32" else (shutil.which("wine") or shutil.which("wine64") or "wine")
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
        work_cwd = str(ROOT)
        target_exists = False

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
        "script_path": rel_script_path,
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
