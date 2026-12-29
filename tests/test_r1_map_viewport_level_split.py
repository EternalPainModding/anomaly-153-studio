#!/usr/bin/env python3
"""R1 refactor guard: map_viewport_level.js (805) is a thin orchestration shell.

The monolith was split into:
  - map_viewport_level_progress.js (200): honest ticker + splat/terrain textures
  - map_viewport_level_meshes.js   (344): CFORM/geom decode, atlas, meshes
  - map_viewport_level_entities.js (126): AI/spawns/patrols + finalization

This test locks the shell's delegation surface, proves each moved invariant
lives in exactly one owner, keeps every new module under the 450-line cap, and
exercises the preserved partial-load helper under Node.
"""
from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FE = ROOT / "frontend" / "modules"

SHELL = FE / "map_viewport_level.js"
PROGRESS = FE / "map_viewport_level_progress.js"
MESHES = FE / "map_viewport_level_meshes.js"
ENTITIES = FE / "map_viewport_level_entities.js"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class TestMapViewportLevelSplitShell(unittest.TestCase):
    def test_shell_is_a_thin_delegation_facade(self):
        src = read(SHELL)
        self.assertLess(len(src.splitlines()), 450,
                        "shell must stay thin after the split")
        for mod in ("map_viewport_level_progress.js",
                    "map_viewport_level_meshes.js",
                    "map_viewport_level_entities.js"):
            self.assertIn(f'./{mod}"', src, f"shell must delegate to {mod}")
        # Historical window surface is preserved.
        for name in ("cancelLevelLoad", "loadLevel3D", "loadLevel3DInner",
                     "describeLevelPartialLoad"):
            self.assertIn(f"window.{name} = {name};", src)
        # The monolith implementation must not be duplicated in the shell.
        for forbidden in (
            "maxAtlasPage + 1",
            "let _geomEarly",
            "computePropsTriangleCount",
            "Patrols shown 400/",
            "_texFailed(",
            "_splatTexPromise = new Promise",
        ):
            self.assertNotIn(forbidden, src,
                             f"moved implementation leaked into shell: {forbidden}")
        # The optional fetch/validation stays in the shell (transport owner).
        self.assertIn("_optionalFetch", src)
        self.assertIn("geomRes.status === 404", src)

    def test_new_modules_are_focused_and_under_cap(self):
        for path in (PROGRESS, MESHES, ENTITIES):
            size = len(read(path).splitlines())
            self.assertGreater(size, 40, f"{path.name} is suspiciously small")
            self.assertLessEqual(size, 450,
                                f"{path.name} exceeds the 450-line new-file cap")
        # Each owner is meaningfully smaller than the 805-line monolith.
        self.assertLess(len(read(MESHES).splitlines()), 500)

    def test_each_moved_invariant_has_exactly_one_owner(self):
        owners = {
            "shell": read(SHELL),
            "progress": read(PROGRESS),
            "meshes": read(MESHES),
            "entities": read(ENTITIES),
        }
        cases = {
            "shell": ["_optionalFetch", "geomRes.status === 404",
                      "aiRes.status === 404", "invalid response (no positions)"],
            "progress": ["tracker.textureFailed('Terrain splat texture')",
                        "Some level textures failed to load",
                        "failures === 1"],
            "meshes": ["tracker.textureFailed(`Level geom atlas page ${page}`)",
                      "maxAtlasPage + 1", "let _geomEarly = null;",
                      "cformIndexPacked: cform.indexPacked",
                      "geomIndexPacked: _geomEarly.indexPacked",
                      "geomTileFromMeta: _geomEarly.tileFromMeta"],
            "entities": ["computePropsTriangleCount", "Patrols shown 400/",
                       "setLoadedLevelName(levelName)",
                       "refreshPlacedObjectsForLevel",
                       "spData.warning", "setSelectedSpawnIndex(-1);"],
        }
        for owner, tokens in cases.items():
            for token in tokens:
                self.assertIn(token, owners[owner],
                              f"{token} missing from {owner}")
                for other, text in owners.items():
                    if other == owner:
                        continue
                    self.assertNotIn(token, text,
                                     f"{token} duplicated in {other}")


class TestMapViewportLevelSplitNode(unittest.TestCase):
    def test_esm_import_and_window_surface(self):
        script = """
globalThis.window = {};
globalThis.THREE = {};
globalThis.document = { getElementById: () => null, createElement: () => ({}) };
globalThis.performance = { now: () => 0 };
const shell = await import('./frontend/modules/map_viewport_level.js');
const progress = await import('./frontend/modules/map_viewport_level_progress.js');
const meshes = await import('./frontend/modules/map_viewport_level_meshes.js');
const entities = await import('./frontend/modules/map_viewport_level_entities.js');
const out = {
  shell: typeof shell.loadLevel3D === 'function'
    && typeof shell.cancelLevelLoad === 'function'
    && typeof shell.describeLevelPartialLoad === 'function',
  windowSurface: typeof window.cancelLevelLoad === 'function'
    && typeof window.loadLevel3D === 'function'
    && typeof window.loadLevel3DInner === 'function'
    && typeof window.describeLevelPartialLoad === 'function',
  windowIdentity: window.cancelLevelLoad === shell.cancelLevelLoad
    && window.loadLevel3D === shell.loadLevel3D
    && window.describeLevelPartialLoad === shell.describeLevelPartialLoad,
  progress: typeof progress.createLevelProgress === 'function'
    && typeof progress.createLevelTextures === 'function',
  meshes: typeof meshes.buildLevelMeshes === 'function',
  entities: typeof entities.buildLevelEntities === 'function'
    && typeof entities.finalizeLevelLoad === 'function',
  describeOk: JSON.stringify(shell.describeLevelPartialLoad(
    { status: 'ok' }, { status: 'ok' },
    { total_nodes: 100, sampled_nodes: 100 })) === JSON.stringify({ notes: [], toast: null }),
  describeMissing: shell.describeLevelPartialLoad(
    { status: 'missing' }, { status: 'missing' }, null).notes.join('|')
      === 'no level.geom (plain CFORM buildings)|no level.ai (AI overlay empty)',
};
console.log(JSON.stringify(out));
"""
        proc = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        out = json.loads(proc.stdout)
        for key, value in out.items():
            self.assertTrue(value, f"{key} failed: {out}")

    def test_describe_partial_load_node_parity(self):
        # The helper stayed in the shell; run the real function under Node on
        # the same cases the behavioural suite uses.
        helper = read(SHELL)
        start = helper.index("function describeLevelPartialLoad")
        end = helper.index("async function loadLevel3DInner")
        code = f"""
global.window = {{}};
{helper[start:end]}
const out = {{}};
out.ok = describeLevelPartialLoad(
  {{status: "ok"}}, {{status: "ok"}},
  {{total_nodes: 100, sampled_nodes: 100}});
out.missing = describeLevelPartialLoad(
  {{status: "missing"}}, {{status: "missing"}}, null);
out.errors = describeLevelPartialLoad(
  {{status: "error", detail: "Failed to fetch"}},
  {{status: "error", detail: "HTTP 500"}}, null);
out.sampled = describeLevelPartialLoad(
  {{status: "ok"}}, {{status: "ok"}},
  {{total_nodes: 893360, sampled_nodes: 25000}});
console.log(JSON.stringify(out));
"""
        proc = subprocess.run(
            ["node", "-e", code], capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        out = json.loads(proc.stdout)
        self.assertEqual(out["ok"], {"notes": [], "toast": None})
        self.assertIsNone(out["missing"]["toast"])
        self.assertIn("no level.geom", out["missing"]["notes"][0])
        self.assertIn("no level.ai", out["missing"]["notes"][1])
        self.assertIn("level.geom unavailable: Failed to fetch", out["errors"]["toast"])
        self.assertIn("level.ai unavailable: HTTP 500", out["errors"]["toast"])
        self.assertIn("Reload the level to retry", out["errors"]["toast"])
        self.assertIn("sampled 25,000/893,360", out["sampled"]["notes"][0])


if __name__ == "__main__":
    unittest.main()