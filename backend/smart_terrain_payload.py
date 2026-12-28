#!/usr/bin/env python3
"""Input validation for smart-terrain generation payloads.

Pure helpers (no filesystem/service state) so a malformed JSON body from
``POST /api/map/generate_smart_terrain`` becomes a structured 400 instead
of a ValueError/TypeError that the HTTP layer would turn into a 500.
"""
from __future__ import annotations

import math
from typing import Any


def coerce_int(body, key, default, problems, minimum=None, label=None):
    """Coerce a JSON scalar to int, recording a problem instead of raising."""
    label = label or key
    raw = body.get(key, default)
    if isinstance(raw, bool) or raw is None:
        problems.append(f"'{label}' must be an integer")
        return default
    if isinstance(raw, int):
        value = raw
    elif isinstance(raw, float):
        if not math.isfinite(raw) or not raw.is_integer():
            problems.append(f"'{label}' must be an integer")
            return default
        value = int(raw)
    elif isinstance(raw, str):
        text = raw.strip()
        try:
            value = int(text, 10) if text else None
        except ValueError:
            value = None
        if value is None:
            problems.append(f"'{label}' must be an integer")
            return default
    else:
        problems.append(f"'{label}' must be an integer")
        return default
    if minimum is not None and value < minimum:
        problems.append(f"'{label}' must be >= {minimum}")
        return default
    return value


def coerce_number(value, problems, label):
    """Coerce one JSON scalar to a finite float, or record a problem."""
    if isinstance(value, bool) or value is None:
        problems.append(f"{label} must be a number")
        return None
    if isinstance(value, (int, float)):
        try:
            number = float(value)
        except (OverflowError, ValueError):
            problems.append(f"{label} must be finite")
            return None
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            problems.append(f"{label} must be a number")
            return None
        try:
            number = float(text)
        except ValueError:
            problems.append(f"{label} must be a number")
            return None
    else:
        problems.append(f"{label} must be a number")
        return None
    if not math.isfinite(number):
        problems.append(f"{label} must be finite")
        return None
    return number


def coerce_vector3(value, problems, label):
    """Validate a [x, y, z] triple (list/tuple of finite numbers)."""
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        problems.append(f"{label} must be a list of 3 numbers")
        return None
    coords = []
    for index, raw in enumerate(value):
        number = coerce_number(raw, problems, f"{label}[{index}]")
        if number is None:
            return None
        coords.append(number)
    return coords


CHAIN_ROLE_KEYS = (
    "guard_walk",
    "guard_look",
    "patrol_walk",
    "sniper_walk",
    "camp_work",
)


def _check_chain_points(raw: Any, label: str, problems: list[str]) -> None:
    """Require a non-empty points container for one chain.

    Content of each point is checked later (after normalisation, where the
    original path labels are available); this catches the cases that would
    otherwise be silently replaced with an empty chain.
    """
    if not isinstance(raw, (list, dict)):
        problems.append(f"{label} must be a list or object")
        return
    if isinstance(raw, dict):
        if "points" not in raw:
            problems.append(f"{label} must include a 'points' list")
            return
        points = raw["points"]
    else:
        points = raw
    if not isinstance(points, list):
        problems.append(f"{label}.points must be a list")
        return
    if not points:
        problems.append(f"{label}.points must not be empty")


def validate_chains_payload(payload, problems):
    """Reject malformed chain containers before normalisation.

    Non-object entries in a list (and scalar/other values in a dict mapping)
    used to be skipped silently and replaced with default chains, so a
    partially malformed request still returned ok=True with a different
    bundle than the caller asked for.
    """
    for key in ("waypoint_chains", "chains", "waypoints"):
        raw = payload.get(key)
        if raw is None or raw == [] or raw == {}:
            continue
        if isinstance(raw, dict):
            for role_key, value in raw.items():
                if not isinstance(value, (list, dict)):
                    problems.append(
                        f"{key}[{role_key!r}] must be a list or object")
                    continue
                _check_chain_points(value, f"{key}[{role_key!r}]", problems)
        elif isinstance(raw, list):
            for index, item in enumerate(raw):
                if not isinstance(item, dict):
                    problems.append(f"{key}[{index}] must be an object")
                    continue
                _check_chain_points(item, f"{key}[{index}]", problems)
        else:
            problems.append(f"'{key}' must be a list or object")
    for key in CHAIN_ROLE_KEYS:
        if key in payload:
            _check_chain_points(payload[key], key, problems)
    return problems


def validate_respawn_params(payload, problems):
    """Return the respawn_params section, rejecting non-string/non-object.

    Previously a list/number was silently falsy and fell back to defaults.
    """
    raw = payload.get("respawn_params")
    if raw is None or raw == "" or raw == {}:
        return {}
    if isinstance(raw, (str, dict)):
        return raw
    problems.append("'respawn_params' must be a string or an object")
    return {}


def invalid_payload(problems):
    """Structured 400 for malformed generation payloads (never a 500)."""
    return {
        "ok": False,
        "code": "INVALID_PAYLOAD",
        "error": "Invalid smart-terrain payload: " + "; ".join(problems[:5]),
        "problems": problems[:20],
        "http_status": 400,
    }