#!/usr/bin/env python3
"""Promzone Yuzhniy station base -- site analysis and validation.

Pure validation helpers over the base data and parsed all.spawn data:
malformed entries are dropped/reported instead of crashing, and the
definition + quest/dialog graph checks stay in one place.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

from promzone_base_data import (
    DIALOGS,
    LEVEL,
    MIN_HAZARD_DISTANCE,
    NPC_SECTIONS,
    PLACEMENTS,
    QUESTS,
    SMART_TERRAIN,
    STATION_CENTER,
    STATION_RADIUS,
)

def _dist(a, b) -> float:
    return math.dist([float(x) for x in a], [float(x) for x in b])


# ---------------------------------------------------------------------------
# Site analysis from parsed all.spawn data (Paket B parser output)
# ---------------------------------------------------------------------------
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
    """Normalise a parse_all_spawn-style dict for analyse_station/validate_definition.

    Returns a dict with ``entities`` (string name + finite 3-vector position),
    ``vertices`` (int game_vertex_id, any level), ``patrols`` (dicts),
    ``warnings`` and raw/ dropped vertex counts.  Malformed *entries* are
    dropped and reported; structurally unusable containers raise ValueError
    so the caller rejects cleanly instead of crashing.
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
        # Optional level_changer must stay an object (or null).  A
        # string/list/number here used to reach
        # ``(e.get("level_changer") or {}).get(...)`` in analyse_station
        # and leak AttributeError instead of the documented ValueError.
        level_changer = e.get("level_changer")
        if level_changer is not None and not isinstance(level_changer, dict):
            dropped_entities += 1
            warnings.append(
                f"skipped malformed entity {e.get('name')!r} "
                f"(level_changer must be an object or null)")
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


def analyse_station(parsed: Dict[str, Any]) -> Dict[str, Any]:
    """Summarise the prom_9 station area from a parse_all_spawn result.

    Pure function over parser output; raises ValueError with an honest
    message when prom_9 is absent or the graph carries no usable vertex,
    and never leaks KeyError/TypeError on malformed entries (they are
    dropped and reported).
    """
    idx = _site_index(parsed)
    if (idx["dropped_entities"] or idx["dropped_vertices"]
            or idx["dropped_patrols"]):
        raise ValueError(
            "parsed data contains malformed entries "
            f"({idx['dropped_entities']} entity/entities, "
            f"{idx['dropped_vertices']} vertex/vertices, "
            f"{idx['dropped_patrols']} patrol entries); "
            "refusing to analyse the station")
    entities = [e for e in idx["entities"] if e.get("level") == LEVEL]
    smart = next((e for e in entities if e.get("section") == "smart_terrain"
                  and e.get("name") == SMART_TERRAIN), None)
    if smart is None:
        raise ValueError(
            f"smart terrain {SMART_TERRAIN!r} not found in parsed "
            f"{LEVEL} entities ({len(entities)} entities); cannot "
            f"analyse the station site")
    center = [float(x) for x in smart["position"]]
    near = [e for e in entities if _dist(e["position"], center) <= 90.0]
    hazards = [e for e in entities
               if str(e.get("section", "")).startswith("zone_")
               or e.get("section") == "anomal_zone"]
    patrols = [p for p in idx["patrols"]
               if str(p.get("name", "")).startswith(SMART_TERRAIN + "_")]
    vertices = [v for v in idx["vertices"] if v.get("level") == LEVEL]
    if idx["raw_vertices"] > 0 and not vertices:
        raise ValueError(
            f"parsed graph has {idx['raw_vertices']} vertex entries but "
            "none for this level has an integer game_vertex_id")
    changers = [e for e in entities if e.get("section") == "level_changer"]

    def _names(section: str, radius: float = 90.0) -> List[Dict[str, Any]]:
        out = []
        for e in sorted((x for x in entities
                         if x.get("section") == section
                         and _dist(x["position"], center) <= radius),
                        key=lambda x: _dist(x["position"], center)):
            out.append({"name": e["name"],
                        "position": [round(float(v), 1)
                                     for v in e["position"]],
                        "distance_m": round(_dist(e["position"], center), 1),
                        "gvid": e.get("game_vertex_id"),
                        "lvid": e.get("level_vertex_id")})
        return out

    placement_hazards = []
    for p in PLACEMENTS:
        if hazards:
            hz = min(hazards, key=lambda e: _dist(e["position"], p["pos"]))
            placement_hazards.append({
                "placement": p["name"],
                "nearest_hazard": hz["section"],
                "distance_m": round(_dist(hz["position"], p["pos"]), 1)})
    return {
        "level": LEVEL,
        "smart_terrain": SMART_TERRAIN,
        "center": [round(v, 1) for v in center],
        "center_gvid": smart.get("game_vertex_id"),
        "center_lvid": smart.get("level_vertex_id"),
        "level_entities": len(entities),
        "entities_within_90m": len(near),
        "campfires": _names("campfire"),
        "animpoints": _names("smart_cover"),
        "camp_zones": _names("camp_zone"),
        "inventory_boxes": _names("inventory_box"),
        "surge_hides": [e["name"] for e in near
                        if "surge_hide" in str(e.get("name", ""))],
        "patrols": sorted(p["name"] for p in patrols),
        "graph_vertices": len(vertices),
        "gvid_range": ([min(v["game_vertex_id"] for v in vertices),
                        max(v["game_vertex_id"] for v in vertices)]
                       if vertices else None),
        "level_changers": [
            {"name": e["name"],
             "dest_level": (e.get("level_changer") or {}).get("dest_level")}
            for e in changers],
        "placement_hazards": placement_hazards,
    }


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
def validate_definition(parsed: Optional[Dict[str, Any]] = None
                        ) -> Dict[str, Any]:
    """Validate the base definition; with parsed all.spawn data also
    against the real station (GVID range, hazard distances, patrols)."""
    errors: List[str] = []
    warnings: List[str] = []
    names = [p["name"] for p in PLACEMENTS]
    story_ids = [p["story_id"] for p in PLACEMENTS]
    if len(set(names)) != len(names):
        errors.append("duplicate placement names")
    if len(set(story_ids)) != len(story_ids):
        errors.append("duplicate story_ids")
    for p in PLACEMENTS:
        if _dist(p["pos"], STATION_CENTER) > STATION_RADIUS:
            errors.append(f"{p['name']} is outside the station radius")
        if not (isinstance(p["lvid"], int) and p["lvid"] > 0):
            errors.append(f"{p['name']} has no valid LVID")
        if not (isinstance(p["gvid"], int) and p["gvid"] > 0):
            errors.append(f"{p['name']} has no valid GVID")
        if p["category"] == "npc" and p["section"] not in NPC_SECTIONS:
            errors.append(f"NPC {p['name']} has no section definition")
    quest_ids = [q["id"] for q in QUESTS]
    if len(set(quest_ids)) != len(quest_ids):
        errors.append("duplicate quest ids")
    repeatable = [q for q in QUESTS if q["kind"] == "repeatable"]
    main = [q for q in QUESTS if q["kind"] == "main"]
    if not 3 <= len(repeatable) <= 5:
        errors.append(f"expected 3-5 repeatable quests, got {len(repeatable)}")
    if len(main) != 1:
        errors.append(f"expected exactly 1 main quest, got {len(main)}")
    for q in QUESTS:
        if not q["id"].startswith(q["giver"] + "_task_"):
            errors.append(f"quest {q['id']} does not follow the "
                          f"<giver>_task_<n> convention")
        if q["kind"] == "repeatable" and not q.get("repeat_timeout"):
            errors.append(f"repeatable quest {q['id']} has no repeat_timeout")
    for npc, dialogs in DIALOGS.items():
        if npc not in NPC_SECTIONS:
            errors.append(f"dialogs for unknown NPC {npc}")
        for dlg in dialogs:
            pids = [ph["id"] for ph in dlg["phrases"]]
            if "0" not in pids:
                errors.append(f"dialog {dlg['id']} has no root phrase 0")
            for ph in dlg["phrases"]:
                for nxt in ph.get("next", []):
                    if nxt not in pids:
                        errors.append(f"dialog {dlg['id']} phrase "
                                      f"{ph['id']} -> missing {nxt}")
    if parsed is not None:
        try:
            analysis = analyse_station(parsed)
        except ValueError as exc:
            errors.append(str(exc))
            analysis = None
        except (KeyError, TypeError, AttributeError, IndexError) as exc:
            # Defence in depth: the validator must never crash on
            # malformed parsed data -- report a clean rejection instead.
            errors.append(
                f"malformed parsed data ({type(exc).__name__}: {exc})")
            analysis = None
        if analysis:
            lo, hi = analysis["gvid_range"] or (None, None)
            range_ok = (isinstance(lo, int) and not isinstance(lo, bool)
                        and isinstance(hi, int) and not isinstance(hi, bool))
            for p in PLACEMENTS:
                if lo is not None and not (range_ok and lo <= p["gvid"] <= hi):
                    errors.append(f"{p['name']} GVID {p['gvid']} outside "
                                  f"{LEVEL} graph range {lo}-{hi}")
            for hz in analysis["placement_hazards"]:
                if hz["distance_m"] < MIN_HAZARD_DISTANCE:
                    errors.append(
                        f"{hz['placement']} is only {hz['distance_m']} m "
                        f"from {hz['nearest_hazard']}")
            for patrol in ("prom_9_guard_2_walk", "prom_9_guard_3_walk"):
                if patrol not in analysis["patrols"]:
                    warnings.append(f"expected existing patrol {patrol} "
                                    f"not found in parsed data")
    return {"ok": not errors, "errors": errors, "warnings": warnings,
            "placements": len(PLACEMENTS),
            "npcs": sum(1 for p in PLACEMENTS if p["category"] == "npc"),
            "objects": sum(1 for p in PLACEMENTS if p["category"] != "npc"),
            "quests": len(QUESTS), "repeatable_quests": len(repeatable),
            "main_quests": len(main)}


def quest_dialog_graph() -> Dict[str, Any]:
    """Node/edge graph of dialogs + quests for the softlock validator.

    Edges model the infoportion flow: intro -> main quest -> mechanic
    supply -> turn-in, plus repeatable quests as self-contained
    giver->quest->giver loops with an exit (terminal) node.
    """
    nodes, edges = [], []

    def node(nid: str, **kw):
        nodes.append({"id": nid, **kw})

    def edge(a: str, b: str):
        edges.append({"from": a, "to": b})

    node("phr_0")
    node("dlg_trader_intro")
    node("info_intro_done")
    node("quest_main")
    node("dlg_mechanic_supply")
    node("info_supply_delivered")
    node("quest_main_turn_in")
    node("terminal")
    edge("phr_0", "dlg_trader_intro")
    edge("dlg_trader_intro", "info_intro_done")
    edge("info_intro_done", "quest_main")
    edge("quest_main", "dlg_mechanic_supply")
    edge("dlg_mechanic_supply", "info_supply_delivered")
    edge("info_supply_delivered", "quest_main_turn_in")
    edge("quest_main_turn_in", "terminal")
    # Cancelling/failing the main quest returns to the giver, who can
    # offer it again (precondition only needs intro, not main_done).
    edge("quest_main", "info_intro_done")
    for q in QUESTS:
        if q["kind"] != "repeatable":
            continue
        node(q["id"], on_complete="%=reward_random_money(1:2)%")
        edge("phr_0", q["id"])
        edge(q["id"], "terminal")
    for npc, dialogs in DIALOGS.items():
        for dlg in dialogs:
            for ph in dlg["phrases"]:
                node(f"{dlg['id']}:{ph['id']}")
            for ph in dlg["phrases"]:
                for nxt in ph.get("next", []):
                    edge(f"{dlg['id']}:{ph['id']}", f"{dlg['id']}:{nxt}")
                if not ph.get("next"):
                    edge(f"{dlg['id']}:{ph['id']}", "terminal")
            edge("phr_0", f"{dlg['id']}:0")
    return {"id": "prom_station_base", "nodes": nodes, "edges": edges}


def validate_quests_and_dialogs() -> Dict[str, Any]:
    import v010_core_service
    return v010_core_service.validate_quest_or_dialog_graph(
        quest_dialog_graph())
