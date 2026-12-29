#!/usr/bin/env python3
"""Node-kind validation and the compile-token source of truth (Paket K).

``desired_kind_compiles`` is the single source of truth for the tokens
Condition/Action wiring must compile into quest fields (the frontend
``syncKindCompiles`` mirrors it); ``validate_node_kinds`` reports
unknown kinds, bad expressions, pins a kind does not expose, dead
kind nodes and stale compiles.
"""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

from quest_pin_expr import (action_tokens, condition_groups,
                           normalize_action_expr, normalize_condition_expr)
from quest_pin_pins import node_kind
from quest_pin_tables import KIND_NODE_KINDS, NODE_KINDS, PIN_DEFS
from quest_pin_validation import edge_pin_type


def _token_present(field_value: str, token: str) -> bool:
    if token.startswith("{"):
        return token in field_value
    return token in field_value.split()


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