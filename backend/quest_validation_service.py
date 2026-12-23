#!/usr/bin/env python3
"""
backend/quest_validation_service.py — Quest / Dialog Graph Validation + Reference Extraction.

Extracted from backend/v010_core_service.py (M2.1 slice: quest_validation_service).
Provides:

1. `validate_quest_or_dialog_graph(payload)` — validates quest/dialog graphs for
   softlocks, cycles, orphans, dangling edges, condlist syntax errors, missing
   bound-object/world references, and produces a deterministic simulation playthrough.
2. `extract_quest_references(node)` — world references a quest node depends on (Paket G):
   condlist functor calls, plain target tokens, and explicit guided/bound fields.
3. Supporting reference-resolution helpers: `_known_by_kind`, `_ref_resolved`,
   `_known_reference_ids` and constants `_REF_FUNCTORS`, `_CONDLIST_FIELDS`,
   `_REF_TOKEN`, `_FUNCTOR_CALL`, `_TARGET_FUNCTOR_NAMES`, `_KIND_SOURCES`.

This module closes over `console_log.append_log` (category="quest_validator") and
`quest_pin_schema` for pin migration, kind-node validation, and info-portion flow.

`v010_core_service` keeps its own backward-compatible `validate_quest_or_dialog_graph`
and `extract_quest_references` shims closing over v010's own module-level globals
(these are pure functions of their payload, so they close over nothing but their
imports) so existing importers and tests keep working through the `v010` namespace.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

import quest_pin_schema  # noqa: E402
from console_log import append_log  # noqa: E402


# ---------------------------------------------------------------------------
# Quest validation: reference extraction & resolution constants (Paket G/J/H/K).
# ---------------------------------------------------------------------------

# Functors whose first/second argument names a world object the quest
# depends on (NPC story_id, smart terrain, item section, level, squad).
_REF_FUNCTORS: Dict[str, tuple] = {
    "actor_has_item": ("item", 0), "remove_item": ("item", 0),
    "give_item": ("item", 0), "has_item": ("item", 0),
    "talking_to_actor": ("npc", 0), "is_alive": ("npc", 0),
    "dist_to_smart_terrain_le": ("smart_terrain", 0),
    "dist_to_smart_terrain_ge": ("smart_terrain", 0),
    "squad_exist": ("smart_terrain", 0),
    "actor_on_level": ("level", 0),
    "create_squad": ("squad", 0),
    "give_task": ("task", 0),
}
_CONDLIST_FIELDS = ("target_functor", "target", "cond_0", "cond",
                    "condlist_0", "on_init", "on_complete",
                    "precondition", "action",
                    # Paket K kind-node expressions carry the same
                    # functor references as condlist/on_complete.
                    "condition_expr", "action_expr")
_REF_TOKEN = re.compile(r"^[A-Za-z0-9_.\-]+$")
_FUNCTOR_CALL = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\(([^()]*)\)")
# tm_*.ltx target_functor values are engine function names, not world
# references (the studio builder instead stores condlist+targets in
# target_functor; those plain tokens stay references).
_TARGET_FUNCTOR_NAMES = {
    "general_fetch_task", "general_bounty_task",
    "assault_task_target_functor", "fetch_task_target_functor",
    "bounty_task_target_functor", "surge_task_target_functor",
}

# Which known_refs buckets may resolve a reference of each kind.
# "target" is deliberately broad (plain target tokens mix NPC, smart
# and item names); typed kinds are strict so e.g. an item section
# named like an NPC cannot fake-resolve a talking_to_actor() ref.
_KIND_SOURCES: Dict[str, Optional[tuple]] = {
    "npc": ("npc", "profile"),
    "item": ("item",),
    "squad": ("squad",),
    "smart_terrain": ("smart_terrain",),
    "level": ("level",),
    "task": ("task",),
    "dialog": ("dialog",),
    "string": ("string",),
    "target": ("target", "npc", "profile", "smart_terrain", "item",
               "squad", "section", "level", "task", "dialog"),
    "bound_object": None,  # any bucket
}


def extract_quest_references(node: Dict[str, Any]) -> List[Dict[str, Any]]:
    """World references a quest node depends on (Paket G).

    Sources: condlist functor calls in target/cond/on_* fields, plain
    target tokens (``{=actor_has_item(x)} giver, smart`` -> giver/smart)
    and the explicit guided/bound fields. Deduped, order-stable.
    """
    refs: List[Dict[str, Any]] = []
    seen = set()

    def add(ref: str, kind: str, field: str) -> None:
        ref = str(ref or "").strip()
        if not ref or ref in ("complete", "fail", "reversed", "nil",
                               "true", "false") or not _REF_TOKEN.match(ref):
            return
        key = (ref, kind)
        if key in seen:
            return
        seen.add(key)
        refs.append({"ref": ref, "kind": kind, "field": field})

    for field in _CONDLIST_FIELDS:
        val = str(node.get(field) or "")
        if not val:
            continue
        for fname, args in _FUNCTOR_CALL.findall(val):
            spec = _REF_FUNCTORS.get(fname)
            if not spec:
                continue
            kind, arg_idx = spec
            parts = [p.strip() for p in args.split(":")]
            if arg_idx < len(parts):
                add(parts[arg_idx], kind, field)
            if fname == "create_squad" and len(parts) > 1:
                add(parts[1], "smart_terrain", field)
        if field in ("target_functor", "target"):
            plain = re.sub(r"\{[^}]*\}", " ", val)
            plain = re.sub(r"%[^%]*%", " ", plain)
            for tok in re.split(r"[,\s]+", plain):
                if field == "target_functor" and \
                        tok in _TARGET_FUNCTOR_NAMES:
                    continue
                add(tok, "target", field)
    for field, kind in (("target_smart", "smart_terrain"),
                        ("giver_id", "npc"), ("giver", "npc"),
                        ("item_section", "item")):
        if node.get(field):
            add(node[field], kind, field)
    return refs


# ---------------------------------------------------------------------------
# Reference resolution helpers.
# ---------------------------------------------------------------------------

def _known_by_kind(payload: Dict[str, Any]):
    """Return (generic_ids, {kind: ids}) from a validate payload.

    Generic ids (placed objects, spawn refs, list-form known_refs)
    resolve any kind -- they are the caller's own objects.  Dict-form
    known_refs resolve only their declared kinds (Paket J).
    """
    generic: set = set()
    by_kind: Dict[str, set] = {}
    raw = payload.get("known_refs")
    if isinstance(raw, dict):
        for kind, vals in raw.items():
            if isinstance(vals, (list, tuple, set)):
                by_kind[str(kind)] = {str(v) for v in vals if v}
    elif isinstance(raw, (list, tuple, set)):
        generic.update(str(v) for v in raw if v)
    for key in ("placed_objects", "spawn_refs"):
        for obj in payload.get(key) or []:
            if isinstance(obj, dict):
                for f in ("id", "name", "entity_name", "section",
                          "section_name", "story_id"):
                    if obj.get(f):
                        generic.add(str(obj[f]))
            elif obj:
                generic.add(str(obj))
    return generic, by_kind


def _ref_resolved(ref: str, kind: str, generic: set,
                  by_kind: Dict[str, set]) -> bool:
    if ref in generic:
        return True
    sources = _KIND_SOURCES.get(kind, (kind,))
    if sources is None:
        return any(ref in vals for vals in by_kind.values())
    return any(ref in by_kind.get(src, ()) for src in sources)


def _known_reference_ids(payload: Dict[str, Any]) -> set:
    generic, by_kind = _known_by_kind(payload)
    known = set(generic)
    for vals in by_kind.values():
        known.update(vals)
    return known


# ---------------------------------------------------------------------------
# Quest / dialog graph validation.
# ---------------------------------------------------------------------------

def validate_quest_or_dialog_graph(
    payload: Dict[str, Any],
    *,
    log_result: bool = True,
) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        payload = {}
    nodes = [n for n in (payload.get("nodes") or []) if isinstance(n, dict)]
    # Paket H: legacy untyped edges migrate to typed pins (event for
    # plain flow, action for give_task) before any check runs, so
    # old graphs validate exactly as before plus pin compatibility.
    _migrated = quest_pin_schema.migrate_graph(
        {"nodes": nodes, "edges": payload.get("edges") or [],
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
    refs_complete_kinds = {str(k) for k in
                           (payload.get("refs_complete_kinds") or [])}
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
    _external_producers = {str(i) for i in
                           (payload.get("external_info_producers")
                            or [])}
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
    simulation = {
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

    err_cnt = sum(1 for i in issues if i["severity"] == "ERROR")
    warn_cnt = sum(1 for i in issues if i["severity"] == "WARN")
    info_cnt = sum(1 for i in issues if i["severity"] == "INFO")
    if log_result:
        append_log(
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
