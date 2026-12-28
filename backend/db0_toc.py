#!/usr/bin/env python3
"""TOC parsing and entry extraction for S.T.A.L.K.E.R. .db0 archives."""
from __future__ import annotations

import ctypes
import logging
import os
import struct
import zlib
from dataclasses import dataclass
from typing import List, Optional

from db0_lzo import _decompress_lzhuf, _lzo, lzo1x_decompress_py
from db0_limits import MAX_ENTRY_SIZE, MAX_TOC_ENTRIES, MAX_TOC_SIZE

logger = logging.getLogger(__name__)

@dataclass
class Db0Entry:
    vfs_path: str
    archive_path: str
    offset: int
    size_real: int
    size_compr: int
    crc: int
    prefix: str


def normalize_vfs_path(path_str: str) -> str:
    p = path_str.strip().replace("\\", "/").lower()
    while p.startswith("/"):
        p = p[1:]
    if p.startswith("gamedata/"):
        p = p[len("gamedata/"):]
    return p


def infer_archive_prefix(archive_path: str) -> str:
    """
    In Anomaly 1.5.3:
    - `db/configs/configs.db0` has `[header] prefix = configs` (or files relative to configs/)
    - We read chunk 666 (`[header]`) if present to get exact `prefix`!
    """
    return ""


def read_archive_header_prefix(f, chunk_size: int) -> str:
    try:
        raw = f.read(chunk_size).decode("cp1251", errors="ignore")
        for line in raw.splitlines():
            line = line.strip()
            if line.lower().startswith("prefix"):
                parts = line.split("=", 1)
                if len(parts) == 2:
                    pref = parts[1].strip().replace("\\", "/").strip("/")
                    if pref.lower().startswith("gamedata/"):
                        pref = pref[len("gamedata/"):]
                    elif pref.lower() == "gamedata":
                        pref = ""
                    return pref.lower()
    except Exception:
        logger.debug("Could not parse archive header prefix", exc_info=True)
    return ""


def parse_toc_bytes(toc: bytes, archive_path: str, prefix: str) -> List[Db0Entry]:
    entries: List[Db0Entry] = []
    p, n = 0, len(toc)
    while p + 2 <= n:
        bsz = struct.unpack_from("<H", toc, p)[0]
        p += 2
        if bsz < 16 or p + bsz > n:
            break
        s_real, s_compr, crc = struct.unpack_from("<III", toc, p)
        name_len = bsz - 16
        raw_name = toc[p + 12 : p + 12 + name_len].decode("cp1251", errors="replace").rstrip("\x00")
        offset = struct.unpack_from("<I", toc, p + 12 + name_len)[0]
        rel = normalize_vfs_path(raw_name)
        # Some packers (e.g. New Levels) store explicit directory
        # entries ("levels/promzona/").  They are not files: keeping
        # them made the mount materialize a 0-byte *file* named like
        # the level directory, after which every real level file
        # failed with NotADirectory and the level silently 404'd.
        # Zero-byte *files* (no trailing slash) stay real entries.
        if not rel or rel.endswith("/"):
            p += bsz
            continue
        if prefix and not rel.startswith(prefix + "/"):
            vfs_path = f"{prefix}/{rel}" if rel else prefix
        else:
            vfs_path = rel
        if len(entries) >= MAX_TOC_ENTRIES:
            logger.warning("TOC entry cap (%d) reached for %s", MAX_TOC_ENTRIES, archive_path)
            break
        entries.append(
            Db0Entry(
                vfs_path=vfs_path,
                archive_path=archive_path,
                offset=offset,
                size_real=s_real,
                size_compr=s_compr,
                crc=crc,
                prefix=prefix,
            )
        )
        p += bsz
    return entries


def read_db0_toc(archive_path: str) -> List[Db0Entry]:
    sz = os.path.getsize(archive_path)
    prefix = ""
    with open(archive_path, "rb") as f:
        pos = 0
        while pos + 8 <= sz:
            f.seek(pos)
            hdr = f.read(8)
            if len(hdr) < 8:
                return []
            cid, csz = struct.unpack("<II", hdr)
            comp = bool(cid & 0x80000000)
            chunk_id = cid & 0x7FFFFFFF
            if csz > sz - pos - 8:
                logger.warning("Truncated chunk id=%d size=%d in %s", chunk_id, csz, archive_path)
                return []
            if chunk_id == 666 and not comp and csz <= 4096:
                prefix = read_archive_header_prefix(f, csz)
            elif chunk_id == 1:
                if csz > MAX_TOC_SIZE:
                    return []
                raw_bytes = f.read(csz)
                if len(raw_bytes) != csz:
                    return []
                if not comp:
                    toc = raw_bytes
                else:
                    toc = _decompress_lzhuf(raw_bytes)
                    if not toc:
                        return []
                return parse_toc_bytes(toc, archive_path, prefix)
            pos += 8 + csz
    return []


def extract_db0_entry(entry: Db0Entry) -> bytes:
    if (
        entry.size_real < 0 or entry.size_compr < 0 or entry.offset < 0
        or entry.size_real > MAX_ENTRY_SIZE or entry.size_compr > MAX_ENTRY_SIZE
    ):
        raise RuntimeError(
            f"Refusing implausible entry size for {entry.vfs_path} "
            f"(real={entry.size_real}, compr={entry.size_compr}, offset={entry.offset})"
        )
    if entry.size_real == 0:
        if entry.size_compr != 0:
            raise RuntimeError(
                f"Inconsistent empty entry {entry.vfs_path}: size_compr={entry.size_compr}"
            )
        if entry.crc:
            raise RuntimeError(
                f"CRC32 mismatch for empty entry {entry.vfs_path} in "
                f"{os.path.basename(entry.archive_path)}: TOC has "
                f"0x{entry.crc & 0xFFFFFFFF:08x}, computed 0x00000000"
            )
        return b""
    if entry.offset == 0 or entry.size_compr == 0:
        raise RuntimeError(
            f"Entry {entry.vfs_path} claims {entry.size_real} bytes but "
            f"offset={entry.offset} size_compr={entry.size_compr}"
        )
    with open(entry.archive_path, "rb") as f:
        f.seek(entry.offset)
        comp = f.read(entry.size_compr)
    if len(comp) != entry.size_compr:
        raise RuntimeError(
            f"Truncated archive entry {entry.vfs_path}: wanted "
            f"{entry.size_compr} bytes, got {len(comp)}"
        )

    # CRC 0 is treated as "not recorded" (old/crafted TOCs); the packer
    # always writes a real CRC32, and zlib's real CRC for non-empty data
    # only coincides with 0 for 1 in 2^32 payloads.
    crc_mismatch: Optional[str] = None

    def _accept(data: bytes, method: str) -> Optional[bytes]:
        nonlocal crc_mismatch
        if len(data) != entry.size_real:
            return None
        if entry.crc:
            expected = entry.crc & 0xFFFFFFFF
            actual = zlib.crc32(data) & 0xFFFFFFFF
            if actual != expected:
                crc_mismatch = (
                    f"CRC32 mismatch for {entry.vfs_path} in "
                    f"{os.path.basename(entry.archive_path)} ({method}): "
                    f"TOC has 0x{expected:08x}, computed 0x{actual:08x}")
                return None
        return data

    if entry.size_real == entry.size_compr:
        accepted = _accept(comp, "stored")
        if accepted is not None:
            return accepted
        raise RuntimeError(crc_mismatch or (
            f"Stored entry {entry.vfs_path} has wrong size"))
    # Try LZO1X first (standard Anomaly/CoP chunk payload compression)
    rc = None
    if _lzo is not None:
        out_buf = ctypes.create_string_buffer(entry.size_real + 64)
        out_len = ctypes.c_size_t(entry.size_real + 64)
        rc = _lzo.lzo1x_decompress_safe(comp, len(comp), out_buf, ctypes.byref(out_len), None)
        if rc == 0 and out_len.value == entry.size_real:
            accepted = _accept(out_buf.raw[: entry.size_real], "LZO native")
            if accepted is not None:
                return accepted
    # Pure-Python LZO as second attempt (also when native LZO failed)
    try:
        py_out = lzo1x_decompress_py(comp, entry.size_real)
    except ValueError:
        logger.debug(
            "Pure-Python LZO failed for %s, trying LZHUF fallback",
            entry.vfs_path, exc_info=True,
        )
    else:
        accepted = _accept(py_out, "LZO python")
        if accepted is not None:
            return accepted
    # Fallback: LZHUF if compressed with xr_compress LZHUF
    res = _decompress_lzhuf(comp, max_size=MAX_ENTRY_SIZE)
    if res is not None and len(res) == entry.size_real:
        accepted = _accept(res, "LZHUF")
        if accepted is not None:
            return accepted
    if crc_mismatch:
        raise RuntimeError(crc_mismatch)
    raise RuntimeError(f"Failed to decompress {entry.vfs_path} from {os.path.basename(entry.archive_path)} (LZO rc={rc})")
