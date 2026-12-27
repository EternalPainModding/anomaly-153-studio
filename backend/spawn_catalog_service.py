#!/usr/bin/env python3
"""
Anomaly 1.5.3 Studio — Verified Spawn Catalog Service
=====================================================
Scans unpacked S.T.A.L.K.E.R. Anomaly 1.5.3 configs (`.studio_cache/vfs_mount/configs/`)
and meshes (`.studio_cache/vfs_mount/meshes/`) with full LTX `[section]:parent` inheritance
and XML character profile resolution (`npc_profile.xml` + `character_desc_*.xml`)
to produce a 100% mesh-verified catalog of spawnable sections:
  1. `stalker_sections`     — Verified NPC sections per faction (sim_default_<faction>_0..4, etc.)
  2. `mutant_sections`      — Verified mutant sections (bloodsucker_normal, boar_normal, dog_normal,
                              pseudodog_normal, snork_normal, chimera_normal, controller_normal,
                              burer_normal, plus all other verified standard mutant sections)
  3. `quest_and_loot_items` — Verified quest items, medkits, weapons, containers (inventory_box,
                              inv_backpack, etc.), ammo, artefacts, devices, outfits, consumables, tools

Every entry in `verified_spawn_catalog.json` is guaranteed to reference an existing `.ogf` file
under `.studio_cache/vfs_mount/meshes/` so `CModelPool::Instance_Load`
never crashes in Base Anomaly 1.5.3 or the 3D World & Quest Director.

Parsing lives in ``spawn_catalog_parser``, section builders in
``spawn_catalog_builders``, and static definitions in
``spawn_catalog_defs``; this module owns the cache, build pipeline, and
query API.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
from atomic_io import atomic_write_text  # noqa: E402
from parser_caps import glob_capped, read_text_capped  # noqa: E402
from spawn_catalog_defs import (  # noqa: E402
    CATALOG_JSON_PATH,
    CONFIGS_DIR,
    FACTION_LABELS,
    MESHES_DIR,
    MUTANT_SPECIES_LABELS,
    REQUIRED_MUTANT_SECTIONS,
    REQUIRED_STALKER_SECTIONS,
    ROOT,
    RUNTIME_CATALOG_JSON_PATH,
    STUDIO_INDEX_DIR,
    SUBCATEGORY_DE_LABELS,
    TIER_LABELS,
    UNPACKED_DIR,
)
from spawn_catalog_builders import (  # noqa: E402
    _build_mutant_sections,
    _build_quest_and_loot_items,
    _build_stalker_sections,
    _classify_item_subcategory,
)
from spawn_catalog_parser import (  # noqa: E402
    _load_string_tables,
    parse_all_ltx_configs as _parser_parse_all_ltx_configs,
    _parse_character_profile_visuals as _parser_parse_character_profile_visuals,
    normalize_mesh_rel_path,
    verify_mesh_exists,
)

logger = logging.getLogger(__name__)

_CATALOG_CACHE: Optional[Dict[str, Any]] = None
# Serializes catalog load/build so concurrent requests share one scan.
_CATALOG_LOCK = threading.RLock()


def _parse_all_ltx_configs(configs_dir: Path = CONFIGS_DIR):
    """Compatibility wrapper binding the module-level capped reader."""
    return _parser_parse_all_ltx_configs(
        configs_dir, read_text=read_text_capped, glob_files=glob_capped
    )


def _parse_character_profile_visuals(configs_dir=CONFIGS_DIR, meshes_dir=MESHES_DIR):
    return _parser_parse_character_profile_visuals(configs_dir, meshes_dir)

def _catalog_source_signature() -> str:
    """Fingerprint of the catalog sources (configs + meshes roots).

    Audit fix: the cache carried no signature, so a catalog built
    before the game data was mounted (empty!) was served forever.
    The signature covers the root paths, the config file set
    (count/size/newest mtime) and mesh-root presence, so mounting or
    updating the game data invalidates memory and disk caches."""
    h = hashlib.sha256()
    h.update(str(CONFIGS_DIR).encode())
    h.update(str(MESHES_DIR).encode())
    count = 0
    total_size = 0
    newest = 0
    if CONFIGS_DIR.is_dir():
        for dirpath, _dirnames, filenames in os.walk(CONFIGS_DIR):
            for name in filenames:
                if name.lower().endswith((".ltx", ".xml")):
                    try:
                        st = os.stat(os.path.join(dirpath, name))
                    except OSError:
                        continue
                    count += 1
                    total_size += st.st_size
                    newest = max(newest, st.st_mtime_ns)
    h.update(f"configs:{count}:{total_size}:{newest}".encode())
    # Meshes may live only inside mounted .db0 archives; do not
    # invalidate the catalog when empty mount mesh subdirs mtime-change.
    try:
        import db0_vfs
        vfs = db0_vfs.get_global_vfs()
        h.update(f"vfs_archives:{getattr(vfs, 'total_archives', 0)}".encode())
        h.update(f"vfs_entries:{len(getattr(vfs, 'entries', {}) or {})}".encode())
    except Exception:
        h.update(b"vfs:unavailable")
    return h.hexdigest()

def _catalog_total(catalog: Any) -> int:
    if not isinstance(catalog, dict):
        return 0
    counts = catalog.get("counts")
    if isinstance(counts, dict) and isinstance(counts.get("total"), int):
        return counts["total"]
    total = 0
    for key in ("stalker_sections", "mutant_sections", "quest_and_loot_items"):
        val = catalog.get(key)
        if isinstance(val, list):
            total += len(val)
    return total

def invalidate_spawn_catalog_cache(remove_disk_cache: bool = False) -> Dict[str, Any]:
    """Drop the in-memory catalog cache (and optionally the on-disk
    cache file) so the next request rebuilds from the current game
    data.  Audit fix: there was no way to force a rebuild."""
    global _CATALOG_CACHE
    with _CATALOG_LOCK:
        _CATALOG_CACHE = None
        removed = False
        if remove_disk_cache and CATALOG_JSON_PATH.is_file():
            try:
                CATALOG_JSON_PATH.unlink()
                removed = True
            except OSError:
                logger.warning(
                    "Could not remove spawn catalog cache %s",
                    CATALOG_JSON_PATH, exc_info=True)
    return {"ok": True, "invalidated": True, "disk_cache_removed": removed}

def rebuild_spawn_catalog() -> Dict[str, Any]:
    """Force a fresh catalog build, ignoring memory/disk caches."""
    return _load_or_build_catalog(force_rebuild=True)

def build_verified_spawn_catalog(save_to_disk: bool = True) -> Dict[str, Any]:
    """
    Scans `.studio_cache/vfs_mount/configs/` and `.studio_cache/vfs_mount/meshes/`, builds the complete
    100% mesh-verified spawn catalog, and writes `index/verified_spawn_catalog.json`.
    """
    global _CATALOG_CACHE

    en_st, ru_st = _load_string_tables(CONFIGS_DIR)
    resolved_ltx, parents_map, source_map = _parse_all_ltx_configs(CONFIGS_DIR)
    profile_to_class, class_to_visuals, class_to_xml = _parse_character_profile_visuals(
        CONFIGS_DIR, MESHES_DIR
    )

    stalker_sections = _build_stalker_sections(
        resolved_ltx,
        parents_map,
        source_map,
        profile_to_class,
        class_to_visuals,
        class_to_xml,
        MESHES_DIR,
    )
    mutant_sections = _build_mutant_sections(
        resolved_ltx,
        parents_map,
        source_map,
        en_st,
        ru_st,
        MESHES_DIR,
    )
    quest_and_loot_items = _build_quest_and_loot_items(
        resolved_ltx,
        parents_map,
        source_map,
        en_st,
        ru_st,
        MESHES_DIR,
    )

    by_sub_category: Dict[str, int] = {}
    for it in quest_and_loot_items:
        sc = it.get("sub_category", "other")
        by_sub_category[sc] = by_sub_category.get(sc, 0) + 1

    by_faction: Dict[str, int] = {}
    for st in stalker_sections:
        fac = st.get("faction", "other")
        by_faction[fac] = by_faction.get(fac, 0) + 1

    all_entries = stalker_sections + mutant_sections + quest_and_loot_items
    # all() of an empty list is True -- an empty catalog must never be
    # reported as "100% verified" (audit fix).
    all_verified = bool(all_entries) and all(bool(e.get("mesh_exists")) for e in all_entries)
    is_empty = not all_entries

    catalog: Dict[str, Any] = {
        "ok": not is_empty,
        "schema_version": "1.0.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "configs_root": str(CONFIGS_DIR),
        "meshes_root": str(MESHES_DIR),
        "index_path": str(CATALOG_JSON_PATH),
        "all_meshes_verified": all_verified,
        "counts": {
            "stalker_sections": len(stalker_sections),
            "mutant_sections": len(mutant_sections),
            "quest_and_loot_items": len(quest_and_loot_items),
            "total": len(all_entries),
            "by_faction": by_faction,
            "by_sub_category": by_sub_category,
        },
        "stalker_sections": stalker_sections,
        "mutant_sections": mutant_sections,
        "quest_and_loot_items": quest_and_loot_items,
        "source_signature": _catalog_source_signature(),
    }
    if is_empty:
        catalog["error"] = (
            "Spawn catalog is empty: no verified sections found. "
            f"Configs root '{CONFIGS_DIR}' / meshes root '{MESHES_DIR}' "
            "are probably missing or not mounted yet; the empty result "
            "was NOT cached, so it rebuilds once game data is available.")
        catalog["warnings"] = [catalog["error"]]
        logger.warning("Spawn catalog built empty (configs=%s meshes=%s); not caching",
                       CONFIGS_DIR, MESHES_DIR)
        with _CATALOG_LOCK:
            _CATALOG_CACHE = None
        return catalog

    if save_to_disk:
        target_path = RUNTIME_CATALOG_JSON_PATH
        target_path.parent.mkdir(parents=True, exist_ok=True)
        prev_total = 0
        if CATALOG_JSON_PATH.is_file():
            try:
                prev = json.loads(CATALOG_JSON_PATH.read_text(encoding="utf-8"))
                prev_total = _catalog_total(prev)
            except Exception:
                prev_total = 0
        new_total = _catalog_total(catalog)
        try:
            import db0_vfs
            vfs_mounted = db0_vfs.get_global_vfs().total_archives > 0
        except Exception:
            vfs_mounted = False
        if (
            vfs_mounted
            and prev_total >= 50
            and new_total < max(10, prev_total // 4)
        ):
            catalog["warnings"] = list(catalog.get("warnings") or []) + [
                "Refused to overwrite a large verified catalog with a "
                f"tiny partial rebuild ({new_total} vs {prev_total}); "
                "serving previous catalog."]
            logger.warning(
                "Spawn catalog partial rebuild refused (%s entries vs %s); "
                "not writing disk cache",
                new_total, prev_total)
        else:
            atomic_write_text(
                target_path,
                json.dumps(catalog, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )

    with _CATALOG_LOCK:
        _CATALOG_CACHE = catalog
    return catalog

def _load_or_build_catalog(force_rebuild: bool = False) -> Dict[str, Any]:
    global _CATALOG_CACHE
    # Hold the lock across load/build: one scan serves all waiters
    # instead of N concurrent full config scans.
    with _CATALOG_LOCK:
        signature = _catalog_source_signature()
        if not force_rebuild and _CATALOG_CACHE is not None:
            if (_catalog_total(_CATALOG_CACHE) > 0
                    and _CATALOG_CACHE.get("source_signature") == signature):
                return _CATALOG_CACHE
            _CATALOG_CACHE = None  # stale signature or empty: rebuild
        disk_candidates = [RUNTIME_CATALOG_JSON_PATH, CATALOG_JSON_PATH]
        if not force_rebuild:
            for catalog_path in disk_candidates:
                if not catalog_path.is_file():
                    continue
                try:
                    data = json.loads(catalog_path.read_text(encoding="utf-8"))
                    if (
                        isinstance(data, dict)
                        and isinstance(data.get("stalker_sections"), list)
                        and isinstance(data.get("mutant_sections"), list)
                        and isinstance(data.get("quest_and_loot_items"), list)
                        and _catalog_total(data) > 0
                        and data.get("source_signature") == signature
                    ):
                        _CATALOG_CACHE = data
                        return data
                except Exception:
                    logger.warning(
                        "Spawn catalog cache %s unreadable, rebuilding",
                        catalog_path, exc_info=True,
                    )
        return build_verified_spawn_catalog(save_to_disk=True)

def _matches_query(entry: Dict[str, Any], q_lower: str) -> bool:
    if not q_lower:
        return True
    haystack_fields = (
        entry.get("section", ""),
        entry.get("canonical_section", ""),
        entry.get("category", ""),
        entry.get("sub_category", ""),
        entry.get("faction", ""),
        entry.get("community", ""),
        entry.get("species", ""),
        entry.get("spec_rank", ""),
        entry.get("visual", ""),
        entry.get("inv_name", ""),
        entry.get("class", ""),
        entry.get("kind", ""),
        entry.get("source_file", ""),
        entry.get("label_de", ""),
        entry.get("label_en", ""),
        entry.get("label_ru", ""),
        entry.get("name_de", ""),
        entry.get("name_en", ""),
        entry.get("name_ru", ""),
    )
    for val in haystack_fields:
        if val and q_lower in str(val).lower():
            return True
    return False

def get_verified_spawn_catalog(category: str = None, query: str = "", force_rebuild: bool = False) -> dict:
    """
    Returns the 100% mesh-verified spawn catalog for the 3D World & Quest Director.

    Args:
        category: Optional category filter:
          - `None`, `""`, `"all"`, `"*"` -> all three categories
          - `"stalker_sections"` (or `"stalkers"`, `"stalker"`, `"npc"`, `"npcs"`)
          - `"mutant_sections"` (or `"mutants"`, `"mutant"`, `"monsters"`, `"monster"`)
          - `"quest_and_loot_items"` (or `"items"`, `"loot"`)
          - Any item `sub_category` (`"quest_item"`, `"medkit"`, `"weapon"`, `"container"`,
            `"ammo"`, `"artefact"`, `"device"`, `"outfit"`, `"consumable"`, `"tool"`, `"explosive"`)
          - Any stalker `faction` (`"dolg"`, `"duty"`, `"freedom"`, `"monolith"`, `"killer"`,
            `"bandit"`, `"military"`, `"ecolog"`, `"csky"`, `"renegade"`, `"greh"`, `"isg"`, `"zombied"`)
        query: Optional case-insensitive search substring matched against section ID,
               visual `.ogf` path, faction, species, sub_category, inv_name, and DE/EN/RU labels.
    """
    base_catalog = _load_or_build_catalog(force_rebuild=force_rebuild)
    cat_norm = (category or "").strip().lower()
    q_norm = (query or "").strip().lower()

    stalkers = list(base_catalog.get("stalker_sections", []))
    mutants = list(base_catalog.get("mutant_sections", []))
    loot_items = list(base_catalog.get("quest_and_loot_items", []))

    # Category filtering
    if cat_norm in ("", "all", "*"):
        pass
    elif cat_norm in ("stalker_sections", "stalkers", "stalker", "npc", "npcs"):
        mutants = []
        loot_items = []
    elif cat_norm in ("mutant_sections", "mutants", "mutant", "monsters", "monster"):
        stalkers = []
        loot_items = []
    elif cat_norm in ("quest_and_loot_items", "items", "loot", "quest_and_loot"):
        stalkers = []
        mutants = []
    else:
        # Check subcategory aliases for quest_and_loot_items or faction/species filters
        subcat_aliases = {
            "quest_item": "quest_item",
            "quest_items": "quest_item",
            "quest": "quest_item",
            "medkit": "medkit",
            "medkits": "medkit",
            "medical": "medkit",
            "weapon": "weapon",
            "weapons": "weapon",
            "weapon_addon": "weapon_addon",
            "container": "container",
            "containers": "container",
            "stash": "container",
            "inventory_box": "container",
            "ammo": "ammo",
            "artefact": "artefact",
            "artefacts": "artefact",
            "artifact": "artefact",
            "artifacts": "artefact",
            "device": "device",
            "devices": "device",
            "outfit": "outfit",
            "outfits": "outfit",
            "consumable": "consumable",
            "consumables": "consumable",
            "tool": "tool",
            "tools": "tool",
            "explosive": "explosive",
            "explosives": "explosive",
        }
        if cat_norm in subcat_aliases:
            target_sub = subcat_aliases[cat_norm]
            stalkers = []
            mutants = []
            loot_items = [it for it in loot_items if it.get("sub_category") == target_sub]
        elif cat_norm in FACTION_LABELS:
            target_fac = "dolg" if cat_norm == "duty" else ("military" if cat_norm == "army" else cat_norm)
            stalkers = [
                st for st in stalkers
                if st.get("faction") == target_fac or st.get("community") == cat_norm
            ]
            mutants = []
            loot_items = []
        elif cat_norm in MUTANT_SPECIES_LABELS:
            stalkers = []
            mutants = [m for m in mutants if m.get("species") == cat_norm]
            loot_items = []
        else:
            # Generic category match against category, sub_category, faction, or species
            stalkers = [
                st for st in stalkers
                if cat_norm in (st.get("category", "").lower(), st.get("sub_category", "").lower(), st.get("faction", "").lower())
            ]
            mutants = [
                m for m in mutants
                if cat_norm in (m.get("category", "").lower(), m.get("sub_category", "").lower(), m.get("species", "").lower())
            ]
            loot_items = [
                it for it in loot_items
                if cat_norm in (it.get("category", "").lower(), it.get("sub_category", "").lower(), it.get("kind", "").lower())
            ]

    # Query filtering
    if q_norm:
        stalkers = [st for st in stalkers if _matches_query(st, q_norm)]
        mutants = [m for m in mutants if _matches_query(m, q_norm)]
        loot_items = [it for it in loot_items if _matches_query(it, q_norm)]

    combined = stalkers + mutants + loot_items
    by_section = {entry["section"]: entry for entry in combined}
    by_sub_cat: Dict[str, int] = {}
    for it in loot_items:
        sc = it.get("sub_category", "other")
        by_sub_cat[sc] = by_sub_cat.get(sc, 0) + 1

    base_total = _catalog_total(base_catalog)
    result = {
        # Honest status (audit fix): an empty base catalog is an
        # error, not ok:true with "100% verified".  A filter/query
        # that merely matches nothing stays ok.
        "ok": base_total > 0,
        "category_filter": category,
        "query": query,
        "index_path": str(CATALOG_JSON_PATH),
        "configs_root": str(CONFIGS_DIR),
        "meshes_root": str(MESHES_DIR),
        "all_meshes_verified": bool(base_catalog.get("all_meshes_verified")) and base_total > 0,
        "counts": {
            "stalker_sections": len(stalkers),
            "mutant_sections": len(mutants),
            "quest_and_loot_items": len(loot_items),
            "total": len(combined),
            "by_sub_category": by_sub_cat,
        },
        "stalker_sections": stalkers,
        "mutant_sections": mutants,
        "quest_and_loot_items": loot_items,
        "items": combined,
        "by_section": by_section,
    }
    if base_total == 0:
        result["error"] = base_catalog.get(
            "error", "Spawn catalog is empty: no verified sections found")
        result["warnings"] = base_catalog.get("warnings", [result["error"]])
    return result


if __name__ == "__main__":
    cat = build_verified_spawn_catalog(save_to_disk=True)
    print(f"[spawn_catalog_service] Built {CATALOG_JSON_PATH}")
    print(f"  all_meshes_verified:  {cat['all_meshes_verified']}")
    print(f"  stalker_sections:     {cat['counts']['stalker_sections']}")
    print(f"  mutant_sections:      {cat['counts']['mutant_sections']}")
    print(f"  quest_and_loot_items: {cat['counts']['quest_and_loot_items']}")
    print(f"  total verified:       {cat['counts']['total']}")
    print(f"  by_sub_category:      {cat['counts']['by_sub_category']}")


from cache_registry import register_cache_invalidator as _reg_cache  # noqa: E402
_reg_cache("spawn_catalog", lambda: invalidate_spawn_catalog_cache())
