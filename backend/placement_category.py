"""Placement category normalization for updates.

Placement stores a normalized editor category.  A single-field update must
re-derive it against the effective section so the stored pair stays the
same pair place()/paste() would produce: the wpn_/af_/ammo_/grenade_
section prefixes dominate, and outside them an explicit category wins.
"""
from __future__ import annotations

from typing import Any, Dict

from placement_validation import normalize_placement_category


def normalized_updated_category(updates: Dict[str, Any],
                                target: Dict[str, Any]) -> str:
    """Return the category to store after an update touching section/category.

    Uses the new section when provided (else the object's current section)
    and the new category when provided (else the object's current
    category), then applies the same normalization as placement.  Without
    this, updating only one of the two fields left the other stale and the
    stored category could contradict the section (e.g. a wpn_ object with
    category "item", or an npc moved to an af_ section that kept "npc").
    """
    section = updates.get("section")
    if not isinstance(section, str):
        section = target.get("section") or ""
    category = updates.get("category")
    if not isinstance(category, str):
        category = target.get("category") or "item"
    return normalize_placement_category(section, category)
