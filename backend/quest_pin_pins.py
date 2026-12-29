#!/usr/bin/env python3
"""Typed pin model for quest-graph nodes (Paket H/K): kind lookup and
the pin list a node exposes, with per-pin activity detection.

Pure helpers over the schema tables and the expression grammar; no I/O.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from quest_pin_expr import action_tokens, condition_groups
from quest_pin_tables import KIND_NODE_KINDS, NODE_KINDS, PIN_DEFS, PIN_TYPES


def node_kind(node: Dict[str, Any]) -> str:
    """Kind of a node; absent/empty ``node_kind`` is the legacy quest.

    ``phr_*`` ids are dialog phrases everywhere in the studio, so
    they report ``dialog`` unless an explicit kind says otherwise.
    An unknown explicit kind is returned as-is so the validator can
    flag it instead of silently treating it as a quest.
    """
    raw = str((node or {}).get("node_kind") or "").strip()
    if raw:
        return raw
    if str((node or {}).get("id") or "").startswith("phr_"):
        return "dialog"
    return "quest"


def is_kind_node(node: Dict[str, Any]) -> bool:
    return node_kind(node) in KIND_NODE_KINDS


def pins_for_node(node: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Typed pins a node exposes, with whether each carries content.

    ``active`` reports whether the underlying field already contains
    the signal (e.g. an ``event_out`` whose ``on_complete`` grants an
    info-portion); inactive pins still exist and can be wired, the
    wiring then creates the content.  Which pins exist depends on
    the node kind (Paket K): quest nodes expose all six (unchanged),
    condition nodes event flow + ``condition_out``, action nodes
    event flow + ``action_in``/``action_out``, dialog phrases event
    only.  An unknown kind exposes no pins; the validator flags it.
    """
    kind = node_kind(node)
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
    if kind == "condition":
        active["condition_out"] = bool(condition_groups(node))
        active["event_in"] = active["event_out"] = True
    elif kind == "action":
        active["action_in"] = active["action_out"] = \
            bool(action_tokens(node))
        active["event_in"] = active["event_out"] = True
    allowed = NODE_KINDS.get(kind, {}).get("pins", ())
    pins = []
    for pin_id, (direction, pin_type, label, field) in PIN_DEFS.items():
        if pin_id not in allowed:
            continue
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