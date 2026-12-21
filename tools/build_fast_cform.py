#!/usr/bin/env python3
"""Build + verify the native fast_cform library (Paket R).

The checked-in ``backend/fast_cform.dll`` predates the payload
packers (Paket F/O/P/Q): it exports only the three original entry
points, so Windows serves the legacy GEO2/CFRM payloads until the
DLL is rebuilt from ``backend/fast_cform.c``.  This script is the
documented build path for that rebuild (release blocker 2 in
``docs/RELEASE_CHECKLIST.md``):

    # Windows (MSVC, from a "x64 Native Tools" prompt) or MinGW:
    python tools/build_fast_cform.py --target windows
    # Linux:
    python tools/build_fast_cform.py --target linux
    # Cross-compile from Linux with MinGW installed:
    python tools/build_fast_cform.py --target windows \
        --compiler x86_64-w64-mingw32-gcc
    # Verify an existing library without building:
    python tools/build_fast_cform.py --verify backend/fast_cform.dll

The build goes to a temp file first and only replaces the target
after the export table verifies: all EXPECTED_EXPORTS present,
PE machine x86-64 for the DLL.  A failed build/verify leaves the
previous library untouched.  Exports are pinned through a
generated .def file, so the new DLL exports exactly the nine
entry points (the old MinGW build auto-exported the whole CRT).

Honest limits: this script cannot conjure a toolchain.  Without
MSVC/MinGW (Windows) or gcc/cc (Linux) it exits with a clear
message and builds nothing.  A cross-built DLL still needs a
smoke test on Windows (level load -> GEO5/CFR4 in the console
payload stats) before it ships.
"""
from __future__ import annotations

import argparse
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "backend" / "fast_cform.c"

# Every entry point backend/cform_service.py binds via ctypes.
# The first three are the original library; the six packers are
# Paket F (s8/u8/s16/local-u16), O (position blocks) and P
# (delta/varint, reused by Q).  Keep in sync with fast_cform.c;
# tests/test_paket_r_zlib_dll_security.py cross-checks both.
EXPECTED_EXPORTS = (
    "build_cform_multilayer",
    "extract_level_geom_draws",
    "find_nearest_ai_node",
    "pack_f32_s8",
    "pack_f32_u8",
    "pack_f32_s16",
    "pack_indices_local_u16",
    "pack_positions_u16_blocks",
    "pack_indices_delta_varint",
)

PE_MACHINE_AMD64 = 0x8664


def def_file_text() -> str:
    lines = ["LIBRARY fast_cform", "EXPORTS"]
    lines += [f"    {name}" for name in EXPECTED_EXPORTS]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Export-table verification (pure Python: works on Windows without
# objdump, and on Linux for a cross-built DLL that cannot be loaded)
# ---------------------------------------------------------------------------

def pe_exports(data: bytes) -> tuple[int, list[str]]:
    """(machine, export names) from a PE32/PE32+ image.

    Raises ValueError on anything that is not a parseable PE with
    an export directory -- a corrupt/truncated DLL must fail
    verification loudly, never pass as "no missing exports".
    """
    if len(data) < 0x40 or data[:2] != b"MZ":
        raise ValueError("not a PE image (missing MZ header)")
    pe_off = struct.unpack_from("<I", data, 0x3C)[0]
    if pe_off + 24 > len(data) or data[pe_off:pe_off + 4] != b"PE\0\0":
        raise ValueError("not a PE image (missing PE signature)")
    machine, num_sections = struct.unpack_from("<HH", data, pe_off + 4)
    opt_size = struct.unpack_from("<H", data, pe_off + 20)[0]
    opt_off = pe_off + 24
    if opt_off + opt_size > len(data) or opt_size < 96:
        raise ValueError("PE optional header truncated")
    magic = struct.unpack_from("<H", data, opt_off)[0]
    if magic == 0x20B:      # PE32+: data directories at +112
        dirs_off = opt_off + 112
    elif magic == 0x10B:    # PE32: data directories at +96
        dirs_off = opt_off + 96
    else:
        raise ValueError(f"unknown PE optional-header magic {magic:#x}")
    if dirs_off + 8 > opt_off + opt_size:
        raise ValueError("PE has no export data directory")
    export_rva, _export_size = struct.unpack_from("<II", data, dirs_off)
    if export_rva == 0:
        raise ValueError("PE has no export directory")
    sections = []
    sec_off = opt_off + opt_size
    for i in range(num_sections):
        off = sec_off + i * 40
        if off + 40 > len(data):
            raise ValueError("PE section table truncated")
        vsize, vaddr, raw_size, raw_ptr = struct.unpack_from(
            "<IIII", data, off + 8)
        sections.append((vaddr, max(vsize, raw_size), raw_ptr))

    def rva_to_off(rva: int) -> int:
        for vaddr, span, raw_ptr in sections:
            if vaddr <= rva < vaddr + span:
                return raw_ptr + (rva - vaddr)
        raise ValueError(f"RVA {rva:#x} not inside any PE section")

    exp_off = rva_to_off(export_rva)
    if exp_off + 40 > len(data):
        raise ValueError("PE export directory truncated")
    num_names = struct.unpack_from("<I", data, exp_off + 24)[0]
    names_rva = struct.unpack_from("<I", data, exp_off + 32)[0]
    if num_names > 100_000:
        raise ValueError(f"implausible PE export count {num_names}")
    names_off = rva_to_off(names_rva)
    names = []
    for i in range(num_names):
        if names_off + i * 4 + 4 > len(data):
            raise ValueError("PE export name table truncated")
        name_rva = struct.unpack_from(
            "<I", data, names_off + i * 4)[0]
        start = rva_to_off(name_rva)
        end = data.find(b"\0", start)
        if end < 0:
            raise ValueError("PE export name not NUL-terminated")
        names.append(data[start:end].decode("ascii", "replace"))
    return machine, names


def elf_exports(data: bytes) -> list[str]:
    """Defined dynamic symbols of an ELF64 shared object.

    Minimal .dynsym/.dynstr walk via section headers; raises
    ValueError on anything unparseable.
    """
    if len(data) < 64 or data[:4] != b"\x7fELF" or data[4] != 2:
        raise ValueError("not an ELF64 image")
    endian = "<" if data[5] == 1 else ">"
    shoff = struct.unpack_from(endian + "Q", data, 0x28)[0]
    shentsize, shnum, shstrndx = struct.unpack_from(
        endian + "HHH", data, 0x3A)
    if shoff == 0 or shentsize < 64 or shnum == 0:
        raise ValueError("ELF has no section headers to verify")

    def section(i: int) -> tuple[int, int, int, int, int]:
        off = shoff + i * shentsize
        if off + 64 > len(data):
            raise ValueError("ELF section table truncated")
        name, shtype = struct.unpack_from(endian + "II", data, off)
        offset, size = struct.unpack_from(endian + "QQ", data, off + 0x18)
        link = struct.unpack_from(endian + "I", data, off + 0x28)[0]
        entsize = struct.unpack_from(endian + "Q", data, off + 0x38)[0]
        return name, shtype, offset, size, link, entsize

    shstr = section(shstrndx)
    names = []
    for i in range(shnum):
        name_off, shtype, offset, size, link, entsize = section(i)
        sec_name_end = data.find(b"\0", shstr[2] + name_off)
        sec_name = data[shstr[2] + name_off:sec_name_end].decode(
            "ascii", "replace")
        if sec_name != ".dynsym" or entsize == 0:
            continue
        strtab = section(link)
        for j in range(size // entsize):
            sym_off = offset + j * entsize
            if sym_off + 24 > len(data):
                raise ValueError("ELF dynsym truncated")
            st_name = struct.unpack_from(
                endian + "I", data, sym_off)[0]
            st_info = data[sym_off + 4]
            st_shndx = struct.unpack_from(
                endian + "H", data, sym_off + 6)[0]
            if st_name == 0 or st_shndx == 0:
                continue  # undefined import, not an export
            if st_info & 0xF not in (1, 2):  # OBJECT/FUNC only
                continue
            start = strtab[2] + st_name
            end = data.find(b"\0", start)
            if end < 0:
                raise ValueError("ELF symbol name not NUL-terminated")
            names.append(data[start:end].decode("ascii", "replace"))
    return names


def verify_library(path: Path) -> dict:
    """Export check for a built/existing library.

    Returns {ok, format, machine, exports, missing, extra}.
    Raises ValueError/OSError for unreadable/unparseable files.
    """
    data = Path(path).read_bytes()
    if data[:2] == b"MZ":
        machine, exports = pe_exports(data)
        fmt = "pe"
    elif data[:4] == b"\x7fELF":
        machine, exports = None, elf_exports(data)
        fmt = "elf"
    else:
        raise ValueError(f"{path}: neither PE nor ELF image")
    missing = [n for n in EXPECTED_EXPORTS if n not in exports]
    extra = [n for n in exports if n not in EXPECTED_EXPORTS]
    ok = not missing and (fmt != "pe" or machine == PE_MACHINE_AMD64)
    return {"ok": ok, "format": fmt, "machine": machine,
            "exports": exports, "missing": missing, "extra": extra}


# ---------------------------------------------------------------------------
# Build command construction
# ---------------------------------------------------------------------------

def find_compiler(target: str, requested: str | None) -> str | None:
    if requested:
        return requested if shutil.which(requested) or \
            Path(requested).is_file() else None
    if target == "windows":
        candidates = ("x86_64-w64-mingw32-gcc", "cl")
        if os.name != "nt":
            candidates = ("x86_64-w64-mingw32-gcc",)
    else:
        candidates = ("gcc", "cc", "clang")
    for candidate in candidates:
        if shutil.which(candidate):
            return candidate
    return None


def is_msvc(compiler: str) -> bool:
    return Path(compiler).name.lower() in ("cl", "cl.exe")


def build_command(compiler: str, target: str, source: Path,
                  output: Path, def_file: Path) -> list[str]:
    if target == "windows" and is_msvc(compiler):
        # /LD = DLL, /DEF pins the export list, /O2 + /MD (the
        # Python runtime's CRT) + /W3.  x64 comes from the
        # Native Tools prompt; verify_library rejects non-x64.
        return [compiler, "/nologo", "/O2", "/W3", "/MD", "/LD",
                str(source), f"/DEF:{def_file}",
                f"/Fe:{output}"]
    if target == "windows":
        # MinGW: static libgcc so the DLL needs no libgcc_s*.dll
        # next to it; the .def pins exactly the nine exports.
        return [compiler, "-O2", "-std=c11", "-Wall", "-Wextra",
                "-shared", "-static-libgcc",
                str(source), str(def_file),
                "-o", str(output), "-lm"]
    return [compiler, "-O2", "-std=c11", "-Wall", "-Wextra",
            "-shared", "-fPIC", str(source),
            "-o", str(output), "-lm"]


def default_output(target: str) -> Path:
    name = "fast_cform.dll" if target == "windows" \
        else "libfast_cform.so"
    return ROOT / "backend" / name


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build + verify backend/fast_cform.dll "
                    "(Windows) or backend/libfast_cform.so (Linux) "
                    "from backend/fast_cform.c.")
    parser.add_argument(
        "--target", choices=("windows", "linux"),
        default="windows" if os.name == "nt" else "linux")
    parser.add_argument("--compiler", default=None,
                        help="compiler executable (default: "
                             "x86_64-w64-mingw32-gcc/cl for windows, "
                             "gcc/cc/clang for linux)")
    parser.add_argument("--output", type=Path, default=None,
                        help="output library (default: backend/"
                             "fast_cform.dll or libfast_cform.so)")
    parser.add_argument("--verify", type=Path, default=None,
                        metavar="LIB",
                        help="only verify exports of an existing "
                             "library, build nothing")
    parser.add_argument("--dry-run", action="store_true",
                        help="print the build command, run nothing")
    args = parser.parse_args(argv)

    if args.verify is not None:
        try:
            result = verify_library(args.verify)
        except (OSError, ValueError) as exc:
            print(f"VERIFY FAILED: {exc}")
            return 1
        print(f"{args.verify}: format={result['format']} "
              f"machine={result['machine']} "
              f"exports={len(result['exports'])} "
              f"missing={result['missing']}")
        if result["extra"]:
            print(f"  extra exports (not required): "
                  f"{result['extra'][:10]}"
                  f"{'...' if len(result['extra']) > 10 else ''}")
        print("VERIFY OK" if result["ok"] else
              "VERIFY FAILED: missing packer exports -- rebuild "
              "with this script (see docs/RELEASE_CHECKLIST.md)")
        return 0 if result["ok"] else 1

    output = args.output or default_output(args.target)
    compiler = find_compiler(args.target, args.compiler)
    if compiler is None:
        wanted = ("x86_64-w64-mingw32-gcc or MSVC cl.exe (x64 "
                  "Native Tools prompt)" if args.target == "windows"
                  else "gcc/cc/clang")
        print(f"No {args.target} compiler found (looked for "
              f"{wanted}). Install one and re-run; nothing was "
              f"built and {output} is untouched.")
        return 2
    if not SOURCE.is_file():
        print(f"Source not found: {SOURCE}")
        return 2

    with tempfile.TemporaryDirectory(prefix="fast_cform_build_") as td:
        tmp = Path(td)
        def_file = tmp / "fast_cform.def"
        def_file.write_text(def_file_text(), encoding="ascii")
        tmp_out = tmp / output.name
        cmd = build_command(compiler, args.target, SOURCE,
                            tmp_out, def_file)
        print("Build command:", " ".join(cmd))
        if args.dry_run:
            print(f"Dry run: would verify exports, then replace "
                  f"{output}")
            return 0
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if proc.stdout:
            print(proc.stdout)
        if proc.stderr:
            print(proc.stderr, file=sys.stderr)
        if proc.returncode != 0 or not tmp_out.is_file():
            print(f"Build failed (exit {proc.returncode}); "
                  f"{output} untouched.")
            return 1
        try:
            result = verify_library(tmp_out)
        except (OSError, ValueError) as exc:
            print(f"Built library does not verify: {exc}; "
                  f"{output} untouched.")
            return 1
        if not result["ok"]:
            print(f"Built library is missing exports "
                  f"{result['missing']} (machine="
                  f"{result['machine']}); {output} untouched.")
            return 1
        output.parent.mkdir(parents=True, exist_ok=True)
        staged = output.with_suffix(output.suffix + ".new")
        shutil.copyfile(tmp_out, staged)
        os.replace(staged, output)
    print(f"Built + verified {output} "
          f"({len(EXPECTED_EXPORTS)} exports). Smoke-test on the "
          f"target OS before shipping: load a level and check the "
          f"payload stats report GEO5/CFR4.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
