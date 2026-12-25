"""Minimal valid placed-object dicts for autosave tests (Wave 1)."""
from __future__ import annotations

from typing import Any, Dict


def placed_obj(
    oid: str,
    level: str = "l01_escape",
    **extra: Any,
) -> Dict[str, Any]:
    base = {
        "id": oid,
        "level": level,
        "name": oid,
        "x": 0.0,
        "y": 0.0,
        "z": 0.0,
        "scale": 1.0,
    }
    base.update(extra)
    return base