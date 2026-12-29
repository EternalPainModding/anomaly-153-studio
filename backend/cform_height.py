"""Terrain height queries from a level's raw level.cform.

Parses the 36-byte header (version, vertcount, facecount, bbox 6f),
then vertcount*12 B vertices float32x3 and facecount*16 B faces
(3 uint32 indices + 1 uint32 material) and returns the highest
covering triangle's interpolated y at (x, z) -- the surface an
object should rest on.  Honestly returns None when the level/cform
is missing, malformed, out of the level bbox, or no triangle covers
(x, z).  Never raises for untrusted input.
"""
from __future__ import annotations

import math
import struct

from cform_wire import (
    MAX_CFORM_FACES,
    MAX_CFORM_VERTICES,
)
from studio_context import resolve_level_dir


def _triangle_height_at_xz(ax, az, ay, bx, bz, by, cx, cz, cy, x, z):
    """Barycentric height of (x, z) inside triangle (A,B,C) in the XZ
    plane, or None when the point is outside / triangle is degenerate.

    Solves P = u*A + v*B + w*C (u+v+w=1) via edge cross products in
    the XZ plane; returns the interpolated y only when u,v,w >= 0."""
    d1x = bx - ax
    d1z = bz - az
    d2x = cx - ax
    d2z = cz - az
    denom = d1x * d2z - d1z * d2x  # 2 * signed area; 0 == degenerate
    if denom == 0.0:
        return None
    px = x - ax
    pz = z - az
    v = (px * d2z - pz * d2x) / denom
    w = (d1x * pz - d1z * px) / denom
    u = 1.0 - v - w
    if u < 0.0 or v < 0.0 or w < 0.0:
        return None
    return u * ay + v * by + w * cy


def ground_height_at(level_name: str, x: float, z: float, *,
                     resolver=None) -> float | None:
    """Return the terrain height (y) at (x, z) from level.cform, or None.

    See the module docstring for the accepted inputs and the None
    cases.  ``resolver`` defaults to studio_context.resolve_level_dir
    and is passed live by the facade so patched call sites (and the
    existing mock.patch.object(cform_service, "resolve_level_dir")
    contract) keep working."""
    if resolver is None:
        resolver = resolve_level_dir
    cform_path = resolver(level_name) / "level.cform"
    if not cform_path.is_file():
        return None
    try:
        raw = cform_path.read_bytes()
    except OSError:
        return None
    if len(raw) < 36:
        return None
    try:
        _version, vertcount, facecount = struct.unpack_from("<III", raw, 0)
        min_x, min_y, min_z, max_x, max_y, max_z = struct.unpack_from(
            "<ffffff", raw, 12)
    except struct.error:
        return None
    if (vertcount == 0 or facecount == 0
            or vertcount > MAX_CFORM_VERTICES
            or facecount > MAX_CFORM_FACES
            or not all(math.isfinite(v) for v in
                       (min_x, min_y, min_z, max_x, max_y, max_z))):
        return None
    verts_len = vertcount * 12
    faces_len = facecount * 16
    if 36 + verts_len + faces_len > len(raw):
        return None
    # Cheap bbox reject in XZ before the per-triangle walk.
    if not (min_x <= x <= max_x and min_z <= z <= max_z):
        return None
    try:
        verts = struct.unpack_from(f"<{vertcount * 3}f", raw, 36)
    except struct.error:
        return None
    best: float | None = None
    for f in range(facecount):
        off = 36 + verts_len + f * 16
        try:
            i0, i1, i2, _mat = struct.unpack_from("<IIII", raw, off)
        except struct.error:
            continue
        if i0 >= vertcount or i1 >= vertcount or i2 >= vertcount:
            continue
        ax = verts[i0 * 3]
        ay = verts[i0 * 3 + 1]
        az = verts[i0 * 3 + 2]
        bx = verts[i1 * 3]
        by = verts[i1 * 3 + 1]
        bz = verts[i1 * 3 + 2]
        cx = verts[i2 * 3]
        cy = verts[i2 * 3 + 1]
        cz = verts[i2 * 3 + 2]
        y = _triangle_height_at_xz(ax, az, ay, bx, bz, by, cx, cz, cy,
                                   x, z)
        if y is None or not math.isfinite(y):
            continue
        if best is None or y > best:
            best = y
    return best