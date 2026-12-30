#!/usr/bin/env python3
"""Input coercion for the inline single-quest MO2/ModDB export payload.

The export builder compiles ``single_quest_node`` into an LTX block
before it opens the archive.  Its only numeric field, ``prior``, used to
be converted with a bare ``int(prior)``.  JSON's ``1e999`` is valid JSON
syntax and Python's decoder turns it into ``inf``; ``int(inf)`` raises
``OverflowError``, which the HTTP layer surfaced as HTTP 500 even though
the request was simply invalid.

This helper keeps the historical defaults for the other malformed shapes
(``None`` and non-numeric strings still fall back to 25) but refuses
non-finite floats so the caller can return a structured 400 without
writing a quest or an archive.
"""
from __future__ import annotations

import math
from typing import Any

DEFAULT_PRIOR = 25


def coerce_prior(raw: Any, default: int = DEFAULT_PRIOR) -> int:
    """Return a finite integer ``prior`` or raise ``ValueError``.

    Valid inputs keep the previous ``int(raw)`` semantics: ints/bools
    as-is, finite floats truncated toward zero, integer strings parsed
    with base 10, and ``None``/non-numeric strings falling back to
    *default*.  Non-finite floats (``inf``/``-inf``, produced by JSON
    ``1e999``/``-1e999``) are rejected instead of raising
    ``OverflowError``/silently becoming 25.
    """
    if raw is None:
        return default
    if isinstance(raw, float) and not math.isfinite(raw):
        raise ValueError("'prior' must be a finite integer")
    try:
        return int(raw)
    except (TypeError, ValueError, OverflowError):
        return default