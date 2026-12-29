"""M2.3: cross-module window bridges (per-file; no fake concat scope)."""
from __future__ import annotations

import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
MOD = FE / "modules"


def read_mod(name: str) -> str:
    return (MOD / name).read_text(encoding="utf-8")


def read_fe(name: str) -> str:
    return (FE / name).read_text(encoding="utf-8")


class TestEsModuleGlobalBridges(unittest.TestCase):
    def test_ogf_tab_publishes_viewport_globals(self):
        src = read_mod("ogf_viewer_tab.js")
        self.assertIn("let ogfScene", src)
        self.assertIn("window.ogfScene = ogfScene", src)
        self.assertIn("window.currentOgfPath = currentOgfPath", src)

    def test_map_viewport_does_not_own_duplicate_ogf_state(self):
        shell = read_mod("map_viewport.js")
        init = read_mod("map_viewport_init.js")
        boot = read_mod("map_viewport_bootstrap.js")
        store = read_mod("map_viewport_store.js")
        self.assertNotIn("let ogfScene", shell)
        # initApp (bootstrap) boots the viewport; initMap3D creates the scene.
        self.assertIn("window.initOgf3D?.()", boot)
        self.assertIn("publishMapSpawnBridge", init)
        self.assertIn("installMapSpawnWindowAccessors", init)
        # syncMapSpawnStoreFromLocals lives in the store bridge, not the shell.
        self.assertIn("syncMapSpawnStoreFromLocals", store)
        self.assertNotRegex(shell, r"window\.currentSpawns\s*=")
        # State setters / defineRW live in the store bridge (live delegation),
        # not inline in the shell.
        self.assertIn('set: (v) =>', store)
        self.assertIn("defineRW", store)

    def test_placement_exports_runtime_bridges(self):
        # Each focused module owns its implementation; the thin shell only
        # delegates live via window.* = window.*.
        bar = read_mod("placement_bar.js")
        crud = read_mod("placement_crud.js")
        inspector = read_mod("placement_inspector.js")
        self.assertIn("window.inject3DPlacementBar = inject3DPlacementBar", bar)
        self.assertIn("async function postPlacementAction", crud)
        self.assertIn("window.postPlacementAction = postPlacementAction", crud)
        self.assertIn("window.syncInspectorToStudioObject = syncInspectorToStudioObject", inspector)
        self.assertRegex(bar, r"const MAX_OGF_UPLOAD_BYTES\s*=")
        self.assertIn("window.MAX_OGF_UPLOAD_BYTES = MAX_OGF_UPLOAD_BYTES", bar)
        shell = read_mod("placement_3d_workspace.js")
        self.assertIn("window.inject3DPlacementBar = window.inject3DPlacementBar", shell)
        self.assertIn("window.postPlacementAction = window.postPlacementAction", shell)
        self.assertIn("window.syncInspectorToStudioObject = window.syncInspectorToStudioObject", shell)
        self.assertIn("window.MAX_OGF_UPLOAD_BYTES = window.MAX_OGF_UPLOAD_BYTES", shell)

    def test_v010_calls_placement_bridges_via_window(self):
        v010 = read_fe("studio_v010_alpha.js")
        # R1: the undo/redo history (and its inspector sync) lives in its own module.
        history = read_mod("studio_v010_history.js")
        self.assertIn("window.inject3DPlacementBar?.()", v010)
        self.assertIn("window.syncInspectorToStudioObject?.(sel)", history)
        self.assertNotIn("async function postPlacementAction", v010)
        self.assertNotIn("if (sel) syncInspectorToStudioObject(sel)", v010)
        self.assertNotIn("async function backendHistorySteps", v010)

    def test_bootstrap_instantiates_shared_store(self):
        boot = read_mod("studio_bootstrap.js")
        self.assertIn("window.studioStore = window.createStudioStore()", boot)
        store = read_mod("store.js")
        self.assertIn("syncMapSpawn", store)
        self.assertIn("getMapSpawn", store)

    def test_quest_and_placement_read_spawns_via_window(self):
        quest = read_mod("quest_graph_workspace.js")
        state = read_mod("map_viewport_store.js")
        # The quest graph workspace does not own spawn scene state
        # (that lives in map_viewport_state_core.js, exposed on window via
        # defineRW in map_viewport_store.js), so it must not assign or
        # type-check currentSpawns at all.
        self.assertNotIn("window.currentSpawns", quest)
        self.assertNotRegex(quest, r"typeof currentSpawns")
        # map_viewport_store.js owns currentSpawns and exposes it on window.
        self.assertIn('defineRW("currentSpawns"', state)
        self.assertNotRegex(state, r"typeof currentSpawns")

    def test_split_modules_no_bare_cross_file_spawns(self):
        """Spawn scene handles must not be module-private lets on consumers."""
        for name in ("quest_graph_workspace.js", "placement_3d_workspace.js"):
            src = read_mod(name)
            self.assertNotIn("let spawnGroup", src)
            self.assertNotIn("let currentSpawns", src)

    def test_index_shell_loads_ogf_before_map_viewport(self):
        agg = read_mod("index_app.js")
        self.assertLess(agg.index("ogf_viewer_tab"), agg.index("map_viewport"))


class TestConcatTrapRegression(unittest.TestCase):
    """Guards that per-file checks stay meaningful vs v010_sources concat."""

    def test_v010_alone_lacks_merged_placement_symbols(self):
        v010 = read_fe("studio_v010_alpha.js")
        crud = read_mod("placement_crud.js")
        inspector = read_mod("placement_inspector.js")
        self.assertNotIn("async function postPlacementAction", v010)
        self.assertIn("async function postPlacementAction", crud)
        self.assertNotIn("function syncInspectorToStudioObject", v010)
        self.assertIn("function syncInspectorToStudioObject", inspector)


if __name__ == "__main__":
    unittest.main()