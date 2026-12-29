#!/usr/bin/env python3
"""Schema-v2 migration for quest graphs (Paket H): edge typing and the
lossless graph-level copy plus migration report.

``migrate_graph`` never mutates its input; every original key is
preserved and already-typed edges pass through unchanged.
"""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

from quest_pin_pins import pin_type_of, pins_for_node
from quest_pin_tables import (_LABEL_PIN_TYPE, _LEGACY_PINS,
                             PIN_SCHEMA_VERSION)


def migrate_edge(edge: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """Return (schema-v2 edge, migration notes); input untouched.

    Every original key survives.  Already-typed edges pass through;
    legacy IN/OUT spellings and known labels map to their signal
    type; an unknown label is preserved and reported, and the edge
    falls back to ``event`` (the historical flow meaning) rather
    than being dropped.
    """
    out = dict(edge)
    notes: List[str] = []
    from_pin = out.get("from_pin")
    to_pin = out.get("to_pin")
    for key in ("from_pin", "to_pin"):
        val = out.get(key)
        if isinstance(val, str) and val in _LEGACY_PINS:
            out[key] = _LEGACY_PINS[val]
            notes.append(f"legacy pin {val!r} -> {out[key]!r}")
    from_pin, to_pin = out.get("from_pin"), out.get("to_pin")
    if from_pin or to_pin:
        # Typed (or half-typed) edge: fill only the missing side from
        # the present side's type so validation can judge the pair.
        known = pin_type_of(from_pin) or pin_type_of(to_pin)
        if known:
            if not from_pin:
                out["from_pin"] = f"{known}_out"
                notes.append("from_pin inferred from to_pin type")
            if not to_pin:
                out["to_pin"] = f"{known}_in"
                notes.append("to_pin inferred from from_pin type")
            if not out.get("pin_type"):
                out["pin_type"] = known
        return out, notes
    label = str(out.get("label") or "")
    pin_type = _LABEL_PIN_TYPE.get(label)
    if label and pin_type is None:
        notes.append(f"unknown edge label {label!r} preserved; "
                     "treated as event flow")
        pin_type = "event"
    if pin_type is None:
        pin_type = "event"
        notes.append("legacy untyped edge -> event")
    elif label:
        notes.append(f"label {label!r} -> {pin_type}")
    out["from_pin"] = f"{pin_type}_out"
    out["to_pin"] = f"{pin_type}_in"
    out["pin_type"] = pin_type
    out["migrated_from"] = label or "legacy_untyped"
    return out, notes


def migrate_graph(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Schema-v2 copy of a graph payload plus a migration report.

    Nodes gain a derived ``pins`` list (not persisted by the save
    path, which picks its fields explicitly); edges gain
    ``from_pin``/``to_pin``/``pin_type``.  Nothing is removed.
    """
    if not isinstance(payload, dict):
        payload = {}
    nodes = [dict(n) for n in (payload.get("nodes") or [])
             if isinstance(n, dict)]
    for node in nodes:
        node["pins"] = pins_for_node(node)
    edges, report_notes = [], []
    legacy = 0
    for raw in payload.get("edges") or []:
        if not isinstance(raw, dict):
            continue
        edge, notes = migrate_edge(raw)
        if edge.get("migrated_from"):
            legacy += 1
        for note in notes:
            report_notes.append(
                f"{raw.get('from')} -> {raw.get('to')}: {note}")
        edges.append(edge)
    migrated = dict(payload)
    migrated["nodes"] = nodes
    migrated["edges"] = edges
    migrated["pin_schema_version"] = PIN_SCHEMA_VERSION
    migrated["pin_migration"] = {
        "from_version": payload.get("pin_schema_version", 1),
        "to_version": PIN_SCHEMA_VERSION,
        "edge_count": len(edges),
        "legacy_edges_migrated": legacy,
        "notes": report_notes,
    }
    return migrated