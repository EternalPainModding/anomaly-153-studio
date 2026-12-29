"""Behavioural tests for the station/campfire fixes in
``test_station_campfire_fix.py``.

The old file proved these invariants by grepping source text.  A grep can
stay green when the code behind the string is broken (wrong cache key,
wrong restore count, wrong budget order), so these tests execute the real
functions and assert on their results.

Covers:
* atlas disk-cache restore of honest missing-tile stats,
* atlas cache key including mount token and level source identity,
* static geometry budgeted before vegetation/LOD under the tile cap,
* cap-dropped geometry counted honestly in the stats/header.
"""
import contextlib
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import level_geom_atlas as atlas_mod  # noqa: E402
import level_geom_loader as loader  # noqa: E402
import level_geom_state as state  # noqa: E402
import texture_pipeline as texture_pipeline  # noqa: E402

# texture_pipeline guards the optional Pillow import; the atlas
# tests need it, so they use the guarded handle directly.
Image = texture_pipeline.Image


def _clear_atlas_state(level_name):
    with state._GEOM_CACHE_LOCK:
        state.MEM_LEVEL_GEOM_TEX_LIST.pop(level_name, None)
        state.MEM_LEVEL_GEOM_TEX_STATS.pop(level_name, None)
    atlas_mod.MEM_TEX_CACHE.clear()


def _build_atlas(level_name, tex_list, cache_dir, level_dir, mount_token=None):
    """Build one atlas page from a texture list that is entirely absent,
    so every tile is an honest checker and the missing count is exact."""
    _clear_atlas_state(level_name)
    with state._GEOM_CACHE_LOCK:
        state.MEM_LEVEL_GEOM_TEX_LIST[level_name] = list(tex_list)
    patch = (mock.patch.object(atlas_mod, "_atlas_mount_token",
                              return_value=mount_token)
             if mount_token is not None else contextlib.nullcontext())
    with patch:
        return atlas_mod.build_level_geom_atlas_png_impl(
            level_name,
            page=0,
            texture_cache_dir=Path(cache_dir),
            image=Image,
            resolve_level_dir=lambda _name: Path(level_dir),
            load_payload=lambda _name: None,
        )


def _make_level_files(level_dir):
    """Write a minimal level + level.geom with one static and one vegetation
    draw.  The vegetation draw has twice the indices so a correct
    static-first budget must keep the static texture when the cap is 1."""
    level_dir = Path(level_dir)
    level_dir.mkdir(parents=True, exist_ok=True)

    def chunk(cid, body):
        return struct.pack("<II", cid, len(body)) + body

    def vb_body(vcount):
        elems = b"".join(
            struct.pack("<HHBBBB", 0, off, 4, 0,
                        (5 if off == 24 else 0), 0)
            for off in range(0, 32, 4))
        elems += struct.pack("<HHBBBB", 0xFF, 0, 0, 0, 0, 0)
        return (struct.pack("<I", 1) + elems + struct.pack("<I", vcount)
                + b"\x00" * (vcount * 32))

    def ib_body(icount):
        return (struct.pack("<I", 1) + struct.pack("<I", icount)
                + b"".join(struct.pack("<H", i % 6)
                           for i in range(icount)))

    shaders = chunk(
        2,
        struct.pack("<I", 2)
        + b"renderer/test/static\x00renderer/test/tree\x00",
    )
    subs_a = b"".join([
        chunk(1, struct.pack("<BBH", 1, 0, 0)
              + struct.pack("<6f", 0, 0, 0, 1, 1, 1)),
        chunk(21, struct.pack("<6I", 0, 0, 3, 0, 0, 6)),
    ])
    subs_b = b"".join([
        chunk(1, struct.pack("<BBH", 1, 6, 1)
              + struct.pack("<6f", 0, 0, 0, 1, 1, 1)),
        chunk(12, struct.pack(
            "<16f", 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 10, 0, 0, 1)),
        chunk(21, struct.pack("<6I", 0, 0, 6, 0, 0, 12)),
    ])
    (level_dir / "level").write_bytes(
        shaders + chunk(3, chunk(0, subs_a) + chunk(0, subs_b)))
    (level_dir / "level.geom").write_bytes(
        chunk(9, vb_body(6)) + chunk(10, ib_body(12)))


class _FakeGeomLib:
    def extract_level_geom_draws(self, vb, uv, ib, draws, n, *rest):
        rest[-2]._obj.value = sum(d.vb_cnt for d in draws[:n])
        rest[-1]._obj.value = sum(d.ib_cnt for d in draws[:n])
        return 0


def _extract_budget(level_dir, max_vertices, tile_cap):
    """Run the real loader and capture the kept textures/drops."""
    captured = {}

    def encode_payload(groups, _pos, _norm, _uv, _tile, _idx, _v, _i,
                       allow_u16_indices=True):
        captured["groups"] = groups
        return b"PAYLOAD"

    _clear_atlas_state("budget_test")
    with mock.patch.object(loader, "ATLAS_TILE_CAP", tile_cap):
        payload = loader.load_level_geom_binary_payload_impl(
            "budget_test",
            resolve_level_dir=lambda _name: Path(level_dir),
            fast_cform_lib=_FakeGeomLib(),
            max_geom_total_vertices=max_vertices,
            cache_get=lambda _name: None,
            cache_put=lambda _name, _p: True,
            encode_payload=encode_payload,
        )
    return payload, captured, dict(state.MEM_LEVEL_GEOM_TEX_STATS["budget_test"])


class AtlasStatsRestoreTests(unittest.TestCase):
    def test_disk_cache_restores_honest_missing_count(self):
        with tempfile.TemporaryDirectory() as td:
            level_dir = Path(td) / "lvl"
            level_dir.mkdir()
            (level_dir / "level").write_bytes(b"LEVEL")
            (level_dir / "level.geom").write_bytes(b"GEOM")
            cache_dir = Path(td) / "cache"
            cache_dir.mkdir()
            texes = [f"teststation/missing_{i}.dds" for i in range(3)]

            first = _build_atlas("campfire_stats", texes, cache_dir, level_dir)
            self.assertIsNotNone(first)
            self.assertEqual(
                state.MEM_LEVEL_GEOM_TEX_STATS["campfire_stats"]["atlas_missing"],
                3)

            # Drop the in-memory stats but keep the disk PNG + sidecar,
            # then rebuild: the sidecar must restore the real missing count.
            _clear_atlas_state("campfire_stats")
            second = _build_atlas("campfire_stats", texes, cache_dir, level_dir)
            self.assertIsNotNone(second)
            stats = state.MEM_LEVEL_GEOM_TEX_STATS["campfire_stats"]
            self.assertEqual(stats["atlas_missing_by_page"][0], 3,
                             "cached atlas must restore missing=3 from sidecar")
            self.assertEqual(stats["atlas_missing"], 3)


class AtlasCacheKeyTests(unittest.TestCase):
    def test_source_token_tracks_level_file_mtime_and_size(self):
        with tempfile.TemporaryDirectory() as td:
            level_dir = Path(td) / "lvl"
            level_dir.mkdir()
            (level_dir / "level").write_bytes(b"same-size")
            (level_dir / "level.geom").write_bytes(b"GEOM")

            token = atlas_mod._level_source_token_impl(
                "campfire_key", resolve_level_dir=lambda _n: level_dir)
            self.assertTrue(token)

            # Same size, new mtime: the token must still change, otherwise
            # a replaced level file could keep serving a stale atlas.
            future = os.stat(level_dir / "level").st_mtime_ns + 10_000_000_000
            os.utime(level_dir / "level", ns=(future, future))
            token_mtime = atlas_mod._level_source_token_impl(
                "campfire_key", resolve_level_dir=lambda _n: level_dir)
            self.assertNotEqual(token, token_mtime,
                                "source token must include mtime")

            # Different size: token must change too.
            (level_dir / "level").write_bytes(b"same-size-X")
            token_size = atlas_mod._level_source_token_impl(
                "campfire_key", resolve_level_dir=lambda _n: level_dir)
            self.assertNotEqual(token_mtime, token_size,
                                "source token must include size")

    def test_disk_cache_key_includes_mount_token(self):
        with tempfile.TemporaryDirectory() as td:
            level_dir = Path(td) / "lvl"
            level_dir.mkdir()
            (level_dir / "level").write_bytes(b"LEVEL")
            (level_dir / "level.geom").write_bytes(b"GEOM")
            cache_dir = Path(td) / "cache"
            cache_dir.mkdir()
            texes_a = [f"teststation/missing_a_{i}.dds" for i in range(3)]
            texes_b = [f"teststation/missing_b_{i}.dds" for i in range(2)]

            first = _build_atlas("campfire_mount", texes_a, cache_dir,
                                 level_dir)
            self.assertIsNotNone(first)
            first_files = {p.name for p in cache_dir.iterdir()}

            second = _build_atlas("campfire_mount", texes_b, cache_dir,
                                  level_dir, mount_token="test-mount-B")
            self.assertIsNotNone(second)
            second_files = {p.name for p in cache_dir.iterdir()}
            self.assertTrue(
                any("test-mount-B" in name for name in second_files),
                f"mount token missing from disk cache names: {second_files}")
            self.assertNotEqual(first_files, second_files,
                                "mount change must not reuse the first cache")
            # The rebuild must see the new texture list (2 missing), not
            # the stale 3-missing atlas from the old mount key.
            stats = state.MEM_LEVEL_GEOM_TEX_STATS["campfire_mount"]
            self.assertEqual(stats["atlas_missing"], 2)


class GeometryBudgetPriorityTests(unittest.TestCase):
    def test_static_geometry_kept_when_cap_forces_a_drop(self):
        with tempfile.TemporaryDirectory() as td:
            level_dir = Path(td) / "lvl"
            _make_level_files(level_dir)
            payload, captured, stats = _extract_budget(level_dir,
                                                      max_vertices=100000,
                                                      tile_cap=1)
            self.assertIsNotNone(payload)
            # Static (6 indices) must be kept; vegetation (12 indices) dropped.
            self.assertEqual(captured["groups"][0]["tex"],
                             "test/static")
            self.assertEqual([g["tex"] for g in captured["groups"]],
                             ["test/static"])
            self.assertEqual(state.MEM_LEVEL_GEOM_TEX_LIST["budget_test"],
                             ["test/static"])
            self.assertEqual(stats["textures_total"], 2)
            self.assertEqual(stats["textures_dropped"], 1)
            self.assertEqual(stats["dropped_indices"], 12)

    def test_cap_dropped_geometry_is_counted_honestly(self):
        with tempfile.TemporaryDirectory() as td:
            level_dir = Path(td) / "lvl"
            _make_level_files(level_dir)
            # Cap the vertex budget so the vegetation draw (6 verts) is dropped
            # after the 3-vert static draw, while both textures survive
            # the tile cap.  The dropped texture's indices must be counted
            # honestly (12), which also fails if the budget order inverts.
            payload, captured, stats = _extract_budget(level_dir,
                                                      max_vertices=7,
                                                      tile_cap=2)
            self.assertIsNotNone(payload)
            self.assertEqual(stats["cap_dropped_draws"], 1)
            self.assertEqual(stats["cap_dropped_indices"], 12)
            self.assertEqual(
                [g["tex"] for g in captured["groups"] if g["draws"]],
                ["test/static"])


if __name__ == "__main__":
    unittest.main()