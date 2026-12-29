from frontend_shell_sources import read_shell_js
"""Paket P: CFORM index delta/varint (CFR4) + cold-start work.

CFORM indices were the last full-width payload section (Promzone
44.8 MB of uint32 in an 80.9 MB CFR3 payload).  Measured on all
five New-Levels levels before building: per-triangle zigzag
LEB128 deltas (d0 = i0 - prev_i0, d1 = i1 - i0, d2 = i2 - i0,
predictor reset per category) need ~13.5 MB for Promzone
(payload -> ~49.7 MB, all-five CFORM cache 248 -> ~152 MB) and
decode in ~104 ms in Node including per-index range validation
(stream delta: 13.7 MB / ~127 ms; block-local uint16: 23.8 MB).
The encoding is lossless, so the rendered/picked surfaces are
bit-identical; the trade is decode time for transfer + cache RAM.

Generations: CFR4 (all packers), CFR3 (no varint packer, e.g. an
older fast_cform.dll), CFR2, CFRM.  frontend/payload_decode.js
decodes all by magic; the node test decodes payloads from these
very encoders.
"""
import ctypes
import json
import pathlib
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

from lib.studio_cache_isolation import isolated_db0_cache_dir  # noqa: E402

import cform_service  # noqa: E402
import db0_mount  # noqa: E402
import db0_mount_io  # noqa: E402
import db0_vfs  # noqa: E402


def f32(values):
    return (ctypes.c_float * len(values))(*values)


def u32(values):
    return (ctypes.c_uint32 * len(values))(*values)


def u16(values):
    return (ctypes.c_uint16 * len(values))(*values)


# 300 verts, 6 categories (one empty), index jumps both ways and
# across the full vertex range so multi-byte varints occur.
VERTS = 300
CATS = [2, 3, 0, 2, 1, 2]
INDEX = [
    0, 1, 2,          # cat 0
    299, 298, 297,
    10, 200, 30,      # cat 1
    11, 12, 13,
    250, 5, 251,
    # cat 2 empty
    100, 101, 102,    # cat 3
    0, 299, 150,
    42, 43, 44,       # cat 4
    7, 8, 9,          # cat 5
    299, 0, 1,
]
FACES = sum(CATS)
MATS = list(range(1, FACES + 1))
SECTORS = [0] * FACES
POS = [float(i % 50) for i in range(VERTS * 3)]
COLORS = [0.5] * (VERTS * 3)
BBOX = (0.0, 0.0, 0.0, 50.0, 50.0, 50.0)


def encode_cform(varint=True, pos_packer=True, packers=True,
                 index=None, cats=None):
    with mock.patch.object(cform_service, "PACKERS_AVAILABLE", packers), \
            mock.patch.object(cform_service, "POS_PACKER_AVAILABLE",
                              pos_packer), \
            mock.patch.object(cform_service, "VARINT_PACKER_AVAILABLE",
                              varint):
        return cform_service.encode_cform_payload(
            VERTS, FACES, BBOX, cats or CATS, f32(POS), f32(COLORS),
            u32(index or INDEX), u16(MATS), u16(SECTORS))


def python_decode_varint(data, cats):
    """Reference decoder mirroring payload_decode.js."""
    out, p = [], 0

    def read_delta():
        nonlocal p
        z, mult = 0, 1
        while True:
            b = data[p]
            p += 1
            z += (b & 127) * mult
            mult *= 128
            if not b & 128:
                return -((z + 1) // 2) if z % 2 else z // 2

    for cat in cats:
        prev_i0 = 0
        for _ in range(cat):
            i0 = prev_i0 + read_delta()
            i1 = i0 + read_delta()
            i2 = i0 + read_delta()
            prev_i0 = i0
            out += [i0, i1, i2]
    assert p == len(data), (p, len(data))
    return out


@unittest.skipUnless(cform_service.VARINT_PACKER_AVAILABLE,
                     "native varint packer not in this fast_cform build")
class VarintPackerTests(unittest.TestCase):
    def test_roundtrip_exact_including_category_reset(self):
        data = cform_service.pack_indices_varint(
            u32(INDEX), FACES, CATS, VERTS)
        self.assertIsNotNone(data)
        self.assertEqual(python_decode_varint(data, CATS), INDEX)
        # Local triangles must beat raw uint32 clearly.
        self.assertLess(len(data), FACES * 12)

    def test_rejects_out_of_range_and_bad_cats(self):
        bad = list(INDEX)
        bad[0] = VERTS  # == vertcount is out of range
        self.assertIsNone(cform_service.pack_indices_varint(
            u32(bad), FACES, CATS, VERTS))
        self.assertIsNone(cform_service.pack_indices_varint(
            u32(INDEX), FACES, [1, 2, 0, 0, 0, 0], VERTS))
        self.assertIsNone(cform_service.pack_indices_varint(
            u32(INDEX), 0, CATS, VERTS))
        self.assertIsNone(cform_service.pack_indices_varint(
            u32(INDEX), FACES, CATS, 0))

    def test_unavailable_packer_returns_none(self):
        with mock.patch.object(cform_service, "VARINT_PACKER_AVAILABLE",
                               False):
            self.assertIsNone(cform_service.pack_indices_varint(
                u32(INDEX), FACES, CATS, VERTS))


@unittest.skipUnless(cform_service.PACKERS_AVAILABLE
                     and cform_service.POS_PACKER_AVAILABLE
                     and cform_service.VARINT_PACKER_AVAILABLE,
                     "native packers not in this fast_cform build")
class Cfr4EncoderTests(unittest.TestCase):
    def test_cfr4_magic_and_smaller_than_cfr3(self):
        payload = encode_cform()
        self.assertEqual(struct.unpack_from("<I", payload, 0)[0],
                         cform_service.CFORM_MAGIC_V4)
        self.assertLess(len(payload), len(encode_cform(varint=False)))

    def test_fallback_generations(self):
        # No varint packer (older .dll): CFR3 raw indices.
        self.assertEqual(
            struct.unpack_from("<I", encode_cform(varint=False), 0)[0],
            cform_service.CFORM_MAGIC_V3)
        # No position packer: CFR2 even if varint exists (one index
        # layout per magic; symbol generations are F -> O -> P).
        self.assertEqual(
            struct.unpack_from("<I", encode_cform(pos_packer=False), 0)[0],
            cform_service.CFORM_MAGIC_V2)
        # No packers at all: CFRM legacy.
        self.assertEqual(
            struct.unpack_from(
                "<I", encode_cform(packers=False, pos_packer=False,
                                   varint=False), 0)[0],
            cform_service.CFORM_MAGIC_V1)

    def test_out_of_range_index_falls_back_to_cfr3(self):
        bad = list(INDEX)
        bad[3] = VERTS + 5
        payload = encode_cform(index=bad)
        self.assertEqual(struct.unpack_from("<I", payload, 0)[0],
                         cform_service.CFORM_MAGIC_V3)


@unittest.skipUnless(shutil.which("node"), "node not available")
@unittest.skipUnless(cform_service.PACKERS_AVAILABLE
                     and cform_service.POS_PACKER_AVAILABLE
                     and cform_service.VARINT_PACKER_AVAILABLE,
                     "native packers not in this fast_cform build")
class FrontendDecoderRoundtripTests(unittest.TestCase):
    def test_python_encode_node_decode_cfr4(self):
        # Reuse the Paket-F/O node harness: it checks CFR4 when
        # cfr4.bin + expected.cform_p are present.
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "test_paket_o_positions",
            ROOT / "tests" / "test_paket_o_positions.py")
        paket_o = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(paket_o)
        paket_f = paket_o._load_paket_f()
        payload = encode_cform()
        # Locate the varint section for the corruption checks:
        # header + position table/blocks + colours + pad4.
        blocks = (VERTS + 63) // 64
        params = struct.unpack_from(f"<{blocks * 6}f", payload, 60)
        off = 60 + blocks * 24
        for b in range(blocks):
            cnt = min(64, VERTS - b * 64)
            off += cnt * 12 if params[b * 6 + 3] == -1 else cnt * 6
        off += VERTS * 3
        off += (4 - (off & 3)) & 3
        section_len = struct.unpack_from("<I", payload, off)[0]
        expected = {
            "geom": {
                "verts": paket_f.GEOM_VERTS,
                "indices": len(paket_f.GEOM_INDEX),
                "groups": len(paket_f.GEOM_GROUPS),
                "positions": paket_f.GEOM_POS,
                "normals": paket_f.GEOM_NORM, "uvs": paket_f.GEOM_UV,
                "tiles": paket_f.GEOM_TILE, "index": paket_f.GEOM_INDEX,
            },
            "cform": {
                "verts": paket_f.CFORM_VERTS, "faces": paket_f.CFORM_FACES,
                "catCounts": paket_f.CFORM_CATS,
                "colors": paket_f.CFORM_COLORS,
                "indices": paket_f.CFORM_INDEX,
                "triMats": paket_f.CFORM_MATS,
                "triSectors": paket_f.CFORM_SECTORS,
            },
            "cform_p": {
                "verts": VERTS, "faces": FACES, "catCounts": CATS,
                "indices": INDEX, "triMats": MATS, "triSectors": SECTORS,
                "varint_off": off, "section_len": section_len,
            },
        }
        with tempfile.TemporaryDirectory() as td:
            td = pathlib.Path(td)
            (td / "geom3.bin").write_bytes(paket_f.encode_geom())
            (td / "geom2.bin").write_bytes(paket_f.encode_geom(packed=False))
            (td / "cfr2.bin").write_bytes(paket_f.encode_cform())
            (td / "cfrm.bin").write_bytes(paket_f.encode_cform(packed=False))
            (td / "cfr4.bin").write_bytes(payload)
            (td / "expected.json").write_text(json.dumps(expected), encoding="utf-8")
            result = subprocess.run(
                ["node", str(ROOT / "tests" / "payload_decode_node_test.js"),
                 str(td)],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        self.assertEqual(result.returncode, 0,
                         result.stdout + result.stderr)
        self.assertIn("CFR4 varint indices roundtrip", result.stdout)
        self.assertIn("corrupt CFR4 payloads rejected", result.stdout)
        self.assertIn("all checks passed", result.stdout)


class FrontendWiringTests(unittest.TestCase):
    def test_index_packed_stats_and_decoder_constants(self):
        level = (ROOT / "frontend" / "modules" / "map_viewport_level_meshes.js"
                 ).read_text(
            encoding="utf-8")
        self.assertIn("cformIndexPacked: cform.indexPacked", level)
        decoder = (ROOT / "frontend" / "payload_decode.js").read_text(
            encoding="utf-8")
        self.assertIn("CFORM_MAGIC_V4", decoder)
        self.assertIn("decodeVarintIndices", decoder)

    def test_cold_start_prefetch_and_progress_wiring(self):
        shell = (ROOT / "frontend" / "modules" / "map_viewport_level.js"
                 ).read_text(encoding="utf-8")
        progress = (ROOT / "frontend" / "modules" / "map_viewport_level_progress.js"
                 ).read_text(encoding="utf-8")
        mesh = (ROOT / "frontend" / "modules" / "map_viewport_level_meshes.js"
                 ).read_text(encoding="utf-8")
        ent = (ROOT / "frontend" / "modules" / "map_viewport_level_entities.js"
                 ).read_text(encoding="utf-8")
        # The texture pipeline (splat + terrain shader) starts before the
        # main payload fetches; atlas loads start before computeVertexNormals
        # (both used to add their cold build time serially at the end).
        self.assertLess(shell.index("createLevelTextures"),
                        shell.index("fetch(`/api/level_cform_bin/"))
        self.assertLess(mesh.index("level_geom_atlas?level="),
                        mesh.index("fullGeom.computeVertexNormals()"))
        # Honest progress: phase + pending texture count, no fake %.
        self.assertIn("__pendingLevelTextures", progress)
        self.assertIn("loading textures (${pending} pending",
                      progress + ent)
        self.assertNotIn("Loading 100% full-resolution",
                        shell + progress + mesh + ent)


class ColdStartBackendTests(unittest.TestCase):
    """Atlas tile parallelism + resolve fast path + splat PNG level.

    Measured before (isolated copy, collaider/promzona): cold atlas
    page ~14 s wall, materialised page 1.9 s (resolve 0.47 s of
    it), splat build 1.99 s (PNG level 6 = 1.08 s).  After:
    materialised atlas page 1.0-1.25 s with byte-identical PNG,
    splat 0.96 s."""

    def test_atlas_workers_capped(self):
        import level_geometry
        self.assertGreaterEqual(level_geometry.ATLAS_TILE_WORKERS, 1)
        self.assertLessEqual(level_geometry.ATLAS_TILE_WORKERS, 4)

    def test_atlas_parallel_tiles_land_in_order(self):
        import io
        import level_geometry
        import texture_pipeline as tp
        if tp.Image is None:
            self.skipTest("Pillow required")
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "test_texture_pipeline",
            ROOT / "tests" / "test_texture_pipeline.py")
        tex_tests = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tex_tests)
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            tex_dir = root / "unpacked" / "textures" / "crete"
            tex_dir.mkdir(parents=True)
            colors = [(200, 30, 30), (30, 200, 30), (30, 30, 200),
                      (200, 200, 30)]
            names = []
            for i, rgb in enumerate(colors):
                (tex_dir / f"wall{i}.dds").write_bytes(
                    tex_tests.dxt1_dds(rgb))
                names.append(f"crete/wall{i}")
            names.append("crete/missing")  # grey slot, no crash
            cache = root / "cache"
            cache.mkdir()
            level_geometry.MEM_LEVEL_GEOM_TEX_LIST["testlvl_p"] = names
            try:
                with mock.patch.object(level_geometry,
                                       "TEXTURE_CACHE_DIR", cache), \
                        mock.patch.object(tp, "UNPACKED_DIR",
                                          root / "unpacked"), \
                        mock.patch.object(tp, "ADDONS_DIR",
                                          root / "none"), \
                        mock.patch.object(
                            tp.db0_vfs, "ensure_vfs_file",
                            side_effect=Exception("no vfs")):
                    tp.MEM_TEX_CACHE.clear()
                    res = level_geometry.build_level_geom_atlas_png(
                        "testlvl_p")
            finally:
                level_geometry.MEM_LEVEL_GEOM_TEX_LIST.pop(
                    "testlvl_p", None)
                tp.MEM_TEX_CACHE.clear()
            self.assertIsNotNone(res)
            atlas = tp.Image.open(io.BytesIO(res[0]))
            self.assertEqual(atlas.size, (4096, 4096))
            # Dominant channel per slot proves tile order survived
            # parallel preparation.
            for i, rgb in enumerate(colors):
                px = atlas.getpixel((i * 256 + 128, 128))
                self.assertEqual(max(range(3), key=lambda k: px[k]),
                                 max(range(3), key=lambda k: rgb[k]),
                                 f"slot {i}")
            # Missing texture slot is the honest amber checker.
            self.assertIn(atlas.getpixel((4 * 256 + 128, 128))[:3],
                          ((160, 110, 55), (90, 92, 88)))

    def test_resolve_fast_path_uses_ensured_dest(self):
        import texture_pipeline as tp
        with tempfile.TemporaryDirectory() as td:
            dest = pathlib.Path(td) / "wall.dds"
            dest.write_bytes(b"DDS ")
            with mock.patch.object(tp.db0_vfs, "ensure_vfs_file",
                                   return_value=dest), \
                    mock.patch.object(
                        tp, "_contained",
                        side_effect=AssertionError(
                            "candidate scan must not run")):
                hit = tp.resolve_dds_path("crete/wall", "promzona")
            self.assertEqual(hit, dest)

    def test_resolve_mixed_case_keeps_full_scan(self):
        import texture_pipeline as tp
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            unpacked = root / "unpacked"
            (unpacked / "textures" / "Act").mkdir(parents=True)
            loose = unpacked / "textures" / "Act" / "Stalker.dds"
            loose.write_bytes(b"DDS ")
            packed = root / "packed.dds"
            packed.write_bytes(b"DDS ")
            with mock.patch.object(tp, "UNPACKED_DIR", unpacked), \
                    mock.patch.object(tp, "ADDONS_DIR", root / "none"), \
                    mock.patch.object(tp.db0_vfs, "ensure_vfs_file",
                                      return_value=packed):
                hit = tp.resolve_dds_path("Act/Stalker")
            # Original-case loose file still wins over packed copy.
            self.assertEqual(hit.resolve(), loose.resolve())

    def test_parallel_materialise_distinct_and_same_file(self):
        # Paket P: extraction serialises per destination, not
        # globally -- parallel atlas tiles must extract different
        # textures concurrently, while concurrent same-file calls
        # extract exactly once.
        import concurrent.futures
        import db0_vfs
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            mount = tmp / "cache" / "vfs_mount"
            inst = tmp / "addon"
            gd = tmp / "gamedata_src"
            (gd / "textures").mkdir(parents=True)
            names = []
            for i in range(24):
                name = f"tex{i:02d}.dds"
                (gd / "textures" / name).write_bytes(
                    b"DDS " + bytes([i]) * 4096)
                names.append(f"textures/{name}")
            (inst / "db" / "mods").mkdir(parents=True)
            db0_vfs.pack_directory_to_db0(
                gd, inst / "db" / "mods" / "addon.db0")
            with isolated_db0_cache_dir(tmp / "studio_cache"), \
                 mock.patch.object(db0_mount_io, "get_vfs_mount_dir",
                                   return_value=mount):
                vfs = db0_vfs.AnomalyDb0VFS(str(inst))
                vfs.build_index()
                db0_vfs.ensure_core_configs_mounted(vfs)
                real_extract = db0_mount_io.extract_db0_entry
                calls = []
                import threading
                calls_lock = threading.Lock()

                def counting(entry):
                    with calls_lock:
                        calls.append(entry.vfs_path)
                    return real_extract(entry)

                # Every file requested twice, all at once.
                jobs = names + names
                with mock.patch.object(db0_mount_io, "extract_db0_entry",
                                       counting):
                    with concurrent.futures.ThreadPoolExecutor(8) as pool:
                        dests = list(pool.map(
                            lambda rel: db0_vfs.ensure_vfs_file(rel, vfs),
                            jobs))
                self.assertEqual(len(calls), len(names))
                for rel, dest in zip(jobs, dests):
                    i = int(rel[-6:-4])
                    self.assertEqual(dest.read_bytes(),
                                     b"DDS " + bytes([i]) * 4096)

    def test_splat_png_compress_level(self):
        # The splat baker lives in texture_splat.py; the facade re-exports it.
        src = (ROOT / "backend" / "texture_splat.py").read_text(
            encoding="utf-8")
        self.assertIn('out_im.save(buf, format="PNG", optimize=False, '
                      'compress_level=2)', src)
        shell = (ROOT / "backend" / "texture_pipeline.py").read_text(
            encoding="utf-8")
        self.assertIn("build_level_terrain_splat_png", shell)


if __name__ == "__main__":
    unittest.main()
