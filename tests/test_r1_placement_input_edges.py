"""R1 bug hunt: malformed placement payloads must reject cleanly, not 500.

The placement validators coerce numbers through float()/int() but only
caught TypeError/ValueError.  A JSON integer too large for a C double
raises OverflowError from float(), and a non-finite float raises
OverflowError from int(), so the request escaped as an unhandled server
error instead of the documented INVALID_PLACEMENT_PAYLOAD.  A non-string
'section' combined with a valid 'category' also reached
normalize_placement_category() and raised AttributeError.

Each test below asserts the public API contract: ok=False with a structured
error and no state/undo change, and no exception escaping.
"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from studio_autosave_testkit import patch_shared_autosave_globals  # noqa: E402

import v010_core_service as v010  # noqa: E402


class Case(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)

        def patch_mod(mod, name, value):
            old = getattr(mod, name)
            setattr(mod, name, value)
            self.addCleanup(setattr, mod, name, old)

        patch_shared_autosave_globals(
            patch_mod, root, extra_state={"active_level": "promzona"})

    def place(self, **kw):
        body = {
            "op": "place",
            "section": "quest_case_01",
            "x": 0.0, "y": 2.0, "z": 0.0,
            "level": "promzona",
        }
        body.update(kw)
        res = v010.handle_placement_action(body)
        self.assertTrue(res["ok"], res)
        return res["object"]["id"]

    def act(self, body):
        return v010.handle_placement_action(body)

    def snapshot(self):
        return (
            len(v010.CURRENT_STATE["placed_objects"]),
            len(v010.UNDO_STACK),
            len(v010.REDO_STACK),
        )

    def assert_rejected_cleanly(self, body, before):
        res = self.act(body)
        self.assertFalse(res.get("ok"), (body, res))
        self.assertEqual(res.get("code"), "INVALID_PLACEMENT_PAYLOAD")
        self.assertEqual(self.snapshot(), before)

    def test_place_rejects_int_outside_float_range(self):
        before = self.snapshot()
        self.assert_rejected_cleanly({
            "op": "place",
            "section": "quest_case_01",
            "x": 10 ** 400,  # valid JSON integer, not representable as float
            "y": 2.0, "z": 0.0,
            "level": "promzona",
        }, before)

    def test_place_rejects_infinite_lvid_gvid(self):
        before = self.snapshot()
        for key in ("lvid", "gvid"):
            for value in (float("inf"), float("-inf")):
                with self.subTest(key=key, value=value):
                    body = {
                        "op": "place",
                        "section": "quest_case_01",
                        "x": 0.0, "y": 2.0, "z": 0.0,
                        "level": "promzona",
                        key: value,
                    }
                    res = self.act(body)
                    self.assertFalse(res.get("ok"), (key, value, res))
                    self.assertEqual(res.get("code"),
                                     "INVALID_PLACEMENT_PAYLOAD")
                    self.assertEqual(self.snapshot(), before)

    def test_group_move_rejects_int_outside_float_range(self):
        oid = self.place()
        before = self.snapshot()
        self.assert_rejected_cleanly({
            "op": "group_move",
            "level": "promzona",
            "ids": [oid],
            "dx": 10 ** 400,
            "dy": 0.0,
            "dz": 0.0,
        }, before)

    def test_group_rotate_rejects_int_outside_float_range(self):
        oid = self.place()
        before = self.snapshot()
        self.assert_rejected_cleanly({
            "op": "group_rotate",
            "level": "promzona",
            "ids": [oid],
            "angle_deg": 10 ** 400,
        }, before)

    def test_update_rejects_int_outside_float_range(self):
        oid = self.place()
        before = self.snapshot()
        self.assert_rejected_cleanly({
            "op": "update",
            "level": "promzona",
            "id": oid,
            "y": 10 ** 400,
        }, before)

    def test_update_rejects_non_string_section_with_valid_category(self):
        oid = self.place()
        before = self.snapshot()
        before_obj = next(o for o in v010.CURRENT_STATE["placed_objects"]
                          if o.get("id") == oid)
        res = self.act({
            "op": "update",
            "level": "promzona",
            "id": oid,
            "section": 123,       # invalid type
            "category": "npc",    # valid type: used to trigger AttributeError
        })
        self.assertFalse(res.get("ok"), res)
        self.assertEqual(res.get("code"), "INVALID_PLACEMENT_PAYLOAD")
        self.assertEqual(self.snapshot(), before)
        after = next(o for o in v010.CURRENT_STATE["placed_objects"]
                     if o.get("id") == oid)
        self.assertEqual(after, before_obj)


if __name__ == "__main__":
    unittest.main()