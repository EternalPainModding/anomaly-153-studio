#!/usr/bin/env python3
"""Strict cp1251 encoding for unified export payloads.

X-Ray configs and string tables are cp1251.  Encoding with
``errors="replace"`` silently turns characters the legacy encoding cannot
represent (emoji, CJK, some symbols) into ``"?"`` and still reports
success, shipping a corrupted mod.  The helpers here encode strictly and
record a structured per-file error so callers can fail the export instead
of writing a file that already lost data.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

ENCODING_ERROR_CODE = "EXPORT_ENCODING_NOT_REPRESENTABLE"


class ExportEncodingError(ValueError):
    """A generated export payload cannot be represented in the encoding."""

    def __init__(self, rel: str, text: str, encoding: str = "cp1251"):
        if not isinstance(text, str):
            text = str(text)
        try:
            text.encode(encoding)
        except UnicodeEncodeError as exc:
            char = text[exc.start] if 0 <= exc.start < len(text) else ""
            super().__init__(
                f"{rel} contains a character not representable in {encoding} "
                f"(U+{ord(char):04X} at offset {exc.start})")
        else:  # pragma: no cover - defensive
            super().__init__(f"{rel} is not representable in {encoding}")


def _problem(rel: str, text: str, encoding: str,
             exc: UnicodeEncodeError) -> Dict[str, Any]:
    char = text[exc.start] if 0 <= exc.start < len(text) else ""
    return {
        "severity": "ERROR",
        "code": ENCODING_ERROR_CODE,
        "file": rel,
        "encoding": encoding,
        "offset": exc.start,
        "char": f"U+{ord(char):04X}" if char else "",
        "message_en": (
            f"{rel} contains a character that is not representable in "
            f"{encoding} (U+{ord(char):04X} at offset {exc.start}); "
            f"export aborted so no corrupted file is written"),
    }


def encode_cp1251_strict(text: str, rel: str,
                        encoding: str = "cp1251") -> bytes:
    """Strictly encode *text*; raise :class:`ExportEncodingError`."""
    if not isinstance(text, str):
        text = str(text)
    try:
        return text.encode(encoding)
    except UnicodeEncodeError as exc:
        raise ExportEncodingError(rel, text, encoding) from None


def store_encoded(files: Dict[str, bytes], rel: str, text: str,
                  errors: Optional[List[Dict[str, Any]]],
                  encoding: str = "cp1251") -> None:
    """Strictly encode *text* into *files[rel]*, or record an error.

    On failure any partial entry is removed so a caller that ignores the
    error list can never ship a half-written/"?" file.  When *errors* is
    None the failure raises instead (direct helper callers).
    """
    if not isinstance(text, str):
        text = str(text)
    try:
        files[rel] = text.encode(encoding)
    except UnicodeEncodeError as exc:
        files.pop(rel, None)
        problem = _problem(rel, text, encoding, exc)
        if errors is None:
            raise ExportEncodingError(rel, text, encoding) from None
        errors.append(problem)