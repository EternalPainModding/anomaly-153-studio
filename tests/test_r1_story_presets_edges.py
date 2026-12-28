#!/usr/bin/env python3
"""R1 bug hunt: adversarial/edge inputs for the quest preset/template store.

The template service must reject malformed payloads with a clean error
(HTTP 400, ok:false) instead of crashing with AttributeError/ValueError,
and it must not silently coerce meaningful values (0 goodwill, "false"
stash) to defaults.

Run:  python3 -m unittest tests.test_r1_story_presets_edges -v
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "backend"))
sys.path.insert(0, str(ROOT_DIR))

import story_campaign_presets_service as story  # noqa: E402
import server  # noqa: E402


class StoryPresetEdgeTests(unittest.TestCase):
    """Direct service contract: clean errors, no silent coercion."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store = Path(self._tmp.name) / "config" / "custom_quest_templates.json"
        self._old = story.CUSTOM_TEMPLATES_FILE
        story.CUSTOM_TEMPLATES_FILE = self.store
        self.addCleanup(setattr, story, "CUSTOM_TEMPLATES_FILE", self._old)

    def save(self, payload):
        return story.save_custom_template(payload)

    def assert_rejected(self, payload):
        res = self.save(payload)
        self.assertFalse(res.get("ok"), f"expected rejection, got {res!r}")
        self.assertEqual(res.get("code"), "INVALID_TEMPLATE_INPUT", res)
        self.assertIn("message_en", res)
        self.assertFalse(self.store.exists(), "nothing may be written on rejection")

    def test_non_dict_payload_is_rejected(self):
        self.assert_rejected(["not", "a", "dict"])
        self.assert_rejected(None)  # type: ignore[arg-type]
        self.assert_rejected("string")  # type: ignore[arg-type]

    def test_non_string_name_en_is_rejected(self):
        for bad in (123, 4.5, True, ["x"], {"a": 1}):
            with self.subTest(bad=bad):
                self.assert_rejected({"name_en": bad})

    def test_non_string_title_en_is_rejected(self):
        for bad in (123, 4.5, ["x"]):
            with self.subTest(bad=bad):
                self.assert_rejected({"title_en": bad})

    def test_non_string_name_ru_is_rejected(self):
        self.assert_rejected({"name_ru": 7})

    def test_non_string_descr_en_is_rejected(self):
        self.assert_rejected({"descr_en": {"text": "x"}})

    def test_non_numeric_reward_goodwill_is_rejected(self):
        for bad in ("abc", "", [], {"a": 1}, float("nan"), float("inf")):
            with self.subTest(bad=bad):
                self.assert_rejected({"reward_goodwill": bad})

    def test_non_integral_reward_goodwill_is_rejected(self):
        self.assert_rejected({"reward_goodwill": 3.5})

    def test_non_boolean_reward_stash_is_rejected(self):
        for bad in (2, -1, "maybe", [], {}):
            with self.subTest(bad=bad):
                self.assert_rejected({"reward_stash": bad})

    def test_non_string_id_is_rejected(self):
        self.assert_rejected({"id": 42, "name_en": "Numeric id"})

    def test_non_object_entry_in_store_is_corrupt_not_crashed(self):
        self.store.parent.mkdir(parents=True, exist_ok=True)
        self.store.write_text(json.dumps(["not an object"]), encoding="utf-8")
        res = self.save({"name_en": "X"})
        self.assertFalse(res.get("ok"), res)
        self.assertEqual(res.get("code"), "CUSTOM_TEMPLATES_CORRUPT")
        self.assertEqual(
            json.loads(self.store.read_text(encoding="utf-8")),
            ["not an object"],
            "corrupt store must not be overwritten")

    def test_non_object_entry_hidden_from_template_list(self):
        self.store.parent.mkdir(parents=True, exist_ok=True)
        self.store.write_text(
            json.dumps([{"id": "keep_me"}, "not an object"]),
            encoding="utf-8")
        out = story.get_quest_campaign_templates()
        self.assertTrue(out["custom_templates_warning"])
        ids = [t.get("id") for t in out["templates"]]
        self.assertNotIn("not an object", ids)
        self.assertNotIn("keep_me", ids)
        self.assertIn("wolf_carpark_box", ids)
        self.assertTrue(all(isinstance(t, dict) for t in out["templates"]))

    def test_instantiate_non_dict_payload_is_rejected(self):
        res = story.instantiate_quest_template(["nope"])  # type: ignore[arg-type]
        self.assertFalse(res.get("ok"), res)
        self.assertEqual(res.get("code"), "INVALID_TEMPLATE_INPUT")

    def test_zero_reward_goodwill_is_preserved(self):
        res = self.save({"name_en": "Zero Goodwill", "reward_goodwill": 0})
        self.assertTrue(res.get("ok"), res)
        self.assertEqual(res["template"]["reward_goodwill"], 0)

    def test_false_reward_goodwill_is_preserved(self):
        res = self.save({"name_en": "False Goodwill", "reward_goodwill": False})
        self.assertTrue(res.get("ok"), res)
        self.assertEqual(res["template"]["reward_goodwill"], 0)

    def test_numeric_zero_reward_goodwill_is_preserved(self):
        res = self.save({"name_en": "Numeric Zero", "reward_goodwill": "0"})
        self.assertTrue(res.get("ok"), res)
        self.assertEqual(res["template"]["reward_goodwill"], 0)

    def test_string_false_reward_stash_is_preserved(self):
        for value in ("false", "False", "FALSE", "0"):
            with self.subTest(value=value):
                # fresh store each iteration so only the last matters
                if self.store.exists():
                    self.store.unlink()
                res = self.save({"name_en": f"No Stash {value}", "reward_stash": value})
                self.assertTrue(res.get("ok"), res)
                self.assertIs(res["template"]["reward_stash"], False)

    def test_numeric_zero_reward_stash_is_preserved(self):
        res = self.save({"name_en": "Numeric No Stash", "reward_stash": 0})
        self.assertTrue(res.get("ok"), res)
        self.assertIs(res["template"]["reward_stash"], False)

    def test_valid_template_still_saves(self):
        res = self.save({
            "name_en": "Valid",
            "title_en": "Valid title",
            "reward_goodwill": 25,
            "reward_stash": True,
            "level": "l01_escape",
        })
        self.assertTrue(res.get("ok"), res)
        tpl = res["template"]
        self.assertEqual(tpl["name_en"], "Valid")
        self.assertEqual(tpl["title_en"], "Valid title")
        self.assertEqual(tpl["reward_goodwill"], 25)
        self.assertIs(tpl["reward_stash"], True)
        self.assertEqual(tpl["level"], "l01_escape")
        self.assertEqual(len(json.loads(self.store.read_text(encoding="utf-8"))), 1)

    def test_valid_template_defaults_are_not_corrupted(self):
        res = self.save({"name_en": "Defaults"})
        self.assertTrue(res.get("ok"), res)
        tpl = res["template"]
        self.assertEqual(tpl["reward_goodwill"], 50)
        self.assertIs(tpl["reward_stash"], True)
        self.assertEqual(tpl["item_section"], "quest_case_01")
        self.assertEqual(tpl["level"], "l01_escape")

    def test_huge_integer_target_coord_is_rejected_not_crashing(self):
        # Regression: float(huge int) raised OverflowError before the
        # structured INVALID_TEMPLATE_INPUT path existed.
        for index in range(3):
            coords = [0.0, 0.0, 0.0]
            coords[index] = 10 ** 400
            with self.subTest(index=index):
                self.assert_rejected(
                    {"name_en": "Big Coord", "target_coords": coords})

    def test_huge_integer_reward_goodwill_is_rejected_not_crashing(self):
        # Regression: json.dumps() raised ValueError for ints above
        # Python's int-string conversion limit instead of returning a
        # structured error without writing the store.
        self.assert_rejected(
            {"name_en": "Big Reward", "reward_goodwill": 10 ** 5000})

    def test_missing_name_en_falls_back_to_title_en(self):
        res = self.save({"title_en": "Only Title"})
        self.assertTrue(res.get("ok"), res)
        self.assertEqual(res["template"]["name_en"], "Only Title")
        self.assertEqual(res["template"]["title_en"], "Only Title")


class StoryPresetRouteTests(unittest.TestCase):
    """HTTP surface: malformed input is a 400, never a 500 or fake 200."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store = Path(self._tmp.name) / "config" / "custom_quest_templates.json"
        self._old = story.CUSTOM_TEMPLATES_FILE
        story.CUSTOM_TEMPLATES_FILE = self.store
        self.addCleanup(setattr, story, "CUSTOM_TEMPLATES_FILE", self._old)

    def post(self, body):
        import json as _json
        status, _ctype, raw = server.dispatch_inprocess_request(
            "POST", "/api/quests/save_template", _json.dumps(body).encode())
        return status, _json.loads(raw)

    def test_malformed_name_en_returns_400(self):
        status, data = self.post({"name_en": 123})
        self.assertEqual(status, 400)
        self.assertFalse(data.get("ok"))
        self.assertEqual(data.get("code"), "INVALID_TEMPLATE_INPUT")

    def test_non_numeric_goodwill_returns_400(self):
        status, data = self.post({"name_en": "Q", "reward_goodwill": "abc"})
        self.assertEqual(status, 400)
        self.assertFalse(data.get("ok"))

    def test_string_false_stash_saves_false(self):
        status, data = self.post({"name_en": "No Stash", "reward_stash": "false"})
        self.assertEqual(status, 200, data)
        self.assertTrue(data.get("ok"), data)
        self.assertIs(data["template"]["reward_stash"], False)

    def test_zero_goodwill_saves_zero(self):
        status, data = self.post({"name_en": "Zero", "reward_goodwill": 0})
        self.assertEqual(status, 200, data)
        self.assertTrue(data.get("ok"), data)
        self.assertEqual(data["template"]["reward_goodwill"], 0)

    def test_huge_integer_target_coords_returns_400(self):
        # Regression: an HTTP JSON integer too large for a double used to
        # escape as an unhandled 500 from the service.
        status, data = self.post(
            {"name_en": "Big", "target_coords": [10 ** 400, 0, 0]})
        self.assertEqual(status, 400, data)
        self.assertFalse(data.get("ok"), data)
        self.assertEqual(data.get("code"), "INVALID_TEMPLATE_INPUT", data)


if __name__ == "__main__":
    unittest.main()