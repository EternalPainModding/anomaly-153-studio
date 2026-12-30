#!/usr/bin/env python3
"""R1 bug hunt: quest node saves must not persist non-finite JSON numbers.

Bug (proved before the fix): ``/api/quests/save`` and
``/api/quests/save_node`` merge every body field into the per-project
quest overrides and hand them to ``quest_save_write.write_persisted_state``.
That writer serializes with ``json.dumps(..., allow_nan=True)`` (the
default), so a body containing a valid JSON number that overflows to
infinity (``1e999`` -- Python parses it to ``inf``, JavaScript's
``JSON.parse`` also yields ``Infinity``) or a NaN literal was written
into ``index/quests_custom_overrides.json`` as the non-standard
``Infinity``/``NaN`` literals.  The HTTP call still returned 200
``ok: true``, so the corruption was silent and every strict JSON reader
(jq, Node, build scripts) would reject the project store.

Fix: reject the merged overrides before the first write with a typed
400 and leave the existing store byte-for-byte untouched (the pair-write
never starts).  The check lives in the shared writer so both save
endpoints are covered and no invalid JSON can be produced.

Hermetic: temp root/projects, no Anomaly install, no repo data.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

import project_scope  # noqa: E402
import project_service  # noqa: E402
import quest_logic_service  # noqa: E402
import server  # noqa: E402


def _post(path: str, payload: dict):
    raw = json.dumps(payload).encode("utf-8")
    return server.dispatch_inprocess_request("POST", path, raw)


def _post_raw(path: str, body: bytes):
    return server.dispatch_inprocess_request("POST", path, body)


_NONFINITE_SENTINEL = "__NONFINITE_NUMBER__"


def _save_with_raw_number(path: str, number_literal: str, task_id: str):
    """Post a body whose *number_literal* is the raw JSON token on the wire.

    json.dumps rewrites 1e999 as the non-standard Infinity token and NaN as
    NaN, so the overflow cases must hand the server the documented valid
    JSON literal (1e999) itself instead of a Python-only spelling.
    """
    payload = {
        "task_id" if path == "/api/quests/save" else "quest_id": task_id,
        "compiled_ltx": f"[{task_id}]\ntitle = probe\n",
        "strings_en": {"probe_title": "Probe"},
        "probe_number": _NONFINITE_SENTINEL,
    }
    body = json.dumps(payload).replace(f'"{_NONFINITE_SENTINEL}"', number_literal)
    return _post_raw(path, body.encode("utf-8"))


def _strict_json_loads(text: str):
    def reject(const):
        raise ValueError(f"non-standard JSON constant: {const}")
    return json.loads(text, parse_constant=reject)


class QuestSaveNonFiniteTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.index = root / "index"
        self.index.mkdir()
        self.projects = root / "projects"
        self.projects.mkdir()

        # A valid, project-tagged sentinel so the save has something to
        # merge into and the "unchanged on rejection" assertion is
        # meaningful.
        self.sentinel = {
            "tasks": {
                "keep": {
                    "task_id": "keep",
                    "compiled_ltx": "[keep]\ntitle = keep\n",
                    "_project": "p",
                }
            },
            "strings": {},
            "string_projects": {},
        }
        self.store = self.index / "quests_custom_overrides.json"
        self.store.write_text(
            json.dumps(self.sentinel), encoding="utf-8")

        patchers = [
            mock.patch.object(quest_logic_service, "ROOT", root),
            mock.patch.object(quest_logic_service, "INDEX_DIR", self.index),
            mock.patch.object(quest_logic_service, "CONFIGS", root / "configs"),
            mock.patch.object(project_service, "PROJECTS_DIR", self.projects),
            mock.patch.object(project_scope, "active_project_id",
                              return_value="p"),
        ]
        for patcher in patchers:
            patcher.start()
        self.addCleanup(lambda: [p.stop() for p in patchers])

    def _save(self, body: dict):
        return _post("/api/quests/save", body)

    def _assert_rejected_and_unchanged(self, status, raw, needle):
        data = json.loads(raw)
        self.assertEqual(
            status, 400,
            f"expected a structured 400 refusal, got {status}: {data}")
        self.assertFalse(data.get("ok"), data)
        self.assertIn(needle, str(data.get("error", "")).lower())
        # Nothing may have been written: the pair-write must not start.
        self.assertEqual(
            self.store.read_text(encoding="utf-8"),
            json.dumps(self.sentinel),
            "overrides store changed despite the refusal")
        _strict_json_loads(self.store.read_text(encoding="utf-8"))
        for lang in ("eng", "rus"):
            xml = (self.projects / "p" / "gamedata" / "configs" / "text"
                   / lang / "st_anomaly_studio_custom.xml")
            self.assertFalse(
                xml.exists(),
                f"string table {xml} was written despite the refusal")

    def test_save_endpoint_rejects_overflowing_json_number(self):
        # 1e999 is a valid JSON number literal (RFC 8259); Python parses it
        # to inf and the writer must refuse it instead of persisting the
        # non-standard Infinity token json.dumps would emit.
        status, _ctype, raw = _save_with_raw_number(
            "/api/quests/save", "1e999", "nonfinite_probe")
        self._assert_rejected_and_unchanged(
            status, raw, "non-finite")

    def test_save_node_endpoint_rejects_overflowing_json_number(self):
        status, _ctype, raw = _save_with_raw_number(
            "/api/quests/save_node", "1e999", "nonfinite_probe_node")
        self._assert_rejected_and_unchanged(
            status, raw, "non-finite")

    def test_save_endpoint_rejects_nan_literal(self):
        # NaN is not valid JSON but this parser accepts it; the writer must
        # refuse it rather than persist the NaN token.
        status, _ctype, raw = _save_with_raw_number(
            "/api/quests/save", "NaN", "nan_probe")
        self._assert_rejected_and_unchanged(status, raw, "non-finite")

    def test_valid_save_still_works(self):
        # Guard against over-eager rejection: a finite payload -- including a
        # large finite double -- must save and stay strict JSON.
        status, _ctype, raw = self._save({
            "task_id": "finite_probe",
            "compiled_ltx": "[finite_probe]\ntitle = probe\n",
            "strings_en": {"probe_title": "Probe"},
            "probe_number": 1.5,
            "probe_number_large": 1e308,
        })
        data = json.loads(raw)
        self.assertTrue(data.get("ok"), data)
        stored = _strict_json_loads(
            self.store.read_text(encoding="utf-8"))
        self.assertEqual(
            stored["tasks"]["finite_probe"]["probe_number"], 1.5)
        self.assertEqual(
            stored["tasks"]["finite_probe"]["probe_number_large"], 1e308)


if __name__ == "__main__":
    unittest.main()