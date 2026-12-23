"""Paket V: LTX override list/delete UI + further hardening.

- Overrides (Paket U) could be listed via API but not managed in
  the UI; removing one meant deleting files in the project folder
  by hand.  Now: list in the LTX tab, soft-delete into the project
  trash with an Undo token (nothing unlinked), honest confirmation,
  and the mount cache restored from the pre-edit snapshot taken on
  the first save.  Legacy overrides without a snapshot say so.
- atomic_io .bak collision: file.json/file.txt shared file.bak and
  clobbered each other's backup (audit Kleinigkeit).
"""
import pathlib
import sys
import tempfile
import unittest
from frontend_shell_sources import read_shell_js

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
import atomic_io  # noqa: E402
import export_bundle  # noqa: E402


class TestLtxOverrideDeleteUndo(unittest.TestCase):
    def test_delete_is_soft_and_undo_restores(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            export_bundle.save_ltx_override(
                root, "p", "weapons/w_ak74.ltx", b"[edit]\n",
                original=b"[orig]\n")
            # Second save must not replace the pre-edit snapshot.
            export_bundle.save_ltx_override(
                root, "p", "weapons/w_ak74.ltx", b"[edit2]\n",
                original=b"[edit]\n")
            self.assertEqual(
                export_bundle.load_ltx_original(
                    root, "p", "weapons/w_ak74.ltx"), b"[orig]\n")
            collected = export_bundle.collect_ltx_overrides(root, "p")
            self.assertTrue(collected["files"][0]["has_original"])

            deleted = export_bundle.delete_ltx_override(
                root, "p", "weapons/w_ak74.ltx")
            self.assertTrue(deleted["has_original"])
            self.assertIsNone(export_bundle.load_ltx_override(
                root, "p", "weapons/w_ak74.ltx"))
            self.assertEqual(
                export_bundle.collect_ltx_overrides(root, "p")["files"],
                [])
            # Soft-delete: the bytes still exist in the project trash.
            trash = (export_bundle.ltx_trash_dir(root, "p")
                     / deleted["trash_token"] / "configs"
                     / "weapons/w_ak74.ltx")
            self.assertEqual(trash.read_bytes(), b"[edit2]\n")

            restored = export_bundle.restore_ltx_override(
                root, "p", "weapons/w_ak74.ltx", deleted["trash_token"])
            self.assertEqual(restored["bytes"], len(b"[edit2]\n"))
            self.assertEqual(
                export_bundle.load_ltx_override(
                    root, "p", "weapons/w_ak74.ltx"), b"[edit2]\n")

    def test_delete_missing_and_bad_token_are_honest(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            with self.assertRaises(
                    export_bundle.LtxOverrideNotFound):
                export_bundle.delete_ltx_override(root, "p", "x.ltx")
            with self.assertRaises(ValueError):
                export_bundle.restore_ltx_override(
                    root, "p", "x.ltx", "../../etc")
            with self.assertRaises(
                    export_bundle.LtxOverrideNotFound):
                export_bundle.restore_ltx_override(
                    root, "p", "x.ltx", "20261220-070000-deadbeef")
            with self.assertRaises(Exception):
                export_bundle.delete_ltx_override(
                    root, "p", "../evil.ltx")

    def test_undo_refuses_to_clobber_newer_override(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            export_bundle.save_ltx_override(root, "p", "a.ltx", b"[1]\n")
            deleted = export_bundle.delete_ltx_override(root, "p", "a.ltx")
            self.assertFalse(deleted["has_original"])  # legacy, honest
            export_bundle.save_ltx_override(root, "p", "a.ltx", b"[2]\n")
            with self.assertRaises(
                    export_bundle.LtxOverrideConflict):
                export_bundle.restore_ltx_override(
                    root, "p", "a.ltx", deleted["trash_token"])
            self.assertEqual(
                export_bundle.load_ltx_override(root, "p", "a.ltx"),
                b"[2]\n")

    def test_project_isolation_and_symlink_refusal(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            export_bundle.save_ltx_override(root, "a", "x.ltx", b"[a]\n")
            with self.assertRaises(
                    export_bundle.LtxOverrideNotFound):
                export_bundle.delete_ltx_override(root, "b", "x.ltx")
            base = export_bundle.ltx_override_dir(root, "a")
            link = base / "link.ltx"
            try:
                link.symlink_to(base / "x.ltx")
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unavailable")
            with self.assertRaises(
                    export_bundle.LtxOverrideNotFound):
                export_bundle.delete_ltx_override(root, "a", "link.ltx")
            self.assertTrue(link.is_symlink())

    def test_server_and_frontend_wiring(self):
        ltx_routes = (
            ROOT / "backend/routes/ltx_override_routes.py").read_text(
            encoding="utf-8")
        self.assertIn('"/api/ltx_overrides/delete"', ltx_routes)
        self.assertIn('"/api/ltx_overrides/restore"', ltx_routes)
        self.assertIn("cache_restored", ltx_routes)
        self.assertIn("original=original", ltx_routes)
        index = read_shell_js()
        for marker in ("ltxOverrideList", "refreshLtxOverrides",
                       "deleteLtxOverride", "undoDeleteLtxOverride",
                       "moved to the project trash",
                       "no pre-edit snapshot (legacy)"):
            self.assertIn(marker, index)


class TestAtomicBackupCollision(unittest.TestCase):
    def test_same_stem_different_suffix_keeps_both_backups(self):
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            (d / "state.json").write_text("json-v1", encoding="utf-8")
            (d / "state.txt").write_text("txt-v1", encoding="utf-8")
            atomic_io.atomic_write_text(
                d / "state.json", "json-v2", backup=True)
            atomic_io.atomic_write_text(
                d / "state.txt", "txt-v2", backup=True)
            self.assertEqual(
                atomic_io.backup_path_for(d / "state.json").read_text(encoding="utf-8"),
                "json-v1")
            self.assertEqual(
                atomic_io.backup_path_for(d / "state.txt").read_text(encoding="utf-8"),
                "txt-v1")
            self.assertNotEqual(
                atomic_io.backup_path_for(d / "state.json"),
                atomic_io.backup_path_for(d / "state.txt"))

    def test_db_archive_backup_not_matched_by_game_glob(self):
        # mod.db0.bak would match the game's *.db* glob; the backup
        # of an archive must keep replacing the archive suffix.
        bak = atomic_io.backup_path_for(pathlib.Path("mod.db0"))
        self.assertEqual(bak.name, "mod.bak")
        bak2 = atomic_io.backup_path_for(pathlib.Path("x.db12"))
        self.assertEqual(bak2.name, "x.bak")


if __name__ == "__main__":
    unittest.main()
