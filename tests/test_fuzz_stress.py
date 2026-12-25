"""Fuzz/stress hardening (Phase 1.6): deterministic mutation fixtures
for the LTX/XML/Lua parsers, repeated load/save cycles, and parallel
requests against a real server on 127.0.0.1 (isolated temp root)."""
import http.client
import json
import os
import pathlib
import random
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import quest_logic_service as quest  # noqa: E402
import spawn_catalog_service as spawn  # noqa: E402
import autosave_service as autosave  # noqa: E402
import v010_core_service as v010  # noqa: E402
import xray_typechecker_service as xray  # noqa: E402

MARKERS = [b"<!--", b"-->", b"--[[", b"]]", b"<dialog", b"</dialog>",
           b"#include \"", b"[section]:parent", b"<string id=\"",
           b"\x00\xff\xfe", b"[[[[", b"<!--" * 50, b"--[[" * 50]


def mutate(rng, data: bytes) -> bytes:
    data = bytearray(data)
    for _ in range(rng.randint(1, 12)):
        op = rng.randrange(4)
        if not data:
            break
        pos = rng.randrange(len(data))
        if op == 0:
            data[pos] = rng.randrange(256)
        elif op == 1:
            marker = rng.choice(MARKERS)
            data[pos:pos] = marker
        elif op == 2:
            del data[pos:pos + rng.randint(1, 40)]
        else:
            data[pos:pos] = data[pos:pos + rng.randint(1, 40)]
    if rng.random() < 0.2 and data:
        data = data[:rng.randrange(len(data))]
    return bytes(data)


LTX_SAMPLE = b"""#include "items.ltx"
[base]
visual = actors\\stalker.ogf
cost = 100
[child]:base
cost = 200
[quest_item]
inv_name = st_quest_item
"""
XML_SAMPLE = b"""<game_dialogs>
<dialog id="dlg_test"><phrase id="0"><text>st_hello</text><next>1</next></phrase>
<phrase id="1"><text>st_bye</text></phrase></dialog>
<!-- comment -->
<string id="st_hello"><text>Hello</text></string>
</game_dialogs>
"""
LUA_SAMPLE = b"""--[[ block comment ]]
function on_specific_character_dialog_list(npc, dialog_list)
  dialog_list:add("dlg_test")
  local s = [[long string]]
  -- line comment
end
"""


class TestParserMutationFuzz(unittest.TestCase):
    def test_mutated_inputs_never_crash_or_hang(self):
        rng = random.Random(20261220)
        start = time.monotonic()
        with tempfile.TemporaryDirectory() as td:
            td = pathlib.Path(td)
            cfg = td / "configs"
            (cfg / "gameplay").mkdir(parents=True)
            (cfg / "items.ltx").write_bytes(LTX_SAMPLE)
            for i in range(120):
                (cfg / "system.ltx").write_bytes(mutate(rng, LTX_SAMPLE))
                resolved, _p, _s = spawn._parse_all_ltx_configs(cfg)
                self.assertIsInstance(resolved, dict)
            for i in range(120):
                (cfg / "gameplay" / "dialogs_fuzz.xml").write_bytes(
                    mutate(rng, XML_SAMPLE))
                with mock.patch.object(quest, "CONFIGS", cfg):
                    self.assertIsInstance(quest.list_all_dialogs(), list)
                    graph = quest.get_dialog_graph("dlg_test")
                    self.assertIn("ok", graph)
                ids, missing = xray._collect_dialogs_from_xml_with_includes(
                    cfg / "gameplay" / "dialogs_fuzz.xml", cfg)
                self.assertIsInstance(ids, set)
                self.assertIsInstance(missing, list)
            for i in range(200):
                code = mutate(rng, LUA_SAMPLE).decode("cp1251", "ignore")
                self.assertIsInstance(xray._strip_lua_comments(code), str)
                self.assertIsInstance(
                    xray._strip_lua_comments_and_strings(code), str)
        self.assertLess(time.monotonic() - start, 20.0)


class TestRepeatedLoadSave(unittest.TestCase):
    def test_place_move_undo_redo_autosave_cycles(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            state = {
                "project": "default", "active_level": "l01_escape",
                "active_campaign": "tm_escape.ltx",
                "active_dialog": "inf_trader_buy_transitions",
                "placed_objects": [], "quest_edits": {},
                "dialog_edits": {}, "updated_at": "",
            }
            undo_stack, redo_stack = [], []
            with mock.patch.object(autosave, "PROJECTS_DIR", root / "projects"), \
                    mock.patch.object(v010, "PROJECTS_DIR", root / "projects"), \
                    mock.patch.object(v010, "CURRENT_STATE", state), \
                    mock.patch.object(autosave, "CURRENT_STATE", state), \
                    mock.patch.object(v010, "UNDO_STACK", undo_stack), \
                    mock.patch.object(autosave, "UNDO_STACK", undo_stack), \
                    mock.patch.object(v010, "REDO_STACK", redo_stack), \
                    mock.patch.object(autosave, "REDO_STACK", redo_stack):
                for cycle in range(50):
                    res = v010.handle_placement_action({
                        "op": "place", "level": "l01_escape",
                        "section": "quest_case_01", "x": cycle, "y": 0, "z": cycle,
                    })
                    self.assertTrue(res["ok"], res)
                    obj_id = res["object"]["id"]
                    res = v010.handle_placement_action({
                        "op": "update", "id": obj_id, "level": "l01_escape",
                        "x": cycle + 0.5, "y": 1, "z": cycle, "rot_y": 45,
                    })
                    self.assertTrue(res["ok"] and res["changed"], res)
                    self.assertTrue(v010.perform_undo()["ok"])
                    self.assertTrue(v010.perform_redo()["ok"])
                self.assertEqual(len(state["placed_objects"]), 50)
                ids = [o["id"] for o in state["placed_objects"]]
                self.assertEqual(len(set(ids)), 50)
                # Backend undo stack stays bounded.
                self.assertLessEqual(len(v010.UNDO_STACK), 60)
                # Autosave round-trip: persisted state reloads identically.
                v010._persist_autosave()
                loaded = v010.load_autosave_state("default")
                self.assertEqual(len(loaded["placed_objects"]), 50)
                self.assertEqual(
                    [o["id"] for o in loaded["placed_objects"]], ids)


def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _minimal_level_ai_bytes():
    """Tiny valid level.ai (v13, rec_size 25) for hermetic placement stress."""
    import struct
    nodes = [(2, 3, 0x8000), (8, 8, 0x4000)]
    header = struct.pack(
        "<IIffffffff", 13, len(nodes), 1.0, 10.0,
        0.0, 0.0, 0.0, 10.0, 10.0, 10.0)
    header = header.ljust(56, b"\x00")
    body = b""
    for row, col, packed_y in nodes:
        rec = bytearray(25)
        packed_xz = row * 11 + col
        struct.pack_into("<I", rec, 19, packed_xz)
        struct.pack_into("<H", rec, 23, packed_y)
        body += bytes(rec)
    return header + body


class TestParallelRequests(unittest.TestCase):
    def test_parallel_placement_and_reads(self):
        port = _free_port()
        token = "fuzz-stress-token"
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            for name in ("frontend", "index", "config"):
                try:
                    (root / name).symlink_to(ROOT / name, target_is_directory=True)
                except (OSError, NotImplementedError):
                    self.skipTest("symlinks unavailable")
            (root / "projects").mkdir()
            lvl_dir = root / ".studio_cache" / "vfs_mount" / "levels" / "l01_escape"
            lvl_dir.mkdir(parents=True, exist_ok=True)
            (lvl_dir / "level.ai").write_bytes(_minimal_level_ai_bytes())
            env = dict(os.environ,
                       ANOMALY_STUDIO_ROOT=str(root),
                       ANOMALY_STUDIO_PORT=str(port),
                       ANOMALY_STUDIO_TOKEN=token)
            env.pop("ANOMALY_STUDIO_QA", None)
            proc = subprocess.Popen(
                [sys.executable, str(ROOT / "backend" / "server.py")],
                cwd=ROOT, env=env,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                def req(method, path, body=None, retries=4):
                    last_err = None
                    for attempt in range(retries):
                        conn = None
                        try:
                            conn = http.client.HTTPConnection(
                                "127.0.0.1", port, timeout=15)
                            headers = {"X-Studio-Token": token}
                            payload = None
                            if body is not None:
                                payload = json.dumps(body)
                                headers["Content-Type"] = "application/json"
                            conn.request(method, path, body=payload, headers=headers)
                            resp = conn.getresponse()
                            data = resp.read()
                            return resp.status, json.loads(data or b"{}")
                        except OSError as err:
                            last_err = err
                            time.sleep(0.12 * (attempt + 1))
                        finally:
                            if conn is not None:
                                conn.close()
                    raise last_err

                deadline = time.monotonic() + 20
                while True:
                    try:
                        status, _ = req("GET", "/api/projects")
                        if status == 200:
                            break
                    except OSError:
                        pass
                    if time.monotonic() > deadline:
                        raise RuntimeError("server did not start")
                    time.sleep(0.1)

                def place(i):
                    return req("POST", "/api/placement/action", {
                        "op": "place", "level": "l01_escape",
                        "section": "quest_case_01",
                        "x": i, "y": 0, "z": i,
                    })

                def read(i):
                    if i % 2:
                        return req("GET", "/api/projects")
                    return req("POST", "/api/quests/validate_graph", {
                        "id": "g", "nodes": [{"id": "phr_0"}], "edges": [],
                    })

                with ThreadPoolExecutor(max_workers=16) as pool:
                    placed = list(pool.map(place, range(64)))
                    reads = list(pool.map(read, range(128)))
                self.assertTrue(all(st == 200 and d.get("ok") for st, d in placed),
                                placed[:3])
                ids = [d["object"]["id"] for _st, d in placed]
                self.assertEqual(len(set(ids)), 64)
                self.assertTrue(all(st == 200 for st, _d in reads), reads[:3])
                status, listing = req("POST", "/api/placement/action",
                                      {"op": "list", "level": "l01_escape"})
                self.assertEqual(status, 200)
                self.assertEqual(len(listing["objects"]), 64)
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()


if __name__ == "__main__":
    unittest.main()
