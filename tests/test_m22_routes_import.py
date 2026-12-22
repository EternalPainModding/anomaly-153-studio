#!/usr/bin/env python3
"""
Unit tests for backend/routes/__init__.py (M2.2 route-module package).

Verifies P0 review fix: ``import backend.routes`` / ``import routes`` never
raises ``ImportError`` even though the ``quest_dialog`` and ``vfs_level``
route modules are not yet implemented (they land in M2.2). The package must
import cleanly, expose every route group that exists, and keep the gated
modules accessible (as ``None``) rather than missing.

Import convention: ``backend/`` is added to ``sys.path`` (same as ``server.py``
and every other backend test) so the route modules' top-level imports
(``studio_context``, ``path_security``, ``v010_core_service``, ...) resolve.
"""

from __future__ import annotations

import importlib
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

import backend.routes as routes  # noqa: E402
import routes as routes_top  # noqa: E402  (top-level name once backend/ is on path)


class TestRoutesPackageImport(unittest.TestCase):
    """P0: importing the routes package never raises ImportError."""

    def test_import_backend_routes_does_not_raise(self):
        pkg = importlib.import_module("backend.routes")
        self.assertIsNotNone(pkg)
        self.assertIs(pkg, routes)

    def test_import_routes_top_level_does_not_raise(self):
        pkg = importlib.import_module("routes")
        self.assertIsNotNone(pkg)

    def test_existing_route_modules_are_accessible(self):
        for name in (
            "assets",
            "diagnostics",
            "export_preflight",
            "ltx_dltx",
            "placement",
            "settings_projects",
            "vfs_level",
        ):
            with self.subTest(module=name):
                self.assertIsNotNone(getattr(routes, name), name)

    def test_gated_missing_modules_accessible_not_error(self):
        # quest_dialog landed in M2.2 slice 2 and is now a real route module;
        # vfs_level landed in M2.2 slice 1 and is also a real route module.
        # Both must be importable attributes rather than raising AttributeError.
        self.assertTrue(hasattr(routes, "quest_dialog"))
        self.assertTrue(hasattr(routes, "vfs_level"))
        self.assertIsInstance(routes.quest_dialog, type(routes.vfs_level))
        self.assertTrue(callable(getattr(routes.quest_dialog, "handle_get", None)))
        self.assertTrue(callable(getattr(routes.quest_dialog, "handle_post", None)))
        self.assertIsInstance(routes.vfs_level, type(routes.diagnostics))
        self.assertTrue(callable(getattr(routes.vfs_level, "handle_get", None)))
        self.assertTrue(callable(getattr(routes.vfs_level, "handle_post", None)))

    def test_every_all_name_is_importable(self):
        for name in routes.__all__:
            with self.subTest(module=name):
                self.assertIsNotNone(getattr(routes, name), name)
                # importlib round-trip through the package attribute.
                mod = importlib.import_module(f"backend.routes.{name}")
                self.assertIs(mod, getattr(routes, name))

    def test_route_modules_expose_handle_get_and_handle_post(self):
        for name in routes.__all__:
            with self.subTest(module=name):
                mod = getattr(routes, name)
                self.assertTrue(callable(getattr(mod, "handle_get", None)), name)
                self.assertTrue(callable(getattr(mod, "handle_post", None)), name)

    def test_top_level_routes_matches_backend_routes_members(self):
        # Both import forms resolve the same set of route modules.
        self.assertEqual(set(routes_top.__all__), set(routes.__all__))


if __name__ == "__main__":
    unittest.main()
