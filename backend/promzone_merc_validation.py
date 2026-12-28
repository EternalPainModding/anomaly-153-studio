#!/usr/bin/env python3
"""Validation and collision analysis for the Promzone mercenary base.

Pure functions over the generation constants and parsed spawn data:
namespace/id collision checks, structural normalization, site analysis and
the full definition gate.  ``v010_core_service`` is imported lazily inside
:func:`validate_quests_and_dialogs` to avoid an import cycle.
"""

from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Optional

from promzone_merc_data import (  # noqa: E402
    BASE_CENTER,
    BASE_RADIUS,
    DIALOGS,
    ECOSYSTEM_PROPS,
    ECOSYSTEM_SIMULATION,
    EXTRA_STRINGS,
    LEVEL,
    MIN_HAZARD_DISTANCE,
    NPC_SECTIONS,
    PLACEMENTS,
    PROJECT_ID,
    QUESTS,
    REDEMPTION_SMARTS,
    SMART_TERRAIN,
    STATION_CENTER,
)

def _dist(a, b) -> float:
    return math.dist([float(x) for x in a], [float(x) for x in b])


def all_own_ids() -> set:
    ids = {p["name"] for p in PLACEMENTS}
    ids |= {p["story_id"] for p in PLACEMENTS}
    ids |= set(NPC_SECTIONS)
    ids |= {q["id"] for q in QUESTS}
    ids |= {d["id"] for ds in DIALOGS.values() for d in ds}
    ids |= {"prom_merc_intro_done"}
    ids |= set(EXTRA_STRINGS)
    return ids


def collision_check(external_ids: Iterable[str]) -> Dict[str, Any]:
    """Own ids must not intersect external (New Levels/station) ids,
    and every own id must carry the prom_merc namespace."""
    external = {str(x) for x in external_ids}
    own = all_own_ids()
    collisions = sorted(own & external)
    bad_namespace = sorted(
        i for i in own
        if not (i.startswith("prom_merc_") or i.startswith("st_prom_merc_")))
    touched_redemption = sorted(
        (set(ECOSYSTEM_SIMULATION) | set(ECOSYSTEM_PROPS))
        & REDEMPTION_SMARTS)
    return {"ok": not collisions and not bad_namespace
            and not touched_redemption,
            "collisions": collisions, "bad_namespace": bad_namespace,
            "redemption_smarts_touched": touched_redemption,
            "own_id_count": len(own)}


def _finite_pos(value) -> bool:
    """True if *value* is a 3-vector of finite real numbers."""
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return False
    try:
        return all(isinstance(c, (int, float)) and not isinstance(c, bool)
                   and math.isfinite(float(c)) for c in value)
    except (TypeError, ValueError):
        return False


def _site_index(parsed: Dict[str, Any]) -> Dict[str, Any]:
    """Normalise a parse_all_spawn-style dict for analyse_site/validate_definition.

    Returns a dict with ``entities`` (string name + finite 3-vector position),
    ``vertices`` (int game_vertex_id, any level), ``patrols`` (dicts),
    ``warnings`` and the raw vertex count.  Malformed *entries* are dropped
    and reported; a structurally unusable container raises ValueError so the
    caller can turn it into a clean validation rejection instead of a crash.
    """
    warnings: List[str] = []
    if not isinstance(parsed, dict):
        raise ValueError("parsed data must be a dict")
    raw_entities = parsed.get("entities")
    if raw_entities is None:
        raw_entities = []
    if not isinstance(raw_entities, list):
        raise ValueError("parsed 'entities' must be a list")
    entities = []
    dropped_entities = 0
    for e in raw_entities:
        if (not isinstance(e, dict)
                or not isinstance(e.get("name"), str)
                or not _finite_pos(e.get("position"))
                or not isinstance(e.get("level"), str)):
            dropped_entities += 1
            warnings.append(
                f"skipped malformed entity "
                f"{(e.get('name') if isinstance(e, dict) else e)!r} "
                f"(missing name, position or level)")
            continue
        entities.append(e)
    graph = parsed.get("graph")
    if graph is None:
        graph = {}
    if not isinstance(graph, dict):
        raise ValueError("parsed 'graph' must be a dict")
    raw_vertices = graph.get("vertices")
    if raw_vertices is None:
        raw_vertices = []
    if not isinstance(raw_vertices, list):
        raise ValueError("parsed graph 'vertices' must be a list")
    vertices = []
    dropped_vertices = 0
    for v in raw_vertices:
        level = v.get("level") if isinstance(v, dict) else None
        gvid = v.get("game_vertex_id") if isinstance(v, dict) else None
        if (not isinstance(gvid, int) or isinstance(gvid, bool)
                or not isinstance(level, str)):
            dropped_vertices += 1
            warnings.append(
                f"skipped graph vertex with non-integer game_vertex_id "
                f"({gvid!r}) or missing/non-string level ({level!r})")
            continue
        vertices.append(v)
    raw_patrols = parsed.get("patrols")
    if raw_patrols is None:
        raw_patrols = []
    if not isinstance(raw_patrols, list):
        raise ValueError("parsed 'patrols' must be a list")
    patrols = []
    dropped_patrols = 0
    for patrol in raw_patrols:
        if isinstance(patrol, dict) and isinstance(patrol.get("name"), str):
            patrols.append(patrol)
        else:
            dropped_patrols += 1
            warnings.append(f"skipped malformed patrol entry {patrol!r}")
    return {"entities": entities, "vertices": vertices, "patrols": patrols,
            "warnings": warnings, "dropped_entities": dropped_entities,
            "raw_vertices": len(raw_vertices),
            "dropped_vertices": dropped_vertices,
            "dropped_patrols": dropped_patrols}


def analyse_site(parsed: Dict[str, Any]) -> Dict[str, Any]:
    """Summarise the prom_12 merc base from a parse_all_spawn result.

    Pure function over parser output; raises ValueError with an honest
    message when prom_12 is absent or the graph carries no usable vertex,
    and never leaks KeyError/TypeError on malformed entries (they are
    dropped and reported in ``warnings``).
    """
    idx = _site_index(parsed)
    if (idx["dropped_entities"] or idx["dropped_vertices"]
            or idx["dropped_patrols"]):
        # A malformed entity/vertex/patrol means the site cannot be
        # trusted: refuse to produce a summary rather than silently
        # ignoring it.
        raise ValueError(
            "parsed data contains malformed entries "
            f"({idx['dropped_entities']} entity/entities, "
            f"{idx['dropped_vertices']} vertex/vertices, "
            f"{idx['dropped_patrols']} patrol entries); "
            "refusing to analyse the site")
    entities = [e for e in idx["entities"] if e.get("level") == LEVEL]
    smart = next((e for e in entities
                  if e.get("section") == "smart_terrain"
                  and e.get("name") == SMART_TERRAIN), None)
    if smart is None:
        raise ValueError(f"smart terrain {SMART_TERRAIN!r} not found")
    center = [float(x) for x in smart["position"]]
    hazards = [e for e in entities
               if str(e.get("section", "")).startswith("zone_")
               or e.get("section") == "anomal_zone"]
    patrols = [p["name"] for p in idx["patrols"]
               if str(p.get("name", "")).startswith(SMART_TERRAIN + "_")]
    vertices = [v for v in idx["vertices"] if v.get("level") == LEVEL]
    if idx["raw_vertices"] > 0 and not vertices:
        raise ValueError(
            f"parsed graph has {idx['raw_vertices']} vertex entries but "
            "none for this level has an integer game_vertex_id")
    placement_hazards = []
    for p in PLACEMENTS:
        if hazards:
            hz = min(hazards, key=lambda e: _dist(e["position"], p["pos"]))
            placement_hazards.append({
                "placement": p["name"], "nearest_hazard": hz["section"],
                "distance_m": round(_dist(hz["position"], p["pos"]), 1)})
    return {"level": LEVEL, "smart_terrain": SMART_TERRAIN,
            "center": [round(v, 1) for v in center],
            "distance_to_station_m": round(_dist(center, STATION_CENTER), 1),
            "patrols": sorted(patrols),
            "gvid_range": ([min(v["game_vertex_id"] for v in vertices),
                            max(v["game_vertex_id"] for v in vertices)]
                           if vertices else None),
            "placement_hazards": placement_hazards,
            "warnings": idx["warnings"]}


def validate_definition(parsed: Optional[Dict[str, Any]] = None
                        ) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []
    names = [p["name"] for p in PLACEMENTS]
    if len(set(names)) != len(names):
        errors.append("duplicate placement names")
    for p in PLACEMENTS:
        if _dist(p["pos"], BASE_CENTER) > BASE_RADIUS:
            errors.append(f"{p['name']} outside base radius")
        if not (isinstance(p["lvid"], int) and p["lvid"] > 0):
            errors.append(f"{p['name']} has no valid LVID")
        if not (isinstance(p["gvid"], int) and p["gvid"] > 0):
            errors.append(f"{p['name']} has no valid GVID")
        if p["category"] == "npc" and p["section"] not in NPC_SECTIONS:
            errors.append(f"NPC {p['name']} has no section definition")
    for q in QUESTS:
        if not q["id"].startswith(q["giver"] + "_task_"):
            errors.append(f"quest {q['id']} breaks <giver>_task_<n>")
        if not q.get("repeat_timeout"):
            errors.append(f"quest {q['id']} has no repeat_timeout")
    roles = {p["role"] for p in PLACEMENTS}
    for role in ("commander", "medic", "trader", "guard", "patrol"):
        if role not in roles:
            errors.append(f"missing role {role}")
    check = collision_check([])
    if not check["ok"]:
        errors.append(f"namespace/redemption collision: {check}")
    if parsed is not None:
        try:
            analysis = analyse_site(parsed)
        except ValueError as exc:
            errors.append(str(exc))
            analysis = None
        except (KeyError, TypeError, AttributeError, IndexError) as exc:
            # Defence in depth: analyse_site normalises input, but a
            # validator must never crash on malformed parsed data --
            # report it as a rejection instead.
            errors.append(
                f"malformed parsed data ({type(exc).__name__}: {exc})")
            analysis = None
        if analysis:
            lo, hi = analysis["gvid_range"] or (None, None)
            range_ok = (isinstance(lo, int) and not isinstance(lo, bool)
                        and isinstance(hi, int) and not isinstance(hi, bool))
            for p in PLACEMENTS:
                if lo is not None and not (range_ok and lo <= p["gvid"] <= hi):
                    errors.append(f"{p['name']} GVID outside graph range")
            for hz in analysis["placement_hazards"]:
                if hz["distance_m"] < MIN_HAZARD_DISTANCE:
                    errors.append(f"{hz['placement']} too close to hazard")
            if analysis["distance_to_station_m"] < 250:
                errors.append("merc base too close to station base")
    return {"ok": not errors, "errors": errors, "warnings": warnings,
            "placements": len(PLACEMENTS),
            "npcs": sum(1 for p in PLACEMENTS if p["category"] == "npc"),
            "quests": len(QUESTS)}


def quest_dialog_graph() -> Dict[str, Any]:
    nodes, edges = [], []

    def node(nid, **kw):
        nodes.append({"id": nid, **kw})

    def edge(a, b):
        edges.append({"from": a, "to": b})

    node("phr_0")
    node("terminal")
    for q in QUESTS:
        node(q["id"], on_complete="%=reward_random_money(1:2)%")
        edge("phr_0", q["id"])
        edge(q["id"], "terminal")
    for dialogs in DIALOGS.values():
        for dlg in dialogs:
            for ph in dlg["phrases"]:
                node(f"{dlg['id']}:{ph['id']}")
            for ph in dlg["phrases"]:
                for nxt in ph.get("next", []):
                    edge(f"{dlg['id']}:{ph['id']}", f"{dlg['id']}:{nxt}")
                if not ph.get("next"):
                    edge(f"{dlg['id']}:{ph['id']}", "terminal")
            edge("phr_0", f"{dlg['id']}:0")
    return {"id": PROJECT_ID, "nodes": nodes, "edges": edges}


def validate_quests_and_dialogs() -> Dict[str, Any]:
    import v010_core_service
    return v010_core_service.validate_quest_or_dialog_graph(
        quest_dialog_graph())
