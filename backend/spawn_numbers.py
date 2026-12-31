"""Numeric safety for level spawn data.

JSON permits arbitrary-precision integers, and Python's json also accepts
the non-finite literals.  The export converts spawn numbers with
``float()``; a value such as ``10**400`` is valid JSON but overflows that
conversion with an unhandled OverflowError.  Both the save endpoint and
the export collector must reject such values up front instead of writing
a project that cannot be exported (or crashing the exporter).

The helpers are pure and share the autosave guard so the save endpoint
and the collector apply exactly the same numeric rules.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List

from autosave_json_safe import nonfinite_number_problems
from export_diagnostics import _error

INVALID_NUMBER_CODE = "SPAWN_OVERRIDE_INVALID_NUMBER"


def reject_invalid_number(errors: List[Dict[str, Any]], label: str,
                         data: Any) -> bool:
    """Append a typed export error when *data* has unusable numbers.

    JSON allows arbitrary-precision integers and ``float()`` overflows on
    them; fail closed so the export blocks instead of crashing or
    silently shipping a partial level.  *errors* is the collector's
    error list; the message is exported in English and Russian.
    """
    problems = problems_for(data)
    if not problems:
        return False
    errors.append(_error(
        INVALID_NUMBER_CODE,
        f"{label} contains a number that is not finite or too large "
        f"for a float ({problems[0]}); export blocked so spawns are "
        "not lost silently"))
    return True


def finite_number(value: Any, default: float = 0.0) -> float:
    """Coerce *value* to a finite float, or *default*.

    Out-of-range integers, NaN/inf and non-numeric values fall back to
    *default* instead of raising, so a corrupt override can never take
    the exporter down with OverflowError.
    """
    try:
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return round(out, 3) if math.isfinite(out) else default


def problems_for(spawns: Any) -> List[str]:
    """Return path-aware problems for a spawn list; empty when usable.

    A non-list is reported as unusable by the caller rather than guessed
    at here; this helper only inspects numeric values.
    """
    if not isinstance(spawns, list):
        return []
    return nonfinite_number_problems({"spawns": spawns})