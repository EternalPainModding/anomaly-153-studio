"""Constants and canonical mappings for the Dialog-XML bundle generator.

Kept separate from the parsing/rendering/service modules so the mappings and
identifier rules stay stable and independently importable.
"""

from __future__ import annotations

import re
from typing import Dict, List

# Canonical mapping from Anomaly 1.5.3 level directory names to
# `dialogs_<level_short>.xml` stems
LEVEL_TO_SHORT_MAP: Dict[str, str] = {
    "k00_marsh": "marsh",
    "l01_escape": "escape",
    "l02_garbage": "garbage",
    "l03_agroprom": "agroprom",
    "l03u_agr_underground": "agroprom_underground",
    "k01_darkscape": "darkscape",
    "l04_darkvalley": "darkvalley",
    "l04u_labx18": "darkvalley",
    "l05_bar": "bar",
    "l06_rostok": "rostok",
    "l07_military": "military",
    "l08_yantar": "yantar",
    "l08u_brainlab": "yantar",
    "l09_deadcity": "deadcity",
    "l10_limansk": "limansk",
    "l10_radar": "radar",
    "l10_red_forest": "red_forest",
    "l10u_bunker": "radar",
    "l11_hospital": "hospital",
    "l11_pripyat": "pripyat",
    "l12_stancia": "aes",
    "l12_stancia_2": "aes",
    "l12u_sarcofag": "sarcofag",
    "l12u_control_monolith": "aes",
    "l13_generators": "generators",
    "l13u_warlab": "warlab",
    "zaton": "zaton",
    "jupiter": "jupiter",
    "jupiter_underground": "jupiter",
    "pripyat": "pripyat",
    "labx8": "pripyat",
    "k02_trucks_cemetery": "trucks_cemetery",
    "y04_pole": "escape",
    "fake_start": "escape",
}

# Secondary fallback stems if a specific `dialogs_<stem>.xml` is not present in unpacked configs
LEVEL_SHORT_FALLBACKS: Dict[str, List[str]] = {
    "agroprom_underground": ["agroprom_underground", "agroprom", "escape"],
    "rostok": ["rostok", "bar", "escape"],
    "aes": ["aes", "stancia", "pripyat", "escape"],
    "sarcofag": ["sarcofag", "aes", "pripyat", "escape"],
    "warlab": ["warlab", "generators", "escape"],
    "generators": ["generators", "pripyat", "escape"],
    "hospital": ["hospital", "limansk", "escape"],
    "limansk": ["limansk", "red_forest", "escape"],
    "trucks_cemetery": ["trucks_cemetery", "garbage", "escape"],
    "darkscape": ["darkscape", "escape"],
}

_IDENTIFIER_RX = re.compile(r"^[A-Za-z0-9_.\-]+$")
_SLUG_CLEAN_RX = re.compile(r"[^a-z0-9_]+")
_LEVEL_PREFIX_RX = re.compile(r"^[kluy]\d{2}u?_")
_STRING_ID_MAX = 96

__all__ = [
    "LEVEL_TO_SHORT_MAP",
    "LEVEL_SHORT_FALLBACKS",
    "_IDENTIFIER_RX",
    "_SLUG_CLEAN_RX",
    "_LEVEL_PREFIX_RX",
    "_STRING_ID_MAX",
]