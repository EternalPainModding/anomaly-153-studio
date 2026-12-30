"""Loading-screen tip rename support (R1 audit).

Saving a tip under a *new* string id used to leave the old id in both the
override index and the XMLs, so the list kept a ghost entry (duplicate text)
after a rename. This module owns the removal so the commit stays atomic:

  * ``remove_tip_xml`` drops one ``<string id="...">`` element,
  * ``tip_ids_in_xml`` collects tip ids for the duplicate check,
  * ``build_tip_payloads_with_rename`` applies the removal and the new tip to
    the *same* XML text in one pass (rendering both from the original would
    let the new write resurrect the old id) and refuses to overwrite a
    different tip's id.

It is called from ``quest_logic_loadscreen_write.prepare_tip`` (function-local
import, so the module graph stays acyclic).
"""
from __future__ import annotations

import re

import project_scope
from quest_logic_loadscreen_write import (
    ENCODING_CODE, build_tip_payloads, render_tip_xml,
)

_TIP_ELEMENT_RE = re.compile(
    r'<string\s+id="(?P<id>[^"]*)"\s*>\s*<text>.*?</text>\s*</string>', re.S)


def remove_tip_xml(raw: str, sid: str) -> str:
    """Remove the tip element for *sid* (no-op when absent)."""
    pat = re.compile(
        r'[ \t]*<string\s+id="' + re.escape(sid) + r'"\s*>\s*<text>.*?</text>\s*</string>[ \t]*\n?',
        re.S,
    )
    return pat.sub("", raw)


def tip_ids_in_xml(raw: str) -> set[str]:
    return {m.group("id") for m in _TIP_ELEMENT_RE.finditer(raw)}


def _encoding_error(lang: str, sid: str, exc: UnicodeEncodeError) -> dict:
    char = exc.object[exc.start] if exc.start < len(exc.object) else ""
    return {
        "ok": False,
        "code": ENCODING_CODE,
        "http_status": 400,
        "error": (f"Loading-screen tip id '{sid}' cannot be saved: text is not "
                  f"cp1251 representable (U+{ord(char):04X}); nothing was written"),
        "language": lang,
        "id": sid,
    }


def build_tip_payloads_with_rename(configs, sid, eng_txt, rus_txt,
                                   previous_id, ov, active_project):
    """Build payloads that rename *previous_id* to *sid* (or just save *sid*).

    Mutates *ov* by dropping the previous entry (active project only) and
    refuses to overwrite a different tip's id. Each XML is read once and both
    the removal and the new tip are applied to it, so the commit cannot
    resurrect the old id. Returns (payloads, error).
    """
    previous_id = previous_id.strip() if isinstance(previous_id, str) else ""
    rename = bool(previous_id) and previous_id != sid
    if rename:
        if sid in ov:
            return [], {"ok": False, "code": "LOADSCREEN_DUPLICATE_ID",
                        "http_status": 409,
                        "error": f"Tip ID '{sid}' is already used by another tip"}
        old = ov.get(previous_id)
        if old is not None and not project_scope.belongs_to(old, active_project):
            return [], {"ok": False, "code": "LOADSCREEN_DUPLICATE_ID",
                        "http_status": 409,
                        "error": f"Tip ID '{previous_id}' belongs to another project"}
        for lang in ("eng", "rus"):
            xml_path = configs / "text" / lang / "ui_st_loadscreen.xml"
            if not xml_path.is_file():
                continue
            raw = xml_path.read_bytes().decode("cp1251", "ignore")
            if sid in tip_ids_in_xml(raw):
                return [], {"ok": False, "code": "LOADSCREEN_DUPLICATE_ID",
                            "http_status": 409,
                            "error": f"Tip ID '{sid}' is already used by another tip"}
        ov.pop(previous_id, None)

    if not rename:
        return build_tip_payloads(configs, sid, eng_txt, rus_txt)

    payloads = []
    for lang, text in (("eng", eng_txt), ("rus", rus_txt or eng_txt)):
        if not text:
            continue
        xml_path = configs / "text" / lang / "ui_st_loadscreen.xml"
        if not xml_path.is_file():
            continue
        raw = xml_path.read_bytes().decode("cp1251", "ignore")
        raw = remove_tip_xml(raw, previous_id)
        try:
            data = render_tip_xml(raw, sid, text).encode("cp1251")
        except UnicodeEncodeError as exc:
            return [], _encoding_error(lang, sid, exc)
        payloads.append((xml_path, data))
    return payloads, None
