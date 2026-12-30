#!/usr/bin/env python3
"""Whole-graph persistence for quest/dialog authoring graphs (Paket L).

Until Paket K only individual quest/kind-node saves landed in the
overrides store; the graph as a whole (node kinds, positions, typed
wires, ``compiled_into`` provenance, edge ``compiled`` provenance)
lived only in the browser, so a reload lost Condition/Action nodes
and their wires.  Graphs now persist per project inside the project
autosave state (``projects/<project>/autosave/state_latest.json``,
key ``graphs``), keyed by ``"<kind>:<graph_id>"`` where kind is
``quest`` (graph_id = campaign file, or ``custom`` when no campaign
is mounted/loaded) or ``dialog`` (graph_id = dialog id).

This module is the structural gate for that store:

* ``validate_graph_entry`` reports every structural problem
  (duplicate/missing node ids, dangling wires, unknown node kinds
  or pins, incompatible pin pairs, non-finite positions, broken
  ``compiled_into`` provenance, oversize graphs).  A stored entry
  with problems is *corrupt*: callers must surface the problems
  instead of silently dropping nodes/wires or overwriting the entry.
* Semantic authoring errors are NOT corruption: an invalid
  condition/action expression or a self-loop wire is work in
  progress the validator already flags, so it round-trips verbatim
  and the author can fix it after a reload.
* ``normalize_graph_entry`` produces the stored shape: legacy
  untyped edges migrate to typed pins (lossless, Paket H), derived
  per-node ``pins`` lists are stripped (they are recomputed on
  load and would go stale), everything else -- node fields,
  positions, provenance -- is preserved as authored.

Backwards compatibility: autosave states written before Paket L
have no ``graphs`` key and load unchanged; campaign/dialog graphs
served fresh from the mounted configs are only replaced by a
persisted entry for the same kind+id in the same project.
"""
from __future__ import annotations

import copy
import json
from typing import Any, Dict, List, Optional, Tuple

import quest_pin_schema
from autosave_json_safe import nonfinite_number_problems

GRAPH_SCHEMA_VERSION = 1
GRAPH_KINDS = ("quest", "dialog")
CUSTOM_GRAPH_ID = "custom"
MAX_GRAPH_NODES = 2000
MAX_GRAPH_EDGES = 5000
MAX_GRAPH_BYTES = 8 * 1024 * 1024
# Paket R audit: the autosave payload capped the graphs dict at
# 512, but save_graph_payload (the per-graph API) did not -- an
# unbounded number of distinct graph_ids could grow the autosave
# state (rewritten on every save) without limit.  One shared cap
# for both write paths; updating an existing graph stays allowed.
MAX_GRAPHS_PER_PROJECT = 512
# Node/edge fields are preserved verbatim, so a crafted entry
# could nest containers thousands of levels deep and blow the
# recursion limit in json.dumps/deepcopy (500 instead of a clean
# 400).  Authored graphs are shallow (node -> compiled_into ->
# record); cap depth and container count iteratively.
MAX_GRAPH_DEPTH = 32
MAX_GRAPH_CONTAINERS = 250_000
# Paket N fuzz caps: a crafted entry must not make validation
# quadratic or return an unbounded problem list (a node carrying
# thousands of compiled_into records pointing at missing nodes
# used to hang validation and flood the error response).
MAX_COMPILED_INTO_PER_NODE = 512
MAX_PROBLEMS = 100
MAX_LABEL_CHARS = 512
MAX_TOKEN_CHARS = 1024
LAYOUT_MODES = ("serpentine", "tree")
_COMPILED_FIELDS = ("cond_0", "on_complete", "on_init")


def graph_key(kind: str, graph_id: str) -> str:
    return f"{kind}:{graph_id}"


def validate_graph_identity(kind: Any, graph_id: Any) -> List[str]:
    problems: List[str] = []
    if kind not in GRAPH_KINDS:
        problems.append(
            f"graph kind must be one of {list(GRAPH_KINDS)}, got {kind!r}")
    if not isinstance(graph_id, str) or not graph_id.strip():
        problems.append("graph_id must be a non-empty string")
    elif len(graph_id) > 256 or graph_id != graph_id.strip() \
            or any(ord(c) < 32 for c in graph_id):
        problems.append(
            "graph_id is too long, has surrounding whitespace, or "
            "contains control characters")
    return problems


def validate_graph_entry(entry: Any) -> List[str]:
    """Structural problems of a stored/payload graph entry ([] = ok)."""
    if not isinstance(entry, dict):
        return ["graph entry is not a JSON object"]
    # Reject non-finite / overflowing JSON numbers before any numeric
    # conversion or serialization (huge int -> 500, NaN/Infinity -> bad JSON).
    guard_problems = nonfinite_number_problems(entry)
    if guard_problems:
        return guard_problems
    problems: List[str] = []

    def add(problem: str) -> None:
        if len(problems) < MAX_PROBLEMS:
            problems.append(problem)
        elif len(problems) == MAX_PROBLEMS:
            problems.append(
                f"... further problems omitted (limit {MAX_PROBLEMS})")

    # Iterative depth/container walk (no recursion on untrusted
    # nesting): reject before any json.dumps/deepcopy sees it.
    stack = [(entry, 0)]
    containers = 0
    while stack:
        value, depth = stack.pop()
        if isinstance(value, (dict, list)):
            containers += 1
            if depth > MAX_GRAPH_DEPTH:
                add(f"graph entry nesting exceeds depth "
                    f"{MAX_GRAPH_DEPTH}")
                break
            if containers > MAX_GRAPH_CONTAINERS:
                add(f"graph entry has more than "
                    f"{MAX_GRAPH_CONTAINERS} nested containers")
                break
            children = (value.values() if isinstance(value, dict)
                        else value)
            stack.extend((child, depth + 1) for child in children)

    for problem in validate_graph_identity(
            entry.get("kind"), entry.get("graph_id")):
        add(problem)
    label = entry.get("label")
    if label is not None and (not isinstance(label, str)
                              or len(label) > MAX_LABEL_CHARS):
        add(f"'label' must be a string of at most "
            f"{MAX_LABEL_CHARS} characters")
    schema = entry.get("schema_version", GRAPH_SCHEMA_VERSION)
    if schema != GRAPH_SCHEMA_VERSION:
        add(
            f"unsupported graph schema_version {schema!r} "
            f"(this build reads {GRAPH_SCHEMA_VERSION})")
    layout = entry.get("layout_mode")
    if layout is not None and layout not in LAYOUT_MODES:
        add(f"unknown layout_mode {layout!r}")

    nodes = entry.get("nodes")
    edges = entry.get("edges")
    if not isinstance(nodes, list):
        add("'nodes' is not a list")
        nodes = []
    if not isinstance(edges, list):
        add("'edges' is not a list")
        edges = []
    if len(nodes) > MAX_GRAPH_NODES:
        add(
            f"graph has {len(nodes)} nodes (limit {MAX_GRAPH_NODES})")
    if len(edges) > MAX_GRAPH_EDGES:
        add(
            f"graph has {len(edges)} edges (limit {MAX_GRAPH_EDGES})")

    # All usable ids up front: compiled_into provenance checks are
    # O(1) set lookups, not a rescan of every node per record.
    all_node_ids = {
        n.get("id") for n in nodes
        if isinstance(n, dict) and isinstance(n.get("id"), str)
        and n.get("id").strip()}
    node_ids: set = set()
    for idx, node in enumerate(nodes):
        where = f"nodes[{idx}]"
        if not isinstance(node, dict):
            add(f"{where} is not an object")
            continue
        nid = node.get("id")
        if not isinstance(nid, str) or not nid.strip():
            add(f"{where} has no usable 'id'")
            continue
        if len(nid) > 256:
            add(f"node id {nid[:32]!r}... is too long")
        if nid in node_ids:
            add(f"duplicate node id '{nid}'")
        node_ids.add(nid)
        kind = str(node.get("node_kind") or "").strip()
        if kind and kind not in quest_pin_schema.NODE_KINDS:
            add(
                f"node '{nid}' has unknown node_kind {kind!r}")
        for axis in ("x", "y"):
            value = node.get(axis)
            if value is None:
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                add(f"node '{nid}' position '{axis}' must be a number")
        compiled_into = node.get("compiled_into")
        if compiled_into is not None:
            if not isinstance(compiled_into, list):
                add(
                    f"node '{nid}' compiled_into is not a list")
            elif len(compiled_into) > MAX_COMPILED_INTO_PER_NODE:
                add(
                    f"node '{nid}' has {len(compiled_into)} "
                    f"compiled_into records (limit "
                    f"{MAX_COMPILED_INTO_PER_NODE})")
            else:
                for rec in compiled_into:
                    if not isinstance(rec, dict) \
                            or not isinstance(rec.get("node_id"), str) \
                            or len(rec.get("node_id") or "") > 256 \
                            or rec.get("field") not in _COMPILED_FIELDS \
                            or not isinstance(rec.get("token"), str) \
                            or not rec.get("token") \
                            or len(rec.get("token") or "") \
                            > MAX_TOKEN_CHARS:
                        add(
                            f"node '{nid}' has a malformed "
                            f"compiled_into record: {rec!r}")
                    elif rec["node_id"] not in all_node_ids:
                        add(
                            f"node '{nid}' compiled_into points at "
                            f"missing node '{rec['node_id']}'")

    for idx, edge in enumerate(edges):
        where = f"edges[{idx}]"
        if not isinstance(edge, dict):
            add(f"{where} is not an object")
            continue
        src, dst = edge.get("from"), edge.get("to")
        for role, endpoint in (("from", src), ("to", dst)):
            if not isinstance(endpoint, str) or not endpoint:
                add(f"{where} has no usable '{role}'")
            elif endpoint not in node_ids:
                add(
                    f"{where} '{role}' points at missing node "
                    f"'{endpoint}' (dangling wire)")
        pin_type = edge.get("pin_type")
        if pin_type is not None and pin_type not in quest_pin_schema.PIN_TYPES:
            add(f"{where} has unknown pin_type {pin_type!r}")
        from_pin, to_pin = edge.get("from_pin"), edge.get("to_pin")
        for role, pin in (("from_pin", from_pin), ("to_pin", to_pin)):
            if pin is not None and str(pin) not in quest_pin_schema.PIN_DEFS:
                add(f"{where} has unknown {role} {pin!r}")
        # Half-typed: present pin must be OUT-from / IN-to.
        if bool(from_pin) != bool(to_pin) and not (
                (from_pin and str(from_pin).endswith("_out"))
                or (to_pin and str(to_pin).endswith("_in"))):
            add(f"{where} half-typed wire needs a complete typed wire")
        elif from_pin and to_pin and not quest_pin_schema.pins_compatible(from_pin, to_pin):
            add(f"{where} wires incompatible pins '{from_pin}' -> '{to_pin}'")
        if pin_type and from_pin \
                and quest_pin_schema.pin_type_of(from_pin) not in (None, pin_type):
            add(
                f"{where} pin_type {pin_type!r} does not match "
                f"from_pin '{from_pin}'")
        compiled = edge.get("compiled")
        if compiled is not None and not isinstance(compiled, dict):
            add(f"{where} 'compiled' provenance is not an object")

    selected = entry.get("selected_id")
    if selected is not None and (not isinstance(selected, str)
                                 or selected not in node_ids):
        add(
            f"selected_id {selected!r} is not a node in the graph")

    if not problems:
        try:
            size = len(json.dumps(entry, ensure_ascii=False).encode("utf-8"))
        except (TypeError, ValueError, RecursionError) as exc:
            add(f"graph entry is not JSON-serializable: {exc}")
        else:
            if size > MAX_GRAPH_BYTES:
                add(
                    f"graph entry is {size} bytes (limit {MAX_GRAPH_BYTES})")
    return problems


def normalize_graph_entry(entry: Dict[str, Any], *, project: str,
                          updated_at: str) -> Dict[str, Any]:
    """Stored shape of a valid entry (input untouched).

    Legacy edges gain typed pins; derived node ``pins`` are dropped;
    node fields/positions/provenance survive verbatim.
    """
    nodes = []
    for node in entry.get("nodes") or []:
        stored = copy.deepcopy(node)
        stored.pop("pins", None)  # derived on load, would go stale
        nodes.append(stored)
    edges = []
    for edge in entry.get("edges") or []:
        migrated, _notes = quest_pin_schema.migrate_edge(
            copy.deepcopy(edge))
        edges.append(migrated)
    return {
        "schema_version": GRAPH_SCHEMA_VERSION,
        "kind": entry.get("kind"),
        "graph_id": entry.get("graph_id"),
        "label": str(entry.get("label") or ""),
        "layout_mode": entry.get("layout_mode") or "serpentine",
        "selected_id": entry.get("selected_id"),
        "nodes": nodes,
        "edges": edges,
        "project": project,
        "updated_at": updated_at,
    }


def entry_summary(entry: Dict[str, Any]) -> Dict[str, Any]:
    nodes = entry.get("nodes") or []
    return {
        "kind": entry.get("kind"),
        "graph_id": entry.get("graph_id"),
        "node_count": len(nodes),
        "edge_count": len(entry.get("edges") or []),
        "node_kinds": {
            kind: sum(1 for n in nodes
                      if quest_pin_schema.node_kind(n) == kind)
            for kind in quest_pin_schema.NODE_KINDS
        },
        "updated_at": entry.get("updated_at", ""),
    }


def extract_entry(state: Any, kind: str,
                  graph_id: str) -> Tuple[Optional[Dict[str, Any]],
                                          List[str]]:
    """(entry, problems) for kind/graph_id inside a state dict.

    (None, []) means "no persisted graph" (including pre-Paket-L
    states without a ``graphs`` key); (None, problems) means the
    stored data is corrupt and must be reported, not replaced
    silently.
    """
    if not isinstance(state, dict):
        return None, ["autosave state is not a JSON object"]
    graphs = state.get("graphs")
    if graphs is None:
        return None, []
    if not isinstance(graphs, dict):
        return None, ["'graphs' in autosave state is not an object"]
    entry = graphs.get(graph_key(kind, graph_id))
    if entry is None:
        return None, []
    problems = validate_graph_entry(entry)
    if isinstance(entry, dict):
        if entry.get("kind") != kind or entry.get("graph_id") != graph_id:
            problems.append(
                f"stored graph identity {entry.get('kind')!r}:"
                f"{entry.get('graph_id')!r} does not match its key "
                f"'{graph_key(kind, graph_id)}'")
    if problems:
        return None, problems
    return copy.deepcopy(entry), []
