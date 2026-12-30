"""Central path-containment and output-escaping helpers for Anomaly Studio.

Security model: every path that originates from an HTTP request, a mod
archive, or user-editable project data is untrusted and must be resolved
through :func:`safe_join` (or checked with :func:`is_within`) before any
read or write, so ``../``, absolute paths and symlink escapes cannot leave
the intended base directory.  The escaping helpers cover the generated text
formats (Lua, XML, LTX); values from the UI or imported mods are never
interpolated raw.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from xml.sax.saxutils import escape as _xml_escape

__all__ = [
    "PathTraversalError",
    "WriteTargetError",
    "validate_write_target",
    "validate_gamedata_target",
    "is_system_path",
    "is_within",
    "safe_join",
    "sanitize_component",
    "validate_identifier",
    "escape_lua_string",
    "escape_xml_attr",
    "escape_xml_text",
    "xml_safe_text",
    "sanitize_ltx_value",
    "sanitize_ltx_key",
]


class PathTraversalError(ValueError):
    """Raised when a path would escape its allowed base directory."""


def is_within(path: Path | str, base: Path | str) -> bool:
    """Return True iff *path* resolves to *base* itself or below it, using
    real resolution (symlinks included) and component-wise comparison,
    unlike ``str.startswith`` (which treated ``configs_evil`` as inside).
    """
    base_resolved = Path(base).resolve()
    path_resolved = Path(path).resolve()
    return path_resolved == base_resolved or base_resolved in path_resolved.parents


def safe_join(base: Path | str, *parts: str) -> Path:
    """Join *parts* under *base*, refusing anything that escapes it.

    Absolute parts, ``..`` segments and symlink escapes raise
    :class:`PathTraversalError`; backslashes are separators too (so
    ``..\\..\\evil`` is caught on POSIX).  Result is absolute/resolved.
    """
    base_resolved = Path(base).resolve()
    candidate = base_resolved
    for part in parts:
        if part is None:
            raise PathTraversalError("Path component must not be None")
        text = str(part).replace("\\", "/")
        if not text or text in (".",):
            continue
        if "\x00" in text:
            raise PathTraversalError("Path component contains a NUL byte")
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
    """Reduce *name* to one safe component; *fallback* if unusable."""
    text = str(name or "").replace("\\", "/").split("/")[-1].strip()
    text = _UNSAFE_COMPONENT_CHARS.sub("_", text).strip("._")
    if not text or text in (".", ".."):
        return fallback
    return text[:128]


_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$")


def validate_identifier(value: str, what: str = "identifier") -> str:
    """Validate an ID for generated Lua/XML/LTX (conservative charset)."""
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


# XML 1.0 forbids most C0 controls, lone surrogates and non-characters;
# X-Ray rejects/mangles them, so they are dropped before escaping.
_XML_INVALID_CHARS_RE = re.compile(
    "[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def xml_safe_text(value: object) -> str:
    """Coerce *value* to text containing only XML 1.0 legal characters."""
    text = str(value if value is not None else "")
    return _XML_INVALID_CHARS_RE.sub("", text)


def escape_xml_attr(value: object) -> str:
    """Escape *value* for use inside a double-quoted XML attribute."""
    return _xml_escape(xml_safe_text(value), {'"': "&quot;"})


def escape_xml_text(value: object) -> str:
    """Escape *value* for use as XML element text."""
    return _xml_escape(xml_safe_text(value))


def sanitize_ltx_value(value: object) -> str:
    """Make *value* safe as a single-line LTX value (newlines/NULs -> spaces)."""
    text = str(value if value is not None else "")
    return re.sub(r"[\r\n\0]+", " ", text).strip()


def sanitize_ltx_key(value: object) -> str:
    """Validate an LTX key/section name (no brackets, ``=`` or newlines)."""
    text = str(value or "").strip()
    if not text or re.search(r"[\[\]=\r\n\0;]", text):
        raise ValueError(f"Invalid LTX key: {value!r}")
    return text


class WriteTargetError(ValueError):
    """Raised when a payload-supplied write target is not allowlisted."""


# Directories the authenticated local API must never write into.
_POSIX_SYSTEM_ROOTS = (
    "/etc", "/usr", "/bin", "/sbin", "/lib", "/lib64", "/boot",
    "/sys", "/proc", "/dev", "/var/lib", "/var/log", "/root",
    "/System", "/Library", "/private/etc", "/private/var",
)
_WINDOWS_SYSTEM_PARTS = (
    "windows", "program files", "program files (x86)", "programdata",
    "system volume information", "$recycle.bin", "recovery",
)


def _expanduser(raw: object) -> Path:
    """Expand ~user/~; raise WriteTargetError (never raw RuntimeError/ValueError)."""
    try:
        return Path(str(raw)).expanduser()
    except (RuntimeError, OSError, ValueError):
        raise WriteTargetError(f"path cannot be expanded: {raw!r}") from None


def path_is_resolvable(raw: object) -> bool:
    """True if *raw* expands and resolves (no NUL/unknown ~user/loop)."""
    if raw is None or "\x00" in str(raw):
        return False
    try:
        _expanduser(raw).resolve()
    except (WriteTargetError, OSError, RuntimeError, ValueError):
        return False
    return True


def is_system_path(path: Path | str) -> bool:
    """True iff *path* is a system directory (or inside one)."""
    try:
        resolved = _expanduser(path).resolve()
    except (WriteTargetError, OSError, RuntimeError, ValueError):
        # Unresolvable (unknown ~user, NUL, symlink loop): not a system dir.
        return False
    text = str(resolved).replace("\\", "/")
    lowered = text.lower()
    # Strip a Windows drive prefix so D:\etc\evil still counts as /etc.
    undriven = re.sub(r"^[A-Za-z]:", "", text)
    for root in _POSIX_SYSTEM_ROOTS:
        if undriven == root or undriven.startswith(root + "/"):
            return True
    # Windows: C:\\Windows, D:\\Program Files\\... (drive letter varies).
    parts = [part.lower() for part in resolved.parts]
    if os.name == "nt" or re.match(r"^[a-z]:/", lowered):
        if len(parts) >= 2 and parts[1] in _WINDOWS_SYSTEM_PARTS:
            return True
        if "windows" in parts and "system32" in parts:
            return True
    return False


def validate_write_target(
    raw_path: object,
    *,
    allowed_roots: "list[Path | str] | tuple[Path | str, ...]" = (),
    purpose: str = "write target",
    allow_user_dirs: bool = True,
) -> Path:
    """Validate a payload-supplied directory the API wants to write to.

    Allowlist model (Phase 1.6): the target must resolve inside one of
    *allowed_roots* or -- unless ``allow_user_dirs=False`` -- inside the
    user's home / a removable-media mount (``/mnt``, ``/media``) / ``/tmp``
    where game installs commonly live.  System directories, the filesystem
    root and the home directory itself are always refused.  Returns the
    resolved path; raises :class:`WriteTargetError` otherwise.
    """
    if raw_path is None or not str(raw_path).strip():
        raise WriteTargetError(f"{purpose}: no directory given")
    if "\x00" in str(raw_path):
        raise WriteTargetError(f"{purpose}: path contains a NUL byte")
    try:
        target = _expanduser(raw_path).resolve()
    except (WriteTargetError, OSError, RuntimeError, ValueError):
        raise WriteTargetError(
            f"{purpose}: path cannot be resolved: {raw_path!r}") from None
    if is_system_path(target):
        raise WriteTargetError(
            f"{purpose}: refusing to write into system directory {target}")
    if target.parent == target:
        raise WriteTargetError(
            f"{purpose}: refusing to write into filesystem root {target}")
    home = Path.home().resolve()
    if target == home:
        raise WriteTargetError(
            f"{purpose}: refusing to write directly into home directory {target}")
    explicit: list[Path] = []
    for root in allowed_roots:
        if root:
            try:
                explicit.append(_expanduser(root).resolve())
            except (WriteTargetError, OSError, RuntimeError, ValueError):
                raise WriteTargetError(
                    f"{purpose}: allowed root cannot be resolved: {root!r}")
    if allow_user_dirs:
        roots = explicit + [home, Path("/mnt"), Path("/media"), Path("/tmp")]
    else:
        roots = explicit
    if os.name == "nt":
        # Explicitly allowlisted roots win even for POSIX-style input.
        for root in explicit:
            if target == root or root in target.parents:
                return target
        # POSIX-style absolute paths mean "root of the current drive" on Windows.
        raw = str(raw_path).strip().replace("\\", "/")
        if raw.startswith("/") and not raw.startswith("//"):
            raise WriteTargetError(
                f"{purpose}: POSIX-style path {raw_path!r} is not a "
                "valid Windows write target (use a drive letter)")
        if not allow_user_dirs:
            raise WriteTargetError(
                f"{purpose}: {target} is outside the allowed write roots "
                f"({', '.join(str(r) for r in roots) or 'none'})")
        # Any non-system drive is plausible; the system block above is the guard.
        return target
    for root in roots:
        if target == root or root in target.parents:
            return target
    if allow_user_dirs:
        raise WriteTargetError(
            f"{purpose}: {target} is outside the allowed write roots "
            f"(studio/configured paths, home, /mnt, /media, /tmp)")
    raise WriteTargetError(
        f"{purpose}: {target} is outside the allowed write roots "
        f"({', '.join(str(r) for r in roots) or 'none'})")


def validate_gamedata_target(
    raw_path: object,
    *,
    root: "Path | str",
    project: "str | None" = None,
    purpose: str = "gamedata_dir",
) -> Path:
    """Strict allowlist for API-supplied ``gamedata`` directories.

    Unlike :func:`validate_write_target` in its default mode, user home,
    ``/tmp``, ``/mnt`` and ``/media`` are never accepted here.  Only
    ``<root>/gamedata``, ``<root>/exports/gamedata``,
    ``<root>/exports/<name>/gamedata`` and
    ``<root>/projects/<name>/gamedata`` (optionally constrained to
    *project*) are valid.  Returns the resolved path or raises
    :class:`WriteTargetError`.
    """
    try:
        root_resolved = _expanduser(root).resolve()
    except (WriteTargetError, OSError, RuntimeError, ValueError):
        raise WriteTargetError(
            f"{purpose}: root cannot be resolved: {root!r}") from None
    target = validate_write_target(
        raw_path,
        allowed_roots=[root_resolved],
        purpose=purpose,
        allow_user_dirs=False,
    )
    try:
        rel = target.relative_to(root_resolved)
    except ValueError:
        raise WriteTargetError(
            f"{purpose}: {target} is outside the Studio root {root_resolved}")
    parts = rel.parts
    allowed = parts == ("gamedata",) or parts == ("exports", "gamedata")
    if (len(parts) == 3 and parts[2] == "gamedata"
            and parts[0] in ("projects", "exports") and parts[1]):
        if parts[0] == "projects" and project is not None:
            expected = sanitize_component(str(project), fallback="default")
            allowed = parts[1] == expected
        else:
            allowed = True
    if not allowed:
        raise WriteTargetError(
            f"{purpose}: {target} is not an allowed project/export "
            "gamedata directory (expected projects/<name>/gamedata, "
            "exports/<name>/gamedata or exports/gamedata)")
    return target
