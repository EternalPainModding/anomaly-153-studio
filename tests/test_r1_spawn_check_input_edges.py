#!/usr/bin/env python3
"""
R1 bug hunt: malformed/edge input and corrupt state in the Spawn & Load
Check must produce structured failures, never a 500 / traceback.

Bugs proven here (before the fix, each case raised and the route returned
HTTP 500):

1. Non-string ``level`` / ``campaign`` / ``dialog`` in the POST body
   (int, float, bool, list, dict, NaN/Infinity) crashed the check with
   TypeError: a non-string level was used in ``root / level`` and a
   non-string campaign/dialog was used as a dict key.
2. Corrupt ``placed_objects`` (not a list of objects, or containing
   non-objects) crashed the check with AttributeError/TypeError.
3. A malformed dialog graph returned by the quest logic layer (graph not an
   object, nodes/edges not lists, non-object node/edge, edge missing
   "to") crashed the check with AttributeError/TypeError/KeyError.

All cases must return ``ok: false`` with a stable code (``INVALID_INPUT``
for bad request payload, ``INVALID_STATE`` for corrupt autosave state) and
HTTP 400 for the request-level cases.
"""
from __future__ import annotations

import copy
import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

import autosave_service as asvc  # noqa: E402
import console_log as cl  # noqa: E402
import routes.export_preflight as export_preflight  # noqa: E402
import server  # noqa: E402
import spawn_check_service as scs  # noqa: E402
import v010_core_service as v010  # noqa: E402


class _FakeEntry:
    def __init__(self, vfs_path: str, size_real: int = 0):
        self.vfs_path = vfs_path
        self.size_real = size_real


class _FakeVfs:
    def __init__(self, entries=None, total_archives=2):
        self.entries = dict(entries or {})
        self.total_archives = total_archives
        self.anomaly_path = "/fake/anomaly"

    def exists(self, vfs_path: str) -> bool:
        return vfs_path in self.entries


_UNSET = object()


class _QuestModStub:
    """Stub quest_logic_mod: parse_all_tm_tasks / get_dialog_graph.

    ``dialogs=None`` is now an explicit malformed-graph value; use the
    default (omit the argument) for the empty well-formed graph.
    """

    def __init__(self, campaigns=None, dialogs=_UNSET):
        self.campaigns = campaigns if campaigns is not None else {}
        self.dialogs = _UNSET if dialogs is _UNSET else dialogs

    def parse_all_tm_tasks(self):
        return {"campaigns": self.campaigns}

    def get_dialog_graph(self, dialog_id):
        if self.dialogs is _UNSET:
            return {"nodes": [], "edges": []}
        return self.dialogs


class _BadTaskMod:
    """Stub whose parse_all_tm_tasks returns an arbitrary (malformed) value."""

    def __init__(self, result, dialogs=None):
        self.result = result
        self.dialogs = dialogs if dialogs is not None else {"nodes": [], "edges": []}

    def parse_all_tm_tasks(self):
        return self.result

    def get_dialog_graph(self, dialog_id):
        return self.dialogs


def _reset_state() -> None:
    asvc.CURRENT_STATE.clear()
    asvc.CURRENT_STATE.update(copy.deepcopy(asvc._default_state("default")))
    asvc.UNDO_STACK.clear()
    asvc.REDO_STACK.clear()
    asvc._PROJECT_GENERATION = 0
    cl.CONSOLE_LOGS.clear()
    cl._LOG_SEQ = 0


class NonStringInputTests(unittest.TestCase):
    """Bad request payload: structured 400/INVALID_INPUT, no exception."""

    def setUp(self):
        _reset_state()
        self._tmpdir = tempfile.TemporaryDirectory()
        self._proj_patch = mock.patch.object(
            asvc, "PROJECTS_DIR", pathlib.Path(self._tmpdir.name))
        self._proj_patch.start()
        self._vfs_patch = mock.patch.object(scs.db0_vfs, "get_global_vfs")
        self._vfs_mock = self._vfs_patch.start()
        entries = {f"file_{i}.ltx": _FakeEntry(f"file_{i}.ltx") for i in range(2000)}
        entries.update({
            "levels/l01_escape/level.cform": _FakeEntry("x", 1),
            "levels/l01_escape/level.ai": _FakeEntry("x", 1),
        })
        self._vfs_mock.return_value = _FakeVfs(entries=entries)

    def tearDown(self):
        self._vfs_patch.stop()
        self._proj_patch.stop()
        self._tmpdir.cleanup()

    def _call(self, payload):
        return scs.run_spawn_and_load_check(
            payload, quest_logic_mod=None, state=asvc.CURRENT_STATE)

    def test_non_string_level_is_rejected(self):
        for bad in (123, 1.5, True, False, ["l01_escape"], {"x": 1}, float("nan")):
            with self.subTest(level=bad):
                res = self._call({"level": bad})
                self.assertFalse(res["ok"])
                self.assertEqual(res.get("code"), "INVALID_INPUT")
                self.assertTrue(any(c["code"] == "INVALID_INPUT" for c in res["checks"]))

    def test_non_string_campaign_is_rejected(self):
        for bad in (123, ["tm_escape.ltx"], {"x": 1}, float("inf")):
            with self.subTest(campaign=bad):
                res = self._call({"campaign": bad})
                self.assertFalse(res["ok"])
                self.assertEqual(res.get("code"), "INVALID_INPUT")

    def test_non_string_dialog_is_rejected(self):
        for bad in (123, ["inf_trader_buy_transitions"], {"x": 1}, float("-inf")):
            with self.subTest(dialog=bad):
                res = self._call({"dialog": bad})
                self.assertFalse(res["ok"])
                self.assertEqual(res.get("code"), "INVALID_INPUT")

    def test_non_string_level_route_returns_400_not_500(self):
        for bad in (123, ["l01_escape"], {"x": 1}):
            with self.subTest(level=bad):
                raw = json.dumps({"level": bad}).encode("utf-8")
                status, _ctype, body = server.dispatch_inprocess_request(
                    "POST", "/api/spawn_load_check", raw)
                self.assertEqual(status, 400)
                parsed = json.loads(body)
                self.assertFalse(parsed["ok"])
                self.assertEqual(parsed["code"], "INVALID_INPUT")

    def test_non_string_campaign_dialog_route_returns_400(self):
        for payload in ({"campaign": ["tm_escape.ltx"]},
                        {"dialog": {"x": 1}}):
            with self.subTest(payload=payload):
                raw = json.dumps(payload).encode("utf-8")
                status, _ctype, body = server.dispatch_inprocess_request(
                    "POST", "/api/spawn_load_check", raw)
                self.assertEqual(status, 400)
                self.assertEqual(json.loads(body)["code"], "INVALID_INPUT")

    def test_empty_string_and_none_still_fall_back_to_active_state(self):
        # Intentional: omitted/None/empty string means "use the active
        # level/campaign/dialog"; only non-empty non-strings are invalid.
        res = self._call({"level": "", "campaign": None, "dialog": ""})
        self.assertTrue(res["ok"])
        self.assertEqual(res["level"], "l01_escape")
        self.assertEqual(res["campaign"], "tm_escape.ltx")
        self.assertEqual(res["dialog"], "inf_trader_buy_transitions")


class CorruptStateTests(unittest.TestCase):
    """Corrupt autosave state: structured INVALID_STATE, no exception."""

    def setUp(self):
        _reset_state()
        self._tmpdir = tempfile.TemporaryDirectory()
        self._proj_patch = mock.patch.object(
            asvc, "PROJECTS_DIR", pathlib.Path(self._tmpdir.name))
        self._proj_patch.start()
        self._vfs_patch = mock.patch.object(scs.db0_vfs, "get_global_vfs")
        self._vfs_mock = self._vfs_patch.start()
        self._vfs_mock.return_value = _FakeVfs(entries={
            "levels/l01_escape/level.cform": _FakeEntry("x", 1),
            "levels/l01_escape/level.ai": _FakeEntry("x", 1),
        })

    def tearDown(self):
        self._vfs_patch.stop()
        self._proj_patch.stop()
        self._tmpdir.cleanup()

    def _call(self, placed_objects):
        state = copy.deepcopy(asvc.CURRENT_STATE)
        state["placed_objects"] = placed_objects
        return scs.run_spawn_and_load_check(
            {"level": "l01_escape"}, quest_logic_mod=None, state=state)

    def test_non_list_placed_objects_is_rejected(self):
        for bad in ("not-a-list", 5, None, {"a": 1}):
            with self.subTest(placed_objects=bad):
                res = self._call(bad)
                self.assertFalse(res["ok"])
                self.assertEqual(res.get("code"), "INVALID_STATE")
                self.assertTrue(any(c["code"] == "INVALID_STATE" for c in res["checks"]))

    def test_non_object_entries_in_placed_objects_are_rejected(self):
        for bad in (["not-an-object", 42, None], [None], [42]):
            with self.subTest(placed_objects=bad):
                res = self._call(bad)
                self.assertFalse(res["ok"])
                self.assertEqual(res.get("code"), "INVALID_STATE")

    def test_corrupt_placed_objects_route_does_not_500(self):
        state = copy.deepcopy(asvc.CURRENT_STATE)
        state["placed_objects"] = ["not-an-object"]
        stub = _QuestModStub(campaigns={}, dialogs={"nodes": [], "edges": []})
        with mock.patch.object(v010, "CURRENT_STATE", state), \
                mock.patch.object(v010.db0_vfs, "get_global_vfs",
                                  return_value=self._vfs_mock.return_value), \
                mock.patch.object(export_preflight, "quest_logic_service", stub):
            status, _ctype, body = server.dispatch_inprocess_request(
                "POST", "/api/spawn_load_check", b"{}")
        self.assertEqual(status, 200)
        parsed = json.loads(body)
        self.assertFalse(parsed["ok"])
        self.assertEqual(parsed.get("code"), "INVALID_STATE")


class MalformedCampaignTests(unittest.TestCase):
    """Quest logic returns a malformed campaign table: FAIL, not a 500."""

    def setUp(self):
        _reset_state()
        self._tmpdir = tempfile.TemporaryDirectory()
        self._proj_patch = mock.patch.object(
            asvc, "PROJECTS_DIR", pathlib.Path(self._tmpdir.name))
        self._proj_patch.start()
        self._vfs_patch = mock.patch.object(scs.db0_vfs, "get_global_vfs")
        self._vfs_mock = self._vfs_patch.start()
        entries = {f"file_{i}.ltx": _FakeEntry(f"file_{i}.ltx") for i in range(2000)}
        entries.update({
            "levels/l01_escape/level.cform": _FakeEntry("x", 1),
            "levels/l01_escape/level.ai": _FakeEntry("x", 1),
        })
        self._vfs_mock.return_value = _FakeVfs(entries=entries)

    def tearDown(self):
        self._vfs_patch.stop()
        self._proj_patch.stop()
        self._tmpdir.cleanup()

    def _call(self, mod):
        state = copy.deepcopy(asvc.CURRENT_STATE)
        state["placed_objects"] = []
        return scs.run_spawn_and_load_check(
            {"campaign": "tm_escape.ltx"}, quest_logic_mod=mod, state=state)

    def _campaign_check(self, res):
        return [c for c in res["checks"] if c["code"] == "QUEST_CAMPAIGN_LTX"]

    def test_campaigns_table_not_an_object(self):
        res = self._call(_QuestModStub(campaigns=[]))
        self.assertFalse(res["ok"])
        self.assertEqual(self._campaign_check(res)[0]["status"], "FAIL")

    def test_campaign_entry_not_an_object(self):
        res = self._call(_QuestModStub(
            campaigns={"tm_escape.ltx": [1]}))
        self.assertFalse(res["ok"])
        self.assertEqual(self._campaign_check(res)[0]["status"], "FAIL")

    def test_campaign_count_not_a_number(self):
        res = self._call(_QuestModStub(campaigns={
            "tm_escape.ltx": {"count": "2", "tasks": []}}))
        self.assertFalse(res["ok"])
        self.assertEqual(self._campaign_check(res)[0]["status"], "FAIL")

    def test_tasks_not_a_list(self):
        res = self._call(_QuestModStub(campaigns={
            "tm_escape.ltx": {"count": 1, "tasks": "x"}}))
        self.assertFalse(res["ok"])
        self.assertEqual(self._campaign_check(res)[0]["status"], "FAIL")

    def test_task_not_an_object(self):
        res = self._call(_QuestModStub(campaigns={
            "tm_escape.ltx": {"count": 1, "tasks": [1]}}))
        self.assertFalse(res["ok"])
        self.assertEqual(self._campaign_check(res)[0]["status"], "FAIL")

    def test_parse_result_not_an_object(self):
        res = self._call(_BadTaskMod("x"))
        self.assertFalse(res["ok"])
        self.assertEqual(self._campaign_check(res)[0]["status"], "FAIL")

    def test_parse_raises_is_reported_not_raised(self):
        class _RaisingTaskMod(_QuestModStub):
            def parse_all_tm_tasks(self):
                raise RuntimeError("boom")
        res = self._call(_RaisingTaskMod())
        self.assertFalse(res["ok"])
        self.assertEqual(self._campaign_check(res)[0]["status"], "FAIL")

    def test_well_formed_campaign_still_passes(self):
        res = self._call(_QuestModStub(campaigns={
            "tm_escape.ltx": {"count": 2, "tasks": [
                {"id": "t1", "title_en": "A"},
                {"id": "t2", "title_en": "B"},
            ]}}))
        self.assertTrue(res["ok"])
        self.assertEqual(self._campaign_check(res)[0]["status"], "PASS")


class MalformedDialogGraphTests(unittest.TestCase):
    """Quest logic returns a malformed graph: FAIL, not a 500."""

    def setUp(self):
        _reset_state()
        self._tmpdir = tempfile.TemporaryDirectory()
        self._proj_patch = mock.patch.object(
            asvc, "PROJECTS_DIR", pathlib.Path(self._tmpdir.name))
        self._proj_patch.start()
        self._vfs_patch = mock.patch.object(scs.db0_vfs, "get_global_vfs")
        self._vfs_mock = self._vfs_patch.start()
        entries = {f"file_{i}.ltx": _FakeEntry(f"file_{i}.ltx") for i in range(2000)}
        entries.update({
            "levels/l01_escape/level.cform": _FakeEntry("x", 1),
            "levels/l01_escape/level.ai": _FakeEntry("x", 1),
        })
        self._vfs_mock.return_value = _FakeVfs(entries=entries)

    def tearDown(self):
        self._vfs_patch.stop()
        self._proj_patch.stop()
        self._tmpdir.cleanup()

    def _call(self, dialogs):
        state = copy.deepcopy(asvc.CURRENT_STATE)
        state["placed_objects"] = []
        return scs.run_spawn_and_load_check(
            {"dialog": "inf_trader_buy_transitions"},
            quest_logic_mod=_QuestModStub(campaigns={}, dialogs=dialogs),
            state=state)

    def _dialog_check(self, res):
        return [c for c in res["checks"] if c["code"] == "DIALOG_DAG_LINKS"]

    def test_dialog_graph_not_an_object(self):
        for bad in ("x", 5, None, [], ["x"]):
            with self.subTest(dialogs=bad):
                res = self._call(bad)
                self.assertFalse(res["ok"])
                d = self._dialog_check(res)
                self.assertEqual(len(d), 1)
                self.assertEqual(d[0]["status"], "FAIL")

    def test_nodes_not_a_list(self):
        for bad in (1, "x", {"id": 0}):
            with self.subTest(nodes=bad):
                res = self._call({"nodes": bad, "edges": []})
                self.assertFalse(res["ok"])
                self.assertEqual(self._dialog_check(res)[0]["status"], "FAIL")

    def test_node_not_an_object(self):
        res = self._call({"nodes": ["x"], "edges": []})
        self.assertFalse(res["ok"])
        self.assertEqual(self._dialog_check(res)[0]["status"], "FAIL")

    def test_edge_not_an_object_or_missing_to(self):
        for edges in (["x"], [{}], [{"to": 1}], [1]):
            with self.subTest(edges=edges):
                res = self._call({"nodes": [{"id": 0}], "edges": edges})
                self.assertFalse(res["ok"])
                self.assertEqual(self._dialog_check(res)[0]["status"], "FAIL")

    def test_well_formed_graph_still_passes(self):
        res = self._call({"nodes": [{"id": 0}, {"id": 1}],
                          "edges": [{"to": 1}, {"to": 0}]})
        self.assertTrue(res["ok"])
        self.assertEqual(self._dialog_check(res)[0]["status"], "PASS")

    def test_empty_graph_still_warns(self):
        res = self._call({"nodes": [], "edges": []})
        self.assertTrue(res["ok"])
        self.assertEqual(self._dialog_check(res)[0]["status"], "WARN")


if __name__ == "__main__":
    unittest.main()
