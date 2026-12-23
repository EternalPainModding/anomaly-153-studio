"""Paket U: LTX-editor export path + slim end-user archive.

- LTX saves used to land only in the VFS mount cache, so .db0/MO2
  exports silently shipped without the edit.  They are now project
  overrides (projects/<id>/ltx_overrides/configs/<rel>) bundled into
  both export routes, with honest collision warnings and caps.
- The release archive no longer packs dev-only tracked files
  (tests/, .github/, internal audit/checklist, builder/gate, bench
  tools) or the other platform's launcher/native libs; verification
  rejects them if present.
"""
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tarfile
import tempfile
import unittest
from frontend_shell_sources import read_shell_js

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
import export_bundle  # noqa: E402


def load_cli(name):
    spec = importlib.util.spec_from_file_location(
        name, ROOT / "cli" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


build_releases = load_cli("build_releases")


class TestLtxOverrides(unittest.TestCase):
    def test_save_load_collect_bundle_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            saved = export_bundle.save_ltx_override(
                root, "proj_a", "weapons/w_ak74.ltx",
                b"[wpn_ak74]\ncost = 42\n")
            self.assertEqual(saved["export_path"],
                             "gamedata/configs/weapons/w_ak74.ltx")
            self.assertEqual(
                export_bundle.load_ltx_override(
                    root, "proj_a", "weapons/w_ak74.ltx"),
                b"[wpn_ak74]\ncost = 42\n")
            # Project isolation: another project sees nothing.
            self.assertIsNone(export_bundle.load_ltx_override(
                root, "proj_b", "weapons/w_ak74.ltx"))
            gd = root / "staging" / "gamedata"
            gd.mkdir(parents=True)
            report = export_bundle.bundle_into_gamedata(
                root, "proj_a", gd)
            self.assertEqual(report["errors"], [])
            self.assertEqual(report["ltx_override_count"], 1)
            self.assertEqual(report["ltx_override_files"],
                             ["configs/weapons/w_ak74.ltx"])
            self.assertIn("configs/weapons/w_ak74.ltx",
                          report["written_files"])
            self.assertEqual(
                (gd / "configs/weapons/w_ak74.ltx").read_bytes(),
                b"[wpn_ak74]\ncost = 42\n")

    def test_collision_override_wins_with_warning(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            export_bundle.save_ltx_override(
                root, "p", "misc/task/tm_x.ltx", b"[user]\n")
            gd = root / "gd"
            (gd / "configs/misc/task").mkdir(parents=True)
            (gd / "configs/misc/task/tm_x.ltx").write_bytes(b"[gen]\n")
            report = export_bundle.bundle_into_gamedata(root, "p", gd)
            self.assertEqual(
                (gd / "configs/misc/task/tm_x.ltx").read_bytes(),
                b"[user]\n")
            codes = [w["code"] for w in report["warnings"]]
            self.assertIn("LTX_OVERRIDE_OVERWRITES_GENERATED", codes)
            # Idempotent re-bundle: same content, no warning.
            report2 = export_bundle.bundle_into_gamedata(root, "p", gd)
            self.assertNotIn(
                "LTX_OVERRIDE_OVERWRITES_GENERATED",
                [w["code"] for w in report2["warnings"]])

    def test_rejects_traversal_non_ltx_and_oversize(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            with self.assertRaises(Exception):
                export_bundle.save_ltx_override(
                    root, "p", "../evil.ltx", b"x")
            with self.assertRaises(ValueError):
                export_bundle.save_ltx_override(
                    root, "p", "weapons/w_ak74.txt", b"x")
            with self.assertRaises(ValueError):
                export_bundle.save_ltx_override(
                    root, "p", "a.ltx",
                    b"x" * (export_bundle.LTX_OVERRIDE_MAX_FILE_BYTES + 1))
            self.assertIsNone(export_bundle.load_ltx_override(
                root, "p", "../evil.ltx"))

    def test_collect_caps_are_errors_not_truncation(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            base = export_bundle.ltx_override_dir(root, "p")
            base.mkdir(parents=True)
            for i in range(export_bundle.LTX_OVERRIDE_MAX_FILES + 1):
                (base / f"f{i}.ltx").write_bytes(b"[x]\n")
            collected = export_bundle.collect_ltx_overrides(root, "p")
            self.assertIn("LTX_OVERRIDE_TOO_MANY",
                          [e["code"] for e in collected["errors"]])
            gd = root / "gd"
            gd.mkdir()
            report = export_bundle.bundle_into_gamedata(root, "p", gd)
            self.assertTrue(report["errors"])
            self.assertEqual(report["ltx_override_count"], 0)

    def test_server_and_frontend_wiring(self):
        ltx_routes = (
            ROOT / "backend/routes/ltx_override_routes.py").read_text(
            encoding="utf-8")
        self.assertIn("save_ltx_override", ltx_routes)
        self.assertIn('"/api/ltx_overrides"', ltx_routes)
        self.assertIn('"stored_in_project": True', ltx_routes)
        self.assertIn('"source": "project_override"', ltx_routes)
        index = read_shell_js()
        self.assertIn("exports as ${data.export_path}", index)
        self.assertIn("Project override (project", index)


class TestNativePackerBufferGuards(unittest.TestCase):
    """Paket U find: the full suite segfaulted in
    test_geom3_u32_index_fallbacks -- its fixture claimed 70,000
    vertices over 7-vertex buffers and the native packers trusted
    the count (out-of-bounds read, heap-layout luck before)."""

    def test_packers_refuse_unbacked_counts(self):
        import ctypes
        import cform_service
        small = (ctypes.c_float * 3)(0.0, 0.5, 1.0)
        self.assertIsNone(cform_service.pack_floats("u8", small, 70000, 255.0))
        self.assertIsNone(cform_service.pack_positions_blocks(small, 70000))
        idx = (ctypes.c_uint32 * 3)(0, 1, 2)
        self.assertIsNone(cform_service.pack_indices_local_u16(
            idx, 70000, [0], [3]))
        self.assertIsNone(cform_service.pack_indices_varint(
            idx, 70000, [70000], 3))

    def test_encoders_raise_on_unbacked_counts(self):
        import ctypes
        import cform_service
        import level_geometry
        f3 = (ctypes.c_float * 3)(0.0, 0.0, 0.0)
        f2 = (ctypes.c_float * 2)(0.0, 0.0)
        idx = (ctypes.c_uint32 * 3)(0, 1, 2)
        with self.assertRaises(ValueError):
            level_geometry.encode_geom_payload(
                [], f3, f3, f2, f2, idx, 70000, 3)
        u16 = (ctypes.c_uint16 * 1)(0)
        with self.assertRaises(ValueError):
            cform_service.encode_cform_payload(
                70000, 1, (0, 0, 0, 1, 1, 1), [1, 0, 0, 0, 0, 0],
                f3, f3, idx, u16, u16)


class TestSlimArchive(unittest.TestCase):
    def _repo(self, td):
        repo = pathlib.Path(td) / "repo"
        files = {
            "frontend/modules/index_app.js": "<html>ANOMALY</html>",
            "docs/PLAYTEST.md": "# Playtest\n",
            "docs/AUDIT.md": "# internal\n",
            "docs/RELEASE_CHECKLIST.md": "# internal\n",
            "tests/test_x.py": "import unittest\n",
            ".github/workflows/ci.yml": "name: ci\n",
            "cli/build_releases.py": "# builder\n",
            "cli/release_gate_check.py": "# gate\n",
            "cli/anomaly_db_tool.py": "# user tool\n",
            "tools/bench_payload_compression.py": "# bench\n",
            "tools/build_fast_cform.py": "# dll build\n",
            "tools/build_promzone_base.py": "# playtest step\n",
            "launch_anomaly_studio.sh": "#!/bin/sh\n",
            "launch_anomaly_studio.bat": "@echo off\n",
            "backend/fast_cform.dll": "MZ",
            "backend/libfast_cform.so": "ELF",
            "backend/native/libxr_unpack.so": "ELF",
            "tools/native_launcher_linux64.c": (
                ROOT / "tools/native_launcher_linux64.c").read_text(encoding="utf-8"),
        }
        for rel, text in files.items():
            fp = repo / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(text, encoding="utf-8")
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
        return repo

    @unittest.skipUnless(os.name == "posix",
                         "Linux archive needs a Linux gcc for the launcher")
    def test_linux_archive_is_slim(self):
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(td)
            out = pathlib.Path(td) / "out"
            path = build_releases.build_linux_archive(
                root=repo, releases_dir=out)
            with tarfile.open(path, "r:gz") as tf:
                names = tf.getnames()
            joined = "\n".join(names)
            for banned in ("tests/", ".github/", "docs/AUDIT.md",
                           "RELEASE_CHECKLIST", "cli/build_releases.py",
                           "release_gate_check", "bench_payload",
                           "build_fast_cform", ".bat", "fast_cform.dll"):
                self.assertNotIn(banned, joined)
            for kept in ("docs/PLAYTEST.md", "cli/anomaly_db_tool.py",
                         "tools/build_promzone_base.py",
                         "backend/libfast_cform.so",
                         "launch_anomaly_studio.sh"):
                self.assertIn(f"AnomalyStudio/{kept}", names)

    def test_windows_excludes_linux_bits(self):
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(td)
            stage = pathlib.Path(td) / "stage"
            build_releases.populate_common_tree(
                stage, root=repo, target="windows")
            self.assertFalse((stage / "launch_anomaly_studio.sh").exists())
            self.assertFalse((stage / "backend/libfast_cform.so").exists())
            self.assertTrue((stage / "backend/fast_cform.dll").is_file())
            self.assertFalse((stage / "tests").exists())

    def test_verify_rejects_dev_only_file(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "AnomalyStudio"
            (root / "config").mkdir(parents=True)
            (root / "config/studio_settings.json").write_text(json.dumps(
                {"anomaly_path": "", "mo2_path": "",
                 "first_run_completed": False}), encoding="utf-8")
            (root / "tests").mkdir()
            (root / "tests/test_x.py").write_text("x", encoding="utf-8")
            errors = []
            build_releases._check_extracted_tree("LINUX", root, [], errors)
            self.assertTrue(any("Dev-only" in e for e in errors), errors)

    def test_readme_honest_about_archive_contents(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("not in the slim release archive", readme)


if __name__ == "__main__":
    unittest.main()
