"""Atomic pair-write for quest persistence (R1 bug hunt).

The custom overrides JSON and the per-project cp1251 string-table XML must
change together.  Writing one and leaving the other stale -- or raising
after the JSON had already been replaced -- produced half-updated projects
and HTTP 500s.  This module builds and strictly encodes the XML first,
writes XML then JSON, and rolls both back to their original bytes if any
write fails.  A character the legacy encoding cannot represent fails the
save before anything is written instead of silently becoming "?".
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from export_db0_string_table import (
    _nonempty_xml_string_text,
    append_string_table_xml_lines,
    is_exportable_string_id,
)
from autosave_json_safe import nonfinite_number_problems
from path_security import safe_join
from text_encoding import TextEncodingError, cp1251_bytes

logger = logging.getLogger("quest_logic_service")


def write_persisted_state(
    svc: Any,
    *,
    custom_file: Path,
    overrides: Dict[str, Any],
    active_project: str,
    warnings: list,
) -> Tuple[Dict[str, Path], Optional[dict]]:
    """Write the overrides JSON and the per-project string tables together.

    Returns ``(xml_paths, None)`` on success or ``(None, result)`` with a
    typed ``ok: False`` payload on failure.  On failure the override JSON
    is never left ahead of the XML: the XML is written first, and any
    failure (including a JSON write failure) rolls both files back to their
    original bytes.  The XML is encoded strictly, so an unencodable
    character is refused before the first write.
    """
    # Reject non-finite numbers before the first write: json.dumps would
    # emit invalid Infinity/NaN tokens while the API still reported success.
    problems = nonfinite_number_problems(overrides)
    if problems:
        return None, {"ok": False, "code": "NON_FINITE_PAYLOAD",
                      "error": f"Non-finite quest override value at "
                               f"{problems[0]}; nothing was written",
                      "warnings": warnings}
    xml_paths: Dict[str, Path] = {}
    xml_payload: Dict[str, bytes] = {}
    try:
        import project_service as _ps
        proj_gd = safe_join(_ps.PROJECTS_DIR, active_project, "gamedata")
        for lang in ("eng", "rus"):
            st_out = safe_join(
                proj_gd, "configs", "text", lang,
                "st_anomaly_studio_custom.xml")
            xml_lines = [
                '<?xml version="1.0" encoding="windows-1251" ?>',
                "<string_table>",
            ]
            for sid, svals in overrides["strings"].items():
                if not isinstance(svals, dict):
                    continue
                if not is_exportable_string_id(sid):
                    continue
                if overrides["string_projects"].get(sid, active_project) != active_project:
                    continue
                # Same X-Ray empty-text invariant as the export paths:
                # fall back across languages and to the string id.
                other_lang = "rus" if lang == "eng" else "eng"
                text = _nonempty_xml_string_text(
                    svals.get(lang), svals.get(other_lang), sid)
                append_string_table_xml_lines(xml_lines, sid, text)
            xml_lines.append("</string_table>")
            xml_paths[lang] = st_out
            xml_payload[lang] = cp1251_bytes(
                "\n".join(xml_lines), context=f"string table {st_out}")
    except TextEncodingError as exc:
        return None, {"ok": False,
                      "code": "STRING_ENCODING_NOT_REPRESENTABLE",
                      "error": str(exc), "warnings": warnings}
    except Exception:
        logger.exception("Could not build project string tables for %s",
                         active_project)
        return None, {"ok": False, "code": "STRING_TABLE_WRITE_FAILED",
                      "error": (f"Could not prepare the project string "
                                f"tables for '{active_project}'"),
                      "warnings": warnings}

    # Keep the original XML bytes so a late failure can roll the tables
    # back instead of leaving the project half-updated.
    original_xml: Dict[str, Optional[bytes]] = {}
    for lang, path in xml_paths.items():
        try:
            original_xml[lang] = path.read_bytes() if path.is_file() else None
        except OSError:
            original_xml[lang] = None

    def _rollback_xml() -> None:
        for lang, data in original_xml.items():
            target = xml_paths[lang]
            try:
                if data is None:
                    # The original did not exist; remove a file we may
                    # have created.  Skip if the parent is no longer a
                    # directory (e.g. the eng component was replaced by
                    # a regular file).
                    if target.is_file():
                        target.unlink(missing_ok=True)
                else:
                    svc.atomic_write_bytes(target, data)
            except Exception:
                logger.exception("Could not roll back %s", target)

    # XML first, JSON last: if the JSON write fails the XML is rolled
    # back; if an XML write fails the JSON has not been touched yet.
    try:
        for lang in ("eng", "rus"):
            st_out = xml_paths[lang]
            st_out.parent.mkdir(parents=True, exist_ok=True)
            svc.atomic_write_bytes(st_out, xml_payload[lang])
    except Exception as exc:
        _rollback_xml()
        logger.warning("Could not write project string tables for %s: %s",
                       active_project, exc)
        return None, {"ok": False, "code": "STRING_TABLE_WRITE_FAILED",
                      "error": (f"Could not write the project string "
                                f"tables for '{active_project}': "
                                f"{type(exc).__name__}: {exc}"),
                      "warnings": warnings}

    try:
        original_json = (custom_file.read_bytes()
                         if custom_file.is_file() else None)
    except OSError:
        original_json = None

    def _restore_json() -> None:
        try:
            if original_json is None:
                custom_file.unlink(missing_ok=True)
            else:
                svc.atomic_write_text(
                    custom_file, original_json.decode("utf-8"), backup=False)
        except Exception:
            logger.exception("Could not roll back %s", custom_file)

    try:
        svc.atomic_write_text(
            custom_file, json.dumps(overrides, indent=2, ensure_ascii=False),
            backup=True)
    except Exception as exc:
        _restore_json()
        _rollback_xml()
        logger.warning("Could not write custom quest overrides for %s: %s",
                       custom_file, exc)
        return None, {"ok": False, "code": "STRING_TABLE_WRITE_FAILED",
                      "error": (f"Could not write the custom quest "
                                f"overrides: {type(exc).__name__}: {exc}"),
                      "warnings": warnings}

    return xml_paths, None
