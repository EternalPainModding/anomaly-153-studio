#!/usr/bin/env python3
"""
R1 bug-hunt regression: the Spawn & Load Check must accept a placed object
whose mesh is present loose (unpacked addon data) or in the active project's
gamedata, not only when it happens to be indexed in the packed .db0 VFS.

The check previously used ``vfs.exists()`` alone, which only consults the
packed .db0 index, so legitimate loose/project meshes were reported as
missing (false FAIL -> export blocked).
"""

from __future__ import annotations

import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import autosave_service as asvc  # noqa: E402
import console_log as cl  # noqa: E402
import spawn_check_service as scs  # noqa: E402


class _FakeEntry:
    def __init__(self, vfs_path: str, size_real: int = 1):
        self.vfs_path = vfs_path
        self.size_real = size_real


class _FakeVfs:
    """Synthetic packed .db0 VFS with an on-disk loose gamedata root."""

    def __init__(self, entries, anomaly_path: str):
        self.entries = dict(entries)
        self.total_archives = 1
        self.anomaly_path = anomaly_path

    def exists(self, vfs_path: str) -> bool:
        return vfs_path in self.entries


def _reset_state() -> None:
    asvc.CURRENT_STATE.clear()
    asvc.CURRENT_STATE.update(asvc._default_state("default"))
    asvc.UNDO_STACK.clear()
    asvc.REDO_STACK.clear()
    cl.CONSOLE_LOGS.clear()
    cl._LOG_SEQ = 0


class TestSpawnCheckLooseAndProjectMeshes(unittest.TestCase):
    def setUp(self):
        _reset_state()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)
        # The shared test fixture patches the projects dir to a temp tree so
        # project-gamedata lookups stay hermetic.
        self._projects_patch = mock.patch.object(
            asvc, "PROJECTS_DIR", self.root / "projects")
        self._projects_patch.start()
        self.addCleanup(self._projects_patch.stop)
        self._vfs_patch = mock.patch.object(scs.db0_vfs, "get_global_vfs")
        self._vfs_mock = self._vfs_patch.start()
        self.addCleanup(self._vfs_patch.stop)
        # Never treat this as the hermetic E2E fixture (no e2e_hermetic flag).
        self._settings_patch = mock.patch.object(
            scs.settings_service, "load_settings",
            return_value={"e2e_hermetic": False})
        self._settings_patch.start()
        self.addCleanup(self._settings_patch.stop)
        # Ignore an ambient ANOMALY_STUDIO_E2E=1 from the outer harness.
        self._env_patch = mock.patch.dict(
            os.environ, {"ANOMALY_STUDIO_E2E": ""})
        self._env_patch.start()
        self.addCleanup(self._env_patch.stop)

    def _mount(self, anomaly_root: pathlib.Path,
               extra_entries=None) -> _FakeVfs:
        entries = {
            "levels/l01_escape/level.cform": _FakeEntry("levels/l01_escape/level.cform"),
            "levels/l01_escape/level.ai": _FakeEntry("levels/l01_escape/level.ai"),
        }
        # Check 1 requires a realistically large packed index.
        entries.update(
            {f"bulk/{i:06d}.bin": _FakeEntry(f"bulk/{i:06d}.bin")
             for i in range(1001)})
        if extra_entries:
            entries.update(extra_entries)
        vfs = _FakeVfs(entries, str(anomaly_root))
        self._vfs_mock.return_value = vfs
        return vfs

    def _place(self, mesh: str, lvid: int = 7) -> None:
        asvc.CURRENT_STATE["placed_objects"].append({
            "id": "oid", "name": "obj_01", "section": "quest_case_01",
            "mesh": mesh, "level": "l01_escape", "lvid": lvid, "gvid": 123,
            "x": 1.0, "y": 2.0, "z": 3.0,
        })

    def _failures(self, res):
        return [c for c in res["checks"] if c["status"] == "FAIL"]

    def test_loose_anomaly_mesh_passes(self):
        # Addon data shipped unpacked next to packed base archives.
        mesh_dir = self.root / "gamedata" / "meshes" / "static"
        mesh_dir.mkdir(parents=True)
        (mesh_dir / "mesh.ogf").write_bytes(b"OGF-placeholder")
        self._mount(self.root)
        self._place("static/mesh")
        res = scs.run_spawn_and_load_check({})
        self.assertEqual(res["fail_count"], 0, msg=res["checks"])
        valid = [c for c in res["checks"]
                 if c["code"] == "SPAWN_ENTITY_VALID"]
        self.assertEqual(len(valid), 1)
        self.assertEqual(valid[0]["status"], "PASS")

    def test_project_gamedata_mesh_passes(self):
        # Mesh added to the active project's gamedata workspace (common for
        # custom placed assets) must be found before the check fails.
        mesh_dir = (self.root / "projects" / "default" / "gamedata"
                    / "meshes" / "static")
        mesh_dir.mkdir(parents=True)
        (mesh_dir / "mesh.ogf").write_bytes(b"OGF-placeholder")
        self._mount(self.root / "does-not-exist")
        self._place("static/mesh")
        res = scs.run_spawn_and_load_check({})
        self.assertEqual(res["fail_count"], 0, msg=res["checks"])
        valid = [c for c in res["checks"]
                 if c["code"] == "SPAWN_ENTITY_VALID"]
        self.assertEqual(len(valid), 1)
        self.assertEqual(valid[0]["status"], "PASS")

    def test_mesh_in_other_project_does_not_pass(self):
        # Do not turn the project lookup into a blanket scan: a mesh that
        # only exists in a different project must still be missing.
        mesh_dir = (self.root / "projects" / "other" / "gamedata"
                    / "meshes" / "static")
        mesh_dir.mkdir(parents=True)
        (mesh_dir / "mesh.ogf").write_bytes(b"OGF-placeholder")
        self._mount(self.root / "does-not-exist")
        self._place("static/mesh")
        res = scs.run_spawn_and_load_check({})
        missing = [c for c in res["checks"]
                   if c["code"] == "SPAWN_MESH_MISSING"]
        self.assertEqual(len(missing), 1)
        self.assertEqual(missing[0]["status"], "FAIL")
        self.assertFalse(res["ok"])

    def test_missing_mesh_still_fails(self):
        # Guard against "loose lookup always succeeds": a mesh that exists
        # nowhere must still be an honest FAIL.
        self._mount(self.root / "does-not-exist")
        self._place("static/does-not-exist")
        res = scs.run_spawn_and_load_check({})
        missing = [c for c in res["checks"]
                   if c["code"] == "SPAWN_MESH_MISSING"]
        self.assertEqual(len(missing), 1)
        self.assertEqual(missing[0]["status"], "FAIL")
        self.assertFalse(res["ok"])


if __name__ == "__main__":
    unittest.main()