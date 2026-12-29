#!/usr/bin/env python3
"""Condition/Action expression grammar for typed quest-graph nodes.

``condition_expr``: one or more condlist groups "{+info =functor(x)}",
or bare gate tokens ("+info", "-info", "=functor(x)", "!functor(x)")
which normalize into a single group.  Effects (%=...%) and bare words
are rejected: a condition that secretly grants something, or a typo'd
word the engine would ignore, must not compile quietly.

``action_expr``: effect tokens "%=functor(args)%", "+info"/"-info", or
a bare functor call "give_task(x)" which normalizes to the %=...%
spelling.  Condlist groups and bare words are rejected.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

# condition_expr token grammar (see module docstring).
_COND_TOKEN = re.compile(
    r"^(?:[+\-][A-Za-z][A-Za-z0-9_]*"
    r"|[=!][A-Za-z_][A-Za-z0-9_]*\([^(){}%]*\))$")
# action_expr token grammar (see module docstring).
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