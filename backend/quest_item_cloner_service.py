#!/usr/bin/env python3
"""
Anomaly 1.5.3 Studio — Custom Quest-Item Cloner & Gamedata Mesh/LTX/DLTX Bundler Service
Provides:
- Curated 100% Base-Anomaly-compatible quest item templates (:tch_quest) with verified .ogf meshes
- One-click cloning of quest items into LTX ([<section_id>]:tch_quest), DLTX (@[<section_id>]:tch_quest),
  and string-table XML snippets (st_<section_id>_name / st_<section_id>_descr)
- Persistent index storage in index/custom_quest_items.json
- Automatic gamedata bundling (<gamedata_dir>/configs/items/items/items_studio_custom.ltx,
  <gamedata_dir>/configs/mod_system_studio_quest_items.ltx, and physical .ogf copy into <gamedata_dir>/meshes/...)
  so Base-Anomaly players without unpacked db archives never hit a ModelPool crash.
"""
import json
import logging
import math
import re
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

sys.path.insert(0, str(Path(__file__).resolve().parent))
from studio_root import get_studio_root  # noqa: E402
from atomic_io import atomic_copy_file, atomic_write_bytes, atomic_write_text  # noqa: E402
from path_security import PathTraversalError, WriteTargetError, safe_join, sanitize_ltx_value, validate_gamedata_target  # noqa: E402
import project_scope  # noqa: E402

logger = logging.getLogger(__name__)

# Serializes custom_quest_items.json read-modify-write cycles.
_ITEMS_LOCK = threading.RLock()

ROOT = get_studio_root()
UNPACKED_DIR = ROOT / ".studio_cache" / "vfs_mount"
UNPACKED_MESHES_DIR = UNPACKED_DIR / "meshes"
INDEX_DIR = ROOT / "index"
# Legacy aliases: both used to point at phantom tools/_re_index trees;
# there is exactly one store now (index/custom_quest_items.json).
TOOLS_RE_INDEX_DIR = INDEX_DIR
MAIN_RE_INDEX_DIR = INDEX_DIR

CUSTOM_QUEST_ITEMS_PATH = INDEX_DIR / "custom_quest_items.json"
MIRROR_QUEST_ITEMS_PATH = CUSTOM_QUEST_ITEMS_PATH

VANILLA_QUEST_ITEM_TEMPLATES = [
    {
        "id": "safe_container",
        "template_id": "safe_container",
        "parent_section": "tch_quest",
        "vanilla_reference_section": "zat_b33_safe_container",
        "visual": r"dynamics\equipments\quest\safe_container.ogf",
        "mesh_rel_posix": "dynamics/equipments/quest/safe_container.ogf",
        "kind": "i_quest",
        "class": "II_ATTCH",
        "inv_grid_width": 2,
        "inv_grid_height": 2,
        "inv_grid_x": 4,
        "inv_grid_y": 11,
        "default_weight": 6.0,
        "default_cost": 100,
        "label_de": "Gepanzerter Militär-/Transceiver-Koffer (safe_container, 2x2 Grid)",
        "label_en": "Armored Military / Transceiver Case (safe_container, 2x2 Grid)",
        "label_ru": "Бронированный военный кейс / трансивер (safe_container, 2x2)",
        "descr_de": "Schwerer, versiegelter Militär-Container für Transceiver, Schlüsselkarten oder geheime Forschungsproben.",
        "descr_en": "Heavy sealed military container used for transceivers, keycards, or classified research samples.",
        "descr_ru": "Тяжёлый герметичный военный контейнер для трансиверов, ключ-карт или секретных образцов.",
    },
    {
        "id": "box_black",
        "template_id": "box_black",
        "parent_section": "tch_quest",
        "vanilla_reference_section": "jup_b9_blackbox",
        "visual": r"dynamics\equipments\quest\box_black.ogf",
        "mesh_rel_posix": "dynamics/equipments/quest/box_black.ogf",
        "kind": "i_quest",
        "class": "II_ATTCH",
        "inv_grid_width": 2,
        "inv_grid_height": 2,
        "inv_grid_x": 2,
        "inv_grid_y": 11,
        "default_weight": 3.0,
        "default_cost": 500,
        "label_de": "Flugschreiber / Blackbox (box_black, 2x2 Grid)",
        "label_en": "Flight Recorder / Blackbox (box_black, 2x2 Grid)",
        "label_ru": "Бортовой самописец / Чёрный ящик (box_black, 2x2)",
        "descr_de": "Gepanzerter Flugschreiber und Telemetrie-Datenspeicher aus einem abgestürzten Helikopter oder Konvoi.",
        "descr_en": "Armored flight recorder and telemetry data unit recovered from a crashed helicopter or convoy.",
        "descr_ru": "Бронированный бортовой самописец и блок телеметрии с разбившегося вертолёта или конвоя.",
    },
    {
        "id": "box_toolkit_3",
        "template_id": "box_toolkit_3",
        "parent_section": "tch_quest",
        "vanilla_reference_section": "quest_package_1",
        "visual": r"dynamics\equipments\quest\box_toolkit_3.ogf",
        "mesh_rel_posix": "dynamics/equipments/quest/box_toolkit_3.ogf",
        "kind": "i_quest",
        "class": "II_ATTCH",
        "inv_grid_width": 2,
        "inv_grid_height": 2,
        "inv_grid_x": 0,
        "inv_grid_y": 77,
        "default_weight": 5.42,
        "default_cost": 0,
        "label_de": "Schweres Technik-/Werkzeugpaket (box_toolkit_3, 2x2 Grid)",
        "label_en": "Heavy Technical / Toolkit Package (box_toolkit_3, 2x2 Grid)",
        "label_ru": "Тяжёлый технический / инструментальный ящик (box_toolkit_3, 2x2)",
        "descr_de": "Robuste Nachschub- und Werkzeugkiste für Techniker, Kalibrierungsgeräte oder Spezialbauteile.",
        "descr_en": "Heavy-duty supply and toolkit crate containing calibration instruments or specialized components.",
        "descr_ru": "Прочный технический ящик с калибровочными приборами и специальными деталями.",
    },
    {
        "id": "notes_writing_book_2",
        "template_id": "notes_writing_book_2",
        "parent_section": "tch_quest",
        "vanilla_reference_section": "drx_sl_quest_item_1",
        "visual": r"dynamics\equipments\quest\notes_writing_book_2.ogf",
        "mesh_rel_posix": "dynamics/equipments/quest/notes_writing_book_2.ogf",
        "kind": "i_quest",
        "class": "II_ATTCH",
        "inv_grid_width": 2,
        "inv_grid_height": 1,
        "inv_grid_x": 12,
        "inv_grid_y": 15,
        "default_weight": 0.05,
        "default_cost": 0,
        "label_de": "Geheimes Feldtagebuch / Dokumente (notes_writing_book_2, 2x1 Grid)",
        "label_en": "Classified Field Journal / Documents (notes_writing_book_2, 2x1 Grid)",
        "label_ru": "Секретный полевой дневник / Документы (notes_writing_book_2, 2x1)",
        "descr_de": "Handschriftliches Feldtagebuch und Einsatzprotokoll mit Koordinaten, Frequenzcodes und Labornotizen.",
        "descr_en": "Handwritten field journal and operational logbook with coordinates, frequency codes, and lab notes.",
        "descr_ru": "Рукописный полевой журнал с координатами, кодами частот и лабораторными записями.",
    },
    {
        "id": "item_merger",
        "template_id": "item_merger",
        "parent_section": "tch_quest",
        "vanilla_reference_section": "main_story_1_quest_case",
        "visual": r"equipments\item_merger.ogf",
        "mesh_rel_posix": "equipments/item_merger.ogf",
        "kind": "i_quest",
        "class": "II_ATTCH",
        "inv_grid_width": 2,
        "inv_grid_height": 2,
        "inv_grid_x": 2,
        "inv_grid_y": 16,
        "default_weight": 2.5,
        "default_cost": 1000,
        "label_de": "Verschlüsselter Hauptstory-Spezialkoffer (item_merger, 2x2 Grid)",
        "label_en": "Encrypted Main-Story Special Briefcase (item_merger, 2x2 Grid)",
        "label_ru": "Зашифрованный спецкейс сюжетной линии (item_merger, 2x2)",
        "descr_de": "Verschlüsselter diplomatischer Spezialkoffer der Hauptstory mit biometrischer Verriegelung.",
        "descr_en": "Encrypted main-story special briefcase protected by a biometric security lock.",
        "descr_ru": "Зашифрованный специальный кейс основной сюжетной линии с биометрическим замком.",
    },
]


class _PayloadError(ValueError):
    """Structured 400-class validation error for clone payloads."""

    def __init__(self, field: str, message: str):
        super().__init__(f"{field}: {message}")
        self.field = field
        self.message = message


def _sanitize_section_id(raw_id: str) -> str:
    if not isinstance(raw_id, str):
        raw_id = "" if raw_id is None else str(raw_id)
    cleaned = re.sub(r"[^a-zA-Z0-9_]", "_", raw_id.strip()).strip("_").lower()
    if not cleaned:
        cleaned = "custom_quest_item"
    if cleaned[0].isdigit():
        cleaned = f"q_{cleaned}"
    return cleaned


def _pick_field(payload: dict, keys):
    """First present non-empty value from *keys* (old ``or`` semantics)."""
    for key in keys:
        if key not in payload:
            continue
        value = payload[key]
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        return key, value
    return None, None


def _coerce_text(payload: dict, keys, default, *, max_len: int = 4096) -> str:
    if isinstance(keys, str):
        keys = (keys,)
    key, value = _pick_field(payload, keys)
    if value is None:
        return default
    if not isinstance(value, str):
        raise _PayloadError(
            str(key), f"expected a string, got {type(value).__name__}")
    if len(value) > max_len:
        raise _PayloadError(
            str(key), f"string too long (max {max_len} characters)")
    return value


def _coerce_bool(payload: dict, keys, default: bool) -> bool:
    if isinstance(keys, str):
        keys = (keys,)
    key = None
    value = None
    for candidate in keys:
        if candidate in payload and payload[candidate] is not None:
            key, value = candidate, payload[candidate]
            break
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    raise _PayloadError(
        str(key), f"expected a boolean, got {type(value).__name__}")


def _coerce_float(payload: dict, keys, default: float, *,
                  minimum: float, maximum: float) -> float:
    if isinstance(keys, str):
        keys = (keys,)
    key = None
    value = None
    for candidate in keys:
        if candidate in payload:
            key, value = candidate, payload[candidate]
            break
    if value is None:
        return float(default)
    if isinstance(value, bool):
        raise _PayloadError(str(key), "expected a number, got bool")
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        try:
            number = float(value.strip())
        except ValueError:
            raise _PayloadError(str(key), f"not a number: {value!r}") from None
    else:
        raise _PayloadError(
            str(key), f"expected a number, got {type(value).__name__}")
    if not math.isfinite(number):
        raise _PayloadError(str(key), "must be a finite number")
    if number < minimum or number > maximum:
        raise _PayloadError(
            str(key), f"out of range ({minimum}..{maximum}): {number}")
    return number


def _coerce_int(payload: dict, keys, default: int, *,
                minimum: int, maximum: int) -> int:
    if isinstance(keys, str):
        keys = (keys,)
    key = None
    value = None
    for candidate in keys:
        if candidate in payload:
            key, value = candidate, payload[candidate]
            break
    if value is None:
        return int(default)
    if isinstance(value, bool):
        raise _PayloadError(str(key), "expected an integer, got bool")
    if isinstance(value, int):
        number = value
    elif isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            raise _PayloadError(str(key), f"not an integer: {value!r}")
        number = int(value)
    elif isinstance(value, str):
        try:
            number = int(value.strip())
        except ValueError:
            raise _PayloadError(str(key), f"not an integer: {value!r}") from None
    else:
        raise _PayloadError(
            str(key), f"expected an integer, got {type(value).__name__}")
    if number < minimum or number > maximum:
        raise _PayloadError(
            str(key), f"out of range ({minimum}..{maximum}): {number}")
    return number


def _load_stored_items_status():
    """(items, warning, unrecoverable).  Paket AT: a corrupt store
    read as "no custom items" (log only); the next clone/delete
    then overwrote it with just the new/remaining items and
    claimed success.  A readable mirror recovers with a warning;
    with no readable copy, writes refuse instead of overwriting."""
    seen = []
    for path in (CUSTOM_QUEST_ITEMS_PATH, MIRROR_QUEST_ITEMS_PATH):
        if path not in seen:
            seen.append(path)
    corrupt = []
    for path in seen:
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("items"), list):
                items = data["items"]
            elif isinstance(data, list):
                items = data
            else:
                raise ValueError(
                    "custom quest items file has no items list")
        except Exception as exc:
            logger.warning(
                "Stored quest items %s unreadable", path, exc_info=True
            )
            corrupt.append(f"{path.name} ({type(exc).__name__}: {exc})")
            continue
        if corrupt:
            return items, (
                "custom quest items store corrupt: "
                + "; ".join(corrupt)
                + f"; recovered {len(items)} item(s) from {path.name}"), False
        return items, None, False
    if corrupt:
        return [], (
            "custom quest items store corrupt: " + "; ".join(corrupt)
            + "; saved items are not shown and clone/delete/bundle "
            "are refused until the file is fixed or removed"), True
    return [], None, False


def _load_stored_items() -> list:
    return _load_stored_items_status()[0]


def _save_stored_items(items: list) -> str:
    TOOLS_RE_INDEX_DIR.mkdir(parents=True, exist_ok=True)
    MAIN_RE_INDEX_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "count": len(items),
        "items": items,
    }
    serialized = json.dumps(payload, indent=2, ensure_ascii=False)
    atomic_write_text(CUSTOM_QUEST_ITEMS_PATH, serialized, encoding="utf-8", backup=True)
    try:
        if MIRROR_QUEST_ITEMS_PATH != CUSTOM_QUEST_ITEMS_PATH:
            atomic_write_text(MIRROR_QUEST_ITEMS_PATH, serialized, encoding="utf-8")
    except Exception:
        logger.warning(
            "Could not mirror quest items to %s",
            MIRROR_QUEST_ITEMS_PATH, exc_info=True,
        )
    return str(CUSTOM_QUEST_ITEMS_PATH)


def get_vanilla_quest_item_templates() -> dict:
    """
    Returns curated 100% Base-Anomaly-compatible quest item templates (:tch_quest)
    with live mesh existence verification under .studio_cache/vfs_mount/meshes/.
    Accessible via res["templates"], res["by_id"][tid], or directly via res[tid].
    """
    templates = []
    by_id = {}
    for tpl in VANILLA_QUEST_ITEM_TEMPLATES:
        entry = dict(tpl)
        import mesh_vfs_resolve
        try:
            import db0_vfs
            vfs = db0_vfs.get_global_vfs()
        except Exception:
            vfs = None
        _, entry["mesh_exists"] = mesh_vfs_resolve.mesh_exists_anywhere(
            entry["mesh_rel_posix"],
            unpacked_meshes_dir=UNPACKED_MESHES_DIR,
            vfs=vfs,
        )
        src_path = UNPACKED_MESHES_DIR / entry["mesh_rel_posix"]
        entry["mesh_source_path"] = str(src_path)
        entry["mesh_size_bytes"] = src_path.stat().st_size if src_path.is_file() else 0
        entry["grid_size"] = f"{entry['inv_grid_width']}x{entry['inv_grid_height']}"
        templates.append(entry)
        by_id[entry["id"]] = entry

    result = {
        "ok": True,
        "count": len(templates),
        "parent_section": "tch_quest",
        "meshes_root": str(UNPACKED_MESHES_DIR),
        "templates": templates,
        "by_id": by_id,
    }
    # Also expose top-level template keys for direct dict lookup (res["safe_container"], etc.)
    for tid, entry in by_id.items():
        result[tid] = entry
    return result


def _render_item_ltx_block(item: dict) -> str:
    sec = _sanitize_section_id(str(item["section_id"]))
    parent = _sanitize_section_id(str(item.get("parent_section", "tch_quest")))
    quest_flag = "true" if item.get("quest_item", True) else "false"
    trade_flag = "true" if item.get("can_trade", False) else "false"
    lines = [
        f"; --- Custom Quest Item: {sanitize_ltx_value(item.get('name_en') or sec)} (Template: {sanitize_ltx_value(item.get('template_id'))}) ---",
        f"[{sec}]:{parent}",
        f'$spawn                                   = "quest_items\\{sec}"',
        f"kind                                     = {sanitize_ltx_value(item.get('kind', 'i_quest'))}",
        f"visual                                   = {sanitize_ltx_value(item['visual'])}",
        f"story_id                                 = {sanitize_ltx_value(item.get('story_id', sec))}",
        f"quest_item                               = {quest_flag}",
        f"can_trade                                = {trade_flag}",
        f"inv_weight                               = {float(item.get('weight', 1.0)):.2f}",
        f"cost                                     = {int(item.get('cost', 0))}",
        f"inv_grid_width                           = {int(item['inv_grid_width'])}",
        f"inv_grid_height                          = {int(item['inv_grid_height'])}",
        f"inv_grid_x                               = {int(item['inv_grid_x'])}",
        f"inv_grid_y                               = {int(item['inv_grid_y'])}",
        f"inv_name                                 = {sanitize_ltx_value(item['inv_name'])}",
        f"inv_name_short                           = {sanitize_ltx_value(item['inv_name_short'])}",
        f"description                              = {sanitize_ltx_value(item['description'])}",
    ]
    return "\n".join(lines)


def _render_item_dltx_block(item: dict) -> str:
    sec = _sanitize_section_id(str(item["section_id"]))
    parent = _sanitize_section_id(str(item.get("parent_section", "tch_quest")))
    quest_flag = "true" if item.get("quest_item", True) else "false"
    trade_flag = "true" if item.get("can_trade", False) else "false"
    lines = [
        f"; --- DLTX Override/Autoload for [{sec}] ---",
        f"![{sec}]",
        f"@[{sec}]:{parent}",
        f'$spawn                                   = "quest_items\\{sec}"',
        f"kind                                     = {sanitize_ltx_value(item.get('kind', 'i_quest'))}",
        f"visual                                   = {sanitize_ltx_value(item['visual'])}",
        f"story_id                                 = {sanitize_ltx_value(item.get('story_id', sec))}",
        f"quest_item                               = {quest_flag}",
        f"can_trade                                = {trade_flag}",
        f"inv_weight                               = {float(item.get('weight', 1.0)):.2f}",
        f"cost                                     = {int(item.get('cost', 0))}",
        f"inv_grid_width                           = {int(item['inv_grid_width'])}",
        f"inv_grid_height                          = {int(item['inv_grid_height'])}",
        f"inv_grid_x                               = {int(item['inv_grid_x'])}",
        f"inv_grid_y                               = {int(item['inv_grid_y'])}",
        f"inv_name                                 = {sanitize_ltx_value(item['inv_name'])}",
        f"inv_name_short                           = {sanitize_ltx_value(item['inv_name_short'])}",
        f"description                              = {sanitize_ltx_value(item['description'])}",
    ]
    return "\n".join(lines)


def _render_item_string_xml(item: dict, lang: str = "eng") -> str:
    if lang == "rus":
        title = item.get("name_ru") or item.get("name_en") or item["section_id"]
        descr = item.get("descr_ru") or item.get("descr_en") or ""
    elif lang == "ger" or lang == "de":
        title = item.get("name_de") or item.get("name_en") or item["section_id"]
        descr = item.get("descr_de") or item.get("descr_en") or ""
    else:
        title = item.get("name_en") or item.get("name_de") or item["section_id"]
        descr = item.get("descr_en") or item.get("descr_de") or ""
    return (
        f'  <string id="{xml_escape(str(item["inv_name"]), {chr(34): "&quot;"})}">\n'
        f"    <text>{xml_escape(str(title))}</text>\n"
        f"  </string>\n"
        f'  <string id="{xml_escape(str(item["description"]), {chr(34): "&quot;"})}">\n'
        f"    <text>{xml_escape(str(descr))}</text>\n"
        f"  </string>"
    )


def clone_quest_item_to_ltx(payload: dict) -> dict:
    """
    Clones a custom quest item from one of the 5 verified Base-Anomaly templates (:tch_quest),
    generates its LTX block, DLTX block, and string-table XML snippets, persists it in
    index/custom_quest_items.json, and optionally bundles into gamedata_dir.
    """
    if not isinstance(payload, dict):
        return {"ok": False, "code": "INVALID_INPUT",
                "error": "payload must be a dict"}

    try:
        raw_sec = None
        sec_key = "section_id"
        for key in ("section_id", "id", "section"):
            if key in payload and payload[key] is not None:
                raw_sec = payload[key]
                sec_key = key
                break
        if raw_sec is None or (isinstance(raw_sec, str)
                               and not raw_sec.strip()):
            return {"ok": False, "code": "INVALID_INPUT",
                    "field": "section_id",
                    "error": "section_id is required"}
        if not isinstance(raw_sec, str):
            raise _PayloadError(
                sec_key,
                f"expected a string, got {type(raw_sec).__name__}")
        section_id = _sanitize_section_id(raw_sec)

        templates_info = get_vanilla_quest_item_templates()
        by_id = templates_info["by_id"]
        template_id = _coerce_text(
            payload, ("template_id", "template"), "safe_container",
            max_len=128).strip()
        if not template_id:
            template_id = "safe_container"
        if template_id == "pda_quest":
            template_id = "safe_container"
        if template_id not in by_id:
            return {
                "ok": False,
                "code": "INVALID_INPUT",
                "field": "template_id",
                "error": f"Unknown template_id '{template_id}'. Valid templates: {list(by_id.keys())}",
            }

        tpl = by_id[template_id]

        name_en = _coerce_text(
            payload, ("name_en", "title_en", "title", "name"),
            tpl["label_en"])
        name_de = _coerce_text(
            payload, ("name_de", "title_de"), name_en)
        name_ru = _coerce_text(
            payload, ("name_ru", "title_ru"), name_en)

        descr_en = _coerce_text(
            payload,
            ("descr_en", "description_en", "description", "descr"),
            tpl["descr_en"])
        descr_de = _coerce_text(
            payload, ("descr_de", "description_de"), descr_en)
        descr_ru = _coerce_text(
            payload, ("descr_ru", "description_ru"), descr_en)

        weight = _coerce_float(
            payload, ("weight", "inv_weight"), tpl["default_weight"],
            minimum=0.0, maximum=1_000_000.0)
        cost = _coerce_int(
            payload, "cost", tpl["default_cost"],
            minimum=0, maximum=1_000_000_000)
        inv_grid_width = _coerce_int(
            payload, "inv_grid_width", tpl["inv_grid_width"],
            minimum=1, maximum=64)
        inv_grid_height = _coerce_int(
            payload, "inv_grid_height", tpl["inv_grid_height"],
            minimum=1, maximum=64)
        inv_grid_x = _coerce_int(
            payload, "inv_grid_x", tpl["inv_grid_x"],
            minimum=0, maximum=64)
        inv_grid_y = _coerce_int(
            payload, "inv_grid_y", tpl["inv_grid_y"],
            minimum=0, maximum=64)

        story_id = _sanitize_section_id(
            _coerce_text(payload, "story_id", section_id, max_len=128))
        quest_item = _coerce_bool(payload, "quest_item", True)
        can_trade = _coerce_bool(payload, "can_trade", False)

        inv_name = _coerce_text(
            payload, "inv_name", f"st_{section_id}_name", max_len=256)
        inv_name_short = _coerce_text(
            payload, "inv_name_short", inv_name, max_len=256)
        description_id = _coerce_text(
            payload, "description_id", f"st_{section_id}_descr",
            max_len=256)
        parent_section = _sanitize_section_id(_coerce_text(
            payload, "parent_section", tpl["parent_section"], max_len=128))
    except _PayloadError as exc:
        return {
            "ok": False,
            "code": "INVALID_INPUT",
            "field": exc.field,
            "error": str(exc),
        }

    item_record = {
        "section_id": section_id,
        "template_id": template_id,
        "parent_section": parent_section,
        "visual": tpl["visual"],
        "mesh_rel_posix": tpl["mesh_rel_posix"],
        "mesh_source_path": tpl["mesh_source_path"],
        "mesh_exists": tpl["mesh_exists"],
        "kind": tpl.get("kind", "i_quest"),
        "story_id": story_id,
        "quest_item": quest_item,
        "can_trade": can_trade,
        "weight": round(weight, 3),
        "cost": cost,
        "inv_grid_width": inv_grid_width,
        "inv_grid_height": inv_grid_height,
        "inv_grid_x": inv_grid_x,
        "inv_grid_y": inv_grid_y,
        "inv_name": inv_name,
        "inv_name_short": inv_name_short,
        "description": description_id,
        "name_en": name_en,
        "name_de": name_de,
        "name_ru": name_ru,
        "descr_en": descr_en,
        "descr_de": descr_de,
        "descr_ru": descr_ru,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    ltx_block = _render_item_ltx_block(item_record)
    dltx_block = _render_item_dltx_block(item_record)
    xml_snippet_en = _render_item_string_xml(item_record, "eng")
    xml_snippet_ru = _render_item_string_xml(item_record, "rus")

    item_record["ltx_block"] = ltx_block
    item_record["dltx_block"] = dltx_block
    item_record["string_xml_en"] = xml_snippet_en
    item_record["string_xml_ru"] = xml_snippet_ru

    active_project = project_scope.active_project_id()
    item_record[project_scope.PROJECT_TAG] = active_project
    with _ITEMS_LOCK:
        items, store_warning, store_corrupt = _load_stored_items_status()
        if store_corrupt:
            return {"ok": False, "code": "CUSTOM_QUEST_ITEMS_CORRUPT",
                    "error": store_warning + "; nothing was cloned"}
        if any(isinstance(it, dict)
               and project_scope.entry_project(it) is None for it in items):
            project_scope.backup_before_migration(CUSTOM_QUEST_ITEMS_PATH)
            project_scope.migrate_legacy_entries(items, active_project)
        replaced = False
        for idx, existing in enumerate(items):
            if not isinstance(existing, dict):
                continue
            if (existing.get("section_id") == section_id
                    and project_scope.entry_project(existing) == active_project):
                items[idx] = item_record
                replaced = True
                break
        if not replaced:
            items.append(item_record)
        index_path = _save_stored_items(items)
        scoped_for_bundle = [
            it for it in project_scope.scoped_list(items, active_project)
            if isinstance(it, dict)
        ]

    bundle_result = None
    gamedata_dir = payload.get("gamedata_dir")
    if gamedata_dir:
        bundle_result = bundle_quest_items_into_gamedata(
            gamedata_dir, items=scoped_for_bundle,
            project_id=active_project)

    return {
        "ok": True,
        "section_id": section_id,
        "template_id": template_id,
        "parent_section": item_record["parent_section"],
        "visual": item_record["visual"],
        "mesh_exists": item_record["mesh_exists"],
        "replaced": replaced,
        "item": item_record,
        "ltx_block": ltx_block,
        "dltx_block": dltx_block,
        "string_xml_en": xml_snippet_en,
        "string_xml_ru": xml_snippet_ru,
        "index_path": index_path,
        "store_warning": store_warning,
        "total_custom_items": len(items),
        "bundle": bundle_result,
    }


def bundle_quest_items_into_gamedata(
    gamedata_dir,
    items: list = None,
    *,
    project_id: str = None,
) -> dict:
    """
    Writes all cloned quest items into:
      1. <gamedata_dir>/configs/items/items/items_studio_custom.ltx
      2. <gamedata_dir>/configs/mod_system_studio_quest_items.ltx (DLTX autoload)
    And copies each item's .ogf mesh from .studio_cache/vfs_mount/meshes/<mesh_rel_posix>
    to <gamedata_dir>/meshes/<mesh_rel_posix> to guarantee 100% crash-free loading in Base Anomaly 1.5.3.
    """
    active_project = (project_id if project_id is not None
                      else project_scope.active_project_id())
    try:
        gd_path = validate_gamedata_target(
            gamedata_dir, root=ROOT, project=active_project,
            purpose="quest item bundle gamedata_dir")
    except WriteTargetError as exc:
        return {"ok": False, "code": "WRITE_TARGET_REJECTED",
                "error": str(exc), "gamedata_dir": str(gamedata_dir),
                "item_count": 0, "copied_meshes": [], "missing_meshes": []}
    if items is None:
        stored, store_warning, store_corrupt = _load_stored_items_status()
        if store_corrupt:
            return {"ok": False, "code": "CUSTOM_QUEST_ITEMS_CORRUPT",
                    "error": store_warning + "; nothing was bundled",
                    "gamedata_dir": str(gd_path), "item_count": 0,
                    "copied_meshes": [], "missing_meshes": []}
        raw_items = stored
    else:
        if isinstance(items, (list, tuple)):
            raw_items = list(items)
        else:
            return {"ok": False, "code": "INVALID_INPUT",
                    "field": "items",
                    "error": "items must be a list",
                    "gamedata_dir": str(gd_path), "item_count": 0,
                    "copied_meshes": [], "missing_meshes": []}
    # Always scope to the bundle's project, even when an explicit list
    # is passed (M-6): another project's items must never leak into this
    # gamedata tree.
    items = [
        it for it in project_scope.scoped_list(raw_items, active_project)
        if isinstance(it, dict)
    ]

    ltx_dir = gd_path / "configs" / "items" / "items"
    dltx_dir = gd_path / "configs"
    ltx_dir.mkdir(parents=True, exist_ok=True)
    dltx_dir.mkdir(parents=True, exist_ok=True)

    ltx_path = ltx_dir / "items_studio_custom.ltx"
    dltx_path = dltx_dir / "mod_system_studio_quest_items.ltx"

    header_comment = [
        "; =============================================================================",
        "; Anomaly 1.5.3 Studio — Custom Quest Items (Auto-Generated)",
        "; All items inherit from [tch_quest] and bundle their .ogf meshes in gamedata/meshes/",
        "; =============================================================================",
        "",
    ]

    ltx_sections = list(header_comment)
    dltx_sections = list(header_comment)
    copied_meshes = []
    missing_meshes = []

    for item in items:
        ltx_sections.append(item.get("ltx_block") or _render_item_ltx_block(item))
        ltx_sections.append("")
        dltx_sections.append(item.get("dltx_block") or _render_item_dltx_block(item))
        dltx_sections.append("")

        mesh_rel = (item.get("mesh_rel_posix") or item.get("visual", "")).replace("\\", "/").lstrip("/")
        if mesh_rel:
            try:
                src_mesh = safe_join(UNPACKED_MESHES_DIR, mesh_rel)
                dst_mesh = safe_join(gd_path / "meshes", mesh_rel)
            except PathTraversalError:
                logger.warning(
                    "Skipping quest item mesh escaping meshes dir: %r", mesh_rel
                )
                missing_meshes.append({
                    "section_id": item.get("section_id"),
                    "mesh_rel": mesh_rel,
                    "expected_source": "rejected: path traversal",
                })
                continue
            if src_mesh.is_file():
                atomic_copy_file(src_mesh, dst_mesh)
                copied_meshes.append({
                    "section_id": item.get("section_id"),
                    "mesh_rel": mesh_rel,
                    "source": str(src_mesh),
                    "destination": str(dst_mesh),
                    "bytes": dst_mesh.stat().st_size,
                })
            else:
                missing_meshes.append({
                    "section_id": item.get("section_id"),
                    "mesh_rel": mesh_rel,
                    "expected_source": str(src_mesh),
                })

    ltx_content = "\n".join(ltx_sections)
    dltx_content = "\n".join(dltx_sections)

    atomic_write_bytes(ltx_path, ltx_content.encode("cp1251", "replace"))
    atomic_write_bytes(dltx_path, dltx_content.encode("cp1251", "replace"))
    try:
        import config_index_service as _ci
        _ci.clear_cache()
    except Exception:
        logger.warning(
            "Could not clear config index after quest-item bundle",
            exc_info=True)

    return {
        "ok": len(missing_meshes) == 0,
        "gamedata_dir": str(gd_path),
        "ltx_path": str(ltx_path),
        "dltx_path": str(dltx_path),
        "item_count": len(items),
        "copied_meshes": copied_meshes,
        "missing_meshes": missing_meshes,
        "items": items,
    }


def list_custom_quest_items() -> dict:
    """Returns the active project's custom quest items + templates."""
    stored, store_warning, _corrupt = _load_stored_items_status()
    items = project_scope.scoped_list(
        stored, project_scope.active_project_id())
    return {
        "ok": True,
        "store_warning": store_warning,
        "count": len(items),
        "index_path": str(CUSTOM_QUEST_ITEMS_PATH),
        "items": items,
        "templates": get_vanilla_quest_item_templates()["templates"],
    }


def delete_custom_quest_item(section_id: str) -> dict:
    """Deletes a custom quest item by section_id from custom_quest_items.json."""
    target = _sanitize_section_id(section_id)
    with _ITEMS_LOCK:
        items, store_warning, store_corrupt = _load_stored_items_status()
        if store_corrupt:
            return {"ok": False, "code": "CUSTOM_QUEST_ITEMS_CORRUPT",
                    "error": store_warning + "; nothing was deleted",
                    "deleted": False, "removed_count": 0,
                    "section_id": target}
        active = project_scope.active_project_id()
        filtered = [
            it for it in items
            if not (isinstance(it, dict)
                    and it.get("section_id") == target
                    and project_scope.belongs_to(it, active))
        ]
        removed = len(items) - len(filtered)
        index_path = _save_stored_items(filtered)
    return {
        "ok": True,
        "deleted": removed > 0,
        "removed_count": removed,
        "section_id": target,
        "remaining_count": len(filtered),
        "index_path": index_path,
    }
