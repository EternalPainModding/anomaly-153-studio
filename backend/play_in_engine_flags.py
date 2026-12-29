"""Launch-flag coercion for Play-in-Engine requests.

Extracted from play_in_engine.py: the strict boolean parser that keeps the
JSON string "false" from silently launching the game, plus the finite-float
coercion used for positions/directions.  No filesystem or process access.
"""
from __future__ import annotations

import math

_TRUTHY_LAUNCH_STRINGS = frozenset({"true", "1", "yes", "y", "on"})
_FALSY_LAUNCH_STRINGS = frozenset({"false", "0", "no", "n", "off"})


def _parse_launch_flag(value):
    """Strictly coerce the request's ``launch`` value.

    bool() is intentionally not used: JSON strings such as "false" are
    truthy and would silently launch the game (and deploy the teleport
    hook) when the caller asked not to.  Returns (parsed, None) or
    (None, "INVALID_LAUNCH_FLAG") for anything ambiguous.
    """
    if isinstance(value, bool):
        return value, None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if value in (0, 1) and math.isfinite(float(value)):
            return bool(value), None
        return None, "INVALID_LAUNCH_FLAG"
    if isinstance(value, str):
        token = value.strip().lower()
        if token in _TRUTHY_LAUNCH_STRINGS:
            return True, None
        if token in _FALSY_LAUNCH_STRINGS:
            return False, None
    return None, "INVALID_LAUNCH_FLAG"


def _coerce_float(value, default=0.0):
    """Coerce *value* to a finite float, returning *default* otherwise."""
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if out == out and abs(out) != float("inf") else default