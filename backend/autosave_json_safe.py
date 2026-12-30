#!/usr/bin/env python3
"""Reject non-finite numbers in autosave payloads before they are persisted.

JSON has no Infinity/NaN literals, but Python's json accepts the valid
number literal 1e999 (it parses to inf) and json.dumps writes it back as
``Infinity`` with the default allow_nan=True.  Persisting that makes
state_latest.json invalid JSON for strict parsers (browsers/Node) while
the HTTP call still returns 200 ok -- a silent corruption of the project
autosave.  This module walks the values about to be persisted and reports
non-finite floats (and integers too large to convert to a finite float).
"""
from __future__ import annotations

import math
from typing import Any, List

MAX_REPORTED = 20


def _append(problems: List[str], message: str) -> None:
    if len(problems) < MAX_REPORTED:
        problems.append(message)


def nonfinite_number_problems(payload: Any) -> List[str]:
    """Return problem strings for non-finite numbers in *payload*.

    Iterative (no recursion limit) and path-aware so the API can name the
    offending field.  Booleans are not numbers; strings/None are opaque.
    """
    problems: List[str] = []
    if not isinstance(payload, dict):
        return problems
    stack: List[tuple[str, Any]] = [("$", payload)]
    while stack:
        path, value = stack.pop()
        if isinstance(value, bool):
            continue
        if isinstance(value, float):
            if not math.isfinite(value):
                _append(problems, f"'{path}' must be a finite number")
            continue
        if isinstance(value, int):
            try:
                finite = math.isfinite(value)
            except OverflowError:
                _append(problems,
                        f"'{path}' is too large to represent as a finite number")
                continue
            if not finite:
                _append(problems, f"'{path}' must be a finite number")
            continue
        if isinstance(value, dict):
            for key, item in value.items():
                if isinstance(key, str):
                    child = f"{path}.{key}" if key else f"{path}.''"
                else:
                    child = f"{path}[{key!r}]"
                stack.append((child, item))
            continue
        if isinstance(value, (list, tuple)):
            for index, item in enumerate(value):
                stack.append((f"{path}[{index}]", item))
            continue
        # str / None / anything else: not a number, nothing to check.
    return problems