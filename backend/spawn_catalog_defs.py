#!/usr/bin/env python3
"""Static definitions and filesystem paths for the verified spawn catalog."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from studio_root import get_studio_root  # noqa: E402

ROOT = get_studio_root()
UNPACKED_DIR = ROOT / ".studio_cache" / "vfs_mount"
CONFIGS_DIR = UNPACKED_DIR / "configs"
MESHES_DIR = UNPACKED_DIR / "meshes"
STUDIO_INDEX_DIR = ROOT / "index"
CATALOG_JSON_PATH = STUDIO_INDEX_DIR / "verified_spawn_catalog.json"
RUNTIME_CATALOG_JSON_PATH = ROOT / ".studio_cache" / "verified_spawn_catalog.json"
REQUIRED_STALKER_SECTIONS: List[Tuple[str, str, str, int]] = [
    # (section_name, canonical_ltx_section, faction_key, tier)
    ("sim_default_stalker_0", "sim_default_stalker_0", "stalker", 0),
    ("sim_default_stalker_1", "sim_default_stalker_1", "stalker", 1),
    ("sim_default_stalker_2", "sim_default_stalker_2", "stalker", 2),
    ("sim_default_stalker_3", "sim_default_stalker_3", "stalker", 3),
    ("sim_default_stalker_4", "sim_default_stalker_4", "stalker", 4),
    ("sim_default_killer_0", "sim_default_killer_0", "killer", 0),
    ("sim_default_killer_1", "sim_default_killer_1", "killer", 1),
    ("sim_default_killer_2", "sim_default_killer_2", "killer", 2),
    ("sim_default_killer_3", "sim_default_killer_3", "killer", 3),
    ("sim_default_killer_4", "sim_default_killer_4", "killer", 4),
    ("sim_default_bandit_0", "sim_default_bandit_0", "bandit", 0),
    ("sim_default_bandit_1", "sim_default_bandit_1", "bandit", 1),
    ("sim_default_bandit_2", "sim_default_bandit_2", "bandit", 2),
    ("sim_default_bandit_3", "sim_default_bandit_3", "bandit", 3),
    ("sim_default_bandit_4", "sim_default_bandit_4", "bandit", 4),
    ("sim_default_military_0", "sim_default_military_0", "military", 0),
    ("sim_default_military_1", "sim_default_military_1", "military", 1),
    ("sim_default_military_2", "sim_default_military_2", "military", 2),
    ("sim_default_military_3", "sim_default_military_3", "military", 3),
    ("sim_default_military_4", "sim_default_military_4", "military", 4),
    ("sim_default_dolg_0", "sim_default_duty_0", "dolg", 0),
    ("sim_default_dolg_1", "sim_default_duty_1", "dolg", 1),
    ("sim_default_dolg_2", "sim_default_duty_2", "dolg", 2),
    ("sim_default_dolg_3", "sim_default_duty_3", "dolg", 3),
    ("sim_default_dolg_4", "sim_default_duty_4", "dolg", 4),
    ("sim_default_freedom_0", "sim_default_freedom_0", "freedom", 0),
    ("sim_default_freedom_1", "sim_default_freedom_1", "freedom", 1),
    ("sim_default_freedom_2", "sim_default_freedom_2", "freedom", 2),
    ("sim_default_freedom_3", "sim_default_freedom_3", "freedom", 3),
    ("sim_default_freedom_4", "sim_default_freedom_4", "freedom", 4),
    ("sim_default_monolith_0", "sim_default_monolith_0", "monolith", 0),
    ("sim_default_monolith_1", "sim_default_monolith_1", "monolith", 1),
    ("sim_default_monolith_2", "sim_default_monolith_2", "monolith", 2),
    ("sim_default_monolith_3", "sim_default_monolith_3", "monolith", 3),
    ("sim_default_monolith_4", "sim_default_monolith_4", "monolith", 4),
    ("sim_default_ecolog_0", "sim_default_ecolog_0", "ecolog", 0),
    ("sim_default_ecolog_1", "sim_default_ecolog_1", "ecolog", 1),
    ("sim_default_ecolog_2", "sim_default_ecolog_2", "ecolog", 2),
]
FACTION_LABELS: Dict[str, Dict[str, str]] = {
    "stalker": {"de": "Freie Stalker (Loner)", "en": "Free Stalker (Loner)", "ru": "Вольный сталкер (Одиночка)"},
    "killer": {"de": "Söldner (Mercenary)", "en": "Mercenary (Killer)", "ru": "Наёмник (Синдикат)"},
    "bandit": {"de": "Bandit", "en": "Bandit", "ru": "Бандит"},
    "military": {"de": "Militär (Armee)", "en": "Military (Army)", "ru": "Военный (ВСУ)"},
    "army": {"de": "Militär (Armee)", "en": "Military (Army)", "ru": "Военный (ВСУ)"},
    "dolg": {"de": "Wächter (Duty / Dolg)", "en": "Duty (Dolg)", "ru": "Долг"},
    "duty": {"de": "Wächter (Duty / Dolg)", "en": "Duty (Dolg)", "ru": "Долг"},
    "freedom": {"de": "Freiheit (Freedom)", "en": "Freedom", "ru": "Свобода"},
    "monolith": {"de": "Monolith", "en": "Monolith", "ru": "Монолит"},
    "ecolog": {"de": "Ökologen (Wissenschaftler)", "en": "Ecologist (Scientist)", "ru": "Эколог (Учёный)"},
    "csky": {"de": "Clear Sky (Klarer Himmel)", "en": "Clear Sky", "ru": "Чистое Небо"},
    "renegade": {"de": "Renegaten", "en": "Renegade", "ru": "Ренегат"},
    "greh": {"de": "Sünde (Sin / Greh)", "en": "Sin (Greh)", "ru": "Грех"},
    "isg": {"de": "UNISG (Spezialeinheit)", "en": "UNISG (Special Forces)", "ru": "ИИГ (UNISG)"},
    "zombied": {"de": "Zombifizierter Stalker", "en": "Zombified Stalker", "ru": "Зомбированный сталкер"},
}
TIER_LABELS: Dict[int, Dict[str, str]] = {
    0: {"de": "Rang 0 (Rookie / Neuling)", "en": "Tier 0 (Novice / Rookie)", "ru": "Ранг 0 (Новичок)"},
    1: {"de": "Rang 1 (Erfahren)", "en": "Tier 1 (Experienced)", "ru": "Ранг 1 (Опытный)"},
    2: {"de": "Rang 2 (Veteran)", "en": "Tier 2 (Veteran)", "ru": "Ранг 2 (Ветеран)"},
    3: {"de": "Rang 3 (Experte / Meister)", "en": "Tier 3 (Master)", "ru": "Ранг 3 (Мастер)"},
    4: {"de": "Rang 4 (Legende / Elite)", "en": "Tier 4 (Legend / Elite)", "ru": "Ранг 4 (Легенда / Элита)"},
    5: {"de": "Rang 5 (Spezialist)", "en": "Tier 5 (Specialist)", "ru": "Ранг 5 (Специалист)"},
}
REQUIRED_MUTANT_SECTIONS: List[Tuple[str, str, Dict[str, str]]] = [
    (
        "bloodsucker_normal",
        "bloodsucker_normal",
        {
            "species": "bloodsucker",
            "de": "Blutsauger (Normal)",
            "en": "Bloodsucker (Normal)",
            "ru": "Кровосос (Обычный)",
        },
    ),
    (
        "boar_normal",
        "boar_normal",
        {
            "species": "boar",
            "de": "Wildschwein / Keiler (Normal)",
            "en": "Boar (Normal)",
            "ru": "Кабан (Обычный)",
        },
    ),
    (
        "dog_normal",
        "dog_normal",
        {
            "species": "dog",
            "de": "Blinder Hund (Normal)",
            "en": "Blind Dog (Normal)",
            "ru": "Слепой пёс (Обычный)",
        },
    ),
    (
        "pseudodog_normal",
        "pseudodog_normal",
        {
            "species": "pseudodog",
            "de": "Pseudohund (Normal)",
            "en": "Pseudodog (Normal)",
            "ru": "Псевдособака (Обычная)",
        },
    ),
    (
        "snork_normal",
        "snork_normal",
        {
            "species": "snork",
            "de": "Snork (Normal)",
            "en": "Snork (Normal)",
            "ru": "Снорк (Обычный)",
        },
    ),
    (
        "chimera_normal",
        "chimera_normal",
        {
            "species": "chimera",
            "de": "Chimäre (Normal)",
            "en": "Chimera (Normal)",
            "ru": "Химера (Обычная)",
        },
    ),
    (
        "controller_normal",
        "m_controller_normal",
        {
            "species": "controller",
            "de": "Controller (Normal)",
            "en": "Controller (Normal)",
            "ru": "Контролёр (Обычный)",
        },
    ),
    (
        "burer_normal",
        "burer_normal",
        {
            "species": "burer",
            "de": "Burer (Normal)",
            "en": "Burer (Normal)",
            "ru": "Бюрер (Обычный)",
        },
    ),
]
MUTANT_SPECIES_LABELS: Dict[str, Dict[str, str]] = {
    "bloodsucker": {"de": "Blutsauger", "en": "Bloodsucker", "ru": "Кровосос"},
    "boar": {"de": "Wildschwein / Keiler", "en": "Boar", "ru": "Кабан"},
    "dog": {"de": "Blinder Hund", "en": "Blind Dog", "ru": "Слепой пёс"},
    "pseudodog": {"de": "Pseudohund", "en": "Pseudodog", "ru": "Псевдособака"},
    "psy_dog": {"de": "Psi-Hund", "en": "Psy-Dog", "ru": "Пси-собака"},
    "snork": {"de": "Snork", "en": "Snork", "ru": "Снорк"},
    "chimera": {"de": "Chimäre", "en": "Chimera", "ru": "Химера"},
    "controller": {"de": "Controller", "en": "Controller", "ru": "Контролёр"},
    "burer": {"de": "Burer", "en": "Burer", "ru": "Бюрер"},
    "flesh": {"de": "Fleisch (Flesh)", "en": "Flesh", "ru": "Плоть"},
    "gigant": {"de": "Pseudoriese", "en": "Pseudogiant", "ru": "Псевдогигант"},
    "giant": {"de": "Pseudoriese", "en": "Pseudogiant", "ru": "Псевдогигант"},
    "tushkano": {"de": "Tushkano (Nager)", "en": "Tushkano (Rodent)", "ru": "Тушкан"},
    "zombie": {"de": "Zombie", "en": "Zombie", "ru": "Зомби"},
    "fracture": {"de": "Izlom (Fracture)", "en": "Fracture (Izlom)", "ru": "Излом"},
    "cat": {"de": "Bayun-Katze", "en": "Cat (Bayun)", "ru": "Кот-баюн"},
    "psysucker": {"de": "Psi-Blutsauger (Psysucker)", "en": "Psysucker", "ru": "Пси-кровосос"},
    "lurker": {"de": "Lurker", "en": "Lurker", "ru": "Люркер"},
    "poltergeist": {"de": "Poltergeist", "en": "Poltergeist", "ru": "Полтергейст"},
    "rat": {"de": "Ratte", "en": "Rat", "ru": "Крыса"},
    "karlik": {"de": "Karlik (Zwerg)", "en": "Karlik (Dwarf)", "ru": "Карлик"},
    "bibliotekar": {"de": "Bibliothekar", "en": "Librarian (Bibliotekar)", "ru": "Библиотекарь"},
    "borya": {"de": "Borya", "en": "Borya", "ru": "Боря"},
}
SUBCATEGORY_DE_LABELS: Dict[str, str] = {
    "quest_item": "Quest-Gegenstand",
    "medkit": "Medizin / Medkit",
    "weapon": "Waffe",
    "container": "Container / Stash-Box",
    "ammo": "Munition",
    "artefact": "Artefakt",
    "device": "Gerät / Detektor / PDA",
    "outfit": "Anzug / Helm / Rucksack",
    "consumable": "Nahrung / Getränk / Medikament",
    "tool": "Werkzeug / Reparaturset",
    "explosive": "Sprengstoff / Mine",
}
