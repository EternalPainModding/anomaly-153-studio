#!/usr/bin/env python3
"""
B3 adversarial edge-case tests: duplicate ZIP entries and undo/redo
boundaries (empty stacks, caps, redo clearing, deep-copy isolation,
project-switch isolation, concurrency).

The ZIP tests use a real archive written to a temp directory; the undo
tests exercise the live autosave state machine with persistence
disabled so the assertions are about state transitions, not disk I/O.
"""
from __future__ import annotations

import copy
import json
import pathlib
import sys
import tempfile
import threading
import unittest
import zipfile
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT))

import autosave_service as asvc  # noqa: E402
import export_collector  # noqa: E402
import export_bundle  # noqa: E402
import project_service  # noqa: E402
import quest_logic_service  # noqa: E402
import project_scope  # noqa: E402
from zip_entries import (  # noqa: E402
    ZipEntryCollisionError,
    ZipEntryError,
    build_zip_entries,
    normalize_zip_entry_name,
)
from b3_support import IsolatedProjectTestCase  # noqa: E402


def _bundle_report() -> dict:
    return {
        "ok": True,
        "errors": [],
        "warnings": [],
        "written_files": [],
        "spawn_override_count": 0,
        "quest_item_count": 0,
    }


def _collector_payload(gamedata_files: dict[str, bytes]) -> dict:
    return {
        "ok": True,
        "errors": [],
        "warnings": [],
        "gamedata_files": gamedata_files,
        "tasks_ltx_rel": "configs/misc/task/tm_anomaly_studio_custom.ltx",
    }


def _run_export(
    root: pathlib.Path,
    index: pathlib.Path,
    *,
    mod_name: str,
    gamedata_files: dict[str, bytes],
    compiled_ltx: str | None = None,
) -> dict:
    fake_collector = _collector_payload(gamedata_files)
    payload = {
        "mod_name": mod_name,
        "version": "1.0.0",
        "author": "B3 Tester",
        "description": "duplicate-entry adversarial test",
    }
    if compiled_ltx is not None:
        payload["compiled_ltx"] = compiled_ltx
    with mock.patch.object(quest_logic_service, "ROOT", root), \
         mock.patch.object(quest_logic_service, "INDEX_DIR", index), \
         mock.patch.object(project_scope, "active_project_id",
                          return_value="default"), \
         mock.patch.object(export_collector,
                          "collect_project_export_payload",
                          return_value=fake_collector), \
         mock.patch.object(export_bundle,
                           "bundle_into_gamedata",
                           side_effect=lambda *a, **k: _bundle_report()), \
         mock.patch.object(export_bundle,
                           "reference_validation",
                           return_value={"ok": True, "errors": [], "warnings": []}):
        return quest_logic_service.build_moddb_addon_zip(payload)


class TestDuplicateZipEntryGuards(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name) / "root"
        self.index = pathlib.Path(self._tmp.name) / "index"
        self.root.mkdir()
        self.index.mkdir()

    def _assert_single_copy(self, res: dict, arc: str, expected: bytes):
        self.assertTrue(res.get("ok"), msg=res)
        zip_path = pathlib.Path(res["zip_path"])
        with zipfile.ZipFile(zip_path) as zf:
            names = zf.namelist()
            self.assertEqual(len(names), len(set(names)),
                             f"duplicate members: {names}")
            self.assertEqual(sorted(names), sorted(set(names)))
            self.assertIn(arc, names)
            self.assertEqual(zf.read(arc), expected)
        self.assertEqual(len(res["included_files"]),
                         len(set(res["included_files"])))
        self.assertEqual(res["included_files"], names)

    def test_generated_task_ltx_collision_with_custom_block_keeps_custom_content(self):
        """Regression: mod_name 'Anomaly Studio Custom' makes the collector
        generate the same arc as the custom LTX block; the old code wrote
        both members and silently let the generated copy win."""
        arc = "gamedata/configs/misc/task/tm_anomaly_studio_custom.ltx"
        collector_arc = "configs/misc/task/tm_anomaly_studio_custom.ltx"
        res = _run_export(
            self.root,
            self.index,
            mod_name="Anomaly Studio Custom",
            gamedata_files={collector_arc: b"GENERATED_TASK_LTX\n"},
            compiled_ltx="[custom_quest]\nx = 1\n",
        )
        self.assertTrue(res.get("ok"), msg=res)
        zip_path = pathlib.Path(res["zip_path"])
        with zipfile.ZipFile(zip_path) as zf:
            names = zf.namelist()
            self.assertEqual(len(names), len(set(names)), names)
            self.assertIn(arc, names)
            self.assertNotIn(b"GENERATED_TASK_LTX", zf.read(arc))
            self.assertIn(b"[custom_quest]", zf.read(arc))
        self.assertEqual(len(res["included_files"]),
                         len(set(res["included_files"])))
        self.assertTrue(any("overrides generated entry" in w
                           for w in res.get("warnings", [])))

    def test_explicit_file_overrides_generated_entry_with_same_arc(self):
        arc = "gamedata/levels/l99_custom_valley/level.cform"
        collector_arc = "levels/l99_custom_valley/level.cform"
        custom = b"// explicit custom landscape\n"
        (self.index / "custom_landscapes" / "l99_custom_valley").mkdir(
            parents=True)
        (self.index / "custom_landscapes" / "l99_custom_valley" / "level.cform"
         ).write_bytes(custom)
        res = _run_export(
            self.root,
            self.index,
            mod_name="Explicit_Wins",
            gamedata_files={collector_arc: b"GENERATED_LEVEL\n"},
        )
        self._assert_single_copy(res, arc, custom)
        self.assertTrue(any("overrides generated entry" in w
                           for w in res.get("warnings", [])))

    def test_zip_helper_rejects_non_string_names_and_unknown_mode(self):
        with self.assertRaises(ZipEntryError):
            build_zip_entries([(None, b"x")])  # type: ignore[list-item]
        with self.assertRaises(ValueError):
            build_zip_entries([], on_duplicate="replace")

    def test_export_fails_closed_on_duplicate_generated_member(self):
        # The scoped string table and a collector entry with the same
        # archive member must fail before writing, not silently emit a
        # duplicate (zipfile would keep both and resolve arbitrarily).
        sid = "st_anomaly_studio_custom.xml"
        overrides = {
            "tasks": {},
            "strings": {sid: {"eng": "hello", "rus": "привет"}},
            "string_projects": {sid: "default"},
        }
        (self.index / "quests_custom_overrides.json").write_text(
            json.dumps(overrides), encoding="utf-8")
        res = _run_export(
            self.root,
            self.index,
            mod_name="Generated_Duplicate",
            gamedata_files={
                "configs/text/eng/st_anomaly_studio_custom.xml": b"GENERATED\n",
            },
        )
        self.assertFalse(res.get("ok"), msg=res)
        self.assertEqual(res.get("code"), "ZIP_ENTRY_COLLISION")
        self.assertIn("duplicate archive entries", res.get("error", ""))

    def test_zip_helper_rejects_duplicates_by_default(self):
        with self.assertRaises(ZipEntryCollisionError):
            build_zip_entries([("a.txt", b"1"), ("a.txt", b"2")])
        with self.assertRaises(ZipEntryCollisionError):
            build_zip_entries([("dir/a.txt", b"1"), ("./dir/a.txt", b"2")])

    def test_zip_helper_last_duplicate_is_deterministic(self):
        result = build_zip_entries(
            [("dir/a.txt", b"first"), ("dir/a.txt", b"second")],
            on_duplicate="last",
        )
        self.assertEqual(result, [("dir/a.txt", b"second")])

    def test_zip_helper_normalizes_and_rejects_unsafe_names(self):
        self.assertEqual(
            normalize_zip_entry_name("dir/./sub//file.txt"),
            "dir/sub/file.txt",
        )
        for bad in ("", ".", "..", "/abs.txt", "C:\\win.txt",
                    "a\x00b.txt", "../evil.txt", "a/../../evil.txt"):
            with self.subTest(bad=bad):
                with self.assertRaises(Exception):
                    normalize_zip_entry_name(bad)
        with self.assertRaises(Exception):
            build_zip_entries([("ok.txt", "not bytes")])  # type: ignore[arg-type]


class _UndoTestCase(IsolatedProjectTestCase):
    def setUp(self):
        super().setUp()
        self._persist_patch = mock.patch.object(asvc, "_persist_autosave")
        self._persist_patch.start()
        self.addCleanup(self._persist_patch.stop)
        self._patch_projects = mock.patch.object(
            asvc, "PROJECTS_DIR", self.root / "projects")
        self._patch_projects.start()
        self.addCleanup(self._patch_projects.stop)
        self._reset()

    def _reset(self):
        asvc.CURRENT_STATE.clear()
        asvc.CURRENT_STATE.update(copy.deepcopy(asvc._default_state("default")))
        asvc.UNDO_STACK.clear()
        asvc.REDO_STACK.clear()
        asvc._PROJECT_GENERATION = 0

    def _push_mutate(self, action: str, value):
        asvc.push_undo_snapshot(action)
        asvc.CURRENT_STATE["counter"] = value


class TestUndoRedoBoundaries(_UndoTestCase):
    def test_empty_undo_and_redo_are_honest_no_ops(self):
        state_before = copy.deepcopy(asvc.CURRENT_STATE)
        undo = asvc.perform_undo()
        self.assertFalse(undo["ok"])
        self.assertEqual(undo["message_en"], "Nothing to undo.")
        self.assertEqual(undo["undo_count"], 0)
        self.assertEqual(undo["redo_count"], 0)
        self.assertEqual(asvc.CURRENT_STATE, state_before)

        redo = asvc.perform_redo()
        self.assertFalse(redo["ok"])
        self.assertEqual(redo["message_en"], "Nothing to redo.")
        self.assertEqual(redo["undo_count"], 0)
        self.assertEqual(redo["redo_count"], 0)
        self.assertEqual(asvc.CURRENT_STATE, state_before)

    def test_undo_redo_round_trip_at_the_one_entry_boundary(self):
        asvc.CURRENT_STATE["counter"] = 0
        self._push_mutate("first", 1)
        self._push_mutate("second", 2)
        self.assertEqual(len(asvc.UNDO_STACK), 2)

        first_undo = asvc.perform_undo()
        self.assertTrue(first_undo["ok"])
        self.assertEqual(first_undo["action_en"], "second")
        self.assertEqual(asvc.CURRENT_STATE["counter"], 1)
        self.assertEqual((len(asvc.UNDO_STACK), len(asvc.REDO_STACK)), (1, 1))

        last_undo = asvc.perform_undo()
        self.assertTrue(last_undo["ok"])
        self.assertEqual(last_undo["action_en"], "first")
        self.assertEqual(asvc.CURRENT_STATE["counter"], 0)
        self.assertEqual((len(asvc.UNDO_STACK), len(asvc.REDO_STACK)), (0, 2))

        # Undo is exhausted: the next one is a honest no-op, not a crash.
        exhausted = asvc.perform_undo()
        self.assertFalse(exhausted["ok"])
        self.assertEqual(exhausted["message_en"], "Nothing to undo.")
        self.assertEqual(asvc.CURRENT_STATE["counter"], 0)

        self.assertTrue(asvc.perform_redo()["ok"])
        self.assertEqual(asvc.CURRENT_STATE["counter"], 1)
        self.assertTrue(asvc.perform_redo()["ok"])
        self.assertEqual(asvc.CURRENT_STATE["counter"], 2)
        self.assertEqual((len(asvc.UNDO_STACK), len(asvc.REDO_STACK)), (2, 0))

    def test_new_action_after_undo_clears_redo_stack(self):
        self._push_mutate("a", 1)
        self._push_mutate("b", 2)
        self.assertTrue(asvc.perform_undo()["ok"])
        self.assertEqual(len(asvc.REDO_STACK), 1)
        self._push_mutate("c", 3)
        self.assertEqual(len(asvc.UNDO_STACK), 2)
        self.assertEqual(len(asvc.REDO_STACK), 0)
        redo_after_new = asvc.perform_redo()
        self.assertFalse(redo_after_new["ok"])
        self.assertEqual(redo_after_new["message_en"], "Nothing to redo.")

    def test_undo_cap_keeps_newest_sixty_and_drops_oldest(self):
        for i in range(70):
            self._push_mutate(f"snapshot {i}", i)
        self.assertEqual(len(asvc.UNDO_STACK), 60)
        self.assertEqual(asvc.UNDO_STACK[0]["action_en"], "snapshot 10")
        self.assertEqual(asvc.UNDO_STACK[-1]["action_en"], "snapshot 69")
        self.assertEqual(len(asvc.REDO_STACK), 0)
        # The oldest retained entry still restores the state from its time.
        self.assertTrue(asvc.perform_undo()["ok"])
        self.assertEqual(asvc.CURRENT_STATE["counter"], 68)
        self.assertEqual(len(asvc.UNDO_STACK), 59)

    def test_push_snapshots_a_deep_copy_not_an_alias(self):
        asvc.CURRENT_STATE["placed_objects"] = [{"id": "original"}]
        asvc.push_undo_snapshot("place")
        asvc.CURRENT_STATE["placed_objects"].append({"id": "mutated"})
        self.assertEqual(len(asvc.UNDO_STACK[-1]["state"]["placed_objects"]), 1)
        self.assertEqual(asvc.UNDO_STACK[-1]["state"]["placed_objects"][0]["id"],
                         "original")
        self.assertTrue(asvc.perform_undo()["ok"])
        self.assertEqual([o["id"] for o in asvc.CURRENT_STATE["placed_objects"]],
                         ["original"])

    def test_redo_state_is_isolated_from_later_mutations(self):
        self._push_mutate("a", 1)
        self._push_mutate("b", 2)
        self.assertTrue(asvc.perform_undo()["ok"])  # counter 1, redo holds counter 2
        self.assertEqual(asvc.REDO_STACK[-1]["state"]["counter"], 2)
        asvc.CURRENT_STATE["counter"] = 999
        self.assertTrue(asvc.perform_redo()["ok"])
        self.assertEqual(asvc.CURRENT_STATE["counter"], 2)
        self.assertEqual(asvc.UNDO_STACK[-1]["state"]["counter"], 999)

    def test_redo_after_full_undo_never_exceeds_the_undo_cap(self):
        # 70 pushes -> 60-entry undo cap; undo everything (redo holds
        # 60), then redo everything.  The undo timeline must stay at
        # exactly 60 and restore the newest state (counter 69).
        for i in range(70):
            self._push_mutate(f"snapshot {i}", i)
        self.assertEqual(len(asvc.UNDO_STACK), 60)
        while asvc.UNDO_STACK:
            self.assertTrue(asvc.perform_undo()["ok"])
        self.assertEqual(len(asvc.UNDO_STACK), 0)
        self.assertEqual(len(asvc.REDO_STACK), 60)
        while asvc.REDO_STACK:
            self.assertTrue(asvc.perform_redo()["ok"])
        self.assertEqual(len(asvc.UNDO_STACK), 60)
        self.assertEqual(len(asvc.REDO_STACK), 0)
        self.assertEqual(asvc.CURRENT_STATE["counter"], 69)

    def test_redo_churn_keeps_both_stacks_bounded(self):
        # Repeated undo/redo churn near the cap must not let either
        # stack grow past the documented bound or lose the newest
        # state.
        for i in range(70):
            self._push_mutate(f"snapshot {i}", i)
        for _ in range(25):
            self.assertTrue(asvc.perform_undo()["ok"])
        for _ in range(25):
            self.assertTrue(asvc.perform_redo()["ok"])
        self.assertEqual(len(asvc.UNDO_STACK), 60)
        self.assertEqual(len(asvc.REDO_STACK), 0)
        self.assertEqual(asvc.CURRENT_STATE["counter"], 69)

    def test_project_switch_clears_undo_and_redo_stacks(self):
        self.assertTrue(project_service.create_project(
            {"project_id": "alpha", "switch_to": False})["ok"])
        self.assertTrue(project_service.create_project(
            {"project_id": "beta", "switch_to": False})["ok"])
        self.assertTrue(project_service.switch_project(
            {"project_id": "alpha"})["ok"])

        asvc.CURRENT_STATE["placed_objects"] = [{"id": "a1"}]
        asvc.push_undo_snapshot("alpha edit")
        asvc.CURRENT_STATE["placed_objects"] = []
        self.assertTrue(asvc.perform_undo()["ok"])
        self.assertEqual(len(asvc.REDO_STACK), 1)

        before_generation = asvc.get_project_generation()
        switched = project_service.switch_project({"project_id": "beta"})
        self.assertTrue(switched["ok"], switched)
        self.assertGreater(asvc.get_project_generation(), before_generation)
        self.assertEqual(len(asvc.UNDO_STACK), 0)
        self.assertEqual(len(asvc.REDO_STACK), 0)
        self.assertEqual(asvc.CURRENT_STATE["project"], "beta")

    def test_concurrent_undo_batch_is_serialized_and_exactly_once(self):
        asvc.CURRENT_STATE["counter"] = 0
        for i in range(20):
            self._push_mutate(f"step {i}", i + 1)
        self.assertEqual(len(asvc.UNDO_STACK), 20)
        self.assertEqual(asvc.CURRENT_STATE["counter"], 20)

        results: list[dict] = []
        lock = threading.Lock()
        barrier = threading.Barrier(20)

        def worker():
            barrier.wait()
            result = asvc.perform_undo()
            with lock:
                results.append(result)

        threads = [threading.Thread(target=worker) for _ in range(20)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        self.assertEqual(len(results), 20)
        self.assertTrue(all(r["ok"] for r in results),
                        [r for r in results if not r["ok"]])
        self.assertEqual(len(asvc.UNDO_STACK), 0)
        self.assertEqual(len(asvc.REDO_STACK), 20)
        self.assertEqual(asvc.CURRENT_STATE["counter"], 0)

        redo_results: list[dict] = []
        redo_lock = threading.Lock()
        redo_barrier = threading.Barrier(20)

        def redo_worker():
            redo_barrier.wait()
            result = asvc.perform_redo()
            with redo_lock:
                redo_results.append(result)

        threads = [threading.Thread(target=redo_worker) for _ in range(20)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        self.assertEqual(len(redo_results), 20)
        self.assertTrue(all(r["ok"] for r in redo_results),
                        [r for r in redo_results if not r["ok"]])
        self.assertEqual(len(asvc.UNDO_STACK), 20)
        self.assertEqual(len(asvc.REDO_STACK), 0)
        self.assertEqual(asvc.CURRENT_STATE["counter"], 20)


if __name__ == "__main__":
    unittest.main()