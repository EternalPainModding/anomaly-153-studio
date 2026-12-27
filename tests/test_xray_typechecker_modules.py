#!/usr/bin/env python3
"""Module-boundary tests for the split X-Ray typechecker package."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import xray_typechecker_service as service  # noqa: E402
import xray_typechecker_checks_xml as checks_xml  # noqa: E402
import xray_typechecker_checks_lua as checks_lua  # noqa: E402
import xray_typechecker_checks_asset as checks_asset  # noqa: E402
import xray_typechecker_index as index  # noqa: E402
import xray_typechecker_lua_source as lua_source  # noqa: E402


class XrayTypecheckerModuleSplitTests(unittest.TestCase):
    def test_service_reexports_public_checks(self):
        self.assertIs(service.gvid_check, checks_lua.gvid_check)
        self.assertIs(service.pickup_callback_check, checks_lua.pickup_callback_check)
        self.assertIs(service.alao_lua_check, checks_lua.alao_lua_check)
        self.assertIs(service.dialog_xml_include_check, checks_xml.dialog_xml_include_check)
        self.assertIs(service.lua_callback_check, checks_xml.lua_callback_check)
        self.assertIs(service.string_table_check, checks_xml.string_table_check)
        self.assertIs(service.ogf_visual_check, checks_asset.ogf_visual_check)

    def test_service_reexports_helpers(self):
        self.assertIs(service._strip_lua_comments, lua_source._strip_lua_comments)
        self.assertIs(service._strip_lua_comments_and_strings,
                      lua_source._strip_lua_comments_and_strings)
        self.assertIs(service._collect_dialogs_from_xml_with_includes,
                      checks_xml._collect_dialogs_from_xml_with_includes)
        self.assertIs(service._resolve_gamedata_dir, index._resolve_gamedata_dir)
        self.assertIs(service.invalidate_typechecker_caches,
                      index.invalidate_typechecker_caches)

    def test_lua_source_helpers_strip_comments_and_strings(self):
        code = 'local a = "x -- y" -- tail\n--[[ block ]]\nlocal b = [[long]]\n'
        self.assertNotIn("block", lua_source._strip_lua_comments(code))
        self.assertNotIn("tail", lua_source._strip_lua_comments(code))
        self.assertNotIn("long", lua_source._strip_lua_comments_and_strings(code))

    def test_lua_callback_function_detection(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            script = Path(td) / "m.script"
            script.write_text("function hello()\nend\n", encoding="utf-8")
            self.assertTrue(lua_source._script_has_function(script, "hello", "m"))
            self.assertFalse(lua_source._script_has_function(script, "missing", "m"))

    def test_invalidate_caches_clears_fields(self):
        index._GVID_CACHE = {"stale": True}
        index._VANILLA_ENG_STRINGS_CACHE = {"x"}
        service.invalidate_typechecker_caches()
        self.assertIsNone(index._GVID_CACHE)
        self.assertIsNone(index._VANILLA_ENG_STRINGS_CACHE)


if __name__ == "__main__":
    unittest.main()
