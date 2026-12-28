"""Low-level spawn-parser primitives: bounds-checked reader and hard caps.

Owns the byte cursor (:class:`_Reader`), the chunk-stream walker
(:func:`_iter_chunks`), the finiteness check and every numeric limit.
Pure stdlib, no I/O and no file access.
"""
from __future__ import annotations

import math
import struct
from typing import Any, Dict, List, Optional, Tuple

# Caps: generous for real Anomaly data (all.spawn ~120 MB with the
# embedded game graph, 21.6k entities, 16.6k patrols) while bounding
# pathological inputs.  Exceeding a cap is an honest error, not a
# silent truncation.
MAX_SPAWN_FILE_BYTES = 512 * 1024 * 1024
MAX_ENTITIES = 250_000
MAX_PATROLS = 250_000
MAX_PATROL_POINTS = 1_000_000
MAX_GRAPH_VERTICES = 250_000
MAX_GRAPH_LEVELS = 512
MAX_STRING_BYTES = 64 * 1024
MAX_CUSTOM_DATA_BYTES = 1024 * 1024
MAX_CHUNKS = 1_000_000

_COMPRESSED_FLAG = 0x80000000
_U16_NONE = 0xFFFF
_U32_NONE = 0xFFFFFFFF


class SpawnParseError(ValueError):
    """Structural parse failure with a stable machine-readable code."""

    def __init__(self, code: str, message: str, offset: Optional[int] = None):
        super().__init__(message)
        self.code = code
        self.offset = offset

    def to_dict(self) -> Dict[str, Any]:
        return {"ok": False, "code": self.code, "error": str(self),
                "offset": self.offset}


def _check_finite(values: Tuple[float, ...], what: str, offset: int) -> None:
    if not all(math.isfinite(v) for v in values):
        raise SpawnParseError(
            "NON_FINITE_FLOAT", f"{what} is not finite: {values!r}", offset)


class _Reader:
    """Bounds-checked cursor over a bytes buffer (never reads past end)."""

    __slots__ = ("data", "pos", "end")

    def __init__(self, data: bytes, start: int = 0, end: Optional[int] = None):
        self.data = data
        self.pos = start
        self.end = len(data) if end is None else end
        if not (0 <= start <= self.end <= len(data)):
            raise SpawnParseError(
                "OFFSET_OUT_OF_RANGE",
                f"reader range {start}..{self.end} outside {len(data)} bytes",
                start)

    def remaining(self) -> int:
        return self.end - self.pos

    def need(self, count: int, what: str) -> None:
        if count < 0 or self.pos + count > self.end:
            raise SpawnParseError(
                "TRUNCATED",
                f"{what}: need {count} bytes at {self.pos}, "
                f"only {self.remaining()} left in container",
                self.pos)

    def bytes(self, count: int, what: str) -> bytes:
        self.need(count, what)
        out = self.data[self.pos:self.pos + count]
        self.pos += count
        return out

    def u8(self, what: str = "u8") -> int:
        return self.bytes(1, what)[0]

    def u16(self, what: str = "u16") -> int:
        return struct.unpack("<H", self.bytes(2, what))[0]

    def u32(self, what: str = "u32") -> int:
        return struct.unpack("<I", self.bytes(4, what))[0]

    def f32(self, what: str = "f32") -> float:
        return struct.unpack("<f", self.bytes(4, what))[0]

    def vec3(self, what: str) -> List[float]:
        raw = self.bytes(12, what)
        values = struct.unpack("<3f", raw)
        _check_finite(values, what, self.pos - 12)
        return [round(v, 4) for v in values]

    def zstring(self, what: str, max_bytes: int = MAX_STRING_BYTES) -> str:
        limit = min(self.end, self.pos + max_bytes + 1)
        nul = self.data.find(b"\x00", self.pos, limit)
        if nul == -1:
            raise SpawnParseError(
                "STRING_NOT_TERMINATED",
                f"{what}: no NUL terminator within {max_bytes} bytes "
                f"at {self.pos}",
                self.pos)
        raw = self.data[self.pos:nul]
        self.pos = nul + 1
        # X-Ray strings are cp1251; replace (never crash) on odd bytes.
        return raw.decode("cp1251", errors="replace")


def _iter_chunks(data: bytes, start: int, end: int,
                 what: str) -> List[Tuple[int, int, int]]:
    """Validate a chunk stream; return [(id, payload_start, size)].

    The whole stream must be consumed exactly: trailing garbage or a
    chunk size running past the container is an error, so a corrupt
    file can never masquerade as a shorter valid one.
    """
    chunks: List[Tuple[int, int, int]] = []
    pos = start
    while pos < end:
        if end - pos < 8:
            raise SpawnParseError(
                "TRAILING_GARBAGE",
                f"{what}: {end - pos} trailing bytes at {pos} "
                "cannot form a chunk header",
                pos)
        chunk_id, size = struct.unpack_from("<II", data, pos)
        if chunk_id & _COMPRESSED_FLAG:
            raise SpawnParseError(
                "COMPRESSED_CHUNK",
                f"{what}: chunk at {pos} has the compression flag set "
                f"(id=0x{chunk_id:08x}); compressed spawn chunks are "
                "not supported",
                pos)
        if size > end - pos - 8:
            raise SpawnParseError(
                "CHUNK_OVERRUN",
                f"{what}: chunk {chunk_id} at {pos} declares {size} "
                f"payload bytes, only {end - pos - 8} remain",
                pos)
        chunks.append((chunk_id, pos + 8, size))
        if len(chunks) > MAX_CHUNKS:
            raise SpawnParseError(
                "TOO_MANY_CHUNKS",
                f"{what}: more than {MAX_CHUNKS} chunks", pos)
        pos += 8 + size
    return chunks


def _guid_hex(raw: bytes) -> str:
    return raw.hex()


