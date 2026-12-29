#!/usr/bin/env python3
"""Schema v2 data tables for typed quest-graph pins (Paket H/K).

Pure data plus the JSON-able schema document builder: no validation
or migration logic.  ``PIN_SCHEMA_VERSION`` plus the pin type
descriptions, the pin-id -> (direction, type, label, compiled field)
table, the legacy spellings, the node-kind table, and
``schema_document()`` rendering them for API/UI consumers.
"""
from __future__ import annotations

import copy
from typing import Any, Dict, Tuple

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

# Paket K node kinds.  ``quest`` is the legacy task node (also the
# meaning of a missing ``node_kind``); ``dialog`` is the legacy
# ``phr_*`` phrase node.  ``condition``/``action`` are authoring
# nodes that compile into neighbouring quest fields (see the facade
# module docstring) and expose only the pins that mean something for
# them: a condition node *is* a gate (condition_out + event flow
# through), an action node *is* an effect (action in/out + event flow
# through).
NODE_KINDS: Dict[str, Dict[str, Any]] = {
    "quest": {
        "label": "Quest",
        "color": "#38bdf8",
        "description": "Task node; compiles to an LTX task section.",
        "pins": ("event_in", "condition_in", "action_in",
                 "event_out", "condition_out", "action_out"),
    },
    "condition": {
        "label": "Condition",
        "color": "#4ade80",
        "description": "Condlist gate (condition_expr); compiles its "
                       "{...} group(s) into the wired quest cond_0. "
                       "Never a task section.",
        "pins": ("event_in", "event_out", "condition_out"),
        "expr_field": "condition_expr",
    },
    "action": {
        "label": "Action",
        "color": "#c084fc",
        "description": "Effect list (action_expr); compiles into the "
                       "wired quest on_complete/on_init. Never a "
                       "task section.",
        "pins": ("event_in", "event_out", "action_in", "action_out"),
        "expr_field": "action_expr",
    },
    "dialog": {
        "label": "Dialog phrase",
        "color": "#818cf8",
        "description": "Legacy phr_* dialog phrase; Event pins only "
                       "(dialog XML has no condlist/on_complete).",
        "pins": ("event_in", "event_out"),
    },
}

KIND_NODE_KINDS = ("condition", "action")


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
        "node_kinds": {
            kind: {"label": spec["label"], "color": spec["color"],
                   "description": spec["description"],
                   "pins": list(spec["pins"]),
                   **({"expr_field": spec["expr_field"]}
                      if "expr_field" in spec else {})}
            for kind, spec in NODE_KINDS.items()
        },
    }