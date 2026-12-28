#!/usr/bin/env python3
"""LTX text-syntax sanity checks for edited/project LTX content.

The section validator compares sections against the mounted base config.
It did not reject defects that are internal to the edited file itself,
even though the X-Ray engine aborts on them:

* a section header declared twice in one file (plain or override),
* a section header with an unclosed ``[`` (silently dropped by the
  parser, so the file could be validated as empty/clean),
* an empty section name (``[]``),
* NUL/control characters that are not valid in a line-based LTX file.

These helpers are pure (no filesystem/network) and return the same
conflict dictionaries used by :mod:`routes.ltx_section_validation`, so
they can be asserted directly by unit tests and surfaced by the
``/api/ltx/validate`` route.
"""
from __future__ import annotations

import re
from typing import Any, Iterable, Iterator

# A line that starts a section header but never closes it on that line.
# ``![name]`` and ``[name]`` with optional whitespace are covered; a
# trailing comment after a valid header is not a match because it has a
# closing bracket.
_MALFORMED_HEADER_RE = re.compile(r"^\s*!?\[[^\]\r\n]*$")
_EMPTY_HEADER_RE = re.compile(r"^\s*!?\[\s*\]\s*(?:;.*)?$")

# C0/C1 control characters that must not appear in LTX text.  Tab, LF
# and CR are legitimate line/indentation characters and are excluded.
# U+2028/U+2029 are Unicode line/paragraph separators that str.splitlines()
# also treats as line boundaries; LTX is CR/LF-based, so they must not be
# able to smuggle a line (or a section header) past this scanner.
_DISALLOWED_TEXT_CHAR_RE = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x80-\x9f\u2028\u2029]")

_BOM = "\ufeff"


def _conflict(line_no: int, code: str, section: str, message: str) -> dict[str, Any]:
    return {
        "line_no": line_no,
        "section": section,
        "code": code,
        "message": message,
    }


def strip_leading_bom(text: str) -> str:
    """Remove one leading Unicode byte-order mark.

    A UTF-8 BOM pasted into an editor must not become part of the first
    section name (``﻿[stalker]`` would otherwise validate as an
    unknown section).
    """
    return text[1:] if text.startswith(_BOM) else text


def _split_physical_lines(text: str) -> list[str]:
    """Split on CR/LF only (CRLF, lone CR, lone LF).

    Unlike ``str.splitlines()`` this does NOT break on vertical tab
    (U+000B), form feed (U+000C), file/group/record separators
    (U+001C-U+001E), NEL (U+0085), U+2028 or U+2029.  Those are
    format/control characters *inside* an LTX line; splitting on them
    would hide them from the control-character checker and could split
    a section header in two, so they must stay within their line.
    """
    return re.sub(r"\r\n?|\n", "\n", text).split("\n")


def iter_malformed_header_lines(text: str) -> Iterator[tuple[int, str]]:
    """Yield ``(line_no, stripped_line)`` for unclosed section headers."""
    for idx, line in enumerate(_split_physical_lines(text), start=1):
        if _MALFORMED_HEADER_RE.match(line):
            yield idx, line.strip()


def malformed_header_conflicts(text: str) -> list[dict[str, Any]]:
    conflicts: list[dict[str, Any]] = []
    for line_no, line in iter_malformed_header_lines(text):
        conflicts.append(_conflict(
            line_no,
            "DLTX_MALFORMED_SECTION_HEADER",
            "",
            f"Line {line_no} starts a section header but has no closing ']': "
            f"{line!r}. A truncated header is ignored by the section parser "
            f"and would silently hide its section from validation.",
        ))
    return conflicts


def empty_header_conflicts(text: str) -> list[dict[str, Any]]:
    """Flag literal ``[]`` / ``![ ]`` headers that the parser may drop."""
    conflicts: list[dict[str, Any]] = []
    for line_no, line in enumerate(_split_physical_lines(text), start=1):
        if _EMPTY_HEADER_RE.match(line):
            conflicts.append(_conflict(
                line_no,
                "DLTX_EMPTY_SECTION_NAME",
                "",
                f"Line {line_no} has an empty section name ('[]'); the engine "
                f"cannot apply it and the parser currently drops it.",
            ))
    return conflicts


def iter_control_char_conflicts(text: str) -> Iterator[dict[str, Any]]:
    """Yield one conflict per control character (NUL included)."""
    for line_no, line in enumerate(_split_physical_lines(text), start=1):
        for match in _DISALLOWED_TEXT_CHAR_RE.finditer(line):
            char = match.group(0)
            yield _conflict(
                line_no,
                "DLTX_CONTROL_CHAR",
                "",
                f"Line {line_no} contains disallowed control character "
                f"U+{ord(char):04X}; LTX is line-based text and control "
                f"characters can corrupt keys/sections.",
            )


def empty_section_conflicts(sections: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Flag parsed sections with an empty name (``[]``)."""
    conflicts: list[dict[str, Any]] = []
    for section in sections:
        if section.get("section") == "":
            conflicts.append(_conflict(
                int(section.get("line_no", 0)),
                "DLTX_EMPTY_SECTION_NAME",
                "",
                f"Line {section.get('line_no', '?')} has an empty section "
                f"name ('[]'); the engine cannot apply it and the parser "
                f"currently drops it.",
            ))
    return conflicts


def duplicate_section_conflicts(sections: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Flag a section header declared more than once in the same file.

    The engine aborts with "Duplicate section 'X' wasn't marked as
    override" when a plain header repeats; mixed plain/override repeats
    are ambiguous and rejected too rather than silently choosing one.
    """
    seen: dict[str, tuple[int, bool]] = {}
    conflicts: list[dict[str, Any]] = []
    for section in sections:
        name = section.get("section") or ""
        if not name:
            continue
        line_no = int(section.get("line_no", 0))
        is_override = bool(section.get("is_override"))
        if name in seen:
            first_line, first_override = seen[name]
            marker = "override" if first_override else "plain"
            conflicts.append(_conflict(
                line_no,
                "DLTX_DUPLICATE_SECTION_IN_FILE",
                name,
                f"Section [{name}] is declared more than once in this file "
                f"(first at line {first_line} as {marker}); the engine "
                f"aborts on duplicate sections. Remove the duplicate or "
                f"consolidate the section.",
            ))
        else:
            seen[name] = (line_no, is_override)
    return conflicts


def syntax_conflicts(
    text: str,
    sections: Iterable[dict[str, Any]],
) -> list[dict[str, Any]]:
    """All internal-file syntax conflicts for *text*/*sections*.

    ``sections`` must be the result of :func:`parse_ltx_sections` for the
    same text so duplicate/empty detection line numbers line up.  A
    leading BOM is stripped here too: callers may pass the raw editor
    text while the parser already stripped it, and an unclosed header
    immediately after the BOM would otherwise be invisible.
    """
    text = strip_leading_bom(text)
    conflicts: list[dict[str, Any]] = []
    conflicts.extend(malformed_header_conflicts(text))
    conflicts.extend(iter_control_char_conflicts(text))
    conflicts.extend(empty_header_conflicts(text))
    conflicts.extend(empty_section_conflicts(sections))
    conflicts.extend(duplicate_section_conflicts(sections))
    # Stable, de-duplicated ordering by (code, line_no, section, message).
    # The message is part of the identity so several *distinct* control
    # characters on the same line are not collapsed into one conflict;
    # identical reports from different checks (e.g. an empty header that
    # is also an empty parsed section) still dedupe because their
    # messages match.
    unique: dict[tuple[str, int, str, str], dict[str, Any]] = {}
    for conflict in conflicts:
        unique.setdefault(
            (conflict["code"], int(conflict["line_no"]), conflict["section"],
             conflict["message"]),
            conflict,
        )
    return [unique[key] for key in sorted(unique)]


def validate_text_syntax(text: str, sections: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Backwards-compatible alias for :func:`syntax_conflicts`."""
    return syntax_conflicts(text, sections)
