"""M3c: level_geometry is a thin facade over focused modules.

Guards the split contract: the monolith no longer owns the bodies, the
public names stay importable and identical where they are pure
re-exports, the two entry points remain patchable through the facade,
and the payload cache still honours a patched cache-key function.
"""
import pathlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import cform_service  # noqa: E402
import level_geometry as geom  # noqa: E402
import level_geom_atlas as atlas  # noqa: E402
import level_geom_codec as codec  # noqa: E402
import level_geom_loader as loader  # noqa: E402
import level_geom_state as state  # noqa: E402
import texture_pipeline as tp  # noqa: E402

BACKEND = ROOT / "backend"


def source(name: str) -> str:
    return (BACKEND / name).read_text(encoding="utf-8")


class SplitStructureTests(unittest.TestCase):
    def test_facade_is_thin_and_owns_no_bodies(self):
        src = source("level_geometry.py")
        self.assertLess(len(src.splitlines()), 320)
        # Heavy implementation moved to focused modules.
        for needle in ("MEM_LEVEL_GEOM_CACHE = OrderedDict",
                       "ATLAS_PAGE_TILES = 256",
                       "def encode_geom_payload",
                       "def load_level_geom_binary_payload_impl",
                       "def build_level_geom_atlas_png_impl",
                       "def _prepare_atlas_tile"):
            self.assertNotIn(needle, src, needle)
        # The public entry points still exist as facade wrappers.
        self.assertIn("def load_level_geom_binary_payload", src)
        self.assertIn("def build_level_geom_atlas_png", src)

    def test_focused_modules_own_the_bodies(self):
        self.assertIn("def encode_geom_payload", source("level_geom_codec.py"))
        self.assertIn(
            "def load_level_geom_binary_payload_impl",
            source("level_geom_loader.py"))
        self.assertIn(
            "def build_level_geom_atlas_png_impl",
            source("level_geom_atlas.py"))
        self.assertIn("_atlas_mount_token", source("level_geom_state.py"))
        for name in ("level_geom_state.py", "level_geom_codec.py",
                     "level_geom_loader.py", "level_geom_atlas.py"):
            self.assertTrue((BACKEND / name).is_file(), name)

    def test_facade_forwards_live_globals_at_call_time(self):
        src = source("level_geometry.py")
        self.assertIn("fast_cform_lib=FAST_CFORM_LIB", src)
        self.assertIn(
            "max_geom_total_vertices=MAX_GEOM_TOTAL_VERTICES", src)
        self.assertIn("resolve_level_dir=resolve_level_dir", src)
        self.assertIn("texture_cache_dir=TEXTURE_CACHE_DIR", src)
        self.assertIn("image=Image", src)
        self.assertIn("load_payload=load_level_geom_binary_payload", src)


class PublicApiIdentityTests(unittest.TestCase):
    def test_pure_reexports_are_identical(self):
        self.assertIs(geom.encode_geom_payload, codec.encode_geom_payload)
        self.assertIs(geom._shader_base_texture, codec._shader_base_texture)
        self.assertIs(geom.MEM_LEVEL_GEOM_CACHE,
                      state.MEM_LEVEL_GEOM_CACHE)
        self.assertIs(geom.MEM_LEVEL_GEOM_TEX_LIST,
                      state.MEM_LEVEL_GEOM_TEX_LIST)
        self.assertIs(geom.MEM_LEVEL_GEOM_TEX_STATS,
                      state.MEM_LEVEL_GEOM_TEX_STATS)
        self.assertIs(geom._TEX_CACHE_LOCK, tp._TEX_CACHE_LOCK)
        self.assertIs(geom._GeomDrawSpec, cform_service._GeomDrawSpec)
        self.assertIs(geom.Image, tp.Image)
        self.assertIs(geom.FAST_CFORM_LIB, cform_service.FAST_CFORM_LIB)
        self.assertIs(geom.invalidate_level_geometry_caches,
                      state.invalidate_level_geometry_caches)
        self.assertIs(geom._atlas_mount_token, state._atlas_mount_token)
        self.assertIs(geom._prepare_atlas_tile, atlas._prepare_atlas_tile)
        self.assertIs(geom._missing_texture_tile, atlas._missing_texture_tile)

    def test_entry_points_are_facade_wrappers(self):
        self.assertEqual(
            geom.load_level_geom_binary_payload.__module__, "level_geometry")
        self.assertEqual(
            geom.build_level_geom_atlas_png.__module__, "level_geometry")
        self.assertEqual(geom._level_source_token.__module__, "level_geometry")
        self.assertEqual(geom._level_geom_cache_key.__module__,
                         "level_geometry")
        # The implementations themselves live in the focused modules.
        self.assertEqual(
            loader.load_level_geom_binary_payload_impl.__name__,
            "load_level_geom_binary_payload_impl")
        self.assertEqual(
            atlas.build_level_geom_atlas_png_impl.__name__,
            "build_level_geom_atlas_png_impl")

    def test_public_api_import_star(self):
        ns: dict = {}
        exec("from level_geometry import *", ns)
        for name in ("encode_geom_payload",
                     "load_level_geom_binary_payload",
                     "build_level_geom_atlas_png", "geom_cache_put",
                     "invalidate_level_geometry_caches", "ATLAS_TILE_CAP",
                     "MEM_LEVEL_GEOM_TEX_LIST", "_shader_base_texture"):
            self.assertIn(name, ns)


class FacadePatchCompatibilityTests(unittest.TestCase):
    def test_missing_level_uses_patched_resolver_and_lib(self):
        # Patching the facade globals must reach the implementation:
        # with a patched resolver pointing at an empty directory the
        # loader returns None before touching the native lib.
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        resolver = mock.Mock(return_value=Path(td.name))
        lib = mock.Mock(side_effect=AssertionError(
            "native lib must not be called"))
        with mock.patch.object(geom, "resolve_level_dir", resolver), \
                mock.patch.object(geom, "FAST_CFORM_LIB", lib):
            self.assertIsNone(
                geom.load_level_geom_binary_payload("lvl"))
        self.assertTrue(resolver.called)
        self.assertTrue(all(c == mock.call("lvl")
                            for c in resolver.call_args_list))
        lib.assert_not_called()

    def test_cache_key_patch_still_drives_shell_cache_helpers(self):
        calls = []

        def key(name):
            calls.append(name)
            return (name, "test-mount")

        with mock.patch.object(geom, "_level_geom_cache_key",
                               side_effect=key):
            geom.invalidate_level_geometry_caches()
            self.assertTrue(
                geom.geom_cache_put("a", b"payload", budget=1000))
            self.assertEqual(geom.geom_cache_get("a"), b"payload")
            self.assertEqual(calls, ["a", "a"])
        geom.invalidate_level_geometry_caches()
        self.assertEqual(geom.MEM_LEVEL_GEOM_CACHE, {})

    def test_atlas_tex_list_patch_is_shared_state(self):
        # The facade and the atlas impl must observe the same dict so
        # test-level seeding of MEM_LEVEL_GEOM_TEX_LIST works.
        self.assertIs(geom.MEM_LEVEL_GEOM_TEX_LIST,
                      atlas.MEM_LEVEL_GEOM_TEX_LIST)
        self.assertIs(geom.MEM_LEVEL_GEOM_TEX_LIST,
                      state.MEM_LEVEL_GEOM_TEX_LIST)


if __name__ == "__main__":
    unittest.main()