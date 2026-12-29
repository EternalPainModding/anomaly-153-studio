"""Wave 2: large vanilla level 3D pipeline (CFORM caps, shader/atlas, HUD stats).

Hermetic — no local Anomaly game files required.
"""
from __future__ import annotations

import pathlib
import struct
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import cform_service  # noqa: E402
import level_geometry as geom  # noqa: E402


class CformCapTests(unittest.TestCase):
    def setUp(self):
        cform_service.invalidate_cform_cache()

    def tearDown(self):
        cform_service.invalidate_cform_cache()

    def _header_only_cform(self, verts: int, faces: int) -> bytes:
        bbox = struct.pack("<ffffff", -1.0, -1.0, -1.0, 1.0, 1.0, 1.0)
        return struct.pack("<III", 4, verts, faces) + bbox

    def test_caps_cover_jupiter_class_maps(self):
        """Real vanilla large maps sit above the old 4M/8M guard."""
        self.assertGreaterEqual(cform_service.MAX_CFORM_VERTICES, 5_000_000)
        self.assertGreaterEqual(cform_service.MAX_CFORM_FACES, 9_000_000)

    def test_above_old_cap_passes_count_guard_before_truncation(self):
        """~5M verts (old hard reject) must not fail the count guard."""
        fake = mock.Mock()
        fake.build_cform_multilayer.side_effect = AssertionError("native called")
        with tempfile.TemporaryDirectory() as td:
            (pathlib.Path(td) / "level.cform").write_bytes(
                self._header_only_cform(5_000_000, 100))
            with mock.patch.object(cform_service, "resolve_level_dir",
                                   return_value=pathlib.Path(td)), \
                 mock.patch.object(cform_service, "FAST_CFORM_LIB", fake):
                # Truncated body -> None, but only after the count guard.
                self.assertIsNone(
                    cform_service.load_cform_binary_payload("jupiter"))
        fake.build_cform_multilayer.assert_not_called()

    def test_counts_above_cap_rejected_without_native_call(self):
        fake = mock.Mock()
        fake.build_cform_multilayer.side_effect = AssertionError("native called")
        verts = cform_service.MAX_CFORM_VERTICES + 1
        faces = 1
        with tempfile.TemporaryDirectory() as td:
            (pathlib.Path(td) / "level.cform").write_bytes(
                self._header_only_cform(verts, faces))
            with mock.patch.object(cform_service, "resolve_level_dir",
                                   return_value=pathlib.Path(td)), \
                 mock.patch.object(cform_service, "FAST_CFORM_LIB", fake):
                self.assertIsNone(
                    cform_service.load_cform_binary_payload("jupiter"))
        fake.build_cform_multilayer.assert_not_called()

    def test_cache_key_includes_file_identity(self):
        key_a = ("jupiter", "/m/level.cform", 1, 10)
        key_b = ("jupiter", "/m/level.cform", 2, 10)
        cform_service.cform_cache_put(key_a, b"old", budget=10_000_000)
        self.assertIsNone(cform_service.cform_cache_get(key_b))


class ShaderTextureParseTests(unittest.TestCase):
    def test_backslash_shader_table_resolves_texture(self):
        sh = r"levels\jupiter\jupiter_wall,levels\jupiter\textures\wall01"
        tex = geom._shader_base_texture(sh)
        self.assertEqual(tex, "jupiter/jupiter_wall")

    def test_forward_slash_comma_form_still_works(self):
        sh = "levels/jupiter/jupiter_wall,levels/jupiter/textures/wall01"
        self.assertEqual(geom._shader_base_texture(sh), "jupiter/jupiter_wall")

    def test_no_path_returns_none(self):
        self.assertIsNone(geom._shader_base_texture("nodivider"))


class GeomCacheMountKeyTests(unittest.TestCase):
    def test_cache_key_includes_mount_and_file_stats(self):
        codec_src = (ROOT / "backend" / "level_geom_codec.py").read_text(
            encoding="utf-8")
        state_src = (ROOT / "backend" / "level_geom_state.py").read_text(
            encoding="utf-8")
        self.assertIn("_level_geom_cache_key", codec_src)
        self.assertIn("gst.st_mtime_ns", codec_src)
        self.assertIn("_atlas_mount_token", state_src)


class HudStatsSourceTests(unittest.TestCase):
    def test_props_use_groups_meta_not_full_index(self):
        ent = (ROOT / "frontend" / "modules" / "map_viewport_level_entities.js"
               ).read_text(
            encoding="utf-8")
        self.assertIn("computePropsTriangleCount", ent)
        self.assertNotIn("meshes[1]?.geometry?.index ? meshes[1].geometry.index.count / 3", ent)

    def test_dense_atlas_material_array(self):
        lvl = (ROOT / "frontend" / "modules" / "map_viewport_level_meshes.js"
               ).read_text(
            encoding="utf-8")
        self.assertIn("maxAtlasPage + 1", lvl)
        self.assertIn("Array.from", lvl)


if __name__ == "__main__":
    unittest.main()