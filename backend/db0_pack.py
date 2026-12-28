#!/usr/bin/env python3
"""Packing a gamedata tree into a compatible S.T.A.L.K.E.R. Anomaly .db0."""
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

def pack_directory_to_db0(source_dir: Path, output_db0: Path, header_prefix: str = "") -> Dict[str, Any]:
    """
    Packs a `gamedata/` folder into a valid S.T.A.L.K.E.R. Anomaly 1.5.3 `.db0` archive:
    - Chunk 666: `[header]\nauto_load = true\nlevel_name = single\n...`
    - Chunk 0: Uncompressed file payload stream (100% compatible with Anomaly 1.5.3 CFileSystem::Register)
    - Chunk 1 (uncompressed TOC): `[uint16 block_size][uint32 size_real][uint32 size_compr][uint32 crc32][char name[]][uint32 offset]`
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

    header_str = (
        "[header]\r\n"
        "auto_load = true\r\n"
        "level_name = single\r\n"
        "level_ver = 1.0\r\n"
        "entry_point = $fs_root$\\gamedata\\\r\n"
        "creator = \"Anomaly Studio v0.2.0-alpha (EternalPain)\"\r\n"
        "link = \"https://discord.com\"\r\n"
    )
    if header_prefix:
        # LTX header is line-based: a newline here would inject keys.
        header_str += f"prefix = {sanitize_ltx_value(header_prefix)}\r\n"
    header_bytes = header_str.encode("cp1251", errors="replace")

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
    for rel_win, fpath in files_to_pack:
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
        name_bytes = rel_win.encode("cp1251", errors="replace")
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
            for _rel_win, fpath in files_to_pack:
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
