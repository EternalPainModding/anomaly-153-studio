"""R1 regression tests: .db0 packing must fail closed on non-cp1251 names.

Bug: ``pack_directory_to_db0`` encoded every TOC entry name and the chunk-666
header with ``cp1251`` + ``errors="replace"`` and still returned ``ok=True``.
A filename such as ``😀.txt`` was silently rewritten to ``?.txt`` in the
archive while the API/CLI reported success and listed the original name; two
distinct unencodable names could even collapse onto one ``?`` entry (engine
loads the wrong/ambiguous file).  The fix encodes strictly before the first
write and returns a typed refusal with no output.

Well-formed cp1251/Latin trees must produce byte-identical archives to the
old implementation.
"""
from __future__ import annotations

import json
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

BACKEND = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND))

import db0_pack  # noqa: E402
import db0_vfs  # noqa: E402
import export_db0_commit  # noqa: E402
from db0_pack_writer import (  # noqa: E402
    DB0_NAME_NOT_REPRESENTABLE,
    Db0NameEncodingError,
    encode_db0_header,
    encode_db0_name,
)


def _legacy_pack(source_dir: Path, output_db0: Path, header_prefix: str = "") -> bytes:
    """Reference implementation of the pre-fix packer (replace encoding).

    Only used to prove well-formed input produces byte-identical output.
    """
    from path_security import sanitize_ltx_value

    source_dir = Path(source_dir).resolve()
    output_db0 = Path(output_db0).resolve()
    root_for_rel = (source_dir / "gamedata"
                   if (source_dir / "gamedata").is_dir() else source_dir)
    files = []
    skip = (".bak", ".tmp", ".part", ".swp")
    for p in sorted(root_for_rel.rglob("*")):
        if p.is_file() and not p.name.startswith(".") \
                and not p.name.lower().endswith(skip):
            rel = p.relative_to(root_for_rel).as_posix().replace("/", "\\").lower()
            files.append((rel, p))

    header_str = (
        "[header]\r\n"
        "auto_load = true\r\n"
        "level_name = single\r\n"
        "level_ver = 1.0\r\n"
        "entry_point = $fs_root$\\gamedata\\\r\n"
        'creator = "Anomaly Studio v0.2.0-alpha (EternalPain)"\r\n'
        'link = "https://discord.com"\r\n'
    )
    if header_prefix:
        header_str += f"prefix = {sanitize_ltx_value(header_prefix)}\r\n"
    header_bytes = header_str.encode("cp1251", errors="replace")

    chunk666 = struct.pack("<II", 666, len(header_bytes))
    payload_start = 8 + len(header_bytes) + 8
    toc_parts = []
    payload = bytearray()
    cur = payload_start
    total = 0
    for rel_win, fpath in files:
        data = fpath.read_bytes()
        sz = len(data)
        crc = zlib.crc32(data) & 0xFFFFFFFF
        name_bytes = rel_win.encode("cp1251", errors="replace")
        toc_parts.append(
            struct.pack("<HIII", 16 + len(name_bytes), sz, sz, crc)
            + name_bytes + struct.pack("<I", cur))
        payload += data
        cur += sz
        total += sz
    toc = b"".join(toc_parts)
    return (chunk666 + header_bytes + struct.pack("<II", 0, total)
            + bytes(payload)
            + struct.pack("<II", 1, len(toc)) + toc)


class Db0StrictNameEncodingTests(unittest.TestCase):
    def _tree(self, td: Path, files: dict) -> Path:
        src = Path(td) / "gamedata"
        src.mkdir(parents=True)
        for name, data in files.items():
            p = src / name
            p.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(data, str):
                data = data.encode("utf-8")
            p.write_bytes(data)
        return src

    def test_unencodable_filename_refuses_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            src = self._tree(td, {"good.txt": b"hello", "\U0001F600.txt": b"emoji"})
            out = Path(td) / "out.db0"
            res = db0_pack.pack_directory_to_db0(src, out)
            self.assertFalse(res["ok"])
            self.assertEqual(res["code"], DB0_NAME_NOT_REPRESENTABLE)
            self.assertEqual(res["written_files"], [])
            self.assertEqual(res["file_count"], 0)
            self.assertEqual(res["http_status"], 400)
            self.assertIn("\U0001F600", res["error"])
            self.assertFalse(out.exists(), "failed pack must not create an archive")

    def test_unencodable_filename_leaves_existing_output_untouched(self):
        with tempfile.TemporaryDirectory() as td:
            src = self._tree(td, {"good.txt": b"hello", "\U0001F600.txt": b"emoji"})
            out = Path(td) / "out.db0"
            out.write_bytes(b"PREVIOUS-GOOD-ARCHIVE")
            res = db0_pack.pack_directory_to_db0(src, out)
            self.assertFalse(res["ok"])
            self.assertEqual(out.read_bytes(), b"PREVIOUS-GOOD-ARCHIVE",
                             "a refused pack must not overwrite the old archive")

    def test_two_distinct_bad_names_do_not_collapse_on_question_mark(self):
        with tempfile.TemporaryDirectory() as td:
            src = self._tree(td, {
                "\U0001F600.txt": b"one",
                "\U0001F601.txt": b"two",
            })
            out = Path(td) / "out.db0"
            res = db0_pack.pack_directory_to_db0(src, out)
            self.assertFalse(res["ok"])
            self.assertEqual(res["code"], DB0_NAME_NOT_REPRESENTABLE)
            self.assertFalse(out.exists())

    def test_unencodable_header_prefix_refuses(self):
        with tempfile.TemporaryDirectory() as td:
            src = self._tree(td, {"good.txt": b"hello"})
            out = Path(td) / "out.db0"
            res = db0_pack.pack_directory_to_db0(
                src, out, header_prefix="mod_\U0001F600")
            self.assertFalse(res["ok"])
            self.assertEqual(res["code"], DB0_NAME_NOT_REPRESENTABLE)
            self.assertFalse(out.exists())

    def test_cp1251_and_latin_names_pack_and_round_trip(self):
        with tempfile.TemporaryDirectory() as td:
            src = self._tree(td, {
                "items/weapon_ak74.ltx": b"[weapon]\ntime = 1\n",
                "texts/priem.txt": "привет\n".encode("cp1251"),
                "readme.txt": "hello world\n",
            })
            out = Path(td) / "out.db0"
            res = db0_pack.pack_directory_to_db0(src, out, header_prefix="mod_тест")
            self.assertTrue(res["ok"], res)
            entries = db0_vfs.read_db0_toc(str(out))
            names = {e.vfs_path for e in entries}
            self.assertEqual(names, {
                "mod_тест/items/weapon_ak74.ltx",
                "mod_тест/texts/priem.txt",
                "mod_тест/readme.txt",
            })
            for entry in entries:
                self.assertNotEqual(entry.vfs_path, "mod_тест/?.txt")
                self.assertTrue(db0_vfs.extract_db0_entry(entry))

    def test_wellformed_tree_is_byte_identical_to_old_packer(self):
        with tempfile.TemporaryDirectory() as td:
            src = self._tree(td, {
                "items/weapon_ak74.ltx": b"[weapon]\ntime = 1\n",
                "texts/priem.txt": "привет\n".encode("cp1251"),
                "readme.txt": "hello world\n",
                "sub/deeper/file.bin": bytes(range(256)),
            })
            new_out = Path(td) / "new.db0"
            self.assertTrue(db0_pack.pack_directory_to_db0(
                src, new_out, header_prefix="mod_тест")["ok"])
            self.assertEqual(
                new_out.read_bytes(),
                _legacy_pack(src, Path(td) / "old.db0", header_prefix="mod_тест"),
                "representable input must pack byte-identically")

    def test_strict_helpers_raise_with_offending_text(self):
        with self.assertRaises(Db0NameEncodingError) as ctx:
            encode_db0_name("a/\U0001F600/b.txt")
        self.assertEqual(ctx.exception.code, DB0_NAME_NOT_REPRESENTABLE)
        self.assertIn("\U0001F600", ctx.exception.offending)
        with self.assertRaises(Db0NameEncodingError):
            encode_db0_header("prefix_\U0001F600")
        # Valid cp1251 still encodes (no over-refusal).
        self.assertEqual(encode_db0_name("привет.txt"),
                         "привет.txt".encode("cp1251"))

    def test_export_facade_uses_strict_packer(self):
        # The export path calls db0_vfs.pack_directory_to_db0; it must be the
        # same strict implementation, not a replace-encoding copy.
        self.assertIs(db0_vfs.pack_directory_to_db0, db0_pack.pack_directory_to_db0)


class Db0CliExitCodeTests(unittest.TestCase):
    def test_cli_pack_refuses_bad_name_with_nonzero_exit(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "gamedata"
            src.mkdir()
            (src / "good.txt").write_bytes(b"hello")
            (src / "\U0001F600.txt").write_bytes(b"emoji")
            out = Path(td) / "out.db0"
            proc = subprocess.run(
                [sys.executable, str(Path(__file__).resolve().parent.parent
                 / "cli" / "anomaly_db_tool.py"),
                 "pack", str(src), "-o", str(out)],
                capture_output=True, text=True)
            self.assertNotEqual(proc.returncode, 0,
                                "CLI must exit nonzero when the pack fails")
            payload = json.loads(proc.stdout)
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["code"], DB0_NAME_NOT_REPRESENTABLE)
            self.assertFalse(out.exists())

    def test_cli_pack_success_exits_zero(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "gamedata"
            src.mkdir()
            (src / "good.txt").write_bytes(b"hello")
            out = Path(td) / "out.db0"
            proc = subprocess.run(
                [sys.executable, str(Path(__file__).resolve().parent.parent
                 / "cli" / "anomaly_db_tool.py"),
                 "pack", str(src), "-o", str(out)],
                capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(json.loads(proc.stdout)["ok"])
            self.assertTrue(out.exists())


class Db0ExportCommitRefusalTests(unittest.TestCase):
    """The export commit must not commit/deploy when the pack refuses."""

    def _ctx(self, root: Path):
        from export_db0_context import ExportContext
        projects = root / "projects"
        exports = root / "exports"
        return ExportContext(
            payload={}, state={}, projects_dir=projects, exports_dir=exports,
            st={"mods_output_path": ""},
            project="proj", mod_name="mod", archive_name="out.db0",
            gd_dir=projects / "proj" / "gamedata",
            staging_gd=root / "staging",
            validation_final={"warnings": []},
            bundle_report={"spawn_override_count": 0, "quest_item_count": 0,
                           "written_files": []},
            target_mode="exports",
        )

    def test_commit_refuses_and_does_not_commit_or_deploy(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ctx = self._ctx(root)
            refusal = {
                "ok": False,
                "code": DB0_NAME_NOT_REPRESENTABLE,
                "error": "Archive path is not representable in cp1251 "
                         "(offending character U+1F600); nothing was written",
                "http_status": 400,
                "written_files": [],
            }
            with mock.patch.object(
                    db0_vfs, "pack_directory_to_db0",
                    return_value=refusal) as mock_pack:
                res = export_db0_commit.commit_and_deploy(ctx)
            self.assertFalse(res["ok"])
            self.assertEqual(res["code"], DB0_NAME_NOT_REPRESENTABLE)
            self.assertEqual(res["http_status"], 400)
            self.assertIn("nothing was written", res["error"])
            mock_pack.assert_called_once()
            # No project gamedata commit and no exports archive.
            self.assertFalse((root / "projects" / "proj" / "gamedata").exists())
            self.assertFalse((root / "exports" / "out.db0").exists())

    def test_commit_refuses_with_real_packer_on_unencodable_staging_name(self):
        # Wiring proof: the real db0 packer must be what commit_and_deploy
        # calls, so a staging tree with an unencodable name must refuse the
        # whole commit/deploy (no mock of the packer in this path).
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ctx = self._ctx(root)
            (root / "staging" / "configs").mkdir(parents=True)
            (root / "staging" / "configs" / "good.ltx").write_bytes(b"[x]\n")
            (root / "staging" / "configs" / "bad_\U0001F600.ltx").write_bytes(b"[y]\n")
            res = export_db0_commit.commit_and_deploy(ctx)
            self.assertFalse(res.get("ok"), res)
            self.assertEqual(res.get("code"), DB0_NAME_NOT_REPRESENTABLE)
            self.assertEqual(res.get("http_status"), 400)
            self.assertIn("nothing was written", res.get("error", ""))
            # No project gamedata commit and no exports archive.
            self.assertFalse((root / "projects" / "proj" / "gamedata").exists())
            self.assertFalse((root / "exports" / "out.db0").exists())

    def test_commit_still_commits_when_pack_succeeds(self):
        # Control: the guard must not break the happy path (real pack).
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ctx = self._ctx(root)
            (root / "staging" / "configs").mkdir(parents=True)
            (root / "staging" / "configs" / "a.ltx").write_bytes(b"[x]\n")
            res = export_db0_commit.commit_and_deploy(ctx)
            self.assertTrue(res["ok"], res)
            self.assertTrue(
                (root / "projects" / "proj" / "gamedata" / "configs" / "a.ltx").exists())
            self.assertTrue((root / "exports" / "out.db0").exists())


if __name__ == "__main__":
    unittest.main()