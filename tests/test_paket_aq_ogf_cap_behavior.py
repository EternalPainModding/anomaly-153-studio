"""Paket AQ: the OGF texture cap must be applied, not merely named.

The old guard for this behaviour was a source grep for the
``textures_total`` / ``textures_truncated`` keys.  Those keys can stay
in the response while the ``textures[:30]`` slice is dropped, so the
grep stayed green after the cap was removed.  These tests build a real
multi-submesh OGF (31 submeshes, each with its own texture) and execute
``load_ogf_mesh`` for real: the returned list, its total, and the
truncation flag are all observed.

The only seams are the fixture location (the module's search roots are
redirected to a temp dir) and the file itself; parsing, aggregation,
the cap, and the counters are the shipped code, not a mock.
"""
import pathlib
import struct
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import ogf_geometry  # noqa: E402


def _chunk(cid, payload):
    return struct.pack("<II", cid, len(payload)) + payload


def _mesh_subtexture(texname, vertex_count=3):
    verts = b"".join(
        struct.pack("<fff", float(i), 0.0, 0.0) + b"\x00" * 20
        for i in range(vertex_count)
    )
    indices = list(range(vertex_count))
    return (
        _chunk(2, f"{texname}\0shader\0".encode("cp1251"))
        + _chunk(3, struct.pack("<II", 0x112, vertex_count) + verts)
        + _chunk(4, struct.pack("<I", len(indices))
                 + struct.pack(f"<{len(indices)}H", *indices))
    )


def _child(texname, vertex_count=3):
    return _chunk(2, _mesh_subtexture(texname, vertex_count))


def _ogf_with_textures(count):
    return _chunk(9, b"".join(_child(f"tex{i:04d}") for i in range(count)))


class OgfTextureCapTests(unittest.TestCase):
    def setUp(self):
        self._orig_roots = (
            ogf_geometry.ROOT,
            ogf_geometry.STUDIO_DIR,
            ogf_geometry.UNPACKED_DIR,
        )

    def tearDown(self):
        (ogf_geometry.ROOT, ogf_geometry.STUDIO_DIR,
         ogf_geometry.UNPACKED_DIR) = self._orig_roots

    def _load(self, texture_count):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = pathlib.Path(tmp.name)
        (root / "meshes").mkdir()
        (root / "meshes" / "cap_probe.ogf").write_bytes(
            _ogf_with_textures(texture_count))
        ogf_geometry.ROOT = root
        ogf_geometry.STUDIO_DIR = root
        ogf_geometry.UNPACKED_DIR = root
        return ogf_geometry.load_ogf_mesh("cap_probe.ogf")

    def test_caps_at_thirty_and_reports_total_and_truncation(self):
        out = self._load(31)
        self.assertNotIn("error", out)
        self.assertEqual(out["textures_total"], 31)
        self.assertTrue(out["textures_truncated"])
        # The slice must keep the FIRST 30: not all 31, and not the last
        # 30 (a reversed window would still report truncated=True).
        self.assertEqual(len(out["textures"]), 30)
        self.assertEqual(
            [t["texture"] for t in out["textures"]],
            [f"tex{i:04d}" for i in range(30)],
        )

    def test_exactly_thirty_textures_are_not_truncated(self):
        out = self._load(30)
        self.assertNotIn("error", out)
        self.assertEqual(out["textures_total"], 30)
        self.assertFalse(out["textures_truncated"])
        self.assertEqual(len(out["textures"]), 30)
        self.assertEqual(
            [t["texture"] for t in out["textures"]],
            [f"tex{i:04d}" for i in range(30)],
        )


if __name__ == "__main__":
    unittest.main()