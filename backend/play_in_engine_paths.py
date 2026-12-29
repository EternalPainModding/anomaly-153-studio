"""MO2 path/profile discovery for Play-in-Engine.

Extracted from play_in_engine.py: MO2 directory normalisation, profile
discovery and the ModOrganizer.ini selected_profile read.  The facade owns
the forbidden-path check and the installation/root resolution.
"""
from __future__ import annotations

import re
from pathlib import Path


def _resolve_mo2_dir(raw: str) -> Path:
    p = Path(raw).expanduser()
    if p.is_file():
        p = p.parent
    return p


def resolve_mo2_profile(mo2_dir: Path, explicit_profile: str, launch_mode: str):
    """Discover MO2 profiles and resolve the profile to use.

    Returns ``(profiles, selected_profile, profile_problem)``.  When the
    active profile cannot be determined in MO2 mode and no explicit profile
    was supplied, ``profile_problem`` explains why and ``selected_profile``
    is emptied so the caller refuses to guess.
    """
    profiles = ["Default"]
    profile_read_error = None
    profiles_root = mo2_dir / "profiles"
    try:
        if profiles_root.is_dir():
            found = sorted(p.name for p in profiles_root.iterdir() if p.is_dir())
            if found:
                profiles = found
    except OSError as exc:
        profile_read_error = f"cannot list MO2 profiles directory {profiles_root}: {exc}"

    ini_path = mo2_dir / "ModOrganizer.ini"
    ini_read_error = None
    ini_missing = False
    selected_profile = explicit_profile
    if not explicit_profile:
        try:
            if ini_path.is_file():
                match = re.search(
                    r"selected_profile=@ByteArray\(([^)]+)\)",
                    ini_path.read_text(encoding="utf-8", errors="ignore"))
                if match:
                    selected_profile = match.group(1).strip()
            else:
                ini_missing = True
        except OSError as exc:
            ini_read_error = f"cannot read ModOrganizer.ini {ini_path}: {exc}"
        if not selected_profile:
            selected_profile = profiles[0]
        elif profile_read_error is None and selected_profile not in profiles:
            selected_profile = profiles[0]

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
    return profiles, selected_profile, profile_problem