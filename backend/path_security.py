"""Central path-containment and output-escaping helpers for Anomaly Studio.

Security model: every path that originates from an HTTP request, a mod
archive, or user-editable project data is untrusted.  Such paths must be
resolved through :func:`safe_join` (or checked with :func:`is_within`)
before any read or write, so a crafted ``../`` segment, an absolute path,
or a symlink can never escape the intended base directory.

The escaping helpers cover the text formats the studio generates
(Lua spawn scripts, XML dialog files, LTX configs).  Values coming from
the UI or from imported mods must never be interpolated raw.
"""
from __future__ import annotations

import re
from pathlib import Path
from xml.sax.saxutils import escape as _xml_escape

__all__ = [
    "PathTraversalError",
    "is_within",
    "safe_join",
    "sanitize_component",
    "validate_identifier",
    "escape_lua_string",
    "escape_xml_attr",
    "escape_xml_text",
    "sanitize_ltx_value",
    "sanitize_ltx_key",
]


class PathTraversalError(ValueError):
    """Raised when a path would escape its allowed base directory."""


def is_within(path: Path | str, base: Path | str) -> bool:
    """Return True iff *path* resolves to *base* itself or below it.

    Uses real path resolution (symlinks included) and component-wise
    comparison, unlike the old ``str.startswith`` checks that treated a
    sibling such as ``configs_evil`` as inside ``configs``.
    """
    base_resolved = Path(base).resolve()
    path_resolved = Path(path).resolve()
    return path_resolved == base_resolved or base_resolved in path_resolved.parents


def safe_join(base: Path | str, *parts: str) -> Path:
    """Join *parts* under *base*, refusing anything that escapes it.

    Absolute parts, ``..`` segments and symlink escapes raise
    :class:`PathTraversalError`.  Backslashes are treated as separators
    too, so Windows-style traversal (``..\\..\\evil``) is caught on
    POSIX systems as well.  The returned path is absolute and resolved;
    it does not need to exist yet.
    """
    base_resolved = Path(base).resolve()
    candidate = base_resolved
    for part in parts:
        if part is None:
            raise PathTraversalError("Path component must not be None")
        text = str(part).replace("\\", "/")
        if not text or text in (".",):
            continue
        part_path = Path(text)
        if part_path.is_absolute() or re.match(r"^[A-Za-z]:", text):
            raise PathTraversalError(f"Absolute path not allowed here: {part!r}")
        candidate = candidate / part_path
    resolved = candidate.resolve()
    if resolved != base_resolved and base_resolved not in resolved.parents:
        raise PathTraversalError(
            f"Path {resolved} escapes allowed directory {base_resolved}"
        )
    return resolved


_UNSAFE_COMPONENT_CHARS = re.compile(r"[^A-Za-z0-9._-]+")


def sanitize_component(name: str, fallback: str = "default") -> str:
    """Reduce *name* to a single safe file/directory name component.

    Directory separators and traversal segments are removed, so the
    result can always be joined under a base directory.  Returns
    *fallback* when nothing usable remains.
    """
    text = str(name or "").replace("\\", "/").split("/")[-1].strip()
    text = _UNSAFE_COMPONENT_CHARS.sub("_", text).strip("._")
    if not text or text in (".", ".."):
        return fallback
    return text[:128]


_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$")


def validate_identifier(value: str, what: str = "identifier") -> str:
    """Validate an ID used in generated Lua/XML/LTX (quest IDs etc.).

    Only a conservative character set is allowed; anything containing
    whitespace, quotes, brackets or newlines is rejected so it cannot
    break out of the generated syntax.
    """
    text = str(value or "")
    if not _IDENTIFIER_RE.match(text):
        raise ValueError(f"Invalid {what}: {value!r}")
    return text


def escape_lua_string(value: object) -> str:
    """Escape *value* for use inside a double-quoted Lua string literal."""
    text = str(value if value is not None else "")
    return (
        text.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("'", "\\'")
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\0", "")
    )


def escape_xml_attr(value: object) -> str:
    """Escape *value* for use inside a double-quoted XML attribute."""
    return _xml_escape(str(value if value is not None else ""), {'"': "&quot;"})


def escape_xml_text(value: object) -> str:
    """Escape *value* for use as XML element text."""
    return _xml_escape(str(value if value is not None else ""))


def sanitize_ltx_value(value: object) -> str:
    """Make *value* safe as a single-line LTX value.

    LTX is line-based: a newline in a value would let it inject whole
    new keys or ``[sections]``.  Newlines and NULs are collapsed to
    spaces; the value itself is otherwise preserved.
    """
    text = str(value if value is not None else "")
    return re.sub(r"[\r\n\0]+", " ", text).strip()


def sanitize_ltx_key(value: object) -> str:
    """Validate an LTX key/section name (no brackets, ``=`` or newlines)."""
    text = str(value or "").strip()
    if not text or re.search(r"[\[\]=\r\n\0;]", text):
        raise ValueError(f"Invalid LTX key: {value!r}")
    return text
