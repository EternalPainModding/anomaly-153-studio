"""Custom quest-item payload validation and coercion.

Extracted from ``quest_item_cloner_service.py``.  Pure helpers with no
filesystem or project-state access, so they can be reused/tested in
isolation.  Behaviour is byte-for-byte the historical monolith logic.
"""
from __future__ import annotations

import math
import re


class _PayloadError(ValueError):
    """Structured 400-class validation error for clone payloads."""

    def __init__(self, field: str, message: str):
        super().__init__(f"{field}: {message}")
        self.field = field
        self.message = message


def _sanitize_section_id(raw_id: str) -> str:
    if not isinstance(raw_id, str):
        raw_id = "" if raw_id is None else str(raw_id)
    cleaned = re.sub(r"[^a-zA-Z0-9_]", "_", raw_id.strip()).strip("_").lower()
    if not cleaned:
        cleaned = "custom_quest_item"
    if cleaned[0].isdigit():
        cleaned = f"q_{cleaned}"
    return cleaned


def _pick_field(payload: dict, keys):
    """First present non-empty value from *keys* (old ``or`` semantics)."""
    for key in keys:
        if key not in payload:
            continue
        value = payload[key]
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        return key, value
    return None, None


def _coerce_text(payload: dict, keys, default, *, max_len: int = 4096) -> str:
    if isinstance(keys, str):
        keys = (keys,)
    key, value = _pick_field(payload, keys)
    if value is None:
        return default
    if not isinstance(value, str):
        raise _PayloadError(
            str(key), f"expected a string, got {type(value).__name__}")
    if len(value) > max_len:
        raise _PayloadError(
            str(key), f"string too long (max {max_len} characters)")
    return value


def _coerce_bool(payload: dict, keys, default: bool) -> bool:
    if isinstance(keys, str):
        keys = (keys,)
    key = None
    value = None
    for candidate in keys:
        if candidate in payload and payload[candidate] is not None:
            key, value = candidate, payload[candidate]
            break
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    raise _PayloadError(
        str(key), f"expected a boolean, got {type(value).__name__}")


def _coerce_float(payload: dict, keys, default: float, *,
                  minimum: float, maximum: float) -> float:
    if isinstance(keys, str):
        keys = (keys,)
    key = None
    value = None
    for candidate in keys:
        if candidate in payload:
            key, value = candidate, payload[candidate]
            break
    if value is None:
        return float(default)
    if isinstance(value, bool):
        raise _PayloadError(str(key), "expected a number, got bool")
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        try:
            number = float(value.strip())
        except ValueError:
            raise _PayloadError(str(key), f"not a number: {value!r}") from None
    else:
        raise _PayloadError(
            str(key), f"expected a number, got {type(value).__name__}")
    if not math.isfinite(number):
        raise _PayloadError(str(key), "must be a finite number")
    if number < minimum or number > maximum:
        raise _PayloadError(
            str(key), f"out of range ({minimum}..{maximum}): {number}")
    return number


def _coerce_int(payload: dict, keys, default: int, *,
                minimum: int, maximum: int) -> int:
    if isinstance(keys, str):
        keys = (keys,)
    key = None
    value = None
    for candidate in keys:
        if candidate in payload:
            key, value = candidate, payload[candidate]
            break
    if value is None:
        return int(default)
    if isinstance(value, bool):
        raise _PayloadError(str(key), "expected an integer, got bool")
    if isinstance(value, int):
        number = value
    elif isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            raise _PayloadError(str(key), f"not an integer: {value!r}")
        number = int(value)
    elif isinstance(value, str):
        try:
            number = int(value.strip())
        except ValueError:
            raise _PayloadError(str(key), f"not an integer: {value!r}") from None
    else:
        raise _PayloadError(
            str(key), f"expected an integer, got {type(value).__name__}")
    if number < minimum or number > maximum:
        raise _PayloadError(
            str(key), f"out of range ({minimum}..{maximum}): {number}")
    return number
