"""Strict, transactional writes for loading-screen tips (R1 hardening).

The old writer decoded the game XML, substituted the new text and wrote it
back with cp1251 + errors="replace": a character the X-Ray code page cannot
represent became "?" while the API still returned ok=True.  Here every XML
is rendered and strictly encoded before anything is written, and the
override index plus every touched XML file are rolled back together on failure.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

import project_scope
from atomic_io import atomic_write_bytes, atomic_write_text
from path_security import escape_xml_attr, escape_xml_text, validate_identifier

logger = logging.getLogger(__name__)

ENCODING_CODE = "STRING_ENCODING_NOT_REPRESENTABLE"
WRITE_CODE = "LOADSCREEN_WRITE_FAILED"
INPUT_CODE = "INVALID_TIP_INPUT"
CORRUPT_CODE = "LOADSCREEN_CORRUPT"


def _input_error(message: str) -> dict:
    return {"ok": False, "code": INPUT_CODE, "http_status": 400,
            "error": message}


def render_tip_xml(raw: str, sid: str, text: str) -> str:
    """Replace *sid*'s <text>, or append it before </string_table>."""
    esc = escape_xml_text(text)
    pat = re.compile(
        r'(<string\s+id="' + re.escape(sid) + r'"\s*>\s*<text>)'
        r'(.*?)(</text>\s*</string>)', re.S)
    if pat.search(raw):
        return pat.sub(lambda m: m.group(1) + esc + m.group(3), raw)
    insertion = (
        f'\n\t<string id="{escape_xml_attr(sid)}">\n'
        f'\t\t<text>{esc}</text>\n\t</string>\n</string_table>')
    return raw.replace("</string_table>", insertion)


def build_tip_payloads(configs: Path, sid: str,
                       eng_txt: str, rus_txt: str):
    """Return ([(xml_path, encoded_bytes)], error).

    Every existing XML is rendered and strictly cp1251-encoded before the
    caller writes anything, so one unencodable character in either
    language aborts the whole save with no partial update.
    """
    payloads = []
    for lang, text in (("eng", eng_txt), ("rus", rus_txt or eng_txt)):
        if not text:
            continue
        xml_path = configs / "text" / lang / "ui_st_loadscreen.xml"
        if not xml_path.is_file():
            continue
        raw = xml_path.read_bytes().decode("cp1251", "ignore")
        try:
            data = render_tip_xml(raw, sid, text).encode("cp1251")
        except UnicodeEncodeError as exc:
            char = exc.object[exc.start] if exc.start < len(exc.object) else ""
            return [], {
                "ok": False,
                "code": ENCODING_CODE,
                "http_status": 400,
                "error": ("Loading-screen text is not representable in "
                          f"cp1251 (U+{ord(char):04X} at position "
                          f"{exc.start}); nothing was written"),
                "language": lang,
                "id": sid,
            }
        payloads.append((xml_path, data))
    return payloads, None


def write_tip_transactionally(custom_ls: Path, custom_json: str,
                              payloads) -> dict:
    """Write the override index and XMLs as one commit; roll back on error."""
    targets = [custom_ls] + [path for path, _ in payloads]
    snapshots = [(path, path.read_bytes() if path.is_file() else None)
                 for path in targets]
    try:
        atomic_write_text(custom_ls, custom_json, backup=True)
        for xml_path, data in payloads:
            atomic_write_bytes(xml_path, data, backup=True)
    except Exception as exc:
        for path, original in snapshots:
            try:
                if original is None:
                    path.unlink(missing_ok=True)
                else:
                    atomic_write_bytes(path, original, backup=True)
            except OSError:
                logger.exception("Could not roll back %s", path)
        return {
            "ok": False,
            "code": WRITE_CODE,
            "http_status": 500,
            "error": (f"Loading-screen tip could not be saved: {exc}; "
                      "previous contents were restored"),
        }
    return {"ok": True}


def prepare_tip(svc, payload: dict) -> dict:
    """Validate *payload* and build the override JSON plus XML bytes.

    Returns a result dict.  Nothing is written here; the caller commits
    only when ok is True.  A corrupt override index is refused (never
    silently replaced) and an unencodable character is refused before any
    file is touched.
    """
    if not isinstance(payload, dict):
        return _input_error("Tip payload must be an object")
    raw_id = payload.get("id")
    if not isinstance(raw_id, str):
        return _input_error("Tip 'id' must be a non-empty string")
    sid = raw_id.strip()
    if not sid:
        return _input_error("Missing id")
    try:
        sid = validate_identifier(sid, "string id")
    except ValueError:
        return _input_error(
            "Invalid id (letters, digits, dot, dash or underscore only)")
    for key in ("eng", "rus"):
        if key in payload and not isinstance(payload[key], str):
            return _input_error(f"Tip '{key}' must be a string or omitted")
    eng_txt = (payload.get("eng") or "").strip()
    rus_txt = (payload.get("rus") or "").strip()
    if not eng_txt and not rus_txt:
        return _input_error("Tip text must not be empty")

    payloads, encode_error = build_tip_payloads(
        svc.CONFIGS, sid, eng_txt, rus_txt)
    if encode_error is not None:
        return encode_error

    custom_ls = svc.INDEX_DIR / "loadscreen_custom.json"
    try:
        ov = json.loads(custom_ls.read_text(encoding="utf-8")) if custom_ls.is_file() else {}
        if not isinstance(ov, dict):
            raise ValueError("root is not a JSON object")
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return {"ok": False, "code": CORRUPT_CODE, "http_status": 500,
                "error": f"loadscreen_custom.json is corrupt ({exc}); nothing was written"}
    active_project = project_scope.active_project_id()
    if any(isinstance(v, dict) and project_scope.entry_project(v) is None
           for v in ov.values()):
        project_scope.backup_before_migration(custom_ls)
        project_scope.migrate_legacy_entries(ov.values(), active_project)
    ov[sid] = {"eng": eng_txt, "rus": rus_txt or eng_txt,
               project_scope.PROJECT_TAG: active_project}
    try:
        custom_json = json.dumps(ov, indent=2, ensure_ascii=False)
    except (TypeError, ValueError) as exc:
        return {"ok": False, "code": CORRUPT_CODE, "http_status": 500,
                "error": f"Tip override could not be serialized: {exc}"}
    return {"ok": True, "custom_json": custom_json, "payloads": payloads,
            "id": sid, "eng": eng_txt, "rus": rus_txt}