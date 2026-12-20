#!/usr/bin/env python3
"""Measure zlib/gzip compression of level payloads (Paket R).

Paket Q left zlib payload sections as a candidate: much smaller
on paper, but the decoder is synchronous and DecompressionStream
would make it async.  Paket R measured it end to end on the real
Promzone payloads (GEO5 79.3 MB + CFR4 49.5 MB, headless
Chromium, loopback -- the only transport the studio serves,
127.0.0.1 / zero-socket native):

    both payloads parallel, median of 5 (fetch + arrayBuffer):
      identity                 219 ms
      HTTP gzip (level 1)      494 ms
      manual DecompressionStream('deflate')  612 ms
    sizes: 128.8 MB -> 59.2 MB (zlib level 1)
    server compress cost (cold, level 1): +2.1 s total

Compression halves the bytes but more than doubles the load
time on loopback: decompression costs far more than the saved
transfer.  Section-wise zlib would decompress the same bytes
with more stream overhead, so it cannot beat the whole-payload
numbers above.  Decision (Paket R): do not build GEO6/CFR5 zlib
sections; revisit only if the studio ever serves payloads over
a real network.  See docs/AUDIT.md, Paket R.

This tool reproduces the size/server-cost half of that
measurement for any payload files:

    python tools/bench_payload_compression.py geom.bin cform.bin

Payload files are local build artefacts -- never commit them
(they contain game-derived data).
"""
from __future__ import annotations

import argparse
import sys
import time
import zlib
from pathlib import Path


def measure_payload(data: bytes, levels=(1, 3, 6)) -> dict:
    """{level: {bytes, ratio, compress_s, decompress_s}} + raw size.

    Round-trip is verified; a mismatch raises instead of
    reporting numbers for corrupt output.
    """
    result = {"raw_bytes": len(data), "levels": {}}
    for level in levels:
        t0 = time.perf_counter()
        comp = zlib.compress(data, level)
        compress_s = time.perf_counter() - t0
        t0 = time.perf_counter()
        back = zlib.decompress(comp)
        decompress_s = time.perf_counter() - t0
        if back != data:
            raise ValueError(
                f"zlib level {level} round-trip mismatch")
        result["levels"][level] = {
            "bytes": len(comp),
            "ratio": (len(comp) / len(data)) if data else 1.0,
            "compress_s": compress_s,
            "decompress_s": decompress_s,
        }
    return result


def loopback_verdict(identity_ms: float,
                     compressed_ms: float) -> str:
    """Honest one-liner for a measured fetch comparison."""
    if compressed_ms < identity_ms:
        return (f"compressed fetch is faster on loopback "
                f"({compressed_ms:.0f} ms vs {identity_ms:.0f} ms "
                f"identity) -- compression is worth building")
    return (f"compressed fetch is NOT faster on loopback "
            f"({compressed_ms:.0f} ms vs {identity_ms:.0f} ms "
            f"identity) -- decompression costs more than the "
            f"saved transfer; do not build it for a local-only "
            f"server")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="zlib size/cost measurement for level "
                    "payload files (Paket R decision tool).")
    parser.add_argument("payloads", nargs="+", type=Path,
                        help="payload .bin files to measure")
    parser.add_argument("--levels", default="1,3,6",
                        help="comma-separated zlib levels")
    args = parser.parse_args(argv)
    levels = tuple(int(x) for x in args.levels.split(",") if x)
    total_raw = 0
    totals = {level: 0 for level in levels}
    for path in args.payloads:
        data = path.read_bytes()
        measured = measure_payload(data, levels)
        total_raw += measured["raw_bytes"]
        print(f"{path}: {measured['raw_bytes'] / 1e6:.1f} MB")
        for level, row in measured["levels"].items():
            totals[level] += row["bytes"]
            print(f"  zlib{level}: {row['bytes'] / 1e6:.1f} MB "
                  f"({row['ratio']:.1%}), compress "
                  f"{row['compress_s']:.2f}s, python decompress "
                  f"{row['decompress_s'] * 1000:.0f} ms")
    if len(args.payloads) > 1:
        print(f"total: {total_raw / 1e6:.1f} MB raw")
        for level in levels:
            print(f"  zlib{level} total: "
                  f"{totals[level] / 1e6:.1f} MB")
    print("Reminder: bytes saved are not load time saved on "
          "loopback -- measure fetch+decode in the browser "
          "before building compression (Paket R: identity "
          "219 ms vs gzip 494 ms vs manual zlib 612 ms for "
          "Promzone GEO5+CFR4).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
