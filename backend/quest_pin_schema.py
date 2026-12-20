#!/usr/bin/env python3
"""Typed quest-graph pins (Paket H): schema, migration, validation.

Until Paket G every quest/dialog node had exactly one untyped IN and
one untyped OUT pin, and an edge was just ``{"from": a, "to": b}``
(plus an optional ``label`` on campaign/dialog edges).  This module
introduces schema version 2 without breaking any of those graphs:

Pin types (the three signal kinds X-Ray quest logic actually has):

* ``event``     -- an info-portion signal.  ``event_out`` grants
  ``+<id>_done`` in ``on_complete``; ``event_in`` waits for
  ``{+<id>_done}`` in the target condlist.  This is exactly what the
  legacy IN/OUT wiring always compiled to, so legacy edges migrate
  to ``event``.
* ``condition`` -- a boolean condlist gate.  ``condition_out`` is the
  node's completion condition (``{=functor(...)}`` groups in
  ``cond_0``/``cond``); ``condition_in`` is a gate on the target.
  Wiring condition->condition copies the source condition groups
  into the target condlist (frontend compile step).
* ``action``    -- an effect.  ``action_out`` is the node's
  ``on_complete`` effects; wiring action->action writes
  ``%=give_task(<target>)%`` into the source ``on_complete`` (the
  same mechanism campaign ``give_task`` edges already used, so those
  migrate to ``action``).  ``action_in`` means "started by an
  effect".

Compatibility rule: only same-type pins connect.  An info-portion is
not a predicate and an effect is not a boolean, so cross-type wires
(event->condition, action->condition, condition->event, ...) are
rejected by the validator and prevented in the UI instead of
silently compiling to something the author did not mean.

Migration is lossless: every original edge key is preserved, unknown
labels are kept and flagged, and already-typed edges pass through
unchanged.  ``migrate_graph`` never mutates its input.
"""
from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Tuple

PIN_SCHEMA_VERSION = 2

PIN_TYPES: Dict[str, Dict[str, str]] = {
    "event": {
        "label": "Event",
        "color": "#f59e0b",
        "description": "Info-portion signal: +<id>_done granted / "
                       "{+<id>_done} waited for.",
    },
    "condition": {
        "label": "Condition",
        "color": "#4ade80",
        "description": "Boolean condlist gate ({=functor(...)}).",
    },
    "action": {
        "label": "Action",
        "color": "#c084fc",
        "description": "Effect: on_complete functors / give_task.",
    },
}

# pin_id -> (direction, pin_type, label, source field it compiles to)
PIN_DEFS: Dict[str, Tuple[str, str, str, str]] = {
    "event_in": ("in", "event", "Wait info", "cond_0"),
    "condition_in": ("in", "condition", "Gate", "cond_0"),
    "action_in": ("in", "action", "Started by", "on_init"),
    "event_out": ("out", "event", "Done +info", "on_complete"),
    "condition_out": ("out", "condition", "Check", "cond_0"),
    "action_out": ("out", "action", "Effects", "on_complete"),
}

# Legacy pin spellings from the untyped IN/OUT era.
_LEGACY_PINS = {"in": "event_in", "out": "event_out",
                "IN": "event_in", "OUT": "event_out"}

# Edge labels that already carried a signal meaning before schema v2.
_LABEL_PIN_TYPE = {"give_task": "action", "story_flow": "event",
                   "next": "event"}


def pins_for_node(node: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Typed pins a node exposes, with whether each carries content.

    ``active`` reports whether the underlying field already contains
    the signal (e.g. an ``event_out`` whose ``on_complete`` grants an
    info-portion); inactive pins still exist and can be wired, the
    wiring then creates the content.  Dialog phrases expose the same
    schema; the frontend only renders/compiles ``event`` pins for
    them because dialog XML has no condlist/on_complete to write to.
    """
    cond = str(node.get("cond_0") or node.get("cond") or "")
    pre = str(node.get("precondition") or "")
    on_complete = str(node.get("on_complete") or "")
    on_init = str(node.get("on_init") or "")
    active = {
        "event_in": bool(re.search(r"\{\+[A-Za-z0-9_]+", cond + pre)),
        "condition_in": bool(re.search(r"\{[^}]*=[A-Za-z_]+\(",
                                       cond + pre)),
        "action_in": bool(on_init.strip()),
        "event_out": bool(re.search(r"(?<![A-Za-z0-9_])\+[A-Za-z0-9_]+",
                                    on_complete + on_init)),
        "condition_out": bool(re.search(r"\{[^}]*=[A-Za-z_]+\(",
                                        cond)),
        "action_out": bool(re.search(r"%=", on_complete)
                           or "give_task(" in on_complete),
    }
    pins = []
    for pin_id, (direction, pin_type, label, field) in PIN_DEFS.items():
        pins.append({
            "id": pin_id, "direction": direction, "type": pin_type,
            "label": label, "color": PIN_TYPES[pin_type]["color"],
            "field": field, "active": active[pin_id],
        })
    return pins


def pin_type_of(pin_id: Any) -> Optional[str]:
    spec = PIN_DEFS.get(str(pin_id or ""))
    return spec[1] if spec else None


def pins_compatible(from_pin: Any, to_pin: Any) -> bool:
    """True iff an out-pin may wire to an in-pin (same signal type)."""
    src = PIN_DEFS.get(str(from_pin or ""))
    dst = PIN_DEFS.get(str(to_pin or ""))
    if not src or not dst:
        return False
    return src[0] == "out" and dst[0] == "in" and src[1] == dst[1]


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


def validate_pin_edges(nodes: List[Dict[str, Any]],
                       edges: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Pin-level issues for migrated edges (validator issue shape)."""
    issues: List[Dict[str, Any]] = []
    node_ids = {str(n.get("id")) for n in nodes if n.get("id")}

    def issue(severity, code, en, ru, node_id=None, **extra):
        entry = {"severity": severity, "code": code,
                 "message_en": en, "message_ru": ru}
        if node_id is not None:
            entry["node_id"] = node_id
        entry.update(extra)
        issues.append(entry)

    seen_typed = set()
    for edge in edges:
        u, v = str(edge.get("from", "")), str(edge.get("to", ""))
        from_pin, to_pin = edge.get("from_pin"), edge.get("to_pin")
        for pin, role in ((from_pin, "from_pin"), (to_pin, "to_pin")):
            if pin is not None and str(pin) not in PIN_DEFS:
                issue("ERROR", "UNKNOWN_PIN",
                      f"Edge '{u} -> {v}' uses unknown {role} "
                      f"{pin!r}; known pins: {sorted(PIN_DEFS)}.",
                      f"Связь '{u} -> {v}' использует неизвестный "
                      f"{role} {pin!r}.", node_id=u or None)
        src = PIN_DEFS.get(str(from_pin or ""))
        dst = PIN_DEFS.get(str(to_pin or ""))
        if src and src[0] != "out":
            issue("ERROR", "PIN_DIRECTION_MISMATCH",
                  f"Edge '{u} -> {v}' starts at input pin "
                  f"'{from_pin}'; wires start at an OUT pin.",
                  f"Связь '{u} -> {v}' начинается на входном пине "
                  f"'{from_pin}'.", node_id=u or None)
        if dst and dst[0] != "in":
            issue("ERROR", "PIN_DIRECTION_MISMATCH",
                  f"Edge '{u} -> {v}' ends at output pin "
                  f"'{to_pin}'; wires end at an IN pin.",
                  f"Связь '{u} -> {v}' заканчивается на выходном "
                  f"пине '{to_pin}'.", node_id=v or None)
        if src and dst and src[0] == "out" and dst[0] == "in" \
                and src[1] != dst[1]:
            issue("ERROR", "INCOMPATIBLE_PIN_CONNECTION",
                  f"Edge '{u} -> {v}' wires a {src[1]} output "
                  f"('{from_pin}') to a {dst[1]} input ('{to_pin}'); "
                  f"only same-type pins connect "
                  f"({src[1]} -> {src[1]}_in).",
                  f"Связь '{u} -> {v}' соединяет {src[1]}-выход с "
                  f"{dst[1]}-входом; соединяются только пины одного "
                  f"типа.", node_id=v or None)
        declared = edge.get("pin_type")
        if declared and src and str(declared) != src[1]:
            issue("ERROR", "PIN_TYPE_MISMATCH",
                  f"Edge '{u} -> {v}' declares pin_type "
                  f"{declared!r} but '{from_pin}' is a {src[1]} pin.",
                  f"Связь '{u} -> {v}' объявляет pin_type "
                  f"{declared!r}, но '{from_pin}' — {src[1]}-пин.",
                  node_id=u or None)
        if u in node_ids and v in node_ids and src and dst:
            key = (u, v, src[1])
            if key in seen_typed:
                issue("WARN", "DUPLICATE_TYPED_EDGE",
                      f"Duplicate {src[1]} wire '{u} -> {v}'; one "
                      f"{src[1]} connection already carries it.",
                      f"Дублирующаяся {src[1]}-связь '{u} -> {v}'.",
                      node_id=v)
            seen_typed.add(key)
    return issues


_INFO_PRODUCER = re.compile(r"(?<![A-Za-z0-9_])\+([A-Za-z][A-Za-z0-9_]*)")
# Consumers live inside {...} condlist groups and several can share
# one group ("{+a_done +b_done =actor_has_item(x)}"): only the first
# carries the "{", so a naive \{\+ regex silently misses the rest
# (Paket I simulation would call such a node fireable).  Parse per
# group instead.  {-info} is the negative gate ("only while NOT
# granted") the playthrough also needs.
_INFO_GROUP = re.compile(r"\{([^{}]*)\}")
_INFO_IN_GROUP = re.compile(r"(?<![A-Za-z0-9_])([+\-])([A-Za-z][A-Za-z0-9_]*)")


def info_portion_flow(nodes: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Info-portions produced/consumed inside this graph.

    Producers: ``+info`` in on_init/on_complete and ``give_info``
    style fields.  Consumers: ``{+info}`` in cond/target/
    precondition and ``has_info``.  A consumer without an in-graph
    producer is *reported*, not automatically an error: base-game
    dialogs/scripts outside the graph grant most info-portions.
    """
    produced: Dict[str, List[str]] = {}
    consumed: Dict[str, List[str]] = {}
    consumed_negative: Dict[str, List[str]] = {}
    for node in nodes:
        nid = str(node.get("id") or "")
        for field in ("on_init", "on_complete", "give_info"):
            for info in _INFO_PRODUCER.findall(str(node.get(field) or "")):
                produced.setdefault(info, [])
                if nid not in produced[info]:
                    produced[info].append(nid)
        for field in ("cond_0", "cond", "condlist_0", "target",
                      "target_functor", "precondition", "has_info"):
            val = str(node.get(field) or "")
            hits = []
            for group in _INFO_GROUP.findall(val):
                for sign, info in _INFO_IN_GROUP.findall(group):
                    target = consumed if sign == "+" \
                        else consumed_negative
                    target.setdefault(info, [])
                    if nid not in target[info]:
                        target[info].append(nid)
            if field == "has_info":
                hits += [t.strip() for t in re.split(r"[,\s]+", val)
                         if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*",
                                         t.strip() or "")]
            for info in hits:
                consumed.setdefault(info, [])
                if nid not in consumed[info]:
                    consumed[info].append(nid)
    without = sorted(info for info in consumed if info not in produced)
    return {
        "produced": {k: produced[k] for k in sorted(produced)},
        "consumed": {k: consumed[k] for k in sorted(consumed)},
        "consumed_negative": {k: consumed_negative[k]
                              for k in sorted(consumed_negative)},
        "without_producer": without,
    }


def schema_document() -> Dict[str, Any]:
    """JSON-able schema description for API/UI consumers."""
    return {
        "version": PIN_SCHEMA_VERSION,
        "types": copy.deepcopy(PIN_TYPES),
        "pins": [
            {"id": pin_id, "direction": direction, "type": pin_type,
             "label": label, "color": PIN_TYPES[pin_type]["color"],
             "field": field}
            for pin_id, (direction, pin_type, label, field)
            in PIN_DEFS.items()
        ],
        "compatibility": "same-type only (event->event, "
                         "condition->condition, action->action)",
    }
