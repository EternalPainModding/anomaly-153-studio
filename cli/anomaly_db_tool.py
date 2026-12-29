#!/usr/bin/env python3
"""
Anomaly Studio v0.2.0-alpha — CLI .db0 Archive Tool (List, Extract, Pack)
=========================================================================
Author / Credits: EternalPain
"""
from __future__ import annotations
import argparse
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
from studio_root import get_studio_root  # noqa: E402

STUDIO_ROOT = get_studio_root()

from db0_vfs import read_db0_toc, extract_db0_entry, pack_directory_to_db0  # noqa: E402
from path_security import PathTraversalError, safe_join  # noqa: E402

logger = logging.getLogger(__name__)

# Extraction budgets: a crafted archive must not fill the disk
# (zip-bomb) or write outside the output directory (zip-slip).
MAX_EXTRACT_ENTRIES = 200_000
MAX_EXTRACT_TOTAL_BYTES = 4 * 1024 * 1024 * 1024


def cmd_list(args: argparse.Namespace) -> int:
    entries = read_db0_toc(args.archive)
    for e in entries[: args.limit]:
        print(f"{e.size_real:10d}  {e.vfs_path}")
    print(f"Total entries in {args.archive}: {len(entries)}")
    return 0


def cmd_extract(args: argparse.Namespace) -> int:
    entries = read_db0_toc(args.archive)
    out_dir = Path(args.output).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    count = 0
    skipped = 0
    total_bytes = 0
    for e in entries:
        if args.filter and args.filter.lower() not in e.vfs_path.lower():
            continue
        if count >= MAX_EXTRACT_ENTRIES:
            logger.warning("Extract entry budget (%d) exhausted, stopping", MAX_EXTRACT_ENTRIES)
            print(f"Warning: entry budget of {MAX_EXTRACT_ENTRIES} exhausted, stopping", file=sys.stderr)
            break
        # Never join archive-controlled paths directly: safe_join
        # rejects ../, absolute/drive paths and symlink escapes and
        # compares components (sibling "<out>_evil" is not inside).
        try:
            dest = safe_join(out_dir, e.vfs_path)
        except (PathTraversalError, ValueError):
            logger.warning("Skipping entry escaping output dir: %r", e.vfs_path)
            print(f"Warning: skipping unsafe entry path: {e.vfs_path!r}", file=sys.stderr)
            skipped += 1
            continue
        if dest == out_dir or dest.is_symlink():
            logger.warning("Skipping entry resolving to output dir/symlink: %r", e.vfs_path)
            skipped += 1
            continue
        if e.size_real < 0 or total_bytes + e.size_real > MAX_EXTRACT_TOTAL_BYTES:
            logger.warning("Extract byte budget would be exceeded by %r, skipping", e.vfs_path)
            print(f"Warning: byte budget exceeded, skipping {e.vfs_path!r}", file=sys.stderr)
            skipped += 1
            continue
        try:
            data = extract_db0_entry(e)
        except Exception:
            logger.warning("Failed to extract %r", e.vfs_path, exc_info=True)
            print(f"Warning: failed to extract {e.vfs_path!r}", file=sys.stderr)
            skipped += 1
            continue
        if total_bytes + len(data) > MAX_EXTRACT_TOTAL_BYTES:
            logger.warning("Extract byte budget exceeded by actual data of %r, skipping", e.vfs_path)
            skipped += 1
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            dest = safe_join(out_dir, e.vfs_path)  # re-check after mkdir
        except (PathTraversalError, ValueError):
            logger.warning("Skipping entry escaping output dir after mkdir: %r", e.vfs_path)
            skipped += 1
            continue
        if dest.is_symlink():
            skipped += 1
            continue
        dest.write_bytes(data)
        total_bytes += len(data)
        count += 1
    print(f"Extracted {count} files to {out_dir}" + (f" ({skipped} skipped)" if skipped else ""))
    return 0


def cmd_pack(args: argparse.Namespace) -> int:
    res = pack_directory_to_db0(Path(args.source), Path(args.output), header_prefix=args.prefix or "")
    print(json.dumps(res, indent=2))
    return 0 if res.get("ok") else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="Anomaly 1.5.3 .db0 Archive Tool (EternalPain)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("list", help="List entries in a .db0 archive")
    p_list.add_argument("archive", help="Path to .db0 file")
    p_list.add_argument("--limit", type=int, default=100, help="Max entries to display")
    p_list.set_defaults(func=cmd_list)

    p_ext = sub.add_parser("extract", help="Extract entries from a .db0 archive")
    p_ext.add_argument("archive", help="Path to .db0 file")
    p_ext.add_argument("-o", "--output", required=True, help="Output directory")
    p_ext.add_argument("-f", "--filter", default="", help="Substring filter")
    p_ext.set_defaults(func=cmd_extract)

    p_pack = sub.add_parser("pack", help="Pack a directory/gamedata folder into a .db0 archive")
    p_pack.add_argument("source", help="Source directory or gamedata folder")
    p_pack.add_argument("-o", "--output", required=True, help="Output .db0 path")
    p_pack.add_argument("--prefix", default="", help="Optional header prefix")
    p_pack.set_defaults(func=cmd_pack)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
