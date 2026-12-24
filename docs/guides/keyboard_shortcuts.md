# Keyboard Shortcuts & Quick Reference — Anomaly Studio (English)

This quick reference lists the keyboard shortcuts that work in Anomaly Studio
(v0.2 core). It describes existing behavior only — nothing here is a planned or
promised feature. All shortcuts are English-labeled; there are no localized
(RU/DE) variants.

## 1. Global shortcuts (all tabs)

| Shortcut | Action |
|----------|--------|
| `Ctrl + Z` | Undo the last project change (placement, quest edit, LTX change, ...). |
| `Ctrl + Y` | Redo the last undone change. |
| `Esc` | Clear the current selection and dismiss open popovers/dialogs. |
| `Ctrl + S` | Save the currently open project / LTX file / quest graph (tab-dependent). |

## 2. Tab 2 — 3D World & Eden Placement

| Shortcut | Action |
|----------|--------|
| `G` | Toggle ground snap (snap placed/moved objects to terrain height). |
| `N` | Toggle normal alignment for the gizmo / placement. |
| `F` | Focus the camera on the currently selected object. |
| `W` | Switch the transform gizmo to Move (translate) mode. |
| `E` | Switch the transform gizmo to Rotate mode. |
| `R` | Switch the transform gizmo to Scale mode. |
| `S` | Switch the transform gizmo to Place (spawn) mode. |

Selection and placement behavior:
- Click an object in the viewport to select it; the left outliner and right Inspector update together.
- Double-click or press `F` on a placed object to focus the camera on it.
- Drag the gizmo axis handles to move/rotate/scale the selected object; release to commit and push an undo step.
- Undo (`Ctrl + Z`) restores the object's pre-drag transform; Redo (`Ctrl + Y`) re-applies it.

## 3. Tab 1 — Story, Dialog & Quest Builder

| Shortcut | Action |
|----------|--------|
| `Ctrl + Z` / `Ctrl + Y` | Undo / redo graph edits (node add, edge connect, field change). |
| `Esc` | Deselect the current quest/dialog node and close the node inspector. |

## 4. Tab 3 — 3D Asset `.OGF` / `.DDS` Viewer

| Shortcut | Action |
|----------|--------|
| `Esc` | Clear the currently inspected asset and return to the empty state. |

## 5. Tab 4 — Pre-Flight & `.db0` / MO2 `.zip` Export

| Shortcut | Action |
|----------|--------|
| `Esc` | Cancel an in-progress pre-flight or export and close any progress dialog. |

## 6. Tab 5 — Handbook, Shortcuts & Diagnostics Console

| Shortcut | Action |
|----------|--------|
| `Esc` | Close the diagnostics console output or dismiss a 503/unavailable panel notice. |

## 7. Notes

- Shortcuts are active only when the Studio window has focus and a modal dialog is not open.
- `Ctrl + Z` / `Ctrl + Y` operate on the shared undo/redo stack owned by `autosave_service`; switching projects resets the stack for the new project.
- If a shortcut does not appear to do anything, the corresponding panel or tool may be in an honest disabled/503 state (for example an unbacked lab panel with no local game data mounted) — this is intentional and not a bug.
