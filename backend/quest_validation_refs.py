#!/usr/bin/env python3
"""
backend/quest_validation_refs.py — Quest reference extraction and resolution.

Constants, `extract_quest_references`, and `_known_*` helpers used by graph
validation and promzone/v010 re-exports.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

# Functors whose first/second argument names a world object the quest
# depends on (NPC story_id, smart terrain, item section, level, squad).
_REF_FUNCTORS: Dict[str, tuple] = {
    "actor_has_item": ("item", 0), "remove_item": ("item", 0),
    "give_item": ("item", 0), "has_item": ("item", 0),
    "talking_to_actor": ("npc", 0), "is_alive": ("npc", 0),
    "dist_to_smart_terrain_le": ("smart_terrain", 0),
    "dist_to_smart_terrain_ge": ("smart_terrain", 0),
    "squad_exist": ("smart_terrain", 0),
    "actor_on_level": ("level", 0),
    "create_squad": ("squad", 0),
    "give_task": ("task", 0),
}
_CONDLIST_FIELDS = ("target_functor", "target", "cond_0", "cond",
                    "condlist_0", "on_init", "on_complete",
                    "precondition", "action",
                    # Paket K kind-node expressions carry the same
                    # functor references as condlist/on_complete.
                    "condition_expr", "action_expr")
_REF_TOKEN = re.compile(r"^[A-Za-z0-9_.\-]+$")
_FUNCTOR_CALL = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\(([^()]*)\)")
# tm_*.ltx target_functor values are engine function names, not world
# references (the studio builder instead stores condlist+targets in
# target_functor; those plain tokens stay references).
_TARGET_FUNCTOR_NAMES = {
    "general_fetch_task", "general_bounty_task",
    "assault_task_target_functor", "fetch_task_target_functor",
    "bounty_task_target_functor", "surge_task_target_functor",
}

# Which known_refs buckets may resolve a reference of each kind.
# "target" is deliberately broad (plain target tokens mix NPC, smart
# and item names); typed kinds are strict so e.g. an item section
# named like an NPC cannot fake-resolve a talking_to_actor() ref.
_KIND_SOURCES: Dict[str, Optional[tuple]] = {
    "npc": ("npc", "profile"),
    "item": ("item",),
    "squad": ("squad",),
    "smart_terrain": ("smart_terrain",),
    "level": ("level",),
    "task": ("task",),
    "dialog": ("dialog",),
    "string": ("string",),
    "target": ("target", "npc", "profile", "smart_terrain", "item",
               "squad", "section", "level", "task", "dialog"),
    "bound_object": None,  # any bucket
}


def _iter_collection(value: Any):
    """Return *value* when it is a JSON-compatible collection (list,
    tuple, set), else an empty iterable.

    Optional validation enrichment fields such as ``placed_objects`` and
    ``spawn_refs`` must be arrays.  A bare string/bool/number is a
    client bug, not a collection: iterating a string would silently
    turn it into a list of single-character ids and make unrelated
    references "resolve".  Returning nothing keeps validation
    deterministic and honest instead of crashing or guessing.
    """
    if isinstance(value, (list, tuple, set)):
        return value
    return ()


def _as_string_list(value: Any) -> List[str]:
    """Return *value* as a list of strings, or [] when it is not a
    list/tuple/set.  A bare string is treated as one id (more useful
    than splitting it into characters), and any other scalar is ignored.
    Used for optional metadata such as ``external_info_producers`` and
    ``refs_complete_kinds`` so malformed JSON can never raise a 500.
    """
    if isinstance(value, (list, tuple, set)):
        return [str(v) for v in value]
    if isinstance(value, str):
        return [value]
    return []


def extract_quest_references(node: Dict[str, Any]) -> List[Dict[str, Any]]:
    """World references a quest node depends on (Paket G).

    Sources: condlist functor calls in target/cond/on_* fields, plain
    target tokens (``{=actor_has_item(x)} giver, smart`` -> giver/smart)
    and the explicit guided/bound fields. Deduped, order-stable.
    """
    refs: List[Dict[str, Any]] = []
    seen = set()

    def add(ref: str, kind: str, field: str) -> None:
        ref = str(ref or "").strip()
        if not ref or ref in ("complete", "fail", "reversed", "nil",
                               "true", "false") or not _REF_TOKEN.match(ref):
            return
        key = (ref, kind)
        if key in seen:
            return
        seen.add(key)
        refs.append({"ref": ref, "kind": kind, "field": field})

    for field in _CONDLIST_FIELDS:
        val = str(node.get(field) or "")
        if not val:
            continue
        for fname, args in _FUNCTOR_CALL.findall(val):
            spec = _REF_FUNCTORS.get(fname)
            if not spec:
                continue
            kind, arg_idx = spec
            parts = [p.strip() for p in args.split(":")]
            if arg_idx < len(parts):
                add(parts[arg_idx], kind, field)
            if fname == "create_squad" and len(parts) > 1:
                add(parts[1], "smart_terrain", field)
        if field in ("target_functor", "target"):
            plain = re.sub(r"\{[^}]*\}", " ", val)
            plain = re.sub(r"%[^%]*%", " ", plain)
            for tok in re.split(r"[,\s]+", plain):
                if field == "target_functor" and \
                        tok in _TARGET_FUNCTOR_NAMES:
                    continue
                add(tok, "target", field)
    for field, kind in (("target_smart", "smart_terrain"),
                        ("giver_id", "npc"), ("giver", "npc"),
                        ("item_section", "item")):
        if node.get(field):
            add(node[field], kind, field)
    return refs


# ---------------------------------------------------------------------------
# Reference resolution helpers.
# ---------------------------------------------------------------------------

def _known_by_kind(payload: Dict[str, Any]):
    """Return (generic_ids, {kind: ids}) from a validate payload.

    Generic ids (placed objects, spawn refs, list-form known_refs)
    resolve any kind -- they are the caller's own objects.  Dict-form
    known_refs resolve only their declared kinds (Paket J).
    """
    generic: set = set()
    by_kind: Dict[str, set] = {}
    raw = payload.get("known_refs")
    if isinstance(raw, dict):
        for kind, vals in raw.items():
            if isinstance(vals, (list, tuple, set)):
                by_kind[str(kind)] = {str(v) for v in vals if v}
    elif isinstance(raw, (list, tuple, set)):
        generic.update(str(v) for v in raw if v)
    for key in ("placed_objects", "spawn_refs"):
        for obj in _iter_collection(payload.get(key)):
            if isinstance(obj, dict):
                for f in ("id", "name", "entity_name", "section",
                          "section_name", "story_id"):
                    if obj.get(f):
                        generic.add(str(obj[f]))
            elif obj:
                generic.add(str(obj))
    return generic, by_kind


def _ref_resolved(ref: str, kind: str, generic: set,
                  by_kind: Dict[str, set]) -> bool:
    if ref in generic:
        return True
    sources = _KIND_SOURCES.get(kind, (kind,))
    if sources is None:
        return any(ref in vals for vals in by_kind.values())
    return any(ref in by_kind.get(src, ()) for src in sources)


def _known_reference_ids(payload: Dict[str, Any]) -> set:
    generic, by_kind = _known_by_kind(payload)
    known = set(generic)
    for vals in by_kind.values():
        known.update(vals)
    return known
