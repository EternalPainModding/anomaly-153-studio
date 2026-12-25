#!/usr/bin/env python3
"""
Regression test: server.dispatch_inprocess_request delegates live
GET/POST routes to backend.routes.* modules (M2.2 P1 review fix).

Proves that requests routed through the in-process dispatch path are
handled by the extracted route modules in backend/routes/*, not by
inline bodies in server.py.  This guards against regression where
server.py reverts to handling routes inline while the route modules
become dead sidecar copies.

``backend/`` is added to ``sys.path`` (same as server.py and every
other backend test) so ``import server`` and ``import routes`` resolve.
"""
from __future__ import annotations

import json
import pathlib
import sys
import unittest
from unittest.mock import patch

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(REPO))

import server  # noqa: E402
import routes  # noqa: E402


def _call(method, path, body=None, query=None):
    raw = json.dumps(body).encode("utf-8") if body is not None else b""
    full_path = path if query is None else f"{path}?{query}"
    status, _ctype, payload = server.dispatch_inprocess_request(method, full_path, raw)
    try:
        data = json.loads(payload.decode("utf-8"))
    except Exception:
        data = {}
    return status, data


class TestServerDelegatesToRoutes(unittest.TestCase):
    """Prove dispatch_inprocess_request hits backend.routes.* modules."""

    def test_get_delegates_to_quest_dialog(self):
        """GET /api/quests/graph is handled by routes.quest_dialog.handle_get."""
        with patch.object(routes.quest_dialog, "handle_get") as mock_handle:
            mock_handle.return_value = True
            status, data = _call("GET", "/api/quests/graph")
            mock_handle.assert_called_once()
            handler, path, qs = mock_handle.call_args[0]
            self.assertEqual(path, "/api/quests/graph")
            self.assertIsInstance(qs, dict)

    def test_post_delegates_to_ltx_dltx(self):
        """POST /api/save_ltx is handled by routes.ltx_dltx.handle_post."""
        with patch.object(routes.ltx_dltx, "handle_post") as mock_handle:
            mock_handle.return_value = True
            status, data = _call(
                "POST", "/api/save_ltx",
                body={"path": "demo.ltx", "content": "[x]\n"},
            )
            mock_handle.assert_called_once()
            handler, path, body = mock_handle.call_args[0]
            self.assertEqual(path, "/api/save_ltx")
            self.assertEqual(body["path"], "demo.ltx")

    def test_all_post_route_groups_delegate(self):
        """Every POST route group's handle_post is reachable via dispatch."""
        cases = [
            ("/api/qa_browser_report", routes.diagnostics),
            ("/api/autosave", routes.diagnostics),
            ("/api/undo", routes.diagnostics),
            ("/api/redo", routes.diagnostics),
            ("/api/save_particle", routes.diagnostics),
            ("/api/placement/action", routes.placement),
            ("/api/save_spawns", routes.placement),
            ("/api/play_in_engine", routes.placement),
            ("/api/quests/save", routes.quest_dialog),
            ("/api/quests/export_mod", routes.quest_dialog),
            ("/api/quests/typecheck", routes.quest_dialog),
            ("/api/eden/save", routes.quest_dialog),
            ("/api/ogf/import_custom", routes.assets),
            ("/api/save_ltx", routes.ltx_dltx),
            ("/api/ltx_overrides/delete", routes.ltx_dltx),
            ("/api/ltx_overrides/restore", routes.ltx_dltx),
            ("/api/spawn_load_check", routes.export_preflight),
            ("/api/pack_db", routes.export_preflight),
            ("/api/projects/create", routes.settings_projects),
            ("/api/settings/browse_dir", routes.settings_projects),
            ("/api/map/generate_smart_terrain", routes.studio_catalog),
            ("/api/landscape/preset", routes.landscape_routes),
        ]
        for path, module in cases:
            with self.subTest(path=path):
                with patch.object(module, "handle_post") as mock_handle:
                    mock_handle.return_value = True
                    _call("POST", path, {})
                    mock_handle.assert_called_once()
                    self.assertEqual(mock_handle.call_args[0][1], path)

    def test_all_get_route_groups_delegate(self):
        """Every GET route group's handle_get is reachable via dispatch."""
        cases = [
            ("/api/console_logs", routes.diagnostics),
            ("/api/qa_hold_until_done", routes.diagnostics),
            ("/api/ogf_list", routes.vfs_level),
            ("/api/texture/act/wpn.dds", routes.vfs_level),
            ("/api/level_geom/l01_escape", routes.vfs_level),
            ("/api/quests/graph", routes.quest_dialog),
            ("/api/quests/download_mod/demo.zip", routes.quest_dialog),
            ("/api/eden/l01_escape", routes.quest_dialog),
            ("/api/ltx_overrides", routes.ltx_dltx),
            ("/api/ltx_overrides/diff", routes.ltx_dltx),
            ("/api/ltx/configs/demo.ltx", routes.ltx_dltx),
            ("/api/projects", routes.settings_projects),
            ("/api/overview", routes.studio_catalog),
            ("/api/addons", routes.studio_catalog),
            ("/api/smart_terrains/l01_escape", routes.studio_catalog),
            ("/api/level_spawns/l01_escape", routes.level_spawns_read),
        ]
        for path, module in cases:
            with self.subTest(path=path):
                with patch.object(module, "handle_get") as mock_handle:
                    mock_handle.return_value = True
                    _call("GET", path)
                    mock_handle.assert_called_once()
                    self.assertEqual(mock_handle.call_args[0][1], path)

    def test_no_dead_inline_quest_dialog_get_copies_in_server(self):
        """M2.2: dead inline copies of quest_dialog GET routes must not linger
        in server.py (they are unreachable because routes.quest_dialog handles
        them first in the delegation block)."""
        src = pathlib.Path(server.__file__).read_text(encoding="utf-8")
        self.assertNotIn('if path == "/api/quests/graph":', src)
        self.assertNotIn(
            'path.startswith("/api/quests/campaign/")', src)
        self.assertNotIn(
            'path.startswith("/api/quests/dialog/")', src)
        self.assertNotIn('path == "/api/loadscreen_tips"', src)

    def test_no_dead_inline_ltx_and_projects_get_copies_in_server(self):
        """M2.2: LTX/settings GET routes must not linger as dead inline copies."""
        src = pathlib.Path(server.__file__).read_text(encoding="utf-8")
        self.assertNotIn('if path == "/api/projects":', src)
        self.assertNotIn('if path == "/api/ltx_overrides":', src)
        self.assertNotIn('if path == "/api/ltx_overrides/diff":', src)
        self.assertNotIn('if path.startswith("/api/ltx/"):', src)

    def test_no_dead_post_shim_copies_in_server(self):
        """M2.2: POST paths delegated above must not repeat in dead shims."""
        src = pathlib.Path(server.__file__).read_text(encoding="utf-8")
        self.assertNotIn('if path == "/api/quests/export_mod":', src)
        self.assertNotIn('if path == "/api/save_ltx":', src)
        self.assertNotIn(
            'if path in ("/api/ltx_overrides/delete", '
            '"/api/ltx_overrides/restore"):', src)

    def test_no_dead_inline_remaining_get_copies_in_server(self):
        """M2.2: moved GET routes must not linger as inline copies in server.py."""
        src = pathlib.Path(server.__file__).read_text(encoding="utf-8")
        self.assertNotIn('if path == "/api/qa_hold_until_done":', src)
        self.assertNotIn('path.startswith("/api/smart_terrains/")', src)
        self.assertNotIn('path.startswith("/api/quests/download_mod/")', src)
        self.assertNotIn('path.startswith("/api/eden/")', src)
        self.assertNotIn('if path == "/api/overview":', src)
        self.assertNotIn('if path == "/api/addons":', src)
        self.assertNotIn('path.startswith("/api/texture/")', src)
        self.assertNotIn('path.startswith("/api/level_geom/")', src)
        self.assertNotIn('path.startswith("/api/level_spawns/")', src)

    def test_no_dead_inline_remaining_post_copies_in_server(self):
        """M2.2: moved POST routes must not linger as inline copies in server.py."""
        src = pathlib.Path(server.__file__).read_text(encoding="utf-8")
        self.assertNotIn('if path == "/api/qa_browser_report":', src)
        self.assertNotIn('if path == "/api/autosave":', src)
        self.assertNotIn('if path == "/api/undo":', src)
        self.assertNotIn('if path == "/api/redo":', src)
        self.assertNotIn('if path == "/api/save_particle":', src)
        self.assertNotIn('if path == "/api/map/generate_smart_terrain":', src)
        self.assertNotIn('if path == "/api/quests/typecheck":', src)
        self.assertNotIn('if path == "/api/landscape/patch_5layers":', src)
        self.assertNotIn('if path == "/api/eden/save":', src)
        self.assertNotIn('if path == "/api/save_spawns":', src)
        self.assertNotIn(
            'if path in ("/api/play_in_engine", "/api/studio/play-in-engine"):',
            src)
        self.assertNotIn('if path == "/api/pack_db":', src)


if __name__ == "__main__":
    unittest.main()
