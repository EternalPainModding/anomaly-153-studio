#!/usr/bin/env python3
"""Hermetic tests for backend/cform_service.ground_height_at.

Builds synthetic level.cform files in temp dirs (no local Anomaly
install required) and patches cform_service.resolve_level_dir so the
query reads the synthetic fixture.  Covers: height found, highest
covering triangle wins, point outside all triangles, missing file,
point outside level bbox, truncated/malformed file, and out-of-range
face indices being skipped without crashing.
"""
from __future__ import annotations

import os
import struct
import tempfile
from pathlib import Path
import unittest
from unittest import mock

import cform_service


def _write_cform(path, verts, faces):
    """Write a minimal level.cform: 36-byte header + vertcount*12 B
    vertices (float32x3) + facecount*16 B faces (3 uint32 indices +
    1 uint32 material)."""
    vertcount = len(verts)
    facecount = len(faces)
    xs = [v[0] for v in verts]
    ys = [v[1] for v in verts]
    zs = [v[2] for v in verts]
    header = struct.pack(
        "<IIIffffff", 1, vertcount, facecount,
        min(xs), min(ys), min(zs), max(xs), max(ys), max(zs),
    )
    body = b""
    for v in verts:
        body += struct.pack("<3f", *v)
    for f in faces:
        body += struct.pack("<IIII", *f)
    with open(path, "wb") as fh:
        fh.write(header + body)

class TestCformGroundHeight(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.levels_dir = os.path.join(self.td.name, "levels", "l01_escape")
        os.makedirs(self.levels_dir, exist_ok=True)
        self.addCleanup(self.td.cleanup)
        self._patch = mock.patch.object(
            cform_service, "resolve_level_dir",
            return_value=Path(self.levels_dir))
        self._patch.start()
        self.addCleanup(self._patch.stop)

    def _fixture(self, verts, faces):
        _write_cform(os.path.join(self.levels_dir, "level.cform"), verts,
                     faces)

    def test_ground_height_returns_interpolated_triangle_height(self):
        # Triangle in XZ plane: A=(0,10,0), B=(10,20,0), C=(0,30,10)
        # Point (5, 5) lies inside; interpolated y should be between
        # the vertex heights (10, 20, 30).
        self._fixture(
            [(0.0, 10.0, 0.0), (10.0, 20.0, 0.0), (0.0, 30.0, 10.0)],
            [(0, 1, 2, 0)],
        )
        y = cform_service.ground_height_at("l01_escape", 5.0, 5.0)
        self.assertIsNotNone(y)
        self.assertTrue(10.0 <= y <= 30.0, y)

    def test_ground_height_picks_highest_covering_triangle(self):
        # Two triangles covering (5, 5): low one y~10, high one y~100.
        self._fixture(
            [(0.0, 10.0, 0.0), (10.0, 10.0, 0.0), (0.0, 10.0, 10.0),
             (0.0, 100.0, 0.0), (10.0, 100.0, 0.0), (0.0, 100.0, 10.0)],
            [(0, 1, 2, 0), (3, 4, 5, 0)],
        )
        y = cform_service.ground_height_at("l01_escape", 5.0, 5.0)
        self.assertAlmostEqual(y, 100.0, places=5)

    def test_ground_height_none_when_point_outside_all_triangles(self):
        self._fixture(
            [(0.0, 10.0, 0.0), (10.0, 10.0, 0.0), (0.0, 10.0, 10.0)],
            [(0, 1, 2, 0)],
        )
        self.assertIsNone(cform_service.ground_height_at("l01_escape", 50.0, 5.0))

    def test_ground_height_none_when_file_missing(self):
        self.assertIsNone(cform_service.ground_height_at("l01_escape", 5.0, 5.0))

    def test_ground_height_none_when_outside_level_bbox(self):
        self._fixture(
            [(0.0, 10.0, 0.0), (10.0, 10.0, 0.0), (0.0, 10.0, 10.0)],
            [(0, 1, 2, 0)],
        )
        self.assertIsNone(cform_service.ground_height_at("l01_escape", -1.0, 5.0))

    def test_ground_height_none_on_truncated_file(self):
        path = os.path.join(self.levels_dir, "level.cform")
        with open(path, "wb") as fh:
            fh.write(b"\x01\x00\x00\x00")  # only 4 bytes, no header
        self.assertIsNone(cform_service.ground_height_at("l01_escape", 5.0, 5.0))

    def test_ground_height_skips_bad_face_indices(self):
        # One valid triangle + one face referencing an out-of-range index.
        self._fixture(
            [(0.0, 10.0, 0.0), (10.0, 10.0, 0.0), (0.0, 10.0, 10.0)],
            [(0, 1, 2, 0), (0, 1, 999, 0)],
        )
        y = cform_service.ground_height_at("l01_escape", 5.0, 5.0)
        self.assertAlmostEqual(y, 10.0, places=5)

    def test_ground_height_ignores_non_finite_interpolation(self):
        # Degenerate triangle (denom 0) yields None, not a crash.
        self._fixture(
            [(0.0, 10.0, 0.0), (0.0, 20.0, 0.0), (0.0, 30.0, 0.0)],
            [(0, 1, 2, 0)],
        )
        self.assertIsNone(cform_service.ground_height_at("l01_escape", 0.0, 0.0))


if __name__ == "__main__":
    unittest.main()
