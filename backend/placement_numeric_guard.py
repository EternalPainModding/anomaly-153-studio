#!/usr/bin/env python3
"""Numerically safe aggregates for multi-object placement ops.

Finite coordinates can overflow aggregates (mean, pivot, distribute step)
or rotated positions to inf/nan; helpers match normal input and refuse atomically."""
from __future__ import annotations

import math
from typing import Any, Dict, List, Sequence, Tuple

from console_log import make_error_response


def _numbers(values: Sequence[Any]) -> bool:
    return all(isinstance(v, (int, float)) and not isinstance(v, bool)
               and math.isfinite(v) for v in values)


def _finite_mean(values: Sequence[float]) -> float | None:
    if not _numbers(values):
        return None
    total = sum(values)
    if math.isfinite(total):
        mean = total / len(values)
    else:
        scale = max(abs(v) for v in values)
        mean = math.fsum(v / scale for v in values) / len(values) * scale
    return mean if math.isfinite(mean) else None


def safe_pivot(targets: Sequence[dict]) -> Tuple[float, float] | None:
    """Selection centre, or None if the sum/mean overflows."""
    xs = [o["x"] for o in targets]
    zs = [o["z"] for o in targets]
    if not _numbers(xs + zs):
        return None
    px = _finite_mean(xs)
    pz = _finite_mean(zs)
    if px is None or pz is None:
        return None
    return px, pz


def safe_rotated_plan(
    targets: Sequence[dict],
    pivot_x: float,
    pivot_z: float,
    angle_deg: float,
) -> List[Tuple[dict, float, float, float]] | None:
    """Per-object (obj, new_x, new_z, new_rot), or None on overflow."""
    rad = math.radians(angle_deg)
    cos_a, sin_a = math.cos(rad), math.sin(rad)
    plan: List[Tuple[dict, float, float, float]] = []
    for obj in targets:
        dx = obj["x"] - pivot_x
        dz = obj["z"] - pivot_z
        if not (math.isfinite(dx) and math.isfinite(dz)):
            return None
        new_x = pivot_x + dx * cos_a + dz * sin_a
        new_z = pivot_z - dx * sin_a + dz * cos_a
        if not (math.isfinite(new_x) and math.isfinite(new_z)):
            return None
        new_rot = round(
            180.0 - ((180.0 - (obj.get("rot_y", 0.0) + angle_deg))
                     % 360.0), 2)
        plan.append((obj, round(new_x, 3), round(new_z, 3), new_rot))
    return plan


def safe_align_mean(values: Sequence[float]) -> float | None:
    """Arithmetic mean, or None if it is non-finite."""
    return _finite_mean(values)


def safe_distribute(
    values: Sequence[float],
) -> Tuple[List[float], float] | None:
    """Evenly spaced rounded positions (and the step), or None."""
    n = len(values)
    if n < 2 or not _numbers(values):
        return None
    lo, hi = min(values), max(values)
    if lo == hi:
        return [round(lo, 3) for _ in values], 0.0
    step = (hi - lo) / (n - 1)
    if not math.isfinite(step):
        return None
    positions = [round(lo + i * step, 3) for i in range(n)]
    if not all(math.isfinite(p) for p in positions):
        return None
    return positions, step


def safe_layout_plan(
    op: str,
    mode: str,
    targets: Sequence[dict],
    axis: str,
) -> Tuple[List[Tuple[dict, float]], Dict[str, Any]] | None:
    """Build the align/distribute plan, or None on numeric overflow."""
    values = [o[axis] for o in targets]
    lo, hi = min(values), max(values)
    if op == "group_align":
        if mode == "mean":
            target = safe_align_mean(values)
            if target is None:
                return None
        else:
            target = {"min": lo, "max": hi}[mode]
        target = round(target, 3)
        planned = [(o, target) for o in targets]
        detail = {"target": target}
    else:
        ordered = sorted(targets,
                         key=lambda o: (o[axis], str(o.get("id"))))
        distributed = safe_distribute([o[axis] for o in ordered])
        if distributed is None:
            return None
        positions, step = distributed
        planned = list(zip(ordered, positions))
        detail = {"span": [round(lo, 3), round(hi, 3)],
                  "step": round(step, 3)}
    return planned, detail


def numeric_overflow_error(op: str, what: str) -> Dict[str, Any]:
    """Atomic refusal for a selection whose math overflows."""
    message = (f"{op} refused: selection {what} overflow the "
               "floating-point range; nothing was changed.")
    return make_error_response(
        "INVALID_PLACEMENT_PAYLOAD", message, message)
