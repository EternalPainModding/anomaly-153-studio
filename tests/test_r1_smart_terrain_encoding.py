#!/usr/bin/env python3
"""R1: smart-terrain generation must not silently corrupt cp1251 text.

Bug: the gated writer (``backend/smart_terrain_write.py``) encoded the
generated LTX files with ``errors="replace"`` and still reported
``ok=True`` with ``written_files``.  A waypoint name (or spawn squad
list) containing a character cp1251 cannot represent (emoji, CJK, some
symbols) was silently rewritten as ``?`` on disk while the API returned
success.  The same silent-corruption class is refused everywhere else in
the studio (project Lua, quest items, dialog bundles, quest persistence,
settings import), so smart terrain must fail closed before any write.

The tests use a small synthetic level so they are hermetic and do not
depend on a mounted Anomaly install.  They fail on the current code:
the service returns 200/ok=True and the waypoints LTX contains ``?``.
"""
from __future__ import annotations

import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

import server  # noqa: E402
import smart_terrain_resolution as smart  # noqa: E402
import smart_terrain_write as sw  # noqa: E402

# Synthetic level: 10x10x10, cell 1.0, two nodes.
NODES = [(2, 3, 0x8000), (8, 8, 0x4000)]


def _make_level_ai(rec_size: int = 25, version: int = 13) -> bytes:
    header = struct.pack(
        "<IIffffffff", version, len(NODES), 1.0, 10.0,
        0.0, 0.0, 0.0, 10.0, 10.0, 10.0,
    ).ljust(56, b"\x00")
    body = b""
    for row, col, packed_y in NODES:
        rec = bytearray(rec_size)
        packed_xz = row * 11 + col
        if rec_size == 25:
            struct.pack_into("<I", rec, 19, packed_xz)
            struct.pack_into("<H", rec, 23, packed_y)
        else:
            off = rec_size - 5
            rec[off:off + 3] = packed_xz.to_bytes(3, "little")
            struct.pack_into("<H", rec, off + 3, packed_y)
        body += bytes(rec)
    return header + body


class SmartTerrainEncodingTests(unittest.TestCase):
    def setUp(self):
        self._old_ai = smart._LEVEL_AI_CACHE
        self._old_gvid = smart._GVID_CACHE
        smart._LEVEL_AI_CACHE = {"l01_escape": _make_level_ai()}
        smart._GVID_CACHE = {
            "l01_escape": [
                {"gvid": 100, "level": "l01_escape", "lvid": 0,
                 "local_pos": [2.0, 5.0, 3.0]},
                {"gvid": 101, "level": "l01_escape", "lvid": 1,
                 "local_pos": [8.0, 5.0, 8.0]},
            ]
        }
        self._tmp = tempfile.TemporaryDirectory(prefix="smart_encode_")
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        # Redirect the gated writer's allowlist and VFS mirror into the
        # temp dir so the test never writes into the real studio tree.
        self._old_root = sw.ROOT
        self._old_studio = sw.STUDIO_DIR
        self._old_unpacked = sw.UNPACKED_DIR
        sw.ROOT = self.tmp
        sw.STUDIO_DIR = self.tmp
        sw.UNPACKED_DIR = self.tmp / "vfs"
        self.addCleanup(self._restore_sw)

    def _restore_sw(self):
        sw.ROOT = self._old_root
        sw.STUDIO_DIR = self._old_studio
        sw.UNPACKED_DIR = self._old_unpacked
        smart._LEVEL_AI_CACHE = self._old_ai
        smart._GVID_CACHE = self._old_gvid

    def _post(self, payload):
        raw = json.dumps(payload).encode("utf-8")
        status, _ctype, raw_resp = server.dispatch_inprocess_request(
            "POST", "/api/map/generate_smart_terrain", raw)
        return status, json.loads(raw_resp)

    def _base(self, **overrides):
        payload = {
            "level_name": "l01_escape",
            "smart_name": "encode_probe",
            "output_dir": str(self.tmp / "out"),
            "write_files": True,
            "center_pos": [1.0, 1.0, 1.0],
            "waypoint_chains": [
                {"role": "patrol_walk",
                 "points": [
                     {"name": "wp_00", "position": [1.0, 1.0, 1.0]},
                     {"name": "wp_01", "position": [2.0, 1.0, 2.0]},
                 ]},
            ],
        }
        payload.update(overrides)
        return payload

    def test_uncp1251_waypoint_name_refuses_and_writes_nothing(self):
        # An emoji cannot be encoded in cp1251.  It must be a typed
        # refusal, not a silent "?" replacement with ok=True.
        out = self.tmp / "out"
        out.mkdir()
        status, data = self._post(self._base(
            waypoint_chains=[
                {"role": "patrol_walk",
                 "points": [
                     {"name": "wp_\U0001F600_00",
                      "position": [1.0, 1.0, 1.0]},
                     {"name": "wp_01", "position": [2.0, 1.0, 2.0]},
                 ]},
            ]))
        self.assertEqual(status, 400, data)
        self.assertFalse(data.get("ok"), data)
        self.assertEqual(
            data.get("code"), "STRING_ENCODING_NOT_REPRESENTABLE", data)
        self.assertEqual(data.get("written_files"), [], data)
        # Nothing may be written, not even a partial bundle or the VFS
        # mirror.
        self.assertEqual(list(out.rglob("*")), [],
                         "partial bundle was written before refusal")
        vfs = self.tmp / "vfs"
        self.assertEqual(
            list(vfs.rglob("*")) if vfs.exists() else [], [],
            "VFS mirror was written before refusal")

    def test_uncp1251_spawn_squads_refuses_and_writes_nothing(self):
        # Same class via the spawn squad list (written into the smart LTX).
        out = self.tmp / "out"
        out.mkdir()
        status, data = self._post(self._base(
            respawn_params="respawn@encode_probe",
            spawn_squads="stalker_sim_squad_novice, smiley_\U0001F600",
        ))
        self.assertEqual(status, 400, data)
        self.assertFalse(data.get("ok"), data)
        self.assertEqual(
            data.get("code"), "STRING_ENCODING_NOT_REPRESENTABLE", data)
        self.assertEqual(data.get("written_files"), [], data)
        self.assertEqual(list(out.rglob("*")), [], data)

    def test_write_failure_rolls_back_partial_bundle(self):
        # An I/O error on the second file used to propagate out of the
        # writer after the first file was already replaced (unhandled
        # 500, partial bundle).  The commit must restore every file it
        # created/replaced and return a typed rejection.
        import smart_terrain_commit as sc

        out = self.tmp / "out"
        smart_path = (out / "configs/scripts/l01_escape/smart/"
                      "encode_probe.ltx")
        smart_path.parent.mkdir(parents=True)
        original = b"ORIGINAL_SMART\r\n"
        smart_path.write_bytes(original)

        real_write = sc.atomic_write_bytes
        calls = {"n": 0}

        def flaky(path, data, **kwargs):
            calls["n"] += 1
            if calls["n"] == 2:
                raise OSError("disk full (simulated)")
            return real_write(path, data, **kwargs)

        sc.atomic_write_bytes = flaky
        self.addCleanup(setattr, sc, "atomic_write_bytes", real_write)

        status, data = self._post(self._base())
        self.assertEqual(status, 500, data)
        self.assertFalse(data.get("ok"), data)
        self.assertEqual(data.get("code"), "WRITE_FAILED", data)
        self.assertEqual(data.get("written_files"), [], data)
        self.assertEqual(
            smart_path.read_bytes(), original,
            "smart LTX was not restored after the failed commit")
        self.assertFalse(
            (out / "configs/scripts/l01_escape/"
             "encode_probe_logic.ltx").exists())
        self.assertFalse(
            (out / "configs/scripts/l01_escape/"
             "encode_probe_waypoints.ltx").exists())
        vfs = self.tmp / "vfs"
        self.assertEqual(
            list(vfs.rglob("*")) if vfs.exists() else [], [],
            "VFS mirror was written despite the failure")

    def test_cp1251_representable_text_still_writes(self):
        # Guard against over-refusal: Cyrillic is representable in
        # cp1251 and must round-trip exactly through the written files.
        out = self.tmp / "out"
        out.mkdir()
        name = "wp_разработчик_00"
        squads = "stalker_sim_squad_novice, сquad_разработчик"
        status, data = self._post(self._base(
            respawn_params="respawn@encode_probe",
            spawn_squads=squads,
            waypoint_chains=[
                {"role": "patrol_walk",
                 "points": [
                     {"name": name, "position": [1.0, 1.0, 1.0]},
                     {"name": "wp_01", "position": [2.0, 1.0, 2.0]},
                 ]},
            ],
        ))
        self.assertEqual(status, 200, data)
        self.assertTrue(data.get("ok"), data)
        smart_ltx = (out / "configs/scripts/l01_escape/smart/"
                     "encode_probe.ltx").read_bytes().decode("cp1251")
        waypoints_ltx = (out / "configs/scripts/l01_escape/"
                         "encode_probe_waypoints.ltx").read_bytes(
                             ).decode("cp1251")
        self.assertIn(squads, smart_ltx)
        self.assertIn(name, waypoints_ltx)


if __name__ == "__main__":
    unittest.main()