# S.T.A.L.K.E.R. Anomaly 1.5.3 Studio (`v0.1.1-alpha` — Tech Demo)

![Anomaly Studio Banner](./frontend/assets/anomaly_studio_banner_yellow_black.png)

**Official Discord:** [Join the Anomaly Studio Discord](https://discord.gg/dCGf3zP8fR) · **Latest Download:** [GitHub Releases (`v0.1.1-alpha`)](https://github.com/EternalPainModding/anomaly-153-studio/releases/tag/v0.1.1-alpha) · **Author:** `EternalPain`

> **Early Alpha / Tech Demo Notice (`v0.1.1-alpha`)**  
> This release is an **early Alpha build and technical preview**, not a finished SDK. Expect rough edges and unfinished features. Always back up your `gamedata/` folder, savegames, and Mod Organizer 2 profiles before testing exported mods in-game.

---

## What is Anomaly Studio?

**Anomaly Studio** is a standalone, open-source modding tool built specifically for **S.T.A.L.K.E.R. Anomaly 1.5.3** (**64-bit Monolith Engine**).

Normally, modding Anomaly requires unpacking tens of gigabytes of `.db0` archives first. Anomaly Studio reads the `.db0` files directly from your Anomaly 1.5.3 folder in read-only mode and exports your work as a clean `.db0` archive or a ready-to-install **Mod Organizer 2 (`.zip`)** mod package.

---

## Quick Start

### 1. Download & Unpack
Go to [**Releases (`v0.1.1-alpha`)**](https://github.com/EternalPainModding/anomaly-153-studio/releases/tag/v0.1.1-alpha) and download the archive for your system:
- **Windows (`x86_64`):** Download `Anomaly_Studio_v0.1.1-alpha_Windows_x86_64.zip`, extract it anywhere, and launch **`AnomalyStudio.exe`**.
- **Linux (`x86_64`):** Download `Anomaly_Studio_v0.1.1-alpha_Linux_x86_64.tar.gz`, extract it, and launch **`./AnomalyStudio`**.

### 2. Set Your Anomaly 1.5.3 Folder (First Launch)
1. Click **Paths & Settings** in the top bar.
2. Select your **S.T.A.L.K.E.R. Anomaly 1.5.3** root folder (the folder that contains `db/` and `bin/`).
3. *(Optional)* Select your **Mod Organizer 2 (MO2)** folder if you want to load active mods or export directly into your MO2 `mods/` folder.
4. Click **Save & Mount VFS**. Anomaly Studio will immediately index all 68 `.db0` archives in the background.

### 3. First Steps in the Editor
The editor is one screen:
- **Level** in the toolbar loads an Anomaly 1.5.3 map into the 3D viewport.
- **Scene Outliner** lists spawns, placed objects, and quest markers. Click a row to select it.
- **Assets** places NPCs, mutants, props, anomalies, and quest triggers with a click in the viewport.
- **Inspector** edits position, rotation, name, section, and visual, and shows quest fields for a quest marker.
- **Quests** opens the drawer. Use **Pick in 3D** to set the trigger, then **Export Mod** to write a vanilla Anomaly 1.5.3 zip.

<details>
<summary><b>Running from Source (Optional — Python 3.10+)</b></summary>

If you prefer running directly from the repository instead of the standalone release archive:
```bash
# Launch native desktop window (Linux GTK/WebKit2):
python3 backend/native_desktop_app.py

# Or launch local web mode on http://127.0.0.1:8780 (Windows / Linux):
python3 backend/server.py
```
</details>

---

## Current Features in `v0.2.0` (dev)

- **Direct `.db0` Virtual File System (VFS):** Streams level geometry, collision, `.ogf` meshes, and `.dds` textures from Anomaly 1.5.3 archives without unpacking them.
- **Single 3D workspace:** Level selector, translate / rotate / scale gizmo, undo / redo, scene outliner, asset browser, and inspector.
- **Quests:** Create quests with a 3D trigger, giver, objective, reward, and dialog text, then include them in the mod export.
- **Vanilla export:** One click writes a Mod Organizer 2 zip with task LTX, an English string table, and the placed-spawn script for S.T.A.L.K.E.R. Anomaly 1.5.3.
- **Interface language:** English.

---

## Credits & Community

- **Author & Lead Developer:** `EternalPain`
- **Discord Community & Bug Reports:** [Join the Anomaly Studio Discord](https://discord.gg/dCGf3zP8fR)
