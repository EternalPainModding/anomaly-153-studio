"""Zone 3D Director entity-id collision checks.

Entity ids are reduced to LTX-safe identifiers before they are embedded in
section headers and condlist calls.  Two raw ids that sanitize to the same
identifier would produce duplicate LTX sections and collapsed string keys:
the later entity silently overwrites the earlier one and the exported
campaign loses a task or trigger.  Fail closed instead.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, Mapping

DEFAULT_SANITIZED_ID = "zd_obj_1"


def reject_duplicate_entity_ids(
    entities: Iterable[Mapping[str, Any]],
    sanitize,
) -> None:
    """Raise ValueError when two entity ids share a sanitized LTX id.

    ``sanitize`` maps a raw id to its single safe component; the caller
    passes ``eden_zone_validation._zone_safe_id`` so this module stays
    free of an import cycle.
    """
    seen: Dict[str, str] = {}
    for ent in entities:
        if not isinstance(ent, dict):
            continue
        raw = ent.get("id")
        if not isinstance(raw, str) or not raw.strip():
            continue
        safe = sanitize(raw, DEFAULT_SANITIZED_ID)
        if safe in seen:
            raise ValueError(
                f"entity ids {seen[safe]!r} and {raw!r} collide after "
                f"LTX sanitization ({safe!r}); their section headers and "
                f"string keys would overwrite each other")
        seen[safe] = raw