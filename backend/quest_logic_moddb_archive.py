"""MO2/ModDB archive assembly: file-name bounds, metadata and zip writing."""
from __future__ import annotations

import hashlib
import zipfile

from atomic_io import atomic_output_path
from path_security import sanitize_ltx_value
from zip_entries import ZipEntryCollisionError, build_zip_entries

# The zip file name is a single path component (255 bytes on Linux/macOS)
# and contributes to the full path on Windows.  Mod names/versions are
# legitimately long (the field caps allow 128 chars each), so build a
# bounded name and keep a short digest of the original values to avoid
# silent collisions between different mods that truncate to the same
# prefix.  The readable name/version stay in meta.ini and the readme.
MAX_MO2_ZIP_FILENAME_LEN = 200


def build_moddb_zip_filename(mod_name: str, version: str) -> str:
    """Return a filesystem-safe, length-bounded MO2 zip file name."""
    base = f"{mod_name}_v{version}"
    suffix = ".zip"
    if len(base) + len(suffix) <= MAX_MO2_ZIP_FILENAME_LEN:
        return base + suffix
    digest = hashlib.sha256(
        f"{mod_name}\x00{version}".encode("utf-8")).hexdigest()[:12]
    keep = max(1, MAX_MO2_ZIP_FILENAME_LEN - len(suffix) - len(digest) - 2)
    return f"{base[:keep]}__{digest}{suffix}"


class ArchiveCollisionError(Exception):
    """Raised when explicit entries contain duplicates before assembly."""


def resolve_archive_entries(*, explicit_pairs, custom_pairs, generated_pairs):
    """Merge explicit, custom and generated members with precedence.

    Explicit files beat custom LTX blocks, which beat generated entries.
    Returns ``(merged, warnings)``; duplicate entries inside any single
    source raise :class:`ArchiveCollisionError`.
    """
    try:
        explicit_entries = build_zip_entries(explicit_pairs, on_duplicate="error")
        custom_entries = build_zip_entries(custom_pairs, on_duplicate="error")
        generated_entries = build_zip_entries(generated_pairs, on_duplicate="error")
    except ZipEntryCollisionError as exc:
        raise ArchiveCollisionError(str(exc)) from exc

    warnings = []
    merged = dict(explicit_entries)
    for arc, data in custom_entries:
        if arc in merged:
            warnings.append(f"Custom LTX block overrides explicit entry {arc!r}")
        merged[arc] = data
    generated_map = dict(generated_entries)
    collisions = sorted(set(merged) & set(generated_map))
    if collisions:
        for arc in collisions:
            warnings.append(
                f"Explicit/custom entry overrides generated entry {arc!r}")
        for arc in collisions:
            generated_map.pop(arc)
    for arc, data in generated_map.items():
        merged[arc] = data
    return merged, warnings


def build_meta_ini(*, version: str, zip_filename: str, description: str,
                   author: str) -> str:
    return f"""[General]
gameName=stalkeranomaly
modid=0
version={version}
newestVersion={version}
category="Quests, Storylines & Gameplay"
installationFile={zip_filename}
comments="{sanitize_ltx_value(description).replace(chr(34), chr(39))}"
notes="Exported directly from Anomaly 1.5.3 Studio ({sanitize_ltx_value(author).replace(chr(34), chr(39))})"
"""


def build_readme(*, mod_name: str, version: str, author: str,
                 description: str, zip_filename: str,
                 member_names: list[str]) -> str:
    readme_names = list(member_names) + ["meta.ini"]
    return f"""===========================================================================
{mod_name} (v{version})
Author: {author}
Target Compatibility: S.T.A.L.K.E.R. Anomaly 1.5.3 (100% Native Compatible)
Built with: Anomaly 1.5.3 Studio (100% Free, Open-Source MIT & AI-Transparent Toolkit)
===========================================================================

[EN] DESCRIPTION & INSTALLATION (ModDB / Mod Organizer 2 / Manual)
---------------------------------------------------------------------------
{description}

Installation via Mod Organizer 2 (MO2) — Recommended:
1. Open Mod Organizer 2 for S.T.A.L.K.E.R. Anomaly 1.5.3.
2. Click "Install a new mod from an archive" and select `{zip_filename}`.
3. Enable `{mod_name}` in your load order and launch Anomaly!

Manual Installation:
1. Extract the `gamedata` folder from `{zip_filename}` directly into your
   S.T.A.L.K.E.R. Anomaly 1.5.3 root folder.

===========================================================================
CREDITS & ACKNOWLEDGMENTS
---------------------------------------------------------------------------
- Mod Author / Creator: {author}
- Built with: S.T.A.L.K.E.R. Anomaly 1.5.3 Studio (Open-Source, MIT)
- Original S.T.A.L.K.E.R. Universe & X-Ray Engine: GSC Game World
- S.T.A.L.K.E.R. Anomaly 1.5.3: Anomaly Development Team
===========================================================================

Included Files ({len(readme_names) + 1}):
""" + "\n".join(f" - {p}" for p in readme_names) + "\n"


def write_archive(*, zip_path, merged: dict[str, bytes], meta_ini: str,
                  readme: str) -> list[str]:
    """Write the final zip and return the archive member names."""
    final_pairs = list(merged.items()) + [
        ("meta.ini", meta_ini.encode("utf-8")),
        ("README_ModDB.txt", readme.encode("utf-8")),
    ]
    try:
        entries = build_zip_entries(final_pairs, on_duplicate="error")
    except ZipEntryCollisionError as exc:
        raise ArchiveCollisionError(str(exc)) from exc
    with atomic_output_path(zip_path, backup=True) as tmp_zip, zipfile.ZipFile(
            tmp_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arc, data in entries:
            info = zipfile.ZipInfo(arc, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, data)
    return [arc for arc, _data in entries]
