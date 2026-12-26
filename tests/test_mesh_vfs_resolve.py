#!/usr/bin/env python3
"""Adversarial tests for backend/mesh_vfs_resolve.py.

The helper turns untrusted LTX/XML/visual strings into a path relative to
``meshes/``.  It is used by spawn validation, quest-item cloning and the
X-Ray typechecker, so a non-canonical return value (or a traversal that
slips through to the VFS) can leak into project data or exports.

These tests intentionally include inputs that used to return a
non-canonical name, append a bogus extension to a directory component, or
forward ``..`` segments to the VFS.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import mesh_vfs_resolve as mrv  # noqa: E402


class FakeVFS:
    def __init__(self, entries=(), fail=()):
        self.entries = set(entries)
        self.fail = set(fail)
        self.calls = []

    def exists(self, path):
        self.calls.append(path)
        if path in self.fail:
            raise OSError("simulated VFS failure")
        return path in self.entries


class MeshVfsResolveTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.meshes = self.root / "meshes"
        (self.meshes / "models").mkdir(parents=True)
        (self.meshes / "models" / "foo.ogf").write_bytes(b"foo")
        (self.meshes / "bar.ogf").write_bytes(b"bar")
        (self.meshes / "models" / "sub").mkdir()
        (self.meshes / "models" / "sub" / "nested.ogf").write_bytes(b"nested")

        self.project = self.root / "project" / "gamedata"
        (self.project / "meshes" / "models").mkdir(parents=True)
        (self.project / "meshes" / "models" / "foo.ogf").write_bytes(b"project-foo")
        # A directory that only looks like a mesh file; existence checks
        # must fall through to the next source instead of accepting it.
        (self.project / "meshes" / "models" / "dir.ogf").mkdir()

    def check(self, raw, *, project=None, vfs=None):
        return mrv.mesh_exists_anywhere(
            raw,
            project_gamedata_dir=project,
            unpacked_meshes_dir=self.meshes,
            vfs=vfs,
        )

    # -- normalization -------------------------------------------------

    def test_appends_ogf_and_preserves_case(self):
        self.assertEqual(mrv.normalize_mesh_rel_path("models/foo"), "models/foo.ogf")
        self.assertEqual(mrv.normalize_mesh_rel_path("models/foo.OGF"), "models/foo.OGF")

    def test_canonicalizes_dot_segments_and_duplicate_slashes(self):
        self.assertEqual(mrv.normalize_mesh_rel_path("./models/foo.ogf"), "models/foo.ogf")
        self.assertEqual(mrv.normalize_mesh_rel_path("models//foo.ogf"), "models/foo.ogf")
        self.assertEqual(mrv.normalize_mesh_rel_path("models/./foo.ogf"), "models/foo.ogf")

    def test_rejects_parent_segments_including_redundant_ones(self):
        # ".." is rejected even when it stays inside meshes/: collapsing it
        # lexically can change meaning through symlinks, and mesh paths
        # should not traverse at all.
        for raw in (
            "models/sub/../foo.ogf",
            "models/./sub/../../bar.ogf",
            "../bar.ogf",
            "models/../../bar.ogf",
            "models/sub/../../../bar.ogf",
            "models/..",
            "models/../..",
        ):
            with self.subTest(raw=raw):
                self.assertEqual(mrv.normalize_mesh_rel_path(raw), "")
                self.assertEqual(self.check(raw), ("", False))

    def test_rejects_nul_and_non_strings(self):
        for raw in ("models/foo\x00.ogf", "\x00", None, 123, b"models/foo.ogf"):
            with self.subTest(raw=raw):
                self.assertEqual(mrv.normalize_mesh_rel_path(raw), "")
                self.assertEqual(self.check(raw), ("", False))

    def test_rejects_windows_drive_prefix(self):
        self.assertEqual(mrv.normalize_mesh_rel_path("C:/models/foo.ogf"), "")
        self.assertEqual(mrv.normalize_mesh_rel_path("c:models/foo.ogf"), "")
        self.assertEqual(self.check("C:/models/foo.ogf"), ("", False))
        # A drive prefix hidden behind a tolerated leading slash is still
        # an absolute Windows path.
        self.assertEqual(self.check("/C:/models/foo.ogf"), ("", False))
        # UNC paths (forward or back slashes) are not meshes-relative.
        self.assertEqual(self.check("//models/foo.ogf"), ("", False))
        self.assertEqual(self.check("\\\\server\\share\\foo.ogf"), ("", False))

    def test_strips_padding_outside_quotes(self):
        # Regression: a quoted path padded with spaces used to yield
        # " foo.ogf .ogf" and silently fail to resolve.
        for raw in (
            '" models/foo.ogf "',
            "' models/foo.ogf '",
            '"\'models/foo.ogf\'"',
            '  "models/foo.ogf"  ',
            "\t' models/foo.ogf '\n",
        ):
            with self.subTest(raw=raw):
                self.assertEqual(mrv.normalize_mesh_rel_path(raw), "models/foo.ogf")
                self.assertEqual(self.check(raw), ("models/foo.ogf", True))

    def test_trailing_separator_is_not_a_directory_component(self):
        self.assertEqual(mrv.normalize_mesh_rel_path("models/foo.ogf/"), "models/foo.ogf")
        self.assertEqual(self.check("models/foo.ogf/"), ("models/foo.ogf", True))
        # A directory-looking visual must not become "models/.ogf".
        self.assertEqual(mrv.normalize_mesh_rel_path("models/"), "models.ogf")
        self.assertEqual(self.check("models/"), ("models.ogf", False))

    def test_empty_inputs(self):
        for raw in ("", "   ", '""', "''", '"" ""'):
            with self.subTest(raw=raw):
                self.assertEqual(mrv.normalize_mesh_rel_path(raw), "")
                self.assertEqual(self.check(raw), ("", False))

    # -- lookup and precedence ----------------------------------------

    def test_resolves_inside_unpacked_meshes(self):
        self.assertEqual(self.check("models/foo.ogf"), ("models/foo.ogf", True))
        self.assertEqual(self.check("./models//foo.ogf"), ("models/foo.ogf", True))
        self.assertEqual(self.check("models/sub/nested"), ("models/sub/nested.ogf", True))
        # A single leading slash is tolerated for compatibility with older
        # LTX values and treated as relative to meshes/.
        self.assertEqual(self.check("/models/foo.ogf"), ("models/foo.ogf", True))
        # UNC paths are not meshes-relative and must be rejected.
        self.assertEqual(self.check("//models/foo.ogf"), ("", False))

    def test_project_gamedata_wins_and_skips_vfs(self):
        vfs = FakeVFS({"meshes/models/foo.ogf"})
        norm, exists = self.check("models/foo.ogf", project=self.project, vfs=vfs)
        self.assertEqual((norm, exists), ("models/foo.ogf", True))
        self.assertEqual(vfs.calls, [])

    def test_falls_through_when_project_candidate_is_a_directory(self):
        vfs = FakeVFS()
        # dir.ogf is a directory in the project; the unpacked copy does not
        # exist, but the VFS does, so the lookup must continue past it.
        vfs.entries.add("meshes/models/dir.ogf")
        norm, exists = self.check("models/dir.ogf", project=self.project, vfs=vfs)
        self.assertEqual((norm, exists), ("models/dir.ogf", True))
        self.assertEqual(vfs.calls, ["meshes/models/dir.ogf"])

    def test_project_symlink_escape_is_not_treated_as_existing(self):
        outside = self.root / "outside.ogf"
        outside.write_bytes(b"outside")
        link = self.project / "meshes" / "escaped.ogf"
        try:
            link.symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        # The link resolves outside project gamedata; safe_join must block
        # it and the function must not report the outside file as found.
        self.assertEqual(self.check("escaped.ogf", project=self.project), ("escaped.ogf", False))

    def test_vfs_fallback_and_canonical_return(self):
        vfs = FakeVFS({"meshes/models/vfs-only.ogf"})
        # models/vfs-only.ogf deliberately does not exist on disk, so the
        # lookup must fall through to the VFS and return the canonical name.
        self.assertEqual(self.check("models//vfs-only.ogf", vfs=vfs),
                         ("models/vfs-only.ogf", True))
        self.assertEqual(vfs.calls, ["meshes/models/vfs-only.ogf"])

    def test_vfs_failure_does_not_mask_unpacked_hit(self):
        vfs = FakeVFS(fail={"meshes/models/foo.ogf"})
        self.assertEqual(self.check("models/foo.ogf", vfs=vfs), ("models/foo.ogf", True))

    def test_vfs_failure_returns_false_without_calling_disk_twice(self):
        vfs = FakeVFS(fail={"meshes/models/missing.ogf"})
        self.assertEqual(self.check("models/missing.ogf", vfs=vfs), ("models/missing.ogf", False))
        self.assertEqual(vfs.calls, ["meshes/models/missing.ogf"])

    def test_traversal_never_reaches_vfs(self):
        # Even if a malicious VFS index contained the traversal string,
        # a path that escapes meshes/ must not be accepted from any source.
        vfs = FakeVFS({"meshes/../secret.ogf", "meshes/models/../../secret.ogf"})
        self.assertEqual(self.check("../secret.ogf", vfs=vfs), ("", False))
        self.assertEqual(self.check("models/../../secret.ogf", vfs=vfs), ("", False))
        self.assertEqual(vfs.calls, [])

    def test_quote_layers_are_removed_but_name_content_is_kept(self):
        # A legitimate space inside a path component must survive.
        (self.meshes / "models" / "my model.ogf").write_bytes(b"spaced")
        self.assertEqual(self.check('"models/my model.ogf"'), ("models/my model.ogf", True))
        self.assertEqual(self.check("models/my model.ogf"), ("models/my model.ogf", True))

    def test_catalog_helper_uses_the_shared_normalizer(self):
        # The duplicate helper in spawn_catalog_service is a thin wrapper so
        # both sides cannot drift on canonicalization/traversal rules.
        import spawn_catalog_service

        self.assertEqual(
            spawn_catalog_service.normalize_mesh_rel_path('" models/foo.ogf "'),
            "models/foo.ogf",
        )
        self.assertEqual(spawn_catalog_service.normalize_mesh_rel_path("../foo.ogf"), "")
        self.assertEqual(spawn_catalog_service.normalize_mesh_rel_path(None), "")
        self.assertEqual(
            spawn_catalog_service.normalize_mesh_rel_path("models//foo.ogf"),
            "models/foo.ogf",
        )


if __name__ == "__main__":
    unittest.main()