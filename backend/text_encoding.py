"""Strict cp1251 encoding for generated Studio text files.

Anomaly configs and string tables ship in cp1251.  Encoding with
``errors="replace"`` silently turns characters the legacy encoding cannot
represent (emoji, CJK, some symbols) into ``"?"`` and ships corrupted
content while the operation still reports success.  These helpers encode
strictly so callers can fail with a typed error instead of writing a
file that already lost data.

Used by the quest-item clone bundle and the export bundle (and available
to future generated-text writers).
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict

from atomic_io import atomic_write_bytes


class TextEncodingError(ValueError):
    """Text cannot be encoded in the requested legacy encoding."""

    def __init__(self, context: str, text: str, encoding: str = "cp1251"):
        self.context = context
        self.encoding = encoding
        try:
            text.encode(encoding)
        except UnicodeEncodeError as exc:
            char = text[exc.start] if 0 <= exc.start < len(text) else ""
            super().__init__(
                f"{context} is not representable in {encoding} "
                f"(U+{ord(char):04X} at offset {exc.start})")
        else:  # pragma: no cover - defensive
            super().__init__(f"{context} is not representable in {encoding}")


def cp1251_bytes(text: str, *, context: str = "text") -> bytes:
    """Encode *text* strictly; raise :class:`TextEncodingError` rather
    than substituting ``"?"`` for unrepresentable characters."""
    if not isinstance(text, str):
        raise TextEncodingError(context, str(text))
    try:
        return text.encode("cp1251")
    except UnicodeEncodeError as exc:
        char = text[exc.start] if 0 <= exc.start < len(text) else ""
        raise TextEncodingError(
            context, text) from None


def write_cp1251_files(files: Dict[Path, str], *,
                       context: str = "generated text") -> Dict[Path, bytes]:
    """Strictly encode and atomically write ``{path: text}``.

    All payloads are encoded before the first write, so an unrepresentable
    character raises :class:`TextEncodingError` and leaves every existing
    file untouched (no partial replacement).  On success returns the
    encoded bytes keyed by path.
    """
    encoded: Dict[Path, bytes] = {}
    for path, text in files.items():
        encoded[Path(path)] = cp1251_bytes(
            text, context=f"{context} ({Path(path).name})")
    for path, data in encoded.items():
        atomic_write_bytes(path, data)
    return encoded