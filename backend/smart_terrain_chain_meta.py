#!/usr/bin/env python3
"""Chain metadata helpers for smart-terrain waypoint generation.

Chain ``role``/``name``/``type``/``chain_type`` values are written into
LTX section headers and JSON patrols, so they must be strings.  Previously
a non-string value either crashed the normaliser (AttributeError on
``startswith``) or was silently stringified by ``_safe_ltx_name``, producing
a bundle that differed from the request.  The public validator rejects them
as a structured 400; these helpers also keep the normaliser total for
direct callers that bypass validation.
"""
from __future__ import annotations

from typing import Any

_CHAIN_META_KEYS = ("role", "type", "chain_type", "name")


def check_chain_meta(value: Any, label: str, problems: list[str]) -> None:
    """Record a problem for a non-string chain metadata value.

    *value* is a chain object (dict) when one is supplied; point lists and
    scalars are ignored here and rejected by their own checks.
    """
    if not isinstance(value, dict):
        return
    for key in _CHAIN_META_KEYS:
        if key in value and value[key] is not None \
                and not isinstance(value[key], str):
            problems.append(f"{label}.{key} must be a string")


def chain_text(value: Any, fallback: str) -> str:
    """Return *value* as text, or *fallback* when it is None.

    Keeps :func:`smart_terrain_chains._normalize_chains` total for direct
    callers; the public API rejects non-strings before this runs.
    """
    if isinstance(value, str):
        return value
    if value is None:
        return fallback
    return str(value)