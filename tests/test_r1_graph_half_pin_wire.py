"""R1 bug hunt: half-typed quest-graph wires must not be silently corrupted.

A wire with only one pin (``from_pin`` without ``to_pin``) is malformed
unless the present pin is on the correct side (an OUT pin on the from
side or an IN pin on the to side).  The old path persisted such a wire
by completing the missing side with the *same* polarity, so an input pin
on the from side became ``condition_in -> condition_in``; the graph was
reported saved but then failed to reload with CORRUPT_GRAPH_STATE.
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

import project_service  # noqa: E402
import settings_service  # noqa: E402
import v010_core_service as v010  # noqa: E402
from studio_autosave_testkit import patch_shared_autosave_globals  # noqa: E402


def _half_typed_payload(edge):
    return {
        "kind": "quest",
        "graph_id": "custom",
        "layout_mode": "serpentine",
        "nodes": [{"id": "t1", "x": 0, "y": 0}],
        "edges": [edge],
    }


class HalfTypedWireTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = pathlib.Path(self._tmp.name)

        def patch(module, name, value):
            old = getattr(module, name)
            setattr(module, name, value)
            self.addCleanup(setattr, module, name, old)

        patch(project_service, "PROJECTS_DIR", root / "projects")
        patch_shared_autosave_globals(patch, root)
        patch(settings_service, "PROJECTS_DIR", root / "projects")
        patch(settings_service, "SETTINGS_FILE",
              root / "config" / "studio_settings.local.json")
        patch(settings_service, "SETTINGS_TEMPLATE_FILE",
              root / "config" / "studio_settings.json")
        patch(settings_service, "ADDONS_INPUT_DIR", root / "addons_input")
        patch(settings_service, "EXPORTS_DIR", root / "exports")
        patch(settings_service, "ensure_dirs", lambda: None)
        patch(settings_service, "auto_detect_paths", lambda: {
            "anomaly_path": "", "mo2_path": "",
            "addons_input_path": "", "mods_output_path": "",
        })
        defaults = dict(settings_service.DEFAULT_SETTINGS)
        defaults["addons_input_path"] = str(root / "addons_input")
        defaults["mods_output_path"] = str(root / "exports")
        patch(settings_service, "DEFAULT_SETTINGS", defaults)

    def test_half_typed_input_pin_on_from_side_is_rejected(self):
        """A malformed wire must not be persisted as a corrupt graph.

        Before the fix this saved ok and stored
        ``from_pin=condition_in, to_pin=condition_in``, and the graph
        could not be reloaded (CORRUPT_GRAPH_STATE).  Now the save is
        refused with INVALID_GRAPH and nothing is written.
        """
        res = v010.save_graph_payload(_half_typed_payload({
            "from": "t1", "to": "t1", "from_pin": "condition_in",
        }))
        self.assertFalse(res.get("ok"), res)
        self.assertEqual(res.get("code"), "INVALID_GRAPH")
        self.assertTrue(res.get("problems"))
        self.assertTrue(any("half-typed" in p for p in res["problems"]), res)
        # Nothing was persisted, and a reload does not report a corrupt
        # graph for a graph that was never saved.
        self.assertNotIn("quest:custom",
                         v010.CURRENT_STATE.get("graphs") or {})
        reload_res = v010.load_graph_payload("quest", "custom")
        self.assertTrue(reload_res.get("ok"), reload_res)
        self.assertFalse(reload_res.get("found"), reload_res)

    def test_half_typed_output_pin_on_from_side_is_repaired(self):
        """The legitimate half-typed case still saves and reloads."""
        res = v010.save_graph_payload(_half_typed_payload({
            "from": "t1", "to": "t1", "from_pin": "condition_out",
        }))
        self.assertTrue(res.get("ok"), res)
        edge = res["graph"]["edges"][0]
        self.assertEqual(edge["from_pin"], "condition_out")
        self.assertEqual(edge["to_pin"], "condition_in")
        reload_res = v010.load_graph_payload("quest", "custom")
        self.assertTrue(reload_res.get("ok"), reload_res)
        self.assertEqual(reload_res["graph"]["edges"][0]["to_pin"],
                         "condition_in")

    def test_half_typed_input_pin_on_to_side_is_repaired(self):
        """Symmetric legitimate case: present IN pin on the to side."""
        res = v010.save_graph_payload(_half_typed_payload({
            "from": "t1", "to": "t1", "to_pin": "condition_in",
        }))
        self.assertTrue(res.get("ok"), res)
        edge = res["graph"]["edges"][0]
        self.assertEqual(edge["from_pin"], "condition_out")
        self.assertEqual(edge["to_pin"], "condition_in")
        reload_res = v010.load_graph_payload("quest", "custom")
        self.assertTrue(reload_res.get("ok"), reload_res)

    def test_route_rejects_half_typed_input_wire_and_writes_nothing(self):
        """End-to-end through POST /api/quests/graph (400, no persist)."""
        from server_live import dispatch_inprocess_request

        body = _half_typed_payload({
            "from": "t1", "to": "t1", "from_pin": "condition_in",
        })
        status, _ctype, raw = dispatch_inprocess_request(
            "POST", "/api/quests/graph",
            json.dumps(body).encode("utf-8"))
        self.assertEqual(status, 400, raw)
        payload = json.loads(raw)
        self.assertFalse(payload.get("ok"), payload)
        self.assertEqual(payload.get("code"), "INVALID_GRAPH")
        self.assertTrue(any("half-typed" in p
                            for p in payload.get("problems") or []), payload)
        self.assertNotIn("quest:custom",
                         v010.CURRENT_STATE.get("graphs") or {})


if __name__ == "__main__":
    unittest.main()