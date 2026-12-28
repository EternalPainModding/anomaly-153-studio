"""XML/DXML renderers for generated dialog bundles.

Owns every text serialization step: fragment XML blocks, the patched level
file with its `#include`, both string tables, and the DXML NPC linker
script.  Pure functions, no I/O or normalization decisions.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

from path_security import escape_lua_string, escape_xml_attr, escape_xml_text

from dialog_dxml_parsing import _nonempty_text, _valid_string_id


def _xml_escape(text: object) -> str:
    """Escape XML special characters in element text content."""
    return escape_xml_text(text)


def _xml_attr_escape(text: object) -> str:
    """Escape XML special characters in attribute values."""
    return escape_xml_attr(text).replace("'", "&apos;")


def _render_dialog_block_xml(dlg: Dict[str, Any]) -> str:
    """Render a single `<dialog id="...">...</dialog>` block with clean indentation."""
    did = _xml_attr_escape(dlg["id"])
    prio = dlg.get("priority")
    prio_attr = f' priority="{_xml_attr_escape(str(prio))}"' if prio is not None and str(prio) != "" else ""

    lines: List[str] = [f'    <dialog id="{did}"{prio_attr}>']

    for init_fn in dlg.get("init_func", []):
        lines.append(f"        <init_func>{_xml_escape(init_fn)}</init_func>")
    for pre in dlg.get("precondition", []):
        lines.append(f"        <precondition>{_xml_escape(pre)}</precondition>")
    for hi in dlg.get("has_info", []):
        lines.append(f"        <has_info>{_xml_escape(hi)}</has_info>")
    for dhi in dlg.get("dont_has_info", []):
        lines.append(f"        <dont_has_info>{_xml_escape(dhi)}</dont_has_info>")

    lines.append("        <phrase_list>")
    for ph in dlg["phrases"]:
        pid = _xml_attr_escape(ph["id"])
        lines.append(f'            <phrase id="{pid}">')
        lines.append(f"                <text>{_xml_escape(ph['text'])}</text>")
        for pre in ph.get("precondition", []):
            lines.append(f"                <precondition>{_xml_escape(pre)}</precondition>")
        for hi in ph.get("has_info", []):
            lines.append(f"                <has_info>{_xml_escape(hi)}</has_info>")
        for dhi in ph.get("dont_has_info", []):
            lines.append(f"                <dont_has_info>{_xml_escape(dhi)}</dont_has_info>")
        for gi in ph.get("give_info", []):
            lines.append(f"                <give_info>{_xml_escape(gi)}</give_info>")
        for di in ph.get("disable_info", []):
            lines.append(f"                <disable_info>{_xml_escape(di)}</disable_info>")
        for act in ph.get("action", []):
            lines.append(f"                <action>{_xml_escape(act)}</action>")
        if ph.get("script_text"):
            lines.append(f"                <script_text>{_xml_escape(ph['script_text'])}</script_text>")
        for nx in ph.get("next", []):
            lines.append(f"                <next>{_xml_escape(nx)}</next>")
        lines.append("            </phrase>")
    lines.append("        </phrase_list>")
    lines.append("    </dialog>")
    return "\n".join(lines)


def _render_fragment_dialogs_xml(
    mod_slug: str,
    npc_character_id: str,
    level_name: str,
    normalized_dialogs: List[Dict[str, Any]],
) -> str:
    """
    Build the Fragment-XML `gamedata/configs/gameplay/dialogs_<mod_slug>.xml`.
    Contains ONLY `<dialog>...</dialog>` blocks (no `<?xml ...?>` declaration and no `<game_dialogs>` root)
    so that `#include "gameplay\\dialogs_<mod_slug>.xml"` inside `<game_dialogs>` in `dialogs_<level_short>.xml`
    produces 100% valid XML.
    """
    safe_level = re.sub(r"[-\r\n]+", "_", str(level_name))
    safe_npc = re.sub(r"[-\r\n]+", "_", str(npc_character_id))
    header_comment = (
        f"<!-- Anomaly 1.5.3 Studio Dialog Fragment: dialogs_{mod_slug}.xml "
        f"(level={safe_level}, npc={safe_npc}) -->"
    )
    blocks = [_render_dialog_block_xml(d) for d in normalized_dialogs]
    return header_comment + "\n" + "\n".join(blocks) + "\n"


def _patch_level_dialogs_xml(
    base_xml_content: str,
    mod_slug: str,
    level_short: str,
) -> Tuple[str, str]:
    """
    Inject `#include "gameplay\\dialogs_<mod_slug>.xml"` immediately before `</game_dialogs>`
    in `dialogs_<level_short>.xml` (idempotent).
    Returns `(patched_xml_content, include_directive)`.
    """
    include_directive = f'#include "gameplay\\dialogs_{mod_slug}.xml"'

    content = base_xml_content or ""
    if not content.strip() or "</game_dialogs>" not in content:
        content = (
            '<?xml version="1.0" encoding="windows-1251" ?>\n'
            f"<!-- Base level dialog registry: dialogs_{level_short}.xml -->\n"
            "<game_dialogs>\n"
            "</game_dialogs>\n"
        )

    # Check if already included (tolerating forward or backward slash)
    include_rx = re.compile(
        r'#include\s+"gameplay[\\/]dialogs_' + re.escape(mod_slug) + r'\.xml"',
        re.IGNORECASE,
    )
    if include_rx.search(content):
        return content, include_directive

    closing_idx = content.rfind("</game_dialogs>")
    before = content[:closing_idx].rstrip()
    after = content[closing_idx:]
    patched = f"{before}\n    {include_directive}\n{after}"
    if not patched.endswith("\n"):
        patched += "\n"
    return patched, include_directive


def _render_string_table_xml(strings_map: Dict[str, str]) -> str:
    """Render a valid Anomaly 1.5.3 string table XML (`windows-1251` header + `<string_table>`)."""
    lines: List[str] = [
        '<?xml version="1.0" encoding="windows-1251" ?>',
        "<string_table>",
    ]
    for sid in sorted(strings_map):
        safe_id = _valid_string_id(sid)
        safe_txt = _nonempty_text(strings_map[sid], safe_id)
        lines.append(f'    <string id="{_xml_attr_escape(safe_id)}">')
        lines.append(f"        <text>{_xml_escape(safe_txt)}</text>")
        lines.append("    </string>")
    lines.append("</string_table>")
    return "\n".join(lines) + "\n"


def _render_dxml_npc_linker_script(
    mod_slug: str,
    level_short: str,
    npc_character_id: str,
    dialog_ids: List[str],
) -> str:
    """
    Generate an Anomaly 1.5.3 DXML (`on_xml_read`) script (`gamedata/scripts/modxml_dialogs_<mod_slug>.script`)
    that safely links all custom `<actor_dialog>` IDs to `npc_character_id` without overwriting full
    `character_desc_*.xml` files.
    """
    lua_dialogs = ", ".join(f'"{escape_lua_string(d)}"' for d in dialog_ids)
    comment_npc = re.sub(r"[\r\n]+", " ", str(npc_character_id))
    return f"""-- =============================================================================
-- Anomaly 1.5.3 Studio — DXML Character & Dialog Linker ({mod_slug})
-- Links dialogs [{lua_dialogs}] to NPC '{comment_npc}' on level '{level_short}'
-- =============================================================================

local TARGET_NPC_ID = "{escape_lua_string(npc_character_id)}"
local DIALOG_IDS = {{ {lua_dialogs} }}

function on_xml_read()
    RegisterScriptCallback("on_xml_read", function(xml_file_name, xml_obj)
        if not xml_file_name or not xml_obj then return end
        if string.find(xml_file_name, "character_desc_") then
            local res = xml_obj:query("specific_character[id=" .. TARGET_NPC_ID .. "]")
            if res and #res > 0 then
                local char_node = res[1]
                for _, dlg_id in ipairs(DIALOG_IDS) do
                    xml_obj:insertFromXMLString("<actor_dialog>" .. dlg_id .. "</actor_dialog>", char_node, #char_node.el)
                end
            end
        end
    end)
end
"""