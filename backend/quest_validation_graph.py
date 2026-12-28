#!/usr/bin/env python3
"""
backend/quest_validation_graph.py — Quest/dialog graph validation and simulation.

`validate_quest_or_dialog_graph` (structure, references, info flow, playthrough).
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

import quest_pin_schema
import quest_validation_access as qva
from quest_validation_simulation import build_graph_simulation

from quest_validation_refs import (
    _CONDLIST_FIELDS,
    _FUNCTOR_CALL,
    _REF_FUNCTORS,
    _TARGET_FUNCTOR_NAMES,
    _as_string_list,
    _known_by_kind,
    _ref_resolved,
    extract_quest_references,
)

def validate_quest_or_dialog_graph(
    payload: Dict[str, Any],
    *,
    log_result: bool = True,
) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        payload = {}
    raw_nodes = payload.get("nodes")
    raw_edges = payload.get("edges")
    nodes = [n for n in raw_nodes if isinstance(n, dict)] \
        if isinstance(raw_nodes, list) else []
    edges = [e for e in raw_edges if isinstance(e, dict)] \
        if isinstance(raw_edges, list) else []
    # Paket H: legacy untyped edges migrate to typed pins (event for
    # plain flow, action for give_task) before any check runs, so
    # old graphs validate exactly as before plus pin compatibility.
    _migrated = quest_pin_schema.migrate_graph(
        {"nodes": nodes, "edges": edges,
         "pin_schema_version": payload.get("pin_schema_version", 1)})
    edges = _migrated["edges"]
    pin_migration = _migrated["pin_migration"]
    graph_id = payload.get("id") or payload.get("campaign") or "graph"
    issues: List[Dict[str, Any]] = []

    def issue(severity, code, en, ru, node_id=None, **extra):
        entry = {"severity": severity, "code": code,
                 "message_en": en, "message_ru": ru}
        if node_id is not None:
            entry["node_id"] = node_id
        entry.update(extra)
        issues.append(entry)

    # The graph schema requires both arrays.  Missing keys, scalars and
    # arrays containing non-objects must not silently become an empty or
    # partial graph and report ok=True.
    if "nodes" not in payload or not isinstance(payload["nodes"], list):
        issue("ERROR", "INVALID_GRAPH_STRUCTURE",
              "Graph payload must include a 'nodes' JSON array.",
              "Тело графа должно содержать массив 'nodes'.")
    else:
        for index, node in enumerate(payload["nodes"]):
            if not isinstance(node, dict):
                issue("ERROR", "INVALID_NODE_ENTRY",
                      f"nodes[{index}] must be an object.",
                      f"nodes[{index}] должен быть объектом.")
    if "edges" not in payload or not isinstance(payload["edges"], list):
        issue("ERROR", "INVALID_GRAPH_STRUCTURE",
              "Graph payload must include an 'edges' JSON array.",
              "Тело графа должно содержать массив 'edges'.")
    else:
        for index, edge in enumerate(payload["edges"]):
            if not isinstance(edge, dict):
                issue("ERROR", "INVALID_EDGE_ENTRY",
                      f"edges[{index}] must be an object.",
                      f"edges[{index}] должен быть объектом.")

    # Duplicate / missing ids make every edge and save ambiguous.
    id_counts: Dict[str, int] = {}
    for n in nodes:
        nid = str(n.get("id") or "")
        if not nid:
            issue("ERROR", "MISSING_NODE_ID",
                  "A node has no id; it cannot be linked or saved.",
                  "У узла нет id; его нельзя связать или сохранить.")
        else:
            id_counts[nid] = id_counts.get(nid, 0) + 1
    for nid in sorted(id_counts):
        if id_counts[nid] > 1:
            issue("ERROR", "DUPLICATE_NODE_ID",
                  f"Node id '{nid}' exists {id_counts[nid]} times; "
                  "links and saves are ambiguous.",
                  f"Id узла '{nid}' встречается {id_counts[nid]} раз.",
                  node_id=nid)

    issues.extend(quest_pin_schema.validate_pin_edges(nodes, edges))
    # Paket K: real Condition/Action node kinds -- expression
    # grammar, pins per kind, dead-end kind nodes, stale compiles.
    issues.extend(quest_pin_schema.validate_node_kinds(nodes, edges))

    node_ids = set(id_counts)
    adj: Dict[str, List[str]] = {nid: [] for nid in node_ids}
    in_deg: Dict[str, int] = {nid: 0 for nid in node_ids}

    for e in edges:
        u = str(e.get("from", ""))
        v = str(e.get("to", ""))
        if u not in node_ids or v not in node_ids:
            issue("ERROR", "DANGLING_EDGE",
                  f"Edge '{u} -> {v}' references a non-existent node ID.",
                  f"Связь '{u} -> {v}' ссылается на несуществующий узел.")
            continue
        if u == v:
            issue("WARN", "SELF_LOOP",
                  f"Node '{u}' links to itself; check this is a deliberate "
                  "repeatable stage, not a wiring mistake.",
                  f"Узел '{u}' ссылается на самого себя.", node_id=u)
        adj[u].append(v)
        in_deg[v] = in_deg.get(v, 0) + 1

    # 1. Entry root detection & orphan detection
    entry_ids = [nid for nid in node_ids
                 if nid in ("phr_0", "0") or in_deg.get(nid, 0) == 0]
    # Gate on node_ids (not nodes): graphs whose nodes all lack ids already
    # report MISSING_NODE_ID per node and must not also raise a spurious
    # SOFTLOCK_NO_ENTRY just because no id qualified as an entry.
    if node_ids and not entry_ids:
        issue("ERROR", "SOFTLOCK_NO_ENTRY",
              f"Graph '{graph_id}' has no entry node (every node has "
              "incoming prerequisites -> unreachable cyclic deadlock).",
              f"Граф '{graph_id}' не имеет входного узла "
              "(циклическая блокировка старта).")

    if "phr_0" in node_ids:
        visited = set()
        stack = ["phr_0"]
        while stack:
            cur = stack.pop()
            if cur in visited:
                continue
            visited.add(cur)
            stack.extend(nxt for nxt in adj.get(cur, [])
                         if nxt not in visited)
        for nid in sorted(node_ids):
            if nid not in visited:
                issue("WARN", "ORPHAN_UNREACHABLE_NODE",
                      f"Node '{nid}' is unreachable from entry 'phr_0' "
                      "(orphan phrase).",
                      f"Узел '{nid}' недостижим из начальной фразы "
                      "'phr_0' (осиротевший узел).", node_id=nid)
    elif len(node_ids) > 1:
        # Quest campaigns legitimately contain standalone side tasks, so
        # isolation is INFO for base nodes but WARN for custom nodes the
        # author just created and probably meant to wire into a chain.
        by_id = {str(n.get("id")): n for n in nodes if n.get("id")}
        for nid in sorted(node_ids):
            if in_deg.get(nid, 0) == 0 and not adj.get(nid):
                node = by_id.get(nid, {})
                custom = bool(node.get("custom")) or \
                    nid.startswith("custom_") or \
                    quest_pin_schema.is_kind_node(node)
                issue("WARN" if custom else "INFO",
                      "ORPHAN_ISOLATED_NODE",
                      f"Node '{nid}' is not connected to any other node "
                      "(standalone quest / orphan).",
                      f"Узел '{nid}' не связан с другими узлами.",
                      node_id=nid)

    # 2. Cycle without exit (softlock trap)
    terminals = {nid for nid, outs in adj.items() if len(outs) == 0}
    rev_adj: Dict[str, List[str]] = {nid: [] for nid in node_ids}
    for u, outs in adj.items():
        for v in outs:
            rev_adj[v].append(u)
    can_exit = set(terminals)
    q = list(terminals)
    while q:
        cur = q.pop()
        for prev in rev_adj.get(cur, []):
            if prev not in can_exit:
                can_exit.add(prev)
                q.append(prev)
    for nid in sorted(node_ids):
        if nid not in can_exit:
            issue("ERROR", "SOFTLOCK_INFINITE_LOOP",
                  f"Node '{nid}' is trapped in a cycle with no exit path "
                  "to a terminal state (player softlock).",
                  f"Узел '{nid}' заблокирован в бесконечном цикле без "
                  "выхода (софтлок игрока).", node_id=nid)

    # 3. Condlist syntax (all fields the frontend actually sends:
    # campaign nodes carry target/cond, inspector nodes target_functor/
    # cond_0 -- checking only one spelling missed half the graph).
    for n in nodes:
        nid = str(n.get("id", ""))
        for field in _CONDLIST_FIELDS:
            val = str(n.get(field) or "")
            if (val.count("{") != val.count("}")
                    or val.count("(") != val.count(")")
                    or (val.count("%") % 2 != 0)):
                issue("ERROR", "INVALID_CONDLIST_SYNTAX",
                      f"Node '{nid}' has unbalanced '{{}}', '()' or '%%' "
                      f"in '{field}': {val}",
                      f"В узле '{nid}' несбалансированные скобки в поле "
                      f"'{field}': {val}", node_id=nid)

    # 4. World references (Paket G): bound objects must still exist;
    # functor/target refs are reported with a resolved flag and only
    # become errors when the caller declares its registry complete
    # (refs_complete) -- a partial placed-object list must not flag
    # every vanilla NPC the base game provides.
    known_generic, known_by_kind = _known_by_kind(payload)
    # Bound-object existence is judged against the caller's own
    # placed/spawn lists; a server-enriched all.spawn register
    # (reference_registry + known_refs) only *resolves* bindings
    # across levels, it must not declare placed objects deleted.
    registry_given = any(k in payload
                         for k in ("placed_objects", "spawn_refs")) or (
        "known_refs" in payload and "reference_registry" not in payload)
    refs_complete = bool(payload.get("refs_complete"))
    # Paket H: completeness can be per reference kind.  all.spawn
    # proves smart_terrain/level names, but NPC character ids and
    # item/squad sections live in configs, so a global refs_complete
    # from all.spawn alone would false-error them.
    refs_complete_kinds = set(_as_string_list(
        payload.get("refs_complete_kinds")))
    references: List[Dict[str, Any]] = []
    for n in nodes:
        nid = str(n.get("id", ""))
        bound_ids = []
        if n.get("bound_object_id"):
            bound_ids.append(str(n["bound_object_id"]))
        bound_ref = n.get("bound_ref")
        if isinstance(bound_ref, dict) and bound_ref.get("id"):
            bound_ids.append(str(bound_ref["id"]))
        for bid in dict.fromkeys(bound_ids):
            resolved = _ref_resolved(bid, "bound_object",
                                     known_generic, known_by_kind)
            references.append({"node_id": nid, "ref": bid,
                               "kind": "bound_object",
                               "field": "bound_object_id",
                               "resolved": resolved})
            if registry_given and not resolved:
                issue("ERROR", "MISSING_BOUND_REFERENCE",
                      f"Node '{nid}' is bound to placed object '{bid}', "
                      "which no longer exists (deleted or other project).",
                      f"Узел '{nid}' привязан к отсутствующему объекту "
                      f"'{bid}'.", node_id=nid, ref=bid)
        for r in extract_quest_references(n):
            resolved = _ref_resolved(r["ref"], r["kind"],
                                     known_generic, known_by_kind) \
                or (r["kind"] == "task" and r["ref"] in node_ids)
            references.append({"node_id": nid, **r, "resolved": resolved})
            if (refs_complete or r["kind"] in refs_complete_kinds) \
                    and not resolved:
                issue("ERROR", "MISSING_REFERENCE",
                      f"Node '{nid}' references {r['kind']} '{r['ref']}' "
                      f"({r['field']}), which is not in the known "
                      "object/NPC/place registry.",
                      f"Узел '{nid}' ссылается на отсутствующий "
                      f"{r['kind']} '{r['ref']}'.",
                      node_id=nid, ref=r["ref"])

    # 4b. Info-portion producers (Paket H): {+info} consumed in this
    # graph but granted by no node here.  WARN only for custom nodes
    # (author probably forgot the producer wire); INFO for base
    # nodes, whose infos legitimately come from dialogs/scripts
    # outside the graph.
    info_flow = quest_pin_schema.info_portion_flow(nodes)
    _by_id = {str(n.get("id")): n for n in nodes if n.get("id")}
    _external_producers = set(
        _as_string_list(payload.get("external_info_producers")))
    for info in info_flow["without_producer"]:
        for nid in info_flow["consumed"][info]:
            node = _by_id.get(nid, {})
            custom = bool(node.get("custom")) or \
                nid.startswith("custom_") or \
                quest_pin_schema.is_kind_node(node)
            # Paket J: a mounted config/dialog grants this info --
            # proven external producer, so INFO even for custom
            # nodes instead of a "forgot the producer" warning.
            if info in _external_producers:
                issue("INFO", "INFO_EXTERNAL_PRODUCER",
                      f"Node '{nid}' waits for info-portion "
                      f"'{info}', granted by a mounted "
                      "config/dialog outside this graph.",
                      f"Узел '{nid}' ждёт инфопорцию '{info}' "
                      "из внешнего конфига/диалога.",
                      node_id=nid, ref=info)
                continue
            issue("WARN" if custom else "INFO",
                  "INFO_WITHOUT_PRODUCER",
                  f"Node '{nid}' waits for info-portion '{info}', "
                  "which no node in this graph grants (+info); "
                  "check a dialog/script outside the graph "
                  "produces it.",
                  f"Узел '{nid}' ждёт инфопорцию '{info}', которую "
                  "не выдаёт ни один узел графа.",
                  node_id=nid, ref=info)


    simulation = build_graph_simulation(
        payload=payload,
        nodes=nodes,
        edges=edges,
        node_ids=node_ids,
        adj=adj,
        in_deg=in_deg,
        terminals=terminals,
        references=references,
        info_flow=info_flow,
        known_generic=known_generic,
        known_by_kind=known_by_kind,
    )


    err_cnt = sum(1 for i in issues if i["severity"] == "ERROR")
    warn_cnt = sum(1 for i in issues if i["severity"] == "WARN")
    info_cnt = sum(1 for i in issues if i["severity"] == "INFO")
    if log_result:
        qva.append_log(
            "INFO" if err_cnt == 0 else "WARN",
            f"Graph Validation [{graph_id}]: {len(nodes)} nodes, "
            f"{len(edges)} edges -> {err_cnt} ERROR, {warn_cnt} WARN.",
            f"Проверка графа [{graph_id}]: {len(nodes)} узлов, "
            f"{len(edges)} связей -> {err_cnt} ОШИБОК, {warn_cnt} ПРЕДУПР.",
            category="quest_validator",
        )
    return {
        "ok": err_cnt == 0,
        "graph_id": graph_id,
        "node_count": len(nodes),
        "edge_count": len(edges),
        "error_count": err_cnt,
        "warn_count": warn_cnt,
        "info_count": info_cnt,
        "issues": issues,
        "references": references,
        "reference_count": len(references),
        "unresolved_reference_count":
            sum(1 for r in references if not r["resolved"]),
        "simulation": simulation,
        "pin_schema": quest_pin_schema.schema_document(),
        "pin_migration": pin_migration,
        "migrated_edges": edges,
        "node_pins": {str(n.get("id")):
                      quest_pin_schema.pins_for_node(n)
                      for n in nodes if n.get("id")},
        "info_portions": info_flow,
        "node_kinds": {kind: sum(
            1 for n in nodes
            if quest_pin_schema.node_kind(n) == kind)
            for kind in quest_pin_schema.NODE_KINDS},
        "kind_compiles": quest_pin_schema.desired_kind_compiles(
            nodes, edges),
        "refs_complete": refs_complete,
        "refs_complete_kinds": sorted(refs_complete_kinds),
        "reference_registry": payload.get("reference_registry"),
    }
