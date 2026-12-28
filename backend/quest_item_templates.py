"""Curated Base-Anomaly quest-item templates and their live mesh lookup.

Extracted from ``quest_item_cloner_service.py``.  Contains the curated
template table and the function that enriches each template with mesh
existence/size metadata under the VFS mount.
"""
from __future__ import annotations

import quest_item_store as _store  # noqa: E402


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
            unpacked_meshes_dir=_store.UNPACKED_MESHES_DIR,
            vfs=vfs,
        )
        src_path = _store.UNPACKED_MESHES_DIR / entry["mesh_rel_posix"]
        entry["mesh_source_path"] = str(src_path)
        entry["mesh_size_bytes"] = src_path.stat().st_size if src_path.is_file() else 0
        entry["grid_size"] = f"{entry['inv_grid_width']}x{entry['inv_grid_height']}"
        templates.append(entry)
        by_id[entry["id"]] = entry

    result = {
        "ok": True,
        "count": len(templates),
        "parent_section": "tch_quest",
        "meshes_root": str(_store.UNPACKED_MESHES_DIR),
        "templates": templates,
        "by_id": by_id,
    }
    # Also expose top-level template keys for direct dict lookup (res["safe_container"], etc.)
    for tid, entry in by_id.items():
        result[tid] = entry
    return result
