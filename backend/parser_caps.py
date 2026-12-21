"""Shared caps for LTX/XML/script parsing (Phase 1.6 hardening).

Mod files are untrusted input: a single huge or pathological file must
not OOM/hang the studio, and an include chain must not recurse until
Python gives up. The limits here are deliberately generous for real
Anomaly configs (the largest vanilla LTX/XML files are a few MB, include
chains are a handful of levels deep) while still bounding worst cases:

* ``read_text_capped`` refuses files over ``MAX_TEXT_BYTES`` and reads
  at most cap+1 bytes even if the file grows between stat and read.
* ``glob_capped`` materialises at most ``MAX_SCAN_FILES`` matches, so a
  directory with millions of entries cannot blow up a scan.
* Include/parent recursion is depth-capped by the callers using
  ``MAX_INCLUDE_DEPTH`` / ``MAX_PARENT_DEPTH``.
* ``strip_xml_comments`` is a linear scan; the previous
  ``re.sub(r"<!--[\\s\\S]*?-->", ...)`` is quadratic on files with many
  unclosed ``<!--`` markers.

Callers treat ``None`` from ``read_text_capped`` as "skip this file"
(and log it there); skipping is honest degradation, never a fake parse
of a truncated file.
"""
from __future__ import annotations

import itertools
import logging
import os
from pathlib import Path
from typing import List, Optional

logger = logging.getLogger(__name__)

MAX_TEXT_BYTES = 16 * 1024 * 1024  # per LTX/XML/script file
MAX_SCAN_FILES = 20_000  # per directory scan (glob/rglob)
MAX_DIR_DEPTH = 64  # directory tree depth for capped tree scans
MAX_INCLUDE_DEPTH = 32  # #include chain depth
MAX_INCLUDE_MATCHES = 2_000  # files matched by one glob #include
MAX_PARENT_DEPTH = 64  # [section]:parent inheritance depth


def scan_tree_capped(
    directory: Path,
    *,
    max_files: int = MAX_SCAN_FILES,
    max_depth: int = MAX_DIR_DEPTH,
) -> tuple[List[Path], bool, Optional[str]]:
    """Walk *directory* without following symlinks, with file and depth caps.

    Returns ``(files, truncated, reason)``.  Unlike ``Path.rglob`` an
    unbounded caller cannot traverse millions of files or an
    arbitrarily deep tree: both limits abort the scan early and log a
    warning, and *truncated* tells the caller to report the cap instead
    of silently treating a partial tree as complete.
    """
    root = Path(directory)
    files: List[Path] = []
    if not root.is_dir() or root.is_symlink():
        return files, False, None
    for dirpath, dirnames, filenames in os.walk(
            root, followlinks=False, onerror=lambda _err: None):
        current = Path(dirpath)
        try:
            depth = len(current.relative_to(root).parts)
        except ValueError:
            continue
        safe_dirs = sorted(
            d for d in dirnames if not (current / d).is_symlink())
        if depth >= max_depth and safe_dirs:
            reason = (
                f"scan of {root} exceeded depth limit {max_depth} "
                f"(after {len(files)} file(s))")
            logger.warning("Parser cap: %s", reason)
            return files, True, reason
        dirnames[:] = safe_dirs
        for name in sorted(filenames):
            fp = current / name
            if fp.is_symlink() or not fp.is_file():
                continue
            if len(files) >= max_files:
                reason = (
                    f"scan of {root} exceeded file limit {max_files}")
                logger.warning("Parser cap: %s", reason)
                return files, True, reason
            files.append(fp)
    return files, False, None


def read_text_capped(
    path: Path,
    encoding: str = "cp1251",
    errors: str = "ignore",
    max_bytes: int = MAX_TEXT_BYTES,
) -> Optional[str]:
    """Read a text file with a hard size cap; None = skip (too big/unreadable)."""
    try:
        size = path.stat().st_size
    except OSError:
        logger.debug("Parser cap: cannot stat %s", path, exc_info=True)
        return None
    if size > max_bytes:
        logger.warning(
            "Parser cap: skipping %s (%d bytes > %d cap)", path, size, max_bytes
        )
        return None
    try:
        with path.open("rb") as fh:
            raw = fh.read(max_bytes + 1)
    except OSError:
        logger.debug("Parser cap: cannot read %s", path, exc_info=True)
        return None
    if len(raw) > max_bytes:
        logger.warning("Parser cap: %s grew past %d bytes while reading", path, max_bytes)
        return None
    return raw.decode(encoding, errors)


def glob_capped(
    directory: Path,
    pattern: str,
    recursive: bool = False,
    limit: int = MAX_SCAN_FILES,
) -> List[Path]:
    """Sorted glob matches, materialising at most ``limit`` entries."""
    if not directory.is_dir():
        return []
    it = directory.rglob(pattern) if recursive else directory.glob(pattern)
    matches = list(itertools.islice(it, limit + 1))
    if len(matches) > limit:
        logger.warning(
            "Parser cap: scan of %s/%s truncated at %d files",
            directory, pattern, limit,
        )
        matches = matches[:limit]
    return sorted(matches)


def strip_xml_comments(text: str) -> str:
    """Remove ``<!-- ... -->`` comments in linear time.

    Same semantics as the old lazy regex for well-formed input; an
    unclosed comment opener is kept verbatim (the regex also left it),
    but without rescanning the rest of the file for every opener.
    """
    if "<!--" not in text:
        return text
    out: List[str] = []
    pos = 0
    while True:
        start = text.find("<!--", pos)
        if start == -1:
            out.append(text[pos:])
            break
        end = text.find("-->", start + 4)
        if end == -1:
            out.append(text[pos:])
            break
        out.append(text[pos:start])
        pos = end + 3
    return "".join(out)
