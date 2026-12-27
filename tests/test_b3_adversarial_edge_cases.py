#!/usr/bin/env python3
"""
B3 adversarial edge-case tests: malformed LTX, project-name and path abuse.

Genuine black-box checks against production helpers/routes, not source
grepping.  Every test writes only inside a temporary directory.  The
suite intentionally includes inputs that used to pass validation or
return HTTP 500 before the B3 hardening.
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT))

import export_bundle  # noqa: E402
import path_security  # noqa: E402
import project_service  # noqa: E402
import server  # noqa: E402
from routes import ltx_dltx  # noqa: E402
from b3_support import IsolatedProjectTestCase  # noqa: E402


def _write(path: pathlib.Path, text: str, encoding: str = "cp1251") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding=encoding)


def _empty_scan() -> dict:
    return {
        "sections": [],
        "section_to_files": {},
        "plain_sections_by_file": {},
        "known_base_stems": [],
        "base_rels_by_stem": {},
        "ltx_files_scanned": 0,
        "truncated": False,
    }


def _codes(conflicts: list[dict]) -> list[str]:
    return [c["code"] for c in conflicts]


class TestMalformedLtxSyntax(unittest.TestCase):
    """Duplicate/unclosed/empty headers and control chars must be reported."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)
        self.configs = self.root / "configs"
        ltx_dltx.invalidate_base_section_scan_cache()

    def _validate(self, content: str, rel: str = "misc/simulation.ltx",
                  base: dict[str, str] | None = None):
        ltx_dltx.invalidate_base_section_scan_cache()
        for name, text in (base or {}).items():
            _write(self.configs / name, text)
        scan = ltx_dltx.scan_base_config_sections(self.configs)
        sections = ltx_dltx.parse_ltx_sections(content)
        return ltx_dltx.validate_ltx_content(rel, sections, scan, text=content)

    def test_duplicate_plain_section_in_one_file_is_conflict(self):
        content = "[prom_9]\nx = 1\n[prom_9]\ny = 2\n"
        conflicts, warnings = self._validate(content)
        self.assertEqual(warnings, [])
        self.assertIn("DLTX_DUPLICATE_SECTION_IN_FILE", _codes(conflicts))
        dup = next(c for c in conflicts
                   if c["code"] == "DLTX_DUPLICATE_SECTION_IN_FILE")
        self.assertEqual(dup["section"], "prom_9")
        self.assertEqual(dup["line_no"], 3)

    def test_duplicate_override_and_mixed_sections_are_conflicts(self):
        for content in (
            "![prom_9]\nx = 1\n![prom_9]\ny = 2\n",
            "[prom_9]\nx = 1\n![prom_9]\ny = 2\n",
        ):
            with self.subTest(content=content):
                conflicts, _warnings = self._validate(content)
                self.assertIn("DLTX_DUPLICATE_SECTION_IN_FILE", _codes(conflicts))

    def test_unclosed_header_is_not_silently_dropped(self):
        content = "[prom_9]\nx = 1\n[grim_2\ny = 2\n"
        conflicts, _warnings = self._validate(content)
        malformed = [c for c in conflicts
                     if c["code"] == "DLTX_MALFORMED_SECTION_HEADER"]
        self.assertEqual(len(malformed), 1)
        self.assertEqual(malformed[0]["line_no"], 3)
        self.assertIn("no closing", malformed[0]["message"])

    def test_empty_section_name_is_conflict(self):
        for content in ("[]\nx = 1\n", "![ ]\nx = 1\n"):
            with self.subTest(content=content):
                conflicts, _warnings = self._validate(content)
                self.assertIn("DLTX_EMPTY_SECTION_NAME", _codes(conflicts))

    def test_nul_and_control_chars_are_conflicts(self):
        content = "[prom_9]\nx = 1\x00evil\n"
        conflicts, _warnings = self._validate(content)
        self.assertIn("DLTX_CONTROL_CHAR", _codes(conflicts))
        self.assertTrue(any(c["line_no"] == 2 for c in conflicts
                            if c["code"] == "DLTX_CONTROL_CHAR"))

    def test_leading_bom_does_not_become_part_of_section_name(self):
        content = "\ufeff[prom_9]\nx = 1\n"
        sections = ltx_dltx.parse_ltx_sections(content)
        self.assertEqual([s["section"] for s in sections], ["prom_9"])
        conflicts, warnings = self._validate(content)
        self.assertEqual(conflicts, [])
        self.assertEqual(warnings, [])

    def test_bom_before_malformed_first_line_header_is_rejected(self):
        # Regression: parse_ltx_sections strips the BOM but the raw-text
        # syntax pass used to see it, so "[grim_2" after a BOM was
        # silently dropped and validated clean.
        content = "\ufeff[grim_2\ny = 2\n"
        conflicts, _warnings = self._validate(content)
        malformed = [c for c in conflicts
                     if c["code"] == "DLTX_MALFORMED_SECTION_HEADER"]
        self.assertEqual(len(malformed), 1, msg=conflicts)
        self.assertEqual(malformed[0]["line_no"], 1)

    def test_valid_crlf_comments_new_section_and_override_are_clean(self):
        content = "; comment\r\n[prom_9] ; override target\r\nx = 1\r\n" \
                 "![grim_2] ; existing\r\ny = 2\r\n"
        conflicts, warnings = self._validate(
            content,
            base={"misc/simulation.ltx": "[grim_2]\nbase = 0\n"},
        )
        self.assertEqual(conflicts, [])
        self.assertEqual(warnings, [])
        conflicts, warnings = self._validate(
            "[brand_new]\nx = 1\n![prom_9]\ny = 2\n",
            base={"misc/simulation.ltx": "[prom_9]\nbase = 0\n"},
        )
        self.assertEqual(conflicts, [])
        self.assertEqual(warnings, [])

    def test_route_rejects_duplicate_and_unclosed_with_400_free_200_payload(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            unpacked = root / "unpacked"
            (unpacked / "configs").mkdir(parents=True)

            def dispatch(path, content):
                with mock.patch.object(server, "ROOT", root), \
                     mock.patch.object(server, "UNPACKED_DIR", unpacked):
                    status, _ctype, payload = server.dispatch_inprocess_request(
                        "POST", "/api/ltx/validate",
                        json.dumps({"path": path, "content": content}).encode("utf-8"))
                return status, json.loads(payload)

            status, data = dispatch(
                "mod_simulation_mymod.ltx",
                "[prom_9]\na = 1\n[prom_9]\nb = 2\n")
            self.assertEqual(status, 200)
            self.assertFalse(data["ok"])
            self.assertIn("DLTX_DUPLICATE_SECTION_IN_FILE",
                          [c["code"] for c in data["conflicts"]])

            status, data = dispatch(
                "mod_simulation_mymod.ltx",
                "[prom_9]\na = 1\n[grim_2\nb = 2\n")
            self.assertEqual(status, 200)
            self.assertFalse(data["ok"])
            self.assertIn("DLTX_MALFORMED_SECTION_HEADER",
                          [c["code"] for c in data["conflicts"]])

            status, data = dispatch("mod_simulation_mymod.ltx", "[]\na = 1\n")
            self.assertEqual(status, 200)
            self.assertFalse(data["ok"])
            self.assertIn("DLTX_EMPTY_SECTION_NAME",
                          [c["code"] for c in data["conflicts"]])

            status, data = dispatch("mod_simulation_mymod.ltx", "[prom_9]\na = 1\x00b\n")
            self.assertEqual(status, 200)
            self.assertFalse(data["ok"])
            self.assertIn("DLTX_CONTROL_CHAR",
                          [c["code"] for c in data["conflicts"]])

            status, data = dispatch(
                "mod_simulation_mymod.ltx", "\ufeff[grim_2\nb = 2\n")
            self.assertEqual(status, 200)
            self.assertFalse(data["ok"])
            self.assertIn("DLTX_MALFORMED_SECTION_HEADER",
                          [c["code"] for c in data["conflicts"]])


class TestProjectNameEdges(IsolatedProjectTestCase):
    def test_sanitize_project_id_reduces_special_characters(self):
        self.assertEqual(project_service.sanitize_project_id("My Mod!"), "My_Mod")
        self.assertEqual(project_service.sanitize_project_id("..."), "default")
        self.assertEqual(project_service.sanitize_project_id(""), "default")
        self.assertEqual(project_service.sanitize_project_id(None), "default")
        self.assertEqual(project_service.sanitize_project_id("a" * 100), "a" * 64)

    def test_explicit_ids_that_would_be_silently_rewritten_are_rejected(self):
        bad_ids = [
            "a b", "a/b", "a\\b", "..", ".", "_alpha_", "a\x00b",
            "x" * 65, "trailing.",
        ]
        for bad in bad_ids:
            with self.subTest(bad=bad):
                before = {p.name for p in (self.root / "projects").iterdir()} \
                    if (self.root / "projects").is_dir() else set()
                res = project_service.create_project(
                    {"project_id": bad, "switch_to": False})
                self.assertFalse(res["ok"], bad)
                self.assertEqual(res["code"], "INVALID_PROJECT_ID", bad)
                after = {p.name for p in (self.root / "projects").iterdir()} \
                    if (self.root / "projects").is_dir() else set()
                self.assertEqual(before, after, f"created a project for {bad!r}")

    def test_surrounding_whitespace_is_trimmed_for_explicit_ids(self):
        res = project_service.create_project(
            {"project_id": "  spaced  ", "switch_to": False})
        self.assertTrue(res["ok"], res)
        self.assertTrue((self.root / "projects/spaced/project.anomaly").is_file())

    def test_title_with_special_characters_only_affects_the_id_sanitization(self):
        title = "Stalker: Cordon #1 & Friends!"
        res = project_service.create_project({"title": title, "switch_to": False})
        self.assertTrue(res["ok"], res)
        expected_pid = project_service.sanitize_project_id(title)
        self.assertEqual(expected_pid, "Stalker__Cordon__1___Friends")
        manifest = json.loads(
            (self.root / "projects" / expected_pid / "project.anomaly")
            .read_text(encoding="utf-8"))
        self.assertEqual(manifest["project_id"], expected_pid)
        self.assertEqual(manifest["title"], title)
        self.assertEqual(manifest["archive_name"], f"zzz_{expected_pid.lower()}.db0")
        self.assertNotIn("/", expected_pid)
        self.assertNotIn(":", expected_pid)
        self.assertNotIn("#", expected_pid)

        switched = project_service.switch_project({"project_id": expected_pid})
        self.assertTrue(switched["ok"], switched)
        self.assertEqual(switched["active_project"], expected_pid)

    def test_unicode_title_keeps_readable_title_but_ascii_safe_id(self):
        title = "Modé 🚀 Проект"
        res = project_service.create_project({"title": title, "switch_to": False})
        self.assertTrue(res["ok"], res)
        pid = project_service.sanitize_project_id(title)
        self.assertTrue(pid.isascii(), pid)
        self.assertEqual(pid, project_service.sanitize_project_id(title))
        manifest = json.loads(
            (self.root / "projects" / pid / "project.anomaly")
            .read_text(encoding="utf-8"))
        self.assertEqual(manifest["title"], title)
        self.assertEqual(manifest["project_id"], pid)

    def test_sixty_four_char_id_is_accepted_sixty_five_is_rejected(self):
        ok = project_service.create_project(
            {"project_id": "a" * 64, "switch_to": False})
        self.assertTrue(ok["ok"], ok)
        self.assertTrue((self.root / "projects" / ("a" * 64) / "project.anomaly").is_file())
        bad = project_service.create_project(
            {"project_id": "a" * 65, "switch_to": False})
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["code"], "INVALID_PROJECT_ID")
        self.assertFalse((self.root / "projects" / ("a" * 65)).exists())

    def test_snapshot_label_cannot_escape_the_snapshots_directory(self):
        self.assertTrue(project_service.create_project(
            {"project_id": "snap", "switch_to": False})["ok"])
        self.assertTrue(project_service.switch_project(
            {"project_id": "snap"})["ok"])
        res = project_service.save_project_and_snapshot({
            "project_id": "snap",
            "create_snapshot": True,
            "snapshot_label": "../../evil;rm -rf",
        })
        self.assertTrue(res["ok"], res)
        name = res["snapshot_created"]
        self.assertNotIn("/", name)
        self.assertNotIn("\\", name)
        snap_path = (self.root / "projects/snap/snapshots" / name).resolve()
        self.assertTrue(snap_path.is_file())
        self.assertEqual(snap_path.parent,
                         (self.root / "projects/snap/snapshots").resolve())

        res2 = project_service.save_project_and_snapshot({
            "project_id": "snap",
            "create_snapshot": True,
            "snapshot_label": "../../",
        })
        self.assertTrue(res2["ok"], res2)
        self.assertTrue(res2["snapshot_created"].endswith("_snap.json"))

    def test_directory_with_content_but_no_manifest_is_not_adopted(self):
        orphan = self.root / "projects/orphan"
        orphan.mkdir(parents=True)
        (orphan / "keep.txt").write_text("precious", encoding="utf-8")
        res = project_service.create_project(
            {"project_id": "orphan", "switch_to": False})
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "PROJECT_EXISTS")
        self.assertEqual((orphan / "keep.txt").read_text(encoding="utf-8"),
                         "precious")
        self.assertFalse((orphan / "project.anomaly").exists())


class TestLtxPathValidation(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)

    def test_save_rejects_traversal_absolute_drive_and_nul_paths(self):
        bad_paths = [
            "../evil.ltx",
            "a/../../evil.ltx",
            "/etc/passwd.ltx",
            "C:evil.ltx",
            "..\\..\\evil.ltx",
            "a\x00b.ltx",
            "",
            "no_extension.txt",
        ]
        for bad in bad_paths:
            with self.subTest(bad=bad):
                with self.assertRaises((ValueError, PermissionError)):
                    export_bundle.save_ltx_override(
                        self.root, "proj", bad, b"[x]\n")
                # Nothing may escape the project override tree.
                self.assertFalse((self.root / "projects" / "proj"
                                  / "ltx_overrides" / "configs" / ".." / "evil.ltx").exists())

    def test_save_rejects_symlink_escape_outside_root(self):
        outside_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(outside_tmp.cleanup)
        outside = pathlib.Path(outside_tmp.name)
        (self.root / "projects").mkdir()
        try:
            (self.root / "projects" / "proj").symlink_to(
                outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks not available")
        with self.assertRaises((export_bundle.PathTraversalError, ValueError)):
            export_bundle.save_ltx_override(
                self.root, "proj", "escape.ltx", b"[x]\n")
        self.assertFalse((outside / "ltx_overrides" / "configs" / "escape.ltx").exists())

    def test_load_missing_override_returns_none_and_invalid_returns_none(self):
        self.assertIsNone(export_bundle.load_ltx_override(
            self.root, "proj", "missing.ltx"))
        self.assertIsNone(export_bundle.load_ltx_override(
            self.root, "proj", "../evil.ltx"))
        self.assertIsNone(export_bundle.load_ltx_override(
            self.root, "proj", "a\x00b.ltx"))

    def test_project_component_is_contained_after_sanitization(self):
        saved = export_bundle.save_ltx_override(
            self.root, "../../evil", "ok.ltx", b"[ok]\n")
        self.assertEqual(saved["export_path"], "gamedata/configs/ok.ltx")
        self.assertTrue((self.root / "projects/evil/ltx_overrides/configs/ok.ltx").is_file())
        self.assertFalse((self.root / "projects" / ".." / "evil").exists())

    def test_validate_route_returns_400_not_500_for_nul_path(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            unpacked = root / "unpacked"
            (unpacked / "configs").mkdir(parents=True)
            with mock.patch.object(server, "ROOT", root), \
                 mock.patch.object(server, "UNPACKED_DIR", unpacked):
                status, _ctype, payload = server.dispatch_inprocess_request(
                    "POST", "/api/ltx/validate",
                    json.dumps({"path": "a\x00b.ltx", "content": "[x]\n"}).encode("utf-8"))
            self.assertEqual(status, 400)
            data = json.loads(payload)
            self.assertFalse(data["ok"])
            self.assertEqual(data.get("code"), "INVALID_LTX_PATH")


class TestPathSecurityEdges(unittest.TestCase):
    def setUp(self):
        self._base_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._base_tmp.cleanup)
        self.base = pathlib.Path(self._base_tmp.name).resolve()

    def test_safe_join_rejects_nul_and_escaping_parts(self):
        for bad in (None, "..", "/abs", "C:\\win", "a\x00b",
                    "a/../../b", "\\\\server\\share\\x"):
            with self.subTest(bad=bad):
                with self.assertRaises(path_security.PathTraversalError):
                    path_security.safe_join(str(self.base), bad)

    def test_safe_join_tolerates_empty_dot_and_contained_dotdot(self):
        self.assertEqual(path_security.safe_join(str(self.base), ""), self.base)
        self.assertEqual(path_security.safe_join(str(self.base), "."), self.base)
        self.assertEqual(
            path_security.safe_join(str(self.base), "a", "..", "b"),
            self.base / "b",
        )

    def test_safe_join_allows_ordinary_nested_names_and_utf8(self):
        joined = path_security.safe_join(
            str(self.base), "dir", "spaced name", "ümlaut.ltx")
        self.assertEqual(joined, self.base / "dir" / "spaced name" / "ümlaut.ltx")

    def test_sanitize_component_removes_separators_and_control_chars(self):
        self.assertEqual(path_security.sanitize_component("../../etc/passwd"), "passwd")
        self.assertEqual(path_security.sanitize_component("a\x00b"), "a_b")
        self.assertEqual(path_security.sanitize_component("..."), "default")
        self.assertEqual(path_security.sanitize_component(""), "default")

    def test_sanitize_ltx_value_collapses_newlines_and_nul(self):
        self.assertEqual(
            path_security.sanitize_ltx_value("a\n[evil]\r\nb\x00c"),
            "a [evil] b c",
        )
        with self.assertRaises(ValueError):
            path_security.sanitize_ltx_key("bad [name]")
        with self.assertRaises(ValueError):
            path_security.sanitize_ltx_key("bad=value")
        with self.assertRaises(ValueError):
            path_security.sanitize_ltx_key("bad\nvalue")

    def test_validate_write_target_rejects_missing_root_home_and_system_dirs(self):
        for bad in (None, "", "   ", "/", "/etc", "/usr/bin", str(pathlib.Path.home())):
            with self.subTest(bad=bad):
                with self.assertRaises(path_security.WriteTargetError):
                    path_security.validate_write_target(bad, allowed_roots=[self._tmp_root()])

    def _tmp_root(self) -> str:
        if not hasattr(self, "_tmp"):
            self._tmp = tempfile.TemporaryDirectory()
            self.addCleanup(self._tmp.cleanup)
        return self._tmp.name

    def test_validate_write_target_allows_temp_dir_and_rejects_symlink_to_system(self):
        with tempfile.TemporaryDirectory() as td:
            target = pathlib.Path(td) / "out"
            target.mkdir()
            self.assertEqual(
                path_security.validate_write_target(target, allowed_roots=[td]),
                target.resolve())
            link = pathlib.Path(td) / "etc_link"
            try:
                link.symlink_to("/etc", target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks not available")
            with self.assertRaises(path_security.WriteTargetError):
                path_security.validate_write_target(link, allowed_roots=[td])

    def test_validate_gamedata_target_enforces_project_and_root(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            allowed = root / "projects" / "myproj" / "gamedata"
            allowed.mkdir(parents=True)
            self.assertEqual(
                path_security.validate_gamedata_target(
                    allowed, root=root, project="myproj"),
                allowed.resolve())
            for bad in (
                root / "projects" / "other" / "gamedata",
                root / "gamedata_evil",
                root / ".." / "gamedata",
                root / "projects" / "myproj" / "gamedata" / ".." / ".." / "x",
            ):
                with self.subTest(bad=str(bad)):
                    with self.assertRaises(path_security.WriteTargetError):
                        path_security.validate_gamedata_target(
                            bad, root=root, project="myproj")


if __name__ == "__main__":
    unittest.main()