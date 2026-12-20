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

Paket K adds real Condition/Action *node kinds* on top of the pins:
a node may carry ``node_kind`` = ``condition`` (with a
``condition_expr`` condlist gate) or ``action`` (with an
``action_expr`` effect list).  Absent ``node_kind`` means the legacy
quest/task node, so every existing graph (campaigns, the 22-node
Promzone base) keeps its meaning unchanged.  Kind nodes are
authoring nodes, never tasks: they compile into neighbouring quest
fields (condlist groups into ``cond_0``, effects into
``on_complete``/``on_init``) instead of becoming LTX task sections
that would show up in the PDA.  ``desired_kind_compiles`` is the
single source of truth for those tokens; the frontend sync
(``studio_quest_wire.js``) writes exactly them with provenance, and
the validator flags a graph whose fields no longer contain them
(stale compile) instead of pretending the wires still mean it.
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

# Paket K node kinds.  ``quest`` is the legacy task node (also the
# meaning of a missing ``node_kind``); ``dialog`` is the legacy
# ``phr_*`` phrase node.  ``condition``/``action`` are authoring
# nodes that compile into neighbouring quest fields (see module
# docstring) and expose only the pins that mean something for them:
# a condition node *is* a gate (condition_out + event flow through),
# an action node *is* an effect (action in/out + event flow through).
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


# --- Condition/Action expression grammar ---------------------------
# condition_expr: one or more condlist groups "{+info =functor(x)}",
# or bare gate tokens ("+info", "-info", "=functor(x)", "!functor(x)")
# which normalize into a single group.  Effects (%=...%) and bare
# words are rejected: a condition that secretly grants something, or
# a typo'd word the engine would ignore, must not compile quietly.
_COND_TOKEN = re.compile(
    r"^(?:[+\-][A-Za-z][A-Za-z0-9_]*"
    r"|[=!][A-Za-z_][A-Za-z0-9_]*\([^(){}%]*\))$")
# action_expr: effect tokens "%=functor(args)%", "+info"/"-info", or
# a bare functor call "give_task(x)" which normalizes to the %=...%
# spelling.  Condlist groups and bare words are rejected.
_ACTION_TOKEN = re.compile(
    r"^(?:%=[A-Za-z_][A-Za-z0-9_]*\([^(){}%]*\)%"
    r"|[+\-][A-Za-z][A-Za-z0-9_]*"
    r"|[A-Za-z_][A-Za-z0-9_]*\([^(){}%]*\))$")


def normalize_condition_expr(expr: Any) -> Tuple[Optional[str], str]:
    """(canonical condition_expr, error); canonical None on error."""
    text = " ".join(str(expr or "").split())
    if not text:
        return None, "condition_expr is empty"
    if "%" in text:
        return None, ("condition_expr must not contain %=...% effects; "
                      "effects belong on an Action node")
    if "{" in text or "}" in text:
        groups = re.findall(r"\{[^{}]*\}", text)
        rest = re.sub(r"\{[^{}]*\}", " ", text).strip()
        if rest or not groups:
            return None, ("condition_expr groups must be complete "
                          "{...} condlist groups with nothing outside")
        canonical = []
        for group in groups:
            tokens = group[1:-1].split()
            if not tokens or not all(_COND_TOKEN.match(t)
                                     for t in tokens):
                return None, (f"invalid condition token(s) in "
                              f"{group!r}; expected +info, -info, "
                              f"=functor(args) or !functor(args)")
            canonical.append("{" + " ".join(tokens) + "}")
        return " ".join(canonical), ""
    tokens = text.split()
    if not all(_COND_TOKEN.match(t) for t in tokens):
        return None, ("invalid condition token(s); expected +info, "
                      "-info, =functor(args) or !functor(args)")
    return "{" + " ".join(tokens) + "}", ""


def normalize_action_expr(expr: Any) -> Tuple[Optional[str], str]:
    """(canonical action_expr, error); canonical None on error."""
    text = " ".join(str(expr or "").split())
    if not text:
        return None, "action_expr is empty"
    if "{" in text or "}" in text:
        return None, ("action_expr must not contain {...} condlist "
                      "groups; gates belong on a Condition node")
    tokens = text.split()
    canonical = []
    for tok in tokens:
        if not _ACTION_TOKEN.match(tok):
            return None, (f"invalid action token {tok!r}; expected "
                          f"%=functor(args)%, +info, -info or a bare "
                          f"functor(args) call")
        if tok[0].isalpha() or tok[0] == "_":
            tok = f"%={tok}%"
        canonical.append(tok)
    return " ".join(canonical), ""


def condition_groups(node: Dict[str, Any]) -> List[str]:
    """Canonical {...} groups of a condition node ([] if invalid)."""
    canonical, _ = normalize_condition_expr(node.get("condition_expr"))
    return re.findall(r"\{[^{}]*\}", canonical or "")


def action_tokens(node: Dict[str, Any]) -> List[str]:
    """Canonical effect tokens of an action node ([] if invalid)."""
    canonical, _ = normalize_action_expr(node.get("action_expr"))
    return (canonical or "").split()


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


def desired_kind_compiles(nodes: List[Dict[str, Any]],
                          edges: List[Dict[str, Any]]
                          ) -> List[Dict[str, Any]]:
    """Tokens Condition/Action wiring must compile into quest fields.

    Single source of truth (frontend ``syncKindCompiles`` mirrors
    it): each entry is ``{node_id, field, token, source_ids}`` --
    ``token`` must be present in that quest node's ``field`` for the
    graph to mean what its wires say.  Rules:

    * Event flow through kind nodes (quest A -> [kind chain] ->
      quest B): B's ``cond_0`` waits ``{+A_done}`` plus every
      condition group in the chain; action effects in the chain go
      to A's ``on_complete`` (they run when A completes), or to B's
      ``on_init`` when the chain has no quest predecessor.  A also
      grants ``+A_done`` like any quest event-out wire.  Kind nodes
      never grant ``+<kind>_done`` -- no task exists to grant it.
    * Condition ``condition_out`` -> quest ``condition_in``: the
      group(s) go into the quest ``cond_0``.
    * Quest ``action_out`` -> Action ``action_in``: effects go into
      the quest ``on_complete``.  Action ``action_out`` -> quest
      ``action_in``: effects go into the quest ``on_init``.
    * A terminal Action (quest predecessor, no event-out) compiles
      its effects into the predecessor's ``on_complete`` -- the
      same as wiring it with an action wire.

    Invalid expressions contribute nothing (the validator errors on
    them separately); quest<->quest wires are not kind compiles and
    keep their Paket H/I provenance on the edge itself.
    """
    by_id = {str(n.get("id")): n for n in nodes if n.get("id")}
    kinds = {nid: node_kind(n) for nid, n in by_id.items()}
    event_in: Dict[str, List[str]] = {}
    event_out: Dict[str, List[str]] = {}
    for edge in edges:
        u, v = str(edge.get("from", "")), str(edge.get("to", ""))
        if u not in by_id or v not in by_id or u == v:
            continue
        if edge_pin_type(edge) == "event":
            event_in.setdefault(v, []).append(u)
            event_out.setdefault(u, []).append(v)

    desired: Dict[Tuple[str, str, str], Dict[str, Any]] = {}

    def want(node_id: str, field: str, token: str, source_id: str):
        if not token or kinds.get(node_id) != "quest":
            return
        entry = desired.setdefault(
            (node_id, field, token),
            {"node_id": node_id, "field": field, "token": token,
             "source_ids": []})
        if source_id not in entry["source_ids"]:
            entry["source_ids"].append(source_id)

    def kind_ancestors(start_ids: List[str]):
        """(quest predecessor ids, kind nodes) walking event wires
        backwards through kind nodes only (cycle-safe)."""
        quest_preds: List[str] = []
        kind_nodes: List[Dict[str, Any]] = []
        seen = set()
        stack = list(start_ids)
        while stack:
            cur = stack.pop()
            if cur in seen or cur not in by_id:
                continue
            seen.add(cur)
            if kinds[cur] == "quest":
                if cur not in quest_preds:
                    quest_preds.append(cur)
                continue
            if kinds[cur] not in KIND_NODE_KINDS:
                continue
            kind_nodes.append(by_id[cur])
            stack.extend(event_in.get(cur, []))
        return quest_preds, kind_nodes

    # Event flow into a quest through a kind chain.
    for nid, node in by_id.items():
        if kinds[nid] != "quest":
            continue
        kind_preds = [p for p in event_in.get(nid, [])
                       if kinds.get(p) in KIND_NODE_KINDS]
        if not kind_preds:
            continue
        quest_preds, chain = kind_ancestors(kind_preds)
        for pred in sorted(quest_preds):
            want(nid, "cond_0", "{+" + pred + "_done}", pred)
        for knode in chain:
            kid = str(knode.get("id"))
            if kinds[kid] == "condition":
                for group in condition_groups(knode):
                    want(nid, "cond_0", group, kid)
            else:
                for tok in action_tokens(knode):
                    if quest_preds:
                        for pred in sorted(quest_preds):
                            want(pred, "on_complete", tok, kid)
                    else:
                        want(nid, "on_init", tok, kid)

    for nid, node in by_id.items():
        if kinds[nid] not in KIND_NODE_KINDS:
            continue
        # Quest event-out into a kind node grants +<quest>_done,
        # exactly like a quest->quest event wire.
        for pred in event_in.get(nid, []):
            if kinds.get(pred) == "quest":
                want(pred, "on_complete", f"+{pred}_done", nid)
        # Terminal action: effects run on predecessor completion.
        if kinds[nid] == "action" and not event_out.get(nid):
            quest_preds, _chain = kind_ancestors([nid])
            for pred in sorted(quest_preds):
                for tok in action_tokens(node):
                    want(pred, "on_complete", tok, nid)

    # Typed provider wires.
    for edge in edges:
        u, v = str(edge.get("from", "")), str(edge.get("to", ""))
        if u not in by_id or v not in by_id:
            continue
        pin_type = edge_pin_type(edge)
        if pin_type == "condition" and kinds[u] == "condition" \
                and kinds[v] == "quest":
            for group in condition_groups(by_id[u]):
                want(v, "cond_0", group, u)
        elif pin_type == "action" and kinds[u] == "quest" \
                and kinds[v] == "action":
            for tok in action_tokens(by_id[v]):
                want(u, "on_complete", tok, v)
        elif pin_type == "action" and kinds[u] == "action" \
                and kinds[v] == "quest":
            for tok in action_tokens(by_id[u]):
                want(v, "on_init", tok, u)

    return [desired[key] for key in sorted(desired)]


def _token_present(field_value: str, token: str) -> bool:
    if token.startswith("{"):
        return token in field_value
    return token in field_value.split()


def validate_node_kinds(nodes: List[Dict[str, Any]],
                        edges: List[Dict[str, Any]]
                        ) -> List[Dict[str, Any]]:
    """Node-kind issues: unknown kind, bad/empty expression, pins a
    kind does not expose, kind nodes that gate/run nothing, and
    stale compiles (desired token missing from the quest field)."""
    issues: List[Dict[str, Any]] = []

    def issue(severity, code, en, ru, node_id=None, **extra):
        entry = {"severity": severity, "code": code,
                 "message_en": en, "message_ru": ru}
        if node_id is not None:
            entry["node_id"] = node_id
        entry.update(extra)
        issues.append(entry)

    by_id = {str(n.get("id")): n for n in nodes if n.get("id")}
    kinds = {nid: node_kind(n) for nid, n in by_id.items()}
    for nid, node in by_id.items():
        kind = kinds[nid]
        if kind not in NODE_KINDS:
            issue("ERROR", "UNKNOWN_NODE_KIND",
                  f"Node '{nid}' has unknown node_kind {kind!r}; "
                  f"known kinds: {sorted(NODE_KINDS)} (absent = "
                  f"quest).",
                  f"Узел '{nid}' имеет неизвестный node_kind "
                  f"{kind!r}.", node_id=nid)
            continue
        if kind in KIND_NODE_KINDS:
            field = NODE_KINDS[kind]["expr_field"]
            normalize = (normalize_condition_expr
                         if kind == "condition"
                         else normalize_action_expr)
            canonical, error = normalize(node.get(field))
            if canonical is None:
                empty = not str(node.get(field) or "").strip()
                issue("ERROR",
                      f"{kind.upper()}_EXPR_"
                      f"{'EMPTY' if empty else 'INVALID'}",
                      f"{NODE_KINDS[kind]['label']} node '{nid}': "
                      f"{error}; it compiles to nothing until fixed.",
                      f"Узел '{nid}': {error}.", node_id=nid)
            if node.get("bound_object_id") or node.get("bound_ref"):
                issue("WARN", "KIND_NODE_BOUND_OBJECT",
                      f"{NODE_KINDS[kind]['label']} node '{nid}' is "
                      f"bound to a placed object; bindings belong "
                      f"on quest nodes, the binding is ignored here.",
                      f"Узел '{nid}' привязан к объекту; привязки "
                      f"относятся к квестовым узлам.", node_id=nid)

    # Pins must exist on the endpoint's kind.
    for edge in edges:
        u, v = str(edge.get("from", "")), str(edge.get("to", ""))
        for nid, pin_key in ((u, "from_pin"), (v, "to_pin")):
            pin = edge.get(pin_key)
            if nid not in by_id or not pin or str(pin) not in PIN_DEFS:
                continue
            kind = kinds[nid]
            if kind in NODE_KINDS and \
                    str(pin) not in NODE_KINDS[kind]["pins"]:
                issue("ERROR", "PIN_NOT_ON_NODE_KIND",
                      f"Edge '{u} -> {v}' uses pin '{pin}', which a "
                      f"{kind} node does not expose (pins: "
                      f"{', '.join(NODE_KINDS[kind]['pins'])}).",
                      f"Связь '{u} -> {v}' использует пин '{pin}', "
                      f"которого нет у узла типа {kind}.",
                      node_id=nid)

    # Kind nodes that gate/run nothing downstream.
    event_out: Dict[str, List[str]] = {}
    typed_out: Dict[str, List[str]] = {}
    typed_in: Dict[str, List[str]] = {}
    for edge in edges:
        u, v = str(edge.get("from", "")), str(edge.get("to", ""))
        if u not in by_id or v not in by_id:
            continue
        if edge_pin_type(edge) == "event":
            event_out.setdefault(u, []).append(v)
        else:
            typed_out.setdefault(u, []).append(v)
            typed_in.setdefault(v, []).append(u)

    def reaches_quest(start: str) -> bool:
        seen, stack = set(), list(event_out.get(start, []))
        while stack:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            if kinds.get(cur) == "quest":
                return True
            stack.extend(event_out.get(cur, []))
        return False

    for nid in by_id:
        kind = kinds[nid]
        if kind == "condition" and not reaches_quest(nid) \
                and not typed_out.get(nid):
            issue("WARN", "CONDITION_NODE_NO_CONSUMER",
                  f"Condition node '{nid}' gates nothing: wire its "
                  f"Condition OUT (or Event OUT) into a quest node "
                  f"or its group never reaches a condlist.",
                  f"Узел-условие '{nid}' ничего не ограничивает.",
                  node_id=nid)
        if kind == "action" and not reaches_quest(nid) \
                and not typed_out.get(nid) and not typed_in.get(nid) \
                and event_out.get(nid):
            # Terminal actions (no event-out) compile into their
            # predecessor; an action wired into a dead-end chain
            # compiles nowhere.
            issue("WARN", "ACTION_NODE_NO_TARGET",
                  f"Action node '{nid}' runs nowhere: its event "
                  f"chain reaches no quest node, so its effects "
                  f"never compile into on_complete/on_init.",
                  f"Узел-действие '{nid}' никуда не ведёт.",
                  node_id=nid)

    # Stale compile: wires promise tokens the quest fields lack.
    for want in desired_kind_compiles(nodes, edges):
        target = by_id.get(want["node_id"], {})
        value = str(target.get(want["field"]) or "")
        if not _token_present(value, want["token"]):
            issue("ERROR", "KIND_NODE_COMPILE_STALE",
                  f"Quest '{want['node_id']}' {want['field']} is "
                  f"missing compiled token {want['token']!r} from "
                  f"{'/'.join(want['source_ids'])}; the wire exists "
                  f"but the field no longer carries it (hand edit?). "
                  f"Rewire or edit the Condition/Action node to "
                  f"resync before saving/exporting.",
                  f"В поле {want['field']} узла "
                  f"'{want['node_id']}' нет скомпилированного "
                  f"токена {want['token']!r}.",
                  node_id=want["node_id"], ref=want["token"])
    return issues


def info_portion_flow(nodes: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Info-portions produced/consumed inside this graph.

    Producers: ``+info`` in on_init/on_complete and ``give_info``
    style fields, plus an Action node's ``action_expr``.  Consumers:
    ``{+info}`` in cond/target/precondition and ``has_info``, plus a
    Condition node's ``condition_expr``.  A consumer without an
    in-graph producer is *reported*, not automatically an error:
    base-game dialogs/scripts outside the graph grant most
    info-portions.
    """
    produced: Dict[str, List[str]] = {}
    consumed: Dict[str, List[str]] = {}
    consumed_negative: Dict[str, List[str]] = {}
    for node in nodes:
        nid = str(node.get("id") or "")
        for field in ("on_init", "on_complete", "give_info",
                      "action_expr"):
            for info in _INFO_PRODUCER.findall(str(node.get(field) or "")):
                produced.setdefault(info, [])
                if nid not in produced[info]:
                    produced[info].append(nid)
        for field in ("cond_0", "cond", "condlist_0", "target",
                      "target_functor", "precondition", "has_info",
                      "condition_expr"):
            val = str(node.get(field) or "")
            if field == "condition_expr":
                val = normalize_condition_expr(val)[0] or ""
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
        "node_kinds": {
            kind: {"label": spec["label"], "color": spec["color"],
                   "description": spec["description"],
                   "pins": list(spec["pins"]),
                   **({"expr_field": spec["expr_field"]}
                      if "expr_field" in spec else {})}
            for kind, spec in NODE_KINDS.items()
        },
    }
