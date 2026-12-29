#!/usr/bin/env python3
"""Info-portion flow analysis for quest graphs (Paket H/I).

Reports which ``+info`` portions a graph produces and consumes (and
which consumers have no in-graph producer, e.g. base-game dialogs or
scripts outside the graph).  Read-only; no mutation.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

from quest_pin_expr import normalize_condition_expr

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