"""Paket D: geometry cache byte budget/LRU + atlas-cap honesty.

No game files needed: the cache helpers are pure, and the frontend
checks pin the start-up behaviour (no fetch of a default base-game
model/config that is not in the mounted data -> no start 404).
"""
import pathlib
import sys
import unittest
from unittest import mock
from frontend_shell_sources import read_shell_js

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import level_geometry as geom  # noqa: E402
import cform_service  # noqa: E402
import db0_mount  # noqa: E402
import db0_mount_io  # noqa: E402
import db0_vfs  # noqa: E402


class GeomCacheBudgetTests(unittest.TestCase):
    def setUp(self):
        geom.invalidate_level_geometry_caches()
        self._key_patcher = mock.patch.object(
            geom,
            "_level_geom_cache_key",
            side_effect=lambda name: (name, "test-mount") if name != "missing" else None,
        )
        self._key_patcher.start()

    def tearDown(self):
        self._key_patcher.stop()
        geom.invalidate_level_geometry_caches()

    def test_put_get_roundtrip(self):
        self.assertTrue(geom.geom_cache_put("a", b"x" * 10, budget=100))
        self.assertEqual(geom.geom_cache_get("a"), b"x" * 10)
        self.assertIsNone(geom.geom_cache_get("missing"))
        self.assertEqual(geom.geom_cache_bytes(), 10)

    def test_lru_eviction_by_bytes_not_entry_count(self):
        geom.geom_cache_put("a", b"a" * 60, budget=100)
        geom.geom_cache_put("b", b"b" * 60, budget=100)
        # 120 > 100: oldest ("a") evicted, newest kept.
        self.assertIsNone(geom.geom_cache_get("a"))
        self.assertEqual(geom.geom_cache_get("b"), b"b" * 60)
        self.assertLessEqual(geom.geom_cache_bytes(), 100)

    def test_get_refreshes_lru_order(self):
        geom.geom_cache_put("a", b"a" * 40, budget=100)
        geom.geom_cache_put("b", b"b" * 40, budget=100)
        geom.geom_cache_get("a")  # a is now most-recently used
        geom.geom_cache_put("c", b"c" * 40, budget=100)
        self.assertEqual(geom.geom_cache_get("a"), b"a" * 40)
        self.assertIsNone(geom.geom_cache_get("b"))
        self.assertEqual(geom.geom_cache_get("c"), b"c" * 40)

    def test_oversized_payload_not_cached_but_reported(self):
        self.assertFalse(geom.geom_cache_put("big", b"x" * 101, budget=100))
        self.assertIsNone(geom.geom_cache_get("big"))
        self.assertEqual(geom.geom_cache_bytes(), 0)

    def test_replacing_same_level_does_not_double_count(self):
        geom.geom_cache_put("a", b"a" * 80, budget=100)
        geom.geom_cache_put("a", b"a" * 30, budget=100)
        self.assertEqual(geom.geom_cache_bytes(), 30)

    def test_invalidate_clears_stats_too(self):
        geom.MEM_LEVEL_GEOM_TEX_STATS["x"] = {"textures_dropped": 3}
        geom.invalidate_level_geometry_caches()
        self.assertEqual(geom.MEM_LEVEL_GEOM_TEX_STATS, {})

    def test_atlas_cap_constant_matches_atlas_grid(self):
        # Paket E: one page is the old 16x16 atlas; the cap is now
        # pages x page size instead of a single page.
        self.assertEqual(geom.ATLAS_PAGE_TILES, 16 * 16)
        self.assertEqual(
            geom.ATLAS_TILE_CAP,
            geom.ATLAS_PAGE_TILES * geom.ATLAS_MAX_PAGES)


class AtlasCapHonestyTests(unittest.TestCase):
    def test_backend_records_and_logs_dropped_textures(self):
        src = (ROOT / "backend" / "level_geom_loader.py").read_text(
            encoding="utf-8")
        self.assertIn("MEM_LEVEL_GEOM_TEX_STATS[level_name]", src)
        self.assertIn("atlas cap for %s", src)
        self.assertIn("dropped_indices", src)

    def test_server_sends_texture_header(self):
        src = (ROOT / "backend" / "routes" / "vfs_level.py").read_text(
            encoding="utf-8")
        self.assertIn("X-Studio-Geom-Textures", src)

    def test_frontend_warns_on_dropped_textures(self):
        src = (ROOT / "frontend" / "modules" / "map_viewport_level.js"
               ).read_text(encoding="utf-8")
        self.assertIn("X-Studio-Geom-Textures", src)
        self.assertIn("Atlas cap:", src)


class StartupNo404Tests(unittest.TestCase):
    def test_default_ogf_ltx_only_loaded_when_mounted(self):
        src = read_shell_js()
        self.assertIn("ogfMatches.includes(defaultOgf)", src)
        # LTX uses the mount-aware helper (empty result = no hardcoded probe).
        self.assertIn("selectDefaultLtx(ltxMatches", src)
        self.assertIn("if (defaultLtx) {", src)
        self.assertNotIn("fetch(`/api/ltx/${encodeURIComponent(defaultLtx)}`)", src)
        self.assertNotIn("await loadOgfModel('dynamics/weapons/wpn_ak74/wpn_ak74.ogf'", src)
        self.assertNotIn("await loadLtxFile('weapons/w_ak74.ltx'", src)

    def test_search_lists_return_matches(self):
        src = read_shell_js()
        self.assertGreaterEqual(src.count("return matches;"), 2)


class CformCacheTests(unittest.TestCase):
    def setUp(self):
        cform_service.invalidate_cform_cache()

    def tearDown(self):
        cform_service.invalidate_cform_cache()

    def test_put_get_and_lru_budget(self):
        key_a = ("a", "/x/level.cform", 1, 10)
        key_b = ("b", "/y/level.cform", 1, 10)
        self.assertTrue(cform_service.cform_cache_put(key_a, b"a" * 60, budget=100))
        self.assertEqual(cform_service.cform_cache_get(key_a), b"a" * 60)
        self.assertTrue(cform_service.cform_cache_put(key_b, b"b" * 60, budget=100))
        self.assertIsNone(cform_service.cform_cache_get(key_a))
        self.assertEqual(cform_service.cform_cache_get(key_b), b"b" * 60)

    def test_file_identity_in_key_prevents_stale(self):
        old = ("promzona", "/m/level.cform", 111, 10)
        new = ("promzona", "/m/level.cform", 222, 10)
        cform_service.cform_cache_put(old, b"old", budget=100)
        self.assertIsNone(cform_service.cform_cache_get(new))


class EnsuredLevelMemoTests(unittest.TestCase):
    def test_memo_fast_path_skips_archive_rescan(self):
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as td:
            mount = pathlib.Path(td)
            lvl = mount / "levels" / "promzona"
            lvl.mkdir(parents=True)
            (lvl / "level.cform").write_bytes(b"x")
            (lvl / "level.ai").write_bytes(b"x")
            # No terrain/ dir (addon level): old code rescanned here.
            db0_vfs._ENSURED_LEVELS.clear()
            db0_vfs._ENSURED_LEVELS.add(
                ("promzona", db0_mount_io._MOUNT_VERSION_CURRENT))
            try:
                with mock.patch.object(db0_mount_io, "get_vfs_mount_dir",
                                       return_value=mount), \
                     mock.patch.object(
                         db0_vfs, "get_global_vfs",
                         side_effect=AssertionError("rescan")):
                    out = db0_vfs.ensure_vfs_level("promzona")
                self.assertEqual(out.resolve(), lvl.resolve())
            finally:
                db0_vfs._ENSURED_LEVELS.clear()

    def test_memo_miss_when_files_gone(self):
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as td:
            mount = pathlib.Path(td)
            db0_vfs._ENSURED_LEVELS.clear()
            db0_vfs._ENSURED_LEVELS.add(
                ("promzona", db0_mount_io._MOUNT_VERSION_CURRENT))
            fake_vfs = mock.Mock()
            fake_vfs.level_entries.return_value = []
            fake_vfs.anomaly_path = ""
            fake_vfs.mo2_path = ""
            fake_vfs.entries = {}
            fake_vfs._archive_sig = []
            try:
                with mock.patch.object(db0_mount_io, "get_vfs_mount_dir",
                                       return_value=mount):
                    out = db0_vfs.ensure_vfs_level("promzona", vfs=fake_vfs)
                # Files missing -> full path ran (level_entries asked).
                fake_vfs.level_entries.assert_called()
                self.assertEqual(out.resolve(),
                                 (mount / "levels" / "promzona").resolve())
            finally:
                db0_vfs._ENSURED_LEVELS.clear()


class SelectiveInvalidationTests(unittest.TestCase):
    def test_exclude_keeps_named_cache(self):
        import cache_registry
        calls = []
        cache_registry.register_cache_invalidator(
            "paket_d_test_keep", lambda: calls.append("keep"))
        cache_registry.register_cache_invalidator(
            "paket_d_test_drop", lambda: calls.append("drop"))
        try:
            report = cache_registry.invalidate_caches(
                "level_change", exclude=("paket_d_test_keep",))
            self.assertEqual(calls, ["drop"])
            self.assertIn("paket_d_test_drop", report["invalidated"])
            self.assertNotIn("paket_d_test_keep", report["invalidated"])
        finally:
            cache_registry._INVALIDATORS.pop("paket_d_test_keep", None)
            cache_registry._INVALIDATORS.pop("paket_d_test_drop", None)


if __name__ == "__main__":
    unittest.main()
