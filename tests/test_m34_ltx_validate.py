#!/usr/bin/env python3
"""
M3.4 slice 1: live LTX/DLTX section validation endpoint.

Tests the pure section parser/validator plus the
``POST /api/ltx/validate`` route wired through
``backend/routes/ltx_dltx.py`` (facade over ``ltx_section_validation``).
All file I/O is hermetic (temp dirs;
no local Anomaly install required).

``backend/`` is on ``sys.path`` (same as server.py and every other
backend test) so the route module's imports resolve.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

from routes import ltx_dltx  # noqa: E402
import server  # noqa: E402  (patch server.ROOT / server.UNPACKED_DIR)


def _write(base: Path, rel: str, text: str) -> None:
    target = base / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="cp1251")


class TestParseLtxSections(unittest.TestCase):
    def test_plain_and_override_headers(self):
        text = "\n".join([
            "; comment",
            "",
            "[stalker]",
            "health = 100",
            "![prom_9]",
            "stalker_sim_squad_novice = 1",
            "[dialogs]:parent",
            ">files = x",
            "  ![  spaced  ]   ",
        ])
        sections = ltx_dltx.parse_ltx_sections(text)
        self.assertEqual(
            [(s["section"], s["is_override"], s["line_no"]) for s in sections],
            [("stalker", False, 3),
             ("prom_9", True, 5),
             ("dialogs", False, 7),
             ("spaced", True, 9)],
        )

    def test_non_section_lines_ignored(self):
        text = "health = 100\n>files = x\nstalker_sim_squad_novice = 1\n; comment\n"
        self.assertEqual(ltx_dltx.parse_ltx_sections(text), [])

    def test_section_header_with_inline_semicolon_comment(self):
        text = "\n".join([
            "[combat_inertion]; Time in which the actor is inert",
            "[forbidden_npcs] ;NPC or Squad",
            "![stalker] ; override with comment",
        ])
        sections = ltx_dltx.parse_ltx_sections(text)
        self.assertEqual(
            [(s["section"], s["is_override"]) for s in sections],
            [("combat_inertion", False),
             ("forbidden_npcs", False),
             ("stalker", True)],
        )


class TestValidateLtxSections(unittest.TestCase):
    def setUp(self):
        self.base = ["prom_9", "grim_2", "stalker"]

    def test_plain_duplicate_of_base_section_is_conflict(self):
        sections = ltx_dltx.parse_ltx_sections("[prom_9]\nx = 1\n")
        conflicts, warnings = ltx_dltx.validate_ltx_sections(sections, self.base)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]["code"], "DLTX_PLAIN_DUPLICATE_SECTION")
        self.assertEqual(conflicts[0]["section"], "prom_9")
        self.assertEqual(warnings, [])

    def test_override_of_existing_section_is_clean(self):
        sections = ltx_dltx.parse_ltx_sections("![prom_9]\nx = 1\n")
        conflicts, warnings = ltx_dltx.validate_ltx_sections(sections, self.base)
        self.assertEqual(conflicts, [])
        self.assertEqual(warnings, [])

    def test_override_of_unknown_section_is_warning(self):
        sections = ltx_dltx.parse_ltx_sections("![prom_99]\nx = 1\n")
        conflicts, warnings = ltx_dltx.validate_ltx_sections(sections, self.base)
        self.assertEqual(conflicts, [])
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0]["code"], "DLTX_OVERRIDE_OF_NOTHING")
        self.assertEqual(warnings[0]["section"], "prom_99")

    def test_plain_new_section_is_clean(self):
        sections = ltx_dltx.parse_ltx_sections("[prom_11]\nx = 1\n")
        conflicts, warnings = ltx_dltx.validate_ltx_sections(sections, self.base)
        self.assertEqual(conflicts, [])
        self.assertEqual(warnings, [])

    def test_mixed_conflicts_and_warnings(self):
        text = "\n".join([
            "[prom_9]",          # conflict: plain duplicate
            "![prom_99]",        # warning: override of nothing
            "[prom_11]",         # clean: new plain section
            "![stalker]",        # clean: override of existing
        ])
        sections = ltx_dltx.parse_ltx_sections(text)
        conflicts, warnings = ltx_dltx.validate_ltx_sections(sections, self.base)
        self.assertEqual([c["section"] for c in conflicts], ["prom_9"])
        self.assertEqual([w["section"] for w in warnings], ["prom_99"])


class TestBaseConfigScan(unittest.TestCase):
    def test_scan_includes_every_mounted_ltx_file(self):
        tmp = TemporaryDirectory()
        configs = Path(tmp.name) / "configs"
        for i in range(12):
            _write(configs, f"misc/f{i}.ltx", f"[sec_{i}]\nx = 1\n")
        ltx_dltx.invalidate_base_section_scan_cache()
        scan = ltx_dltx.scan_base_config_sections(configs)
        self.assertFalse(scan["truncated"])
        self.assertEqual(scan["ltx_files_scanned"], 12)
        self.assertEqual(len(scan["sections"]), 12)
        self.assertIn("sec_0", scan["section_to_files"])
        self.assertEqual(scan["section_to_files"]["sec_0"], ["misc/f0.ltx"])

    def test_scan_cache_hits_until_mtime_changes(self):
        tmp = TemporaryDirectory()
        configs = Path(tmp.name) / "configs"
        _write(configs, "a.ltx", "[a]\nx = 1\n")
        ltx_dltx.invalidate_base_section_scan_cache()
        first = ltx_dltx.scan_base_config_sections(configs)
        second = ltx_dltx.scan_base_config_sections(configs)
        self.assertEqual(first["sections"], second["sections"])
        (configs / "b.ltx").write_text("[b]\nx=1\n", encoding="cp1251")
        third = ltx_dltx.scan_base_config_sections(configs)
        self.assertIn("b", third["sections"])


class TestModPatchStemMatching(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.configs = Path(self.tmp.name) / "configs"
        ltx_dltx.invalidate_base_section_scan_cache()

    def test_longer_stem_does_not_inherit_shorter_targets_mod_patches(self):
        _write(self.configs, "misc/simulation.ltx", "[grim_2]\nx = 1\n")
        _write(self.configs, "misc/simulation_objects_props.ltx",
               "[prom_1]\ny = 1\n")
        _write(self.configs, "misc/mod_simulation_addon.ltx", "[a]\nx = 1\n")
        _write(self.configs, "misc/mod_simulation_objects_props_nl.ltx",
               "[prom_2]\nz = 1\n")
        scan = ltx_dltx.scan_base_config_sections(self.configs)
        known = ltx_dltx._known_stems_from_scan(scan)
        sim_mods = ltx_dltx._mod_patch_paths_for_stem(
            "simulation", scan["section_to_files"], known)
        props_mods = ltx_dltx._mod_patch_paths_for_stem(
            "simulation_objects_props", scan["section_to_files"], known)
        self.assertEqual(sim_mods, {"misc/mod_simulation_addon.ltx"})
        self.assertEqual(
            props_mods, {"misc/mod_simulation_objects_props_nl.ltx"})
        self.assertNotIn(
            "misc/mod_simulation_objects_props_nl.ltx", sim_mods)


class TestValidateLtxContent(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.configs = Path(self.tmp.name) / "configs"
        ltx_dltx.invalidate_base_section_scan_cache()

    def test_full_file_excludes_own_sections_unchanged_alife(self):
        own = "\n".join(["[alife]", "actor_respawn_factor = 1", ""])
        _write(self.configs, "alife.ltx", own)
        scan = ltx_dltx.scan_base_config_sections(self.configs)
        sections = ltx_dltx.parse_ltx_sections(own)
        conflicts, warnings = ltx_dltx.validate_ltx_content(
            "alife.ltx", sections, scan)
        self.assertEqual(conflicts, [])
        self.assertEqual(warnings, [])

    def test_full_file_allows_same_name_in_unrelated_base_file(self):
        """Section names are per target file (docs/dltx-override-rules.md)."""
        logic_body = "\n".join(["[logic]", "x = 1", ""])
        _write(self.configs, "default_custom_data.ltx", logic_body)
        _write(self.configs, "system.ltx", "[logic]\ny = 1\n")
        scan = ltx_dltx.scan_base_config_sections(self.configs)
        sections = ltx_dltx.parse_ltx_sections(logic_body)
        conflicts, warnings = ltx_dltx.validate_ltx_content(
            "default_custom_data.ltx", sections, scan)
        self.assertEqual(conflicts, [])
        self.assertEqual(warnings, [])

    def test_full_file_plain_prom_9_in_alife_not_blocked_by_simulation(self):
        _write(self.configs, "alife.ltx", "[alife]\nx = 1\n")
        _write(self.configs, "misc/simulation.ltx",
               "[prom_9]\nstalker_sim_squad_novice = 1\n")
        scan = ltx_dltx.scan_base_config_sections(self.configs)
        content = "\n".join(["[alife]", "x = 1", "[prom_9]", "y = 2", ""])
        sections = ltx_dltx.parse_ltx_sections(content)
        conflicts, warnings = ltx_dltx.validate_ltx_content(
            "alife.ltx", sections, scan)
        self.assertEqual(conflicts, [])
        self.assertEqual(warnings, [])

    def test_full_file_flags_plain_duplicate_in_target_merged_config(self):
        _write(self.configs, "misc/simulation.ltx", "[grim_2]\nx = 1\n")
        _write(self.configs, "misc/mod_simulation_addon.ltx",
               "[prom_9]\nstalker_sim_squad_novice = 1\n")
        scan = ltx_dltx.scan_base_config_sections(self.configs)
        sections = ltx_dltx.parse_ltx_sections(
            "[grim_2]\nx = 1\n[prom_9]\ny = 2\n")
        conflicts, warnings = ltx_dltx.validate_ltx_content(
            "misc/simulation.ltx", sections, scan)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]["section"], "prom_9")
        self.assertEqual(conflicts[0]["code"], "DLTX_PLAIN_DUPLICATE_SECTION")
        self.assertEqual(warnings, [])

    def test_full_file_flags_plain_when_section_only_in_target_mod_patch(self):
        _write(self.configs, "misc/simulation.ltx", "[grim_2]\nx = 1\n")
        _write(self.configs, "misc/mod_simulation_newlevels.ltx",
               "![prom_9]\nstalker_sim_squad_novice = 1\n")
        scan = ltx_dltx.scan_base_config_sections(self.configs)
        sections = ltx_dltx.parse_ltx_sections(
            "[grim_2]\nx = 1\n[prom_9]\ny = 2\n")
        conflicts, _warnings = ltx_dltx.validate_ltx_content(
            "misc/simulation.ltx", sections, scan)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]["section"], "prom_9")

    def test_full_file_simulation_unchanged_with_mod_override_prom_9(self):
        """Base ``[prom_9]`` plus ``![prom_9]`` mod patch is normal — not blocked."""
        body = "\n".join(["[prom_9]", "stalker_sim_squad_novice = 1", ""])
        _write(self.configs, "misc/simulation.ltx", body)
        _write(self.configs, "misc/mod_simulation_newlevels.ltx",
               "![prom_9]\nfreedom_sim_squad_advanced = 1\n")
        scan = ltx_dltx.scan_base_config_sections(self.configs)
        sections = ltx_dltx.parse_ltx_sections(body)
        conflicts, warnings = ltx_dltx.validate_ltx_content(
            "misc/simulation.ltx", sections, scan)
        self.assertEqual(conflicts, [])
        self.assertEqual(warnings, [])

    def test_full_file_allows_section_only_declared_in_target_file(self):
        _write(self.configs, "alife.ltx", "[only_alife]\nx = 1\n")
        _write(self.configs, "misc/other.ltx", "[other]\ny = 1\n")
        scan = ltx_dltx.scan_base_config_sections(self.configs)
        sections = ltx_dltx.parse_ltx_sections("[only_alife]\nz = 2\n")
        conflicts, warnings = ltx_dltx.validate_ltx_content(
            "alife.ltx", sections, scan)
        self.assertEqual(conflicts, [])
        self.assertEqual(warnings, [])

    def test_full_file_still_warns_override_of_nothing(self):
        _write(self.configs, "alife.ltx", "[alife]\nx = 1\n")
        scan = ltx_dltx.scan_base_config_sections(self.configs)
        sections = ltx_dltx.parse_ltx_sections("![prom_99]\nx = 1\n")
        conflicts, warnings = ltx_dltx.validate_ltx_content(
            "alife.ltx", sections, scan)
        self.assertEqual(conflicts, [])
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0]["code"], "DLTX_OVERRIDE_OF_NOTHING")

    def test_mod_patch_plain_prom_9_conflicts_with_simulation_merged(self):
        _write(self.configs, "misc/simulation.ltx",
               "[prom_9]\nstalker_sim_squad_novice = 1\n")
        sections = ltx_dltx.parse_ltx_sections("[prom_9]\nx = 1\n")
        scan = ltx_dltx.scan_base_config_sections(self.configs)
        conflicts, _warnings = ltx_dltx.validate_ltx_content(
            "misc/mod_simulation_mymod.ltx", sections, scan)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]["section"], "prom_9")

    def test_mod_simulation_patch_ignores_props_file_section_names(self):
        """``prom_11`` in ``simulation_objects_props.ltx`` is not simulation merge."""
        _write(self.configs, "misc/simulation.ltx", "[grim_2]\nx = 1\n")
        _write(self.configs, "misc/simulation_objects_props.ltx",
               "[prom_11]\ny = 1\n")
        scan = ltx_dltx.scan_base_config_sections(self.configs)
        sections = ltx_dltx.parse_ltx_sections("[prom_11]\nz = 2\n")
        conflicts, warnings = ltx_dltx.validate_ltx_content(
            "misc/mod_simulation_mymod.ltx", sections, scan)
        self.assertEqual(conflicts, [])
        self.assertEqual(warnings, [])

    def test_mod_props_patch_flags_plain_duplicate_in_props_merged(self):
        _write(self.configs, "misc/simulation_objects_props.ltx",
               "[prom_11]\ny = 1\n")
        scan = ltx_dltx.scan_base_config_sections(self.configs)
        sections = ltx_dltx.parse_ltx_sections("[prom_11]\nz = 2\n")
        conflicts, _warnings = ltx_dltx.validate_ltx_content(
            "misc/mod_simulation_objects_props_mymod.ltx", sections, scan)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]["section"], "prom_11")


class TestLtxValidateRoute(unittest.TestCase):
    def _base_configs(self, files):
        tmp = TemporaryDirectory()
        unpacked = Path(tmp.name) / "unpacked"
        for rel, text in files.items():
            _write(unpacked / "configs", rel, text)
        return tmp, unpacked

    def _dispatch(self, tmp, unpacked, content, path="mod_simulation_mymod.ltx"):
        with mock.patch.object(server, "ROOT", Path(tmp.name)), \
             mock.patch.object(server, "UNPACKED_DIR", unpacked):
            status, _ctype, payload = server.dispatch_inprocess_request(
                "POST", "/api/ltx/validate",
                json.dumps({"path": path, "content": content}).encode("utf-8"))
        return status, json.loads(payload)

    def test_plain_duplicate_section_conflict(self):
        tmp, unpacked = self._base_configs({
            "misc/simulation.ltx": "[prom_9]\nstalker_sim_squad_novice = 1\n",
        })
        status, data = self._dispatch(tmp, unpacked,
                                      "[prom_9]\nstalker_sim_squad_novice = 1\n")
        self.assertEqual(status, 200)
        self.assertFalse(data["ok"])
        self.assertEqual(len(data["conflicts"]), 1)
        self.assertEqual(data["conflicts"][0]["code"],
                         "DLTX_PLAIN_DUPLICATE_SECTION")
        self.assertEqual(data["conflicts"][0]["section"], "prom_9")
        self.assertEqual(data["base_section_count"], 1)

    def test_override_of_existing_section_is_ok(self):
        tmp, unpacked = self._base_configs({
            "misc/simulation.ltx": "[prom_9]\nstalker_sim_squad_novice = 1\n",
        })
        status, data = self._dispatch(tmp, unpacked,
                                      "![prom_9]\nx = 1\n")
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["conflicts"], [])
        self.assertEqual(data["warnings"], [])

    def test_override_of_unknown_section_warning(self):
        tmp, unpacked = self._base_configs({
            "misc/simulation.ltx": "[grim_2]\nx = 1\n",
        })
        status, data = self._dispatch(tmp, unpacked,
                                      "![prom_99]\nx = 1\n")
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])  # warnings don't fail validation
        self.assertEqual(len(data["warnings"]), 1)
        self.assertEqual(data["warnings"][0]["code"],
                         "DLTX_OVERRIDE_OF_NOTHING")

    def test_form_feed_in_value_is_rejected_by_live_route(self):
        """The control-character fix must reach POST /api/ltx/validate:
        a form feed (U+000C) hidden inside a value is a defect, not a
        line break, so it must surface as DLTX_CONTROL_CHAR and fail."""
        tmp, unpacked = self._base_configs({})
        self.addCleanup(tmp.cleanup)
        status, data = self._dispatch(
            tmp, unpacked, "[stalker]\r\nkey = value\x0cff\r\nnext = 1\r\n")
        self.assertEqual(status, 200)
        self.assertFalse(data["ok"])
        control = [c for c in data["conflicts"]
                   if c["code"] == "DLTX_CONTROL_CHAR"
                   and "U+000C" in c["message"]]
        self.assertEqual(len(control), 1)
        self.assertEqual(control[0]["line_no"], 2)

    def test_nel_in_value_is_rejected_by_live_route(self):
        """Regression for the incomplete first pass: NEL (U+0085) is also
        a str.splitlines() separator, so it must not hide a value from
        the live /api/ltx/validate control-character scan."""
        tmp, unpacked = self._base_configs({})
        self.addCleanup(tmp.cleanup)
        status, data = self._dispatch(
            tmp, unpacked, "[stalker]\r\nkey = value\x85nel\r\nnext = 1\r\n")
        self.assertEqual(status, 200)
        self.assertFalse(data["ok"])
        control = [c for c in data["conflicts"]
                   if c["code"] == "DLTX_CONTROL_CHAR"
                   and "U+0085" in c["message"]]
        self.assertEqual(len(control), 1)
        self.assertEqual(control[0]["line_no"], 2)

    def test_new_plain_section_is_ok(self):
        tmp, unpacked = self._base_configs({
            "misc/simulation.ltx": "[grim_2]\nx = 1\n",
        })
        status, data = self._dispatch(tmp, unpacked,
                                      "[prom_11]\nx = 1\n")
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["conflicts"], [])

    def test_empty_content_is_ok(self):
        tmp, unpacked = self._base_configs({})
        status, data = self._dispatch(tmp, unpacked, "")
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["sections"], [])
        self.assertEqual(data["base_section_count"], 0)

    def test_missing_base_config_dir_is_ok(self):
        tmp = TemporaryDirectory()
        status, data = self._dispatch(tmp, Path(tmp.name) / "unpacked",
                                      "[prom_9]\nx = 1\n")
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["base_section_count"], 0)

    def test_non_string_content_rejected(self):
        tmp, unpacked = self._base_configs({})
        with mock.patch.object(server, "ROOT", Path(tmp.name)), \
             mock.patch.object(server, "UNPACKED_DIR", unpacked):
            status, _ctype, payload = server.dispatch_inprocess_request(
                "POST", "/api/ltx/validate",
                json.dumps({"path": "x.ltx", "content": 123}).encode("utf-8"))
        self.assertEqual(status, 400)
        self.assertFalse(json.loads(payload)["ok"])

    def test_non_ltx_rejected(self):
        tmp, unpacked = self._base_configs({})
        status, data = self._dispatch(tmp, unpacked, "[x]\n", path="x.txt")
        self.assertEqual(status, 400)
        self.assertFalse(data["ok"])

    def test_path_traversal_rejected(self):
        tmp, unpacked = self._base_configs({})
        status, data = self._dispatch(tmp, unpacked, "[x]\n",
                                      path="../../../etc/passwd.ltx")
        self.assertEqual(status, 400)
        self.assertFalse(data["ok"])

    def test_validate_route_reports_full_scan_count(self):
        tmp = TemporaryDirectory()
        unpacked = Path(tmp.name) / "unpacked"
        configs = unpacked / "configs"
        for i in range(5):
            _write(configs, f"misc/file_{i}.ltx", f"[sec_{i}]\nx = 1\n")
        ltx_dltx.invalidate_base_section_scan_cache()
        with mock.patch.object(server, "ROOT", Path(tmp.name)), \
             mock.patch.object(server, "UNPACKED_DIR", unpacked):
            status, _ctype, payload = server.dispatch_inprocess_request(
                "POST", "/api/ltx/validate",
                json.dumps({
                    "path": "misc/new.ltx",
                    "content": "[brand_new]\nx = 1\n",
                }).encode("utf-8"))
        data = json.loads(payload)
        self.assertEqual(status, 200)
        self.assertFalse(data["base_scan_truncated"])
        self.assertEqual(data["base_ltx_files_scanned"], 5)

    def test_unchanged_base_file_override_passes_validation(self):
        """Full-file project overrides are not DLTX patches — unchanged
        ``alife.ltx`` must not conflict with its own ``[alife]`` section."""
        body = "\n".join([
            "[alife]",
            "actor_respawn_factor = 1",
            "",
        ])
        tmp, unpacked = self._base_configs({"alife.ltx": body})
        status, data = self._dispatch(tmp, unpacked, body, path="alife.ltx")
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"], data.get("conflicts"))
        self.assertEqual(data["conflicts"], [])

    def test_full_file_override_flags_target_merged_duplicate(self):
        tmp, unpacked = self._base_configs({
            "misc/simulation.ltx": "[grim_2]\nx = 1\n",
            "misc/mod_simulation_addon.ltx": "[prom_9]\nz = 1\n",
        })
        content = "[grim_2]\nx = 1\n[prom_9]\ny = 2\n"
        status, data = self._dispatch(
            tmp, unpacked, content, path="misc/simulation.ltx")
        self.assertEqual(status, 200)
        self.assertFalse(data["ok"])
        self.assertEqual(len(data["conflicts"]), 1)
        self.assertEqual(data["conflicts"][0]["section"], "prom_9")

    def test_mod_dltx_patch_still_flags_plain_duplicate(self):
        tmp, unpacked = self._base_configs({
            "misc/simulation.ltx": "[prom_9]\nstalker_sim_squad_novice = 1\n",
        })
        status, data = self._dispatch(
            tmp, unpacked,
            "[prom_9]\nstalker_sim_squad_novice = 1\n",
            path="mod_simulation_mymod.ltx",
        )
        self.assertEqual(status, 200)
        self.assertFalse(data["ok"])
        self.assertEqual(
            data["conflicts"][0]["code"], "DLTX_PLAIN_DUPLICATE_SECTION")


if __name__ == "__main__":
    unittest.main()
