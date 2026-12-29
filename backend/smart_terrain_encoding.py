#!/usr/bin/env python3
"""Strict encoding for generated smart-terrain files.

The generated LTX files are cp1251 and the registration script is UTF-8.
Encoding used to be ``errors="replace"``, which silently rewrote any
character the legacy encoding cannot represent (emoji, CJK, some symbols)
as ``?`` while the caller still got ``ok=True``.  Every file is encoded
strictly before the first write so a refusal is typed and leaves no
partial bundle behind.
"""
from __future__ import annotations

from typing import Any

# (content key, encoding) for every generated file, in write order.
_ENCODINGS = (
    ("smart_ltx", "cp1251"),
    ("logic_ltx", "cp1251"),
    ("waypoints_ltx", "cp1251"),
    ("lua_script", "utf-8"),
)


def encode_bundle(
        contents: dict[str, Any],
) -> tuple[dict[str, bytes] | None, dict[str, Any] | None]:
    """Strictly encode every generated file.

    Returns ``(encoded, None)`` or ``(None, rejection)``.  A character
    that the target encoding cannot represent is a typed refusal, never
    a lossy replacement.
    """
    encoded: dict[str, bytes] = {}
    for content_key, enc in _ENCODINGS:
        text = contents[content_key]
        try:
            encoded[content_key] = text.encode(enc)
        except UnicodeEncodeError as exc:
            char = text[exc.start] if 0 <= exc.start < len(text) else "?"
            return None, {
                "ok": False,
                "code": "STRING_ENCODING_NOT_REPRESENTABLE",
                "error": (f"{content_key} contains {char!r} "
                          f"(U+{ord(char):04X}) that cannot be encoded "
                          f"in {enc}; nothing was written"),
                "written_files": [],
            }
    return encoded, None