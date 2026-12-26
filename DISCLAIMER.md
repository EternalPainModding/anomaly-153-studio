# Early Alpha & Technical Preview Disclaimer (`v0.2.0-alpha`)

> **IMPORTANT NOTICE — EARLY ALPHA / TECH DEMO**
>
> **S.T.A.L.K.E.R. Anomaly 1.5.3 Studio (`v0.2.0-alpha`)** is an **early-stage Alpha build and technical preview (Tech Demo)**.
> It is an open experimental preview of a standalone 3D Level Inspector, 3D Object Placement prototype, Visual Quest & Dialog Builder, and Direct `.db0` VFS Toolkit for **S.T.A.L.K.E.R. Anomaly 1.5.3 (64-bit Monolith Engine)**.

> **Release status (honest):** `v0.2.0-alpha` is a **draft / pre-release**. No `v0.2.0-alpha` git tag or GitHub Release exists yet; the current published release is `v0.1.1-alpha`. This document describes the code that a future v0.2.0-alpha release would ship. Nothing here should be read as a claim that a v0.2.0-alpha archive has been published.

---

## 1. Current scope & limitations

- **Experimental preview:** Workflows in `v0.2.0-alpha` are still evolving. They exercise direct `.db0` Virtual File System (VFS) reading, WebGL/Three.js rendering of Anomaly levels (`level`, `level.geom`, `level.cform`, `level.ai`, `level.spawn`), and visual Quest/Dialog authoring.
- **Work in progress:** Features, UI panels, and project files may change or break between Alpha builds without backwards-compatibility guarantees.
- **Studio UI language:** English (`EN`) only. Vanilla game data may still contain Russian or other-language text inside configs and dialogs; that is normal for S.T.A.L.K.E.R. Anomaly 1.5.3 and is not the Studio interface.
- **Backup reminder:** Although Anomaly Studio reads your base Anomaly 1.5.3 `.db0` archives in strictly **read-only** mode, always back up your `gamedata/` folder, savegames, and Mod Organizer 2 (MO2) profiles before testing exported `.db0` or `.zip` mods in-game.

## 2. Requirements & warranty

- **Local game installation:** Point Anomaly Studio at your local **S.T.A.L.K.E.R. Anomaly 1.5.3** installation so it can stream the `.db0` archives directly.
- **No warranty:** This software is provided *"AS IS"*, without warranty of any kind, express or implied. Use at your own risk.

## 3. 100% transparency — how this software is built

**Product direction** (scope, vanilla Anomaly 1.5.3-only policy, UX priorities, and domain decisions about quests, spawns, and exports) is human-led.

**Engineering** follows a structured AI-assisted workflow with a strict separation of roles:

- Implementation agents write and refactor code under explicit constraints (English-only Studio surface, no scope creep, honest failure modes).
- Independent read-only **Lead Engineer** audits review diffs and behaviour claims before sign-off.
- **Automated verification:** 1,600+ unit and integration tests run on Linux and Windows CI (Python 3.10–3.12), plus release-gate checks, Node logic tests, and headless UI matrices where applicable.
- **Live verification** against **vanilla S.T.A.L.K.E.R. Anomaly 1.5.3** on a maintainer installation (including isolated MO2 staging and a standalone engine smoke harness) complements CI; it does not replace your own backups and playtesting.

We do not claim the Studio is finished or bug-free. Automated tests and audits reduce risk; they do not guarantee in-game behaviour on every mod list or every PC.

## 4. Platform & testing status

| Platform | Status |
|----------|--------|
| **Tested on** | **Nobara Linux 44** (Fedora-based, KDE Plasma 6) with **vanilla S.T.A.L.K.E.R. Anomaly 1.5.3** via **Proton 10-28** (local playtest, engine smoke harness, and maintainer workflows). |
| **Windows build** | **Experimental** — release archives are built and unit-tested automatically in GitHub Actions (Windows Python 3.10–3.12 and the Windows release archive builder). They have **not** yet been verified end-to-end on a physical Windows desktop by the maintainer team. |

If you run Anomaly Studio on Windows, please report what works and what breaks so we can close that gap honestly.

## 5. Community feedback

We welcome **honest** bug reports, UX critique, and real-world Windows testing notes via [GitHub Issues](https://github.com/EternalPainModding/anomaly-153-studio/issues). Include your OS, how you launched the Studio, and steps to reproduce. Screenshots and log excerpts help. We prefer accurate reports over hype.

## 6. Credits

- **Author & lead developer:** `EternalPain`