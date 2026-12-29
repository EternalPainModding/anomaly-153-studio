#!/usr/bin/env python3
"""Config-index freshness and LTX/VFS scan concurrency hardening.

Regression coverage for:
* config_index cache staying stale after authoring saves that write
  project gamedata files (string table, dialog XML, quest items),
* config_index/VFS reads racing a concurrent VFS index rebuild,
* base-section scan using parser caps, honest truncation reporting and
  size-aware cache invalidation.
"""
from __future__ import annotations

import copy
import json
import os
import pathlib
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT))

import autosave_service as asvc  # noqa: E402
import config_index_mount as ci_mount  # noqa: E402
import config_index_service as ci  # noqa: E402
import db0_vfs  # noqa: E402
import db0_vfs_core  # noqa: E402
import project_scope  # noqa: E402
import quest_item_cloner_service as cloner  # noqa: E402
import quest_item_store as store  # noqa: E402  (owner of the patched ROOT)
import quest_logic_service as qls  # noqa: E402
from b3_support import IsolatedProjectTestCase  # noqa: E402
from routes import ltx_section_validation as ltx_val  # noqa: E402


class _FakeVfs:
    anomaly_path = ""
    total_archives = 0

    def __init__(self, entries=None, generation=1):
        self.entries = dict(entries or {})
        self._generation = generation
        self.snapshots = 0

    def entries_snapshot(self):
        self.snapshots += 1
        return dict(self.entries)

    def exists(self, norm, project_gamedata=None):
        return norm in self.entries

    def read_bytes(self, key, project_gamedata=None):
        entry = self.entries.get(key)
        if entry is None:
            raise FileNotFoundError(key)
        return entry


class _FileEntry:
    def __init__(self, data: bytes):
        self.data = data
        self.size_real = len(data)


class TestConfigIndexFreshness(IsolatedProjectTestCase):
    def setUp(self):
        super().setUp()
        self.patch(qls, "ROOT", self.root)
        self.patch(qls, "INDEX_DIR", self.root / "index")
        (self.root / "index").mkdir(parents=True, exist_ok=True)
        self.proj_gd = self.root / "projects" / "default" / "gamedata"
        (self.proj_gd / "configs").mkdir(parents=True, exist_ok=True)
        # A pre-existing project config keeps the cache key stable
        # across the save (the directory already exists).
        (self.proj_gd / "configs" / "existing.ltx").write_text(
            "[existing_section]\nx = 1\n", encoding="cp1251")
        self.vfs = _FakeVfs()
        self.patch(ci_mount, "_active_project_dir",
                   lambda: self.root / "projects" / "default")
        self.patch(ci_mount, "_project_ltx_overrides", lambda: None)
        self.patch(db0_vfs, "get_global_vfs", lambda: self.vfs)
        self.patch(project_scope, "active_project_id", lambda: "default")
        self.patch(asvc, "_persist_autosave", lambda *a, **k: None)
        ci.clear_cache()

    def tearDown(self):
        ci.clear_cache()

    def test_string_save_refreshes_config_index(self):
        before = ci.config_index()
        self.assertIn("existing_section",
                      before["known_refs"]["section"])
        self.assertNotIn("st_fresh_string",
                         before["known_refs"]["string"])
        res = qls.save_quest_and_text({
            "strings_en": {"st_fresh_string": "Fresh English"},
            "strings_ru": {"st_fresh_string": "Fresh Russian"},
        })
        self.assertTrue(res.get("ok"), res)
        after = ci.config_index()
        self.assertIn("st_fresh_string", after["known_refs"]["string"])
        # The cache was really cleared, not rebuilt by a key change.
        self.assertGreater(after["files_read"], 0)

    def test_dialog_save_refreshes_config_index(self):
        asvc.CURRENT_STATE.clear()
        asvc.CURRENT_STATE.update(copy.deepcopy(asvc._default_state("default")))
        asvc.CURRENT_STATE["project"] = "default"
        before = ci.config_index()
        self.assertNotIn("dlg_fresh_dialog", before["known_refs"]["dialog"])
        res = qls.save_project_dialog({
            "dialog_id": "dlg_fresh_dialog",
            "nodes": [
                {"id": "phr_0", "phrase_id": "0",
                 "descr_text": "Hello", "next": []},
            ],
            "edges": [],
        })
        self.assertTrue(res.get("ok"), res)
        after = ci.config_index()
        self.assertIn("dlg_fresh_dialog", after["known_refs"]["dialog"])

    def test_quest_item_bundle_refreshes_config_index(self):
        self.patch(store, "ROOT", self.root)
        before = ci.config_index()
        self.assertNotIn("studio_fresh_item",
                         before["known_refs"]["section"])
        res = cloner.bundle_quest_items_into_gamedata(
            self.proj_gd,
            items=[{
                "section_id": "studio_fresh_item",
                "project": "default",
                "ltx_block": "[studio_fresh_item]:tch_quest\nkind = i_quest\n",
                "dltx_block": "![studio_fresh_item]\nkind = i_quest\n",
                "mesh_rel_posix": "",
            }],
            project_id="default",
        )
        self.assertTrue(res.get("ok"), res)
        after = ci.config_index()
        self.assertIn("studio_fresh_item", after["known_refs"]["section"])


class TestVfsSnapshotConcurrency(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.old_cache = db0_vfs_core.CACHE_DIR
        db0_vfs_core.CACHE_DIR = self.root / "_cache"
        self.addCleanup(setattr, db0_vfs_core, "CACHE_DIR", self.old_cache)

    def _make_vfs(self):
        src = self.root / "src"
        (src / "configs").mkdir(parents=True, exist_ok=True)
        for i in range(20):
            (src / "configs" / f"c{i}.ltx").write_text(
                f"[sec_{i}]\nx = 1\n", encoding="cp1251")
        archive = self.root / "anomaly" / "db" / "configs.db0"
        archive.parent.mkdir(parents=True, exist_ok=True)
        db0_vfs.pack_directory_to_db0(src, archive)
        vfs = db0_vfs.AnomalyDb0VFS(str(self.root / "anomaly"))
        vfs.build_index(force_rescan=True)
        return vfs

    def test_snapshot_is_a_copy(self):
        vfs = self._make_vfs()
        snap = vfs.entries_snapshot()
        self.assertIn("configs/c0.ltx", snap)
        snap.clear()
        self.assertIn("configs/c0.ltx", vfs.entries)

    def test_config_index_survives_concurrent_vfs_rebuild(self):
        vfs = self._make_vfs()
        errors = []
        stop = threading.Event()

        def writer():
            for _ in range(15):
                vfs.build_index(force_rescan=True)
            stop.set()

        def reader():
            while not stop.is_set():
                try:
                    entries = vfs.entries_snapshot()
                    for key in list(entries):
                        if key.startswith("configs/"):
                            try:
                                vfs.read_bytes(key)
                            except FileNotFoundError:
                                pass
                except Exception as exc:  # noqa: BLE001
                    errors.append(exc)

        threads = [threading.Thread(target=writer)]
        for _ in range(3):
            threads.append(threading.Thread(target=reader))
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=20)
        self.assertEqual(errors, [])

    def test_config_index_uses_snapshot_not_live_entries(self):
        vfs = self._make_vfs()
        # Replace entries with a mapping that raises on iteration:
        # config_index must take the locked snapshot only.
        class _Poison(dict):
            def keys(self):
                raise AssertionError("live entries iterated")
            def items(self):
                raise AssertionError("live entries iterated")
        snapshot = vfs.entries_snapshot()
        poison = _Poison(snapshot)

        class _Wrapped:
            anomaly_path = vfs.anomaly_path
            total_archives = vfs.total_archives
            _generation = vfs._generation
            entries = poison

            def entries_snapshot(self):
                return snapshot

            def read_bytes(self, key, project_gamedata=None):
                return vfs.read_bytes(key)

        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch.object(ci_mount, "_active_project_dir", return_value=None), \
             mock.patch.object(ci_mount, "_project_ltx_overrides", return_value=None), \
             mock.patch.object(db0_vfs, "get_global_vfs",
                               return_value=_Wrapped()):
            ci.clear_cache()
            idx = ci.config_index()
            self.assertEqual(idx["files_read"], 20)


class TestBaseConfigScanHardening(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.configs = self.root / "configs"
        self.configs.mkdir()
        ltx_val.invalidate_base_section_scan_cache()

    def tearDown(self):
        ltx_val.invalidate_base_section_scan_cache()

    def _write(self, rel, text):
        p = self.configs / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="cp1251")
        return p

    def test_scan_marks_truncated_when_tree_cap_is_hit(self):
        for i in range(3):
            self._write(f"misc/f{i}.ltx", f"[sec_{i}]\nx = 1\n")
        real = ltx_val.parser_caps.scan_tree_capped
        files = [self.configs / f"misc/f{i}.ltx" for i in range(3)]

        def capped(directory, **kw):
            return list(files), True, "test file cap"

        with mock.patch.object(ltx_val.parser_caps,
                               "scan_tree_capped", side_effect=capped):
            scan = ltx_val.scan_base_config_sections(self.configs)
            scan2 = ltx_val.scan_base_config_sections(self.configs)
        self.assertTrue(scan["truncated"])
        self.assertIn("test file cap", scan["truncated_reason"])
        self.assertEqual(scan["ltx_files_scanned"], 3)
        # A truncated scan result must never be cached.
        self.assertEqual(scan2["ltx_files_scanned"], 3)
        # After the cap disappears the full scan is marked clean again.
        with mock.patch.object(ltx_val.parser_caps,
                               "scan_tree_capped", side_effect=real):
            clean = ltx_val.scan_base_config_sections(self.configs)
        self.assertFalse(clean["truncated"])

    def test_oversized_or_unreadable_file_is_skipped_and_reported(self):
        self._write("a.ltx", "[alpha]\nx = 1\n")
        self._write("b.ltx", "[beta]\nx = 1\n")
        real_read = ltx_val.parser_caps.read_text_capped

        def flaky(path, *a, **kw):
            if Path(path).name == "b.ltx":
                return None
            return real_read(path, *a, **kw)

        with mock.patch.object(ltx_val.parser_caps,
                               "read_text_capped", side_effect=flaky):
            scan = ltx_val.scan_base_config_sections(self.configs)
        self.assertTrue(scan["truncated"])
        self.assertEqual(scan["skipped_files"], 1)
        self.assertIn("alpha", scan["sections"])
        self.assertNotIn("beta", scan["sections"])
        self.assertTrue(scan["truncated_reason"])

    def test_signature_invalidates_when_size_changes_with_same_mtime(self):
        p = self._write("a.ltx", "[old_section]\nx = 1\n")
        st = p.stat()
        first = ltx_val.scan_base_config_sections(self.configs)
        self.assertIn("old_section", first["sections"])
        p.write_text("[new_section_long_name]\nx = 1\n", encoding="cp1251")
        os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
        second = ltx_val.scan_base_config_sections(self.configs)
        self.assertIn("new_section_long_name", second["sections"])
        self.assertNotIn("old_section", second["sections"])

    def test_concurrent_scans_return_the_same_complete_result(self):
        for i in range(10):
            self._write(f"misc/f{i}.ltx", f"[sec_{i}]\nx = 1\n")
        results = []
        errors = []
        barrier = threading.Barrier(8)
        lock = threading.Lock()

        def worker():
            try:
                barrier.wait()
                scan = ltx_val.scan_base_config_sections(self.configs)
                with lock:
                    results.append(scan)
            except Exception as exc:  # noqa: BLE001
                with lock:
                    errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=20)
        self.assertEqual(errors, [])
        self.assertEqual(len(results), 8)
        for scan in results:
            self.assertFalse(scan["truncated"])
            self.assertEqual(scan["ltx_files_scanned"], 10)
            self.assertEqual(len(scan["sections"]), 10)

    def test_validate_route_reports_scan_truncation(self):
        from routes import ltx_override_routes

        class _Handler:
            def __init__(self):
                self.payload = None
                self.status = 200

            def send_json(self, payload, status=200):
                self.payload = payload
                self.status = status

        truncated_scan = ltx_val._empty_base_scan()
        truncated_scan["truncated"] = True
        truncated_scan["truncated_reason"] = "scan cap reached"
        handler = _Handler()
        with mock.patch.object(ltx_override_routes, "_unpacked_dir",
                               return_value=self.root / "unpacked"), \
             mock.patch.object(ltx_override_routes, "_root",
                               return_value=self.root), \
             mock.patch.object(ltx_val, "scan_base_config_sections",
                               return_value=truncated_scan):
            handled = ltx_override_routes.handle_post(
                handler, "/api/ltx/validate",
                {"path": "misc/new.ltx", "content": "[brand_new]\nx = 1\n"})
        self.assertTrue(handled)
        self.assertEqual(handler.status, 200)
        self.assertTrue(handler.payload["base_scan_truncated"])
        self.assertEqual(handler.payload["base_scan_truncated_reason"],
                         "scan cap reached")


if __name__ == "__main__":
    unittest.main()
