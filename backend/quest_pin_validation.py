#!/usr/bin/env python3
"""Pin-level edge validation for typed quest graphs (Paket H).

``validate_pin_edges`` checks pin ids/directions/types, duplicate typed
wires and declared ``pin_type`` consistency; ``edge_pin_type`` resolves
an edge's signal type from its declaration, pins or known label.
"""
from __future__ import annotations

from typing import Any, Dict, List

from quest_pin_pins import pin_type_of
from quest_pin_tables import PIN_DEFS, PIN_TYPES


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


def edge_pin_type(edge: Dict[str, Any]) -> str:
    declared = str(edge.get("pin_type") or "")
    if declared in PIN_TYPES:
        return declared
    for key in ("from_pin", "to_pin"):
        pin_type = pin_type_of(edge.get(key))
        if pin_type:
            return pin_type
    if edge.get("label") == "give_task":
        return "action"
    return "event"