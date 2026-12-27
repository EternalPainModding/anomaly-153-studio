#!/usr/bin/env python3
"""Builders for the verified spawn catalog sections.

Turns resolved LTX sections, labels, and mesh checks into the
stalker, mutant, and quest/loot item entries served by the catalog.
"""
from __future__ import annotations

import logging
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
from spawn_catalog_defs import (  # noqa: E402
    FACTION_LABELS,
    MESHES_DIR,
    MUTANT_SPECIES_LABELS,
    REQUIRED_MUTANT_SECTIONS,
    REQUIRED_STALKER_SECTIONS,
    SUBCATEGORY_DE_LABELS,
    TIER_LABELS,
)
from spawn_catalog_parser import verify_mesh_exists  # noqa: E402

logger = logging.getLogger(__name__)

def _build_stalker_sections(
    resolved_ltx: Dict[str, Dict[str, str]],
    parents_map: Dict[str, List[str]],
    source_map: Dict[str, str],
    profile_to_class: Dict[str, str],
    class_to_visuals: Dict[str, List[str]],
    class_to_xml: Dict[str, str],
    meshes_dir: Path = MESHES_DIR,
) -> List[Dict[str, Any]]:
    stalker_entries: List[Dict[str, Any]] = []
    seen_sections: set[str] = set()

    def _make_stalker_entry(
        sec_name: str,
        canonical_sec: str,
        faction_key: Optional[str] = None,
        tier_override: Optional[int] = None,
    ) -> Optional[Dict[str, Any]]:
        kv = resolved_ltx.get(canonical_sec)
        if not kv:
            return None
        char_prof = kv.get("character_profile", canonical_sec).strip()
        prof_cls = profile_to_class.get(char_prof, char_prof)
        verified_visuals = list(class_to_visuals.get(prof_cls, []) or class_to_visuals.get(char_prof, []))

        ltx_vis_raw = kv.get("visual", r"actors\stalker_hero\stalker_hero_1.ogf")
        ltx_vis_norm, ltx_vis_ok = verify_mesh_exists(ltx_vis_raw, meshes_dir)

        primary_visual = verified_visuals[0] if verified_visuals else (ltx_vis_norm if ltx_vis_ok else "")
        if not primary_visual:
            return None
        primary_visual, mesh_ok = verify_mesh_exists(primary_visual, meshes_dir)
        if not mesh_ok:
            return None

        corpse_raw = kv.get("corpse_visual", r"dynamics\equipments\item_rukzak.ogf")
        corpse_norm, corpse_ok = verify_mesh_exists(corpse_raw, meshes_dir)

        community = kv.get("community", faction_key or "stalker").strip()
        spec_rank = kv.get("spec_rank", "novice").strip()
        faction = faction_key or ("dolg" if community == "dolg" else community)

        tier = tier_override
        if tier is None:
            m_tier = re.search(r"_(\d+)$", sec_name)
            tier = int(m_tier.group(1)) if m_tier else 0

        fac_lbl = FACTION_LABELS.get(faction, FACTION_LABELS.get(community, {"de": faction, "en": faction, "ru": faction}))
        tier_lbl = TIER_LABELS.get(tier, {"de": f"Spezial ({spec_rank})", "en": f"Special ({spec_rank})", "ru": f"Спец ({spec_rank})"})

        role_suffix = ""
        for role_k, role_de, role_en, role_ru in [
            ("_trader", "Händler", "Trader", "Торговец"),
            ("_mechanic", "Techniker", "Mechanic", "Техник"),
            ("_medic", "Sanitäter", "Medic", "Медик"),
            ("_barman", "Barkeeper", "Barman", "Бармен"),
            ("_sniper", "Scharfschütze", "Sniper", "Снайпер"),
            ("_dead", "Leiche / Gefallener", "Corpse / Dead", "Погибший"),
        ]:
            if sec_name.endswith(role_k):
                tier_lbl = {"de": role_de, "en": role_en, "ru": role_ru}
                role_suffix = role_k.lstrip("_")
                break

        src_file = source_map.get(canonical_sec, "creatures/spawn_sections_general.ltx")
        xml_file = class_to_xml.get(prof_cls, class_to_xml.get(char_prof, "gameplay/character_desc_general.xml"))

        entry: Dict[str, Any] = {
            "section": sec_name,
            "canonical_section": canonical_sec,
            "category": "stalker_sections",
            "sub_category": "stalker",
            "faction": faction,
            "community": community,
            "spec_rank": spec_rank,
            "tier": tier,
            "role": role_suffix or f"tier_{tier}",
            "parent_section": (parents_map.get(canonical_sec) or ["stalker"])[0],
            "character_profile": char_prof,
            "visual": primary_visual,
            "visual_ltx": primary_visual[:-4].replace("/", "\\"),
            "fallback_visual": ltx_vis_norm if ltx_vis_ok else primary_visual,
            "profile_visuals": verified_visuals[:12] if verified_visuals else [primary_visual],
            "profile_visuals_count": len(verified_visuals) if verified_visuals else 1,
            "corpse_visual": corpse_norm if corpse_ok else "",
            "mesh_exists": True,
            "source_file": src_file,
            "profile_xml": xml_file,
            "label_de": f"{fac_lbl['de']} — {tier_lbl['de']} [{sec_name}]",
            "label_en": f"{fac_lbl['en']} — {tier_lbl['en']} [{sec_name}]",
            "label_ru": f"{fac_lbl['ru']} — {tier_lbl['ru']} [{sec_name}]",
            "name_de": f"{fac_lbl['de']} ({tier_lbl['de']})",
            "name_en": f"{fac_lbl['en']} ({tier_lbl['en']})",
            "name_ru": f"{fac_lbl['ru']} ({tier_lbl['ru']})",
        }
        return entry

    # 1. Required 38 faction tier sections first
    for req_sec, canon_sec, fac_key, tier_num in REQUIRED_STALKER_SECTIONS:
        entry = _make_stalker_entry(req_sec, canon_sec, fac_key, tier_num)
        if entry:
            stalker_entries.append(entry)
            seen_sections.add(req_sec)

    # 2. Additional verified sim_default_* sections from spawn_sections_general.ltx
    for sec_name, src_file in sorted(source_map.items()):
        if sec_name in seen_sections:
            continue
        if not sec_name.startswith("sim_default_"):
            continue
        if src_file != "creatures/spawn_sections_general.ltx":
            continue
        entry = _make_stalker_entry(sec_name, sec_name)
        if entry:
            stalker_entries.append(entry)
            seen_sections.add(sec_name)

    return stalker_entries

def _build_mutant_sections(
    resolved_ltx: Dict[str, Dict[str, str]],
    parents_map: Dict[str, List[str]],
    source_map: Dict[str, str],
    en_st: Dict[str, str],
    ru_st: Dict[str, str],
    meshes_dir: Path = MESHES_DIR,
) -> List[Dict[str, Any]]:
    mutant_entries: List[Dict[str, Any]] = []
    seen_sections: set[str] = set()

    def _make_mutant_entry(
        sec_name: str,
        canonical_sec: str,
        custom_labels: Optional[Dict[str, str]] = None,
    ) -> Optional[Dict[str, Any]]:
        kv = resolved_ltx.get(canonical_sec)
        if not kv:
            return None
        vis_raw = kv.get("visual", "")
        vis_norm, vis_ok = verify_mesh_exists(vis_raw, meshes_dir)
        if not vis_ok:
            return None

        corpse_raw = kv.get("corpse_visual", "")
        corpse_norm, corpse_ok = verify_mesh_exists(corpse_raw, meshes_dir)

        species = (
            (custom_labels or {}).get("species")
            or kv.get("species")
            or kv.get("community")
            or canonical_sec.split("_")[0]
        ).strip()
        spec_rank = kv.get("spec_rank", "normal").strip()
        cls_name = kv.get("class", "SM_MONST").strip()
        try:
            rank_val = int(float(kv.get("rank", "1") or 1))
        except ValueError:
            rank_val = 1

        sp_lbl = MUTANT_SPECIES_LABELS.get(
            species,
            {
                "de": species.replace("_", " ").title(),
                "en": species.replace("_", " ").title(),
                "ru": ru_st.get(f"enc_mutant_{species}", species.replace("_", " ").title()),
            },
        )
        rank_de = {"weak": "Schwach", "normal": "Normal", "strong": "Stark"}.get(spec_rank, spec_rank.title())
        rank_en = {"weak": "Weak", "normal": "Normal", "strong": "Strong"}.get(spec_rank, spec_rank.title())
        rank_ru = {"weak": "Слабый", "normal": "Обычный", "strong": "Сильный"}.get(spec_rank, spec_rank)

        name_de = (custom_labels or {}).get("de") or f"{sp_lbl['de']} ({rank_de})"
        name_en = (custom_labels or {}).get("en") or f"{sp_lbl['en']} ({rank_en})"
        name_ru = (custom_labels or {}).get("ru") or f"{sp_lbl['ru']} ({rank_ru})"

        src_file = source_map.get(canonical_sec, "creatures/monsters.ltx")
        return {
            "section": sec_name,
            "canonical_section": canonical_sec,
            "category": "mutant_sections",
            "sub_category": "mutant",
            "species": species,
            "kind": cls_name,
            "class": cls_name,
            "community": kv.get("community", species).strip(),
            "spec_rank": spec_rank,
            "rank": rank_val,
            "parent_section": (parents_map.get(canonical_sec) or ["monster_base"])[0],
            "visual": vis_norm,
            "visual_ltx": vis_norm[:-4].replace("/", "\\"),
            "corpse_visual": corpse_norm if corpse_ok else "",
            "corpse_mesh_exists": corpse_ok,
            "mesh_exists": True,
            "icon": kv.get("icon", ""),
            "source_file": src_file,
            "label_de": f"{name_de} [{sec_name}]",
            "label_en": f"{name_en} [{sec_name}]",
            "label_ru": f"{name_ru} [{sec_name}]",
            "name_de": name_de,
            "name_en": name_en,
            "name_ru": name_ru,
        }

    # 1. Place the 8 required mutant sections front and center
    for req_sec, canon_sec, lbl_info in REQUIRED_MUTANT_SECTIONS:
        entry = _make_mutant_entry(req_sec, canon_sec, lbl_info)
        if entry:
            mutant_entries.append(entry)
            seen_sections.add(req_sec)

    # 2. Scan remaining standard mutant sections in creatures/m_*.ltx
    skip_files = {
        "creatures/m_stalker.ltx",
        "creatures/m_stalker_monolith.ltx",
        "creatures/m_stalker_zombied.ltx",
        "creatures/m_person.ltx",
        "creatures/m_phantom.ltx",
        "creatures/m_crow.ltx",
    }
    for sec_name, src_file in sorted(source_map.items()):
        if sec_name in seen_sections:
            continue
        if not src_file.startswith("creatures/m_") or src_file in skip_files:
            continue
        if sec_name.endswith("_e") or "critical_wound" in sec_name or "step_params" in sec_name:
            continue
        kv = resolved_ltx.get(sec_name, {})
        if not kv.get("visual"):
            continue
        if not kv.get("class", "").startswith("SM_"):
            continue
        entry = _make_mutant_entry(sec_name, sec_name)
        if entry:
            mutant_entries.append(entry)
            seen_sections.add(sec_name)

    return mutant_entries

def _classify_item_subcategory(sec_name: str, kv: Dict[str, str], src_file: str) -> Optional[str]:
    """Classifies an item/weapon/container section from `configs/items/` into a clean `sub_category`."""
    cls_val = kv.get("class", "").strip()
    kind_val = kv.get("kind", "").strip().lower()
    quest_flag = kv.get("quest_item", "false").strip().lower() == "true"

    if cls_val in ("S_INVBOX", "O_INVBOX") or sec_name in (
        "inventory_box",
        "hidden_box",
        "inv_backpack",
        "inv_actor_backpack",
        "inv_backpack_fake",
    ):
        return "container"
    if src_file.startswith("items/items/items_container_"):
        # Base container items (af_aac, af_aam, af_iam, af_llmc)
        if sec_name in ("af_aac", "af_aam", "af_iam", "af_llmc"):
            return "container"
        return None  # Skip per-artefact container permutation sections
    if src_file == "items/items/items_quest.ltx" or kind_val == "i_quest" or quest_flag:
        return "quest_item"
    if src_file == "items/items/items_medical.ltx" or kind_val == "i_medical":
        return "medkit"
    if src_file.startswith("items/weapons/"):
        if src_file == "items/weapons/weapon_ammo.ltx" or cls_val.startswith("AMMO"):
            return "ammo"
        if src_file in ("items/weapons/weapon_addons.ltx", "items/weapons/weapon_scopes.ltx", "items/weapons/weapon_silencers.ltx"):
            return "weapon_addon"
        if cls_val.startswith("WP_") or cls_val.startswith("G_") or sec_name.startswith("wpn_"):
            # Skip sight permutation variants (e.g. wpn_ak74_ac10632) to keep catalog clean and fast,
            # while keeping all primary weapon sections defined at top of w_*.ltx
            return "weapon"
        return None
    if src_file.startswith("items/items/items_artefacts"):
        return "artefact"
    if src_file == "items/items/items_devices.ltx" or kind_val in ("i_device", "i_kit"):
        return "device"
    if src_file.startswith("items/outfits/"):
        return "outfit"
    if src_file in ("items/items/items_food.ltx", "items/items/items_drink.ltx", "items/items/items_drugs.ltx"):
        return "consumable"
    if src_file in ("items/items/items_tools.ltx", "items/items/items_repair.ltx"):
        return "tool"
    if src_file.startswith("items/items/items_explosives"):
        return "explosive"
    return None

def _build_quest_and_loot_items(
    resolved_ltx: Dict[str, Dict[str, str]],
    parents_map: Dict[str, List[str]],
    source_map: Dict[str, str],
    en_st: Dict[str, str],
    ru_st: Dict[str, str],
    meshes_dir: Path = MESHES_DIR,
) -> List[Dict[str, Any]]:
    items_list: List[Dict[str, Any]] = []
    seen_sections: set[str] = set()

    # Priority sections to feature at the top of quest_and_loot_items
    priority_sections = [
        # Containers / Stashes
        "inventory_box",
        "hidden_box",
        "inv_backpack",
        "inv_actor_backpack",
        "af_aac",
        "af_aam",
        "af_iam",
        "af_llmc",
        # Quest items
        "zat_b33_safe_container",
        "jup_b9_blackbox",
        "quest_package_1",
        "drx_sl_quest_item_1",
        "main_story_1_quest_case",
        "broken_pda",
        "jup_b10_ufo_memory",
        "jup_b209_monster_scanner",
        "pri_a19_lab_x16_info",
        "val_key_to_underground",
        # Medkits & Medical
        "medkit",
        "medkit_army",
        "medkit_scientic",
        "bandage",
        "jgut",
        "stimpack",
        "stimpack_army",
        "stimpack_scientic",
        "survival_kit",
        "rebirth",
        "morphine",
        "adrenalin",
        # Weapons
        "wpn_pm",
        "wpn_fort",
        "wpn_beretta",
        "wpn_colt1911",
        "wpn_usp",
        "wpn_desert_eagle",
        "wpn_bm16",
        "wpn_toz34",
        "wpn_wincheaster1300",
        "wpn_spas12",
        "wpn_saiga12s",
        "wpn_protecta",
        "wpn_mp5",
        "wpn_bizon",
        "wpn_p90",
        "wpn_ak74u",
        "wpn_ak74",
        "wpn_ak74m",
        "wpn_abakan",
        "wpn_groza",
        "wpn_val",
        "wpn_vintorez",
        "wpn_lr300",
        "wpn_m4",
        "wpn_m4a1",
        "wpn_sig550",
        "wpn_g36",
        "wpn_fn2000",
        "wpn_scar",
        "wpn_svd",
        "wpn_svu",
        "wpn_l96a1",
        "wpn_gauss",
        "wpn_pkm",
        "wpn_rpg7",
        "wpn_rg-6",
        "wpn_knife",
        "grenade_rgd5",
        "grenade_f1",
        # Devices
        "device_pda_1",
        "device_pda_2",
        "device_pda_3",
        "detector_simple",
        "detector_advanced",
        "detector_elite",
        "detector_scientific",
        "detector_anomaly",
        "detector_geiger",
        "device_flashlight",
        # Artefacts
        "af_medusa",
        "af_cristall_flower",
        "af_night_star",
        "af_vyvert",
        "af_gravi",
        "af_gold_fish",
        "af_cristall",
        "af_fireball",
        "af_blood",
        "af_soul",
        "af_electra_sparkler",
        "af_electra_flash",
        "af_electra_moonlight",
        "af_compass",
        "af_oasis_heart",
    ]

    # Determine primary weapon sections vs scope attachment sub-variants
    scope_suffixes = (
        "_ac10632", "_acog", "_eot", "_c-more", "_kobra", "_1p29", "_pso1m21",
        "_ps01", "_pso2", "_1pn93", "_pka", "_ekp8_02", "_okp", "_ekp8_18",
        "_0kp2", "_d0cter", "_mepro", "_aimpoint", "_aim_low", "_point_aimpro",
        "_specter", "_leupold", "_marchf", "_pn23", "_gauss_sight", "_susat",
        "_barska", "_rmr", "_deltapoint", "_rakurs", "_p1x42", "_kemper",
    )

    def _make_item_entry(sec_name: str) -> Optional[Dict[str, Any]]:
        if sec_name.endswith("_hud") or sec_name.startswith("tch_") or sec_name.startswith("mp_"):
            return None
        kv = resolved_ltx.get(sec_name)
        if not kv:
            return None
        src_file = source_map.get(sec_name, "")
        sub_cat = _classify_item_subcategory(sec_name, kv, src_file)
        if not sub_cat:
            return None

        # Filter out scope attachment permutations on weapons unless in priority_sections
        if sub_cat == "weapon" and sec_name not in priority_sections:
            if any(sec_name.endswith(sfx) for sfx in scope_suffixes):
                return None

        vis_raw = kv.get("visual", "")
        vis_norm, vis_ok = verify_mesh_exists(vis_raw, meshes_dir)
        if not vis_ok:
            return None

        inv_name_id = kv.get("inv_name", kv.get("inv_name_short", "")).strip()
        name_en = en_st.get(inv_name_id, "")
        name_ru = ru_st.get(inv_name_id, "")
        if not name_en:
            if sec_name == "inventory_box":
                name_en = "Inventory Box / Stash Case"
                name_ru = "Инвентарный ящик / Тайник"
            elif sec_name == "hidden_box":
                name_en = "Hidden Stash Box"
                name_ru = "Скрытый тайник"
            elif sec_name in ("inv_backpack", "inv_actor_backpack", "inv_backpack_fake"):
                name_en = f"Backpack Stash ({sec_name})"
                name_ru = f"Рюкзак-тайник ({sec_name})"
            else:
                name_en = inv_name_id or sec_name
        if not name_ru:
            name_ru = name_en

        sub_de = SUBCATEGORY_DE_LABELS.get(sub_cat, sub_cat)
        name_de = f"{name_en} ({sub_de})"

        try:
            cost_val = int(float(kv.get("cost", "0").split()[0] or 0))
        except Exception:
            logger.debug("Bad cost value for %s: %r", sec_name, kv.get("cost"))
            cost_val = 0
        try:
            weight_val = round(float(kv.get("inv_weight", "0").split()[0] or 0.0), 3)
        except Exception:
            logger.debug(
                "Bad inv_weight value for %s: %r", sec_name, kv.get("inv_weight")
            )
            weight_val = 0.0

        cls_val = kv.get("class", "").strip()
        kind_val = kv.get("kind", sub_cat).strip()
        quest_flag = kv.get("quest_item", "false").strip().lower() == "true" or sub_cat == "quest_item"

        return {
            "section": sec_name,
            "category": "quest_and_loot_items",
            "sub_category": sub_cat,
            "parent_section": (parents_map.get(sec_name) or [""])[0],
            "visual": vis_norm,
            "visual_ltx": vis_norm[:-4].replace("/", "\\"),
            "mesh_exists": True,
            "inv_name": inv_name_id,
            "class": cls_val,
            "kind": kind_val,
            "cost": cost_val,
            "weight": weight_val,
            "quest_item": quest_flag,
            "source_file": src_file,
            "label_de": f"{name_de} [{sec_name}]",
            "label_en": f"{name_en} [{sec_name}]",
            "label_ru": f"{name_ru} [{sec_name}]",
            "name_de": name_de,
            "name_en": name_en,
            "name_ru": name_ru,
        }

    # 1. Priority items first
    for p_sec in priority_sections:
        if p_sec in seen_sections:
            continue
        entry = _make_item_entry(p_sec)
        if entry:
            items_list.append(entry)
            seen_sections.add(p_sec)

    # 2. All other verified items across configs/items/ and configs/weapons/
    for sec_name in sorted(source_map.keys()):
        if sec_name in seen_sections:
            continue
        entry = _make_item_entry(sec_name)
        if entry:
            items_list.append(entry)
            seen_sections.add(sec_name)

    return items_list
