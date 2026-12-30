#!/usr/bin/env python3
"""R1 bughunt: the autosave API must never persist non-finite numbers.

`1e999` is syntactically valid JSON; Python's json parses it to inf and
json.dumps writes it back as the non-standard literal ``Infinity``.  The
autosave endpoint accepted such a payload, stored the inf and persisted
it to state_latest.json, so the project autosave became invalid JSON for
strict parsers (browsers/Node) while the HTTP call still returned 200 ok.
Same for NaN and for integers too large to convert to a float.
"""
from __future__ import annotations

import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

import server  # noqa: E402
from b3_support import IsolatedProjectTestCase  # noqa: E402

BIG = "1e999"
HUGE_INT = "1" + "0" * 400


def _reject_constant(token: str):
    raise ValueError(f"non-standard JSON constant: {token}")


def _strict_json(text: str):
    return json.loads(text, parse_constant=_reject_constant)


class TestAutosaveRejectsNonFiniteNumbers(IsolatedProjectTestCase):
    def _post_raw(self, raw: str):
        status, _ctype, payload = server.dispatch_inprocess_request(
            "POST", "/api/autosave", raw.encode("utf-8"))
        return status, payload

    def _post(self, payload: dict):
        return self._post_raw(json.dumps(payload))

    def _state_file(self) -> pathlib.Path:
        return (self.root / "projects" / "default" / "autosave"
                / "state_latest.json")

    def _seed_valid(self) -> None:
        status, payload = self._post({
            "project": "default",
            "active_level": "l01_escape",
            "active_campaign": "tm_escape.ltx",
            "placed_objects": [],
            "quest_edits": {},
            "dialog_edits": {},
            "graphs": {},
        })
        self.assertEqual(status, 200, payload)
        self.assertTrue(self._state_file().is_file())

    def _raw_with_big(self, *, quest_edits=None, placed_objects=(),
                      dialog_edits=None, graphs=None) -> str:
        """Valid JSON whose __BIG__ string sentinel becomes the number 1e999."""
        payload = {
            "project": "default",
            "active_level": "l01_escape",
            "active_campaign": "tm_escape.ltx",
            "placed_objects": list(placed_objects),
            "quest_edits": {} if quest_edits is None else quest_edits,
            "dialog_edits": {} if dialog_edits is None else dialog_edits,
            "graphs": {} if graphs is None else graphs,
        }
        return json.dumps(payload).replace('"__BIG__"', BIG)

    def _raw_with_huge_int(self, *, quest_edits=None, placed_objects=(),
                           dialog_edits=None, graphs=None) -> str:
        payload = {
            "project": "default",
            "active_level": "l01_escape",
            "active_campaign": "tm_escape.ltx",
            "placed_objects": list(placed_objects),
            "quest_edits": {} if quest_edits is None else quest_edits,
            "dialog_edits": {} if dialog_edits is None else dialog_edits,
            "graphs": {} if graphs is None else graphs,
        }
        return json.dumps(payload).replace('"__BIGINT__"', HUGE_INT)

    def test_huge_exponent_in_quest_edits_is_refused_and_disk_untouched(self):
        self._seed_valid()
        before = self._state_file().read_bytes()
        raw = self._raw_with_big(
            quest_edits={"q1": {"task_id": "q1", "x": "__BIG__"}})
        status, payload = self._post_raw(raw)
        self.assertEqual(status, 400, payload)
        data = json.loads(payload)
        self.assertFalse(data.get("ok"))
        self.assertEqual(data.get("code"), "INVALID_AUTOSAVE_PAYLOAD")
        self.assertIn("quest_edits.q1.x", data.get("error", ""))
        # Nothing was applied or written.
        self.assertEqual(self._state_file().read_bytes(), before)

    def test_huge_exponent_in_placed_object_ids_is_refused(self):
        self._seed_valid()
        before = self._state_file().read_bytes()
        raw = self._raw_with_big(
            placed_objects=[{
                "id": "o1", "level": "l01_escape", "name": "o1",
                "x": 0.0, "y": 0.0, "z": 0.0, "lvid": "__BIG__",
            }])
        status, payload = self._post_raw(raw)
        self.assertEqual(status, 400, payload)
        data = json.loads(payload)
        self.assertFalse(data.get("ok"))
        self.assertEqual(data.get("code"), "INVALID_AUTOSAVE_PAYLOAD")
        self.assertIn("placed_objects[0].lvid", data.get("error", ""))
        self.assertEqual(self._state_file().read_bytes(), before)

    def test_huge_exponent_in_dialog_edits_and_graphs_is_refused(self):
        self._seed_valid()
        before = self._state_file().read_bytes()
        cases = {
            "dialog_edits": {"d1": {"task_id": "d1", "y": "__BIG__"}},
            "graphs": {"quest:q1": {"nodes": [{"id": "n1", "x": "__BIG__"}]}},
        }
        for key, value in cases.items():
            with self.subTest(key=key):
                kwargs = {"quest_edits": {}, "placed_objects": [],
                         "graphs": {}, "dialog_edits": {}}
                kwargs[key] = value
                status, payload = self._post_raw(
                    self._raw_with_big(**kwargs))
                self.assertEqual(status, 400, payload)
                data = json.loads(payload)
                self.assertFalse(data.get("ok"))
                self.assertEqual(data.get("code"), "INVALID_AUTOSAVE_PAYLOAD")
        self.assertEqual(self._state_file().read_bytes(), before)

    def test_huge_integer_is_refused(self):
        self._seed_valid()
        before = self._state_file().read_bytes()
        raw = self._raw_with_huge_int(
            quest_edits={"q1": {"task_id": "q1", "x": "__BIGINT__"}})
        status, payload = self._post_raw(raw)
        self.assertEqual(status, 400, payload)
        data = json.loads(payload)
        self.assertFalse(data.get("ok"))
        self.assertEqual(data.get("code"), "INVALID_AUTOSAVE_PAYLOAD")
        self.assertEqual(self._state_file().read_bytes(), before)

    def test_valid_finite_values_still_persist_and_round_trip(self):
        self._seed_valid()
        big = 1e308
        status, payload = self._post({
            "project": "default",
            "active_level": "l01_escape",
            "placed_objects": [],
            "quest_edits": {"q1": {"task_id": "q1", "x": big,
                                   "label": "finite"}},
            "dialog_edits": {},
            "graphs": {},
        })
        self.assertEqual(status, 200, payload)
        self.assertTrue(json.loads(payload)["ok"])
        disk = _strict_json(self._state_file().read_text(encoding="utf-8"))
        self.assertEqual(disk["quest_edits"]["q1"]["x"], big)
        # GET /api/autosave stays strict-JSON parseable (browser contract).
        status, _ctype, body = server.dispatch_inprocess_request(
            "GET", "/api/autosave?project=default")
        self.assertEqual(status, 200, body)
        strict = _strict_json(body.decode("utf-8"))
        self.assertTrue(strict["ok"])
        self.assertEqual(strict["state"]["quest_edits"]["q1"]["x"], big)

    def test_nan_and_infinity_tokens_are_never_persisted(self):
        self._seed_valid()
        before = self._state_file().read_bytes()
        for token in ("NaN", "Infinity", "-Infinity"):
            with self.subTest(token=token):
                raw = ('{"project":"default","active_level":"l01_escape",'
                       '"placed_objects":[],'
                       f'"quest_edits":{{"q1":{{"task_id":"q1","x":{token}}}}},'
                       '"dialog_edits":{},"graphs":{}}')
                status, payload = self._post_raw(raw)
                self.assertEqual(status, 400, payload)
                self.assertEqual(self._state_file().read_bytes(), before)

    def test_valid_large_int_and_finite_float_round_trip(self):
        self._seed_valid()
        status, payload = self._post({
            "project": "default",
            "active_level": "l01_escape",
            "placed_objects": [],
            "quest_edits": {"q1": {"task_id": "q1",
                                   "big_int": 10 ** 18,
                                   "ratio": 0.5}},
            "dialog_edits": {},
            "graphs": {},
        })
        self.assertEqual(status, 200, payload)
        disk = _strict_json(self._state_file().read_text(encoding="utf-8"))
        self.assertEqual(disk["quest_edits"]["q1"]["big_int"], 10 ** 18)
        self.assertEqual(disk["quest_edits"]["q1"]["ratio"], 0.5)