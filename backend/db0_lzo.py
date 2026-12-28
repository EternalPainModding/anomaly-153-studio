#!/usr/bin/env python3
"""Native/Python decompression helpers for .db0 archives.

Loads the optional bundled LZHUF helper and system liblzo2 and provides
the pure-Python LZO1X fallback.  Importing never fails when native
libraries are missing; gaps are collected in NATIVE_WARNINGS.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import logging
import os
import sys
from typing import List, Optional

from db0_limits import MAX_ENTRY_SIZE, MAX_TOC_SIZE
from db0_paths import NATIVE_DIR

logger = logging.getLogger(__name__)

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
                # M4 (state 16..31) offsets are 0x4000 + field.  The
                # bare field is only the low bits; using it directly
                # made every large-offset match copy from the wrong
                # place and silently corrupt output instead of raising.
                offset_field = ((t & 0x08) << 11) + (hi << 6) + (lo >> 2)
                if offset_field == 0:
                    break  # end-of-stream marker
                _copy_match(0x4000 + offset_field, length)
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
