"""Staging and live-mod sync for Play-in-Engine teleport hooks.

Extracted from play_in_engine.py: writes the generated scripts into the
Studio cache and mirrors them into the configured MO2 live mod or
direct-install gamedata.  The logger stays named ``play_in_engine`` so
existing log assertions keep matching.
"""
from __future__ import annotations

import logging
from pathlib import Path

from atomic_io import atomic_write_text
from path_security import safe_join, sanitize_component

import play_in_engine_content as content

logger = logging.getLogger("play_in_engine")


def stage_scripts(cache_dir: Path, ltx_content: str, lua_content: str):
    """Write both scripts under *cache_dir* and return their paths."""
    cache_ltx = cache_dir / "configs" / "scripts" / "studio_play_here.ltx"
    cache_lua = cache_dir / "scripts" / "studio_play_here.script"
    atomic_write_text(cache_ltx, ltx_content, encoding="utf-8")
    atomic_write_text(cache_lua, lua_content, encoding="utf-8")
    return cache_ltx, cache_lua


def sync_mo2_live_mod(
    mo2_dir: Path,
    profile: str,
    ltx_content: str,
    lua_content: str,
    meta_content: str,
    cache_ltx: Path,
    cache_lua: Path,
):
    """Deploy the hook into the MO2 live mod and enable it in *profile*.

    Returns ``(synced, error, active_ltx, active_lua)``.  A missing
    modlist.txt or a write failure is reported, never silently ignored;
    on failure the cached script paths remain the active ones.
    """
    live_mod_dir = mo2_dir / "mods" / content.LIVE_MOD_NAME
    try:
        mo2_ltx = safe_join(
            live_mod_dir, "gamedata", "configs", "scripts",
            "studio_play_here.ltx")
        mo2_lua = safe_join(
            live_mod_dir, "gamedata", "scripts",
            "studio_play_here.script")
        mo2_meta = safe_join(live_mod_dir, "meta.ini")
        atomic_write_text(mo2_ltx, ltx_content, encoding="utf-8")
        atomic_write_text(mo2_lua, lua_content, encoding="utf-8")
        atomic_write_text(mo2_meta, meta_content, encoding="utf-8")
        modlist_file = safe_join(
            mo2_dir, "profiles",
            sanitize_component(profile, fallback="Default"),
            "modlist.txt")
        if not modlist_file.is_file():
            return (
                False,
                f"modlist.txt not found for profile '{profile}' -- the live "
                "mod files were written but the mod is not enabled in MO2",
                cache_ltx,
                cache_lua,
            )
        lines = modlist_file.read_text(
            encoding="utf-8", errors="ignore").splitlines()
        entry = f"+{content.LIVE_MOD_NAME}"
        found_idx = next(
            (idx for idx, ln in enumerate(lines)
             if ln.strip().lstrip("+-") == content.LIVE_MOD_NAME),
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
        return True, None, mo2_ltx, mo2_lua
    except Exception as exc:
        logger.warning("MO2 live-mod sync failed for %s",
                       live_mod_dir, exc_info=True)
        return False, f"{type(exc).__name__}: {exc}", cache_ltx, cache_lua


def sync_direct_gamedata(
    anomaly_dir: Path,
    ltx_content: str,
    lua_content: str,
    cache_ltx: Path,
    cache_lua: Path,
):
    """Mirror the hook into the direct-install ``gamedata`` tree.

    Returns ``(synced, error, active_ltx, active_lua)``; on failure the
    cached script paths remain active and the reason is returned.
    """
    try:
        gd_target = safe_join(anomaly_dir, "gamedata")
        if anomaly_dir.is_dir():
            direct_ltx = safe_join(
                gd_target, "configs", "scripts", "studio_play_here.ltx")
            direct_lua = safe_join(
                gd_target, "scripts", "studio_play_here.script")
            atomic_write_text(direct_ltx, ltx_content, encoding="utf-8")
            atomic_write_text(direct_lua, lua_content, encoding="utf-8")
            return True, None, direct_ltx, direct_lua
        return (
            False,
            f"Configured anomaly_path does not exist: {anomaly_dir}",
            cache_ltx,
            cache_lua,
        )
    except Exception as exc:
        logger.warning("Direct-launch gamedata sync failed under %s",
                       anomaly_dir, exc_info=True)
        return False, f"{type(exc).__name__}: {exc}", cache_ltx, cache_lua