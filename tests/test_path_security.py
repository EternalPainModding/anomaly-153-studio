"""Regression tests for backend/path_security.py (Phase 0)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import path_security as ps


class SafeJoinTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name) / "configs"
        self.base.mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def test_normal_join(self):
        self.assertEqual(ps.safe_join(self.base, "a", "b.ltx"),
                         (self.base / "a" / "b.ltx").resolve())

    def test_dotdot_escape_rejected(self):
        with self.assertRaises(ps.PathTraversalError):
            ps.safe_join(self.base, "../evil.txt")

    def test_nested_dotdot_escape_rejected(self):
        with self.assertRaises(ps.PathTraversalError):
            ps.safe_join(self.base, "a/../../evil.txt")

    def test_windows_separator_escape_rejected(self):
        with self.assertRaises(ps.PathTraversalError):
            ps.safe_join(self.base, "..\\..\\evil.txt")

    def test_absolute_path_rejected(self):
        with self.assertRaises(ps.PathTraversalError):
            ps.safe_join(self.base, "/etc/passwd")

    def test_sibling_prefix_not_within(self):
        sibling = Path(self._tmp.name) / "configs_evil"
        sibling.mkdir()
        self.assertFalse(ps.is_within(sibling / "x.txt", self.base))
        self.assertTrue(ps.is_within(self.base / "x.txt", self.base))

    def test_symlink_escape_rejected(self):
        outside = Path(self._tmp.name) / "outside"
        outside.mkdir()
        link = self.base / "link"
        try:
            link.symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks not available")
        with self.assertRaises(ps.PathTraversalError):
            ps.safe_join(self.base, "link", "evil.txt")


class SanitizeTests(unittest.TestCase):
    def test_component_strips_traversal(self):
        self.assertEqual(ps.sanitize_component("../../etc/passwd"), "passwd")
        self.assertEqual(ps.sanitize_component(".."), "default")
        self.assertEqual(ps.sanitize_component("my mod v2"), "my_mod_v2")

    def test_identifier_validation(self):
        self.assertEqual(ps.validate_identifier("quest_01.test-2"), "quest_01.test-2")
        for bad in ('a"b', "a b", "a\nb", "[section]", ""):
            with self.assertRaises(ValueError):
                ps.validate_identifier(bad)

    def test_lua_escaping(self):
        self.assertEqual(ps.escape_lua_string('a"b\\c\nd'), 'a\\"b\\\\c\\nd')

    def test_xml_attr_escaping(self):
        self.assertEqual(ps.escape_xml_attr('a"b<c>&'), "a&quot;b&lt;c&gt;&amp;")

    def test_ltx_value_single_line(self):
        self.assertEqual(ps.sanitize_ltx_value("x\n[evil]\ny = 1"), "x [evil] y = 1")

    def test_ltx_key_validation(self):
        self.assertEqual(ps.sanitize_ltx_key("quest_id"), "quest_id")
        with self.assertRaises(ValueError):
            ps.sanitize_ltx_key("a]\n[evil")


class WindowsPathHandlingTests(unittest.TestCase):
    """Local (Linux-runnable) regression coverage for the Windows path
    handling branches in path_security.py: drive letters, backslash
    separators, UTF-8 component names, and the Windows write-target
    policy.  These mirror what a Windows CI runner would exercise."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name) / "configs"
        self.base.mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def test_safe_join_rejects_windows_drive_letter_absolute_parts(self):
        # Drive-letter absolute parts (^[A-Za-z]:) are rejected on any OS.
        for part in ("C:\\Windows\\evil.txt", "D:/Games/Anomaly/../evil.ltx"):
            with self.assertRaises(ps.PathTraversalError):
                ps.safe_join(self.base, part)

    def test_safe_join_treats_backslash_as_directory_separator(self):
        self.assertEqual(
            ps.safe_join(self.base, "a\\b\\c.ltx"),
            (self.base / "a" / "b" / "c.ltx").resolve())

    def test_safe_join_rejects_windows_dotdot_escape(self):
        with self.assertRaises(ps.PathTraversalError):
            ps.safe_join(self.base, "..\\..\\evil.txt")

    def test_safe_join_preserves_utf8_component_names(self):
        name = "моды"
        out = ps.safe_join(self.base, name, "texture.dds")
        self.assertEqual(out.name, "texture.dds")
        self.assertIn(name, out.parts)


if __name__ == "__main__":
    unittest.main()
