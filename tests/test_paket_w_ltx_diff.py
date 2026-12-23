"""Paket W: LTX override diff view + storage visibility.

- Paket V left open: no diff view override vs. original.  Now a
  unified diff against the pre-edit snapshot (Paket V), with a
  Diff button/panel in the LTX tab.  Legacy overrides without a
  snapshot must say so honestly instead of diffing against the
  mount cache (which may already contain the edit).
- Trash/originals grow without rotation by design (nothing is
  auto-deleted); their sizes are now reported in the API/UI so
  the growth is visible instead of silent.
"""
import pathlib
import sys
import tempfile
import unittest
from frontend_shell_sources import read_shell_js

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
import export_bundle  # noqa: E402


class TestLtxOverrideDiff(unittest.TestCase):
    def test_diff_against_pre_edit_snapshot(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            export_bundle.save_ltx_override(
                root, "p", "weapons/w_ak74.ltx",
                b"[wpn_ak74]\ncost = 5000\nrpm = 600\n",
                original=b"[wpn_ak74]\ncost = 4000\nrpm = 600\n")
            diff = export_bundle.ltx_override_diff(
                root, "p", "weapons/w_ak74.ltx")
            self.assertTrue(diff["diff_available"])
            self.assertTrue(diff["has_original"])
            self.assertFalse(diff["identical"])
            self.assertEqual(diff["added_lines"], 1)
            self.assertEqual(diff["removed_lines"], 1)
            self.assertIn("-cost = 4000", diff["diff"])
            self.assertIn("+cost = 5000", diff["diff"])
            self.assertIn("pre-edit snapshot", diff["diff"])
            self.assertFalse(diff["diff_truncated"])

    def test_identical_override_is_honest_no_diff(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            export_bundle.save_ltx_override(
                root, "p", "a.ltx", b"[a]\nx = 1\n",
                original=b"[a]\nx = 1\n")
            diff = export_bundle.ltx_override_diff(root, "p", "a.ltx")
            self.assertTrue(diff["diff_available"])
            self.assertTrue(diff["identical"])
            self.assertEqual(diff["added_lines"], 0)
            self.assertEqual(diff["removed_lines"], 0)
            self.assertEqual(diff["diff"], "")

    def test_legacy_without_snapshot_never_fakes_a_diff(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            # No original= -> legacy override (pre-Paket-V save).
            export_bundle.save_ltx_override(
                root, "p", "a.ltx", b"[a]\nx = 2\n")
            diff = export_bundle.ltx_override_diff(root, "p", "a.ltx")
            self.assertFalse(diff["diff_available"])
            self.assertFalse(diff["has_original"])
            self.assertEqual(diff["diff"], "")
            self.assertIsNone(diff["added_lines"])
            self.assertIn("No pre-edit snapshot", diff["reason"])
            self.assertIn("mount cache", diff["reason"])

    def test_missing_override_and_bad_path_are_honest(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            with self.assertRaises(
                    export_bundle.LtxOverrideNotFound):
                export_bundle.ltx_override_diff(root, "p", "x.ltx")
            with self.assertRaises(Exception):
                export_bundle.ltx_override_diff(
                    root, "p", "../evil.ltx")
            with self.assertRaises(ValueError):
                export_bundle.ltx_override_diff(root, "p", "x.txt")

    def test_binary_and_huge_inputs_refused_with_reason(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            export_bundle.save_ltx_override(
                root, "p", "bin.ltx", b"[a]\x00x\n",
                original=b"[a]\nx = 1\n")
            diff = export_bundle.ltx_override_diff(
                root, "p", "bin.ltx")
            self.assertFalse(diff["diff_available"])
            self.assertIn("NUL", diff["reason"])

            big = b"\n".join(
                b"line%d" % i
                for i in range(
                    export_bundle.LTX_DIFF_MAX_INPUT_LINES + 1))
            export_bundle.save_ltx_override(
                root, "p", "big.ltx", big + b"\nchanged\n",
                original=big + b"\n")
            diff = export_bundle.ltx_override_diff(
                root, "p", "big.ltx")
            self.assertFalse(diff["diff_available"])
            self.assertIn("lines", diff["reason"])
            self.assertFalse(diff["identical"])

    def test_display_truncation_keeps_exact_counts(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            n = export_bundle.LTX_DIFF_MAX_LINES + 500
            original = b"\n".join(b"old%d" % i for i in range(n))
            override = b"\n".join(b"new%d" % i for i in range(n))
            export_bundle.save_ltx_override(
                root, "p", "many.ltx", override, original=original)
            diff = export_bundle.ltx_override_diff(
                root, "p", "many.ltx")
            self.assertTrue(diff["diff_available"])
            self.assertTrue(diff["diff_truncated"])
            self.assertEqual(diff["added_lines"], n)
            self.assertEqual(diff["removed_lines"], n)
            self.assertLessEqual(
                len(diff["diff"].splitlines()),
                export_bundle.LTX_DIFF_MAX_LINES)
            self.assertIn("truncated", diff["reason"])

    def test_project_isolation(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            export_bundle.save_ltx_override(
                root, "a", "x.ltx", b"[2]\n", original=b"[1]\n")
            with self.assertRaises(
                    export_bundle.LtxOverrideNotFound):
                export_bundle.ltx_override_diff(root, "b", "x.ltx")


class TestLtxOverrideStorage(unittest.TestCase):
    def test_trash_and_originals_sizes_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            storage = export_bundle.ltx_override_storage(root, "p")
            self.assertEqual(storage["trash"]["files"], 0)
            self.assertEqual(storage["originals"]["files"], 0)

            export_bundle.save_ltx_override(
                root, "p", "a.ltx", b"[edit]\n",
                original=b"[orig]\n")
            export_bundle.delete_ltx_override(root, "p", "a.ltx")
            storage = export_bundle.ltx_override_storage(root, "p")
            self.assertEqual(storage["originals"]["files"], 1)
            self.assertEqual(
                storage["originals"]["bytes"], len(b"[orig]\n"))
            self.assertGreaterEqual(storage["trash"]["files"], 1)
            self.assertGreaterEqual(
                storage["trash"]["bytes"], len(b"[edit]\n"))
            self.assertFalse(storage["trash"]["truncated"])

    def test_storage_scan_does_not_follow_symlinks(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            outside = root / "outside.ltx"
            outside.write_bytes(b"[outside]\n")
            trash = export_bundle.ltx_trash_dir(root, "p")
            trash.mkdir(parents=True)
            try:
                (trash / "link.ltx").symlink_to(outside)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unavailable")
            storage = export_bundle.ltx_override_storage(root, "p")
            self.assertEqual(storage["trash"]["files"], 0)
            self.assertEqual(storage["trash"]["bytes"], 0)


class TestServerFrontendWiring(unittest.TestCase):
    def test_diff_endpoint_and_panel_wired(self):
        ltx_routes = (
            ROOT / "backend/routes/ltx_override_routes.py").read_text(
            encoding="utf-8")
        self.assertIn('"/api/ltx_overrides/diff"', ltx_routes)
        self.assertIn("ltx_override_diff", ltx_routes)
        self.assertIn("ltx_override_storage", ltx_routes)
        index = read_shell_js()
        for marker in ("ltxDiffPanel", "showLtxDiff", "hideLtxDiff",
                       "/api/ltx_overrides/diff",
                       "Diff unavailable",
                       "identical to the pre-edit original",
                       "ltxOverrideStorage",
                       "auto-deleted; no rotation yet"):
            self.assertIn(marker, index)


if __name__ == "__main__":
    unittest.main()
