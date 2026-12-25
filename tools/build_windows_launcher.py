#!/usr/bin/env python3
"""Build ``AnomalyStudio.exe`` from ``tools/native_launcher_win64.c``.

Mirrors ``tools/build_fast_cform.py``: temp output, then atomic replace.
Requires a Windows host with MSVC ``cl`` (x64 Native Tools) or MinGW
``gcc``.  On Linux this script exits with a clear message.

Usage:

    python tools/build_windows_launcher.py
    python tools/build_windows_launcher.py --output AnomalyStudio.exe
    python tools/build_windows_launcher.py --dry-run
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "tools" / "native_launcher_win64.c"
DEFAULT_OUTPUT = ROOT / "AnomalyStudio.exe"


def find_compiler(requested: str | None) -> str | None:
    if requested:
        if shutil.which(requested) or Path(requested).is_file():
            return requested
        return None
    for candidate in ("cl", "gcc", "x86_64-w64-mingw32-gcc"):
        if shutil.which(candidate):
            return candidate
    return None


def is_msvc(compiler: str) -> bool:
    return Path(compiler).name.lower() in ("cl", "cl.exe")


def build_command(compiler: str, source: Path, output: Path) -> list[str]:
    if is_msvc(compiler):
        # /SUBSYSTEM:WINDOWS keeps WinMain entry; link ws2_32 for sockets.
        return [
            compiler, "/nologo", "/O2", "/W3", str(source),
            f"/Fe:{output}",
            "/link", "/SUBSYSTEM:WINDOWS",
            "ws2_32.lib", "shell32.lib", "user32.lib",
        ]
    return [
        compiler, "-O2", "-std=c11", "-Wall", "-Wextra", "-mwindows",
        str(source), "-o", str(output),
        "-lws2_32", "-lshell32", "-luser32",
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", default=None,
                        help="cl or gcc executable")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    if os.name != "nt":
        print("Windows launcher must be built on Windows (WinMain + PE). "
              "Nothing was built.")
        return 2
    if not SOURCE.is_file():
        print(f"Missing source: {SOURCE}")
        return 2
    compiler = find_compiler(args.compiler)
    if compiler is None:
        print("No Windows C compiler found (need MSVC cl or MinGW gcc).")
        return 2
    output = args.output.resolve()
    with tempfile.TemporaryDirectory(prefix="win_launcher_") as td:
        tmp_out = Path(td) / output.name
        cmd = build_command(compiler, SOURCE, tmp_out)
        print("Build command:", " ".join(cmd))
        if args.dry_run:
            return 0
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
        if proc.stdout:
            print(proc.stdout)
        if proc.stderr:
            print(proc.stderr, file=sys.stderr)
        if proc.returncode != 0 or not tmp_out.is_file():
            print(f"Build failed (exit {proc.returncode}); "
                  f"{output} untouched.")
            return 1
        if tmp_out.stat().st_size < 10_000:
            print(f"Built binary suspiciously small ({tmp_out.stat().st_size} "
                  f"bytes); {output} untouched.")
            return 1
        output.parent.mkdir(parents=True, exist_ok=True)
        staged = output.with_suffix(output.suffix + ".new")
        shutil.copyfile(tmp_out, staged)
        os.replace(staged, output)
    print(f"Built {output} ({output.stat().st_size:,} bytes).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())