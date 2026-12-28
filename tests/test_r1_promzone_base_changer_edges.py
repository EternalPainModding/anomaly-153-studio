"""R1 hardening: Promzone base validator must not leak AttributeError on
malformed optional ``level_changer`` payloads.

Bug: ``analyse_station()`` built its result with
``(e.get("level_changer") or {}).get("dest_level")``.  An entity with a
string/list/number/bool ``level_changer`` therefore raised
``AttributeError`` instead of the documented ``ValueError`` for malformed
parsed data.  ``validate_definition()`` happened to catch that, but the
public ``analyse_station()`` API crashed and could escape an export gate
that caught less broadly.

The fix makes the entity normalisation reject non-object ``level_changer``
values (while still allowing an absent/null field) and adds regression
coverage for the public analysis entry point and the historical facade
helpers from the promzone split.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import atomic_io  # noqa: E402
import path_security  # noqa: E402
import promzone_base_render as render  # noqa: E402
import promzone_base_service as base  # noqa: E402

_MISSING = object()

# Every JSON-compatible non-object value a malformed parsed graph could
# carry in an optional level_changer field.
_NON_OBJECT_CHANGERS = [
    "l01_escape",
    ["l01_escape", 1],
    42,
    True,
    1.5,
]


def _parsed(level_changer=_MISSING):
    """Valid prom_9 station data plus one optional level_changer entity."""
    entities = [
        {
            "section": "smart_terrain",
            "name": base.SMART_TERRAIN,
            "position": list(base.STATION_CENTER),
            "level": base.LEVEL,
            "game_vertex_id": 5396,
            "level_vertex_id": 11,
            "story_id": 1,
        },
    ]
    if level_changer is not _MISSING:
        entities.append({
            "section": "level_changer",
            "name": "chg_1",
            "level": base.LEVEL,
            "position": [0.0, 0.0, 0.0],
            "level_changer": level_changer,
        })
    return {
        "entities": entities,
        "patrols": [],
        "graph": {
            "vertices": [
                {"level": base.LEVEL, "game_vertex_id": g}
                for g in range(5396, 5404)
            ]
        },
    }


class TestPromzoneBaseLevelChangerEdges(unittest.TestCase):
    def test_analyse_station_rejects_non_object_level_changer(self):
        for value in _NON_OBJECT_CHANGERS:
            with self.subTest(level_changer=value):
                # The documented contract is ValueError for malformed
                # parsed data; AttributeError/TypeError/KeyError are bugs.
                with self.assertRaises(ValueError):
                    base.analyse_station(_parsed(value))

    def test_validate_definition_rejects_non_object_level_changer(self):
        for value in _NON_OBJECT_CHANGERS:
            with self.subTest(level_changer=value):
                res = base.validate_definition(_parsed(value))
                self.assertFalse(res["ok"], res)
                self.assertTrue(res["errors"], res)

    def test_well_formed_level_changer_still_accepted(self):
        parsed = _parsed({
            "dest_level": "l01_escape",
            "dest_graph_point": 7,
            "dest_game_vertex_id": 123,
        })
        res = base.analyse_station(parsed)
        self.assertEqual(
            res["level_changers"],
            [{"name": "chg_1", "dest_level": "l01_escape"}],
        )

    def test_absent_level_changer_still_accepted(self):
        res = base.analyse_station(_parsed(_MISSING))
        self.assertEqual(res["level_changers"], [])

    def test_null_level_changer_still_accepted(self):
        # null means "no changer object" and was accepted before; keep it.
        res = base.analyse_station(_parsed(None))
        self.assertEqual(
            res["level_changers"],
            [{"name": "chg_1", "dest_level": None}],
        )

    def test_validate_definition_accepts_absent_and_null_level_changer(self):
        for value in (_MISSING, None):
            with self.subTest(level_changer=value):
                res = base.validate_definition(_parsed(value))
                self.assertTrue(res["ok"], res["errors"])

    def test_facade_exposes_historical_private_render_helpers(self):
        # The promzone_base_service facade promised every historical name
        # stayed importable; the split dropped these private helpers.
        for name in (
            "_render_task_ltx",
            "_quest_strings",
            "_render_string_table",
            "_render_npc_logic",
            "_render_mod_system_ltx",
            "_render_character_desc",
            "_render_npc_profile",
        ):
            with self.subTest(name=name):
                self.assertTrue(hasattr(base, name), name)
                self.assertIs(getattr(base, name),
                              getattr(render, name))

    def test_facade_exposes_historical_helper_aliases(self):
        # The refactor docstring promises every historical name stays
        # importable; these were module-level imports of the monolithic
        # service and must still resolve to their owning implementations.
        self.assertIs(base.atomic_write_bytes, atomic_io.atomic_write_bytes)
        self.assertIs(base.escape_xml_attr, path_security.escape_xml_attr)
        self.assertIs(base.escape_xml_text, path_security.escape_xml_text)
        self.assertIs(base.safe_join, path_security.safe_join)
        self.assertIs(base.validate_write_target,
                      path_security.validate_write_target)


if __name__ == "__main__":
    unittest.main()