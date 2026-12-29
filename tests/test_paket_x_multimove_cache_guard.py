from v010_sources import read_v010_alpha_js
"""Paket X: group multi-move, cache-registry gaps, guard gaps.

Prioritization (honest): of the remaining candidates, multi-move
was the biggest solvable feature (multi-select existed, moving
needed one-by-one), and the cache audit found two real gaps --
config_index/spawn_data were not in the central invalidation
registry, and the config index never read LTX-editor overrides at
all, so reference validation judged pre-edit configs.  The
project-generation guard also missed two project-writing routes
(import_mod, export_db0).
"""
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import cache_registry  # noqa: E402
import config_index_mount as mount  # noqa: E402
import config_index_service as cfg  # noqa: E402
import spawn_data_service  # noqa: E402
import v010_core_service as v010  # noqa: E402

from studio_autosave_testkit import patch_shared_autosave_globals  # noqa: E402


class GroupMoveCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)

        def patch_mod(mod, name, value):
            old = getattr(mod, name)
            setattr(mod, name, value)
            self.addCleanup(setattr, mod, name, old)

        patch_shared_autosave_globals(
            patch_mod, self.root, extra_state={"active_level": "promzona"})

    def place(self, level="promzona", **kw):
        body = {"op": "place", "section": "quest_case_01",
                "x": 1.0, "y": 2.0, "z": 3.0, "level": level}
        body.update(kw)
        res = v010.handle_placement_action(body)
        self.assertTrue(res["ok"], res)
        return res["object"]["id"]

    def act(self, body, **kw):
        return v010.handle_placement_action(body, **kw)

    def pos(self, obj_id):
        obj = next(o for o in v010.CURRENT_STATE["placed_objects"]
                   if o["id"] == obj_id)
        return (obj["x"], obj["y"], obj["z"])


class TestGroupMove(GroupMoveCase):
    def test_move_many_atomically_one_undo(self):
        ids = [self.place(x=float(i)) for i in range(3)]
        v010.UNDO_STACK.clear()
        res = self.act({"op": "group_move", "level": "promzona",
                        "ids": ids + [ids[0]],
                        "dx": 10.0, "dy": -1.5, "dz": 2.25})
        self.assertTrue(res["ok"] and res["changed"], res)
        self.assertEqual(res["changed_count"], 3)
        self.assertEqual(self.pos(ids[0]), (10.0, 0.5, 5.25))
        self.assertEqual(self.pos(ids[2]), (12.0, 0.5, 5.25))
        self.assertEqual(len(v010.UNDO_STACK), 1)  # one undo step
        self.assertTrue(v010.perform_undo()["ok"])
        self.assertEqual(self.pos(ids[0]), (0.0, 2.0, 3.0))
        self.assertTrue(v010.perform_redo()["ok"])
        self.assertEqual(self.pos(ids[0]), (10.0, 0.5, 5.25))

    def test_zero_delta_is_noop_without_undo(self):
        ids = [self.place()]
        v010.UNDO_STACK.clear()
        res = self.act({"op": "group_move", "level": "promzona",
                        "ids": ids, "dx": 0, "dy": 0, "dz": 0})
        self.assertTrue(res["ok"] and not res["changed"], res)
        self.assertEqual(len(v010.UNDO_STACK), 0)

    def test_refusals_change_nothing(self):
        ids = [self.place(), self.place(x=5.0)]
        other = self.place(level="l01_escape")
        before = [self.pos(i) for i in ids]
        v010.UNDO_STACK.clear()
        cases = [
            {"ids": ids + ["missing"], "dx": 1},
            {"ids": ids + [other], "dx": 1},          # wrong level
            {"ids": [], "dx": 1},
            {"ids": "nope", "dx": 1},
            {"ids": [123], "dx": 1},
            {"ids": ids, "dx": "bad"},
            {"ids": ids, "dx": float("inf")},
            {"ids": ids, "dx": True},
            {"ids": ids, "dx": 10001},                # delta cap
            {"ids": ids * 501, "dx": 1},              # ids cap
        ]
        for extra in cases:
            body = {"op": "group_move", "level": "promzona"}
            body.update(extra)
            res = self.act(body)
            self.assertFalse(res["ok"], (extra, res))
            self.assertEqual([self.pos(i) for i in ids], before)
            self.assertEqual(len(v010.UNDO_STACK), 0)

    def test_locked_group_refuses_whole_move(self):
        a = self.place(group="Base")
        b = self.place(x=9.0)
        res = self.act({"op": "group_state", "level": "promzona",
                        "group": "Base", "locked": True})
        self.assertTrue(res["ok"], res)
        v010.UNDO_STACK.clear()
        res = self.act({"op": "group_move", "level": "promzona",
                        "ids": [a, b], "dx": 5})
        self.assertFalse(res["ok"], res)
        self.assertEqual(res["code"], "GROUP_LOCKED")
        self.assertEqual(self.pos(b), (9.0, 2.0, 3.0))  # not moved
        self.assertEqual(len(v010.UNDO_STACK), 0)
        # Zero delta on a locked group stays an honest no-op.
        res = self.act({"op": "group_move", "level": "promzona",
                        "ids": [a], "dx": 0, "dy": 0, "dz": 0})
        self.assertTrue(res["ok"] and not res["changed"], res)

    def test_corrupt_position_refuses(self):
        a = self.place()
        b = self.place(x=9.0)
        for obj in v010.CURRENT_STATE["placed_objects"]:
            if obj["id"] == a:
                obj["x"] = "corrupt"
        res = self.act({"op": "group_move", "level": "promzona",
                        "ids": [a, b], "dx": 1})
        self.assertFalse(res["ok"], res)
        self.assertEqual(self.pos(b), (9.0, 2.0, 3.0))

    def test_ai_rebind_counted_honestly(self):
        ids = [self.place(), self.place(x=4.0)]

        def fake_ai(level, x, y, z):
            if x > 100:
                raise RuntimeError("no node")
            return {"level_vertex_id": 42, "game_vertex_id": 7}

        res = self.act({"op": "group_move", "level": "promzona",
                        "ids": ids, "dx": 200},
                       find_nearest_ai_fn=fake_ai)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["ai_rebound"], 0)  # both failed, said so
        res = self.act({"op": "group_move", "level": "promzona",
                        "ids": ids, "dx": -200},
                       find_nearest_ai_fn=fake_ai)
        self.assertEqual(res["ai_rebound"], 2)
        for obj in v010.CURRENT_STATE["placed_objects"]:
            self.assertEqual((obj["lvid"], obj["gvid"]), (42, 7))


class TestConfigIndexOverrides(unittest.TestCase):
    def setUp(self):
        cfg.clear_cache()
        self.addCleanup(cfg.clear_cache)

    def _index(self, root, override_text, project_text):
        overrides = root / "ltx_overrides"
        (overrides / "configs" / "weapons").mkdir(parents=True)
        (overrides / "configs" / "weapons" / "w.ltx").write_text(
            override_text, encoding="utf-8")
        project = root / "gamedata"
        (project / "configs" / "weapons").mkdir(parents=True)
        (project / "configs" / "weapons" / "w.ltx").write_text(
            project_text, encoding="utf-8")

        def patch(obj, name, value):
            old = getattr(obj, name)
            setattr(obj, name, value)
            self.addCleanup(setattr, obj, name, old)

        patch(mount, "_project_ltx_overrides", lambda: overrides)
        patch(mount, "_project_gamedata", lambda: project)
        import db0_vfs

        class FakeVfs:
            anomaly_path = ""
            entries = {}
            _generation = 0

        patch(db0_vfs, "get_global_vfs", lambda: FakeVfs())
        return cfg.config_index(force=True)

    def test_override_shadows_project_and_is_indexed(self):
        with tempfile.TemporaryDirectory() as td:
            index = self._index(
                pathlib.Path(td),
                "[wpn_from_override]\ncost = 1\n",
                "[wpn_from_project]\ncost = 2\n")
            sections = index["known_refs"]["section"]
            self.assertIn("wpn_from_override", sections)
            self.assertNotIn("wpn_from_project", sections)
            self.assertEqual(
                index["origins"].get("project_override"), 1)


class TestCacheRegistryGaps(unittest.TestCase):
    def test_config_index_and_spawn_data_registered(self):
        names = cache_registry.registered_caches()
        self.assertIn("config_index", names)
        self.assertIn("spawn_data", names)

    def test_invalidate_clears_both(self):
        cfg._CACHE["key"] = ("x",)
        cfg._CACHE["index"] = {"stale": True}
        spawn_data_service._CACHE[("k",)] = {"stale": True}
        spawn_data_service._REGISTRY_CACHE["registry"] = {"stale": 1}
        report = cache_registry.invalidate_caches("paket_x_test")
        self.assertTrue(report["ok"], report)
        self.assertIn("config_index", report["invalidated"])
        self.assertIn("spawn_data", report["invalidated"])
        self.assertEqual(cfg._CACHE, {})
        self.assertEqual(spawn_data_service._CACHE, {})
        self.assertEqual(spawn_data_service._REGISTRY_CACHE, {})


class TestWiring(unittest.TestCase):
    def test_frontend_and_server_wiring(self):
        bar = (ROOT / "frontend" / "modules" / "placement_bar.js").read_text(
            encoding="utf-8")
        grp = (ROOT / "frontend" / "modules" / "placement_group.js").read_text(
            encoding="utf-8")
        ops = (ROOT / "frontend" / "modules" / "placement_group_ops.js").read_text(
            encoding="utf-8")
        state = (ROOT / "frontend" / "modules" / "placement_state.js").read_text(
            encoding="utf-8")
        wiring = bar + "\n" + grp + "\n" + ops + "\n" + state
        for needle in ("btnMovePlacedGroup", "inpPlacedMoveDx",
                       "moveSelectedPlacedGroup", '"group_move"'):
            self.assertIn(needle, wiring)
        self.assertNotIn(
            "move/rotate/delete need a single selection",
            read_v010_alpha_js())
        # The guarded POST table lives with the handler that owns the routes.
        server = (ROOT / "backend" / "server_handler.py").read_text(
            encoding="utf-8")
        guard = server.split("_GUARDED_POST_PATHS")[1].split("}")[0]
        self.assertIn('"/api/settings/import_mod"', guard)
        self.assertIn('"/api/export_db0"', guard)
        # The thin shell re-exports the handler.
        shell = (ROOT / "backend" / "server.py").read_text(
            encoding="utf-8")
        self.assertIn("from server_handler import StudioRequestHandler",
                      shell)
        # LTX save/delete/restore drop the config index (live routes).
        ltx_routes = (
            ROOT / "backend" / "routes" / "ltx_override_routes.py").read_text(
            encoding="utf-8")
        self.assertGreaterEqual(
            ltx_routes.count("config_index_service.clear_cache()"), 2)
        persistence = (
            ROOT / "backend" / "autosave_persistence.py").read_text(
            encoding="utf-8")
        self.assertIn(
            '"config_index"',
            persistence.split("level_change")[1].split("))")[0],
        )


if __name__ == "__main__":
    unittest.main()
