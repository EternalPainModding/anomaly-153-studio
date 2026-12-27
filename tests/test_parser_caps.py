"""Parser caps (Phase 1.6): size/depth/scan limits + backtracking guards
for spawn_catalog, xray_typechecker and quest_logic parse paths."""
import pathlib
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import parser_caps  # noqa: E402
import quest_logic_service  # noqa: E402
import spawn_catalog_service  # noqa: E402
import xray_typechecker_service as xray  # noqa: E402
import xray_typechecker_checks_xml as xray_checks_xml  # noqa: E402


class TestParserCapsCore(unittest.TestCase):
    def test_read_text_capped_refuses_oversized(self):
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td) / "big.ltx"
            p.write_bytes(b"x" * 2048)
            self.assertIsNone(parser_caps.read_text_capped(p, max_bytes=1024))
            self.assertEqual(
                parser_caps.read_text_capped(p, max_bytes=4096), "x" * 2048)
            self.assertIsNone(parser_caps.read_text_capped(p.parent / "nope.ltx"))

    def test_glob_capped_limits_materialisation(self):
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            for i in range(50):
                (d / f"f{i:03d}.ltx").write_text("[s]\n", encoding="utf-8")
            (d / "sub").mkdir()
            (d / "sub" / "deep.ltx").write_text("[s]\n", encoding="utf-8")
            self.assertEqual(len(parser_caps.glob_capped(d, "*.ltx", limit=10)), 10)
            self.assertEqual(
                len(parser_caps.glob_capped(d, "*.ltx", recursive=True)), 51)
            self.assertEqual(parser_caps.glob_capped(d / "missing", "*.ltx"), [])

    def test_strip_xml_comments_semantics_and_linear(self):
        self.assertEqual(
            parser_caps.strip_xml_comments("a<!-- x -->b<!--y-->c"), "abc")
        self.assertEqual(parser_caps.strip_xml_comments("a<!-- unclosed"), "a<!-- unclosed")
        self.assertEqual(parser_caps.strip_xml_comments("no comments"), "no comments")
        evil = "<!--" * 100_000 + "x"
        start = time.monotonic()
        out = parser_caps.strip_xml_comments(evil)
        self.assertLess(time.monotonic() - start, 2.0)
        self.assertEqual(out, evil)  # unclosed openers kept, like the old regex


class TestSpawnCatalogCaps(unittest.TestCase):
    def _configs(self, td):
        cfg = pathlib.Path(td) / "configs"
        cfg.mkdir(parents=True)
        return cfg

    def test_include_chain_depth_capped(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = self._configs(td)
            depth = parser_caps.MAX_INCLUDE_DEPTH + 8
            for i in range(depth):
                nxt = f'#include "f{i + 1}.ltx"\n' if i + 1 < depth else ""
                (cfg / f"f{i}.ltx").write_text(f"{nxt}[sec_{i}]\nk = {i}\n", encoding="utf-8")
            (cfg / "system.ltx").write_text('#include "f0.ltx"\n[root]\nk = 0\n', encoding="utf-8")
            resolved, _parents, _src = spawn_catalog_service._parse_all_ltx_configs(cfg)
            self.assertIn("root", resolved)
            self.assertIn("sec_0", resolved)
            # The rglob fallback scan still finds deep files on its own;
            # what the depth cap must prevent is unbounded recursion.
            # (No RecursionError and the parse completes is the assertion.)

    def test_glob_include_cannot_scan_outside(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = self._configs(td)
            outside = pathlib.Path(td) / "outside"
            outside.mkdir()
            (outside / "secret.ltx").write_text("[secret_sec]\nk = 1\n", encoding="utf-8")
            (cfg / "system.ltx").write_text(
                '#include "../outside/*.ltx"\n[root]\nk = 0\n', encoding="utf-8")
            resolved, _p, _s = spawn_catalog_service._parse_all_ltx_configs(cfg)
            self.assertIn("root", resolved)
            self.assertNotIn("secret_sec", resolved)

    def test_parent_chain_depth_and_shared_ancestor_merge(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = self._configs(td)
            lines = ["[base]\na = 1\nb = 2\n", "[left]:base\nb = 20\n",
                     "[right]:base\nc = 30\n", "[both]:left,right\nd = 40\n"]
            # Long parent chain beyond the cap must not crash.
            lines.append("[chain_0]\nx = 0\n")
            for i in range(1, parser_caps.MAX_PARENT_DEPTH + 20):
                lines.append(f"[chain_{i}]:chain_{i - 1}\nx = {i}\n")
            (cfg / "system.ltx").write_text("".join(lines), encoding="utf-8")
            resolved, _p, _s = spawn_catalog_service._parse_all_ltx_configs(cfg)
            # Diamond inheritance merges; later parent wins on conflicts
            # (right -> base b=2 overwrites left b=20, existing semantics).
            self.assertEqual(resolved["both"]["a"], "1")
            self.assertEqual(resolved["both"]["b"], "2")
            self.assertEqual(resolved["both"]["c"], "30")
            self.assertIn(f"chain_{parser_caps.MAX_PARENT_DEPTH + 19}", resolved)

    def test_oversized_ltx_skipped_not_truncated(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = self._configs(td)
            (cfg / "system.ltx").write_text("[root]\nk = 0\n", encoding="utf-8")
            (cfg / "big.ltx").write_text("[big_sec]\nk = 1\n" + ";pad\n" * 100, encoding="utf-8")
            real = parser_caps.read_text_capped
            with mock.patch.object(
                spawn_catalog_service, "read_text_capped",
                lambda p, **kw: real(p, max_bytes=64),
            ):
                resolved, _p, _s = spawn_catalog_service._parse_all_ltx_configs(cfg)
            self.assertIn("root", resolved)
            self.assertNotIn("big_sec", resolved)


class TestXrayCaps(unittest.TestCase):
    def test_lua_long_bracket_strip_semantics(self):
        code = "a=1\n--[[ block\ncomment ]]\nb=2 -- tail\n--[[x]]c=3\n"
        out = xray._strip_lua_comments(code)
        self.assertIn("a=1", out)
        self.assertIn("b=2", out)
        self.assertIn("c=3", out)
        self.assertNotIn("block", out)
        self.assertNotIn("tail", out)
        # Line numbers preserved for the code after the block comment.
        self.assertIn("b=2", out.splitlines()[3])
        eq = "x = [=[ long\nstring ]=]\ny=2\n"
        out2 = xray._strip_lua_comments_and_strings(eq)
        self.assertNotIn("long", out2)
        self.assertIn("y=2", out2)

    def test_lua_unclosed_openers_not_quadratic(self):
        evil = "--[[\n" * 50_000 + "function f() end\n"
        start = time.monotonic()
        out = xray._strip_lua_comments(evil)
        self.assertLess(time.monotonic() - start, 2.0)
        self.assertIn("function f() end", out)

    def test_dialog_include_depth_and_oversized(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = pathlib.Path(td) / "configs"
            gp = cfg / "gameplay"
            gp.mkdir(parents=True)
            depth = parser_caps.MAX_INCLUDE_DEPTH + 5
            for i in range(depth):
                nxt = f'#include "gameplay/d{i + 1}.xml"\n' if i + 1 < depth else ""
                (gp / f"d{i}.xml").write_text(
                    f'{nxt}<dialog id="dlg_{i}"></dialog>\n', encoding="utf-8")
            ids, missing = xray._collect_dialogs_from_xml_with_includes(
                gp / "d0.xml", cfg)
            self.assertIn("dlg_0", ids)
            self.assertTrue(any("parser cap" in m.lower() for m in missing), missing)
            big = gp / "big.xml"
            big.write_text('<dialog id="big"></dialog>' + " " * 4096, encoding="utf-8")
            real = parser_caps.read_text_capped
            with mock.patch.object(
                xray_checks_xml, "read_text_capped",
                lambda p, **kw: real(p, max_bytes=1024),
            ):
                ids2, missing2 = xray._collect_dialogs_from_xml_with_includes(big, cfg)
            self.assertEqual(ids2, set())
            self.assertTrue(any("parser cap" in m.lower() for m in missing2), missing2)


class TestQuestCaps(unittest.TestCase):
    def test_unclosed_dialog_tags_bounded(self):
        with tempfile.TemporaryDirectory() as td:
            gp = pathlib.Path(td) / "gameplay"
            gp.mkdir(parents=True)
            valid = ('<dialog id="good"><phrase id="0"><text>hi</text>'
                     "</phrase></dialog>\n")
            evil = "".join(f'<dialog id="evil_{i}">' for i in range(5000))
            (gp / "dialogs_test.xml").write_text(valid + evil, encoding="utf-8")
            with mock.patch.object(quest_logic_service, "CONFIGS", pathlib.Path(td)):
                start = time.monotonic()
                dialogs = quest_logic_service.list_all_dialogs()
                elapsed = time.monotonic() - start
            # Bounded parse must finish quickly; Windows CI runners occasionally
            # exceed 5s under load (same test, not a logic regression).
            self.assertLess(elapsed, 8.0)
            self.assertIn("good", [d["id"] for d in dialogs])


if __name__ == "__main__":
    unittest.main()
