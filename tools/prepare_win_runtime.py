#!/usr/bin/env python3
"""Prepare the gitignored Windows embedded Python 3.11 + Pillow runtime.

``cli/build_releases.py`` expects ``tools/win_runtime/python/`` with
``python.exe``, ``pythonw.exe``, ``python311.dll``, and Pillow's
``_imaging.cp311-win_amd64.pyd``.  This script downloads the official
embeddable CPython layout, enables ``site-packages``, bootstraps pip,
and installs a pinned Pillow wheel.  It is idempotent for CI: re-run
safe after a failed pip step.

Usage (Windows or any host with network access):

    python tools/prepare_win_runtime.py
    python tools/prepare_win_runtime.py --dest tools/win_runtime/python
    python tools/prepare_win_runtime.py --verify-only tools/win_runtime/python
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DEST = ROOT / "tools" / "win_runtime" / "python"

# Pinned embeddable layout (matches REQUIRED_WINDOWS in build_releases.py).
PYTHON_VERSION = "3.11.9"
EMBED_URL = (
    f"https://www.python.org/ftp/python/{PYTHON_VERSION}/"
    f"python-{PYTHON_VERSION}-embed-amd64.zip"
)
# Published on https://www.python.org/downloads/release/python-3119/
EMBED_SHA256 = (
    "009d6bf7e3b2ddca3d784fa09f90fe54336d5b60f0e0f305c37f400bf83cfd3b"
)
GET_PIP_URL = "https://bootstrap.pypa.io/get-pip.py"
PILLOW_VERSION = "10.4.0"

REQUIRED_REL_FILES = (
    "python.exe",
    "pythonw.exe",
    "python311.dll",
    f"Lib/site-packages/PIL/_imaging.cp311-win_amd64.pyd",
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(url, timeout=120) as resp:
        data = resp.read()
    dest.write_bytes(data)


def enable_site_packages(python_dir: Path) -> None:
    """Uncomment ``import site`` and add site-packages to the ``._pth`` file."""
    pth_files = list(python_dir.glob("python*._pth"))
    if not pth_files:
        raise RuntimeError(f"No python*._pth file under {python_dir}")
    pth = pth_files[0]
    text = pth.read_text(encoding="utf-8")
    lines = []
    has_site = False
    for line in text.splitlines():
        if line.strip() == "#import site":
            lines.append("import site")
            has_site = True
        else:
            lines.append(line)
    if not has_site and "import site" not in text:
        lines.append("import site")
    site_line = "Lib\\site-packages"
    if not any(site_line in ln for ln in lines):
        lines.append(site_line)
    pth.write_text("\n".join(lines) + "\n", encoding="utf-8")
    (python_dir / "Lib" / "site-packages").mkdir(parents=True, exist_ok=True)


def verify_runtime_tree(python_dir: Path) -> list[str]:
    missing = []
    for rel in REQUIRED_REL_FILES:
        if not (python_dir / rel).is_file():
            missing.append(rel)
    return missing


def prepare(dest: Path, *, skip_download: bool = False) -> None:
    dest = dest.resolve()
    if dest.is_file():
        raise RuntimeError(f"Destination must be a directory: {dest}")
    dest.mkdir(parents=True, exist_ok=True)

    missing = verify_runtime_tree(dest)
    if not missing and skip_download:
        print(f"Runtime already present at {dest}")
        return

    with tempfile.TemporaryDirectory(prefix="win_runtime_") as td:
        td_path = Path(td)
        embed_zip = td_path / "embed.zip"
        if not skip_download:
            print(f"Downloading {EMBED_URL}")
            download(EMBED_URL, embed_zip)
            digest = sha256_file(embed_zip)
            if digest.lower() != EMBED_SHA256.lower():
                raise RuntimeError(
                    f"Embeddable zip SHA256 mismatch: got {digest}, "
                    f"expected {EMBED_SHA256}")
            if dest.exists():
                for child in dest.iterdir():
                    if child.is_dir():
                        shutil.rmtree(child)
                    else:
                        child.unlink()
            dest.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(embed_zip, "r") as zf:
                zf.extractall(dest)
        enable_site_packages(dest)

        py_exe = dest / "python.exe"
        if not py_exe.is_file():
            raise RuntimeError(f"Missing {py_exe} after embed extract")

        get_pip = td_path / "get-pip.py"
        print(f"Downloading {GET_PIP_URL}")
        download(GET_PIP_URL, get_pip)
        subprocess.run(
            [str(py_exe), str(get_pip), "--no-warn-script-location"],
            check=True, cwd=str(dest))

        subprocess.run(
            [str(py_exe), "-m", "pip", "install", "--no-warn-script-location",
             f"Pillow=={PILLOW_VERSION}"],
            check=True, cwd=str(dest))

    missing = verify_runtime_tree(dest)
    if missing:
        raise RuntimeError(
            f"Windows runtime incomplete under {dest}; missing: {missing}")
    print(f"Windows embedded runtime ready: {dest}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dest", type=Path, default=DEFAULT_DEST,
        help=f"embed python directory (default: {DEFAULT_DEST})")
    parser.add_argument(
        "--verify-only", type=Path, default=None, metavar="DIR",
        help="only verify an existing runtime tree, build nothing")
    parser.add_argument(
        "--skip-download", action="store_true",
        help="reuse existing embed files in --dest (still runs pip if needed)")
    args = parser.parse_args(argv)

    if args.verify_only is not None:
        missing = verify_runtime_tree(args.verify_only.resolve())
        if missing:
            print("VERIFY FAILED; missing:", ", ".join(missing))
            return 1
        print(f"VERIFY OK: {args.verify_only}")
        return 0

    try:
        prepare(args.dest.resolve(), skip_download=args.skip_download)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"prepare_win_runtime failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())