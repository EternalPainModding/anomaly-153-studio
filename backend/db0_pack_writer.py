#!/usr/bin/env python3
"""Strict .db0 packing: cp1251 archive names/header, fail closed.

The Anomaly engine addresses files in the VFS with cp1251 names.  Packing a
tree that contains a filename or header prefix the legacy encoding cannot
represent used to rewrite it to "?" (``errors="replace"``) and still report
``ok=True`` -- a silent archive corruption and a false success.  Two distinct
names could even collapse onto one ``?`` entry, which the engine would load
ambiguously.

This module encodes every TOC entry name and the chunk-666 header strictly
before the first write and returns a typed refusal otherwise.  Nothing is
written and an existing output archive is left untouched.
"""
from __future__ import annotations

import logging
import struct
import time
import zlib
from pathlib import Path
from typing import Any, Dict, List, Tuple

from atomic_io import atomic_output_path
from path_security import is_within, sanitize_ltx_value

logger = logging.getLogger(__name__)

DB0_NAME_NOT_REPRESENTABLE = "DB0_NAME_NOT_REPRESENTABLE"


class Db0NameEncodingError(ValueError):
    """A TOC entry name or the archive header cannot be encoded as cp1251."""

    def __init__(self, code: str, message: str, offending: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.offending = offending


def _encode_char_error(text: str, exc: UnicodeEncodeError, what: str) -> Db0NameEncodingError:
    char = text[exc.start] if exc.start < len(text) else ""
    return Db0NameEncodingError(
        DB0_NAME_NOT_REPRESENTABLE,
        f"{what} {text!r} is not representable in cp1251 "
        f"(offending character U+{ord(char):04X} at position {exc.start}); "
        "nothing was written",
        offending=text,
    )


def encode_db0_name(rel_win: str) -> bytes:
    """Strict cp1251 encoding of one archive path (backslash separators)."""
    try:
        return rel_win.encode("cp1251")
    except UnicodeEncodeError as exc:
        raise _encode_char_error(rel_win, exc, "Archive path") from exc


def encode_db0_header(header_prefix: str) -> bytes:
    """Build the chunk-666 LTX header with a strictly encoded prefix."""
    header_str = (
        "[header]\r\n"
        "auto_load = true\r\n"
        "level_name = single\r\n"
        "level_ver = 1.0\r\n"
        "entry_point = $fs_root$\\gamedata\\\r\n"
        'creator = "Anomaly Studio v0.2.0-alpha (EternalPain)"\r\n'
        'link = "https://discord.com"\r\n'
    )
    prefix_field = ""
    if header_prefix:
        # LTX header is line-based: a newline here would inject keys.
        safe_prefix = sanitize_ltx_value(header_prefix)
        try:
            safe_prefix.encode("cp1251")
        except UnicodeEncodeError as exc:
            raise _encode_char_error(
                header_prefix, exc, "Archive header prefix") from exc
        prefix_field = f"prefix = {safe_prefix}\r\n"
    try:
        return (header_str + prefix_field).encode("cp1251")
    except UnicodeEncodeError as exc:  # pragma: no cover - static header is ASCII
        raise _encode_char_error(
            header_prefix, exc, "Archive header") from exc


def _pack_streaming(source_dir: Path, output_db0: Path,
                    header_prefix: str) -> Dict[str, Any]:
    """The original streaming pack, with strict cp1251 names/header.

    Raises :class:`Db0NameEncodingError` before opening the output when a
    name or the header is not cp1251-representable.
    """
    t0 = time.time()
    source_dir = Path(source_dir).resolve()
    output_db0 = Path(output_db0).resolve()
    output_db0.parent.mkdir(parents=True, exist_ok=True)

    # If source_dir has a `gamedata` child, pack relative to `gamedata`
    root_for_rel = source_dir / "gamedata" if (source_dir / "gamedata").is_dir() else source_dir

    files_to_pack: List[Tuple[str, Path]] = []
    skip_suffixes = (".bak", ".tmp", ".part", ".swp")
    for p in sorted(root_for_rel.rglob("*")):
        if (p.is_file() and not p.name.startswith(".")
                and not p.name.lower().endswith(skip_suffixes)):
            if not is_within(p, root_for_rel):
                # A symlink inside the project must not pull files from
                # outside the packed tree into the archive.
                logger.warning("Skipping %s: resolves outside %s", p, root_for_rel)
                continue
            rel = p.relative_to(root_for_rel).as_posix().replace("/", "\\").lower()
            files_to_pack.append((rel, p))

    # Encode the header and every name strictly before touching the output,
    # so an unencodable name can never leave a partially written archive.
    header_bytes = encode_db0_header(header_prefix)
    encoded_names = [(rel, encode_db0_name(rel)) for rel, _ in files_to_pack]

    chunk666_header = struct.pack("<II", 666, len(header_bytes))
    # Chunk 0 starts right after chunk 666
    chunk0_header_offset = 8 + len(header_bytes)
    payload_start_offset = chunk0_header_offset + 8

    # Streaming pack (performance/memory): pass 1 computes size+CRC
    # per file in chunks, pass 2 copies file contents in chunks.
    # Output bytes are identical to the old in-RAM join, but peak
    # memory no longer scales with archive size.
    toc_parts: List[bytes] = []
    cur_offset = payload_start_offset
    payload_size = 0
    for (rel_win, name_bytes), (_rel, fpath) in zip(encoded_names, files_to_pack):
        sz = 0
        crc = 0
        with open(fpath, "rb") as in_f:
            while True:
                chunk = in_f.read(1024 * 1024)
                if not chunk:
                    break
                sz += len(chunk)
                crc = zlib.crc32(chunk, crc)
        crc &= 0xFFFFFFFF
        # block_size = 4(s_real) + 4(s_compr) + 4(crc) + len(name_bytes) + 4(offset)
        block_size = 16 + len(name_bytes)
        entry_bin = (
            struct.pack("<HIII", block_size, sz, sz, crc)
            + name_bytes
            + struct.pack("<I", cur_offset)
        )
        toc_parts.append(entry_bin)
        cur_offset += sz
        payload_size += sz

    toc_blob = b"".join(toc_parts)
    chunk0_header = struct.pack("<II", 0, payload_size)
    # Uncompressed TOC chunk (chunk_id = 1, bit 31 = 0 -> Anomaly supports uncompressed TOC natively)
    chunk1_header = struct.pack("<II", 1, len(toc_blob))

    # Write via tmp file + os.replace: an interrupted pack never
    # truncates a previously exported archive at the target path.
    with atomic_output_path(output_db0) as tmp_out:
        with open(tmp_out, "wb") as out_f:
            out_f.write(chunk666_header)
            out_f.write(header_bytes)
            out_f.write(chunk0_header)
            for (_rel_win, _name_bytes), (_rel, fpath) in zip(encoded_names, files_to_pack):
                with open(fpath, "rb") as in_f:
                    while True:
                        chunk = in_f.read(1024 * 1024)
                        if not chunk:
                            break
                        out_f.write(chunk)
            out_f.write(chunk1_header)
            out_f.write(toc_blob)

    dt_ms = round((time.time() - t0) * 1000.0, 1)
    return {
        "ok": True,
        "output_db0": str(output_db0),
        "file_count": len(files_to_pack),
        "size_bytes": output_db0.stat().st_size,
        "elapsed_ms": dt_ms,
        "files": [x[0].replace("\\", "/") for x in files_to_pack],
    }


def pack_directory_to_db0(source_dir: Path, output_db0: Path,
                          header_prefix: str = "") -> Dict[str, Any]:
    """Pack *source_dir* into *output_db0*, failing closed on bad names.

    Returns ``ok=False`` with ``code=DB0_NAME_NOT_REPRESENTABLE`` and
    ``written_files=[]`` when any TOC entry name or the header prefix is not
    representable in cp1251; the output archive is not created or modified.
    """
    try:
        return _pack_streaming(Path(source_dir), Path(output_db0),
                               header_prefix or "")
    except Db0NameEncodingError as exc:
        return {
            "ok": False,
            "code": exc.code,
            "error": str(exc),
            "http_status": 400,
            "output_db0": str(Path(output_db0)),
            "file_count": 0,
            "written_files": [],
        }