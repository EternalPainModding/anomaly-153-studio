#!/usr/bin/env python3
"""
Anomaly Studio v0.2.0-alpha — Direct .db0 Virtual File System (VFS) & Packer
============================================================================
Reads and packs S.T.A.L.K.E.R. Anomaly 1.5.3 `.db0` archives directly from the
user's installation (`<anomaly_path>/db/**/*.db*` and `<anomaly_path>/mods/*.db*`)
plus active project overrides (`projects/<project>/gamedata/`), with ZERO
dependency on any `unpacked/` directory.

Author / Credits: EternalPain
"""
from __future__ import annotations
import ctypes
import hashlib
import ctypes.util
import glob
import json
import logging
import os
import re
import struct
import sys
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from studio_root import get_studio_root  # noqa: E402
from path_security import PathTraversalError, is_within, safe_join, sanitize_component, sanitize_ltx_value  # noqa: E402
from atomic_io import atomic_copy_file, atomic_output_path, atomic_write_bytes, atomic_write_text  # noqa: E402

logger = logging.getLogger(__name__)

STUDIO_ROOT = get_studio_root()
NATIVE_DIR = STUDIO_ROOT / "backend" / "native"
CACHE_DIR = STUDIO_ROOT / ".studio_cache"

# Sanity caps for untrusted archive metadata (a crafted .db0 must not be
# able to force multi-GB allocations).
MAX_ENTRY_SIZE = 512 * 1024 * 1024
MAX_TOC_SIZE = 64 * 1024 * 1024
MAX_TOC_ENTRIES = 500_000
MAX_VFS_ENTRIES = 1_000_000
MAX_MOUNT_FILES = 20_000
MAX_MOUNT_TOTAL_BYTES = 4 * 1024 * 1024 * 1024

_DB0_NAME_RE = re.compile(r"^.+\.db\d+$", re.IGNORECASE)


def is_db0_archive_path(path: Any) -> bool:
    """True only for real Anomaly archive names such as ``configs.db0``.

    The old ``*.db*`` glob also indexed ``foo.db0.tmp``, ``x.dbx`` and
    backups.  Require a numeric archive suffix and a regular file."""
    name = Path(path).name
    if not name or name.startswith(".") or not _DB0_NAME_RE.match(name):
        return False
    try:
        return Path(path).is_file()
    except OSError:
        return False

# Native helpers are OPTIONAL.  The studio must import and start on
# Windows, macOS and Linux distributions without the bundled .so or a
# system liblzo2; missing pieces degrade to clear errors / fallbacks
# instead of crashing the whole backend at import time.
NATIVE_WARNINGS: List[str] = []


def _load_libxr():
    """Load the bundled LZHUF helper if present and loadable, else None."""
    candidates = []
    if os.name == "nt":
        candidates.append(NATIVE_DIR / "xr_unpack.dll")
    elif sys.platform == "darwin":
        candidates.append(NATIVE_DIR / "libxr_unpack.dylib")
    else:
        candidates.append(NATIVE_DIR / "libxr_unpack.so")
    for cand in candidates:
        if not cand.is_file():
            continue
        try:
            lib = ctypes.CDLL(str(cand))
            lib.xr_decompress_lzhuf.argtypes = [
                ctypes.c_void_p,
                ctypes.c_uint32,
                ctypes.POINTER(ctypes.c_uint32),
            ]
            lib.xr_decompress_lzhuf.restype = ctypes.c_void_p
            lib.xr_free_buf.argtypes = [ctypes.c_void_p]
            return lib
        except (OSError, AttributeError) as exc:
            logger.warning("Could not load native LZHUF helper %s: %s", cand, exc)
            NATIVE_WARNINGS.append(f"Could not load {cand.name}: {exc}")
            return None
    NATIVE_WARNINGS.append(
        "Native LZHUF helper (libxr_unpack) not available for this platform; "
        "archives with LZHUF-compressed TOCs cannot be read."
    )
    return None


def _load_lzo():
    """Find a system liblzo2 via the platform library search, else None."""
    names = []
    found = ctypes.util.find_library("lzo2")
    if found:
        names.append(found)
    if os.name == "nt":
        names += ["lzo2.dll", "liblzo2-2.dll"]
    elif sys.platform == "darwin":
        names += ["liblzo2.2.dylib", "liblzo2.dylib"]
    else:
        names += [
            "liblzo2.so.2",
            "/usr/lib64/liblzo2.so.2",
            "/usr/lib/liblzo2.so.2",
            "/usr/lib/x86_64-linux-gnu/liblzo2.so.2",
        ]
    for name in names:
        try:
            lib = ctypes.CDLL(name)
            lib.lzo1x_decompress_safe.argtypes = [
                ctypes.c_void_p,
                ctypes.c_size_t,
                ctypes.c_void_p,
                ctypes.POINTER(ctypes.c_size_t),
                ctypes.c_void_p,
            ]
            lib.lzo1x_decompress_safe.restype = ctypes.c_int
            return lib
        except (OSError, AttributeError) as exc:
            logger.debug("liblzo2 candidate %s not loadable: %s", name, exc)
            continue
    NATIVE_WARNINGS.append(
        "System liblzo2 not found; using the built-in pure-Python LZO1X decoder."
    )
    return None


_libxr = _load_libxr()
_lzo = _load_lzo()


def lzo1x_decompress_py(data: bytes, expected_size: int) -> bytes:
    """Pure-Python LZO1X decompressor (fallback when liblzo2 is missing).

    Implements the standard LZO1X stream format.  Raises ValueError on
    malformed input or when the output does not match *expected_size*.
    """
    if expected_size < 0 or expected_size > MAX_ENTRY_SIZE:
        raise ValueError(f"Implausible decompressed size: {expected_size}")
    out = bytearray()
    ip = 0
    n = len(data)

    def _byte() -> int:
        nonlocal ip
        if ip >= n:
            raise ValueError("Truncated LZO stream")
        b = data[ip]
        ip += 1
        return b

    def _copy_literals(count: int) -> None:
        nonlocal ip
        if count < 0 or ip + count > n:
            raise ValueError("Truncated LZO literal run")
        # Reject BEFORE copying: a crafted run must not allocate
        # far beyond the declared output size first.
        if len(out) + count > expected_size:
            raise ValueError("LZO output exceeds expected size")
        out.extend(data[ip:ip + count])
        ip += count

    def _copy_match(offset: int, length: int) -> None:
        if offset <= 0 or offset > len(out):
            raise ValueError("Invalid LZO match offset")
        if length < 0 or len(out) + length > expected_size:
            raise ValueError("LZO output exceeds expected size")
        start = len(out) - offset
        for i in range(length):
            out.append(out[start + i])

    if n == 0:
        if expected_size == 0:
            return b""
        raise ValueError("Empty LZO stream")

    first = _byte()
    if first > 17:
        _copy_literals(first - 17)
        if ip >= n:
            return _finish_lzo(out, expected_size)
        state = _byte()
        if state < 16:
            raise ValueError("Invalid LZO stream after initial literals")
    else:
        state = first

    while True:
        t = state
        if t >= 16:
            if t >= 64:
                length = (t >> 5) - 1
                offset = 1 + ((t >> 2) & 0x07) + (_byte() << 3)
                _copy_match(offset, length + 2)
                state = t & 0x03
            elif t >= 32:
                length = t & 0x1F
                if length == 0:
                    while True:
                        b = _byte()
                        if b:
                            length += 31 + b
                            break
                        length += 255
                        if length > expected_size:
                            raise ValueError("LZO match length exceeds expected size")
                length += 2
                lo = _byte()
                hi = _byte()
                offset = ((hi << 6) | (lo >> 2)) + 1
                _copy_match(offset, length)
                state = lo & 0x03
            elif t >= 16:
                length = t & 0x07
                if length == 0:
                    while True:
                        b = _byte()
                        if b:
                            length += 7 + b
                            break
                        length += 255
                        if length > expected_size:
                            raise ValueError("LZO match length exceeds expected size")
                length += 2
                lo = _byte()
                hi = _byte()
                offset = ((t & 0x08) << 11) + (hi << 6) + (lo >> 2)
                if offset == 0:
                    break  # end-of-stream marker
                _copy_match(offset, length)
                state = lo & 0x03
            if state == 0:
                state = _byte()
                continue
            _copy_literals(state)
            state = _byte()
            continue
        # Literal run (t < 16)
        if t == 0:
            length = 0
            while True:
                b = _byte()
                if b:
                    length += 15 + b
                    break
                length += 255
                if length > expected_size:
                    raise ValueError("LZO literal length exceeds expected size")
            _copy_literals(length + 3)
        else:
            _copy_literals(t + 3)
        state = _byte()
        if state < 16:
            # Short match following a literal run
            offset = 1 + (state >> 2) + (_byte() << 2)
            _copy_match(offset, 3)
            state = state & 0x03
            if state == 0:
                state = _byte()
                continue
            _copy_literals(state)
            state = _byte()
    return _finish_lzo(out, expected_size)


def _finish_lzo(out: bytearray, expected_size: int) -> bytes:
    if len(out) != expected_size:
        raise ValueError(
            f"LZO output size {len(out)} != expected {expected_size}"
        )
    return bytes(out)


def _decompress_lzhuf(data: bytes, max_size: int = MAX_TOC_SIZE) -> Optional[bytes]:
    if _libxr is None or not data:
        return None
    raw = ctypes.create_string_buffer(data, len(data))
    out_sz = ctypes.c_uint32(0)
    ptr = _libxr.xr_decompress_lzhuf(raw, len(data), ctypes.byref(out_sz))
    if not ptr or out_sz.value == 0 or out_sz.value > max_size:
        if ptr:
            _libxr.xr_free_buf(ptr)
        return None
    try:
        return ctypes.string_at(ptr, out_sz.value)
    finally:
        _libxr.xr_free_buf(ptr)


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


class AnomalyDb0VFS:
    """
    High-speed indexed VFS over all packed Anomaly `.db0` archives + project overrides.
    Never touches or requires any `unpacked/` folder.
    """

    def __init__(self, anomaly_path: str, mo2_path: str = "", log_fn: Optional[Callable[[str, str, str], None]] = None):
        self.anomaly_path = anomaly_path
        self.mo2_path = mo2_path
        self.log_fn = log_fn
        self.entries: Dict[str, Db0Entry] = {}
        self.archive_counts: Dict[str, int] = {}
        self.total_archives = 0
        self.scan_ms = 0.0
        self._text_cache: Dict[str, str] = {}
        # Derived lookup indexes (level -> entries, texture suffix ->
        # entry), built lazily once per index generation.  Without
        # them ensure_vfs_level() and the texture fallback scanned
        # every VFS entry per call: at vanilla scale (~100k entries)
        # one texture miss cost ~19 ms, so an atlas build with 256
        # mostly-missing textures burned ~5 s on pure scanning.
        self._generation = 0
        self._derived_key: Optional[Tuple[int, int]] = None
        self._level_map: Dict[str, List[Tuple[str, Db0Entry]]] = {}
        self._tex_suffix_map: Dict[str, str] = {}
        self._archive_sig: list = []
        # Guards entries/archive_counts/_text_cache.  RLock because
        # read_text() re-enters via read_bytes() on the same thread.
        self._lock = threading.RLock()

    def _log(self, level: str, msg_en: str, msg_ru: str = "") -> None:
        if self.log_fn:
            self.log_fn(level, msg_en, msg_ru or msg_en)

    def build_index(self, force_rescan: bool = False) -> Dict[str, Any]:
        # Serialize index rebuilds; readers snapshot entries under the
        # same lock and decompress outside it.
        with self._lock:
            return self._build_index_locked(force_rescan=force_rescan)

    def _build_index_locked(self, force_rescan: bool = False) -> Dict[str, Any]:
        t0 = time.time()
        self.entries.clear()
        self.archive_counts.clear()
        self._text_cache.clear()
        self._generation += 1
        self._derived_key = None

        from settings_service import _normalize_anomaly_root
        if self.anomaly_path:
            self.anomaly_path = _normalize_anomaly_root(self.anomaly_path)
        anom_root = Path(self.anomaly_path) if self.anomaly_path else Path("")
        db_dir = anom_root / "db"
        mods_dir = anom_root / "mods"
        if not self.anomaly_path or (
            not db_dir.is_dir()
            and not any(is_db0_archive_path(p)
                        for p in anom_root.glob("*.db*"))
            and not (anom_root / "gamedata").is_dir()
        ):
            self._log(
                "ERROR",
                f"Anomaly db/ directory not found at: {db_dir}",
                f"Папка db/ Anomaly не найдена по пути: {db_dir}",
            )
            return {"ok": False, "archives": 0, "files": 0}

        # Collect archives in Anomaly load priority order: db/** (or direct *.db*) then mods/**
        if db_dir.is_dir():
            db_files = sorted(
                p for p in glob.glob(str(db_dir / "**" / "*.db*"), recursive=True)
                if is_db0_archive_path(p))
        else:
            db_files = sorted(
                p for p in glob.glob(str(anom_root / "**" / "*.db*"), recursive=True)
                if is_db0_archive_path(p))
        if mods_dir.is_dir():
            db_files.extend(sorted(
                p for p in glob.glob(str(mods_dir / "**" / "*.db*"), recursive=True)
                if is_db0_archive_path(p)))

        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        cache_file = CACHE_DIR / "db0_vfs_index.json"

        # Check fast signature cache
        sig = [(p, os.path.getsize(p), os.stat(p).st_mtime_ns) for p in db_files if os.path.isfile(p)]
        self._archive_sig = sig
        if sig and not force_rescan and cache_file.is_file():
            try:
                cached = json.loads(cache_file.read_text(encoding="utf-8"))
                if cached.get("sig") == [list(x) for x in sig]:
                    for item in cached.get("entries", [])[:MAX_VFS_ENTRIES]:
                        e = Db0Entry(*item)
                        # Caches written before directory entries were
                        # filtered still contain them; never resurrect
                        # a "levels/<name>/" pseudo-file from cache.
                        if not e.vfs_path or e.vfs_path.endswith("/"):
                            continue
                        self.entries[e.vfs_path] = e
                    self.archive_counts = cached.get("archive_counts", {})
                    self.total_archives = len(sig)
                    self.scan_ms = round((time.time() - t0) * 1000.0, 1)
                    self._log(
                        "INFO",
                        f"Loaded .db0 VFS index from cache: {len(self.entries)} files across {self.total_archives} packed .db0 archives ({self.scan_ms} ms, 0 unpacked dependencies).",
                        f"Индекс .db0 VFS загружен из кэша: {len(self.entries)} файлов в {self.total_archives} архивах .db0 ({self.scan_ms} мс, без папки unpacked).",
                    )
                    return {"ok": True, "archives": self.total_archives, "files": len(self.entries), "scan_ms": self.scan_ms, "cached": True}
            except Exception:
                logger.warning(
                    "VFS index cache %s unreadable, rescanning archives",
                    cache_file, exc_info=True,
                )

        for p in db_files:
            if not os.path.isfile(p):
                continue
            ents = read_db0_toc(p)
            self.archive_counts[os.path.basename(p)] = len(ents)
            for e in ents:
                # Zero-byte files are real entries: exists()/read
                # must not pretend they are missing.
                if len(self.entries) >= MAX_VFS_ENTRIES and e.vfs_path not in self.entries:
                    logger.warning("VFS entry cap (%d) reached", MAX_VFS_ENTRIES)
                    break
                self.entries[e.vfs_path] = e

        self.total_archives = len(sig)
        self.scan_ms = round((time.time() - t0) * 1000.0, 1)

        try:
            serializable = [
                [e.vfs_path, e.archive_path, e.offset, e.size_real, e.size_compr, e.crc, e.prefix]
                for e in self.entries.values()
            ]
            atomic_write_text(
                cache_file,
                json.dumps({"sig": [list(x) for x in sig], "archive_counts": self.archive_counts, "entries": serializable}),
                encoding="utf-8",
            )
        except Exception:
            logger.warning(
                "Could not write VFS index cache %s", cache_file, exc_info=True
            )

        self._log(
            "INFO",
            f"Indexed {len(self.entries)} files directly from {self.total_archives} packed .db0 archives in {self.scan_ms} ms.",
            f"Проиндексировано {len(self.entries)} файлов напрямую из {self.total_archives} архивов .db0 за {self.scan_ms} мс.",
        )
        return {"ok": True, "archives": self.total_archives, "files": len(self.entries), "scan_ms": self.scan_ms, "cached": False}

    def _project_candidate(self, norm: str, project_gamedata: Path) -> Optional[Path]:
        # norm comes from callers/archives: never let ../ escape the
        # project gamedata directory.
        try:
            return safe_join(project_gamedata, norm)
        except PathTraversalError:
            logger.warning("Blocked VFS path escaping project gamedata: %r", norm)
            return None

    def entries_snapshot(self) -> Dict[str, Db0Entry]:
        """Shallow copy of the indexed entry table, taken under the lock.

        Callers that iterate or look up many entries outside a single
        VFS method (config index, file listings, diagnostics) must use
        this instead of reading ``self.entries`` directly: a concurrent
        ``build_index()`` clears and refills that dict, which used to
        raise ``RuntimeError: dictionary changed size during iteration``
        or ``KeyError`` mid-scan.  Entries themselves are immutable.
        """
        with self._lock:
            return dict(self.entries)

    def exists(self, vfs_path: str, project_gamedata: Optional[Path] = None) -> bool:
        norm = normalize_vfs_path(vfs_path)
        if project_gamedata:
            cand = self._project_candidate(norm, project_gamedata)
            if cand is not None and cand.is_file():
                return True
        with self._lock:
            return norm in self.entries

    def read_bytes(self, vfs_path: str, project_gamedata: Optional[Path] = None) -> bytes:
        norm = normalize_vfs_path(vfs_path)
        if project_gamedata:
            cand = self._project_candidate(norm, project_gamedata)
            if cand is not None and cand.is_file():
                return cand.read_bytes()
        with self._lock:
            entry = self.entries.get(norm)
        if not entry:
            raise FileNotFoundError(f"VFS file not found in .db0 archives: {norm}")
        # Decompress outside the lock: entries are immutable snapshots.
        return extract_db0_entry(entry)

    def read_text(self, vfs_path: str, project_gamedata: Optional[Path] = None, encoding: str = "cp1251") -> str:
        norm = normalize_vfs_path(vfs_path)
        if project_gamedata:
            cand = self._project_candidate(norm, project_gamedata)
            if cand is not None and cand.is_file():
                raw = cand.read_bytes()
                try:
                    return raw.decode("utf-8")
                except UnicodeDecodeError:
                    return raw.decode(encoding, errors="replace")
        cache_key = f"{norm}:{encoding}"
        with self._lock:
            cached = self._text_cache.get(cache_key)
        if cached is not None:
            return cached
        raw = self.read_bytes(norm)
        try:
            txt = raw.decode("utf-8")
        except UnicodeDecodeError:
            txt = raw.decode(encoding, errors="replace")
        with self._lock:
            if len(self._text_cache) < 2048:
                self._text_cache[cache_key] = txt
        return txt

    def _derived_indexes(self) -> None:
        """Build level/texture lookup maps once per index generation.

        Caller must hold ``self._lock``.  First entry wins for texture
        suffixes, matching the old linear-scan order exactly.
        """
        key = (self._generation, len(self.entries))
        if self._derived_key == key:
            return
        level_map: Dict[str, List[Tuple[str, Db0Entry]]] = {}
        tex_map: Dict[str, str] = {}
        for k, entry in self.entries.items():
            if k.startswith("levels/"):
                parts = k.split("/", 2)
                if len(parts) == 3 and parts[1]:
                    level_map.setdefault(parts[1], []).append((k, entry))
            elif k.startswith("textures/") and k.endswith(".dds"):
                rel = k[len("textures/"):]
                tex_map.setdefault("/" + rel, k)
                tex_map.setdefault("/" + rel.rsplit("/", 1)[-1], k)
        self._level_map = level_map
        self._tex_suffix_map = tex_map
        self._derived_key = key

    def level_entries(self, level_lower: str) -> List[Tuple[str, Db0Entry]]:
        with self._lock:
            self._derived_indexes()
            return list(self._level_map.get(level_lower, ()))

    def find_texture_entry(self, clean_lower: str) -> Optional[str]:
        """VFS key for a texture rel-path, full-path match preferred
        over a bare basename match (same order as the old scan)."""
        with self._lock:
            self._derived_indexes()
            hit = self._tex_suffix_map.get("/" + clean_lower + ".dds")
            if hit is not None:
                return hit
            return self._tex_suffix_map.get(
                "/" + clean_lower.rsplit("/", 1)[-1] + ".dds"
            )

    def list_matching(self, prefix: str = "", suffix: str = "", limit: int = 5000) -> List[str]:
        pref = normalize_vfs_path(prefix)
        suf = suffix.lower()
        out: List[str] = []
        with self._lock:
            keys = list(self.entries.keys())
        for k in keys:
            if pref and not k.startswith(pref):
                continue
            if suf and not k.endswith(suf):
                continue
            out.append(k)
            if len(out) >= limit:
                break
        out.sort()
        return out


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


VFS_MOUNT_DIR = CACHE_DIR / "vfs_mount"
_GLOBAL_VFS: Optional[AnomalyDb0VFS] = None
# Serializes creation/reload of the global VFS.  RLock: get_global_vfs
# -> ensure_core_configs_mounted -> (only with vfs=None) get_global_vfs.
_GLOBAL_VFS_LOCK = threading.RLock()
# Serializes materialization into the shared vfs_mount cache dir.
# Lock ordering: _GLOBAL_VFS_LOCK before _MOUNT_LOCK; the ensure_*
# helpers resolve the VFS *before* taking _MOUNT_LOCK to keep it so.
_MOUNT_LOCK = threading.RLock()
# Paket P cold start: the global mount lock also serialised the
# archive extraction of *different* files, which is the cold atlas
# bottleneck (collaider: ~14 s for two pages of packed textures,
# unchanged by parallel tile preparation because every tile waited
# on this lock to extract).  Extraction itself is thread-safe (own
# file handle/buffers per entry), so materialisation now serialises
# per destination via striped locks: same dest = same stripe (no
# duplicate extract/backup race), different dests extract in
# parallel.  _MOUNT_LOCK still guards mount repair and the batch
# mounts (core configs / whole level) as a whole, so marker and
# fast-path semantics are unchanged; Paket Q parallelises the
# extraction *inside* a batch mount (see _MountBatch).  Lock
# ordering: _MOUNT_LOCK before a dest stripe, never the reverse.
_DEST_LOCKS = [threading.Lock() for _ in range(64)]
# Paket Q batch mounts: extraction/copy jobs inside one batch mount
# run in parallel under a hard worker cap, with a global semaphore
# so concurrent batch mounts (core + level) cannot multiply it.
MOUNT_BATCH_WORKERS = min(4, os.cpu_count() or 1)
_MOUNT_BATCH_SEMAPHORE = threading.BoundedSemaphore(MOUNT_BATCH_WORKERS)
# Jobs are planned and flushed in chunks: the byte budget keeps its
# historic meaning (bytes actually written) because each chunk's
# results are known before the next chunk is planned, and archive
# override order across chunks is preserved by the chunk barrier.
_MOUNT_BATCH_CHUNK = 128


def _dest_lock(dest: Path) -> threading.Lock:
    return _DEST_LOCKS[hash(str(dest)) % len(_DEST_LOCKS)]


class _MountBatch:
    """Parallel extraction jobs for one batch mount (Paket Q).

    Planning (budget accounting, mount repair, destination dedupe)
    stays sequential in the caller under _MOUNT_LOCK; only the
    extraction/copy work runs in worker threads, capped by
    MOUNT_BATCH_WORKERS and the global batch semaphore.  Each job
    returns the bytes it actually wrote (0 when the destination was
    already current), which is what the mount byte budget counts --
    exactly as the sequential loop counted it, chunk by chunk.

    A destination planned twice in one chunk (the same vfs_path in
    two core archives) keeps only the winning job: the first when
    refresh is off (existing/first file wins), the last when
    refresh is on (later archive overrides).  Across chunks the
    barrier preserves archive order.  Job failures are logged per
    file and the first one is re-raised after the chunk finishes,
    so a failed batch mount never writes its marker / ensured memo
    and never reports fake success; files already written stay
    (the sequential loop left the same partial state)."""

    def __init__(self, label: str, refresh: bool):
        self.label = label
        self.refresh = refresh
        self.written_bytes = 0
        self._jobs: List[Tuple[Path, int, Callable[[], int]]] = []
        self._by_dest: Dict[Path, int] = {}
        self._planned_bytes = 0

    def budget_exceeded(self, count: int, size: int) -> bool:
        return (count >= MAX_MOUNT_FILES
                or self.written_bytes + self._planned_bytes + size
                > MAX_MOUNT_TOTAL_BYTES)

    def add(self, dest: Path, size: int, job: Callable[[], int]) -> None:
        size = max(0, size)
        idx = self._by_dest.get(dest)
        if idx is not None:
            if not self.refresh:
                return  # first archive wins, as sequentially
            old_size = self._jobs[idx][1]
            self._planned_bytes += size - old_size
            self._jobs[idx] = (dest, size, job)
            return
        self._by_dest[dest] = len(self._jobs)
        self._jobs.append((dest, size, job))
        self._planned_bytes += size
        if len(self._jobs) >= _MOUNT_BATCH_CHUNK:
            self.flush()

    def flush(self) -> None:
        if not self._jobs:
            return
        jobs, self._jobs = self._jobs, []
        self._by_dest = {}
        self._planned_bytes = 0

        def run(job):
            with _MOUNT_BATCH_SEMAPHORE:
                return job()

        results: List[Optional[int]] = [None] * len(jobs)
        errors: List[Tuple[Path, BaseException]] = []
        if MOUNT_BATCH_WORKERS > 1 and len(jobs) > 1:
            with ThreadPoolExecutor(
                    max_workers=MOUNT_BATCH_WORKERS) as pool:
                futures = [pool.submit(run, job) for _d, _s, job in jobs]
                for i, fut in enumerate(futures):
                    try:
                        results[i] = fut.result()
                    except BaseException as exc:  # noqa: BLE001
                        errors.append((jobs[i][0], exc))
        else:
            for i, (_d, _s, job) in enumerate(jobs):
                try:
                    results[i] = run(job)
                except BaseException as exc:  # noqa: BLE001
                    errors.append((jobs[i][0], exc))
        self.written_bytes += sum(r or 0 for r in results)
        if errors:
            for dest, exc in errors:
                logger.error("%s mount failed for %s: %r",
                             self.label, dest, exc)
            logger.error("%s mount: %d of %d files failed in this "
                         "chunk; aborting without success marker",
                         self.label, len(errors), len(jobs))
            raise errors[0][1]


def get_vfs_mount_dir() -> Path:
    VFS_MOUNT_DIR.mkdir(parents=True, exist_ok=True)
    return VFS_MOUNT_DIR


def _repair_mount_dest(mount: Path, dest: Path) -> bool:
    """Repair a broken materialization below the managed mount dir.

    Directory TOC entries used to be written as 0-byte files, so e.g.
    ``vfs_mount/levels/promzona`` can exist as a file where a directory
    belongs (and vice versa an empty directory where a file belongs).
    The mount dir is a pure cache, so removing such blockers is safe.
    Returns False when a non-empty directory blocks a file path.
    """
    # Resolve both sides: dest comes from safe_join (resolved, long
    # names) while mount may carry a Windows 8.3 short name
    # (RUNNER~1); relative_to on the raw pair then fails and every
    # materialisation silently no-ops.
    mount = Path(mount).resolve()
    dest = Path(dest).resolve()
    try:
        rel = dest.relative_to(mount)
    except ValueError:
        return False
    cur = mount
    for part in rel.parts[:-1]:
        cur = cur / part
        if cur.is_symlink() or cur.is_file():
            logger.warning("Removing broken mount blocker file %s", cur)
            cur.unlink()
    if dest.is_dir() and not dest.is_symlink():
        try:
            dest.rmdir()  # only succeeds when empty
        except OSError:
            logger.warning("Mount dest %s is a non-empty directory", dest)
            return False
    return True


def _loose_gamedata_file(vfs: AnomalyDb0VFS, norm: str) -> Optional[Path]:
    """Loose ``<anomaly>/gamedata/<norm>`` file, contained, or None.

    Addons such as New Levels ship part of their data loose next to
    ``db/mods/*.db0`` (e.g. ``gamedata/levels/bunker_a1`` exists only
    loose).  The VFS index only covers packed archives, so without
    this fallback those levels/textures were invisible to the studio
    even though the game loads them.
    """
    if not vfs.anomaly_path or not norm or norm.endswith("/"):
        return None
    base = Path(vfs.anomaly_path) / "gamedata"
    if not base.is_dir():
        return None
    try:
        cand = safe_join(base, norm)
    except PathTraversalError:
        return None
    if cand.is_file() and is_within(cand, base):
        return cand
    return None


_LEVEL_MARKERS = ("level", "level.cform", "level.ai", "level.geom")


def loose_level_dirs(vfs: Optional[AnomalyDb0VFS] = None) -> List[Path]:
    """Level directories present loose under ``gamedata/levels``.

    Addon levels ship loose next to packed archives (or instead of them in an
    unpacked / hermetic installation); a level counts when at least one core
    level marker file exists in its directory.
    """
    if vfs is None:
        vfs = get_global_vfs()
    if not vfs.anomaly_path:
        return []
    loose_root = Path(vfs.anomaly_path) / "gamedata" / "levels"
    found: List[Path] = []
    if not loose_root.is_dir():
        return found
    for child in sorted(loose_root.iterdir()):
        if not child.is_dir() or child.is_symlink():
            continue
        if any((child / m).is_file() for m in _LEVEL_MARKERS):
            found.append(child)
    return found


def discover_levels(
    vfs: Optional[AnomalyDb0VFS] = None,
) -> List[Dict[str, Any]]:
    """Levels actually present in the mounted installation.

    The shipped ``levels_index_*.json`` only knows the 34 base levels;
    addon levels from ``db/mods/*.db0`` (Promzone & co.) or loose
    ``gamedata/levels/`` never appeared in the level list and could
    not be selected at all.  A level counts as present when at least
    one core level file exists packed or loose.
    """
    if vfs is None:
        vfs = get_global_vfs()
    found: Dict[str, set] = {}
    with vfs._lock:
        vfs._derived_indexes()
        level_map = dict(vfs._level_map)
    for name, items in level_map.items():
        if any(k.rsplit("/", 1)[-1] in _LEVEL_MARKERS and k.count("/") == 2
               for k, _e in items):
            found.setdefault(name, set()).add("db0")
    for child in loose_level_dirs(vfs):
        found.setdefault(child.name.lower(), set()).add("loose")
    return [
        {"level": name, "sources": sorted(found[name])}
        for name in sorted(found)
    ]


# --- Mount versioning (B17) -------------------------------------------------
# The materialized mount (.studio_cache/vfs_mount) is a cache of one
# specific installation.  Its marker records a version hash of the
# archive signature (paths+sizes+mtime_ns); when the Anomaly/MO2 path
# or the archives change, the version changes and materialized files
# are refreshed instead of shadowing the new installation forever.
# Files that differ from the archive (user edits via save_ltx etc.)
# are copied to vfs_mount_backups/<ts>/ first -- never deleted.
_MOUNT_MARKER_NAME = ".core_mounted_v2.json"
_MOUNT_VERSION_CURRENT: Optional[str] = None
_MARKER_CACHE: Dict[str, Any] = {}
# Paket D: levels already materialized in this process, keyed by
# (level, mount version).  The on-disk fast path below requires a
# terrain/ directory, which addon levels like promzona do not have
# (terrain_*.dds files instead), so every resolve_level_dir() call
# rescanned the archive entries + loose tree (~0.57 s measured) --
# on every geometry/CFORM/texture request.
_ENSURED_LEVELS: set = set()


def mount_version(vfs: "AnomalyDb0VFS") -> str:
    """Cheap version token for a VFS/mount pair (no archive rescan)."""
    sig = getattr(vfs, "_archive_sig", None) or []
    payload = json.dumps(
        [vfs.anomaly_path, vfs.mo2_path, sig, len(vfs.entries)],
        sort_keys=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _read_mount_marker(mount: Path) -> Dict[str, Any]:
    marker = mount / _MOUNT_MARKER_NAME
    try:
        stat = marker.stat()
    except OSError:
        return {}
    key = str(marker)
    cached = _MARKER_CACHE.get(key)
    if cached and cached[0] == stat.st_mtime_ns and cached[1] == stat.st_size:
        return cached[2]
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            # Paket AS: corrupt marker silently forced a full
            # remount with no explanation.  The cache below keys
            # on (mtime, size), so this logs once per marker
            # version, not per request.
            logger.warning(
                "Mount marker %s is not a JSON object; mount "
                "counts as stale and will be rebuilt", marker)
            data = {}
    except Exception:
        logger.warning(
            "Mount marker %s unreadable; mount counts as stale "
            "and will be rebuilt", marker, exc_info=True)
        data = {}
    _MARKER_CACHE[key] = (stat.st_mtime_ns, stat.st_size, data)
    return data


def _mount_is_current(mount: Path, vfs: Optional["AnomalyDb0VFS"] = None) -> bool:
    marker = _read_mount_marker(mount)
    if not marker.get("version"):
        return False
    current = mount_version(vfs) if vfs is not None else _MOUNT_VERSION_CURRENT
    # No known current version (fresh process, nothing loaded yet):
    # trust the marker until a VFS is built and proves otherwise.
    return current is None or marker["version"] == current


def _core_configs_mounted(mount: Path,
                          vfs: Optional["AnomalyDb0VFS"] = None) -> bool:
    """Mount current AND core archives were actually mounted.

    Addon-only installations get a marker with core_archives=False
    (Paket O); a system.ltx left over from a previous installation
    must not count as mounted core configs for them.  Markers
    written before the flag existed count as mounted."""
    if not _mount_is_current(mount, vfs):
        return False
    return _read_mount_marker(mount).get("core_archives") is not False


def _backup_mount_file(mount: Path, dest: Path) -> Optional[Path]:
    """Preserve a mount file that is about to be refreshed."""
    try:
        rel = dest.resolve().relative_to(mount.resolve())
    except ValueError:
        rel = Path(dest.name)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    backup = mount.parent / "vfs_mount_backups" / stamp / rel
    try:
        backup.parent.mkdir(parents=True, exist_ok=True)
        if backup.exists():
            backup = backup.with_name(
                f"{backup.name}.{int(time.time() * 1000) % 100000}")
        backup.write_bytes(dest.read_bytes())
        logger.warning(
            "Mount file %s differed from the current installation; "
            "preserved as %s before refresh", dest, backup)
        return backup
    except Exception:
        logger.error("Could not back up mount file %s", dest, exc_info=True)
        return None


def _materialize_entry(mount: Path, dest: Path, entry: "Db0Entry",
                       refresh: bool) -> bool:
    """Write *entry* to *dest*; returns True if bytes were written.

    With refresh=False an existing file wins (historic behaviour).
    With refresh=True (mount version changed) a differing existing
    file is backed up and replaced; identical files are left alone
    so a version bump does not rewrite the whole mount.

    Serialised per destination (Paket P striped dest locks) so
    parallel atlas tiles extract different textures concurrently
    while same-file callers cannot race extract/backup/write."""
    with _dest_lock(dest):
        return _materialize_entry_locked(mount, dest, entry, refresh)


def _materialize_entry_locked(mount: Path, dest: Path,
                              entry: "Db0Entry", refresh: bool) -> bool:
    if dest.is_file() and not refresh and dest.stat().st_size > 0:
        return False
    data = extract_db0_entry(entry)
    if dest.is_file() and not refresh and dest.stat().st_size == 0 and not data:
        return False
    if dest.is_file():
        try:
            if dest.read_bytes() == data:
                return False
        except OSError:
            pass
        if _backup_mount_file(mount, dest) is None:
            # Never destroy the only copy of a user edit.
            logger.error("Keeping %s: backup failed, refresh skipped", dest)
            return False
    atomic_write_bytes(dest, data)
    return True


def global_vfs_snapshot() -> Optional[AnomalyDb0VFS]:
    """Return the already-published global VFS without rebuilding it.

    Invalidation must stay cheap: cache invalidators only drop
    in-memory caches and read the published VFS TOC; calling
    get_global_vfs() here would rebuild the index whenever the mounted
    installation has no packed .db0 archives (hermetic E2E fixture) and
    re-schedule invalidation forever.
    """
    return _GLOBAL_VFS


def get_global_vfs(anomaly_path: Optional[str] = None, mo2_path: Optional[str] = None) -> AnomalyDb0VFS:
    global _GLOBAL_VFS, _MOUNT_VERSION_CURRENT
    from settings_service import load_settings, _normalize_anomaly_root
    st = load_settings()
    if not anomaly_path:
        anomaly_path = st.get("anomaly_path", "")
    if mo2_path is None:
        mo2_path = st.get("mo2_path", "")
    anomaly_path = _normalize_anomaly_root(anomaly_path) if anomaly_path else ""
    rebuilt = False
    with _GLOBAL_VFS_LOCK:
        if _GLOBAL_VFS is None or _GLOBAL_VFS.anomaly_path != anomaly_path or _GLOBAL_VFS.mo2_path != (mo2_path or "") or (_GLOBAL_VFS.total_archives == 0 and anomaly_path):
            vfs = AnomalyDb0VFS(anomaly_path, mo2_path or "")
            vfs.build_index(force_rescan=False)
            # Publish only after the index is built so concurrent
            # readers never see a half-initialized VFS.
            _GLOBAL_VFS = vfs
            _MOUNT_VERSION_CURRENT = mount_version(vfs)
            ensure_core_configs_mounted(vfs)
            rebuilt = True
        vfs_out = _GLOBAL_VFS
    if rebuilt:
        # Schedule outside _GLOBAL_VFS_LOCK: invalidators run while the
        # debounce timer holds cache_registry._LOCK, and
        # schedule_invalidate_caches needs that same lock -- scheduling
        # inside the VFS lock inverted the lock order and deadlocked
        # request threads against the debounce flush (M5.1 E2E hang).
        from cache_registry import schedule_invalidate_caches
        schedule_invalidate_caches("vfs_path_change")
    return vfs_out


def reload_global_vfs(anomaly_path: Optional[str] = None, mo2_path: Optional[str] = None, force_rescan: bool = False) -> AnomalyDb0VFS:
    global _GLOBAL_VFS, _MOUNT_VERSION_CURRENT
    from settings_service import load_settings, _normalize_anomaly_root
    st = load_settings()
    if not anomaly_path:
        anomaly_path = st.get("anomaly_path", "")
    if mo2_path is None:
        mo2_path = st.get("mo2_path", "")
    anomaly_path = _normalize_anomaly_root(anomaly_path) if anomaly_path else ""
    with _GLOBAL_VFS_LOCK:
        vfs = AnomalyDb0VFS(anomaly_path, mo2_path or "")
        vfs.build_index(force_rescan=force_rescan)
        _GLOBAL_VFS = vfs
        _MOUNT_VERSION_CURRENT = mount_version(vfs)
        ensure_core_configs_mounted(vfs)
    # Invalidate outside _GLOBAL_VFS_LOCK (lock order: VFS lock before
    # cache_registry._LOCK); invalidators call get_global_vfs() and must
    # never run while a caller waits on the VFS lock from inside
    # cache_registry.
    from cache_registry import _LOCAL, invalidate_caches
    _LOCAL.immediate_vfs_invalidate = True
    try:
        invalidate_caches("vfs_reload")
    finally:
        _LOCAL.immediate_vfs_invalidate = False
    return vfs


def ensure_core_configs_mounted(vfs: Optional[AnomalyDb0VFS] = None) -> Path:
    """
    Ensures configs/, scripts/, and ai/ are materialized from packed .db0 archives
    into .studio_cache/vfs_mount/ so all legacy & SDK 0.7 services work with zero
    dependency on any external unpacked directory.  Refreshes the
    mount when its version marker no longer matches the current
    installation (B17), backing up differing files first.
    """
    global _MOUNT_VERSION_CURRENT
    mount = get_vfs_mount_dir().resolve()
    if vfs is None and _core_configs_mounted(mount) and (mount / "configs" / "system.ltx").is_file():
        return mount
    # Resolve the VFS before taking _MOUNT_LOCK (lock ordering, see above).
    if vfs is None:
        vfs = get_global_vfs()
    version = mount_version(vfs)
    _MOUNT_VERSION_CURRENT = version
    if _core_configs_mounted(mount, vfs) and (mount / "configs" / "system.ltx").is_file():
        return mount
    anom_db = Path(vfs.anomaly_path) / "db" / "configs"
    if not anom_db.is_dir():
        # Addon-only installation (no db/configs core archives, e.g.
        # a New-Levels test mount): there is nothing to mount, but
        # the version marker must still be written.  Without it
        # _mount_is_current() stayed False forever and every
        # ensure_vfs_file/ensure_vfs_level call re-extracted and
        # byte-compared already-materialised files (Paket O:
        # collaider atlas page 0 took ~9 s cold, mostly re-extracting
        # 207 textures).  "core_archives": false keeps a stale
        # system.ltx from a previous installation from counting as
        # mounted core configs above.
        with _MOUNT_LOCK:
            if not _mount_is_current(mount, vfs):
                mount.mkdir(parents=True, exist_ok=True)
                atomic_write_text(
                    mount / _MOUNT_MARKER_NAME,
                    json.dumps({
                        "version": version,
                        "anomaly_path": vfs.anomaly_path,
                        "mo2_path": vfs.mo2_path,
                        "mounted_files": 0,
                        "core_archives": False,
                        "mounted_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                    }, indent=2),
                    encoding="utf-8")
                _MARKER_CACHE.pop(str(mount / _MOUNT_MARKER_NAME), None)
        return mount
    with _MOUNT_LOCK:
        if _core_configs_mounted(mount, vfs) and (mount / "configs" / "system.ltx").is_file():
            return mount
        refresh = bool(_read_mount_marker(mount)) or (mount / ".core_mounted_v1").is_file()
        count = 0
        # Paket Q: extraction runs parallel inside the batch (capped,
        # see _MountBatch); planning/repair/budget stay sequential
        # here under _MOUNT_LOCK, marker semantics unchanged.
        batch = _MountBatch("core", refresh)
        for arc_name in ("configs.db0", "scripts.db0", "ai.db0", "files.db0"):
            arc = anom_db / arc_name
            if arc.is_file():
                for e in read_db0_toc(str(arc)):
                    if batch.budget_exceeded(count, max(0, e.size_real)):
                        logger.warning("Core mount budget exhausted at %r", e.vfs_path)
                        break
                    try:
                        dest = safe_join(mount, e.vfs_path)
                    except PathTraversalError:
                        logger.warning(
                            "Skipping archive entry escaping mount dir: %r",
                            e.vfs_path,
                        )
                        continue
                    if _repair_mount_dest(mount, dest):
                        def _job(dest=dest, e=e):
                            if _materialize_entry(mount, dest, e,
                                                  refresh=refresh):
                                return max(0, e.size_real)
                            return 0
                        batch.add(dest, e.size_real, _job)
                    count += 1
                batch.flush()
        atomic_write_text(
            mount / _MOUNT_MARKER_NAME,
            json.dumps({
                "version": version,
                "anomaly_path": vfs.anomaly_path,
                "mo2_path": vfs.mo2_path,
                "mounted_files": count,
                "core_archives": True,
                "mounted_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            }, indent=2),
            encoding="utf-8")
        _MARKER_CACHE.pop(str(mount / _MOUNT_MARKER_NAME), None)
    return mount


def ensure_vfs_file(rel_path: str, vfs: Optional[AnomalyDb0VFS] = None) -> Path:
    """
    On-demand materializes a single file (e.g. `meshes/...`, `textures/...`, `levels/...`, `spawns/all.spawn`)
    from the packed .db0 archives into `.studio_cache/vfs_mount/<rel_path>` and returns its Path.
    A stale mount (version mismatch) refreshes the file, backing up a
    differing existing copy first.
    """
    norm = normalize_vfs_path(rel_path)
    mount = get_vfs_mount_dir().resolve()
    dest = safe_join(mount, norm)
    if dest.is_file() and dest.stat().st_size > 0 and _mount_is_current(mount, vfs):
        return dest
    if vfs is None:
        vfs = get_global_vfs()
    with vfs._lock:
        entry = vfs.entries.get(norm)
    if entry is not None and not norm.endswith("/"):
        # Includes zero-byte entries: materialize an empty file so
        # existence checks downstream tell the truth.  Repair stays
        # under the global mount lock (it unlinks shared parent
        # blockers); extraction runs outside it under the per-dest
        # stripe (Paket P), so parallel tiles extract concurrently.
        with _MOUNT_LOCK:
            repaired = _repair_mount_dest(mount, dest)
        if repaired:
            _materialize_entry(
                mount, dest, entry,
                refresh=not _mount_is_current(mount, vfs))
        return dest
    # Loose gamedata fallback (addon data shipped unpacked).
    loose = _loose_gamedata_file(vfs, norm)
    if loose is not None and loose.stat().st_size <= MAX_ENTRY_SIZE:
        with _MOUNT_LOCK:
            repaired = _repair_mount_dest(mount, dest)
        if repaired:
            with _dest_lock(dest):
                if not dest.is_file() or dest.stat().st_size == 0:
                    atomic_copy_file(loose, dest)
    return dest


def ensure_vfs_level(level_id: str, vfs: Optional[AnomalyDb0VFS] = None) -> Path:
    """
    On-demand materializes all level files (`level`, `level.cform`, `level.ai`, `level.details`,
    `level.hom`, `level.snd_env`, `level.ps_static`, `level.ltx`) for `level_id` directly from
    the packed `db/levels/level_*.db0` archive into `.studio_cache/vfs_mount/levels/<level_id>/`.
    Refreshes stale files on mount-version change (with backups).
    """
    mount = get_vfs_mount_dir().resolve()
    safe_level = sanitize_component(level_id, fallback="level")
    lvl_dir = safe_join(mount, "levels", safe_level)
    version_token = mount_version(vfs) if vfs is not None else _MOUNT_VERSION_CURRENT
    ensured_key = (safe_level.lower(), version_token)
    if (ensured_key in _ENSURED_LEVELS
            and (lvl_dir / "level.cform").is_file()
            and (lvl_dir / "level.ai").is_file()):
        return lvl_dir
    if ((lvl_dir / "level.cform").is_file() and (lvl_dir / "level.ai").is_file()
            and (lvl_dir / "terrain").is_dir() and _mount_is_current(mount, vfs)):
        _ENSURED_LEVELS.add(ensured_key)
        return lvl_dir
    if vfs is None:
        vfs = get_global_vfs()
    refresh = not _mount_is_current(mount, vfs)
    items = vfs.level_entries(safe_level.lower())
    mounted = 0
    with _MOUNT_LOCK:
        # A previous broken mount may have left lvl_dir as a 0-byte
        # file (directory TOC entry); repair before writing into it.
        _repair_mount_dest(mount, lvl_dir / ".keep")
        # Paket Q: extraction parallel inside the batch (capped,
        # see _MountBatch); planning/repair/budget sequential here.
        batch = _MountBatch(f"level {safe_level}", refresh)
        for k, entry in items:
            if not k.endswith("/"):
                if batch.budget_exceeded(mounted, max(0, entry.size_real)):
                    logger.warning("Level mount budget exhausted at %r", k)
                    break
                # Extract terrain/*.dds and build_details.dds, skip only lmap# lightmaps and level_lods
                if k.endswith(".dds") and ("/lmap#" in k or "level_lods" in k):
                    continue
                try:
                    dest = safe_join(mount, k)
                except PathTraversalError:
                    logger.warning(
                        "Skipping archive entry escaping mount dir: %r", k
                    )
                    continue
                if _repair_mount_dest(mount, dest):
                    def _job(dest=dest, entry=entry):
                        if _materialize_entry(mount, dest, entry,
                                              refresh=refresh):
                            return max(0, entry.size_real)
                        return 0
                    batch.add(dest, entry.size_real, _job)
                mounted += 1
        # Packed files must be on disk before the loose phase checks
        # what is still missing (packed wins, as sequentially).
        batch.flush()
        # Loose gamedata/levels/<level> fallback: some addon levels
        # exist only unpacked (bunker_a1), others ship loose
        # overrides next to the packed archive.  Copy what is still
        # missing; packed files already materialized win here (the
        # mount-cache invalidation concept is a separate topic).
        if vfs.anomaly_path:
            loose_dir = (
                Path(vfs.anomaly_path) / "gamedata" / "levels" / safe_level.lower()
            )
            if loose_dir.is_dir() and not loose_dir.is_symlink():
                for src in sorted(loose_dir.rglob("*")):
                    if not src.is_file() or src.is_symlink():
                        continue
                    rel = src.relative_to(loose_dir).as_posix().lower()
                    if rel.endswith(".dds") and (
                        "/lmap#" in f"/{rel}" or "level_lods" in rel
                    ):
                        continue
                    size = src.stat().st_size
                    if batch.budget_exceeded(mounted, size) \
                            or size > MAX_ENTRY_SIZE:
                        logger.warning(
                            "Loose level mount budget exhausted at %r", rel
                        )
                        break
                    try:
                        dest = safe_join(lvl_dir, rel)
                    except PathTraversalError:
                        continue
                    if not dest.is_file() and _repair_mount_dest(mount, dest):
                        def _loose_job(src=src, dest=dest, size=size):
                            # Re-check under the dest stripe: a
                            # concurrent ensure_vfs_file may have
                            # materialised it since planning.
                            with _dest_lock(dest):
                                if dest.is_file():
                                    return 0
                                atomic_copy_file(src, dest)
                                return size
                        batch.add(dest, size, _loose_job)
                    mounted += 1
                batch.flush()
    # Remember under the now-current mount version (get_global_vfs
    # above may have published it); a version change misses the key
    # and re-mounts, exactly like the on-disk fast path.
    _ENSURED_LEVELS.add(
        (safe_level.lower(),
         mount_version(vfs) if vfs is not None else _MOUNT_VERSION_CURRENT))
    return lvl_dir


def _clear_ensured_levels() -> None:
    _ENSURED_LEVELS.clear()


from cache_registry import register_cache_invalidator as _reg_cache  # noqa: E402
_reg_cache("vfs_ensured_levels", _clear_ensured_levels)
