#!/usr/bin/env python3
"""Smart-terrain / waypoint-chain service -- shared paths and LTX naming.

The generation implementation lives in the focused modules next to this
one; this file owns only the studio layout, the level-script folder
aliases and the single LTX-name sanitiser so every writer stays consistent.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from studio_root import get_studio_root

ROOT = get_studio_root()
STUDIO_DIR = ROOT
RE_INDEX_DIR = ROOT / "index"
UNPACKED_DIR = ROOT / ".studio_cache" / "vfs_mount"
CONFIGS_DIR = UNPACKED_DIR / "configs"
SCRIPTS_DIR = CONFIGS_DIR / "scripts"

LEVEL_SCRIPT_FOLDER_ALIASES = {
    "k00_marsh": "marsh",
    "k01_darkscape": "darkscape",
    "k02_trucks_cemetery": "trucks_cemetery",
    "l01_escape": "escape",
    "l02_garbage": "garbage",
    "l03_agroprom": "agroprom",
    "l03u_agr_underground": "agroprom_underground",
    "l04_darkvalley": "darkvalley",
    "l04u_labx18": "labx18",
    "l05_bar": "bar",
    "l06_rostok": "rostok",
    "l07_military": "military",
    "l08_yantar": "yantar",
    "l08u_brainlab": "brainlab",
    "l09_deadcity": "dead_city",
    "l10_limansk": "limansk",
    "l10_radar": "radar",
    "l10_red_forest": "red_forest",
    "l10u_bunker": "bunker",
    "l11_hospital": "hospital",
    "l11_pripyat": "pripyat",
    "l12_stancia": "stancia_1",
    "l12_stancia_2": "stancia_2",
    "l12u_control_monolith": "control_monolith",
    "l12u_sarcofag": "sarcofag",
    "l13_generators": "generators",
    "l13u_warlab": "warlab",
    "zaton": "zaton",
    "jupiter": "jupiter",
    "jupiter_underground": "jupiter_underground",
    "pripyat": "pripyat",
    "labx8": "labx8",
}

# LTX section/chain names: word chars plus the @ . - used by X-Ray
# logic sections ([walker@job], respawn@smart).  Anything else -
# notably newlines, brackets and '=' - would inject LTX structure.
_LTX_NAME_CLEAN_RX = re.compile(r"[^A-Za-z0-9_@.\-]+")


def _safe_ltx_name(raw: Any, fallback: str) -> str:
    cleaned = _LTX_NAME_CLEAN_RX.sub("_", str(raw or "")).strip("._")
    return cleaned or fallback