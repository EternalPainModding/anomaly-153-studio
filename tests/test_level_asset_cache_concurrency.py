"""Concurrency and freshness hardening for mounted level asset caches.

Covers the in-memory LRU payload caches (level geometry, cform), the
AI raw cache identity key, and the atlas disk-cache source token.
"""
from __future__ import annotations

import os
import sys
import tempfile
from collections import OrderedDict
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

def _write_bumped(path, data):
    """Write *data* and force a distinct mtime.

    On filesystems with coarse timestamp granularity (tmpfs on a 250 Hz kernel)
    two writes inside the same tick share ``st_mtime_ns``, so an mtime-keyed
    cache legitimately cannot tell them apart. Bumping the mtime explicitly
    makes the "file identity changed" condition deterministic instead of
    depending on the filesystem clock.
    """
    path.write_bytes(data)
    st = path.stat()
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))


import ai_graph  # noqa: E402
import cform_service  # noqa: E402
import level_geometry as geom  # noqa: E402
import texture_pipeline as tp  # noqa: E402


class _ConcurrentLruStressTests(unittest.TestCase):
    def test_geom_cache_concurrent_put_get_bytes_no_errors(self):
        errors = []
        key = lambda lvl: ("test-geom", lvl)  # noqa: E731

        def worker(n):
            try:
                for i in range(80):
                    name = f"lvl_{n}_{i % 5}"
                    geom.geom_cache_put(name, bytes([n]) * ((i % 7) + 1),
                                        budget=64)
                    geom.geom_cache_get(name)
                    geom.geom_cache_bytes()
                if n == 0:
                    geom.invalidate_level_geometry_caches()
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        with mock.patch.object(geom, "_level_geom_cache_key", key), \
                mock.patch.object(geom, "MEM_LEVEL_GEOM_CACHE", OrderedDict()), \
                mock.patch.object(geom, "MEM_LEVEL_GEOM_TEX_LIST", {}), \
                mock.patch.object(geom, "MEM_LEVEL_GEOM_TEX_STATS", {}):
            threads = [threading.Thread(target=worker, args=(i,))
                       for i in range(8)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        self.assertEqual(errors, [])
        self.assertLessEqual(geom.geom_cache_bytes(), 64 * 8)

    def test_cform_cache_concurrent_put_get_no_errors(self):
        errors = []

        def worker(n):
            try:
                for i in range(100):
                    key = (n, i % 7)
                    cform_service.cform_cache_put(key, b"x" * (i % 13 + 1),
                                                  budget=128)
                    cform_service.cform_cache_get(key)
                    if i % 25 == 0:
                        cform_service.invalidate_cform_cache()
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,))
                   for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])

    def test_thm_cache_concurrent_clear_and_read_no_errors(self):
        errors = []

        def worker(n):
            try:
                for i in range(100):
                    key = f"lvl:{n}:{i % 3}"
                    with tp._TEX_CACHE_LOCK:
                        tp._THM_CACHE[key] = None
                    tp.invalidate_texture_caches()
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,))
                   for i in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])


class _SharedCacheLockTests(unittest.TestCase):
    def test_level_geometry_texture_cache_shares_texture_pipeline_lock(self):
        # MEM_TEX_CACHE is a single dict shared by both modules.  Using a
        # different lock in level_geometry left concurrent atlas writes and
        # texture-pipeline evictions/clears unserialized.
        self.assertIs(geom._TEX_CACHE_LOCK, tp._TEX_CACHE_LOCK)
        entered = threading.Event()
        release = threading.Event()

        def holder():
            with tp._TEX_CACHE_LOCK:
                entered.set()
                release.wait(2)

        def writer():
            with geom._TEX_CACHE_LOCK:
                blocked.set()

        blocked = threading.Event()
        t_hold = threading.Thread(target=holder)
        t_hold.start()
        self.assertTrue(entered.wait(2))
        t_write = threading.Thread(target=writer)
        t_write.start()
        self.assertFalse(blocked.wait(0.05),
                         "geometry cache lock did not serialize with texture pipeline lock")
        release.set()
        t_hold.join(2)
        t_write.join(2)
        self.assertTrue(blocked.is_set())


class _CacheFreshnessTests(unittest.TestCase):
    def test_ai_raw_cache_reloads_when_file_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            lvl_dir = Path(tmp) / "lvl"
            lvl_dir.mkdir()
            ai = lvl_dir / "level.ai"
            first = b"A" * 64
            ai.write_bytes(first)
            with mock.patch.object(ai_graph, "resolve_level_dir",
                                   lambda *a, **k: lvl_dir):
                got1 = ai_graph._get_level_ai_raw("lvl")
                self.assertEqual(got1, first)
                # Same-size replacement with a new mtime must invalidate.
                second = b"B" * 64
                _write_bumped(ai, second)
                got2 = ai_graph._get_level_ai_raw("lvl")
                self.assertEqual(got2, second)
                self.assertNotEqual(got1, got2)
            ai_graph.invalidate_ai_graph_caches()

    def test_ai_raw_cache_key_includes_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            lvl_dir = Path(tmp) / "lvl"
            lvl_dir.mkdir()
            ai = lvl_dir / "level.ai"
            ai.write_bytes(b"C" * 64)
            with mock.patch.object(ai_graph, "resolve_level_dir",
                                   lambda *a, **k: lvl_dir):
                ai_graph._get_level_ai_raw("lvl")
                self.assertTrue(ai_graph.MEM_AI_RAW_CACHE)
                stored_key = next(iter(ai_graph.MEM_AI_RAW_CACHE))
                self.assertIsInstance(stored_key, tuple)
                self.assertEqual(len(stored_key), 3)
                self.assertEqual(stored_key[0], str(ai))
            ai_graph.invalidate_ai_graph_caches()

    def test_level_source_token_changes_with_file_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            lvl_dir = Path(tmp) / "lvl"
            lvl_dir.mkdir()
            (lvl_dir / "level").write_bytes(b"level-v1")
            (lvl_dir / "level.geom").write_bytes(b"geom-v1")
            with mock.patch.object(geom, "resolve_level_dir",
                                   lambda *a, **k: lvl_dir):
                token1 = geom._level_source_token("lvl")
                self.assertNotEqual(token1, "nosrc")
                _write_bumped(lvl_dir / "level.geom", b"geom-v2")
                token2 = geom._level_source_token("lvl")
                self.assertNotEqual(token1, token2)


if __name__ == "__main__":
    unittest.main()
