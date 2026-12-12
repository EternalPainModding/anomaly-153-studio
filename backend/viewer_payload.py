#!/usr/bin/env python3
"""
Level viewer payload helpers: gzip, LRU caches, and optional geometry LOD.

Vertex positions are copied unchanged. LOD only drops triangles and rewrites
index ranges. Author / Credits: EternalPain
"""
from __future__ import annotations

import gzip
import json
import struct
from collections import OrderedDict
from pathlib import Path

GZIP_MIN_BYTES = 1024
GZIP_LEVEL = 6
GEOM_MAGIC_TILE = 0x324F4547
GEOM_MAGIC_PLAIN = 0x4D4F4547
_MEMORY_LIMIT = {"geom": 4, "cform": 4}
_MEMORY: dict[str, OrderedDict[str, bytes]] = {
    "geom": OrderedDict(),
    "cform": OrderedDict(),
}


def accepts_gzip(header_value: str | None) -> bool:
    if not header_value:
        return False
    return "gzip" in header_value.lower()


def maybe_gzip(payload: bytes, allow: bool) -> tuple[bytes, bool]:
    """Return (body, encoded). Skip gzip when it does not shrink the payload."""
    if not allow or payload is None or len(payload) < GZIP_MIN_BYTES:
        return payload, False
    compressed = gzip.compress(payload, compresslevel=GZIP_LEVEL)
    if len(compressed) >= len(payload):
        return payload, False
    return compressed, True


def parse_lod(raw: str | None) -> int:
    try:
        value = int(raw or "1")
    except (TypeError, ValueError):
        return 1
    if value < 1:
        return 1
    if value > 8:
        return 8
    return value


def memory_get(kind: str, key: str) -> bytes | None:
    cache = _MEMORY.get(kind)
    if cache is None or key not in cache:
        return None
    cache.move_to_end(key)
    return cache[key]


def memory_put(kind: str, key: str, payload: bytes, limit: int | None = None) -> None:
    cache = _MEMORY.get(kind)
    if cache is None or payload is None:
        return
    cache[key] = payload
    cache.move_to_end(key)
    cap = limit if limit is not None else _MEMORY_LIMIT.get(kind, 4)
    while len(cache) > cap:
        cache.popitem(last=False)


def memory_clear(kind: str | None = None) -> None:
    if kind is None:
        for cache in _MEMORY.values():
            cache.clear()
        return
    cache = _MEMORY.get(kind)
    if cache is not None:
        cache.clear()


def _safe_level_token(level_name: str) -> str:
    raw = (level_name or "level").strip()
    chars = []
    for ch in raw[:120]:
        chars.append(ch if ch.isalnum() or ch in ("_", "-", ".") else "_")
    token = "".join(chars).strip("._")
    return token or "level"


def payload_path(directory: Path, kind: str, level_name: str) -> Path:
    return directory / f"{kind}_{_safe_level_token(level_name)}.bin"


def read_disk_payload(directory: Path, kind: str, level_name: str) -> bytes | None:
    path = payload_path(directory, kind, level_name)
    if not path.is_file():
        return None
    data = path.read_bytes()
    if len(data) < 16:
        return None
    return data


def write_disk_payload(directory: Path, kind: str, level_name: str, payload: bytes, max_files: int = 6) -> Path | None:
    if not payload or len(payload) < 16:
        return None
    directory.mkdir(parents=True, exist_ok=True)
    path = payload_path(directory, kind, level_name)
    path.write_bytes(payload)
    _evict_disk_lru(directory, max_files)
    return path


def _evict_disk_lru(directory: Path, max_files: int) -> None:
    files = [p for p in directory.glob("*.bin") if p.is_file()]
    cap = max(1, int(max_files))
    if len(files) <= cap:
        return
    files.sort(key=lambda p: p.stat().st_mtime)
    extra = len(files) - cap
    for i in range(extra):
        try:
            files[i].unlink()
        except OSError:
            return


def rgb_channel_means(image) -> tuple[float, float, float]:
    """Mean RGB via histogram. Avoids deprecated Image.getdata."""
    if image is None:
        raise ValueError("image is required")
    rgb = image.convert("RGB")
    hist = rgb.histogram()
    if len(hist) < 768:
        raise ValueError("RGB histogram is incomplete")
    means: list[float] = []
    for band in range(3):
        bins = hist[band * 256:(band + 1) * 256]
        total = 0
        acc = 0
        for value, count in enumerate(bins):
            total += count
            acc += value * count
        means.append(0.0 if total <= 0 else acc / float(total))
    return (means[0], means[1], means[2])


def _geom_layout(payload: bytes) -> tuple[int, int, int, int, int] | None:
    if len(payload) < 16:
        return None
    magic, verts, inds, json_len = struct.unpack_from("<IIII", payload, 0)
    if magic not in (GEOM_MAGIC_TILE, GEOM_MAGIC_PLAIN) or verts <= 0 or inds < 3 or json_len < 2:
        return None
    json_end = 16 + json_len
    tile_bytes = verts * 8 if magic == GEOM_MAGIC_TILE else 0
    idx_off = json_end + (verts * 12) + (verts * 12) + (verts * 8) + tile_bytes
    if json_end > len(payload) or idx_off + inds * 4 > len(payload):
        return None
    return magic, verts, inds, json_len, idx_off


def _keep_strided_indices(old_idx: bytes, num_tris: int, stride: int) -> tuple[bytes, dict[int, int]]:
    new_idx = bytearray()
    kept_at: dict[int, int] = {}
    new_tri = 0
    limit = min(num_tris, 5_000_000)
    for tri in range(limit):
        if (tri % stride) != 0:
            continue
        src = tri * 12
        new_idx += old_idx[src:src + 12]
        kept_at[tri] = new_tri * 3
        new_tri += 1
        if new_tri >= 2_000_000:
            break
    return bytes(new_idx), kept_at


def _remap_range(start: int, count: int, kept_at: dict[int, int], max_tris: int) -> tuple[int, int]:
    tri0 = max(0, start // 3)
    tri1 = min(max_tris, (start + count) // 3)
    first = None
    last = None
    kept = 0
    for tri in range(tri0, tri1):
        if tri not in kept_at:
            continue
        if first is None:
            first = kept_at[tri]
        last = kept_at[tri]
        kept += 1
    if first is None or last is None or kept <= 0:
        return 0, 0
    return first, kept * 3


def _remap_groups(groups: list, kept_at: dict[int, int], max_tris: int) -> None:
    limit = min(len(groups), 4096)
    for gi in range(limit):
        group = groups[gi]
        if not isinstance(group, dict):
            continue
        start, count = _remap_range(int(group.get("start", 0)), int(group.get("count", 0)), kept_at, max_tris)
        group["start"] = start
        group["count"] = count
        draws = group.get("draws")
        if not isinstance(draws, list):
            continue
        dlim = min(len(draws), 4096)
        for di in range(dlim):
            draw = draws[di]
            if not isinstance(draw, list) or len(draw) < 2:
                continue
            d_start, d_count = _remap_range(int(draw[0]), int(draw[1]), kept_at, max_tris)
            draw[0] = d_start
            draw[1] = d_count


def decimate_geom_payload(payload: bytes, stride: int = 2) -> bytes:
    """Drop triangles by stride. Vertex bytes stay byte-identical."""
    if stride <= 1 or not payload:
        return payload
    stride = max(2, min(int(stride), 8))
    layout = _geom_layout(payload)
    if layout is None:
        return payload
    magic, verts, inds, json_len, idx_off = layout
    try:
        groups = json.loads(payload[16:16 + json_len].decode("utf-8").strip() or "[]")
    except (UnicodeError, json.JSONDecodeError):
        return payload
    if not isinstance(groups, list):
        return payload
    num_tris = inds // 3
    new_idx, kept_at = _keep_strided_indices(payload[idx_off:idx_off + inds * 4], num_tris, stride)
    if not new_idx:
        return payload
    _remap_groups(groups, kept_at, num_tris)
    new_json = json.dumps(groups, separators=(",", ":")).encode("utf-8")
    pad = (4 - (len(new_json) & 3)) & 3
    if pad:
        new_json += b" " * pad
    header = struct.pack("<IIII", magic, verts, len(new_idx) // 4, len(new_json))
    return header + new_json + payload[16 + json_len:idx_off] + new_idx
