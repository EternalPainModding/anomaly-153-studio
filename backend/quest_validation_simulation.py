#!/usr/bin/env python3
"""
backend/quest_validation_simulation.py — Deterministic quest graph playthrough preview.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

import quest_pin_schema
from quest_validation_refs import _FUNCTOR_CALL, _ref_resolved


def build_graph_simulation(
    *,
    payload: Dict[str, Any],
    nodes: List[Dict[str, Any]],
    edges: List[Dict[str, Any]],
    node_ids: set,
    adj: Dict[str, List[str]],
    in_deg: Dict[str, int],
    terminals: set,
    references: List[Dict[str, Any]],
    info_flow: Dict[str, Any],
    known_generic: set,
    known_by_kind: Dict[str, set],
) -> Dict[str, Any]:
    # 5. Simulation preview: deterministic play order (Kahn from roots,
    # declaration order as tiebreak); cycle leftovers are appended and
    # flagged instead of silently dropped.
    order_index = {str(n.get("id")): i for i, n in enumerate(nodes)
                   if n.get("id")}
    remaining_in = dict(in_deg)
    ready = sorted((nid for nid in node_ids if remaining_in[nid] == 0),
                   key=lambda x: order_index.get(x, 0))
    sim_order: List[str] = []
    while ready:
        cur = ready.pop(0)
        sim_order.append(cur)
        for nxt in adj.get(cur, []):
            remaining_in[nxt] -= 1
            if remaining_in[nxt] == 0:
                ready.append(nxt)
        ready.sort(key=lambda x: order_index.get(x, 0))
    sim_cycle = sorted(node_ids - set(sim_order),
                       key=lambda x: order_index.get(x, 0))
    refs_by_node: Dict[str, List[Dict[str, Any]]] = {}
    for r in references:
        refs_by_node.setdefault(r["node_id"], []).append(r)

    # Paket I: info-portion playthrough.  Fixpoint over declaration
    # order: a node fires once every {+info} it waits for has been
    # granted by an already-fired node and no {-info} it forbids has
    # been granted; firing grants its own +info portions.  Infos with
    # no producer in this graph are *external* (dialogs/scripts/base
    # game): strictly they block (status blocked_external) unless the
    # caller sets simulation_assume_external, in which case they count
    # as granted from the start and are listed as assumptions -- the
    # UI must never present an assumed playthrough as proven.
    # One possible order is reported, not all interleavings
    # ({-info}-gated nodes are scheduled first, see below).
    assume_external = bool(payload.get("simulation_assume_external"))
    produced_by: Dict[str, List[str]] = {}
    waits_by: Dict[str, List[str]] = {}
    forbids_by: Dict[str, List[str]] = {}
    for info, producers in info_flow["produced"].items():
        for nid in producers:
            produced_by.setdefault(nid, []).append(info)
    for info, consumers in info_flow["consumed"].items():
        for nid in consumers:
            waits_by.setdefault(nid, []).append(info)
    for info, consumers in info_flow.get("consumed_negative",
                                         {}).items():
        for nid in consumers:
            forbids_by.setdefault(nid, []).append(info)
    external_infos = sorted(info_flow["without_producer"])
    # Paket J: give_task start conditions.  A node whose task is
    # started by another node's on_complete/action (or an Action
    # wire) cannot fire before at least one giver fired -- in the
    # engine the task simply does not exist before give_task runs.
    # Multiple givers are OR (any one starts it).  give_task targets
    # outside the graph are external task starts, reported with
    # whether the task id resolved in the registry.
    task_givers: Dict[str, List[str]] = {}
    external_task_starts: List[Dict[str, Any]] = []

    def _note_give_task(source: str, target: str) -> None:
        if not target or target == source:
            return
        if target in node_ids:
            givers = task_givers.setdefault(target, [])
            if source not in givers:
                givers.append(source)
        else:
            entry = {"from": source, "task": target,
                     "resolved": _ref_resolved(
                         target, "task", known_generic, known_by_kind)}
            if entry not in external_task_starts:
                external_task_starts.append(entry)

    for n in nodes:
        nid = str(n.get("id") or "")
        if not nid:
            continue
        for field in ("on_complete", "action", "on_init",
                      "action_expr"):
            for fname, args in _FUNCTOR_CALL.findall(
                    str(n.get(field) or "")):
                if fname == "give_task":
                    _note_give_task(
                        nid, args.split(":")[0].strip().strip("\"'"))
    for e in edges:
        if e.get("pin_type") == "action" or \
                e.get("label") == "give_task":
            _note_give_task(str(e.get("from", "")),
                            str(e.get("to", "")))
    # Functor gates {=functor(...)} / {!functor(...)}: the simulation
    # cannot evaluate engine functors, so they are listed per node
    # and a playthrough that relied on ignoring them is never
    # reported as proven complete.
    functor_gates: Dict[str, List[str]] = {}
    for n in nodes:
        nid = str(n.get("id") or "")
        if not nid:
            continue
        gates = []
        for field in ("cond_0", "cond", "condlist_0", "target",
                      "target_functor", "precondition",
                      "condition_expr"):
            _val = str(n.get(field) or "")
            if field == "condition_expr":
                _val = quest_pin_schema.normalize_condition_expr(
                    _val)[0] or ""
            for group in re.findall(r"\{([^}]*)\}", _val):
                for fname, args in _FUNCTOR_CALL.findall(group):
                    label = f"{fname}({args})" if args else fname
                    if label not in gates:
                        gates.append(label)
        if gates:
            functor_gates[nid] = gates
    # External infos a mounted config/dialog actually grants (Paket J
    # config index): still external to the graph, but no longer
    # "nobody produces this" -- the UI labels the difference.
    external_producers = {str(i) for i in
                          (payload.get("external_info_producers")
                           or [])}
    external_with_producer = sorted(
        i for i in external_infos if i in external_producers)
    # Paket K: event flow through Condition/Action nodes is a node
    # dependency, not an info-portion (kind nodes grant no
    # +<kind>_done -- no task exists to grant it).  A kind node fires
    # only after its event predecessors fired; a quest wired from a
    # kind node only after that kind node fired (its cond_0 also
    # carries the compiled {+<quest>_done}/gate tokens).  Legacy
    # quest->quest event wires keep pure info-portion semantics.
    _kind_by_id = {str(n.get("id")): quest_pin_schema.node_kind(n)
                   for n in nodes if n.get("id")}
    kind_deps: Dict[str, List[str]] = {}
    for e in edges:
        u, v = str(e.get("from", "")), str(e.get("to", ""))
        if u not in _kind_by_id or v not in _kind_by_id or u == v:
            continue
        if quest_pin_schema.edge_pin_type(e) != "event":
            continue
        if _kind_by_id[u] in quest_pin_schema.KIND_NODE_KINDS or \
                _kind_by_id[v] in quest_pin_schema.KIND_NODE_KINDS:
            deps = kind_deps.setdefault(v, [])
            if u not in deps:
                deps.append(u)
    granted = set(external_infos) if assume_external else set()
    declared = [str(n.get("id")) for n in nodes if n.get("id")]
    # {-info} gates only hold *before* the info is granted, so nodes
    # carrying one are scheduled ahead of plain nodes each pass --
    # otherwise declaration order alone would report a false block
    # for a node the player can legitimately finish first.
    declared.sort(key=lambda nid: (0 if forbids_by.get(nid) else 1,
                                   order_index.get(nid, 0)))
    fired: List[str] = []
    fired_set = set()
    progress = True
    while progress:
        progress = False
        for nid in declared:
            if nid in fired_set:
                continue
            givers = task_givers.get(nid, [])
            if all(info in granted for info in waits_by.get(nid, [])) \
                    and not any(info in granted
                                for info in forbids_by.get(nid, [])) \
                    and (not givers
                         or any(g in fired_set for g in givers)) \
                    and all(d in fired_set
                            for d in kind_deps.get(nid, [])):
                fired.append(nid)
                fired_set.add(nid)
                granted.update(produced_by.get(nid, []))
                progress = True
    playthrough: List[Dict[str, Any]] = []
    granted_so_far = set(external_infos) if assume_external else set()
    for step_no, nid in enumerate(fired, 1):
        playthrough.append({
            "step": step_no, "node_id": nid, "status": "fires",
            "waits_for": sorted(waits_by.get(nid, [])),
            "external_waits": sorted(
                i for i in waits_by.get(nid, [])
                if i in info_flow["without_producer"]),
            "produces": sorted(produced_by.get(nid, [])),
            "granted_before": sorted(granted_so_far),
            "task_started_by": sorted(task_givers.get(nid, [])),
            "node_kind": _kind_by_id.get(nid, "quest"),
            "after_nodes": sorted(kind_deps.get(nid, [])),
            "functor_gates": functor_gates.get(nid, []),
        })
        granted_so_far.update(produced_by.get(nid, []))
    blocked: List[str] = []
    for nid in declared:
        if nid in fired_set:
            continue
        blocked.append(nid)
        waiting = sorted(i for i in waits_by.get(nid, [])
                         if i not in granted)
        external_waiting = [i for i in waiting
                            if i in info_flow["without_producer"]]
        neg_blocked = sorted(i for i in forbids_by.get(nid, [])
                             if i in granted)
        playthrough.append({
            "step": None, "node_id": nid,
            "status": ("blocked_external"
                       if waiting
                       and len(external_waiting) == len(waiting)
                       and not neg_blocked
                       and not [g for g in task_givers.get(nid, [])
                                if g not in fired_set]
                       and not [d for d in kind_deps.get(nid, [])
                                if d not in fired_set]
                       else "blocked"),
            "waits_for": sorted(waits_by.get(nid, [])),
            "waiting_for": waiting,
            "external_waiting": external_waiting,
            "waiting_producers": {
                i: info_flow["produced"].get(i, [])
                for i in waiting if i not in external_waiting},
            "blocked_by_negative": neg_blocked,
            "produces": sorted(produced_by.get(nid, [])),
            "granted_before": sorted(granted),
            "task_started_by": sorted(task_givers.get(nid, [])),
            "waiting_task_givers": sorted(
                g for g in task_givers.get(nid, [])
                if g not in fired_set),
            "node_kind": _kind_by_id.get(nid, "quest"),
            "waiting_for_nodes": sorted(
                d for d in kind_deps.get(nid, [])
                if d not in fired_set),
            "functor_gates": functor_gates.get(nid, []),
        })
    step_by_node = {s["node_id"]: s for s in playthrough}
    return {
        "order": sim_order + sim_cycle,
        "roots": [nid for nid in sim_order if in_deg.get(nid, 0) == 0],
        "terminals": sorted(terminals,
                            key=lambda x: order_index.get(x, 0)),
        "cycle_nodes": sim_cycle,
        "steps": [{"node_id": nid,
                   "references": refs_by_node.get(nid, []),
                   "status": step_by_node.get(nid, {}).get("status"),
                   "produces": step_by_node.get(nid, {}).get(
                       "produces", []),
                   "waiting_for": step_by_node.get(nid, {}).get(
                       "waiting_for", [])}
                  for nid in sim_order + sim_cycle],
        "playthrough": playthrough,
        "fired": fired,
        "blocked": blocked,
        "assume_external": assume_external,
        "external_infos": external_infos,
        "external_infos_with_producer": external_with_producer,
        "task_givers": {k: sorted(v)
                        for k, v in sorted(task_givers.items())},
        "external_task_starts": external_task_starts,
        "functor_gates": functor_gates,
        "kind_deps": {k: sorted(v)
                      for k, v in sorted(kind_deps.items())},
        "functor_truth": "not_evaluated",
        "proven_complete": bool(declared) and not blocked
        and not functor_gates and not external_infos,
        "granted_infos": sorted(granted),
        "complete": bool(declared) and not blocked,
    }
