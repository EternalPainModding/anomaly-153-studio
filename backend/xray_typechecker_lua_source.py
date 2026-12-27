#!/usr/bin/env python3
"""Lua source sanitization helpers shared by the X-Ray mod typechecker."""
from __future__ import annotations

import re
from pathlib import Path
from typing import List, Optional

from parser_caps import read_text_capped


def _strip_lua_long_brackets(code: str, include_strings: bool) -> str:
    """Replace Lua long-bracket comments (and optionally long strings)
    with their newlines, in near-linear time.

    The previous lazy regex rescans to EOF for every unclosed opener
    (quadratic on pathological scripts). Failed closer searches are
    memoised per '=' count, and absurd '=' runs (>64) are not treated
    as long brackets at all.
    """
    out: List[str] = []
    pos = 0
    failed_eq: set = set()
    n = len(code)
    while pos < n:
        cand = code.find("[", pos)
        if cand == -1:
            out.append(code[pos:])
            break
        is_comment = cand >= 2 and code[cand - 2:cand] == "--"
        if not is_comment and not include_strings:
            out.append(code[pos:cand + 1])
            pos = cand + 1
            continue
        eq = 0
        while cand + 1 + eq < n and code[cand + 1 + eq] == "=":
            eq += 1
        if eq > 64 or cand + 1 + eq >= n or code[cand + 1 + eq] != "[":
            out.append(code[pos:cand + 1])
            pos = cand + 1
            continue
        start = cand - 2 if is_comment else cand
        body_start = cand + 2 + eq
        closer = "]" + "=" * eq + "]"
        end = -1 if eq in failed_eq else code.find(closer, body_start)
        if end == -1:
            failed_eq.add(eq)
            out.append(code[pos:cand + 1])
            pos = cand + 1
            continue
        out.append(code[pos:start])
        out.append("\n" * code.count("\n", start, end + len(closer)))
        pos = end + len(closer)
    return "".join(out)


def _strip_lua_comments(code: str) -> str:
    """Removes Lua block comments `--[[ ... ]]` and single-line comments `--...` while keeping line count."""
    s = _strip_lua_long_brackets(code, include_strings=False)
    out_lines = []
    for line in s.splitlines():
        # Fast path (performance): no comment marker, nothing to strip.
        if "--" not in line:
            out_lines.append(line)
            continue
        # Remove single-line comment outside simple strings
        in_sq = False
        in_dq = False
        esc = False
        cut_idx = None
        for i, ch in enumerate(line):
            if esc:
                esc = False
                continue
            if ch == "\\":
                esc = True
                continue
            if ch == "'" and not in_dq:
                in_sq = not in_sq
            elif ch == '"' and not in_sq:
                in_dq = not in_dq
            elif (ch == "-" and not in_sq and not in_dq
                    and line[i + 1:i + 2] == "-"):
                cut_idx = i
                break
        out_lines.append(line[:cut_idx] if cut_idx is not None else line)
    return "\n".join(out_lines)


def _strip_lua_comments_and_strings(code: str) -> str:
    """Removes Lua comments and string contents (preserving newlines) for bracket/keyword balance checking."""
    # Strip block comments and long bracket strings [[ ... ]] / [=[ ... ]=]
    s = _strip_lua_long_brackets(code, include_strings=True)
    out_lines = []
    for line in s.splitlines():
        # Fast path (performance): no strings/comments to strip.
        if "--" not in line and "'" not in line and '"' not in line:
            out_lines.append(line)
            continue
        res = []
        append = res.append
        in_sq = False
        in_dq = False
        esc = False
        for i, ch in enumerate(line):
            if esc:
                esc = False
                continue
            if ch == "\\":
                esc = True
                continue
            if (not in_sq and not in_dq and ch == "-"
                    and line[i + 1:i + 2] == "-"):
                break
            if ch == "'" and not in_dq:
                in_sq = not in_sq
                append(" ")
            elif ch == '"' and not in_sq:
                in_dq = not in_dq
                append(" ")
            elif in_sq or in_dq:
                append(" ")
            else:
                append(ch)
        out_lines.append("".join(res))
    return "\n".join(out_lines)


def _script_has_function(script_path: Path, func_name: str, module_name: str) -> bool:
    if not script_path.is_file():
        return False
    clean = _strip_lua_comments((read_text_capped(script_path, encoding="utf-8") or ""))
    patterns = [
        rf"\bfunction\s+{re.escape(func_name)}\s*\(",
        rf"\bfunction\s+{re.escape(module_name)}\s*\.\s*{re.escape(func_name)}\s*\(",
        rf"\b{re.escape(func_name)}\s*=\s*function\s*\(",
    ]
    return any(re.search(p, clean) for p in patterns)

