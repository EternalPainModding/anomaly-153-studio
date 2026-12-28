#!/usr/bin/env python3
"""
Quest & Storyline Template Service for S.T.A.L.K.E.R. Anomaly 1.5.3 Studio.
Provides built-in and user-created quest templates, NPC presets, Smart Terrain presets,
and Quest Item presets so users can either pick from a list, type custom IDs, or save
their own templates without having to memorize raw X-Ray condlists.
Author/Credits: EternalPain
"""
from __future__ import annotations

import json
import logging
import math
import re
import sys
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
from studio_root import get_studio_root  # noqa: E402
from atomic_io import atomic_write_text  # noqa: E402

logger = logging.getLogger(__name__)

# Serializes custom_quest_templates.json read-modify-write cycles.
_TEMPLATES_LOCK = threading.RLock()

STUDIO_ROOT = get_studio_root()
CUSTOM_TEMPLATES_FILE = STUDIO_ROOT / "config" / "custom_quest_templates.json"

BUILTIN_QUEST_TEMPLATES: List[Dict[str, Any]] = [
    {
        "id": "wolf_carpark_box",
        "name_en": "Cordon: Wolf -> Find Box at Carpark & Return",
        "name_ru": "Кордон: Волк -> Найти ящик на АТП и вернуть",
        "archetype": "fetch_return",
        "level": "l01_escape",
        "giver_id": "esc_2_12_stalker_wolf",
        "target_smart": "esc_smart_terrain_7_11",
        "target_coords": [112.5, -7.2, -16.0],
        "item_section": "quest_case_01",
        "item_mesh": "dynamics\\equipments\\quest\\box_black.ogf",
        "reward_money": "4500:6000",
        "reward_faction": "stalker",
        "reward_goodwill": 50,
        "reward_stash": True,
        "title_en": "Recover Wolf's Supply Box from the Carpark",
        "title_ru": "Найти ящик с припасами Волка на АТП",
        "descr_en": "Search the bandit-held Carpark in Cordon for Wolf's sealed supply box and bring it back to him in the Rookie Village.",
        "descr_ru": "Обыскать АТП на Кордоне, найти закрытый ящик с припасами и принести его Волку в деревню новичков.",
    },
    {
        "id": "fetch_item_return",
        "name_en": "Generic: Fetch Item from Location & Return to NPC",
        "name_ru": "Шаблон: Найти предмет в точке и вернуть НПС",
        "archetype": "fetch_return",
        "level": "l01_escape",
        "giver_id": "esc_m_trader",
        "target_smart": "esc_smart_terrain_5_7",
        "target_coords": [5.0, 1.2, 265.0],
        "item_section": "device_pda_1",
        "item_mesh": "dynamics\\devices\\dev_pda\\dev_pda.ogf",
        "reward_money": "3500:5000",
        "reward_faction": "stalker",
        "reward_goodwill": 40,
        "reward_stash": True,
        "title_en": "Recover the Lost PDA",
        "title_ru": "Найти потерянный КПК",
        "descr_en": "Locate the missing PDA at the target coordinates and return it to the client.",
        "descr_ru": "Найти потерянный КПК в указанной точке и вернуть его заказчику.",
    },
    {
        "id": "eliminate_smart_squad",
        "name_en": "Generic: Clear Hostile Camp / Smart Terrain",
        "name_ru": "Шаблон: Зачистить лагерь противника (Smart Terrain)",
        "archetype": "clear_smart",
        "level": "l01_escape",
        "giver_id": "esc_2_12_stalker_wolf",
        "target_smart": "esc_smart_terrain_7_11",
        "target_coords": [112.5, -7.2, -16.0],
        "item_section": "",
        "item_mesh": "",
        "reward_money": "5000:7000",
        "reward_faction": "stalker",
        "reward_goodwill": 60,
        "reward_stash": True,
        "title_en": "Eliminate Hostiles at the Target Outpost",
        "title_ru": "Зачистить враждебный лагерь",
        "descr_en": "Clear out the hostile forces occupying the target smart terrain and report back.",
        "descr_ru": "Уничтожить противника в указанном лагере и вернуться за наградой.",
    },
    {
        "id": "scout_recon_spot",
        "name_en": "Generic: Recon / Scout Target Area",
        "name_ru": "Шаблон: Разведка территории",
        "archetype": "recon_smart",
        "level": "l01_escape",
        "giver_id": "esc_2_12_stalker_fanat",
        "target_smart": "esc_smart_terrain_4_9",
        "target_coords": [-75.0, -9.5, -45.0],
        "item_section": "",
        "item_mesh": "",
        "reward_money": "2500:3500",
        "reward_faction": "stalker",
        "reward_goodwill": 30,
        "reward_stash": False,
        "title_en": "Scout the Anomaly Sector",
        "title_ru": "Разведать сектор",
        "descr_en": "Reach the designated sector, investigate the area, and return to the quest giver.",
        "descr_ru": "Добраться до указанного сектора, осмотреть территорию и доложить.",
    },
]

PRESET_NPCS: List[Dict[str, str]] = [
    {"id": "esc_2_12_stalker_wolf", "label_en": "Wolf (Cordon Rookie Village)", "label_ru": "Волк (Кордон, Деревня новичков)"},
    {"id": "esc_m_trader", "label_en": "Sidorovich (Cordon Bunker)", "label_ru": "Сидорович (Кордон, Бункер)"},
    {"id": "esc_2_12_stalker_fanat", "label_en": "Fanatic (Cordon Rookie Village)", "label_ru": "Фанат (Кордон, Деревня новичков)"},
    {"id": "esc_2_12_stalker_nimble", "label_en": "Nimble (Cordon Rookie Village)", "label_ru": "Шустрый (Кордон, Деревня новичков)"},
    {"id": "esc_3_16_military_trader", "label_en": "Major Zhurov (Cordon Southern Checkpoint)", "label_ru": "Военный торговец (Кордон, Южный блокпост)"},
    {"id": "bar_visitors_barman_stalker_trader", "label_en": "Barkeeper (Rostok 100 Rads Bar)", "label_ru": "Бармен (Росток, Бар 100 Рентген)"},
    {"id": "yan_stalker_sakharov", "label_en": "Prof. Sakharov (Yantar Mobile Lab)", "label_ru": "Проф. Сахаров (Янтарь, Бункер учёных)"},
    {"id": "mar_smart_terrain_base_stalker_leader_marsh", "label_en": "Cold (Great Swamps Clear Sky Base)", "label_ru": "Холод (Болота, База Чистого Неба)"},
    {"id": "jup_b220_trapper", "label_en": "Trapper (Jupiter Yanov Station)", "label_ru": "Зверобой (Юпитер, Станция Янов)"},
]

PRESET_LOCATIONS: List[Dict[str, Any]] = [
    {"id": "esc_smart_terrain_7_11", "level": "l01_escape", "coords": [112.5, -7.2, -16.0], "label_en": "Cordon: Carpark / ATP (Bandit Courtyard)", "label_ru": "Кордон: АТП (Лагерь бандитов)"},
    {"id": "esc_smart_terrain_2_12", "level": "l01_escape", "coords": [-212.5, -19.8, -142.0], "label_en": "Cordon: Rookie Village (Wolf / Sidorovich)", "label_ru": "Кордон: Деревня новичков"},
    {"id": "esc_smart_terrain_5_7", "level": "l01_escape", "coords": [5.0, 1.2, 265.0], "label_en": "Cordon: Northern Farmstead", "label_ru": "Кордон: Северная ферма"},
    {"id": "esc_smart_terrain_4_9", "level": "l01_escape", "coords": [-75.0, -9.5, -45.0], "label_en": "Cordon: Forest Mutant Lair", "label_ru": "Кордон: Лесное логово"},
    {"id": "esc_smart_terrain_6_8", "level": "l01_escape", "coords": [58.0, 2.0, 152.0], "label_en": "Cordon: Collapsed Railway Bridge", "label_ru": "Кордон: Разрушенный ж/д мост"},
    {"id": "esc_smart_terrain_3_16", "level": "l01_escape", "coords": [-155.0, -29.5, -360.0], "label_en": "Cordon: Southern Military Checkpoint", "label_ru": "Кордон: Южный военный блокпост"},
    {"id": "esc_smart_terrain_5_9", "level": "l01_escape", "coords": [12.0, 16.5, 95.0], "label_en": "Cordon: Old Mill / Elevator", "label_ru": "Кордон: Элеватор"},
]

PRESET_ITEMS: List[Dict[str, str]] = [
    {"id": "quest_case_01", "mesh": "dynamics\\equipments\\quest\\box_black.ogf", "label_en": "Sealed Metal Supply Box / Case (quest_case_01)", "label_ru": "Закрытый металлический кейс/ящик (quest_case_01)"},
    {"id": "quest_case_02", "mesh": "dynamics\\equipments\\quest\\notes_document_case_1.ogf", "label_en": "Reinforced Field Box (quest_case_02)", "label_ru": "Укреплённый полевой ящик (quest_case_02)"},
    {"id": "device_pda_1", "mesh": "dynamics\\devices\\dev_pda\\dev_pda.ogf", "label_en": "Stalker PDA (device_pda_1)", "label_ru": "КПК сталкера (device_pda_1)"},
    {"id": "main_story_1_quest_case", "mesh": "dynamics\\equipments\\quest\\box_black.ogf", "label_en": "Encrypted Lab Document Case", "label_ru": "Зашифрованный контейнер документов"},
    {"id": "af_medusa", "mesh": "dynamics\\artefacts\\af_medusa.ogf", "label_en": "Jellyfish Artifact (af_medusa)", "label_ru": "Артефакт Медуза (af_medusa)"},
    {"id": "drug_anabiotic", "mesh": "dynamics\\equipments\\medical\\drug_anabiotic.ogf", "label_en": "Anabiotic Medical Box (drug_anabiotic)", "label_ru": "Анабиотик (drug_anabiotic)"},
]


def _load_custom_templates_status():
    """(templates, warning).  Paket AT: a corrupt store read as
    "no custom templates" (log only), and the next save overwrote
    it with just the new template -- every saved template gone
    from the UI while the save claimed success.  Callers surface
    the warning; saving refuses instead of overwriting.

    R1 bug hunt: a structurally valid list that contains a
    non-object entry also counts as corrupt.  Otherwise
    save_custom_template() crashes with AttributeError on
    ``entry.get("id")`` and the list API exposes the invalid entry
    to the UI next to the builtins.
    """
    if not CUSTOM_TEMPLATES_FILE.is_file():
        return [], None
    try:
        data = json.loads(CUSTOM_TEMPLATES_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise ValueError("custom quest templates file is not a JSON list")
        for index, entry in enumerate(data):
            if not isinstance(entry, dict):
                raise ValueError(
                    f"entry {index} is not a JSON object")
        return data, None
    except Exception as exc:
        logger.warning(
            "Custom quest templates %s unreadable",
            CUSTOM_TEMPLATES_FILE, exc_info=True,
        )
        return [], (
            f"custom quest templates file {CUSTOM_TEMPLATES_FILE.name} "
            f"is corrupt/unreadable ({type(exc).__name__}: {exc}); "
            "saved templates are not shown and saving is refused "
            "until the file is fixed or removed")


def load_custom_templates() -> List[Dict[str, Any]]:
    return _load_custom_templates_status()[0]


def save_custom_template(payload: Dict[str, Any]) -> Dict[str, Any]:
    with _TEMPLATES_LOCK:
        return _save_custom_template_locked(payload)


class TemplateInputError(ValueError):
    """A custom-template payload field has an invalid type/value."""


def _template_text(payload: Dict[str, Any], key: str, default: str = "") -> str:
    value = payload.get(key)
    if value is None:
        return default
    if not isinstance(value, str):
        raise TemplateInputError(f"'{key}' must be a string")
    return value


def _template_id(payload: Dict[str, Any], fallback_name: str) -> str:
    raw = payload.get("id")
    if raw is None:
        raw = ""
    if not isinstance(raw, str):
        raise TemplateInputError("'id' must be a string")
    tid = raw.strip()
    if tid:
        return tid
    slug = re.sub(r"[^a-z0-9_]+", "_", fallback_name.lower()).strip("_")
    return f"custom_tpl_{slug}" if slug else "custom_quest_template"


def _reward_goodwill(payload: Dict[str, Any]) -> int:
    value = payload.get("reward_goodwill")
    if value is None:
        return 50
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            raise TemplateInputError("'reward_goodwill' must be a whole number")
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        try:
            number = float(text)
        except ValueError:
            raise TemplateInputError(
                "'reward_goodwill' must be a whole number") from None
        if not math.isfinite(number) or not number.is_integer():
            raise TemplateInputError("'reward_goodwill' must be a whole number")
        return int(number)
    raise TemplateInputError("'reward_goodwill' must be a whole number")


def _reward_stash(payload: Dict[str, Any]) -> bool:
    value = payload.get("reward_stash")
    if value is None:
        return True
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        if value not in (0, 1):
            raise TemplateInputError("'reward_stash' must be a boolean")
        return bool(value)
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ("true", "1"):
            return True
        if text in ("false", "0"):
            return False
    raise TemplateInputError("'reward_stash' must be a boolean")


def _target_coords(payload: Dict[str, Any]) -> List[float]:
    value = payload.get("target_coords")
    if value is None:
        return [112.5, -7.2, -16.0]
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise TemplateInputError("'target_coords' must be a list of 3 numbers")
    coords: List[float] = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise TemplateInputError("'target_coords' must be a list of 3 numbers")
        try:
            number = float(item)
        except (OverflowError, ValueError, TypeError):
            # A JSON integer too large for a double must not escape as
            # an unhandled 500.
            raise TemplateInputError(
                "'target_coords' must contain finite numbers") from None
        if not math.isfinite(number):
            raise TemplateInputError(
                "'target_coords' must contain finite numbers")
        coords.append(number)
    return coords


def _invalid_template_input(message: str) -> Dict[str, Any]:
    return {"ok": False, "code": "INVALID_TEMPLATE_INPUT",
            "error": message, "message_en": message}


def _save_custom_template_locked(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        return _invalid_template_input("template payload must be an object")
    try:
        name_en = _template_text(payload, "name_en")
        title_en = _template_text(payload, "title_en")
        if not name_en.strip() and not title_en.strip():
            name_en = title_en = "Custom Quest Template"
        elif not name_en.strip():
            name_en = title_en.strip()
        elif not title_en.strip():
            title_en = name_en.strip()
        name_en = name_en.strip()
        title_en = title_en.strip()

        name_ru = _template_text(payload, "name_ru")
        title_ru = _template_text(payload, "title_ru")
        name_ru = (name_ru or title_ru or name_en).strip()
        title_ru = (title_ru or name_ru or name_en).strip()

        tid = _template_id(payload, name_en)
        entry = {
            "id": tid,
            "custom": True,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "name_en": name_en,
            "name_ru": name_ru,
            "archetype": _template_text(payload, "archetype", "fetch_return"),
            "level": _template_text(payload, "level", "l01_escape"),
            "giver_id": _template_text(payload, "giver_id",
                                       "esc_2_12_stalker_wolf"),
            "target_smart": _template_text(payload, "target_smart",
                                           "esc_smart_terrain_7_11"),
            "target_coords": _target_coords(payload),
            "item_section": _template_text(payload, "item_section",
                                           "quest_case_01"),
            "item_mesh": _template_text(
                payload, "item_mesh",
                "dynamics\\equipments\\quest\\box_black.ogf"),
            "reward_money": _template_text(payload, "reward_money",
                                           "4500:6000"),
            "reward_faction": _template_text(payload, "reward_faction",
                                             "stalker"),
            "reward_goodwill": _reward_goodwill(payload),
            "reward_stash": _reward_stash(payload),
            "title_en": title_en,
            "title_ru": title_ru,
            "descr_en": _template_text(payload, "descr_en"),
            "descr_ru": _template_text(payload, "descr_ru"),
            "target_functor": _template_text(payload, "target_functor"),
            "cond": _template_text(payload, "cond"),
            "on_complete": _template_text(payload, "on_complete"),
        }
        custom, warning = _load_custom_templates_status()
        if warning:
            return {"ok": False, "code": "CUSTOM_TEMPLATES_CORRUPT",
                    "error": warning + "; nothing was saved"}
        custom = [c for c in custom if c.get("id") != tid]
        custom.append(entry)
        # Serialise before touching the store: an integer too large for
        # Python's JSON int<->str conversion limit would otherwise raise
        # ValueError here and surface as an unhandled 500 instead of a
        # structured INVALID_TEMPLATE_INPUT.
        try:
            serialized = json.dumps(custom, indent=2, ensure_ascii=False)
        except (TypeError, ValueError, OverflowError) as exc:
            return _invalid_template_input(
                f"template payload cannot be serialized: {exc}")
        CUSTOM_TEMPLATES_FILE.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(
            CUSTOM_TEMPLATES_FILE,
            serialized,
            encoding="utf-8", backup=True,
        )
        return {"ok": True, "template": entry, "total_custom": len(custom)}
    except TemplateInputError as exc:
        return _invalid_template_input(str(exc))


def get_quest_campaign_templates() -> Dict[str, Any]:
    custom, warning = _load_custom_templates_status()
    return {
        "ok": True,
        "custom_templates_warning": warning,
        "templates": BUILTIN_QUEST_TEMPLATES + custom,
        "npcs": PRESET_NPCS,
        "locations": PRESET_LOCATIONS,
        "items": PRESET_ITEMS,
    }


def instantiate_quest_template(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        return {
            "ok": False,
            "code": "INVALID_TEMPLATE_INPUT",
            "error": "template payload must be an object",
            "message_en": "template payload must be an object",
        }
    # An explicitly requested but unknown template is an error (B15):
    # silently substituting the Wolf template would build the wrong
    # quest.  Only a missing template_id keeps the historic default.
    tid = payload.get("template_id") or "wolf_carpark_box"
    custom, warning = _load_custom_templates_status()
    all_tpls = BUILTIN_QUEST_TEMPLATES + custom
    tpl = next((t for t in all_tpls if t.get("id") == tid), None)
    if tpl is None:
        return {
            "ok": False,
            "code": "TEMPLATE_NOT_FOUND",
            "error": f"Unknown quest template: {tid}",
            "template_id": tid,
            "available_template_ids": [t.get("id") for t in all_tpls],
            "custom_templates_warning": warning,
        }
    return {
        "ok": True,
        "template_id": tid,
        "template": tpl,
    }
