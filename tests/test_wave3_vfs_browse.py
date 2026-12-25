#!/usr/bin/env python3
"""Wave 3: lazy OGF/LTX browse + search backend."""
from __future__ import annotations

import json
import pathlib
import sys
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

import server  # noqa: E402
import vfs_browse_service  # noqa: E402


def _call(method: str, path: str):
    status, _ctype, payload = server.dispatch_inprocess_request(method, path, b"")
    data = json.loads(payload.decode("utf-8")) if payload else {}
    return status, data


class TestVfsBrowseService(unittest.TestCase):
    def test_browse_lists_subdirs_without_flat_cap(self):
        files = [f"actors/stalker_{i}/stalker_{i}.ogf" for i in range(400)]
        files += [f"weapons/w_{i}.ogf" for i in range(50)]
        out = vfs_browse_service.browse_vfs_tree(files, prefix="")
        self.assertEqual(out["mode"], "browse")
        self.assertGreaterEqual(out["subdir_count"], 2)
        self.assertEqual(out["catalog_total"], 450)

    def test_search_finds_beyond_250_list_cap(self):
        files = [f"configs/misc/task/tm_{i:04d}.ltx" for i in range(3500)]
        out = vfs_browse_service.browse_vfs_tree(
            files, q="tm_2999", search_limit=100)
        self.assertEqual(out["mode"], "search")
        self.assertEqual(out["total"], 1)
        self.assertIn("configs/misc/task/tm_2999.ltx", out["matches"])


class TestVfsBrowseRoutes(unittest.TestCase):
    def setUp(self):
        ogf = [f"actors/a{i}/m.ogf" for i in range(300)]
        ltx = [f"configs/c{i}.ltx" for i in range(400)]
        patcher = mock.patch.multiple(server, OGF_FILES=ogf, LTX_FILES=ltx)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_ogf_browse_route_registered(self):
        status, data = _call("GET", "/api/ogf_browse?prefix=actors/")
        self.assertEqual(status, 200)
        self.assertTrue(data.get("ok"))
        self.assertEqual(data["mode"], "browse")
        self.assertGreaterEqual(data["subdir_count"], 1)

    def test_ltx_search_route(self):
        status, data = _call("GET", "/api/ltx_browse?q=c399&search_limit=50")
        self.assertEqual(status, 200)
        self.assertEqual(data["mode"], "search")
        self.assertEqual(data["total"], 1)
        self.assertIn("configs/c399.ltx", data["matches"])


if __name__ == "__main__":
    unittest.main()