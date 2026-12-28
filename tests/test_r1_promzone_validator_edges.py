"""R1 bug hunt: promzone validators must never crash on malformed parsed input.

Genuine bug (found by adversarial probing): ``promzone_merc_service`` and
``promzone_base_service`` validators index entity/vertex fields directly
(e["position"], v["game_vertex_id"]) and only catch ValueError around the
analysis.  Malformed-but-plausible parsed data (a zone/anomal_zone entity
without a position, a graph vertex with a non-integer game_vertex_id, a
non-list ``entities``/non-dict ``graph``) made them raise KeyError/TypeError
instead of returning {"ok": False, "errors": [...]}.  These are export gates
(export_base/apply_to_studio_project), so a malformed level crashed the gate
rather than cleanly rejecting it.

These tests prove the validators return a clean rejection (ok=False) and
never raise KeyError/TypeError/AttributeError/IndexError on such input, and
that well-formed parsed data still validates (no false rejection).
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import promzone_merc_service as merc  # noqa: E402
import promzone_base_service as base  # noqa: E402


def _merc_smart(pos=None):
    return dict(section="smart_terrain", name=merc.SMART_TERRAIN,
                position=list(pos or merc.BASE_CENTER), level=merc.LEVEL,
                game_vertex_id=5441, story_id=1)


def _base_smart(pos=None):
    return dict(section="smart_terrain", name=base.SMART_TERRAIN,
                position=list(pos or base.STATION_CENTER), level=base.LEVEL,
                game_vertex_id=5396, story_id=1)


def _parsed(entities, vertices, patrols=None):
    return {"entities": entities,
            "patrols": patrols if patrols is not None else [],
            "graph": {"vertices": vertices}}


def _verts(gvid_lo, gvid_hi, level):
    return [dict(level=level, game_vertex_id=g)
            for g in range(gvid_lo, gvid_hi + 1)]


class TestMercValidatorNoCrashOnMalformedParsed(unittest.TestCase):
    def test_wellformed_still_passes(self):
        parsed = _parsed([_merc_smart()], _verts(5441, 5446, merc.LEVEL))
        res = merc.validate_definition(parsed)
        self.assertTrue(res["ok"], res["errors"])

    def test_zone_entity_missing_position_is_rejected_not_crash(self):
        parsed = _parsed(
            [_merc_smart(),
             dict(section="zone_radiation", level=merc.LEVEL, name="zone_x")],
            _verts(5441, 5446, merc.LEVEL))
        res = merc.validate_definition(parsed)
        self.assertFalse(res["ok"])
        self.assertTrue(res["errors"])

    def test_anomalous_zone_missing_position_is_rejected_not_crash(self):
        parsed = _parsed(
            [_merc_smart(),
             dict(section="anomal_zone", level=merc.LEVEL, name="az_x")],
            _verts(5441, 5446, merc.LEVEL))
        res = merc.validate_definition(parsed)
        self.assertFalse(res["ok"])

    def test_zone_entity_with_non_numeric_position_is_rejected_not_crash(self):
        parsed = _parsed(
            [_merc_smart(),
             dict(section="zone_bug", level=merc.LEVEL, name="z2",
                  position=["x", 0, 0])],
            _verts(5441, 5446, merc.LEVEL))
        res = merc.validate_definition(parsed)
        self.assertFalse(res["ok"])

    def test_vertex_with_string_gvid_is_rejected_not_crash(self):
        # TypeError on the <= comparison before the fix.
        parsed = _parsed([_merc_smart()],
                         [dict(level=merc.LEVEL, game_vertex_id="notanint")])
        res = merc.validate_definition(parsed)
        self.assertFalse(res["ok"])

    def test_vertex_missing_gvid_is_rejected_not_crash(self):
        parsed = _parsed([_merc_smart()],
                         [dict(level=merc.LEVEL)])
        res = merc.validate_definition(parsed)
        self.assertFalse(res["ok"])

    def test_vertices_non_int_but_all_malformed_is_error(self):
        # No false pass when the graph has vertices but none usable.
        parsed = _parsed([_merc_smart()],
                         [dict(level=merc.LEVEL, game_vertex_id="x"),
                          dict(level=merc.LEVEL, game_vertex_id=None)])
        res = merc.validate_definition(parsed)
        self.assertFalse(res["ok"])

    def test_bool_game_vertex_id_rejected_not_crash(self):
        # bool is an int subclass; must not be accepted as a GVID.
        parsed = _parsed([_merc_smart()],
                         [dict(level=merc.LEVEL, game_vertex_id=True)])
        res = merc.validate_definition(parsed)
        self.assertFalse(res["ok"])

    def test_parsed_not_a_dict_rejected_not_crash(self):
        for bad in ([], "x", 42, ["entities"]):
            res = merc.validate_definition(bad)
            self.assertFalse(res["ok"])

    def test_entities_not_a_list_is_rejected_not_crash(self):
        for bad in ({"entities": None, "patrols": [], "graph": {"vertices": []}},
                    {"entities": 42, "patrols": [], "graph": {"vertices": []}},
                    {"entities": {}, "patrols": [], "graph": {"vertices": []}}):
            res = merc.validate_definition(bad)
            self.assertFalse(res["ok"])

    def test_graph_not_a_dict_is_rejected_not_crash(self):
        for bad in ({"entities": [], "patrols": [], "graph": None},
                    {"entities": [], "patrols": [], "graph": 7}):
            res = merc.validate_definition(bad)
            self.assertFalse(res["ok"])

    def test_analyse_site_does_not_raise_keyerror_or_typeerror(self):
        # analyse_site may still raise ValueError (documented contract for
        # unusable input), but must not leak KeyError/TypeError.
        parsed = _parsed(
            [_merc_smart(),
             dict(section="zone_radiation", level=merc.LEVEL, name="z1")],
            _verts(5441, 5446, merc.LEVEL))
        with self.assertRaises(ValueError):
            merc.analyse_site(parsed)

    def test_non_dict_patrol_entries_are_rejected_not_crash(self):
        # A patrol list containing non-dicts must not be silently
        # dropped and still reported as a valid site.
        parsed = _parsed(
            [_merc_smart()],
            _verts(5441, 5446, merc.LEVEL),
            patrols=["garbage", 42],
        )
        res = merc.validate_definition(parsed)
        self.assertFalse(res["ok"])
        self.assertTrue(res["errors"])
        with self.assertRaises(ValueError):
            merc.analyse_site(parsed)

    def test_missing_entity_vertex_level_or_patrol_name_is_rejected(self):
        # Entries with a valid name/position/GVID but no usable level (or
        # a nameless patrol) used to be silently filtered out and the
        # site still reported ok=True.
        cases = {
            "entity_missing_level": _parsed(
                [_merc_smart(),
                 dict(section="zone_radiation", name="z1",
                      position=[0.0, 0.0, 0.0])],
                _verts(5441, 5446, merc.LEVEL),
                patrols=[]),
            "vertex_missing_level": _parsed(
                [_merc_smart()],
                _verts(5441, 5446, merc.LEVEL) + [dict(game_vertex_id=9999)],
                patrols=[]),
            "patrol_missing_name": _parsed(
                [_merc_smart()],
                _verts(5441, 5446, merc.LEVEL),
                patrols=[{"game_vertex_id": 1}]),
        }
        for label, parsed in cases.items():
            with self.subTest(case=label):
                res = merc.validate_definition(parsed)
                self.assertFalse(res["ok"], msg=res)
                self.assertTrue(res["errors"])
                with self.assertRaises(ValueError):
                    merc.analyse_site(parsed)


class TestBaseValidatorNoCrashOnMalformedParsed(unittest.TestCase):
    def test_wellformed_still_passes(self):
        parsed = _parsed([_base_smart()], _verts(5396, 5403, base.LEVEL))
        res = base.validate_definition(parsed)
        self.assertTrue(res["ok"], res["errors"])

    def test_zone_entity_missing_position_is_rejected_not_crash(self):
        parsed = _parsed(
            [_base_smart(),
             dict(section="zone_radiation", level=base.LEVEL, name="zone_x")],
            _verts(5396, 5403, base.LEVEL))
        res = base.validate_definition(parsed)
        self.assertFalse(res["ok"])

    def test_vertex_with_string_gvid_is_rejected_not_crash(self):
        parsed = _parsed([_base_smart()],
                         [dict(level=base.LEVEL, game_vertex_id="notanint")])
        res = base.validate_definition(parsed)
        self.assertFalse(res["ok"])

    def test_vertex_missing_gvid_is_rejected_not_crash(self):
        parsed = _parsed([_base_smart()],
                         [dict(level=base.LEVEL)])
        res = base.validate_definition(parsed)
        self.assertFalse(res["ok"])

    def test_bool_game_vertex_id_rejected_not_crash(self):
        parsed = _parsed([_base_smart()],
                         [dict(level=base.LEVEL, game_vertex_id=True)])
        res = base.validate_definition(parsed)
        self.assertFalse(res["ok"])

    def test_parsed_not_a_dict_rejected_not_crash(self):
        for bad in ([], "x", 42, ["entities"]):
            res = base.validate_definition(bad)
            self.assertFalse(res["ok"])

    def test_entities_not_a_list_is_rejected_not_crash(self):
        for bad in ({"entities": None, "patrols": [], "graph": {"vertices": []}},
                    {"entities": 42, "patrols": [], "graph": {"vertices": []}}):
            res = base.validate_definition(bad)
            self.assertFalse(res["ok"])

    def test_graph_not_a_dict_is_rejected_not_crash(self):
        for bad in ({"entities": [], "patrols": [], "graph": None},
                    {"entities": [], "patrols": [], "graph": 7}):
            res = base.validate_definition(bad)
            self.assertFalse(res["ok"])

    def test_analyse_station_does_not_raise_keyerror_or_typeerror(self):
        parsed = _parsed(
            [_base_smart(),
             dict(section="anomal_zone", level=base.LEVEL, name="az1")],
            _verts(5396, 5403, base.LEVEL))
        with self.assertRaises(ValueError):
            base.analyse_station(parsed)

    def test_non_dict_patrol_entries_are_rejected_not_crash(self):
        parsed = _parsed(
            [_base_smart()],
            _verts(5396, 5403, base.LEVEL),
            patrols=["garbage"],
        )
        res = base.validate_definition(parsed)
        self.assertFalse(res["ok"])
        self.assertTrue(res["errors"])
        with self.assertRaises(ValueError):
            base.analyse_station(parsed)

    def test_missing_entity_vertex_level_or_patrol_name_is_rejected(self):
        cases = {
            "entity_missing_level": _parsed(
                [_base_smart(),
                 dict(section="zone_radiation", name="z1",
                      position=[0.0, 0.0, 0.0])],
                _verts(5396, 5403, base.LEVEL),
                patrols=[]),
            "vertex_missing_level": _parsed(
                [_base_smart()],
                _verts(5396, 5403, base.LEVEL) + [dict(game_vertex_id=9999)],
                patrols=[]),
            "patrol_missing_name": _parsed(
                [_base_smart()],
                _verts(5396, 5403, base.LEVEL),
                patrols=[{"game_vertex_id": 1}]),
        }
        for label, parsed in cases.items():
            with self.subTest(case=label):
                res = base.validate_definition(parsed)
                self.assertFalse(res["ok"], msg=res)
                self.assertTrue(res["errors"])
                with self.assertRaises(ValueError):
                    base.analyse_station(parsed)


if __name__ == "__main__":
    unittest.main()
