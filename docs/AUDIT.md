# Anomaly Studio — Gesamt-Audit (Phase 1.5, 20.12.2026)

> Grundsatz des Projekts (Nils): „Scheiße auf Scheiße stapeln funktioniert
> nicht.“ Deshalb wurde vor jeder neuen Funktion alles gründlich geprüft
> und gefixt, was ohne Nils' Installation seriös fixbar ist. Dieses
> Dokument ist das vollständige Ergebnis: geprüfte Bereiche, alle Funde
> nach Schweregrad mit Datei:Zeile, Status gefixt/offen, Fix-Commits,
> Testergebnisse, offene Prüfliste für Nils' Installation und Restrisiken.
> Nichts steht nur im Chat.

**Stand:** Branch `refactor/phase1-5-audit` (Basis `refactor/phase1-stability`,
davor Phase 0 Sicherheit + Phase 1 Stabilität). Kein Push. Tab-Layout
unverändert, keine neuen Features, keine Spieldaten im Repo.
Fortsetzung: Phase 1.6 und die Nacht-Pakete A–S stehen weiter unten
in diesem Dokument (Branch `refactor/phase1-6-hardening`); die
historischen Abschnitte bleiben unverändert.

**Methode:** Fünf parallele Prüfungsteams (Backend-Korrektheit, Frontend/
API-Abgleich, Sicherheit + Parser-Härtung, statische Analyse/Testabdeckung,
3D-Editor-Usability), danach vier Fix-Teams mit disjunkten Dateibereichen,
zentrale Integration mit Regressionstests. „Verifiziert“ = im Code belegt
und/oder per Snippet/Test reproduziert; „Verdacht“ = plausibel, aber von
Laufzeit/Hardware abhängig. Zeilennummern beziehen sich auf den Stand
**vor** den Fixes (Audit-Beginn), sofern nicht anders angegeben.

## Ergebnis in Zahlen

| | |
|---|---|
| Tests vorher | 109 grün |
| Tests nachher | **226 grün** (117 neue Regressionstests), 0,75 s |
| Ruff (Projekt-Config) | vorher 5 Fehler (CI komplett rot) → **alle Checks bestanden** |
| compileall / node --check (inkl. Inline-Skript) | OK |
| Server-Smoke-Test 127.0.0.1 | Index 200, API ohne Token 401, mit Cookie 200, fremder Origin 403, QA 404, CSP/X-Frame-Options gesetzt; Server danach beendet |

### Fix-Commits (lokal, kein Push)

| Commit | Inhalt |
|---|---|
| `a4723cc` | Backend: Datenverlust Import/Switch/Quest/Placement gestoppt |
| `58d914c` | Sicherheit/Parser: Caps, CLI-Zip-Slip, Native-Scheme, toter Geom-Pfad |
| `a439647` | Frontend: Level-/LTX-Races, Doppel-Undo, Fake-Erfolge, ehrliche 503-UI, 3D-Bugs |
| `25e99bb` | Server/CI: atomare Writes, CSP, QA-Gate in-process, CI repariert |
| (dieser) | Audit-Dokumentation |

## Geprüfte Bereiche

1. **Backend-Korrektheit** — alle 26 Module in `backend/` + `cli/`
   (~14.200 Zeilen): Datenverlust, stille Fehler, falsche Erfolge,
   Races/Locks, Caches, Import-Seiteneffekte, GET-Schreiber, Root-Pfade,
   doppelte IDs, Payload-Mismatches.
2. **Frontend** — alle eigenen JS-Dateien + Inline-Skript in
   `frontend/index.html` (~2.630 Zeilen), CSS, Vendor-Hashes; 74
   Frontend-Routen-Templates gegen Backend-Routen abgeglichen (keine
   fehlende Route; Probleme waren 503/QA-404/Payload/Response/ok-Prüfung).
3. **Sicherheit + Parser** — Auth/Token/Cookie/Host/Origin/CORS, Pfade,
   Injection (Lua/XML/LTX/PowerShell), ZIP/DB0-Import, VFS, XSS, Secrets
   (keine gefunden), native Binaries; Parser DB0/LZO/LZHUF/OGF/CFORM/
   level.geom/level.ai/level.details/DDS/LTX/XML gegen kaputte Eingaben.
4. **Statische Analyse** — Ruff 0.17.8 (Projekt-Config + breiter Satz
   E,F,W,B,SIM,UP: 690 Befunde, davon 5 echte Bugs, Rest Stil/Hygiene),
   Grep-Checks, Testabdeckung (Line-Coverage pro Modul), CI, .gitignore,
   LICENSE/Doku/pyproject.
5. **3D-Editor-Usability** — gegen Eden-Capabilities (nicht Layout):
   Kamera, Auswahl, Gizmo, Snap, Texturmodi, Performance, Layer, Suche,
   Attribute, Undo/Redo, Shortcuts, Lade-Feedback, Platzieren; plus
   Quest-Items und nicht-destruktive Level-Änderungen (siehe eigener
   Abschnitt unten).

Offene Phase-1-Bugs B06/B17/B09/B19/B08/B20/B22/B23/B24/B25: alle
bestätigt und in diesem Audit adressiert (siehe Funde; Reste stehen bei
„Offen“).

---

## Funde: Kritisch

### K1. Mod-Import überschrieb bestehendes Projekt, Teilimport ohne Rollback — GEFIXT
`backend/settings_service.py:453-523` (vorher). `create_project()`-Ergebnis
wurde ignoriert; bei existierendem Projekt (409) wurde trotzdem
hineinimportiert und ohne Backup überschrieben. Formatfehler nach
Projektanlage + Aktiv-Wechsel. **Fix:** Format vor Anlage validieren,
`switch_to=False`, Ergebnis prüfen/abbrechen, Staging-Verzeichnis +
Commit mit Backup/Rollback, ZIP gestreamt mit Budget auf echte Bytes.
Tests: `ImportSafetyTests` (7).

### K2. Levelwechsel-Race konnte Spawns des falschen Levels speichern — GEFIXT
`frontend/index.html:1406,1806,2391` (vorher). Kein Load-Token: langsamer
Load A überschrieb nach B Szene/`currentSpawns`, Save schrieb A-Spawns als
Level B. **Fix:** monotoner `levelLoadToken`, Checks nach jedem Await,
Response-Validierung, Save-Sperre bis Ladeabschluss, Autosave an
Level+Snapshot gebunden, OGF-Batch an Token gebunden.

### K3. LTX-Ladefehler konnte anschließend die Datei leeren — GEFIXT
`frontend/index.html:3173-3195` (vorher). Ladefehler → leerer Editor auf
echter Datei → Save überschrieb mit leerem Inhalt. **Fix:** Pfad/Editor
erst nach erfolgreicher Response, Request-Token, Save-Fehler sichtbar.

## Funde: Hoch (alle GEFIXT, sofern nicht anders vermerkt)

### Backend / State
- **Projektwechsel zerstörte korruptes Autosave** (`project_service.py:497`,
  `v010_core_service.py:165`): korruptes `state_latest.json` wurde still
  durch leeren Default ersetzt. Fix: Quarantäne-Kopie
  `state_latest.json.corrupt-<ts>`, Warnung, Abbruch wenn Backup scheitert.
- **Kein Projekt-Lock / Undo-Rebinding / Autosave-Projekt-Mismatch**
  (`project_service.py:481`, `v010_core_service.py:224-527`): Races
  Switch/Placement/Undo. Fix (Teil): Undo in-place statt Rebinding,
  Autosave-`project` gegen aktives Projekt geprüft, Validierung vor
  Mutation. **Offen:** übergreifendes Projekt-Lock/Generations-Token als
  bewusster Eingriff ins Locking-Modell (Phase 2, siehe Offen).
- **Quest-Zip-Export überschrieb guten Export bei Fehler**
  (`quest_logic_service.py:758`): Early-Return im `atomic_output_path`.
  Fix: Validierung vor Öffnen, Fehler werfen, Warnungen ehrlich.
- **Quest-Save löschte `compiled_ltx`, Strings nicht leerbar, Cache stale**
  (`quest_logic_service.py:549-654`). Fix: Merge statt Replace, leere
  Strings löschen, Cache nach Disk-Write, `TASKS_CACHE`-Invalidierung.
- **Placement-Teilmutation + Undo-Verschmutzung + ID-Kollisionen**
  (`v010_core_service.py:298-527`): `x` mutiert bevor `y` validiert,
  IDs `obj_<ms>_<len+1>`. Fix: erst validieren, UUID-IDs, Autosave ohne
  Änderung verbraucht kein Undo.
- **Spawn-Katalog: leer = „100 % verifiziert“, für immer gecacht**
  (`spawn_catalog_service.py:1040`). Fix: leer → `ok:false`, kein Cache,
  Source-Signatur, `invalidate/rebuild/force_rebuild`.
- **Lua-Generierung: falsche `entity_count`, Löcher, doppelte IDs**
  (`project_service.py:243-377`). Fix: nur Valide kompakt indiziert,
  doppelte IDs unique + Warnung, Snapshot-Namen mit ms+UUID.
- **Export ohne Validierungs-Gate, Deploy-Fake-ok**
  (`v010_core_service.py:740-880`). Fix: Graph-Validierung vor Export,
  Fehler blockieren (außer `force=true`), Deploy ohne gültigen Pfad →
  `ok:false` vor dem Export. **Offen:** Export enthält weiterhin keine
  Spawn-Overrides/geklonten Quest-Items (siehe 3D-Abschnitt P0).
- **`save_spawns` nicht atomar; korrupter Cache → Spawns auferstehen**
  (`server.py:647,1163`). Fix: atomar + Lock + Backup, korrupter Cache =
  ehrlicher 500 statt Base-Fallback, Patrol-Cache-Priorität korrigiert.
  Ebenso `save_ltx`/`save_particle`/OGF-Import atomar mit Backup;
  korrupter Particle-Store wird nicht überschrieben.

### Sicherheit / Parser
- **DB0-CLI-Extract Zip-Slip** (`cli/anomaly_db_tool.py:27`,
  `db0_vfs.py:284`): einziger Extract-Pfad ohne Containment. Fix:
  `safe_join`, Überspringen+Loggen, Budgets (200k Einträge/4 GiB).
- **OGF-Parser-DoS** (`ogf_geometry.py:22,55`): `vcnt=0xFFFFFFFF` →
  OOM/Hang. Fix: vcnt gegen Chunk-Länge + Cap 2 Mio., Dateigrößen-Cap
  256 MiB, Indizes geprüft, ehrliche Fehler.
- **level.ai nativer OOB-Read** (`ai_graph.py:131`,
  `smart_terrain_waypoint_service.py:195`, `fast_cform.c:377`): Fix
  Python-seitig (Count gegen Pufferlänge, cell_size/AABB/row_length
  validiert). C-seitig bleibt die fehlende Längenübergabe als Restrisiko.
- **level.geom `uv_off`-OOB + Amplifikation + toter Pfad**
  (`level_geometry.py:87-228`, `_GeomDrawSpec` undefiniert →
  Level-Geometrie lieferte immer `None`). Fix: Klasse auf Modulebene +
  Import, `uv_off+8<=stride`, Caps total_v/total_i/Draws, Logging statt
  print, mtype-7/11-Baumcode erreichbar.
- **LZO-Match-OOM** (`db0_vfs.py:152`): Länge erst nach Kopieren geprüft.
  Fix: vor Kopieren ablehnen; Truncation ehrlicher Fehler; Mount-Budgets;
  Null-Byte-Dateien ehrlich.
- **Native-App-Scheme ungehärtet** (`native_desktop_app.py:64-161`):
  CORS-enabled, kein Host-Check, keine Navigations-Policy, DevTools an,
  Worker-Fehler → hängender Request. Fix: CORS raus, Host `studio`,
  decide-policy, DevTools nur per Env, `finish_error`. QA-Gate gilt jetzt
  auch in-process (`server.py`).
- **Stored XSS Eden-Inspector** (`studio_pro_tabs.js:3231`): numerische
  Felder unescapt in innerHTML. Fix: `Number()`-Koersion.

### Frontend / 3D
- **Placed Objects/Eden levelübergreifend inkonsistent**
  (`studio_v010_alpha.js:1244`, `studio_pro_tabs.js:3134`): Fix über
  Level-Token/Filter (Details im Frontend-Commit).
- **Settings-Ladefehler → Pfade mit Leerstrings überschrieben**
  (`studio_v010_alpha.js:708,872`): Fix Fehlerzustand + Save-Sperre.
- **Projekt-Fake-Erfolge** (`studio_v010_alpha.js:999,1107`): Fix ok/Status
  prüfen, Backend-Meldung zeigen.
- **Drei POSTs 415 + Doppel-Undo** (`studio_v010_alpha.js:463,1244`,
  `index.html:1222`): Fix JSON-Header, ein zentraler Shortcut-Handler mit
  Tab-/Fokus-Scope, Q/E-Konflikt gelöst, S = Scale.
- **Quest-Presets-Race → TypeError; 3D-Pick Fake-Erfolg**
  (`studio_pro_tabs.js:1419,2298`): Fix Promise-Cache, Erfolg nur bei ok.
- **B22: aktive Buttons für 503-Features mit Fake-Zahlen**
  (`studio_pro_tabs.js:3434ff`, `studio_segment_nav.js:639ff`): Fix
  deaktiviert/gekennzeichnet, keine erfundenen Zahlen, Fehler ehrlich.
- **Payload-Mismatches** Typecheck/Item-Cloner/Console-Log
  (`studio_segment_nav.js:452,488`, `studio_pro_tabs.js:620`): Fix.
- **Play-Mode falsche Kollision + ignorierter Launch-Fehler**
  (`studio_play_mode.js:166,1409`): Fix getrennte Arrays, `launch_error`
  sichtbar.
- **3D-Bugs**: Toolbar-Presets platzierten Default statt Auswahl (jetzt
  gemappt inkl. Clone Selected), Marquee war nur Overlay (jetzt echte
  Mehrfachauswahl-Markierung; Gruppen-Move/Delete bewusst nicht),
  Wireframe nur CFORM + Verlust bei Atlas-Load (jetzt erhalten),
  Textur-Toggle-Fake (jetzt ehrliches Label), `resetCamera` auf
  Level-Zentrum, Spawn-Liste synchron, Rotation in Grad, Snap-Defaults
  einig, Export-Deploy-Default `exports` statt `both`.

### Statik / CI
- **Python-Versionsversprechen falsch** (`smart_terrain…:637,883`):
  3.12-Syntax bei „3.10+“, CI 3.11 rot, Windows-Release mit Python 3.11
  hätte Smart-Terrain dauerhaft 503. Fix: f-Strings 3.10-kompatibel,
  CI-Matrix 3.10/3.11/3.12.
- **CI komplett rot**: Ruff ungepinnt, Pillow fehlte (14 Tests still
  übersprungen), Inline-JS ungeprüft. Fix: `ruff==0.17.8`, Pillow-Step,
  Inline-Skript-Check, Timeout/Concurrency.
- **Server-Robustheit**: daemon_threads + Timeout, Broken-Pipe-sicheres
  `send_json`, Token-Vergleich auf Bytes (Nicht-ASCII → 401 statt 500),
  CSP + `frame-ancestors 'none'`, Service-Status auf mehr POST-Routen,
  Settings-Warnungen durchgereicht.

## Funde: Mittel (gefixt)

- **DDS-Decompression-Bomb / Atlas-Traversal** (`texture_pipeline.py:140`,
  `level_geometry.py:300`): Dimensionen/Produkt/Pitch vor Pillow-`load()`
  begrenzt (max. 4096² Pixel), `MAX_IMAGE_PIXELS`, Atlas-Fallback
  contained, Temp-Dateien per `mkstemp`, Terrain-Cache nicht mehr in
  vorhersagbarem `/tmp`.
- **CFORM-RAM-Vervielfachung** (`cform_service.py:98`): Datei-/Vertex-/
  Face-Caps, `rc<=facecount` validiert. C-NULL/NaN offen (siehe unten).
- **level.details Div0/Exceptions** (`level_details_grass_service.py:44`):
  Längen-/Grid-/Slot-Caps, ehrliche Fehler, kein `[1e9,-1e9]` mehr.
- **ZIP-Import RAM vor Budget** (`settings_service.py:466`): gestreamt
  (siehe K1). Windows-ADS/reservierte Namen bleiben Restrisiko.
- **DB0-VFS-Quotas/Truncation** (`db0_vfs.py:40,321`): Eintrags-/Mount-
  Budgets, Truncation-Fehler. CRC-Prüfung und Cache-Signatur (ns-mtime/
  TOC-Hash) offen.
- **`.gitignore`-Lücken**: `addons_input/` (Nutzer-Mods/Spieldateien!),
  `.ruff_cache/`, `.venv/`, `dist/`, `build/`, `*.egg-info/`, `.env`,
  `*.log`, `.DS_Store`, `Thumbs.db`, `node_modules/` ergänzt.
- **Doku-Konsistenz**: DISCLAIMER-Version, CREDITS (lupa/PyGObject),
  pyproject-Kommentare (Pillow-Ort, `packages=[]` erklärt).
- **Autosave-Badge ehrlich** („Meta-Autosave (Level/Campaign)“),
  Camera-Bookmarks defensiv, OGF-Fehler nicht dauerhaft gecacht.

## Funde: Mittel/Niedrig (offen, priorisiert für Phase 2)

Diese Punkte sind bewusst **nicht** geraten gefixt, weil sie ein Konzept,
eine Migration oder Nils' Umgebung brauchen:

1. **Cache-/Mount-Invalidierung als Konzept (B17-Kern)**
   (`db0_vfs.py:718-850`, `studio_context.py:59-129`): VFS-Mount-Marker
   und Materialisierungen überleben Pfadwechsel; `OGF_FILES`/`LTX_FILES`/
   Summaries werden nie aktualisiert; Nutzer-Edits im Mount schatten
   Vanilla dauerhaft. Gebraucht: Mount-Versionierung pro Installation +
   zentrale `invalidate_caches()` bei Settings-Save/Hot-Reload.
   Spawn-Katalog ist als Einzelpunkt bereits gefixt (Signatur).
2. **Globale Stores statt Projekt-Scope**
   (`quest_logic_service.py:586,672,985`, `server.py:955`,
   `quest_item_cloner_service.py:37`): Quest-Overrides, Loadscreen,
   Zone-Kampagnen, Partikel, Custom-Items liegen global in `index/` und
   landen in jedem Projekt-Export. Gebraucht: Migration nach
   `projects/<id>/` oder Projekt-ID-Filter beim Export.
3. **Projekt-Lock/Generations-Token** (Rest von B06/B19): Switch ist
   mehrstufig ohne übergreifendes Lock; Snapshots ohne Projektbindung.
   Gebraucht: ein State-Lock oder Token-Prüfung in jedem mutierenden
   Request.
4. **Export-Vollständigkeit**: Spawn-Overrides (Cache-JSON) und geklonte
   Quest-Items (DLTX/Strings/Mesh) fehlen im .db0; Quest verweist dann
   auf nicht existierende Section. Plus Diff-Vorschau (fehlt komplett).
5. **LTX/XML-Parser-Caps** (`spawn_catalog_service.py:286`,
   `xray_typechecker_service.py:341`, `quest_logic_service.py:121`):
   Glob-Include-Scan außerhalb, Rekursion ohne Tiefenlimit,
   Regex-Backtracking, keine Datei-Caps. Schrittweise härten.
6. **Authentifizierte API als Schreib-/Start-Primitiv**
   (`smart_terrain…:914`, `quest_item_cloner…:422`, `play_in_engine.py:54`):
   Zielverzeichnisse aus Payload ohne Allowlist. Designentscheidung:
   Roots validieren/Systemverzeichnisse sperren. Token-Modell: jeder
   lokale Prozess bekommt per `GET /` den Token (schützt gegen Websites,
   nicht gegen lokale Prozesse) — Token-Ausgabe per 0600-Datei wäre die
   Härtung, ändert aber den Start-Flow.
7. **Import-Seiteneffekte (B09)** (`studio_context.py:33,59`,
   `v010_core_service.py:883`, doppelte native Lib): Lazy-Init ist ein
   größerer Umbau; mindestens Index-Laden fehlertolerant machen.
8. **Root-Pfad-Split-Brain (B23)** (`db0_vfs.py:34`,
   `quest_item_cloner…:31`, `smart_terrain…:41`, `spawn_catalog…:37`,
   `story_campaign…:28`, `xray…:44`, `dialog…:49`, `cli/`): 7 Module
   ignorieren `ANOMALY_STUDIO_ROOT`/Frozen. Gebraucht: eine
   `get_studio_root()`-Quelle. Phantom-Pfade (`tools/_unpacked` u. a.)
   aufräumen.
9. **Toter Code**: `dialog_dxml_linker_service.py` (1.066 Zeilen, nirgends
   importiert, 0 % Coverage), `load_level_terrain_dds` immer `None`,
   Mirror=Originalpfad, QA-Automatik im Produktions-Frontend.
   Entscheiden: verdrahten oder entfernen.
10. **Release-Builder** (`cli/build_releases.py:68`): packt kompletten
    `index/`-Baum inkl. untracked Nutzerdaten, löscht `~/Desktop/
    AnomalyStudio` rekursiv, nicht atomar, „deterministic“ stimmt nicht.
    Release-Gate (`cli/release_gate_check.py:87`) ohne Token → 401,
    mutiert Live-Daten. Vor erstem Release fixen.
11. **LICENSE war kein MIT** (Zusatzbedingungen Credits/AI-Disclosure/
    Free-of-Charge). Entschieden und gefixt am 20.12.2026: echtes
    Standard-MIT in `LICENSE`, Credits/AI-Transparenz/Projektabsicht
    in `NOTICE` und `CREDITS.md`.
12. **Native Binaries ohne Herkunft** (`fast_cform.dll/.so`,
    `libxr_unpack.so` ohne Quelle, kein Build-Rezept/Hash-Doku wie bei
    `frontend/vendor/`). Hash-Doku + Build-Skript nötig; Quelle für
    `xr_unpack` vom Autor.
13. **Testabdeckung**: Kern gut (path_security 97 %, project 78 %), aber
    `dialog_dxml` 0 %, `cli/` 0 %, `play_in_engine` 5 %, `ogf_geometry`
    7 %, nur 20/83 Routen in Tests erwähnt. Frontend-Tests sind
    String-Assertions. Empfehlung: Routen-Smoke-Test (jede Route mit
    ungültigen Parametern → kein 500/Fake-ok), Release-Builder-Test.
    Flaky: fester Port 18780 in `test_api_security.py`, DEVNULL-Diagnose,
    mtime-Sleep im Texture-Test.
14. **Breites Exception-Schlucken**: 81× `except Exception`, 14× `pass`.
    An Modulgrenzen `logger.exception` ergänzen (teilweise geschehen).
    Ruff-Config schrittweise um F401/F811/F841/F541/B erweitern (23
    kleine Befunde), UP/E501 bewusst nicht (416+193 Zeilen Churn).
15. **Kleinigkeiten**: `atomic_io` Backup-Suffix-Kollision
    (`file.json`/`file.txt` → gleiches `file.bak`), Symlink-/TOCTOU-Reste,
    Launcher `system()`/Port-Env/`fuser -k`, Lua-Simulation ohne
    Sandbox-Limits, GET-Seiteneffekte (Cache-Materialisierung ist ok,
    aber dokumentieren), Fehlerantworten mit Pfad-Leaks.

---

## 3D-Editor-Usability (eigener Abschnitt)

Bewertung gegen Eden-Capabilities, Tab-Ansicht bleibt. Kurzfazit: Der
Editor ist funktional weit (Orbit, Gizmo, Ghost-Platzierung, Snap, Layer,
Undo, Quest-Pick), aber drei systemische Schwächen trafen Nils' Ziel
(„richtig useable“, „ohne dass alles zersprengt wird“): nicht verdrahtete
UI-Versprechen, drei parallele Editier-Welten ohne gemeinsame Wahrheit
(Level-Spawns / platzierte Objekte / statische Visuals), Validierung ohne
Export-Gate. Die klaren Bugs sind gefixt (siehe Hoch/Frontend); die
Lücken unten sind die priorisierte Phase-2-Liste.

| Kriterium | Status nach Audit |
|---|---|
| Kamera Orbit/Pan/Zoom/Fly | vorhanden; kein WASD-Fly, Near-Plane 1 m clippt Nahinspektion, Fokus fixer Offset statt BBox, Reset jetzt Level-Zentrum |
| Auswahl/Hover | Klick ok; Marquee jetzt echte Mehrfach-Markierung, Gruppen-Transform fehlt; kein Hover-Highlight für Objekte/Gebäude |
| Transform-Gizmo | Move/Rotate/Scale + Achsen; Spawn-Scale wird nicht persistiert, Rotation jetzt Grad, kein Local/World-Toggle |
| Snap Ground/Grid/Winkel | echt; „Vertex/AI-Snap“ ist 0,7-m-Raster-Fake (Nearest-Node-API existiert bereits), Defaults jetzt einig |
| Texturmodi plain/Textur/Wireframe | kein Plain-Modus; Toggle ändert nur Gras+Tint (jetzt ehrlich beschriftet); Wireframe jetzt breiter + state-erhaltend |
| Performance | Binär-Geometrie gut; kein LOD/Chunking, bis ~256 Draw Calls Gebäude, Spawn-OGFs ohne Distanz-Culling, Caches unbegrenzt, Dispose-Lücken |
| Layer/Sichtbarkeit | Kategorie-Toggles; keine User-Layer/Gruppen/Solo/Per-Objekt-Hide |
| Suche/Filter | Substring; Cap 350 ohne Hinweis, keine Typ-Filter/Baumansicht |
| Attribut-Panel | Spawn/Objekt-Basics; GVID/LVID nach Move stale, Scale/Kategorie/Story-ID fehlen, statische Visuals nicht persistiert |
| Undo/Redo | Doppel-Undo gefixt; drei getrennte Historien, kein History-Panel, nicht persistiert |
| Tastenkürzel | dokumentiert; Konflikte gefixt, Scope jetzt Map-Tab/Fokus |
| Ladezeiten/Feedback | Race/Fehler jetzt ehrlich; Progress/Abbrechen fehlt |
| Platzieren | Ghost/Q/E/Shift/Esc; Presets jetzt verdrahtet; kein Drag aus Liste, kein Array/Copy-Paste |

### Quest-Items & nicht-destruktive Level-Änderungen (Nils' Akzeptanzkriterien)

| Kriterium | Ist-Stand |
|---|---|
| Quest-Items per Klick/Drag platzieren + Quest/Dialog-Verknüpfung | teilweise: Pick-Modus + Cloner vorhanden, aber Cloner-UI sind `window.prompt()`-Dialoge, geklontes Item taucht nirgends auf (Event ohne Listener), keine `quest_id` am Objekt, kein Badge/Linie in 3D |
| Nicht-destruktive Overrides statt Originale | teilweise: Spawn-Cache-Override ja; LTX/OGF schreiben in Cache-Mount (nicht Projekt, nicht Export); kein einheitliches Override-Konzept; statische Edits gar nicht persistiert |
| Validierung vor Export, blockierend | **jetzt**: Graph-Validierung als Gate (force-Override); Spawn-Check/Typechecker noch nicht ans Gate gekoppelt |
| Backup/Undo | Snapshots/Autosave/atomare Writes teilweise; Spawn-/LTX-Pfade jetzt atomar+Backup; Autosave ohne Rotation, Undo nur im Speicher |
| Diff-Vorschau | fehlt komplett |
| Isolierte Mod (.db0/MO2) | vorhanden, aber unvollständig (Spawn-Overrides + Quest-Items fehlen); Deploy-Default jetzt `exports` |
| Schutz vor kaputten Referenzen | teilweise: Identifier/Lua-Escaping ja; Referenz-Integrität als Gate nur Graph, Löschen referenzierter Objekte warnt nicht |
| Ohne Config-Handarbeit | Guided Builder gut; Cloner-Prompts, rohe Condlist-Felder, LTX-Tab raw bleiben |
| Quest-Logik wie UE5-Blueprints (Nils) | Graph-Editor vorhanden; Blueprint-Capabilities (typisierte Pins, Live-Validierung, Verknüpfung zu 3D-Objekten) als Phase-2-Ziel aufnehmen |

### Phase-2-Prioritäten (3D/Editor)

- **P0:** Export vollständig (Spawn-Overrides + Quest-Items) + Gate um
  Spawn-Check/Typechecker erweitern; ein Undo-System mit Historie;
  Gruppen-Transform für Marquee-Auswahl (Basis-Bau Promzone).
- **P1:** Lade-Pipeline mit Progress/Abbrechen; echte Texturmodi
  (Plain/Textur/Wireframe für alle Klassen); Quest-Item-Flow ohne
  Prompts mit `quest_id`/Badge; GVID/LVID-Neuberechnung, Scale
  persistieren; echter AI-Snap; Kamera (Near-Plane, BBox-Fokus,
  WASD-Fly mit RMB-Hold wie Eden).
- **P2:** Performance (Chunking/LOD/Distanz-Culling/Instancing/
  OGF-Binär/Dispose); User-Layer/Gruppen/Filter/Baum; Diff-Vorschau +
  Override-Übersicht pro Level; Backup-Rotation; Attribut-Panel-Ausbau;
  UE5-Blueprint-Quest-Logik.

---

## Offene Prüfliste für Nils' Installation

Hier nicht verifizierbar (keine Spieldaten/Windows/GTK, Nils in Reha) —
bitte bei Gelegenheit zu Hause prüfen, Ergebnisse hier nachtragen:

1. **Serverstart auf Nobara** ohne liblzo2: läuft durch, Warnung unter
   Settings/VFS sichtbar? `curl http://127.0.0.1:8780/api/projects`
   muss ohne Cookie 401 geben.
2. **Textur-Toggle mit echten Karten** (New Levels/Promzone): Gebäude-
   Atlas frisch ohne Disk-Cache, Gras-Toggle, Terrain-Orientierung,
   Alpha-Heuristik-Stichproben (Rinde/Zäune), „komisch aussehen“ A/B:
   Farb-LUT/sRGB, CFORM-Normalen-Bias, Kamera near/far, Fog/Hintergrund.
3. **mtype 7/11 Baum-Geometrie** erstmals aktiv: Optik/Performance/Dedup
   mit echten Levels (Jupiter = Stresstest).
4. **Native GTK-App**: Start, Navigation nur `anomaly://studio`,
   DevTools nur mit `ANOMALY_STUDIO_DEVTOOLS=1`, kein hängender Request
   bei Fehlern.
5. **Windows**: PowerShell-Ordnerdialog, `fast_cform.dll`-Ladepfad,
   LZHUF-Archive (auf Windows/macOS ohne native Lib weiterhin unlesbar —
   Pure-Python-LZHUF braucht Fixture von Nils' Installation oder
   Windows-DLL-Build, Aufwand 0,5–1 Tag).
6. **Echte Anomaly-Installation**: Level laden (Kordon/Promzone),
   Spawn-Edit → Save → Reload, Quest-Item klonen/platzieren/exportieren,
   Export in MO2-Profil testen, Play-in-Engine-Launch.
7. **Cap-Grenzen**: legitime Mod-Assets über DDS 4096² Pixel / OGF
   256 MiB / CFORM 4 Mio. Verts würden abgelehnt — melden, dann Caps
   gezielt anheben.
8. **CI auf GitHub** nach erstem Push: alle Jobs (3.10/3.11/3.12 ×
   Linux/Windows) grün? Ruff gepinnt, Pillow installiert.

## Restrisiken (ehrlich)

- **Bedrohungsmodell:** Token schützt gegen fremde Websites/CSRF/DNS-
  Rebinding, nicht gegen lokale Prozesse/Nutzer. Authentifizierte API
  kann in beliebige Verzeichnisse schreiben und das Spiel starten —
  gewollt für einen lokalen Editor, aber ohne Allowlist.
- **Native Binaries** ohne Quelle/Hash-Doku (`libxr_unpack.so`) und
  C-Code ohne NULL/NaN-Härtung (`fast_cform.c`); Python-Validierung
  davor ersetzt kein C-Audit.
- **Drei Editier-Welten** ohne gemeinsame Wahrheit bleiben das größte
  Architekturrisiko für „alles zersprengt“: Spawn-Overrides, platzierte
  Objekte und statische Visuals haben getrennte Undo-/Export-/Validie-
  rungspfade. Phase 2 muss das zusammenführen, bevor neue Features
  darauf stapeln.
- **Nicht getestet:** GTK, Windows-Dialog, echte Spieldaten, 3D-Visuals/
  FPS auf Nils' PC, LZHUF.
- **Fuzz-Repros** der Parser-DoS-Pfade sind statisch verifiziert und per
  synthetischer Fixtures regressiongetestet; Last-/Grenzwert-Messungen
  mit echten Archiven stehen aus.

## Empfehlung: Fundament tragfähig für Phase 2?

**Ja, mit klarer Reihenfolge.** Datenverlust-Pfade, Parser-DoS,
Fake-Erfolge und die kaputte CI sind gefixt und durch 226 Tests
abgesichert; das Fundament trägt. Phase 2 sollte aber nicht mit neuen
Features beginnen, sondern mit den P0-Punkten oben: Export-Vollständig-
keit + Gate, ein Undo-System, Cache-/Mount-Invalidierung und
Projekt-Scope der globalen Stores. Erst dann Eden-Capabilities und
UE5-Blueprint-Quest-Logik darauf bauen — sonst stapeln wir wieder
Scheiße auf Scheiße.

---

## Echte-Daten-Test Promzone (Phase 1.6)

**Setup:** New Levels 0.53 als Test-Installation außerhalb des Repos
(`db/mods/*.db0/.db1` + lose `gamedata/`), Server nur auf 127.0.0.1,
keine Spieldaten im Repo (Mount-/Textur-Caches sind gitignored und
wurden nach dem Test gelöscht). Kein Headless-Browser verfügbar, daher
API-/Datenbelege statt Screenshots; 3D-Optik/FPS bleiben Nils' Prüfung
auf dem Nobara-PC (Ryzen 5 5600G, 32 GB, APU).

**Download-Integrität (ehrlich):** Datei 1.688.295.222 Bytes (exakt wie
angegeben), MD5 der Datei `9ffc692e…` weicht von der ModDB-Angabe
`9ffc7c3e…` ab. Sicher entpackt mit Pfad-Validierung (381 Einträge,
keine Zip-Slip-Pfade, keine Symlinks); CRC-Test (`zipfile.testzip`)
über alle Einträge: **kein Fehler**. Die Abweichung ist damit nicht
durch einen kaputten Download erklärbar (intern konsistentes ZIP,
exakte Größe) — vermutlich veraltete/abweichende Hash-Angabe oder
anderer Build; Inhalt wurde trotzdem nur als Testdaten verwendet.

### Gefundene Bugs — GEFIXT (mit Regressionstests)

1. **Promzone lud gar nicht (Kern-Bug):** New-Levels-Archive enthalten
   explizite Verzeichnis-Einträge im TOC (`levels/promzona/`). Der VFS
   materialisierte sie als 0-Byte-*Datei* namens `promzona`; danach
   scheiterte jede echte Level-Datei mit NotADirectory, der Fehler
   wurde in `resolve_level_dir` still geschluckt → Geom/CFORM/Atlas
   404. Fix: Verzeichnis-Einträge in `parse_toc_bytes` und beim Laden
   alter Index-Caches überspringen (0-Byte-Dateien bleiben echt),
   kaputte Mount-Blocker im verwalteten Cache reparieren, Mount-Fehler
   loggen statt schlucken.
2. **Addon-Level unsichtbar:** Level-Liste war der statische
   34-Level-Index; Promzone & Co. konnten nicht ausgewählt werden.
   Fix: `discover_levels()` (gepackt + lose) und Merge in
   `/api/overview` inkl. ehrlichem `available`-Flag. Ergebnis hier:
   34 Basis-Level (`available:false`, keine Basis-Assets) + bunker_a1
   (lose), collaider/grimwood/poselok_ug/promzona (db0).
3. **Lose `gamedata/` ignoriert:** bunker_a1 existiert nur lose,
   Texturen/Configs teils lose — fürs Studio unsichtbar. Fix:
   enthaltener Lose-Fallback in `ensure_vfs_level`/`ensure_vfs_file`
   (Symlink-Escapes abgelehnt, Budgets wie gepackt).
4. **SHORT2-UVs verworfen:** Guard `uv_off+8<=stride` droppte alle
   Vertex-Buffer mit SHORT2-UV bei Offset 28/Stride 32 (Promzone:
   12 von 64 VBs = fehlende Geometrie). Der C-Extraktor liest zwei
   int16. Fix: deklarierte UV-Größe prüfen. Wirkung Promzone-Geom:
   3.632.889 → **4.316.032 Verts**, 12.516.540 → **14.229.843
   Indizes** (4,74 Mio. Tris, 6.208 Draws, 256 Textur-Gruppen).
5. **Fake-oks bei fehlenden Daten:** `level_ai` Fehler mit HTTP 200
   (jetzt 404), Terrain-Splat lieferte ein Beton-PNG für nicht
   existierende Level (jetzt 404, Untergrund-Fallback nur für echte
   Level), `level_details` behauptete `ok:true/underground` für jedes
   fehlende File (jetzt `ok:false`), `level_spawns` leere Liste ohne
   Hinweis (jetzt `spawns_source:"none"` + Warnung, bleibt 200 damit
   Geometrie lädt).
6. **AI-Sampling über Limit:** 25.525 statt max. 25.000 Knoten
   (Floor- statt Ceil-Schritt). Jetzt 24.816, Payload 690.128 →
   670.988 Bytes.

### Performance (eigener Messpunkt, Nils: „bissl auf Performance achten“)

Gemessen auf der Test-VM (4 Kerne, 8 GB), Server 127.0.0.1, Promzone.
Kalt = Mount-/Textur-Cache geleert; warm = gleicher Serverlauf danach.

| Schritt | Kalt | Warm | Payload / Ergebnis |
|---|---|---|---|
| Serverstart bis `/api/settings` 200 | 0,53 s | — | RSS 34 MB |
| VFS-Index (6 Archive, 2.425 Dateien) | 10–55 ms Scan | 3–8 ms (Cache) | TOCs aller Archive lesbar |
| `/api/overview` | <0,01 s | <0,01 s | 22.641 B, 39 Level (34+5) |
| CFORM Promzone (inkl. Mount 323 MB Level-Dateien) | 4,85 s | 0,71 s | 111.345.164 B; 2.148.734 Verts, 3.735.968 Faces, BBox ±600 m |
| Level-Geom Promzone | 1,82 s (Mount schon da) / 5,87 s ganz kalt | 0,30 s (MEM-Cache, nur Transfer) | 230.059.740 B; 4.316.032 Verts, 14.229.843 Indizes |
| AI-Graph (max_nodes=25.000) | 0,08 s | 0,06 s | 670.988 B; 893.360 Knoten gesamt, 24.816 gesampelt |
| Terrain-Splat 2048² | 1,70 s | ~0 s (Disk-Cache) | 3.685.848 B PNG |
| Geom-Atlas 2048² (256 Kacheln) | 3,56 s | ~0 s (Disk-Cache) | 2.508.927 B PNG |
| Level-Details (Gras) | 0,20 s | — | 1.127.793 B; 22.000 Instanzen |
| Einzeltextur DDS→PNG 1024² | 0,23 s | ~0 s | 1.817.114 B |
| RSS nach Promzone komplett | — | **502 MB** | Geom-Payload allein 230 MB im MEM-Cache |
| Kalt-Summe Lade-Sequenz (sequenziell) | ≈12,2 s | ≈1,1 s | Frontend lädt CFORM/Geom/AI/Spawns parallel |

Weitere Level (warm, Geom/CFORM/AI): bunker_a1 0,42/0,01/0,01 s
(264.600 Verts), collaider 1,47/0,12/0,05 s (1.717.746),
grimwood 1,66/0,18/0,07 s (2.100.105), poselok_ug 7,84/0,95/0,08 s
(5.536.174 Verts, 305.755.060 B Payload). Nach allen fünf Leveln:
RSS 753 MB — der Geom-MEM-Cache hält bis zu 4 Payloads ohne
Byte-Limit (siehe Offen).

**Optimiert (verhaltensneutral, mit Tests):** `ensure_vfs_level` und
der Textur-Fallback scannten pro Aufruf alle VFS-Einträge. Neuer
generationsgebundener Index (Level→Einträge, Textur-Suffix→Eintrag,
First-Wins wie der alte Scan). Vorher bei Vanilla-Größe (~100k
Einträge, synthetisch): Level-Scan 6,3 ms/Aufruf, Textur-Miss
19,0 ms/Aufruf → Atlas mit 256 Texturen ≈5 s reines Scannen.
Nachher: ~1 µs/Lookup (1.000 Lookups in 1 ms, echte Daten).

### Offen / Grenzen (ehrlich)

- **Keine Basis-Anomaly-Assets im Test:** Von 604 Texturen der
  Promzone-Shader sind nur 195 im New-Levels-Paket; 409 sind
  Basis-Spiel-Texturen. Im Atlas sind daher 173 von 256 Kacheln
  uniform grau (fehlend) — Plain-Grau statt Textur, bis Nils'
  echte Installation gemountet ist. Fehlende Texturen sind ein
  ehrliches 404, kein Fake.
- **Atlas-Cap 256 Texturen:** Promzone hat 604; Draws jenseits der
  256 größten Textur-Gruppen fallen komplett aus der Geometrie
  (nicht nur untexturiert). Multi-Atlas/größeres Raster ist eine
  Konzeptentscheidung (Payload/Performance), kein Quick-Fix.
- **Spawns:** `all.spawn` (lose, ~120 MB) und `level.spawn` werden
  vom Spawn-Endpunkt nicht geparst → 0 Spawns mit Warnung.
  `ogf_list`/`ltx_list` leer (nur gepackte `meshes/`/`configs/`
  im Boot-Index; lose Configs/Meshes nicht gelistet, Boot-Listen
  veralten bei Pfadwechsel — Cache-Konzept, anderer Worker).
- **Speicher:** Geom-MEM-Cache ohne Byte-Cap (bis 4 Payloads,
  hier 753 MB RSS nach 5 Leveln); CFORM ohne Cache (0,5–0,8 s
  Neuberechnung pro Aufruf, dafür kein RAM). Byte-Cap/LRU ist
  Cache-Konzept-Entscheidung.
- **Baum-Culling hartcodiert:** mtype 7/11 außerhalb dreier
  Kordon-Koordinatenboxen wird per Hash auf 1/6 ausgedünnt — gilt
  auch für Promzone. Bewusst nicht geändert (Optik/Performance-
  Entscheidung mit Nils am echten Bild).
- **Mount-Cache-Priorität:** Bereits materialisierte gepackte
  Dateien gewinnen gegen lose Overrides; Atlas-Disk-Cache kann nach
  Geom-Änderungen stale sein (Key ohne Quell-Signatur).
- Nicht verifiziert: 3D-Optik (Plain↔Textur-Umschaltung im Browser,
  Atlas-UVs, Splat-Orientierung), FPS auf der 5600G-APU, Windows,
  echte Basis-Installation (Kordon), Spawn-Edit/Export mit Promzone.

Tests: 226 → **236 grün** (10 neue Regressionstests in
`tests/test_phase16_real_data.py`, synthetische Fixtures).

---

## Phase 1.6 Härtung: Integration (Backend/Frontend/Performance)

Branch `refactor/phase1-6-hardening`, keine neuen Features, kein Push.
Drei Teilbereiche (Echte-Daten oben, Backend-P0, Frontend/Parser/CLI)
wurden integriert; Merge-Konflikte in `db0_vfs.py`/`server.py` und den
Parser-Dateien sind semantisch zusammengeführt (Mount-Reparatur +
Mount-Versionierung, ehrliche Spawn-Warnung + Response-Cache,
Parser-Caps + Projekt-Scope/Allowlist).

### P0-Stand

- **Export-Vollständigkeit: umgesetzt.** Spawn-Overrides als
  Lua-`alife_create`-Delta und geklonte Quest-Items (LTX/DLTX/
  Strings/Mesh) landen in .db0 und MO2-ZIP; Gate prüft Quest-Graph,
  korrupte Stores, Typechecker-Referenzen und Spawn-/Load-Check.
  Blockierter Export lässt das alte Archiv unangetastet, `force`
  bleibt der ehrliche Ausweg. Grenze: Vanilla-Spawn-Löschungen/
  -Änderungen sind ohne all.spawn-Compiler nur Warnungen.
- **Ein Undo-System: umgesetzt.** Gemeinsame History für Spawns,
  Graph, platzierte Objekte und statische Visuals mit Labels,
  Busy-Guard, Dedupe/Coalesce und 32-MiB-Byte-Budget.
- **Cache-/Mount-Invalidierung (B17): umgesetzt.** Zentrale
  `invalidate_caches()` bei Settings-/Pfad-/Mount-/Projekt-/
  Level-Wechsel ohne Archiv-Rescan; Mount-Versionierung mit
  Backup abweichender Dateien vor Refresh.
- **Projekt-Scope + Lock: umgesetzt.** Globale Stores sind
  projektgetaggt/gefiltert, Legacy-Migration mit `.pre-scope.bak`,
  Generations-Token gegen Schreiben ins falsche Projekt (409);
  Frontend sendet die Generation bei mutierenden JSON-Requests und
  exportiert das aktive statt hartkodiert `default`.
- **Weitere Audit-Punkte:** LTX/XML/Lua-Parser-Caps, Schreib-
  Allowlist, eine `get_studio_root()`-Quelle, Release-Builder nur
  mit Allowlist getrackter Dateien (keine Nutzerdaten, kein
  Desktop-Löschen, deterministisch/atomar), `fast_cform.c`
  NULL/NaN-Guards, fehlertolerantes Index-Laden, Dialog-Linker als
  NOT WIRED markiert + getestet, Fuzz/Stress (440 Mutationen,
  50 Save-Zyklen, 64 parallele Placements + 128 Reads).
- **LICENSE:** entschieden und gefixt am 20.12.2026 — echtes
  Standard-MIT, Credits/AI-Transparenz in `NOTICE`.

### Performance (Backend/Frontend, Vorher → Nachher)

| Messung | Vorher | Nachher |
|---|---|---|
| `load_settings` ×100 | 10,1 ms | 0,5 ms |
| `get_global_vfs` ×100 | 10,1 ms | 0,6 ms |
| `GET /api/level_spawns` (5000 Spawns) | 12,8 ms | 0,5 ms |
| Pack 50 MB Peak-RAM | 100 MB | 1,5 MB (Streaming, byte-identisch) |
| Cache-Invalidierung | — | 0,09 ms, kein Rescan |
| Marker-Highlight (N=3000, 20 Läufe) | 206 ms | 4,3 ms (~48×) |
| Textur-/OGF-Caches | unbegrenzt | LRU 256/128 mit Dispose |
| Undo-History worst-case | ~208 MB | 32-MiB-Byte-Budget |

Draw-Calls bleiben architekturbedingt objektabhängig (Picking/
Gizmo); Instancing wäre ein Phase-2-Konzept, kein Härtungs-Fix.
Geom-MEM-Cache ohne Byte-Cap und Atlas-Cap 256 bleiben offen
(siehe Echte-Daten-Test).

### Tests

226 → **304 Tests grün** (Echte-Daten +12, Backend +25,
Frontend/Parser/CLI/Fuzz +40), `compileall` und `node --check`
für alle Frontend-Dateien OK. Ruff: Backend-Teilbereich mit
Ruff 0.17.8 sauber geprüft; auf der Integrations-VM nicht
installiert, CI prüft es beim ersten Push.

---

## QA-Fixes 20.12.2026 (Paket A, Browser-Playtest)

Quelle: QA-Bericht 20.12.2026 (New-Levels-Testdaten, kein Basis-
Anomaly). Kein Push/Tag, Tab-Layout unverändert, nichts aus
experimental/dev/Cursor übernommen.

- **B-08 (HOCH, Blocker):** Toolbar-Preset defaultete auf
  `clone` und überschrieb das Inspector-Preset (Quest Box), sodass
  Platzieren ohne Auswahl scheiterte. Default ist jetzt
  „Preset: Inspector (right)“ (`value=""`); Clone greift nur bei
  expliziter Auswahl, sonst gilt das rechte Preset. Clone ohne
  Auswahl meldet klar, was zu tun ist.
- **B-09/B-10:** Placed-Objects-Liste und Inspector aktualisieren
  jetzt synchron mit dem Klick (optimistisches Platzieren mit
  Pending-Eintrag + Rollback bei Fehler; Move/Rotate lokal anwenden,
  Inspector/Liste sofort syncen, bei Backend-Fehler zurückrollen).
  Das Backend-`objects`-Array ist level-gefiltert; das bearbeitete
  Objekt wird per Upsert nie still aus der Liste fallen gelassen.
  Undo/Redo syncen Inspector/Liste und löschen eine veraltete
  Auswahl.
- **B-11:** „Undo applied“ 3× pro Klick war kein dreifaches Undo,
  sondern `pollConsoleLogs` ohne In-Flight-Guard: Intervall-,
  Undo- und Autosave-Poll holten mit derselben `since_id` dieselben
  Einträge und hängten sie mehrfach an. Jetzt Single-Flight mit
  einem gequeueten Follow-up, Dedupe per Log-ID und Generation-
  Zähler gegen Clear-Races. Verifiziert: ein Backend-Undo = ein
  Schritt = ein Logeintrag (Unit-Test + Live-Smoke).
- **B-03:** Quest-Badge zeigte hartcodierte 611/1.016/103, während
  Campaign-Select und Dialog-Liste ohne Basis-Configs leer waren.
  Badge zeigt jetzt die echten Backend-Zähler; Campaign-Select ist
  im Leerzustand deaktiviert mit Erklärung, Story/Dialog/Tips-Listen
  haben ehrliche Leerzustände („No dialogs found“ + Hinweis auf
  Settings/Basis-Pfad), Dialog-`preview`-Feld wird genutzt,
  Trunkierung (250 von N) wird ausgewiesen. `/api/quests/overview`
  liefert zusätzlich `base_data_available`, `dialogs_returned` und
  `message_en`. Ohne Basis-Installation bleiben die Listen leer —
  das ist korrekt, jetzt aber erklärt.
- **B-12:** Bei 1024×700 stapelte der alte Breakpoint Sidebar/
  Viewport/Inspector in eine Spalte (Viewport-Streifen, absolute
  Toolbar über der Karte). Jetzt bleibt die Reihen-Anordnung bis
  760 px: schmalere Sidebars, Toolbar ab 1280 px im Fluss
  (scrollbar, kein Overlay), HUD ausgeblendet, Viewport mit
  `min-width: 0`. Tab-Layout unverändert.
- **B-01:** Start lädt nicht mehr blind `l01_escape`. Das
  `available`-Flag der Level-Summary entscheidet: `l01_escape`
  wenn gemountet, sonst erstes verfügbares Level, sonst ehrlicher
  Leerzustand ohne Ladeversuch/404-Toast. Nicht verfügbare Level
  sind in der Liste als „not in mounted data“ markiert.
- **B-02:** LTX-Endpunkt unterscheidet `INVALID_LTX_PATH` (400,
  Traversal) von `LTX_NOT_FOUND` (404, Datei fehlt in den
  gemounteten Daten). Der Start-Ladeversuch (`w_ak74.ltx`) ist
  still und zeigt einen ehrlichen Status statt Fehler-Toast.
- **B-05:** OGF-Viewer zeigt bei fehlendem Modell einen Leerzustand
  mit Pfad, Grund und nächster Aktion statt leerer Fläche;
  Start-Ladeversuch ohne Fehler-Toast.
- **B-06:** Mod-Import bietet keine Cache-/Helper-Ordner mehr an
  (`[MO2]_tex_cache`, `*_cache`, `overwrite`, Separatoren) und
  keine Ordner ohne Spielinhalt; der Import-Endpunkt lehnt
  Cache-Ordner mit `NOT_A_MOD` ab. Der Scan ist dabei von vier
  `rglob`-Läufen auf einen reduziert.
- **B-07:** Grass-Label heißt „3D Grass (level.details): ON/OFF“;
  die Erklärung (Terrain-Splat ändert sich nicht) steht im Tooltip
  statt widersprüchlich im Button.

Tests: 304 → **324 grün** (20 neue Regressionstests in
`tests/test_qa_fixes_20261220.py`), `node --check` für alle
Frontend-Dateien OK. Live-Smoke gegen New-Levels-Testdaten
(127.0.0.1, Server danach beendet): Overview meldet nur die fünf
New-Levels als `available`, Quests-Overview ehrlich
`base_data_available: false`, LTX `LTX_NOT_FOUND`, Placement
place/move/rotate/undo/redo/delete auf Promzone OK mit genau
einem Undo-/Redo-Logeintrag.

Offen (bewusst, braucht Nils/Basis-Installation): Browser-
Verifikation der UI-Fixes am echten Bild (Default-Platzieren,
1024×700-Layout, Inspector-Sync), Basis-Texturen/FPS auf der
5600G-APU, MO2-Export und Play-in-Engine. B-04 aus dem QA-Bericht
war nicht Teil von Paket A.

## Paket B: all.spawn-/level.spawn-Leseparser (20.12.2026, Nacht)

Ziel laut Nachtplan: Spawns, GVIDs und Übergänge sichtbar machen, damit
die Promzone-Bahnhof-Basis nicht blind neben der vorhandenen Bevölkerung
gebaut wird. **Nur Lesen/Sichtbarmachen — kein Spawn-Compiler, kein
Schreiben von all.spawn in diesem Paket.** Tab-Layout unverändert,
keine Spieldaten im Repo, kein Push.

### Ausgangslage (Recherche im eigenen Code)

- Es gab **keinen** all.spawn-/level.spawn-Parser: `/api/all_spawn/inspect`
  war ein 503-Stub (`all_spawn_compiler` in `UNAVAILABLE_FEATURES`),
  `/api/level_spawns/<level>` las nur JSON-Caches und meldete ehrlich
  „all.spawn/level.spawn are not parsed by this endpoint yet“.
- Vorhanden und wiederverwendet: `spawn_catalog` (LTX-Section-Katalog,
  keine Spawn-Dateien), `index/game_graph_gvids.json` (GVID-Tabelle nur
  für die 34 Basis-Level, ohne New Levels), `ai_graph` (level.ai/LVID),
  db0-VFS (lose + gepackte Dateien), Spawn-Liste/3D-Marker/Patrol-Linien
  in der UI.
- Testdaten New Levels 0.53 (außerhalb des Repos, nur lesend):
  lose `gamedata/spawns/all.spawn` (119.963.756 Bytes, vollständige
  Anomaly-1.5.3-Spawn-Datei inkl. New Levels), lose
  `levels/bunker_a1/level.spawn`, `level.spawn` für promzona/grimwood/
  poselok_ug/collaider gepackt in den jeweiligen `*_levels.db0`.

### Format (empirisch verifiziert, Details im Modul-Docstring)

`backend/spawn_parser.py` dokumentiert das Format vollständig. Kurzform:
Chunk-Strom (`u32 id, u32 size`, Kompressions-Flag wird abgelehnt statt
geraten). all.spawn: Chunk 0 Header (Version 10, Spawn-/Graph-GUID,
Entity-/Level-Zähler), Chunk 1 ALife-Objekte (21.623 Records,
CSE-Serialisierung mit Section/Name/Position/Winkel, object_id,
spawn_id, game_vertex_id, level_vertex_id, flags, custom_data,
story_id), Chunk 2 Positions-Records (146.624 × Position+LVID+Float,
**Semantik unbestätigt** — nur Form/Zähler geprüft, nicht interpretiert),
Chunk 3 Patrouillen (16.633 Pfade, 31.354 Punkte mit Name/Position/LVID),
Chunk 4 Game Graph (39 Level inkl. promzona/grimwood/poselok_ug/
bunker_a1/collaider, 6.114 Vertices mit Level-Zuordnung, LVID, lokaler/
globaler Position; Kanten/Todespunkte dahinter werden vermessen, aber
**nicht dekodiert**). level.spawn ist ein flacher Entity-Chunk-Strom;
`graph_point`-Entities haben dort keinen ALife-Kopf (sie sind die
Game-Graph-Vertices: Promzona 215 graph_points = 215 Graph-Vertices) und
werden als solche ehrlich ausgewiesen statt mit erfundenen GVIDs.
Level-Changer-Ziele (dest_level, dest_graph_point, dest GVID/LVID,
Position/Winkel) werden dekodiert und gegen den Game Graph validiert:
**144/144 Changer** der Testdaten lösen auf ein Ziel auf, dessen GVID
wirklich zum genannten Ziel-Level gehört. Unklare Felder bleiben als
`*_raw`/unbenannt dokumentiert statt geraten (u. a. Chunk-2-Semantik,
einige Wrapper-/Shape-Bytes, Graph-Tail).

### Sicherheit / Ehrlichkeit

Spawn-Dateien sind unvertraute Mod-Eingaben: grenzgeprüfter Reader,
Datei-/Entity-/Patrol-/Vertex-/String-Caps, exakte Chunk-Konsumierung
(kein stilles Teil-Parsen), Zähler-Abgleich Header↔Chunk↔Records,
Finite-Float-Prüfung. Jeder Strukturfehler ist ein `SpawnParseError`
mit stabilem Code + Byte-Offset; die API liefert ehrliche Fehler
(z. B. `ALL_SPAWN_NOT_FOUND` 404, Parser-Codes 400) statt leerer
Fake-Erfolge. Keine Schreibzugriffe auf Originale, kein Materialisieren
in den Mount-Cache; lose `gamedata/` gewinnt vor `.db0` wie im Spiel.

### API + UI

- `GET /api/all_spawn/inspect` (optional `?patrol_query=&patrol_limit=`):
  Header/Chunks, Entities pro Level, Section-Zähler, Changer-Zähler,
  Patrouillen, Graph-Level mit GVID-Bereichen, Warnungen, Parse-Zeit.
- `GET /api/parsed_spawns/<level>`: Entities des Levels aus all.spawn
  (Level über GVID→Graph-Vertex aufgelöst) plus level.spawn-only
  Entities (v. a. graph_points), klar per `source` gekennzeichnet,
  inkl. Level-Changern, Section-Zählern und den Patrouillen, die die
  Entities per `custom_data` (`path = …`) referenzieren — keine
  Namenspräfix-Raterei.
- `GET /api/level_transitions/<level>`: ausgehende/eingehende
  Level-Changer mit Ziel-GVID/LVID/Position plus Graph-Vertices des Levels.
- `GET /api/level_spawns/<level>` fällt auf die geparsten Daten zurück,
  wenn kein User-/Projekt-Spawn-Cache existiert; ein vorhandener Cache
  (auch leer, B01) gewinnt immer, `?source=parsed` erzwingt die
  geparste Ansicht. Bestehende Save-/Cache-Semantik unverändert.
- UI (Tab-Layout unverändert): Spawn-Liste zeigt GVID/LVID, Changer-Ziel
  (`→ level`) und Quelle; Inspector/Pick-Card zeigen GVID/LVID bzw.
  Transition-Ziel; Meta-Zeile nennt Spawn-Quelle („parsed
  all.spawn/level.spawn, read-only“) und Transition-Zahl. Null-GVID/LVID
  wird nicht mehr zu 0 verfälscht.

### Echte Zahlen (New Levels 0.53, nur lesend)

| Level | all.spawn-Entities | level.spawn gesamt | davon zusätzlich | Changer (all.spawn) | Graph-Vertices (GVID) |
|---|---:|---:|---:|---:|---|
| promzona | 759 | 971 | 216 | 4 | 215 (5345–5559) |
| grimwood | 597 | 617 | 246 | 3 | 164 |
| poselok_ug | 1.026 | 734 | 440 | 4 | 311 |
| bunker_a1 | 88 | 69 | 8 | 2 | 10 |
| collaider | 491 | 533 | 96 | 2 | 69 |

Promzona-Übergänge: → l07_military (`mil_actor_start_from_tc`),
→ k02_trucks_cemetery (`tc_actor_start_from_military`), → collaider,
→ bunker_a1; eingehend u. a. aus collaider/bunker_a1. Größte
Section-Gruppen in Promzona: lights_hanging_lamp 95,
zone_field_radioactive_average 74, breakable_object 55,
zone_mine_electric_average 53, inventory_box 35; dazu 15 smart_terrain
und 11 campfire als vorhandene Bevölkerung/Infrastruktur für die Basis.
Auffällig: grimwood/poselok_ug/collaider haben in ihrer level.spawn
**keine** Level-Changer (nur in der kompilierten all.spawn) — wer nur
level.spawn liest, sieht deren Übergänge nicht.

### Performance (gemessen, diese VM)

all.spawn kalt parsen ≈ 0,74–0,82 s (120 MB, 21.623 Entities,
16.633 Patrouillen, 6.114 Vertices); level.spawn 1–13 ms je Level;
warme Level-Payload ≈ 60–90 ms (Summary-Aufbau), warmes Inspect
≈ 10 ms. Ergebnis-Cache per Datei-Identität (Pfad/mtime/Größe bzw.
Archiv/Offset/CRC); rohe Bytes > 16 MB werden nicht neben der
geparsten Form gehalten.

### Tests

`tests/test_spawn_parser.py`: 19 neue Tests — synthetische Fixtures
(all.spawn/level.spawn/graph_point/Changer/Patrouillen), kaputte
Eingaben (leer, Müll, Chunk-Overrun, komprimierter Chunk, Zähler-
Mismatch, unterminierte Strings, Inf-Position, Record-ID-Mismatch),
deterministisches Mutations-Fuzzing (300 Fälle: nur Parse oder
`SpawnParseError`, nie Crash/Hänger), Service-Verhalten (lose vor
db0, fehlende/korrupte Dateien, level.spawn-only-Fallback, ungültige
Level-Namen), Server-Route `?source=parsed` gegen den Response-Cache
(Live-Smoke-Fund) und env-gated Echte-Daten-Test
(`ANOMALY_STUDIO_SPAWN_TESTDATA`, read-only; mit New Levels bestanden).
Gesamtsuite: 324 → **343 grün** (1 env-gated Skip ohne Testdaten).
Live-Smoke gegen 127.0.0.1 (Server danach beendet): Inspect 200
(21.623 Entities), parsed Promzona 975 Spawns/4 Changer, Grimwood
über level_spawns-Fallback 843 Spawns, Transitions Promzona 4 raus/
4 rein/215 Vertices, Promzona-Cache (leer) gewinnt ohne
`?source=parsed` wie vorgesehen.

### Grenzen / offene Punkte

- Kein Schreiben/Kompilieren von all.spawn oder level.spawn (bewusst
  nicht Teil von Paket B); geparste Spawns sind in der UI read-only
  gekennzeichnet, Editieren läuft weiter über den Projekt-Cache.
- Klassen-spezifische CSE-Tails (außer Level-Changer) bleiben opak:
  Smart-Terrain-/Zonen-/NPC-Details stehen nur als custom_data/Section
  zur Verfügung, nicht feldweise dekodiert.
- Chunk 2 (146.624 Positions-Records) und Graph-Tail (Kanten/
  Todespunkte, ~107,6 MB) sind vermessen, aber nicht interpretiert.
- Patrouillen haben keine GVID; Level-Zuordnung nur über
  custom_data-Referenzen der Entities, nicht über Namen.
- Browser-Verifikation der UI-Anzeige am echten Bild steht noch aus
  (wie Paket A; Headless-Grenze), ebenso Test an Nils' Basis-Installation
  (dort liegt all.spawn ggf. gepackt statt lose — VFS-Pfad ist getestet,
  aber nicht an echten Basis-Archiven).

### Was jetzt für Basis/Quests möglich ist

Die vorhandene Bevölkerung ist sichtbar: Smart Terrains, Campfires,
Zonen, Changer und Graph-Vertices pro Level mit echten GVIDs/LVIDs und
Positionen — die Bahnhof-Basis in Promzone kann gegen die 759
vorhandenen Entities, 15 Smart Terrains und 4 Übergänge geplant
werden statt blind. Quest-/Dialog-Validatoren können GVID/LVID- und
Changer-Ziele gegen den echten Graphen prüfen. Nächster Schritt
Richtung Basis: Promzona-Bahnhof-Umgebung aus den geparsten Daten
auswerten (Smart Terrains/Campfires/Patrouillen im Bahnhofsbereich,
freie GVIDs/LVIDs für neue Spawns bestimmen), dann Basis-Showcase
mit dem Studio bauen (Paket C).

## Paket C: Promzone-Bahnhof-Basis als Showcase (20.12.2026, Nacht)

Vollständige Doku: `docs/promzone-base.md`. Kurzfassung: Der Bahnhof
ist `prom_9` („Yuzhniy train station“, -154.1/-28.5/22.1, GVID 5401,
LVID 165511) und hatte bereits Freedom-Simulation, 3 Campfires,
5 Animpoints, 2 Camp Zones, Surge Hide und Guard-/Surge-Patrouillen.
Die Basis ergänzt ihn um eine Loner-Besetzung (Händler, Mechaniker,
3 Camp-Stalker, 2 Wachen auf den vorhandenen Guard-Punkten,
1 Patrouille; 7 Objekte inkl. neuem Osthof-Lagerfeuer, persönlicher
Kiste, 3 Schlafplätzen, Werkbank), 4 wiederholbare Alltags-Quests
(Artefakt, Mutantenjagd, Nachschub, Kopfgeld) + 1 Mainquest
(Ankunft/Händler-Kiste), Dialoge EN+RU, Simulation-Anschluss per
DLTX (`stalker_sim_squad_novice` zusätzlich in prom_9), Task-/
Dialog-/Profil-Registrierung per DLTX-Muster aus New Levels.
Gebaut über Placement-/Projekt-/Dialog-Bundle-/Smart-Terrain-/
Validator-APIs (`backend/promzone_base_service.py`,
`tools/build_promzone_base.py`), Projekt `prom_station_base`,
validierter Export außerhalb des Repos (`/tmp/promzone-base-export`,
17 Dateien, Gate grün, keine Spieldaten). Kein all.spawn-Schreiben,
kein Push/Tag, Tab-Layout unverändert.

Gate-Fixes mit Tests: `gvid_check` fake-passte unbekannte Level
(Fallback-Range 0–65535) — jetzt ehrliche „unverifiable“-Warnung,
Fehler nur bei GVID eines bekannten anderen Levels; Quest-Zip-Export
prüfte Referenzen gegen `l01_escape` statt aktives Level;
Lua-Spawn-Generator keyt Storage jetzt per story_id statt
Placement-UUID (Rebuild duplizierte sonst die Basis im Savegame).
Tests: 343 → 359 grün (16 neue in `tests/test_promzone_base.py`).

Offen/ehrlich: nicht in der Engine getestet (DLTX-Registrierung,
tm-Scan, Simulation-Merge, beh-Routinen, Ordered-Task-Bindung,
Schlafplatz-Nutzung, Händler-Inventar sind Muster-übernommen);
keine neuen Patrol-Pfade/Smart-Terrain-Entity ohne all.spawn-
Compiler; Händler/Mechaniker ohne Respawn; Mechaniker-Reparatur-
Dialog-ID nicht verifizierbar und deshalb nicht eingetragen;
Eskort-Quest ohne verifiziertes Muster bewusst weggelassen.
Nächster Schritt: Playtest an Nils' Installation (New Levels +
Basis-Export), dann Balancing und ggf. Simulation-Squads für
Händler/Mechaniker statt Lua-Spawns.

## Paket D: Browser-Retest, Performance, Export-Härtung (20.12.2026, Nacht)

### Browser-Retest der Paket-A-Fixes (Headless Chromium, SwiftShader)

Screenshots: `~/workspace/your_files/playtest-2026-12-20/retest/`
(01-start-b01 … 09-layout-1024x700-b12). Server nur 127.0.0.1,
danach beendet. SwiftShader ist langsam (Screenshots ~50 s,
Promzone-Lade-Wartezeit im Browser 92 s inkl. Software-Rendering;
nicht mit Nils' 5600G-APU vergleichbar).

| Bug | Ergebnis |
|---|---|
| B-08 Default-Platzieren ohne Auswahl | **PASS**: „Place on Terrain“ mit Toolbar-Preset „Inspector (right)“ platziert Quest Box `quest_case_01_d419ea77` (05), kein Clone-Toast |
| B-09 Liste nach Place/Move | **PASS mit neuem Fund N-01**: Liste sofort „Placed Objects (1)“, nach Move synchron (2/−22.928/−22). Aber: ein altes QA-Objekt (`medkit_31d23b23`, Backend-State aus Paket A) tauchte erst nach dem ersten Place in der Liste auf — beim Level-Laden zeigte sie (0), obwohl das Objekt serverseitig existierte. Nicht gefixt, dokumentiert |
| B-10 Inspector nach Move/Rotate | **PASS**: Position sofort 2/−22.928/−22, Rotation sofort 0/45/0 (06/07) |
| B-11 Undo genau 1× | **PASS**: Console-Log-API zeigt genau einen Eintrag „Undo applied: Transform 3D object …“ (id 5); UI-Lesung war nur durch SwiftShader-Asynchronität verzögert (08/09) |
| B-03 Quest/Dialog-Leerzustände | **PASS**: „No campaigns — base-game configs not mounted“, „No dialogs found.“, ehrlich „0 Quests \| 0 Dialogs \| 1 Tips“ (02/03). Hinweis: QA-Lauf sah 611/1016, weil damals Basis-Configs gemountet waren; mit reinen New-Levels-Daten ist 0 ehrlich |
| B-12 Layout 1024×700 | **PASS**: kein Horizontal-Overflow (scrollWidth=1024), Toolbar wrappt über dem Canvas (599×272), keine Überlagerung (09). Canvas bleibt klein — bedienbar, nicht komfortabel |
| B-01 Start ohne 404-Toast | **PASS nach Rest-Fix**: vorher noch stiller 404 auf `weapons/w_ak74.ltx` + Console-Error beim Start; jetzt werden Default-OGF/LTX nur geladen, wenn sie in den gemounteten Listen stehen, sonst ehrlicher Leerzustand ohne Fetch. Retest: 0 Responses ≥400, 0 Page-Errors, kein Toast (01) |

Cleanup: Testobjekt per Delete entfernt (Log id 6); das alte
QA-Medkit wurde nicht angefasst.

### Performance (gemessen, diese VM, New Levels 0.53, Promzone)

Payloads eines Level-Ladens: Geometrie **230.059.740 B**
(4.316.032 Verts, 14.229.843 Indizes, 4.743.281 Tris, 256 Gruppen),
CFORM **111.345.164 B**, Atlas-PNG 2.508.927 B, Terrain-Splat
3.685.848 B, AI (25k Nodes) 670.988 B — zusammen ≈ **348 MB** pro
Level-Wechsel durch Browser+GPU-Upload. Das ist der eigentliche
Ladezeit-Treiber, nicht die API-Latenz.

| Endpunkt | kalt | warm vorher | warm nachher |
|---|---:|---:|---:|
| `/api/level_geom/promzona` | 11,8 s (HTTP) / 4,7 s (Build in-process) | 287 ms | 211 ms (Transfer) |
| `/api/level_cform_bin/promzona` | 1,44 s | 1.044–1.320 ms | **111 ms** |
| `/api/level_ai/promzona` | 787 ms | 602–891 ms | **62 ms** |
| Atlas | 1,61 s Build, 30 ms Disk-Cache | 1–4 ms | 2–3 ms |
| `/api/parsed_spawns/promzona` | 935 ms (inkl. all.spawn-Parse) | 63 ms | 67 ms |
| `/api/level_transitions/promzona` | 57 ms | 55 ms | 58–66 ms |
| `/api/overview`, Quests, Settings, Projekte | 3–23 ms | 0–2 ms | 1–2 ms |

Speicher: Server-RSS 36 MB Start → 483 MB nach Geometrie+Spawns →
**900 MB** mit Geometrie- (230 MB) + CFORM-Cache (111 MB) +
all.spawn-Parse. Ehrlicher Trade-off der Caches; Budgets begrenzen ihn.

Ursachen/Fixes (ohne Verhaltensänderung, mit Tests):

1. **`resolve_level_dir` rescannte bei jedem Aufruf** (~0,57 s):
   der Mount-Fast-Path verlangt ein `terrain/`-Verzeichnis, das
   Addon-Level wie Promzone nicht haben (`terrain_*.dds`-Dateien).
   Jeder Geometrie-/CFORM-/Textur-/AI-Request zahlte den Rescan.
   Fix: In-Process-Memo gemounteter Level, Schlüssel inkl.
   Mount-Version, Invalidierung bei VFS-Reload; Level-Wechsel
   leert das Memo nicht mehr (`invalidate_caches(exclude=…)`).
   Warm: 0,57 s → ~0 ms.
2. **CFORM-Payload wurde nie gecacht** (111 MB, >1 s Rebuild pro
   Request). Fix: LRU-Cache mit 256-MB-Byte-Budget, Schlüssel =
   Datei-Identität (Pfad/mtime/Größe).
3. **Geometrie-Cache**: „max 4 Einträge, dann alles leeren“ konnte
   ~1 GB pinnen und warf warme Level weg. Fix: 512-MB-Byte-Budget
   + LRU; übergroße Payloads werden uncached serviert + geloggt.
4. **Atlas-Cap war still**: Promzone hat **575 Texturen, nur 256
   passen in den 16×16-Atlas; 319 Texturen (398.100 Indizes,
   ≈132.700 Tris) fehlen samt Geometrie** in der Ansicht. Jetzt
   ehrlich: Server-Log, `MEM_LEVEL_GEOM_TEX_STATS`,
   `X-Studio-Geom-Textures`-Header und Toast+Console-Warnung im UI.
   Der Cap selbst bleibt (größerer Atlas = eigenes Paket).

Nicht gemacht, als Plan dokumentiert:

- **Draw Calls**: 1 Mesh mit 256 Material-Gruppen = 256 Draw Calls
  + 256 einzelne 128-px-Canvas-Texturen. Das `aTile`-Attribut
  (8 B/Vertex, 34,5 MB der Payload) wird bereits gesendet, aber
  nicht genutzt: ein Atlas-Shader mit `aTile` ergäbe 1 Draw Call
  und 1 Textur. Shader-Risiko → eigenes Paket mit Sichtprüfung.
- **Payload-Reduktion**: Normalen (51,8 MB) als Snorm8, `aTile`
  als Uint16-Paar, Index-Kompression oder binäres Streaming würden
  das Format ändern (Magic-Versionierung nötig).
- **`level_change`-Invalidierung** leert weiterhin Geometrie-/
  Textur-/CFORM-Caches (B17-Schutz): Rückwechsel auf ein Level
  baut neu (~5–12 s kalt). Die Caches sind level-gekeyt; sie vom
  Level-Wechsel auszunehmen braucht vorher ein Audit aller
  Textur-Cache-Schlüssel.
- Transitions/Parsed-Spawn-Summaries bauen pro Request neu
  (~60 ms warm) — Response-Cache mit Datei-Identität wäre der
  nächste kleine Schritt.

### Export-Härtung (MO2, Basis-Projekt `prom_station_base`)

- Gated Export in Testordner außerhalb des Repos
  (`~/workspace/your_files/promzone-base-mo2-test/`, mit
  `--all-spawn` read-only): **ok, 17 Dateien, 84 KB**, Gate-Fehler
  keine; Warnungen ehrlich (GVIDs 5396/5397/5402/5403 nicht gegen
  gebündelten Graphen verifizierbar, Smart-Terrain-GVID 0 →
  Parser-GVIDs). Graph-Validierung 22 Knoten/30 Kanten, 0 Fehler;
  Referenz-Gate 5/5 Checks. Ergebnis byte-identisch zum
  Paket-C-Export (`promzone-base-export/`).
- MO2-Zip daraus (`promzone-station-base-mo2-test.zip`, 13.719 B,
  18 Einträge): `gamedata/` im Zip-Root + `meta.ini`, `testzip`
  ok, keine Spieldaten-Binaries (.ogf/.dds/.db0/.spawn/.geom).
- Schreibziel-Gate ehrlich: `/etc/…`, `/` und `$HOME` werden mit
  Begründung verweigert.
- Nicht getestet: Import in echtes MO2 / Engine (Nils' Installation).

### Tests

`tests/test_level_geometry_cache.py`: 17 neue Tests (Byte-Budget/
LRU, Oversized, Datei-Identität, Ensured-Memo inkl. Miss bei
fehlenden Dateien, selektive Invalidierung, Atlas-Cap-Ehrlichkeit,
Start ohne 404). Gesamtsuite: 359 → **376 grün** (1 env-gated Skip).
Ein Parallel-Stress-Test flakte einmal unter Browser-Last, einzeln
und im Wiederholungslauf grün.

### Offene Punkte / nächster Schritt

N-01 (stale Placed Objects erst nach erstem Place sichtbar),
Atlas-Cap 256 (319 Promzone-Texturen fehlen), Payload 348 MB pro
Level, Draw-Call-/Shader-Paket, `level_change`-Cache-Audit,
Playtest an Nils' Installation (Basis-Texturen, FPS auf 5600G,
MO2-Import, Engine). Nächster Schritt: N-01 fixen (Placed Objects
beim Level-Laden vom Backend laden) oder Atlas/Draw-Call-Paket —
Fundament ist nach Paket D ehrlich vermessen.

## Paket E: N-01-Fix + Mehrseiten-Atlas/aTile-Shader (20.12.2026, Nacht)

### N-01: Placed Objects beim Level-Laden

Ursache: Der Init-Fetch der Placement-Liste lief mit dem Default-Level
(`l01_escape`), und `loadLevel3DInner` hat die Liste für das geladene
Level nie neu geholt — Backend-Objekte (z. B. das alte QA-Medkit auf
Promzone) erschienen erst nach dem ersten Place, weil dessen Response
die echte Liste mitbringt. Fix: Level-Load ruft
`refreshPlacedObjectsForLevel(levelName)`; die Refresh-Funktion hat
jetzt einen Stale-Guard (späte Response eines verlassenen Levels
überschreibt die aktuelle Liste nicht) und räumt eine Selection weg,
die es im neuen Level nicht gibt; Init nutzt denselben Pfad.
Live verifiziert (Headless): Liste zeigt direkt nach Promzone-Load
„Placed Objects (1)“ mit `medkit_31d23b23`, ohne Place.

### Atlas: Optionen und Entscheidung

Ausgangslage (Paket D): Promzone 575 Texturen, 256 im 16×16-Atlas
(2048², 128-px-Tiles), 319 Texturen mit 398.100 Indizes
(≈132.700 Tris) fehlten samt Geometrie; Frontend schnitt den Atlas
in 256 Canvas-Texturen/Material-Gruppen = 256 Draw Calls.

Abgewogen: (a) 32×32-Grid mit 64-px-Tiles in 2048² — vollständig,
aber halbe Tile-Auflösung = sichtbarer Qualitätsverlust, verworfen.
(b) Ein 4096²-Atlas (32×32×128 px) — gleiche Tile-Qualität, aber
89 MB GPU-Textur, `aTile`-Grid im C-Extractor hart auf 16×16/8 Bit
verdrahtet (C-Änderung + DLL-Rebuild nötig), schwächere GPU-
Kompatibilität. (c) Texture-Array — three r128 hat kein
`DataArrayTexture`. (d) **Gewählt: Mehrseiten-Atlas** — jede Seite
ist der bisherige 2048²-Atlas (256 Texturen), Level mit mehr
Texturen bekommen mehr Seiten (`?page=N`, Cap 8 Seiten = 2.048
Texturen; darüber wird weiter ehrlich gedroppt/gemeldet). Der
C-Extractor bleibt unverändert: Er bekommt den seitenlokalen
Tile-Index und emittiert seitenlokales `aTile`. Frontend: ein
`MeshLambertMaterial` pro Seite (Promzone: 3) statt pro Textur,
Shader per `onBeforeCompile`: `fract(uv)` im Tile,
`textureGrad` mit Ableitungen der ungefalteten UV (keine
Naht-Explosion), Gradient auf ~LOD 5 geklemmt gegen
Nachbar-Tile-Bleeding, Halb-Texel-Inset. Alpha-Flag der Gruppen
auf dieselbe Heuristik vereinheitlicht, die im Atlas RGBA vs. RGB
entscheidet — damit ist ein `alphaTest 0.35` pro Seite exakt
(opake Tiles haben Alpha 255, Cutout-Tiles behalten ihre Maske).
Picking (`faceIndex` → Gruppen-Meta) unverändert; Gruppen-Meta
trägt jetzt zusätzlich `page`.

### Zahlen vorher/nachher (Promzone, diese VM)

| Größe | vorher | nachher |
|---|---:|---:|
| Texturen gehalten | 256/575 | **575/575** (3 Seiten) |
| Fehlende Tris | ≈132.700 | **0** |
| Geometrie-Payload | 230.059.740 B | 239.462.848 B (+4,1 %) |
| Verts / Indizes | 4.316.032 / 14.229.843 | 4.507.812 / 14.627.943 |
| Atlas-PNG gesamt | 2.508.927 B (1 Seite) | 5.598.072 B (2,51+2,48+0,61 MB) |
| Draw Calls (Browser, Overview) | 261 | **8** |
| GPU-Texturen (`renderer.info`) | 257 | **4** |
| Gerenderte Tris (Overview) | 4.900.022 | 5.032.722 (+132.700) |
| Geometrie-Build kalt (in-process) | 2,68 s | ≈3,8 s |
| Server-RSS (Messprozess) | ≈1.041 MB | ≈1.069 MB |

Alle fünf New-Levels-Level jetzt vollständig (0 gedroppt):
grimwood 181 Texturen/1 Seite, poselok_ug 678/3, bunker_a1 105/1,
collaider 469/2, promzona 575/3. Ehrliche Kosten: Payload +9,4 MB,
Atlas-Transfer +3,1 MB, GPU-Texturspeicher geschätzt ~67 MB
(3 Seiten mit Mips) statt ~44 MB (Atlas + 256 Tiles), kalter
Geometrie-Build ~1,1 s langsamer (mehr Buckets/Gruppen-JSON),
Atlas-Kaltbuild pro Seite ~0,3–4 s (danach Disk-Cache `v10`).
Browser-Ladezeit Headless (SwiftShader, Einzelwerte, rauschig):
12,5–19,4 s vorher, 24,8 s nachher — nicht als Regression
behauptet, aber auch kein Ladezeit-Gewinn; der Gewinn ist
Vollständigkeit + Draw Calls/Texturen. `aTile` (8 B/Vertex) wird
jetzt genutzt statt nur mitgeschickt.

### Sichtprüfung

Screenshots: `~/workspace/your_files/playtest-2026-12-20/paket-e/`
(before/after × overview/station/rookie, gleiche Kameras, Server
nur 127.0.0.1, danach beendet; 0 Page-Errors, 0 Responses ≥400).
Nachher sichtbar mehr Bäume/Strukturen (u. a. Radar-Bereich in der
Overview, Baumgruppen am Bahnhof und im Rookie-Bereich), Bahnhof
und Foliage ohne Löcher, keine erkennbare Bleeding-Verfärbung;
Canvas-Pixel-Diff 6,4–8,3 % (neue Geometrie + LOD-Klemmung).
Vorhandene Weiß-Rechtecke im Rookie-Bild waren schon vorher da
(kein Paket-E-Artefakt). SwiftShader ≠ Nils' 5600G: FPS und
Bleeding/Shimmering auf echter GPU bleiben Playtest-Punkte.

### Tests

`tests/test_paket_e_atlas.py`: 9 neue Tests (N-01-Verdrahtung +
Backend-List-Verhalten, Page-Konstanten, seitenlokaler Tile-Index,
Atlas-Seiten-Slicing/-Grenzen, Server-`?page=`/Header, Shader-
Verdrahtung, kein Canvas-Slicing mehr); Paket-D-Cap-Test auf
Seiten-Semantik aktualisiert. Gesamtsuite: 376 → **385 grün**
(1 env-gated Skip).

### Offene Punkte / nächster Schritt

Payload bleibt der Ladezeit-Treiber (~348 MB pro Level-Wechsel
sind jetzt eher ~360 MB): Normalen als Snorm8, `aTile` als
Uint16-Paar oder Index-Kompression brauchen Format-Versionierung.
LOD-Klemmung kann auf echter GPU aus der Distanz shimmern —
ggf. Wert (aktuell ~5) am Playtest feinjustieren. Nächster Schritt:
Playtest an Nils' Installation (FPS/Bild auf 5600G, Basis-Texturen
mit ggf. >2.048 Texturen pro Level prüfen) oder Payload-Format-
Paket.

## Paket F: Payload-Format GEO3/CFR2 + Ladezeit (20.12.2026, Nacht)

### Messung vorher (Promzone, New Levels 0.53, diese VM)

Geometrie GEO2 **239.462.848 B** (4.507.812 Verts, 14.627.943
Indizes, 575 Gruppen, 7.515 Draws): Positionen Float32×3 54,1 MB,
Normalen Float32×3 54,1 MB, UVs Float32×2 36,1 MB, `aTile`
Float32×2 36,1 MB, Indizes Uint32 58,5 MB, Gruppen-JSON 0,64 MB.
CFORM CFRM **111.345.164 B** (2.148.734 Verts, 3.735.968 Faces):
Positionen 25,8 MB, Farben Float32×3 25,8 MB, Indizes 44,8 MB,
Materialien/Sektoren je Uint16 14,9 MB. Zusammen 350,8 MB, mit
Atlas (5,6 MB), Splat (3,7 MB) und AI (0,67 MB) ≈ 360 MB pro
Level-Wechsel. Verschwendung, ehrlich vermessen: keine
unreferenzierten Vertices (beide Payloads 100 % referenziert);
Normalen sind Einheitsvektoren, `aTile` nur die 16 Werte 0–15,
CFORM-Farben liegen in 0,10–0,94, UVs sind quellseitig SHORT2
(Bereich −32…33), und jeder Draw besitzt höchstens 12.308 Vertices
(alle fünf New-Levels-Level ≤ 12.308) — globale Uint32-Indizes sind
dafür überdimensioniert. zlib-1 würde GEO2 auf 82,1 MB drücken,
kostet aber ~2,9 s CPU pro Build und spart weder GPU-Upload noch
Browser-Speicher; deshalb Format-Quantisierung statt Transport-
Kompression.

### Neues Format (Versionierung + Rückwärtskompatibilität)

**GEO3** (Magic `0x334F4547`, 20-B-Header mit Flags): Positionen
Float32×3 (Picking-Präzision bleibt), UVs Int16×2 Skala 512
(Fehler ≤ 1/1024 ≈ 0,125 px im 128-px-Tile, Shader reskaliert),
Normalen Int8×3 normalisiert (Fehler ≤ 1/254), `aTile` Uint8×2
(exakt), Indizes pro Draw lokal Uint16 (Flag Bit 0; Frontend
expandiert über die Draw-Metadaten) mit Uint32-Fallback, wenn ein
Draw > 65.536 Vertices besitzt oder der Extraktor Indizes verworfen
hat (Metadaten-Ranges dann nicht exakt). **CFR2** (Magic
`0x32524643`, gleicher 60-B-Header): Farben Uint8×3 normalisiert
(Fehler ≤ 1/510), Rest unverändert. Gepackt wird in C
(`pack_f32_s8/u8/s16`, `pack_indices_local_u16` in `fast_cform.c`,
neue Symbole; `.so` neu gebaut) — reines Python bräuchte für ~50 Mio.
Werte viele Sekunden und das Backend ist stdlib-only. Eine alte
`fast_cform.dll`/`.so` ohne die Symbole serviert weiter GEO2/CFRM;
`frontend/payload_decode.js` dekodiert beide Generationen per Magic,
validiert jede Länge gegen den Header (Caps wie im Backend) und
wirft bei kaputten Payloads eine klare Fehlermeldung statt Müll zu
rendern (Geom-Fehler → ehrlicher Toast + CFORM-Gebäude-Fallback,
CFORM-Fehler → Ladefehler wie bisher). Hinweis: `fast_cform.dll`
(Windows) ist noch nicht neu gebaut — dort greift der Legacy-
Fallback, bis jemand die DLL mit den neuen Symbolen kompiliert.

### Zahlen vorher/nachher (Promzone)

| Größe | vorher | nachher |
|---|---:|---:|
| Geometrie-Payload | 239,5 MB | **124,6 MB** (−48 %) |
| CFORM-Payload | 111,3 MB | **92,0 MB** (−17 %) |
| Geom + CFORM | 350,8 MB | **216,6 MB** (−38 %) |
| inkl. Atlas/Splat/AI | ≈ 360 MB | **≈ 227 MB** |
| Build kalt (Geom+CFORM, in-process) | 2,5–2,7 s | 2,3–2,7 s (gleich) |
| Peak-RSS Messprozess | 1.069 MB | **910 MB** |
| Draw Calls / Tris (Browser) | 8 / 5.032.722 | 8 / 5.032.722 |

Alle fünf Level: Geometrie grimwood 107,8→56,2 MB, poselok_ug
317,7→165,1 MB, bunker_a1 12,9→6,8 MB, collaider 87,4→45,6 MB;
CFORM 37,9→30,8 / 149,5→123,6 / 5,6→4,6 / 38,2→31,5 MB. Die
Cache-Budgets (512/256 MB) fassen jetzt entsprechend mehr warme
Level. Browser-Ladezeit Headless (SwiftShader, Einzelwerte, rauschig):
15,7 s vorher, 21,9 s nachher — kein Ladezeit-Gewinn behauptet,
SwiftShader-Software-Rendering dominiert und schwankt stark
(Paket E maß 12,5–24,8 s für dasselbe Level). Die eigentliche
Decode-Arbeit ist klein: Geom 86 ms inkl. Expansion von 14,6 Mio.
lokalen Indizes, CFORM 31 ms (`window.__payloadDecodeMs`); gespart
werden 134 MB Transfer + GPU-Upload pro Level-Wechsel, was sich auf
echter GPU/Hardware zeigen muss.

### Sichtprüfung

Screenshots: `~/workspace/your_files/playtest-2026-12-20/paket-f/`
(before/after × overview/station/rookie, gleiche Kameras wie
Paket E, Server nur 127.0.0.1, danach beendet; 0 Page-Errors,
0 Responses ≥ 400). Payload-Größen im Browser bestätigt
(Geom 124.558.538 B, CFORM 92.006.560 B). Canvas-Pixel-Diff: Mittel |Δ| 0,03–0,07, nur 0,05–0,08 % der
Pixel > 8 (Overview/Station/Rookie) — die Quantisierung ist im
Bild nicht sichtbar; Bahnhof/Foliage/Texturen unverändert, keine
Löcher, keine Farbverschiebung.

### Tests

`tests/test_paket_f_payload.py` + `tests/payload_decode_node_test.js`:
12 neue Tests — GEO3/CFR2-Header/Flags/Größen, lokale Indizes,
Uint32-Fallbacks (großer Draw, verworfene Indizes), Clamp/NaN der
Packer, Legacy-Layouts ohne Packer, Python-Encode → Node-Decode
Roundtrip beider Generationen mit Fehlerbudgets (Normalen 1/254,
UV 1/1024, Farben 1/510, `aTile`/Indizes exakt), kaputte Payloads
(falsche Magic, absurde Counts, falsche Kategorie-Summe, Trunkierung)
werden vom Frontend-Decoder verworfen, Verdrahtung in `index.html`.
Gesamtsuite: 385 → **397 grün** (1 env-gated Skip).

### Offene Punkte / nächster Schritt

Positionen bleiben Float32 (Geom 54,1 MB + CFORM 25,8 MB):
Int16-Quantisierung gegen die BBox gäbe ~1,8 cm Schrittweite und
−40 MB, berührt aber Picking/Terrain-Snap — eigenes Paket mit
Playtest. CFORM-Indizes (44,8 MB) bräuchten Delta-/Varint-Kodierung
mit Decode-Kosten im Browser. Gruppen-JSON (0,64 MB, 85 B/Draw)
ist dagegen vernachlässigbar. `fast_cform.dll` für Windows neu
bauen, damit auch dort GEO3/CFR2 serviert wird. Nächster Schritt:
Playtest an Nils' Installation (Ladezeit/FPS auf 5600G, Bild) oder
Positions-Quantisierung.

## Paket G: Quest-Blueprint-Logik + Editor-Fähigkeiten (20.12.2026, Nacht)

### Ist-Stand (ehrlich vermessen)

Quest-Graph heute: Knoten-Karten mit genau einem IN- und einem
OUT-Pin (keine typisierten Event/Condition/Action-Pins wie UE5),
Drag- oder 2-Klick-Verkabelung, Auto-Layout (Tree/Flow), 24px-Grid-
Snap, Undo/Redo über die eine Studio-History. Verbinden schreibt
`+<id>_done` in `on_complete` des Quellknotens und `{+<id>_done}` in
`cond_0` des Zielknotens. Inspector: Templates, geführter Builder
(Archetyp/Giver/Smart-Terrain/Item/Belohnung mit Datalists),
Quest-Item per XYZ oder 3D-Pick platzieren, manuelle
Target/Condlist/On-Complete-Felder. Kompilierung: LTX-Block +
String-Tabellen (EN/RU) beim Speichern, Export als MO2-Zip; kein
Lua-Quest-Code, keine Info-Portion-Produzenten-Prüfung.

Validator (`validate_quest_or_dialog_graph`) konnte bisher:
dangling Edges, Dialog-Orphans ab `phr_0`, Softlock-Zyklen ohne
Terminal, unausgeglichene `{}`/`%%` — aber nur in den Feldern
`target_functor/cond_0/on_complete/precondition/action`, während
Kampagnen-Knoten `target/cond` heißen (halber Graph ungeprüft).
Entscheidend: Er lief nur aus Debug-Konsole/Selftest
(`quest.validate`), nie live im Graphen — Fehler waren beim
Verkabeln unsichtbar. Keine Referenzprüfung gegen platzierte
Objekte/NPCs/Orte, keine Simulation (der „Quest Runtime Simulator"
ist nur ein Zustands-String pro Quest-ID in der Konsole).

3D-Editor heute (Screenshot `04-editor-tab-overview.png`):
TransformControls-Gizmo (Move/Rotate/Scale, Achsen-Lock, Grid-/
Winkel-Snap 0.5m/15°, Normal-/Vertex-AI-Snap, Ground-Snap),
Layer-Menü (Terrain/Buildings/Water/Trees/Bushes/Fake-Walls/AI/
Spawns/Logic-Zones/Patrols/Wireframe), Level- und Spawn-Suche/
Filter, Spawn-Liste + Inspector-Attribute (Name/Section/Visual/
Position/Rotation/GVID/LVID), Quick-Spawn-Presets, Multi-Select,
Clone, Undo/Redo, Zone-3D-Director für Trigger/Waypoints. Fehlend
gegenüber Eden: eigene Layer/Gruppen für platzierte Objekte,
Suche/Filter über platzierte Objekte (nur Spawns), Trigger-/
Zonen-Attribute im Inspector, Quest-Bindung aus dem 3D-Tab heraus.

### Umgesetzter Schritt: Live-Validierung + Objekt-Bindung + Simulation

Backend (`backend/v010_core_service.py`):
- `extract_quest_references`: Welt-Referenzen aus Condlist-Funktoren
  (`actor_has_item`, `talking_to_actor`, `dist_to_smart_terrain_le`,
  `squad_exist`, `create_squad` inkl. Ziel-Smart, `actor_on_level`,
  `remove_item` …), plainen Target-Tokens (`{=…} giver, smart`) und
  den geführten Feldern (`target_smart/giver_id/item_section`).
- Validator neu: doppelte/fehlende Knoten-IDs, Self-Loop-Warnung,
  isolierte Knoten (Custom = WARN, Basis-Side-Task = INFO, damit
  Vanilla-Kampagnen nicht mit Warnungen geflutet werden),
  Condlist-Syntax in allen Feld-Schreibweisen inkl. `()`.
- Bindungs-Integrität: `bound_object_id`/`bound_ref` eines Knotens
  wird gegen das mitgesendete Register (`placed_objects` +
  `spawn_refs` + `known_refs`) geprüft; gelöschtes Objekt =
  `MISSING_BOUND_REFERENCE` (ERROR). Funktor-Referenzen werden mit
  `resolved`-Flag berichtet und nur bei `refs_complete` zu Fehlern —
  ein Teilregister (nur platzierte Objekte + aktuelles Level) darf
  keine Basis-NPCs als fehlend melden.
- Simulations-Vorschau im Ergebnis: deterministische Spielreihenfolge
  (Kahn ab Wurzeln, Deklarationsreihenfolge als Tiebreak), Wurzeln,
  Terminals, Zyklus-Knoten werden angehängt und markiert statt
  verworfen; pro Schritt die Referenzen des Knotens.

Frontend (`frontend/studio_pro_tabs.js`, Tab-Layout unverändert):
- Validation-Badge in der Quest-Toolbar + aufklappbares Panel:
  Fehler/Warnungen sofort sichtbar, Klick auf einen Eintrag
  selektiert den Knoten, darunter die Simulations-Reihenfolge.
  Re-Validierung debounced (500 ms) nach jeder Graph-Änderung
  (Verbinden/Trennen, neuer Knoten, Inspector-Tippen in geführten
  und manuellen Feldern), signaturgeschützt gegen Render-Schleifen.
  Fehler-/Warn-Knoten bekommen rote/amber Umrandung + Markierung.
- Inspector: „Bind to Placed Object / NPC / Place"-Picker
  (platzierte Objekte + Level-Spawns). Bindung füllt je nach Typ
  Giver/Smart-Terrain/Item, regeneriert Target/Condlist, zeigt
  „🔗 Bound: …" auf der Knoten-Karte, ist undo-bar und wird beim
  Speichern mit persistiert (`bound_object_id/bound_ref` + geführte
  Felder; Backend speichert Payload-Keys, leere Werte löschen).
- Ehrliche Grenze: Spawn-Bindung referenziert den Spawn-Namen des
  aktuellen Levels; Levelwechsel kann sie als fehlend flaggen —
  das ist gewollt sichtbar statt still falsch, aber ein
  levelübergreifendes Register (all.spawn) wäre sauberer.

### Sichtprüfung

Screenshots: `~/workspace/your_files/playtest-2026-12-20/paket-g/`
(Headless Chromium/SwiftShader, Server nur 127.0.0.1:8791, danach
beendet; 0 Page-Errors, 0 Responses ≥ 400). Ohne Basis-Installation
keine Kampagnen — zwei Custom-Knoten lokal angelegt (nicht
gespeichert), verbunden, an ein im Browser geseedetes platziertes
Objekt `prom_trader` gebunden (keine Persistenz, nur Sichtprüfung):
`01` Validation OK + Bound-Chip + Simulations-Reihenfolge,
`02` kaputte Condlist → sofort 1 Error, roter Knoten, Panel-Eintrag,
`03` gebundenes Objekt entfernt → `MISSING_BOUND_REFERENCE`,
`04` 3D-Editor-Tab (Gizmo/Layer/Snap/Suche/Inspector) unverändert.

### Tests

`tests/test_paket_g_quest_blueprint.py`: 14 neue Tests —
Referenz-Extraktion (Funktoren, plain Targets, `create_squad`,
geführte Felder), doppelte/fehlende IDs, Self-Loop, isolierte
Custom- vs. Basis-Knoten, `target/cond`-Syntaxprüfung,
Bindung vorhanden/gelöscht, Funktor-Referenzen nur bei
`refs_complete`, Simulations-Reihenfolge/Zyklus, kaputte Payloads,
Frontend-Verdrahtung. Gesamtsuite: 397 → **411 grün**
(1 env-gated Skip; Flakes in dieser Nacht: ein Parallel-
Stress-Test einmal ConnectionReset, ein Gesamtlauf Segfault im
nativen Teil — Wiederholungsläufe jeweils komplett grün).

### Offene Punkte / nächster Schritt

Typisierte Pins (Event/Condition/Action getrennt, Verbindung nur
zwischen kompatiblen Typen) sind der eigentliche UE5-Schritt —
braucht ein Knoten-Schema mit Pin-Definitionen und Migration der
bestehenden IN/OUT-Kanten. Danach: Info-Portion-Produzenten-Check
(`{+info}` ohne Produzent), levelübergreifendes Referenzregister
aus all.spawn (dann `refs_complete` ehrlich setzbar), Suche/Filter/
Gruppen für platzierte Objekte im 3D-Tab, Bindung auch aus dem
3D-Inspector heraus („Quest an dieses Objekt binden"). Simulation
ist bisher Reihenfolge+Referenzen, kein Durchspielen mit
Info-Portion-Zustand.

## Paket H: Typisierte Quest-Pins + Referenzregister (20.12.2026, Nacht)

### Schema v2 (UE5-Schritt, rückwärtskompatibel)

Neues Modul `backend/quest_pin_schema.py`: drei Pin-Typen für die
drei Signalarten, die X-Ray-Questlogik wirklich hat — **Event**
(amber, Info-Portion: `+<id>_done` / `{+<id>_done}`, exakt das, was
die alte IN/OUT-Verkabelung immer kompiliert hat), **Condition**
(grün, Condlist-Gate `{=functor(...)}`) und **Action** (lila,
Effekt: `%=give_task(...)%`). Jeder Knoten exponiert 6 Pins
(`event/condition/action` × in/out) mit `active`-Flag aus den
Feldern; Dialog-Phrasen zeigen in der UI nur Event-Pins, weil
Dialog-XML keine Condlist/On-Complete-Felder zum Kompilieren hat.
Kompatibilität: nur gleicher Typ verbindet sich (eine Info-Portion
ist kein Prädikat, ein Effekt kein Boolean).

Migration (`migrate_edge`/`migrate_graph`, verlustfrei, Input wird
nicht mutiert, alle Original-Keys bleiben): untypisierte Legacy-
Kanten → Event, `label: give_task` → Action, `story_flow`/`next`
→ Event, alte Pin-Namen `IN`/`OUT` → `event_in`/`event_out`,
halb-typisierte Kanten werden aus der vorhandenen Seite ergänzt,
unbekannte Labels bleiben erhalten und werden im Migrationsbericht
geflaggt (Fallback Event statt Datenverlust). Kampagnen- und
Dialog-Graphen (`quest_logic_service`) werden jetzt als Schema v2
ausgeliefert; der Validator migriert vor jeder Prüfung, sodass
Basis-Kampagnen, Custom-Quests und die Promzone-Basis (22 Knoten,
30 Kanten) unverändert laden/validieren. Validator-Ergebnis trägt
`pin_schema`, `pin_migration`, `migrated_edges`, `node_pins`.

Validator neu: `INCOMPATIBLE_PIN_CONNECTION`, `UNKNOWN_PIN`,
`PIN_DIRECTION_MISMATCH`, `PIN_TYPE_MISMATCH` (ERROR),
`DUPLICATE_TYPED_EDGE` (WARN; Event+Action parallel zwischen
denselben Knoten ist erlaubt). Dazu Info-Portion-Produzenten-Check
(`INFO_WITHOUT_PRODUCER`): `{+info}` ohne Produzent im Graphen ist
WARN bei Custom-Knoten, INFO bei Basis-Knoten (deren Infos
legitim aus Dialogen/Skripten außerhalb des Graphen kommen);
Produzenten/Konsumenten stehen in `info_portions`.

### UI (Tab-Layout unverändert)

Knotenkarten tragen Ev/Co/Ac-Chips links (IN) und rechts (OUT) in
Typfarbe (Event-Chips behalten die Legacy-Klassen
`bp-pin-hit-in/out` für QA/Selftest). Kanten sind typfarbig,
parallele typisierte Kanten bekommen einen Y-Offset pro Typ,
damit sie sich nicht übermalen. Inkompatible Verbindungen werden
**verhindert**, nicht nur gewarnt: beim Draggen leuchten nur
gleich-typige Gegen-Pins, inkompatible dimmen, die Live-Linie wird
rot über einem falschen Pin, und Drop/2-Klick auf einen falschen
Pin bricht mit Toast ab („Incompatible pins: Action output cannot
connect to Condition input …“). Kompilierung pro Typ: Event wie
bisher (Info-Tokens), Action schreibt `%=give_task(<ziel>)%` in
`on_complete`, Condition kopiert die `{...}`-Gruppen der Quelle in
die Ziel-Condlist — ohne Quell-Condition wird die Verbindung
ehrlich verweigert statt eine Fake-Linie zu zeichnen. Inspector:
Pin-Typ-Auswahl beim Linken, typisierte Unlink-Pills,
Rechtsklick auf einen Chip trennt nur diesen Typ. Ehrliche Grenze:
Disconnect entfernt weiterhin nur die Kante, nicht die kompilierten
Tokens in Condlist/On-Complete (Altverhalten, jetzt für alle drei
Typen gleich) — Token-Rücknahme ist ein eigener Schritt.

### Levelübergreifendes Referenzregister aus all.spawn

`spawn_data_service.reference_registry()`: alle Entity-Namen/
Sections, Smart-Terrain-Namen, Game-Graph-Level, Patrol-Namen und
Story-IDs über **alle** Level (New-Levels-Testdaten: 21.623
Entities, 18.724 Namen, 554 Smart Terrains, 39 Level, 16.633
Patrols, Parse ~0,8 s, gecacht). `validate_graph` reichert die
Payload serverseitig an (Caller-Registry/`use_spawn_registry:false`
gewinnt immer); `GET /api/all_spawn/reference_registry` liefert die
Zusammenfassung. Damit lösen sich Bindungen an Spawns anderer
Level auf, statt als gelöscht zu gelten.

Entscheidende Ehrlichkeits-Korrektur: `refs_complete` ist jetzt
**pro Referenz-Art** (`refs_complete_kinds`). all.spawn beweist
nur `smart_terrain` und `level` — NPC-Character-IDs
(`esc_2_12_stalker_wolf` steht nachweislich nicht in all.spawn),
Item- und Squad-Sections leben in Configs/Simulation. Ein
fehlendes Smart Terrain ist daher ein echter
`MISSING_REFERENCE`-ERROR, eine fehlende NPC-ID bleibt
„unresolved, kein Fehler“. Vollständigkeit gilt nur bei sauberem
Parse: Parser-Warnungen (GUID-/Level-Count-Mismatch, unbekannte
Chunks, fehlender Graph) oder Entities ohne aufgelöstes Level
stufen das Register auf unvollständig herunter, mit Gründen in
`incomplete_reasons`. Das Validation-Panel zeigt Register-Status
und Migrationszeile. Nebenbefund gefixt: parallele
`validate_graph`-Requests parsten die 115-MB-all.spawn jeweils
gleichzeitig und liefen in Timeouts — Cold-Parses sind jetzt per
Lock serialisiert (Parallel-Stress-Test wieder grün).

### Sichtprüfung

Screenshots: `~/workspace/your_files/playtest-2026-12-20/paket-h/`
(Headless Chromium/SwiftShader, Server nur 127.0.0.1:8792, danach
beendet; 0 Page-Errors, 0 Responses ≥ 400). Drei Custom-Knoten
lokal angelegt (nicht gespeichert): `01` Ev/Co/Ac-Chips, Event-
(amber) + Action-Wire (lila), Validation OK, Register-Zeile
(21.623 Entities/39 Level, komplett nur für smart_terrain+level),
`02` Action-OUT → Condition-IN per 2-Klick verhindert (roter
Toast, keine Kante entstanden), `03` Condition-Wire (grün,
parallel zu Event/Action mit Offset) plus fehlendes Smart Terrain
→ sofort `MISSING_REFERENCE`-ERROR am Knoten.

### Tests

`tests/test_paket_h_typed_pins.py`: 22 neue Tests — Schema/
Kompatibilitätsmatrix, aktive Pins, Migration (Legacy/Labels/
unbekanntes Label/typisiert/halb-typisiert/keine Mutation),
Promzone-Graph (22 Knoten) validiert weiter, Kampagnen-/Dialog-
Labels, inkompatible/unbekannte/falsche Pins, parallele typisierte
Kanten + Duplikat-Warnung, Info-Produzenten (Custom WARN vs. Basis
INFO), Register-Vollständigkeit pro Art (fehlendes Smart = ERROR,
fehlende NPC-ID ≠ ERROR), Downgrade bei Warnungen/unaufgelösten
Entities, ehrliches „unavailable“, Caller-Registry gewinnt,
Cross-Level-Bindung, Frontend-Verdrahtung. Gesamtsuite:
411 → **433 grün** (1 env-gated Skip). Flakes in diesem Paket:
zwei Gesamtläufe Segfault im nativen Paket-F-Teil (Einzeltest
grün, Wiederholungslauf komplett grün), ein Parallel-Timeout vor
dem Parse-Lock-Fix.

### Offene Punkte / nächster Schritt

Disconnect nimmt kompilierte Tokens nicht zurück (s. o.). Pins sind
abgeleitet, nicht als eigene Knoten-Definitionen persistiert —
echte Condition-/Action-Knoten als eigene Knotenarten (statt
Pins an Quest-Knoten) wären der nächste UE5-Schritt, brauchen aber
ein Compile-Modell für eigenständige Logik-Knoten. Register
beweist NPC/Item/Squad erst mit Config-Index (Character-/Item-/
Squad-Sections aus den LTX-Configs) — dann können diese Arten in
`refs_complete_kinds` aufgenommen werden. Suche/Gruppen für
platzierte Objekte und Bindung aus dem 3D-Inspector bleiben offen
(Paket G). Simulation ist weiterhin Reihenfolge+Referenzen, kein
Durchspielen mit Info-Portion-Zustand (Produzenten-Daten dafür
liegen jetzt in `info_portions` bereit).

## Paket I: Editor-Suche/Gruppen + 3D-Bindung + Simulations-Durchspielen (20.12.2026, Nacht)

### Suche/Filter + Gruppen für platzierte Objekte

3D-Tab (Placement-Bar rechts, Tab-Layout unverändert): Multi-Token-
Suche über Name/ID/Section/Typ (Category)/Gruppe/Mesh/Story-ID/
Level, Gruppen-Filter-Dropdown mit Zählern (inkl. „Ungrouped"),
Liste nach Gruppen mit `optgroup`-Überschriften und
„(gefiltert von gesamt)"-Zähler. „Hide non-matching in 3D" ist der
Layer-Filter: Nicht-Treffer werden im Viewport ausgeblendet (nicht
gelöscht). Gruppen sind persistierbar: neues Feld `group` am
platzierten Objekt (Backend `handle_placement_action`, Place +
Update, validiert: String, max. 64 Zeichen, Ablehnung ohne Mutation/
Undo-Verbrauch; Autosave/Projekt-State trägt es mit). „Set Group"
weist dem selektierten Objekt die Gruppe zu (undo-bar über die
Placed-History), neue Platzierungen übernehmen den Feldwert.
Spawn-Suche links jetzt ebenfalls Multi-Token (Name/Section/Visual/
Story-ID/Source). Ehrliche Grenze: Gruppen sind ein flaches Label
pro Objekt, keine verschachtelten Layer mit eigener Sichtbarkeit/
Sperre; der Layer-Filter ist sitzungsbezogen, nicht persistiert.

### Quest-Bindung aus dem 3D-Inspector

„Quest Binding"-Box in der Placement-Bar: zeigt für das selektierte
platzierte Objekt (oder den selektierten Level-Spawn) die gebundenen
Quest-Knoten (Klick öffnet den Knoten im Quest-Tab) und bindet einen
gewählten Knoten direkt an die Auswahl. Ein Bindungs-Kern
(`applyQuestBinding`) für Quest-Inspector-Picker und 3D-Box: setzt
`bound_object_id/bound_ref` und füllt je nach Typ
Giver/Smart-Terrain/Item, undo-bar, Live-Validierung läuft sofort.
Ehrliche Grenze: Target/Condlist regeneriert der geführte Builder
im Quest-Inspector — der Toast sagt das ausdrücklich („open the
quest inspector to regenerate target/condlist, then Save"), statt
eine bereits passende Condlist zu behaupten. Ohne geladenen Graphen
sagt die Box das, statt leer zu wirken.

### Simulations-Durchspielen mit Info-Portion-Zustand

Validator (`validate_quest_or_dialog_graph`) spielt den Graphen
jetzt durch: Fixpunkt über die Deklarationsreihenfolge, ein Knoten
feuert, wenn alle `{+info}`-Gates von bereits gefeuerten Knoten
gewährt wurden und kein `{-info}`-Gate verletzt ist; Feuern gewährt
die eigenen `+info`-Portionen. `{-info}`-Knoten werden pro Runde
vorrangig geplant (sie dürfen legitim vor dem Produzenten laufen,
sonst meldete die Reihenfolge eine falsche Blockade). Ergebnis in
`simulation.playthrough`: Schrittfolge mit Waits/Grants, blockierte
Knoten mit `waiting_for`, Produzenten (`waiting_producers`) bzw.
`blocked_external` für Infos ohne Produzenten im Graphen. Externe
Infos blockieren strikt; `simulation_assume_external` (Checkbox im
Panel) zählt sie als gewährt und wird als Annahme beschriftet
(„assumed, not proven"), nie stillschweigend. Panel zeigt
▶-Schritte/⛔/🌐-Blockaden klickbar, Badge zählt „Sim: N blocked".
Nebenbefund gefixt: `info_portion_flow` übersah Consumer hinter dem
ersten in einer Gruppe (`{+a_done +b_done}` — nur die erste Info
trägt das `{`); jetzt wird gruppenweise geparst, inkl. `{-info}`.
Grenzen: eine mögliche Reihenfolge, keine Interleavings; Action-
Wires (`give_task`) und Functor-Conditions (`{=actor_has_item}`)
werden nicht simuliert — nur Info-Portion-Zustand.

### Disconnect nimmt kompilierte Tokens zurück

Neues reines Modul `frontend/studio_quest_wire.js` (Node-getestet
wie `studio_history.js`): Connect kompiliert wie bisher, zeichnet
aber Provenienz auf der Kante auf (`edge.compiled`: welche Tokens
die Wire *hinzugefügt* hat). Disconnect (Wire-Klick, Unlink-Pill,
Rechtsklick auf Pin-Chip) entfernt Kante + genau diese Tokens in
einem Undo-Schritt: Event `+<id>_done`/`{+<id>_done}`, Action
`%=give_task(<id>)%`, Condition die kopierten `{...}`-Gruppen;
leere Condlist fällt auf `complete` zurück, `next/prev_quest_id`
wird geräumt. Geteilte Tokens überleben, solange eine andere Wire
sie braucht, und die Provenienz wandert auf die verbleibende Wire
(sonst wäre das Token beim letzten Disconnect nie rücknehmbar —
Node-Test fand das). Handgetippte Tokens, in größere Gruppen
gemergte Gates und Legacy-Kanten ohne Provenienz bleiben
unangetastet; der Toast sagt, was zurückgenommen wurde bzw. dass
es eine Legacy-Wire war. Reconnect einer bestehenden Wire merged
die Provenienz (von Hand gelöschte Tokens werden wieder
rücknehmbar).

### Sichtprüfung

Screenshots: `~/workspace/your_files/playtest-2026-12-20/paket-i/`
(Headless Chromium/SwiftShader, Server nur 127.0.0.1:8793, danach
beendet; 0 Page-Errors, 0 Responses ≥ 400; Objekte/Knoten nur im
Browser geseedet, nichts persistiert): `01` Suche „prom npc" →
1 von 3, Gruppenfeld „Promzone Base", Bindungs-Box; `02`
Simulation: 2 feuern (mit Grants), `custom_quest_3` 🌐 blockiert
auf externem `+promzone_gate_open`, Assume-Checkbox; `03` nach
Disconnect Toast „retracted compiled token(s):
{+custom_quest_1_done}" (`+custom_quest_1_done` blieb korrekt
stehen, weil der geführte Builder es schon vor der Wire geschrieben
hatte — keine Provenienz, kein Eingriff), Simulation zeigt Knoten
2 jetzt ohne Wait; `04` Bindung aus dem 3D-Inspector:
`prom_trader` 🔗 `custom_quest_1`, Toast mit ehrlichem
Regenerier-Hinweis.

### Tests

`tests/test_paket_i_editor_sim.py` (18 Tests) +
`tests/quest_wire_node_test.js` (12 Node-Checks): Simulations-
Kette/Grants, externes Blocken strikt vs. Assume-Annahme,
Info-Zyklus mit Produzenten, `{-info}` vor Produzent und blockiert
bei angenommener externer Info, Self-Wait, Multi-Info-Gruppen,
Legacy-Simulations-Keys unverändert, Gruppen-Persistenz
(Place/Update/List/Ungrouped) und Ablehnung ohne Mutation,
Frontend-Verdrahtung; Node: Compile-Provenienz, Retract aller drei
Pin-Typen, geteilte Tokens + Provenienz-Transfer, handgetippte/
Legacy-/gemergte Tokens unangetastet, Suche/Gruppen/Bound-Lookup.
Gesamtsuite: 433 → **451 grün** (1 env-gated Skip).

### Offene Punkte / nächster Schritt

Gruppen sind flach und der Layer-Filter sitzungsbezogen (keine
persistierte Sichtbarkeit/Sperre pro Gruppe, keine Multi-Select-
Gruppenzuweisung). Bindung aus 3D regeneriert die Condlist erst im
Quest-Inspector. Simulation kennt keine `give_task`-Startbedingungen
und keine Functor-Wahrheiten; externe Infos bleiben Annahme oder
Blockade, bis ein Dialog-/Skript-Produzenten-Index existiert.
Legacy-Wires ohne Provenienz behalten ihre Tokens beim Disconnect
(bewusst). Nächster Schritt: Playtest an Nils' Installation
(Gruppen/Bindung/Simulation im echten Projekt) oder Config-Index
für NPC/Item/Squad-Referenzen (Paket H).

## Paket J: Config-Index für NPC/Item/Squad + Basis-Quest-Feinschliff (20.12.2026, Nacht)

### Config-Index (`backend/config_index_service.py`, neu)

Indexiert die gemounteten Daten in Spiel-Priorität: aktives
Studio-Projekt (`gamedata/configs/**`, was der Export packt) >
lose `<anomaly_path>/gamedata/configs/**` > gepackte `.db0`-VFS
(`configs/**`); höhere Priorität schattet denselben Relativpfad.
Dazu `scripts/*.script` für `give_task(...)`-Ziele. Arten: LTX-
`section` (alle), `npc` (Character-Sections mit
`character_profile`/`community`+`spec_rank`/Vererbung auf
`stalker`-Wurzeln + `specific_character`-IDs), `profile`
(`character_profile`-Werte + `npc_profile`-Character-IDs), `item`
(`items/`-/`weapons/`-Pfade, `inv_name`, `kind = i_*`, Item-
Wurzeln), `squad` (`squad_descr`/`:online_offline_group`/
`npc`+`target_smart`), `task` (`misc/task/tm_*.ltx`), `dialog`
(`<dialog id>`), `string` (String-Tabellen), plus Info-Portion-
Produzenten/Konsumenten (`%+info%`, bare `+info` im tm-Stil,
`<give_info>` / `{+info}`, `<has_info>`) und Simulations-Squad-
Referenzen (`simulation`/`mod_simulation_*`, aber nicht
`simulation_objects*` — deren Faction-Keys sind keine Squads;
`default_base`-Eltern machen ein Smart Terrain nicht zum Item).
DLTX-`![...]`-Header sind keine Section-Definitionen, XML-/
LTX-Kommentare werden nicht indexiert. Caps: 20.000 Dateien,
8 MB/Datei, 256 MB gesamt, 500.000 IDs/Art; übersprungene Dateien
stufen die Vollständigkeit herunter statt still zu truncieren.
Cache pro Mount/VFS-Generation, Hot-Reload leert ihn.
`GET /api/config_index` liefert die Zusammenfassung.

Ehrliche Vollständigkeit pro Art: Eine Art ist nur `complete`,
wenn der Mount die Core-Vanilla-Anker trägt (`system.ltx` +
`game.ltx` plus art-spezifische Anker, z. B.
`gameplay/character_desc_general.xml` für `npc`,
`items/items.ltx` für `item`,
`misc/squad_descr/squad_descr.ltx` für `squad`,
`misc/task/tm_general.ltx` für `task`) und keine Datei
übersprungen wurde. Der New-Levels-Test-Mount ist ein Addon-Baum
(keine Core-Anker) und beweist daher weiterhin **nichts**
vollständig — fehlende Vanilla-Referenzen bleiben „unresolved,
kein Fehler", keine Vanilla-Flut. Erst eine echte
Anomaly-Installation erweitert `refs_complete_kinds` um
`npc/item/squad/task/dialog/string/profile/section` (synthetisch
getestet).

Gemessen (New Levels 0.53, lose): 198 Config-/Script-Dateien in
~72 ms, 0 übersprungen; 277 Sections, 33 NPC, 33 Profile,
19 Items, 33 Squads, 12 Tasks, 144 Dialoge, 649 Strings,
90 Info-Produzenten, 165 Konsumenten, 6 `give_task`-Ziele
(`redemption_task_1..6`, alle als Task-Sections vorhanden).
Die `.db0`-Archive der Testdaten enthalten nur Level/Texturen —
0 Config-Dateien aus der VFS (der VFS-Pfad ist synthetisch
getestet, am echten Voll-Install ungetestet). 12 von 21
Simulations-Squad-Referenzen sind Vanilla-Squads und im Addon
korrekt unaufgelöst; alle `actor_dialog`-Referenzen lösen auf.
Mit aktivem Default-Projekt: 206 Dateien (198 lose + 8 Projekt).

### Validator nutzt den Index

`combined_reference_registry()` merged all.spawn-Register
(`smart_terrain`/`level` komplett) mit dem Config-Index;
`enrich_validation_payload` hängt beides an `validate_graph`
(Caller-Registry/Opt-out gewinnen weiter). Auflösung ist jetzt
**pro Art** statt flach: Ein Item-Name löst keine
`talking_to_actor(...)`-NPC-Referenz mehr auf und umgekehrt
(`target` bleibt bewusst breit, `bound_object` darf jede Art
treffen, platzierte Objekte/Spawn-Refs bleiben generisch).
`give_task(x)` ist eine `task`-Referenz (Graph-Knoten-IDs lösen
ebenfalls auf). Fund dabei: tm-`target_functor`-Werte wie
`general_fetch_task` sind Funktionsnamen, keine Welt-Referenzen
— sie werden nicht mehr als `target` gemeldet. Externe Infos mit
Produzent im Config-Index sind jetzt `INFO_EXTERNAL_PRODUCER`
(INFO) statt `INFO_WITHOUT_PRODUCER`-WARN. Panel zeigt
Config-Index-Zähler + ehrlichen Addon-Hinweis.

### Promzone-Basis gegen den Index validiert

`promzone_base_service.validate_against_config_index()`: eigene
IDs werden aus den gerenderten Basis-Dateien indexiert und müssen
dort auflösen (Fehler = Definitions-Bug, blockiert den Export);
externe Referenzen lösen gegen das kombinierte Register auf,
unaufgelöste sind Warnungen, solange ihre Art nicht komplett
bewiesen ist (dann Fehler). Ergebnis: 92 Referenzen, 66 eigene
(8 NPC-Sections, 2 Profile, 5 Tasks, 4 Dialoge, 34 Strings),
10 externe aufgelöst (u. a. `prom_9`, `dm_init_trader`,
`dm_ordered_task_dialog`, `buy_route`, `actor_break_dialog`,
`campfire`, `inventory_box`, `box_wood_01`), 16 unaufgelöst =
11 eindeutige Vanilla-Referenzen (`sim_default_stalker_*`-Eltern,
`itm_sleepbag`, `itm_gunsmith_toolkit`,
`stalker_sim_squad_novice`, `stalker_terrain`, `wpn_fort`,
`ammo_9x18_fmj`) — alle im gebündelten Vanilla-LTX-Index als
echte Sections gegengeprüft (Gegenprobe, kein Mount-Beweis),
kein Definitionsfehler, nichts zu fixen. Export-Gate enthält die
Prüfung jetzt; erneuter gated Export nach
`~/workspace/your_files/playtest-2026-12-20/paket-j/export/`
(17 Dateien, Gate OK, byte-identisch zum Paket-C-Export,
Graph 22 Knoten/30 Kanten ohne Fehler/Warnungen).

### Simulation: give_task-Startbedingungen + Functor-Ehrlichkeit

Ein Knoten, dessen Task per `give_task(...)` in
`on_complete`/`action`/`on_init` oder Action-Wire gestartet wird,
feuert erst, wenn mindestens ein Geber gefeuert hat (OR bei
mehreren Gebern; im Spiel existiert der Task vorher nicht).
Blockierte Ziele zeigen `waiting_task_givers`. `give_task`-Ziele
außerhalb des Graphen stehen in `external_task_starts` mit
`resolved`-Flag gegen das Register. Functor-Gates
`{=actor_has_item(...)}` werden pro Knoten gelistet
(`functor_gates`, `functor_truth: not_evaluated`) und ein
Durchspielen, das sie ignorieren musste, ist nie
`proven_complete` — die UI sagt „complete on info-portions only"
plus ⚙-Hinweis. Grenze bleibt: Functor-Wahrheiten, Interleavings
und Dialog-/Skript-Produzenten außerhalb der gemounteten Configs
werden nicht simuliert; externe Infos blockieren strikt oder sind
beschriftete Annahme (jetzt mit „granted by mounted
config/dialog"-Label, wenn der Index einen Produzenten kennt).

### Sichtprüfung

Screenshot: `~/workspace/your_files/playtest-2026-12-20/paket-j/`
(`01-config-index-validation.png`, Headless Chromium, Server nur
127.0.0.1:8794, danach beendet; Knoten nur per API geseedet,
nichts persistiert): Register-Zeile „complete for level +
smart_terrain. Config index: 206 files, 33 NPC / 21 item /
33 squad / 12 task / 144 dialog / 652 string ids (addon/partial
mount …)", Simulation mit ⚙ Functor-Gates, externer Info mit
Config-Produzent und `custom_quest_2 blocked waiting for
give_task from custom_quest_1`; Item-/NPC-/Smart-Referenzen
lösen über den Index auf. 0 Responses ≥ 400; 1 Page-Error aus
`three.min.js`/`initMap3D` (WebGL headless, vorbestehend, nicht
aus diesem Paket).

### Tests

`tests/test_paket_j_config_index.py`: 20 neue Tests —
Klassifikation aller Arten (inkl. DLTX-Header,
`simulation_objects`-Falle, Kommentare), Addon beweist nichts /
Voll-Mount beweist Config-Arten / Skip stuft herunter,
Per-Art-Auflösung (Item ≠ NPC), `give_task` als Task-Referenz,
Simulation (Geber-Reihenfolge, blockierter Geber, Action-Wire,
externe Task-Starts, Functor-Gates/`proven_complete`, externer
Produzent), kombiniertes Register (Config-only ohne all.spawn,
Complete-Erweiterung), Promzone (eigene Referenzen lösen,
Vanilla-Warnungen, komplette Art macht Fehler), Frontend-
Verdrahtung. Paket-H-Test „unavailable" an die neue Semantik
angepasst (nichts verfügbar = all.spawn **und** Configs weg).
Gesamtsuite: 451 → **471 grün** (1 env-gated Skip; ein Lauf mit
einem nicht reproduzierbaren Error, zwei Wiederholungsläufe
komplett grün).

### Offene Punkte / nächster Schritt

Vollständigkeits-Beweis für `npc/item/squad/...` braucht Nils'
echte Anomaly-Installation (Anker-Heuristik dann gegenprüfen,
inkl. VFS-Config-Pfad und Build-Zeit bei Voll-Mount). Der Index
kennt keine Mesh-/Visual-Dateien, keine Faction-/Fetch-
Kategorien und keine Script-Funktionen; `target`-Referenzen
bleiben bewusst breit. Gruppen weiter flach, Simulation ohne
Functor-Wahrheiten. Nächster Schritt: Playtest an Nils'
Installation (Config-Index-Vollständigkeit + Basis im Spiel)
oder echte Condition-/Action-Knoten als eigene Knotenarten.

## Paket K: Echte Condition-/Action-Knoten + Gesamt-QA-Regression (20.12.2026, Nacht)

### Knotenarten (`node_kind`, `backend/quest_pin_schema.py`)

Condition und Action sind jetzt eigene, persistierte Knotenarten
im Quest-Graph statt nur abgeleiteter Pins an Quest-Knoten:
`node_kind: "condition"` mit `condition_expr` (Condlist-Gate,
`{=actor_has_item(medkit)}`, `{+info}`, `{-info}`, auch bare
`=functor(args)`/`+info` wird kanonisiert) und
`node_kind: "action"` mit `action_expr` (Effektliste,
`%=give_task(x)%`, `+info`, bare `give_task(x)` wird zu
`%=give_task(x)%` kanonisiert). Fehlendes `node_kind` bedeutet
weiterhin Quest/Task, `phr_*` bleibt Dialog-Phrase — bestehende
Graphen (Kampagnen, Basis mit 22 Knoten/30 Kanten) sind unverändert
gültig (Basis validiert weiter 0 Fehler/0 Warnungen). Grammatik
wird ehrlich geprüft: Effekte in einer Condition, Condlist-Gruppen
in einer Action, bare Wörter und leere Ausdrücke sind Fehler
(`CONDITION_EXPR_EMPTY/INVALID`, `ACTION_EXPR_EMPTY/INVALID`),
unbekannte Art ist `UNKNOWN_NODE_KIND`. Pins pro Art: Quest alle
sechs (unverändert), Condition Event in/out + Condition OUT,
Action Event in/out + Action in/out, Dialog nur Event; Wires auf
Pins, die eine Art nicht hat, sind `PIN_NOT_ON_NODE_KIND` und
werden in der UI gar nicht erst angeboten/verdrahtet. Anlegen über
„+ Condition"/„+ Action" in der Quest-Toolbar (gleiche
kollisionsfreie Platzierung und Undo-Snapshot wie „+ New Node"),
Karten mit CONDITION-/ACTION-Badge, Ausdruck als Karten-Body,
eigener Inspector (Ausdruck editieren mit Live-Status,
Compile-Ziele, Wires, Linken, Speichern).

### Kompilierung (kein Fake-Task)

Kind-Knoten sind Autor-Knoten und werden **nie** zu LTX-Task-
Sections (kein PDA-Fake-Quest, kein `+<kind>_done`, das niemand
grantet). `desired_kind_compiles` (Backend, einzige Wahrheit) und
`syncKindCompiles` (`frontend/studio_quest_wire.js`, Mirror)
rechnen aus der Verdrahtung die Tokens, die in Nachbar-Quest-
Feldern stehen müssen, und gleichen sie per Provenienz
(`compiled_into` auf den Quellknoten) ab — reihenfolgeunabhängig,
Disconnect/Expr-Edit retractiert exakt die eigenen Tokens,
handgetippte identische Tokens bleiben stehen:

- Event-Kette Quest A → [Condition/Action-Kette] → Quest B:
  B.`cond_0` wartet `{+A_done}` plus alle Condition-Gruppen der
  Kette; Action-Effekte gehen in A.`on_complete` (laufen bei
  A-Abschluss), ohne Quest-Vorgänger in B.`on_init`; A grantet
  `+A_done` wie bei jedem Quest-Event-Wire.
- Condition OUT → Quest Condition IN: Gruppe(n) in Quest-`cond_0`.
- Quest Action OUT → Action IN: Effekte in Quest-`on_complete`;
  Action OUT → Quest Action IN: Effekte in Quest-`on_init`.
- Terminale Action (Quest-Vorgänger, kein Event-Out) compiliert
  in dessen `on_complete`.
- Der Guided-Builder-Rebuild einer Quest re-synct danach, damit
  compilierte Kind-Tokens nicht still verschwinden. Fehlt ein
  gewünschtes Token im Quest-Feld (Hand-Edit), meldet der
  Validator `KIND_NODE_COMPILE_STALE` als Fehler statt so zu tun,
  als bedeute der Wire noch etwas. Kind-Knoten, die nichts gaten/
  nirgends laufen, warnen (`CONDITION_NODE_NO_CONSUMER`,
  `ACTION_NODE_NO_TARGET`); Bindung an platzierte Objekte gehört
  auf Quest-Knoten (`KIND_NODE_BOUND_OBJECT`, 3D-Bindung lehnt
  Kind-Knoten ab, Einzel-Export ebenso).

Validator/Simulation kennen die Arten: Referenzen aus
`condition_expr`/`action_expr` (Item/NPC/Task pro Art wie Paket J),
Info-Flow (Condition konsumiert, Action produziert), Functor-Gates
aus der Condition (Simulation bleibt „complete on info-portions
only", nie `proven_complete`), `give_task` aus `action_expr` als
Startbedingung, Event-Fluss durch Kind-Ketten als Knoten-
Abhängigkeit (`waiting_for_nodes` bei Blockade). Ergebnis trägt
`node_kinds`-Zählung + `kind_compiles`; das Panel zeigt beides.
Persistenz: Speichern eines Kind-Knotens legt `node_kind` +
kanonisierten Ausdruck in `quests_custom_overrides.json` ab,
verwirft ein mitgeschicktes `compiled_ltx` mit Warnung und
entfernt eine alte Task-Section beim Umwandeln einer Quest;
Export überspringt Kind-Einträge ohne Warnung (ihre Tokens stehen
in den Quest-Feldern) und das Export-Gate validiert
Kind-Ausdrücke aus Quest-Edits mit. Undo/Redo läuft über den
bestehenden Graph-Snapshot (Knoten inkl. `compiled_into` und
Quest-Felder gemeinsam); Expr-Edit pusht beim Fokus einen
Snapshot. Grenze ehrlich: Der Graph als Ganzes wird weiterhin
nicht als Datei persistiert (wie bei Custom-Quests bisher) —
Kind-Knoten überleben Save im Overrides-Store, ihre compilierten
Tokens in den gespeicherten Quest-Feldern; ein Reload, der
Kind-Knoten aus dem Store wieder in den Graphen setzt, fehlt noch
(nächster Schritt, zusammen mit Graph-Persistenz allgemein).

### Gesamt-QA-Regression (Stichprobe aus qa-bericht-2026-12-20)

Headless Chromium (Playwright, SwiftShader), Server nur
127.0.0.1:8795, danach beendet; Knoten nur im Browser, nichts
gespeichert; platziertes Testobjekt per Undo zurückgenommen.
Screenshots + `qa-results*.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-k/`.

- Kind-Kette im Browser: Quest/Condition/Action/Quest per Buttons
  angelegt (`custom_quest_1`, `custom_condition_2`,
  `custom_action_3`, `custom_quest_4`), Event-Kette verdrahtet →
  A.`on_complete` enthält `+custom_quest_1_done` +
  `%=reward_random_money(1000:2000)%`, B.`cond_0` enthält
  `{=actor_has_item(medkit)} {+custom_quest_1_done}`; Validierung
  OK (0/0), Simulation feuert alle vier in Reihenfolge,
  Functor-Gates als nicht evaluiert markiert (`01`, `02`).
  Undo entfernt Wire+Tokens, Redo stellt beides her; Expr-Edit
  auf `{+gate_open}` re-synct B.`cond_0` (`03`); Disconnect
  retractiert `{+custom_quest_1_done}`/`{+gate_open}`.
  API über Browser-Session: `validate_graph` Kette OK
  (2 quest/1 condition/1 action, 5 Compile-Tokens, Simulation
  a→c→x→b, nicht proven), stale Variante nur
  `KIND_NODE_COMPILE_STALE`. Direkte API ohne Session-Token
  ehrlich 401.
- QA-11/B-08 Default-Platzieren: **PASS** — Preset „Inspector
  (right)" (leer), „Place on Terrain" platziert `quest_case_01`
  auf promzona (Placed 1→2), Undo zurück auf 1 (`06`). Kein
  Clone-Toast.
- QA-08 Promzone-Laden: **PASS** — promzona lädt, 3736,0k Tris
  (Terrain 156,1k, Props 4876,0k), Geometrie sichtbar (`04`).
- QA-09 Textur/Wireframe: **TEILWEISE** — Wireframe-Toggle greift
  sichtbar (`05`); Textur-Atlas/Splat liefern in dieser Umgebung
  404, weil die optionale Pillow-Abhängigkeit hier nicht
  installiert ist (Terrain flach grün statt texturiert). Kein
  Code-Fund, Umgebungsgrenze; an Nils' Installation bzw. mit
  Pillow erneut prüfen.
- QA-04 Dialog-Save: **PASS (invalid)** — `POST /api/quests/save`
  mit leerem Payload → 400 `BAD_REQUEST` mit klarer Meldung.
  Gültiger Save wurde nicht erneut persistiert (würde Repo-Store
  anfassen); gültige Saves decken die Unit-Tests ab.
- QA-16 Export-Gate: **PASS** — Promzone-Basis erneut gated
  exportiert nach `paket-k/export/` (17 Dateien, Gate OK, Graph
  22/30 ohne Fehler/Warnungen, Config-Referenzen wie Paket J:
  92 gesamt, 66 eigene, 10 extern gelöst, 16 Vanilla-
  unaufgelöst als Warnung); byte-identisch zum Paket-J-Export bis
  auf ein Header-Zeichen im Spawn-Script (Encoding beim Lesen,
  kein Inhaltsunterschied). Leeres Spawn-Lua wird vom Gate weiter
  ehrlich blockiert (nichts geschrieben). Fund am Rande:
  `/api/export_db0` mit nicht existierendem Projekt legt das
  Projekt an und exportiert leer statt zu blockieren
  (bestehendes Verhalten, QA-Artefakt wieder entfernt) — als
  offener Punkt notiert, nicht in diesem Paket geändert.
- Konsole/Netzwerk: 0 Page-Errors; Responses ≥400 nur erwartete
  Textur-404 (Pillow) plus der absichtliche 400-Save-Test.
  Overview im Addon-Mount ehrlich 0 Quests/0 Dialoge (keine
  Basis-Configs in den Testdaten).

### Tests

`tests/test_paket_k_kind_nodes.py` (28 Tests): Schema/Pins pro
Art, Expr-Grammatik, Desired-Compiles (Kette, Provider-Wires,
terminal, ohne Vorgänger, Legacy leer), Validator (saubere Kette,
stale, leer/ungültig, Pin-nicht-an-Art, Dead-End-Warnungen,
Referenzen, Promzone 22/30 unverändert), Simulation
(Reihenfolge, blockierte Kette + Assume, Info-Gate/Produzent),
Persistenz (Save ohne Task-Section + Kanonisierung, ungültig
abgelehnt, Umwandeln entfernt alte LTX, Quest-Save unverändert),
Export-Gate, Frontend-Verdrahtung. Node-Suite
`tests/quest_wire_node_test.js` um 8 Kind-Checks erweitert
(20 gesamt): Pins, Normalisierung, Compile-through, Retract,
Provider-Wires, Hand-Token-Schutz, Expr-Edit-Resync,
compileWire-Ablehnung für Kind-Knoten.
Gesamtsuite: 471 → **499 grün** (1 env-gated Skip).

### Offene Punkte / nächster Schritt

Graph-Persistenz als Ganzes fehlt weiter (Kind-Knoten aus dem
Overrides-Store beim Laden wieder in den Graphen setzen, Wires
inkl. Provenienz) — das ist der nächste ehrliche Schritt, bevor
Kind-Knoten in echten Kampagnen dauerhaft leben. Condition-Ketten
über Condition-IN gibt es bewusst nicht (Condition hat keinen
Condition-IN-Pin; mehrere Gates = mehrere Gruppen im Ausdruck
oder Event-Kette). Gruppen weiter flach, Index-Vollständigkeit
braucht echte Installation, Textur-Atlas hier ohne Pillow nicht
prüfbar, `/api/export_db0` legt unbekannte Projekte still an.
Nächster Schritt: Playtest an Nils' Installation (Kind-Knoten +
Basis + Texturen) oder Graph-Persistenz.

## Paket L: Graph-Persistenz als Ganzes + Export-Projekt-Gate (20.12.2026, Nacht)

### Persistenz-Design (`backend/graph_persistence.py`, neu)

Der Graph als Ganzes wird jetzt projektbezogen persistiert statt
nur im Browser zu leben: `projects/<projekt>/autosave/
state_latest.json` trägt zusätzlich `graphs` mit Einträgen pro
`"<kind>:<graph_id>"` — `quest:<Kampagnen-Datei>`, `quest:custom`
(keine Kampagne gemountet/geladen) oder `dialog:<Dialog-ID>`.
Ein Eintrag (Schema v1) enthält alle Knoten inkl. `node_kind`,
`condition_expr`/`action_expr`, Positionen, Feldern und
`compiled_into`-Provenienz, alle typisierten Wires inkl.
Edge-`compiled`-Provenienz, Layout-Modus, Auswahl, Projekt und
Zeitstempel. Abgeleitete Node-`pins` werden nicht gespeichert
(werden beim Laden neu berechnet), Legacy-Wires migrieren beim
Speichern verlustfrei auf typisierte Pins (Paket H). API:
`GET /api/quests/graph?kind=&graph_id=` (liest von Platte, nicht
nur aus dem Speicher) und `POST /api/quests/graph` (projekt-
generations-geschützt wie andere Mutationen). Geschrieben wird
über den bestehenden Autosave-Pfad, jetzt atomar **mit**
`state_latest.bak`-Backup des vorherigen Stands. Rückwärts-
kompatibel: Zustände vor Paket L haben kein `graphs` und laden
unverändert (`found: false`); Kampagnen-/Dialog-Graphen aus den
gemounteten Configs werden nur durch einen persistierten Eintrag
derselben Identität im selben Projekt ersetzt, der Basis-Graph
(22 Knoten/30 Kanten) und Kampagnen sind unverändert gültig.

Frontend (`studio_pro_tabs.js`): Identität + Baseline-Logik —
Persistenz wird erst nach Laden/Restore scharf geschaltet, damit
das Öffnen einer Kampagne/eines Dialogs den gespeicherten Graphen
nie mit dem frischen überschreibt; danach speichert jede Änderung
(Render, Drag-Ende, Inspector-Edit, Undo/Redo-Restore) debounced
(500 ms) und signatur-geprüft, serialisiert gegen Überholer,
`sendBeacon` beim Tab-Schließen, Flush vor Graph-/Projektwechsel.
Projektwechsel verwirft den Canvas-Graphen des alten Projekts
(kein Persistieren ins neue), die QA-Harness persistiert nie.
Node-Rename zieht Wires + Provenienz mit (vorher dangling) und
lehnt doppelte IDs ab. Restore zeigt einen Toast mit Knotenarten/
Wires/Speicherzeit; ohne Kampagnen (Addon-Mount) kommt der
`quest:custom`-Graph nach Reload zurück statt leerer Canvas.

Korruption ist ehrlich statt still: strukturell kaputte Einträge
(doppelte/fehlende Node-IDs, dangling Wires, unbekannte
`node_kind`/Pins, inkompatible Pin-Paare, nicht-finite
Positionen, kaputte `compiled_into`-Provenienz, Übergröße,
Schema-/Identitäts-Mismatch, kaputtes State-JSON) liefern
`CORRUPT_GRAPH_STATE` (409) mit allen Problemen; die Datei bleibt
unangetastet, die UI meldet es und fällt auf den frischen Graphen
zurück — erst ein echter Edit ersetzt den Eintrag, dann mit
Warnung und `.bak`-Backup. Ungültige Payloads werden mit
`INVALID_GRAPH` (400) abgelehnt, nichts wird geschrieben.
Semantische Autor-Fehler (ungültige Condition-/Action-Expr,
Self-Loop) sind keine Korruption: sie round-trippen wörtlich und
der Validator flaggt sie weiter. Undo/Redo unbeschädigt:
Graph-History wie bisher, Restores persistieren den
wiederhergestellten Stand; Backend-Snapshots enthalten `graphs`.

### Export-Projekt-Gate (`/api/export_db0`)

Unbekannte Projekte werden nicht mehr still angelegt und leer
exportiert (Fund aus Paket K): kein `project.anomaly`-Manifest
und nicht das aktive Projekt → `PROJECT_NOT_FOUND` (404) mit
Grund und nächstem Schritt, kein Verzeichnis, kein Archiv;
`force=true` überstimmt Validierung, nicht dieses Gate.
Traversal-Namen sanitisieren auf unbekannte Projekte und werden
ebenso verweigert. Bestehende Nicht-Aktiv-Projekte exportieren
weiter ihren eigenen Autosave-Stand; das aktive Projekt darf vor
dem ersten Manifest-Save exportieren (First-Run-Default,
Manifest materialisiert beim Export). Frontend-Toast zeigt jetzt
die Fehlerursache (`error`) statt generischem „Export failed".

### Sichtprüfung (Reload-Beweis)

Headless Chromium (Playwright, SwiftShader), isolierte Studio-
Kopie in `/tmp` (Repo-Zustand unberührt), Testdaten-Mount
`new-levels-053` (0 Kampagnen/Dialoge), Server nur
127.0.0.1:8796, danach beendet. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-l/`.

- Graph gebaut (`custom_quest_1 → custom_condition_2 →
  custom_action_3 → custom_quest_4`, Event-Kette), debounced
  gespeichert (`dirty: false`), API-Summary 2 quest/1 condition/
  1 action, 3 Wires (`01`).
- **Reload:** Graph identisch wieder da — Knoten (Arten,
  Positionen, `cond_0`/`on_complete`-Tokens, `compiled_into`)
  und Wires byte-gleich zum Stand vor Reload, 4 DOM-Karten,
  Sidebar mit Kind-Labels, Condition-Inspector mit Provenienz,
  Validierung OK (0/0), Simulation feuert alle vier (`02`).
- Edit nach Restore (Disconnect Action→Quest) persistiert
  ebenfalls: nach zweitem Reload 2 Wires, compilierte Tokens
  retracted (`03`).
- Export-Gate über Browser-Session: unbekanntes Projekt →
  404 `PROJECT_NOT_FOUND` mit Grund, kein Verzeichnis angelegt.
  Direkte API ohne Session-Token ehrlich 401.
- 0 Page-Errors; Responses ≥400 nur Textur-404 (Pillow in der
  QA-Umgebung, wie Paket K, kein Code-Fund).

### Tests

`tests/test_paket_l_graph_persistence.py` (17 Tests): Kind-Ketten-
Roundtrip (Arten/Positionen/typisierte Wires/Provenienz, Pins
gestrippt, Validator sauber), Reload nach simuliertem Neustart +
`.bak`-Backup, Dialog-Graph + Legacy-Wire-Migration, ungültige
Expr als WIP-Roundtrip, Promzone-Basis 22 Knoten unverändert
(0 Fehler/0 Warnungen), Pre-Paket-L-Zustand, Korruption ehrlich
+ Datei unangetastet (Eintrag + JSON), Save-über-korrupt mit
Warnung/Backup, ungültige Payloads (dangling/doppelt/unbekannte
Art/Pin-Paar/NaN/Provenienz) schreiben nichts, Autosave-Payload-
Gate, Projekt-Isolation + Mismatch, Export-Gate (unbekannt,
`force`, Traversal, bestehendes Fremdprojekt mit eigenem Stand,
aktives Projekt ohne Manifest), Frontend-Verdrahtung.
`tests/test_export_security.py` an das neue Gate angepasst
(Traversal-Projekt verweigert + nichts angelegt, aktiver Export
mit bösem Archivnamen weiter contained). Gesamtsuite:
499 → **516 grün** (1 env-gated Skip).

### Offene Punkte / nächster Schritt

Kein UI zum Zurücksetzen eines persistierten Kampagnen-Graphen
auf den frischen Config-Stand (Eintrag in `state_latest.json`
entfernen geht, `.bak` liegt daneben); ein `quest:custom`-Graph
wird nur ohne Kampagnen automatisch wiederhergestellt (mit
gemounteter Basis lädt die erste Kampagne, Custom-Graph bleibt
gespeichert, aber ohne Auswahl-UI unerreichbar). Gruppen weiter
flach, Index-Vollständigkeit + Texturen brauchen Nils' echte
Installation. Nächster Schritt: Playtest an Nils' Installation
(Graph-Persistenz in echter Kampagne + Basis + Texturen) oder
Graph-Reset/Custom-Auswahl-UI.

## Paket M: Graph-Reset/Custom-Auswahl + Release-Readiness v0.2.0-alpha (20.12.2026, Nacht)

### Graph-Reset + Custom-Auswahl (offene Punkte aus Paket L)

**Reset Graph…** (Quest-Toolbar) setzt einen persistierten Graphen
ehrlich auf den frischen Config-Stand zurück, statt Hand-Editieren
von `state_latest.json` zu verlangen. Ablauf: ausstehende Edits
werden zuerst geflusht (sie gehören zum Reset und ins Backup), das
Backend meldet den Ist-Stand (gespeichert mit Knoten/Wires/Zeit,
korrupt mit Problemen, oder keiner), und genau das steht in der
Bestätigung — inkl. ehrlicher Grenze, dass nur dieser eine Graph
entfernt wird und individuell gespeicherte Quest-/Dialog-Edits
(Overrides-Store) unberührt bleiben. Erst `confirm: true` an
`POST /api/quests/graph/reset` (projekt-generations-geschützt wie
andere Mutationen) entfernt den Eintrag der aktiven Identität
(`quest:<Kampagne>`, `quest:custom`, `dialog:<ID>`) im aktiven
Projekt. Sicherheitsnetz doppelt: vorheriger Autosave-Stand bleibt
als `state_latest.bak`, Backend-Undo-Snapshot wird gepusht, und
Ctrl+Z direkt nach dem Reset stellt die Canvas wieder her und
persistiert sie erneut (Graph-History-Eintrag). Vor dem Entfernen
wird die Persistenz entwaffnet, damit kein debounced Save die alte
Canvas über den Reset resurrectet; geladen wird danach frisch aus
den Configs (Kampagne/Dialog) bzw. leer (Custom hat keinen
Config-Stand). Korrupte Einträge sind der Recovery-Fall: Reset
entfernt sie mit Warnung statt zu blockieren, die Korrupt-Meldung
beim Laden zeigt jetzt auf den Reset-Button. Ein Eintrag, der nur
auf Platte existiert (State-Datei nach Prozessstart geändert), wird
ebenfalls gefunden; eine als Ganzes unlesbare State-Datei wird
ehrlich verweigert und unberührt gelassen (`.bak` hält den
Vorstand). Kein gespeicherter Graph = ehrliches No-op
(`reset: false`, nichts geschrieben), die UI lädt nur frisch.
Ohne Bestätigung (`CONFIRM_REQUIRED`), mit ungültiger Identität
oder fremdem Projekt wird nichts angefasst.

**Custom-Graph-Auswahl:** `quest:custom` ist jetzt ein echter
Eintrag („Custom graph (your own nodes, no campaign)“) in der
Kampagnen-Auswahl — mit gemounteter Basis war er gespeichert, aber
unerreichbar, weil nur Kampagnen gelistet waren und die erste
auto-lud. Auswahl lädt/restored den Custom-Graphen (oder leere
Canvas), Kampagnenwechsel flusht vorher wie bisher, die Auswahl
zeigt immer die geladene Identität. Ohne Kampagnen steht der
Custom-Eintrag aktiv daneben statt deaktivierter Leer-Auswahl,
plus deaktiviertem Hinweis, warum keine Kampagnen da sind; leerer
Custom-Graph hat einen eigenen Leerzustand statt „No campaign
loaded“.

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte
Studio-Kopie in `/tmp` (Repo-Zustand unberührt), Testdaten-Mount
`new-levels-053` (0 Kampagnen/Dialoge), Server nur
127.0.0.1:8797, danach beendet. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-m/`.

- Auswahl zeigt Custom aktiv + deaktivierten Keine-Kampagnen-
  Hinweis, ehrlicher Leerzustand, Reset-Button in der Toolbar
  (`01`). Quest+Condition gebaut, debounced gespeichert
  (API-Summary 1 quest/1 condition, `dirty: false`, `02`), nach
  Reload identisch restored, Auswahl weiter `custom` (`03`).
- Reset-Modal nennt Ist-Stand (2 Knoten, 0 Wires, Speicherzeit,
  Projekt), Umfang und Sicherheitsnetz (`04`); Cancel lässt alles
  unberührt. Confirm → Canvas leer, API `found: false`, `.bak`
  enthält den entfernten Graphen (`05`). Ctrl+Z stellt beide
  Knoten wieder her und re-persistiert (API `found: true`, `06`).
  Zweiter Reset + Reload bleibt leer — kein Resurrect (`07`).
  Handbook mit korrigierten Tab-Labels (`08`).
- 0 Page-Errors, 0 Responses ≥400. Grenze ehrlich: ohne
  Basis-Configs ist hier nur der Custom-Pfad im Browser prüfbar;
  Kampagnen-/Dialog-Reset ist unit-getestet und braucht den
  Playtest an Nils' Installation (siehe Blocker).

### Tests

`tests/test_paket_m_graph_reset.py` (12 Tests): Confirm-Pflicht
(fehlend/false/String, nichts entfernt, kein Undo verbraucht),
Reset entfernt nur das Ziel (Custom-Graph + `quest_edits` bleiben,
`.bak` mit entferntem Graphen, Backend-Undo stellt wieder her),
No-op ohne Eintrag (keine Datei erfunden), korrupter Eintrag als
Recovery (Warnung, danach sauber `found: false`), Disk-only-
Eintrag, korrupte State-Datei verweigert + unberührt, ungültige
Identität/Projekt-Guard, Custom+Kampagne koexistieren, Dialog-
Reset, Frontend-Verdrahtung (Button/Modal/Endpoint/`confirm: true`,
Custom-Option, Persistenz-Entwaffnung vor POST + Fresh- statt
Restore-Laden). Gesamtsuite: 516 → **528 grün** (1 env-gated Skip).

### Release-Readiness-Audit v0.2.0-alpha

Geprüft gegen Ist-Stand (95 Commits seit Tag `v0.1.1-alpha`, kein
Push/Tag in diesem Paket, Versions-Strings bewusst **nicht**
gebumpet — das ist Release-Zeit, sonst zeigen README-Downloads auf
nicht existierende Assets):

- **README/INSTALL/Handbook:** Sichtbare Tab-Leiste ist
  1 Story/Quest, 2 3D World, 3 OGF, 4 db0 Export, 5 Handbook
  (Segment-Nav benennt interne IDs um — interne Nummerierung in
  Doku wäre falsch). README nennt jetzt diese Labels, trennt
  ehrlich „Download = v0.1.1-alpha“ von „Unreleased-Entwicklung“
  und kennzeichnet Particle/Shader/LTX-Panels als Previews mit
  teils fehlenden Backends. Handbook: falsche Tab-Verweise,
  unbelegte „120 Maps“/„< 2 ms“ und F5-Verwechslung (Play Here
  vs. Play-in-Engine) korrigiert, Reset/Custom dokumentiert.
  INSTALL war bereits ehrlich (zeigt auf README).
- **CHANGELOG:** hatte keinen Unreleased-Stand; neue Sektion
  `[Unreleased]` fasst Sicherheit, Graph (Pins/Kind-Knoten/
  Validierung/Simulation/Index/Persistenz/Reset/Custom), Export-
  Gate, Shared History, Promzone-Showcase und Offline-Vendor
  zusammen, ohne Release zu behaupten.
- **Version-Strings:** konsistent `v0.1.1-alpha` (UI, Backend,
  `sdk_version`, Builder, Release-Gate, pyproject `0.1.1a0`);
  einziger Ausreißer `launch_anomaly_studio.sh` (`v0.1.0-alpha`)
  korrigiert. Bump-Liste für v0.2.0-alpha steht unten.
- **CI:** Linux/Windows × Python 3.10–3.12, Compile, Pillow für
  Textur-Tests, Frontend-Syntax inkl. Inline-Script, schmale Ruff
  — solide. Neu: statisches Release-Gate in CI. Es war lokal
  **rot** (Emoji/Symbole im Frontend gegen die eigene Gate-Regel);
  durch Text-Marker ersetzt, Gate jetzt grün (132 getrackte
  Dateien). Kein Release-Workflow: Archivbau bleibt manuell.
- **LICENSE/NOTICE/CREDITS:** MIT vorhanden und konsistent,
  NOTICE mit Fan-Tool-/Nicht-Affiliation, Credits für Three.js
  (vendored, MIT-Text + Hashes), lupa, PyGObject, Pillow. Keine
  Spieldaten im Repo (Gate prüft Asset-Endungen/Symlinks).
- **Release-Builder:** packt nur Git-getrackte Dateien +
  Launcher/Runtime, saubere Default-Settings, deterministisch.
  Verify-Pflichtlisten kannten neue Module nicht; ergänzt um
  `graph_persistence`, `quest_pin_schema`, `config_index_service`,
  `studio_quest_wire.js`, `payload_decode.js`, Vendor-LICENSE,
  `LICENSE`, `NOTICE` (sonst wäre ein nicht startfähiges Archiv
  „verifiziert“ durchgegangen).

### Offene Blocker für v0.2.0-alpha (ehrlich, Go/No-Go)

**No-Go für Tag/Release heute; Go für Release-Vorbereitung nach
Playtest.** Code, Tests und Doku sind bereit, aber:

1. **Playtest an Nils' echter Anomaly-Installation** (hier nur
   Addon-Testdaten, 0 Kampagnen/Dialoge): Kampagnen-Graph
   persistieren + Reset auf frischen Config-Stand, Dialog-Reset,
   Custom neben echter Kampagne, Texturen mit Pillow,
   Index-Vollständigkeit gegen echte Configs, Promzone-Basis
   in-game, Export in MO2/Spiel installieren und laden.
2. **Versions-Bump an allen Stellen** (UI-Titel/Badge/Handbook,
   Backend-Strings + `sdk_version`, `cli/build_releases.py`
   VERSION + Asset-Namen, Release-Gate-Assert, pyproject
   `0.2.0a0`, README-Titel/Download-Links, DISCLAIMER, CHANGELOG
   Unreleased → `[v0.2.0-alpha]` mit Datum).
3. **Archive bauen + verifizieren:** Windows braucht
   `AnomalyStudio.exe` + `tools/win_runtime/` (gitignored, nur auf
   Nils' Maschine), Linux den gcc-Launcher; danach
   `cli/build_releases.py` (inkl. Verify) und
   `cli/release_gate_check.py --full-qa` gegen eine isolierte
   Instanz. Hier nicht baubar/prüfbar.
4. **CI auf GitHub grün** (Branch pushen/PR): lokal nur
   Python 3.12/Linux verifiziert, Windows-/3.10/3.11-Matrix nicht.
5. **Scope-Entscheidung für Release-Notes:** Particle-/Shader-/
   Landscape-Previews (`FEATURE_UNAVAILABLE`) entweder verstecken
   oder — wie jetzt in README — ehrlich als Preview kennzeichnen.

Nicht blocker für eine Alpha: flache Gruppen, Functor-Gates nur
markiert statt evaluiert, RU experimentell. Nächster Schritt:
Playtest an Nils' Installation (Blocker 1), danach Bump + Build
(Blocker 2–4) in einem Release-Paket.

## Paket N: Gruppen-Tiefe + Preview-Scope + Robustheit (20.12.2026, Nacht)

### Gruppen: Multi-Select + persistierte Sichtbarkeit/Sperre

Gruppen waren flach (nur `group`-String pro Objekt, Einzel-
Zuweisung, Sichtbarkeit nur als flüchtiger Layer-Filter). Jetzt:

- **Multi-Select-Zuweisung:** Die Placed-Objects-Liste ist eine
  echte Mehrfachauswahl (Ctrl/Cmd- bzw. Shift-Klick, Primär-
  auswahl = zuletzt hinzugefügtes Objekt für den Inspektor).
  `Set Group (N)` ruft die neue Backend-Op `group_assign`:
  atomar (alle IDs existieren, gleiches Level, keine gesperrte
  Quell-/Zielgruppe — sonst wird die ganze Zuweisung mit Grund
  verweigert und nichts geändert), ein Undo-Schritt, Cap 1.000
  IDs. Move/Rotate/Delete/Inspektor/Gizmo verweigern ehrlich bei
  Mehrfachauswahl statt still nur das Primärobjekt zu treffen.
- **Persistierte Sichtbarkeit/Sperre pro Level+Gruppe:**
  `placed_group_state` im Projekt-Autosave
  (`{level: {group: {visible, locked}}}`, nur Nicht-Defaults
  gespeichert, auch „ungrouped“ kann Zustand tragen). Neue Op
  `group_state` (nur Gruppen mit Objekten auf dem Level, bool-
  validiert, Caps 256 Level × 512 Gruppen, undo-fähig). UI:
  Gruppe im Gruppenfilter wählen, dann „Hide group in 3D“ /
  „Lock group“; ohne Gruppenwahl sind die Checkboxen deaktiviert
  und der Grund steht daneben. Versteckte Gruppen verlassen den
  3D-Viewport (bleiben in Liste + Export, `[hidden]`/`[locked]`-
  Marker in Liste/Filter/Optgroup, graue Ringe bei Lock, kein
  Gizmo bei Lock/Multi).
- **Lock wird im Backend erzwungen**, nicht nur in der UI:
  Move/Rotate/Update (inkl. Umbenennen + Reassign), Delete,
  Clear (mit Anzahl + Gruppennamen), Place in gesperrte Gruppe
  und `group_assign` aus/in gesperrte Gruppen antworten
  `GROUP_LOCKED` ohne Mutation und ohne Undo-Verbrauch;
  Entsperren geht immer, No-op-Updates bleiben ehrlich ok.
  Überall steht dabei: Editor-only, Objekte exportieren weiter.
  Promzone-Rebuild (Clear + Place) propagiert einen Lock-Fehler
  ehrlich statt halb zu bauen.
- **State-Hygiene:** Gruppen-State wird beim Laden eintragsweise
  sanitisiert (kaputte Einträge fallen auf Defaults, kein
  Quarantäne des ganzen Autosaves), leere Gruppen werden
  geprunt (kein Auferstehen alter Flags bei Namenswiederver-
  wendung), Pre-Paket-N-States laden unverändert, fehlende
  State-Keys leaken nicht mehr vom Vorprojekt (Objekte/Edits/
  Graphen/Gruppen-State resetten auf leer). Autosave-Payloads
  validieren Gruppen-State strikt und cappen `placed_objects`
  (10.000) sowie `graphs` (512 Einträge).

Grenzen ehrlich: Gruppen bleiben flach (keine Hierarchie, kein
Gruppen-Transform/Multi-Move), Lock schützt nicht vor Undo/Redo
oder Hand-Editieren der State-Datei, und die Autosave-Payload
kann Objekte weiterhin als Ganzes ersetzen (State-Sync, kein
Editor-Pfad).

### Preview-Panels: Inventar + Scope-Empfehlung für v0.2

Inventar aller Preview-/503-Flächen (UI + Backend-Routen):

| Fläche | Backend | Stand nach Paket N |
|---|---|---|
| Tab 1 Quest/Dialog, Tab 2 3D/Eden/Zone Director, Tab 3 OGF, Tab 4 Export, Tab 5 Handbook | vorhanden | echt, sichtbar (Core) |
| AI-Nodes-Layer (Z) | `level.ai` lesen | echt, jetzt als „view only“ beschriftet |
| Smart-Terrain/Waypoints, Spawn-Katalog (Map-Buttons) | vorhanden | echt (Listen/Counts) |
| LTX-Editor (Lab, versteckt) | lesen/speichern echt | hartcodierte „1.148“-Zahl entfernt, echte Trefferzahl + Leerzustand; Export-Weg der gespeicherten Dateien braucht Playtest |
| Particle-Tab (Lab, versteckt) | kein Katalog im Repo (`particles_index.json` fehlt), Save = lokale JSON-Notiz | „2D approximation“, erfundene „37 Kategorien/2.370 Effekte“ + „Live WebGL“ entfernt, Leerzustand ohne Katalog, Save als „local only, kein In-Game-Effekt“ beschriftet, Canvas ohne Effekt leer |
| Shader/PPE/SDK07-Tab (Lab, versteckt) | Overview nur mit Index-Datei (fehlt im Repo), Inspect/Validate/Compile 503 | Preview-Badge + Warnhinweis, erfundene Counts (397/325) entfernt, Controls bei 503 deaktiviert, Validator-Button deaktiviert |
| Landscape-Drawer + 5-Layer-Patcher | 503 (`landscape`, `level_5layer_patcher`) | war schon ehrlich deaktiviert, bleibt |
| xrAI-NavMesh-Builder, ActorEditor-OGF-Patch, DDS/THM-Pipeline, PPE/.xr-Compiler | 503 | waren schon deaktiviert, bleiben |
| „Bake Static 3D Prop + CFORM“ | 503 (`static_prop_placer`) | **Fund:** war aktiv und versprach Backen; jetzt deaktiviert + beschriftet wie die anderen |
| Nur Backend-503, keine UI | `hom_snd_env`, `all_spawn_compiler` (Inspect ist echt), `alao_lua_optimizer`, NavMesh-Edit/Verify | ehrliche 503-Antworten, keine Fake-Erfolge |
| Service-nicht-geladen-503 | Smart-Terrain/Item-Cloner/Grass/Typechecker/Presets (Module im Repo) | nur bei Import-Fehler, ehrlich |

**Empfehlung v0.2 (Entscheidung Nils, nichts gelöscht):**
Drin/sichtbar: Core-Tabs 1–5 wie jetzt. LTX-Editor im Lab
versteckt lassen, bis der Export-Weg im Playtest bewiesen ist.
Raus aus der sichtbaren UI (Code behalten): Particle- und
SDK07-Tabs, Landscape-Drawer und alle deaktivierten 503-Buttons
— sie sind ehrlich beschriftet, kosten aber Vertrauen und
Support-Fragen; als versteckte Lab-Flächen schaden sie nicht.
Damit ist Blocker 5 aus Paket M entscheidungsreif: Scope =
Core + ehrlich verstecktes Lab.

### Robustheit: Fuzz/Stress auf neue APIs

- **Graph-Validierung war quadratisch:** Ein Eintrag mit 2.000
  Knoten × 200 `compiled_into`-Records auf fehlende Knoten hing
  > 10 s (Rescan aller Knoten pro Record + unbegrenzte
  Problemliste). Jetzt O(1)-Set-Lookups, Cap 512 Records/Knoten,
  Token-/Label-Caps, Problemliste bei 100 gedeckelt (mit
  Weglass-Vermerk): derselbe Fuzz läuft in ~0,13 s.
  `selected_id` als Liste crashte mit unhashable TypeError;
  falsche Typen (Kind/Label/Graph-ID mit Whitespace) werden
  jetzt als Probleme gemeldet statt zu crashen.
- **Config-Index:** Referenz-Sets (Info/Dialog/Squad/Give-Task),
  Sektionstabelle, Parents pro Sektion und die Skipped-Liste
  waren unbegrenzt. Jetzt Caps (500k Sektionen/Refs, 64 Parents,
  1.000 gespeicherte Skipped-Namen bei exakter Zählung); jeder
  Cap-Treffer steht in `cap_reasons` und stuft die
  Vollständigkeit ehrlich herab. Nicht-Text-Einträge und kaputte
  VFS-Einträge (Größe kein Int, negative Größe, Nicht-Bytes)
  werden übersprungen statt zu crashen.
- **Persistenz/Gruppen:** siehe State-Hygiene oben; dazu
  Fuzz-Payloads für Graph-Reset/Save (falsche Typen, String-
  Confirm, Überlängen) und `group_assign`/`group_state`
  (fehlende/fremde IDs, Über-Cap, Nicht-Bool) — alles ehrliche
  Fehler ohne Mutation.

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte Studio-
Kopie in `/tmp` (Repo-Zustand unberührt), Testdaten-Mount
`new-levels-053`, Server nur 127.0.0.1:8798, danach beendet.
Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-n/`.

- 3 Objekte platziert, 2 per Listen-Multi-Select gewählt
  („Set Group (2)“, Auswahl-Label ehrlich), Gruppe `Base`
  zugewiesen (`01`).
- Filter `Base` → Hide: 3D-Kinder 3 → 1, Liste zeigt
  `[hidden]`; Lock: Move/Delete verweigert mit Toast, Positionen
  unverändert, Konsole loggt „editor-only, still exported“ (`02`).
- **Reload:** Gruppen-State restored (`Base (2) [hidden]
  [locked]` im Filter, weiter 1 3D-Kind) (`03`); Unlock/Unhide
  über die Checkboxen → State leer, 3 3D-Kinder.
- Particle-Tab: „no catalog in this build“, Save „local only“,
  Preview-Notiz (`04`). SDK07: Preview-Badge, alle Controls
  deaktiviert, ehrlicher 503-Text (`05`). Landscape-Drawer
  deaktiviert mit Grund (`06`); Static-Prop/NavMesh/5-Layer-
  Buttons deaktiviert (API-Check im QA-Ergebnis).
- 0 Page-Errors; Responses ≥400 nur Textur-404 (Pillow fehlt in
  der QA-Umgebung, wie Paket K/L) und der erwartete SDK07-503.

### Tests

`tests/test_paket_n_groups_preview_robust.py` (17 Tests):
Multi-Assign atomar + Undo/Redo + No-op, Batch-Verweigerung
(fehlend/fremdes Level/leer/falscher Typ/Über-Cap) ohne
Mutation, Hide/Lock persistiert + Reload + Level-Unabhängigkeit
+ Default-Entfernung, Lock verweigert Move/Rotate/Update/
Delete/Clear/Place/Assign ohne Mutation/Undo, Gruppen-State-
Validierung + Pruning + Ungrouped, korrupter Gruppen-State wird
sanitisiert/geprunt, Autosave-Payload-Gate, Preview-Wiring
(keine Fake-Claims, deaktivierte 503-Buttons), Graph-Fuzz
(unhashable/falsche Typen, compiled_into-Explosion gebunden,
Reset/Save-Fuzz), Config-Index-Fuzz (Nicht-Text, Cap-Herab-
stufung, Skipped-Zählung, VFS-Guards), Node-Suite inkl. neuer
Gruppen-State-Helfer. Gesamtsuite: 528 → **545 grün**
(1 env-gated Skip).

### Offene Punkte / nächster Schritt

Gruppen-Hierarchie und Multi-Move/Transform bewusst nicht
gebaut (flach bleibt, aber jetzt mit Tiefe bei Auswahl/
Sichtbarkeit/Sperre). Preview-Scope ist entscheidungsreif,
aber die Entscheidung (Lab versteckt lassen vs. 503-Buttons aus
der UI nehmen) liegt bei Nils. Index-Vollständigkeit, LTX-
Export-Weg und Texturen brauchen weiter die echte Installation.
Nächster Schritt unverändert: Playtest an Nils' Installation
(Blocker 1 aus Paket M), danach Release-Paket (Bump + Build).

## Paket O: Positions-Quantisierung + Ladezeit + Doku-Konsistenz (20.12.2026, Nacht)

### Entscheidung: Block-Quantisierung statt globalem Int16-Raster

Offen aus Paket F: Positionen Float32 (Geom 54,1 MB + CFORM
25,8 MB Promzone), Int16 gegen die Level-BBox = −40 MB bei
~1,8 cm Schrittweite. Vermessen auf allen fünf New-Levels-Leveln
(echte Payloads, Simulation vor dem Bau):

- **Globales Uint16-Raster verworfen:** Schrittweite 16,5–20,8 mm
  (poselok_ug am größten), Fehler bis ~10 mm/Achse. Picking,
  Terrain-Snap und Platzierung lesen genau diese Oberflächen —
  1 cm Versatz ist für einen Editor mit 0,5-m-Grid-Snap zwar
  unsichtbar, aber als Fundament unnötig ungenau.
- **Per-Draw (Geom) verworfen:** mittlere Schrittweite 0,34 mm,
  aber map-überspannende Foliage-Draws bis 16,4 mm; CFORM hat
  gar keine Partition (Sektoren sind in allen fünf Leveln  durchgehend 0).
- **Große feste Blöcke verworfen:** Vertex-Reihenfolge ist nach
  Textur gruppiert, nicht räumlich — Blöcke ab 1.024 Verts sind
  kaum besser als global.
- **24-Bit global verworfen:** Fehler 0,04 mm, aber nur −20 MB
  (Promzone) bei höherer Decode-Arbeit.
- **Gebaut: Uint16 pro 64-Vertex-Block** gegen Block-Origin/
  Scale (24-B-Parameter-Tabelle pro Block). Blöcke, deren
  Schrittweite 2 mm überschreiten würde (Ausdehnung > 131 m)
  oder die eine nicht-endliche Koordinate enthalten, werden roh
  als Float32 gespeichert (Scale-Marker −1,−1,−1) — die
  Fehlergrenze gilt damit für **jeden** Vertex: **≤ 1 mm/Achse**
  (Simulation: max. 0,88–1,00 mm auf allen fünf Leveln, Roh-
  Blöcke 0–9,9 % der Verts). Dekodiert wird im Frontend zurück
  nach Float32; Picking/Snap/Platzierung sehen dieselben
  Oberflächen wie vorher, versetzt um höchstens 1 mm.

### Format GEO4/CFR3 + Fallbacks

**GEO4** (Magic `0x344F4547`, Flag Bit 1) = GEO3-Layout mit
Positions-Parameter-Tabelle + Blockdaten statt Float32-
Positionen; **CFR3** (Magic `0x33524643`) analog nach dem
60-B-Header. Neuer C-Packer `pack_positions_u16_blocks` in
`fast_cform.c` (`.so` neu gebaut und committet wie in Paket F).
Generationen: GEO4/CFR3 (beide Packer-Sätze), GEO3/CFR2 (nur
Paket-F-Packer, z. B. alte `fast_cform.dll` — Windows-DLL ist
weiter nicht neu gebaut), GEO2/CFRM (keine Packer).
`payload_decode.js` dekodiert alle drei Generationen per Magic,
validiert Block-Tabelle (Origin endlich, Scale 0–0,1 m oder
Roh-Marker) und alle Längen vor dem ersten Typed-Array-View;
korrupte Tabellen/fehlendes Flag/Trunkierung werfen wie bisher
einen klaren Fehler statt Müll zu rendern.

| Größe (Promzone) | GEO3/CFR2 | GEO4/CFR3 |
|---|---:|---:|
| Geometrie-Payload | 124.558.538 B | **100.607.762 B** (−19 %) |
| CFORM-Payload | 92.006.560 B | **80.879.932 B** (−12 %) |
| Geom + CFORM | 216,6 MB | **181,5 MB** (−16 %) |
| Geom + CFORM, alle 5 Level | 680,7 MB | **569,2 MB** (−111,5 MB) |
| CFORM-Cache alle 5 Level | 282 MB (> 256-MB-Budget, Thrash) | **248 MB (passt)** |
| Decode im Browser (SwiftShader) | Geom 86 ms / CFORM 31 ms (Paket F) | Geom 162 ms / CFORM 27 ms |

Ehrlich: Die Positions-Dekodierung kostet im Browser ~70 ms
extra (4,5 Mio. Verts Promzone); gespart werden 35 MB Transfer
+ Cache-RAM pro Level-Wechsel und das Cache-Thrashing beim
Touren durch alle fünf Level. GPU-Upload bleibt Float32.

CFORM-Indizes (44,8 MB Promzone) bleiben Uint32: Delta/Varint
wäre gemessen ~13,7 MB, kostet aber Decode + Index-Validierung
im Browser — als nächster Kandidat dokumentiert, nicht gebaut.

### Ladezeit kalt/warm, alle fünf Level (diese VM, isolierte Kopie)

Methode: sequenzielle Requests wie das Frontend (CFORM, Geom,
AI, Spawns, Splat, Atlas-Seiten), Server nur 127.0.0.1.
Kalt = frischer Server + geleerter Mount-/Textur-Cache,
warm = gleicher Server danach. Frontend lädt CFORM/Geom/AI/
Spawns parallel, Atlas/Splat asynchron danach — die Summen
sind also Obergrenzen, keine gefühlte Ladezeit.

| Level | Bytes vorher → nachher | kalt vorher → nachher | warm vorher → nachher |
|---|---:|---:|---:|
| bunker_a1 | 11,7 → 9,6 MB | 1,76 → 1,70 s | 0,20 → 0,12 s |
| collaider | 87,4 → 73,4 MB | 17,95 → 18,21 s | 0,50 → 0,17 s |
| grimwood | 94,7 → 79,1 MB | 7,11 → 5,79 s | 0,28 → 0,19 s |
| poselok_ug | 301,7 → 257,0 MB | 20,83 → 20,54 s | 1,27 → 0,43 s |
| promzona | 227,0 → 192,0 MB | 14,36 → 12,36 s | 1,08 → 0,25 s |

Engpässe ehrlich benannt: **Kalt** dominieren Erst-
Materialisierung der Texturen/Level-Dateien aus den `.db0`
(collaider-Atlas 2 Seiten ≈ 16 s, weil dort die Texturen
wirklich im Paket liegen; promzona-Atlas ≈ 4,4 s, viele
Basis-Texturen fehlen), Splat-Build 1,7–1,9 s, CFORM-Build
inkl. Mount (poselok_ug ≈ 6 s, promzona ≈ 4,6–6,6 s,
Messrauschen), erster Spawn-Parse ≈ 0,9 s. Die Quantisierung
ändert kalt nichts Wesentliches. **Warm** war der Engpass
Transfer + Cache-Eviction (CFORM aller fünf Level passte
nicht ins 256-MB-Budget → Rebuilds 0,63–0,95 s); nachher
0,12–0,43 s sequenziell serverseitig, dazu Browser-Decode
(s. o.) und GPU-Upload.

**Fund + Fix (Ladezeit):** Addon-only-Installationen ohne
`db/configs` (genau der New-Levels-Test-Mount) bekamen nie
einen Mount-Versions-Marker — `ensure_core_configs_mounted`
kehrte vorher zurück. `_mount_is_current()` blieb für immer
False, also extrahierte und byte-verglich **jeder**
`ensure_vfs_file`-/`ensure_vfs_level`-Zugriff bereits
materialisierte Dateien erneut (Atlas-Wiederhol-Build
collaider Seite 0: 4,7 s im Profil, davon 2,4 s Re-Extract
von 207 Texturen). Jetzt wird der Marker auch ohne Core-
Archive geschrieben (`core_archives: false`, damit ein
veraltetes `system.ltx` einer Vorinstallation nicht als
gemountete Core-Configs zählt); Wiederhol-Build danach
1,70 s + 1,07 s für beide collaider-Seiten. Auf Nils'
Vollinstallation (mit `db/configs`) ändert sich nichts.
Verworfen: PNG-`compress_level` senken spart ~0,1 s pro
Atlas/Splat bei +15 % Dateigröße — lohnt nicht.

### Doku-Konsistenz

Geprüft: `docs/AUDIT.md`, README, Handbook (Tab 5),
CHANGELOG, INSTALL, `docs/promzone-base.md`, Server-Docstring,
UI-Header. Gefunden + korrigiert:

- **Hartcodierte Fake-Counts in der UI:** „Levels (34)“ (mit
  Addon-Leveln sind es 39) und „OGF 3D Models (12,186)“ standen
  fest im Header und wurden nie aktualisiert — Zahlen entfernt
  (EN/RU), die Listen selbst zeigen die echten Einträge.
- **Handbook:** „all 103 loadscreen strings (ls_tip_1 to
  ls_tip_100)“ widersprach sich selbst und hängt an den
  gemounteten Configs — jetzt ohne erfundene Zahl, mit Verweis
  aufs echte Badge. Gleicher Fix in der Tips-Panel-Beschreibung.
- **CHANGELOG:** Unreleased-Sektion kannte die ganze
  Performance-Arbeit (Paket D/E/F) nicht — neue Sektion
  „Performance & level loading“ inkl. GEO4/CFR3 und
  Fehlergrenze. README-Unreleased-Absatz entsprechend ergänzt.
- **Server-Docstring:** veraltete Zählungen (34 Level, 4.093
  Spawns, 1.148 LTX, 12.186 OGF) durch installationsabhängige
  Formulierung ersetzt.
- AUDIT-Kopf: Stand-Zeile nennt jetzt die Fortsetzung in den
  Paketen A–O auf `refactor/phase1-6-hardening` (historische
  Abschnitte unverändert). INSTALL/DISCLAIMER/promzone-base
  waren konsistent (v0.1.1-Download vs. Unreleased getrennt).

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte
Studio-Kopie außerhalb des Repos, Testdaten-Mount
`new-levels-053`, Server nur 127.0.0.1:8799, danach beendet.
Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-o/`.

- Promzona lädt mit GEO4/CFR3 (`geomPosPacked/cformPosPacked:
  true`, Roh-Blöcke 3.661/2.500 wie simuliert, Bytes exakt wie
  in der Messung), 3.736,0k Tris, Overview + Bahnhof texturiert
  (`01`/`02`): keine Löcher, keine Risse, keine Farbverschiebung
  gegenüber Paket F. „Levels“-Header ohne Fake-Zahl.
- Objekt am Bahnhof platziert (y=30 eingegeben → auf
  CFORM-Oberfläche y=−13,587 gesetzt), Snap-to-Ground danach
  stabil bei −13,587 (`03`, Lauf 1), Cleanup gelöscht.
- 0 Page-Errors. Responses ≥400 nur Atlas/Splat-404 des
  ersten Laufs (Server-Python ohne Pillow, wie Paket K/L/N);
  zweiter Lauf mit Pillow texturiert. Grenze ehrlich:
  SwiftShader-Software-Rendering, keine FPS-Aussage für die
  5600G-APU; Basis-Texturen fehlen im Test-Mount weiterhin.

### Tests

`tests/test_paket_o_positions.py` (10 Tests): Block-Packer
(Roh-Marker für breite/NaN-Blöcke, 1-mm-Grenze per
Python-Decode, flacher Block, Einzel-Vertex, Packer-fehlt →
None, Fehlerbudget-Konstanten), GEO4/CFR3-Header/Flags/Größen,
Fallback-Generationen GEO3/CFR2 + GEO2/CFRM, Python-Encode →
Node-Decode-Roundtrip inkl. NaN-Exaktheit und korrupter
Block-Tabelle/Flag/Trunkierung (`payload_decode_node_test.js`
erweitert), Frontend-Verdrahtung, Addon-Mount-Marker
(Extrakt-Zähler: zweiter Zugriff ist Fast-Path).
`tests/fast_cform_test.c`: NULL/NaN/Kapazität-Guards des neuen
Packers unter ASan/UBSan. Paket-F-Tests pinnen jetzt explizit
die GEO3/CFR2-Generation. Gesamtsuite: 545 → **555 grün**
(1 env-gated Skip; zwei Last-Flakes unter parallelem
SwiftShader — Parallel-Stress-Connection-Reset und
Parser-Cap-Timing 6,2 s > 5 s — einzeln und im
Wiederholungslauf grün, Muster wie Paket D).

### Offene Punkte / nächster Schritt

`fast_cform.dll` (Windows) neu bauen, damit auch dort
GEO4/CFR3 statt GEO3/CFR2 serviert wird (Release-Paket).
CFORM-Index-Varint (−31 MB Promzone gemessen) als nächster
Payload-Kandidat mit Decode-/Validierungs-Kosten ehrlich
abwägen. Kalt-Ladezeit bleibt Mount-/Atlas-IO; ein
Textur-Materialisierungs-Fortschritt im UI wäre ehrlicher als
jede weitere Format-Kompression. Nächster Schritt unverändert:
Playtest an Nils' Installation (Blocker 1 aus Paket M —
dort auch Ladezeit/FPS auf der 5600G und Bild mit
Basis-Texturen), danach Release-Paket (Bump + Build + DLL).

## Paket P: CFORM-Index-Varint (CFR4) + Kaltstart + Gesamt-Regression (20.12.2026, Nacht)

### Entscheidung: Tri-Delta-Varint gebaut (verlustfrei)

Offen aus Paket O: CFORM-Indizes 44,8 MB (Promzone, Uint32),
Varint-Schätzung ~13,7 MB. Vor dem Bau auf allen fünf
New-Levels-Leveln vermessen (echte CFR3-Payloads) und die
JS-Decode-Kosten in Node auf dem echten Promzone-Indexstrom
gebencht (Best-of-5, inkl. Bereichsvalidierung jedes Index):

| Schema | Promzone-Indizes | Decode (Node) |
|---|---:|---:|
| Uint32 roh (CFR3) | 44,83 MB | View, ~0 ms (Kopie 20–23 ms) |
| Stream-Delta zigzag/LEB128 | 13,67 MB | ~127 ms |
| **Tri-Delta (gebaut)** | **13,48 MB** | **~104 ms** |
| Block-lokal Uint16 (512 Tris) | 23,76 MB | — (verworfen) |
| zlib-6 auf Rohindizes (Referenz) | 13,96 MB | — (kein HTTP-gzip im Server) |

Tri-Delta: pro Kategorie (Prädiktor-Reset an jeder der 6
Kategoriegrenzen) `d0 = i0 − prev_i0`, `d1 = i1 − i0`,
`d2 = i2 − i0`, zigzag + unsigned LEB128. Verlustfrei — der
Decoder stellt die exakten Uint32-Indizes wieder her (am echten
Promzone-Strom bytegenau verifiziert), Sichtprüfung/Picking/Snap
sehen also dieselben Oberflächen; der Preis ist ~104 ms Decode
statt Zero-Copy-View, der Gewinn 31,4 MB weniger Payload und
Cache-RAM pro Level.

**CFR4** (Magic `0x34524643`) = CFR3-Layout, aber statt
Uint32-Indizes: Uint32-Sektionslänge + Varint-Strom + Padding
auf 2-Byte-Grenze vor Materialien/Sektoren. Neuer C-Packer
`pack_indices_delta_varint` in `fast_cform.c` (`.so` neu gebaut
und committet wie Paket F/O; Windows-DLL weiter nicht neu
gebaut). Generationen: CFR4 (alle Packer), CFR3 (kein
Varint-Packer, z. B. alte DLL), CFR2, CFRM — `payload_decode.js`
dekodiert alle per Magic, validiert Sektionslänge
(3–15 B/Index), Varint-Länge (≤ 5 B), jeden Index in
`[0, verts)` und exaktes Stromende; Korruption wirft einen
klaren Fehler statt Müll zu rendern. Lehnt der Packer ab
(Index ≥ Verts, Kategorie-Summe ≠ Faces), serviert der Encoder
ehrlich CFR3 mit Warnung statt eines Streams, den der Decoder
ablehnen würde.

| CFORM-Payload | CFR3 | CFR4 |
|---|---:|---:|
| promzona | 80,88 MB | **49,52 MB** (−39 %) |
| poselok_ug | ~109,1 MB | **66,75 MB** |
| collaider | ~27,3 MB | **16,45 MB** |
| grimwood | ~26,6 MB | **16,37 MB** |
| bunker_a1 | ~4,0 MB | **2,39 MB** |
| alle 5 (Cache-Fußabdruck) | ~248 MB | **~151 MB** |

Geom+CFORM Promzone damit 181,5 → ~150,1 MB (vor Paket F:
350,8 MB). Voller CFR4-Decode in Node (Positionen + Varint):
~124 ms.

### Kaltstart: Atlas/Splat/Materialisierung vermessen + gefixt

Methode wie Paket O (isolierte Kopie, frische Caches, Requests
wie das Frontend parallel: CFORM/Geom/AI/Spawns, danach
Splat+Atlas-Seiten parallel; Server nur 127.0.0.1):

| Kalt | vorher | nachher |
|---|---:|---:|
| collaider Texturen (Splat+2 Atlas-Seiten) | 13,93 s | **7,46 s** |
| promzona Texturen (Splat+3 Atlas-Seiten) | 5,38 s | **3,28 s** |
| promzona Splat allein | 1,83 s | 1,08–1,13 s |
| Atlas-Seite materialisiert, kein Disk-Cache | 1,85–1,95 s | 1,0–1,25 s |
| Splat-Build materialisiert | 1,99 s | 0,96 s |
| Warm (gleicher Server) | 0,2–0,3 s Main | unverändert |

Vier Ursachen, vier Fixes:

1. **Materialisierung war global serialisiert.** Der
   `_MOUNT_LOCK` hielt auch die Archiv-Extraktion
   *verschiedener* Dateien — der eigentliche Kalt-Engpass
   (parallele Tile-Vorbereitung allein änderte collaider kalt
   gar nichts: 13,9 → 14,0 s). Extraktion ist thread-sicher
   (eigene File-Handles/Puffer), also serialisiert
   `_materialize_entry` jetzt pro Ziel über 64 gestreifte
   Locks: gleiche Datei = gleicher Stripe (kein
   Doppel-Extract/Backup-Rennen, per Test gezählt),
   verschiedene Dateien extrahieren parallel. Mount-Repair und
   Batch-Mounts (Core-Configs/ganzes Level) bleiben unter dem
   globalen Lock; Lock-Ordnung Mount → Stripe, nie umgekehrt.
2. **Atlas-Tiles sequenziell.** Vorbereitung (Resolve +
   Materialisieren + DDS-Decode + Resize) jetzt parallel mit
   hartem Cap `min(4, CPUs)`, globalem Semaphor über parallele
   Seiten-Requests hinweg; Paste bleibt sequenziell in
   Tile-Reihenfolge — Atlas-PNGs byteidentisch zum sequenziellen
   Bau (Größen/Hash geprüft). Ein Tile-Fehler lässt jetzt nur
   sein Tile grau statt die ganze Seite zu killen.
3. **`resolve_dds_path` verwarf die Ensure-Rückgaben** und
   leitete jeden Kandidaten neu über `_contained()`/
   `Path.resolve()` her (~0,47 s einer 1,9-s-Atlas-Seite im
   Profil). Fast-Path über die bereits materialisierten Ziele
   in gleicher Prioritätsordnung — nur für Kleinschreib-Namen,
   damit eine Original-Case-Loose-Datei weiter gewinnt;
   Miss fällt unverändert in den vollen Scan.
4. **Splat-PNG mit Default-`compress_level=6`** war 1,08 s der
   1,99 s Splat-Build (2048², profiliert; Paket O hatte nur
   Atlas/Splat pauschal ~0,1 s geschätzt). Jetzt Level 2 wie
   der Atlas: 0,25 s Encode, +18 % Bytes (3,69 → 4,35 MB),
   einmalig kalt, danach Disk-Cache, Pixel identisch.

Frontend: Splat-Fetch/-Build startet jetzt parallel zu den
Haupt-Payloads statt nach CFORM-Decode+Normalen+UV-Loop;
Geom-Decode + Atlas-Seiten-Loads starten vor Winding-Fix/
`computeVertexNormals`/UV-Loop statt erst in der
Kategorie-Schleife — die Server-Build-Latenz überlappt jetzt
die Main-Thread-Arbeit statt sich seriell anzuhängen.
**Ehrliche Fortschrittsanzeige:** Die Meta-Zeile nennt Phase
(Level-Daten → Meshes bauen), verstrichene Sekunden und die
Zahl ausstehender Texturen („loading textures (N pending,
Xs)…“ an der finalen Meta), bis die letzte Atlas-/Splat-
Textur da ist oder ehrlich fehlschlug; kein Fake-Prozentwert
mehr („Loading 100 % …“ entfernt). Timer stoppt im Erfolgs-
und Fehlerpfad.

Ehrlich bleibt: Kalt dominiert weiter die Erst-Materialisierung
aus den `.db0` (collaider-Atlas-Seite kalt ~7,5 s); Main-Wall
kalt (Level-Dateien + Payload-Builds) schwankt messbedingt
(promzona 5,6–7,4 s) und wurde nicht angefasst.

### Gesamt-Regression (Stichprobe)

Volle Suite: **570 grün** (1 env-gated Skip), vorher 555.
Stichprobe explizit: QA-Fälle (`test_qa_fixes_20261220`),
Basis-Export-Gate (`test_promzone_base` + `test_export_security`),
Graph-Persistenz/-Reset (Paket L/M), Gruppen (Paket N),
typisierte Pins (Paket H), Quest-Blueprint (Paket G):
119 Tests grün.

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte
Studio-Kopie außerhalb des Repos, Testdaten-Mount
`new-levels-053`, Server nur 127.0.0.1, danach beendet.
Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-p/`.

- collaider kalt: Fortschritts-Meta sichtbar („Loading
  collaider: level data (CFORM, geometry, AI, spawns) (0.5s,
  1 texture(s) pending)…“, `01`), danach texturiert mit
  finaler Meta ohne Pending-Note (`02`).
- promzona CFR4: Overview texturiert, keine Löcher/Risse/
  Farbverschiebung gegenüber Paket O (`03`); Objekt am Bahnhof
  platziert → Konsole „Placed … at (-154.0, -13.587, 22.0)“ —
  exakt die Paket-O-Snap-Höhe, Picking/Snap auf den
  Varint-Indizes also identisch (`04`).
- Ehrliche Grenzen: Ein erster QA-Lauf mit Python ohne Pillow
  (Atlas 404, grau) wurde verworfen; Platzieren/Snap brauchte
  pausierte Render-Schleife, sonst hungerte SwiftShader die
  Evaluates aus; das abschließende Cleanup-Delete lief in ein
  SwiftShader-Timeout und ist **nicht** bestätigt (nur
  Scratch-Kopie betroffen, Repo unberührt). Keine FPS-Aussage
  für die 5600G-APU.

### Tests

`tests/test_paket_p_cform_varint_coldstart.py` (15 Tests):
Varint-Roundtrip exakt inkl. Kategorie-Reset (Python-
Referenzdecoder), Ablehnung bei Index ≥ Verts/falscher
Kategorie-Summe/0-Faces, Packer-fehlt → None, CFR4-Magic +
kleiner als CFR3, Fallback-Generationen CFR3/CFR2/CFRM,
Out-of-Range → CFR3-Fallback, Python-Encode → Node-Decode-
Roundtrip inkl. Korruption (absurde Sektionslänge, Trailing-
Byte, Out-of-Range-Delta, 6-Byte-Varint, Trunkierung;
`payload_decode_node_test.js` erweitert), Frontend-Wiring
(Index-Stats, Splat-Prefetch vor Haupt-Fetch, Atlas-Start vor
`computeVertexNormals`, Pending-Anzeige, kein Fake-100 %),
Atlas-Worker-Cap, parallele Tiles in Reihenfolge (dominante
Farbe pro Slot, Missing-Tile grau), Resolve-Fast-Path ohne
Kandidaten-Scan, Mixed-Case behält Voll-Scan,
Parallel-Materialisierung (24 Dateien × 2 gleichzeitig =
24 Extracts, Inhalte exakt), Splat-PNG-Level.
`tests/fast_cform_test.c`: NULL/Zero/Kategorie-Summe/OOB/
Kapazität-Guards + Zigzag-Bytes des neuen Packers unter
ASan/UBSan. Paket-O-Tests pinnen jetzt explizit die
CFR3-Generation. Gesamtsuite: 555 → **570 grün**
(1 env-gated Skip).

### Offene Punkte / nächster Schritt

`fast_cform.dll` (Windows) neu bauen, damit auch dort
GEO4/CFR4 statt GEO3/CFR2 serviert wird (Release-Paket) —
die Fallbacks sind getestet, aber Windows bekommt die
Ersparnis erst mit neuer DLL. Kaltstart-Rest: Batch-Mounts
(Core-Configs/ganzes Level) laufen weiter seriell unter dem
Mount-Lock; Geom-Payload (100,6 MB Promzone) ist jetzt der
größte Einzelposten. Nächster Schritt unverändert: Playtest
an Nils' Installation (Blocker 1 aus Paket M — dort auch
Ladezeit/FPS auf der 5600G und Bild mit Basis-Texturen),
danach Release-Paket (Bump + Build + DLL).

## Paket Q: Geom-Payload (GEO5) + Batch-Mounts + Abschluss-Checkpoint (20.12.2026, Nacht)

### Geom-Payload vermessen und verlustfrei reduziert (GEO5)

Offen aus Paket P: Geom-Payload 100,6 MB (Promzone) größter
Einzelposten. Vor dem Bau alle fünf New-Levels-Level vermessen
(echte GEO4-Payloads, isolierte Kopie): Promzone 4.507.812
Verts, 14.627.943 Indizes, 7.515 Draws; Sektionen Positionen
30,1 MB (Tabelle 1,7 + Daten 28,5), Indizes lokal Uint16
29,3 MB, UV 18,0 MB, Normalen 13,5 MB, aTile 9,0 MB, Gruppen-
JSON 0,6 MB.

Zwei verlustfreie Kandidaten gebaut, Rest verworfen:

- **aTile-Sektion gestrichen.** aTile ist pro Draw konstant (der
  Extraktor leitet es nur aus dem Tile-Index ab) und auf allen
  fünf Leveln byteidentisch zu dem, was `groupsMeta` impliziert
  (`tile_idx & 255` → Spalte, 15−Zeile). Der Encoder verifiziert
  diese Identität bytegenau, bevor er die Sektion streicht;
  weicht sie ab (oder fehlt `tile_idx`), bleibt es GEO4. Der
  Decoder baut aTile aus der Meta exakt wieder auf.
- **Indizes Delta/Varint pro Draw** (Paket-P-Packer wieder-
  verwendet, Kategorien = Draws, Prädiktor-Reset pro Draw,
  globale Indizes): Promzone 29,3 → 16,9 MB. Kein neues
  C-Symbol, also keine neue DLL-Anforderung. Der lokale-
  Uint16-Packer läuft vorher als Validator (jeder Index in
  seiner Draw-Range, Draw ≤ 65.536 Verts) — der Varint-Packer
  kennt nur Face-Counts und könnte das nicht prüfen; ohne
  diesen Beweis würde der Decoder die Payload zu Recht
  ablehnen. GEO5 nur, wenn es die Payload auch wirklich
  verkleinert, sonst GEO4.

**GEO5** (Magic `0x354F4547`, Flags Positionen+Varint) = GEO4
ohne aTile-Sektion, Indizes als Uint32-Sektionslänge +
Varint-Strom. Generationen: GEO5 (alle Packer + verifiziertes
aTile), GEO4 (kein Varint-Packer / aTile weicht ab / kein
Schrumpfen), GEO3, GEO2 — Decoder per Magic, strikte
Flag-Sets pro Generation, Sektionslänge (1–5 B/Index),
Varint-Länge (≤ 5 B), jeder Index in seiner Draw-Range,
exaktes Stromende; Korruption wirft statt Müll zu rendern.

| Geom-Payload | GEO4 | GEO5 |
|---|---:|---:|
| promzona | 100,61 MB | **79,25 MB** (−21 %) |
| poselok_ug | 134,96 MB | **105,80 MB** |
| collaider | 35,69 MB | **28,44 MB** |
| grimwood | 44,79 MB | **35,57 MB** |
| bunker_a1 | 5,27 MB | **4,24 MB** |
| alle 5 | 321,3 MB | **253,3 MB** (−68 MB) |

Geom+CFORM Promzone damit ~150,1 → ~128,8 MB (vor Paket F:
350,8 MB). Preis ehrlich: Node-Decode der echten Promzone-
Payload Best-of-5 152 ms statt 109 ms GEO4 (+43 ms; der
Varint-Strom allein ~127 ms inkl. Range-Validierung, GEO4
expandiert dafür 14,6 Mio. lokale Indizes). Dekodierte
Indizes, aTile, Positionen, UVs und Normalen GEO5 vs. GEO4
byte-/wertidentisch verifiziert — Sichtprüfung, Picking und
Snap sehen dieselben Oberflächen.

Verworfen mit Messung: Oktaeder-Normalen (−4,5 MB, aber
Winkelfehler + Shader-Änderung für den kleinsten Gewinn);
zlib-Sektionen (UV 18,0 → 4,8 MB, Normalen 13,5 → 4,5 MB,
Indizes 29,3 → 9,7 MB Referenzwerte — deutlich kleiner, aber
der Decoder ist synchron und `DecompressionStream` würde ihn
asynchron machen; das ist ein größerer Eingriff als ein
Checkpoint-Paket tragen sollte, Kandidat für nach v0.2);
Draw-Merge (Gruppen mergen bereits pro Textur/Seite, Draws
tragen Picking-Meta, JSON nur 0,6 MB); UV/Normalen feiner
quantisieren (ändert Bild ohne Not, Gewinn klein gegen GEO5).

**Fund zur Windows-DLL (korrigiert Paket O/P):** Die
eingecheckte `fast_cform.dll` (v0.1.0) exportiert nur
`build_cform_multilayer`, `extract_level_geom_draws` und
`find_nearest_ai_node` — keine Packer. Windows serviert damit
aktuell GEO2/CFRM, nicht GEO3/CFR2, wie in Paket O/P
formuliert. Die Fallbacks sind getestet; die gesamte
Payload-Ersparnis (GEO5/CFR4) kommt auf Windows erst mit neu
gebauter DLL (Blocker 2 in der Release-Checkliste).

### Batch-Mounts parallelisiert

Core-Configs- und Level-Mount extrahierten strikt seriell
unter dem Mount-Lock. Jetzt läuft die Extraktion/Kopie
innerhalb des Batchs parallel (`_MountBatch` in
`db0_vfs.py`): Worker-Cap `min(4, CPUs)`, globales Semaphor
über parallele Batch-Mounts hinweg. Planung bleibt seriell
unter dem Mount-Lock — Budget-Buchhaltung (gezählt werden
weiter tatsächlich geschriebene Bytes, Chunk für Chunk mit
128 Jobs, damit die historische Budget-Semantik und die
Archiv-Override-Reihenfolge über Chunk-Grenzen erhalten
bleiben), Mount-Repair, Ziel-Dedupe (ohne Refresh gewinnt das
erste Archiv, mit Refresh das letzte, wie seriell), Marker-/
Memo-Semantik unverändert. Gepackte Level-Dateien sind vor
der Loose-Phase auf Platte (gepackt gewinnt wie bisher).
Fehler ehrlich: pro Datei geloggt, erster Fehler nach dem
Chunk propagiert, kein Erfolgs-Marker/Memo bei Fehlschlag,
bereits geschriebene Dateien bleiben (wie beim seriellen
Abbruch).

Gemessen kalt (isolierte Kopie, Testdaten-Mount, inkl.
VFS-Index beim ersten Level): promzona Level-Mount
4,36 → 3,08 s, poselok_ug 5,9 → 4,33 s, collaider
1,1 → 1,09 s (wenige Dateien, IO-gebunden); gemountete Bäume
byteidentisch zum seriellen Stand. Core-Mount ist hier nicht
messbar (Testdaten ohne `db/configs`), aber per Integrationstest
mit gepacktem Fake-Archiv abgedeckt; auf Nils' Installation
mit tausenden Config-Dateien ist der Gewinn zu erwarten und
im Playtest zu notieren.

### Abschluss-Checkpoint-Vorbereitung

- **Release-Checkliste neu:** `docs/RELEASE_CHECKLIST.md` —
  offene Blocker (Playtest an Nils' Installation,
  DLL-Neubau inkl. Export-Liste, Versions-Bump mit
  Dateiliste, Archive + Gate, CI-Matrix), konkrete
  Playtest-Schritte, Bump-/Build-/Veröffentlichungs-
  Checklisten. Stand ehrlich **No-Go für Tag/Release** bis
  Blocker abgehakt; Scope-Blocker aus Paket M ist seit
  Paket N erledigt.
- **Doku-Konsistenz final:** CHANGELOG-Unreleased um GEO5 +
  Batch-Mounts ergänzt (Geom+CFORM ~129 MB), README-
  Unreleased-Absatz auf Delta/Varint-Indizes allgemein
  korrigiert, AUDIT-Kopf nennt Pakete A–Q. Versions-Strings
  weiter konsistent `v0.1.1-alpha` / `0.1.1a0` (Bump ist
  Release-Zeit, Liste in der Checkliste). Statisches
  Release-Gate grün (136 getrackte Dateien vor diesem Paket;
  mit Checkliste + Tests entsprechend mehr).

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte
Studio-Kopie außerhalb des Repos, Testdaten-Mount
`new-levels-053`, Server nur 127.0.0.1, danach beendet.
Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-q/`.

- Promzona lädt mit GEO5 (`geomBytes: 79247169`,
  `geomIndexPacked/geomTileFromMeta: true`,
  `geomIndexBytes: 16910913`, Decode 194 ms im Browser),
  Overview texturiert (`01`): keine Löcher, keine Risse,
  keine Farbverschiebung gegenüber Paket P — das aus der
  Meta rekonstruierte aTile sitzt richtig.
- Objekt am Bahnhof platziert → Konsole „Placed … at
  (-154.0, -13.587, 22.0)“ (`02`), exakt die Paket-O/P-
  Snap-Höhe; Cleanup gelöscht (3 → 2, die 2 waren Altlast
  eines hängenden Laufs in der Scratch-Kopie).
- 0 Page-Errors; einzige Response ≥400 `/api/qa_hold` 404
  (QA-Probe). Ehrliche Grenzen: zwei frühere Läufe hingen
  unter SwiftShader (Screenshot-Timeout bzw. Place-Evaluate
  ohne pausierte Render-Schleife) und wurden verworfen; der
  Kamera-Move für den Bahnhof-Shot griff nicht, `02` ist die
  Overview mit Placed-Konsolenzeile. Keine FPS-Aussage für
  die 5600G-APU; Basis-Texturen fehlen im Test-Mount weiter.

### Tests

`tests/test_paket_q_geom_batch_checkpoint.py` (21 Tests):
GEO5-Header/Flags/Größe gegen GEO4, Fallbacks (aTile-
Mismatch, fehlendes `tile_idx` behält Uint16, kein Varint-
Packer → GEO4, kein Positions-Packer → GEO3, inakte Draws
→ GEO4-Uint32, Cross-Draw-Index → GEO4, kein Schrumpfen →
GEO4), Varint-Packer mit Draw-Kategorien (Roundtrip +
Summen-Ablehnung), Python-Encode → Node-Decode-Roundtrip
inkl. Korruption (absurde Sektionslänge, Trailing-Byte,
Out-of-Draw-Delta, 6-Byte-Varint, falsche Flags,
umbenanntes `tile_idx`, Trunkierung;
`payload_decode_node_test.js` erweitert), Frontend-Wiring;
Batch-Worker-Cap + echte Parallelität, Fehler-Ehrlichkeit
(andere Jobs laufen, Fehler propagiert, geschriebene Bytes
gezählt), Dedupe first/last-wins, Budget-Semantik
(geplant vs. geschrieben), Core-Mount-Integration
(Inhalte + Marker, Fehler → kein Marker), Level-Mount
(gepackt gewinnt vor loose, Fehler → kein Ensured-Memo),
Doku-Konsistenz (Checkliste/CHANGELOG/AUDIT). Paket-O-Tests
pinnen jetzt explizit die GEO4-Generation. Gesamtsuite:
570 → **591 grün** (1 env-gated Skip).

### Offene Punkte / nächster Schritt

Unverändert der Playtest an Nils' Installation (Blocker 1,
Schritte in `docs/RELEASE_CHECKLIST.md` — dort auch
Ladezeit/FPS auf der 5600G, Bild mit Basis-Texturen und
Core-Mount-Zeit), danach Release-Paket (DLL-Neubau, Bump,
Archive, CI). Payload-Restkandidat nach v0.2: zlib-Sektionen
mit asynchronem Decoder. Kaltstart-Rest bleibt die
Erst-Materialisierung aus den `.db0`.

## Paket R: zlib verworfen (Messung) + DLL-Build-Vorbereitung + Security-Audit (20.12.2026, Nacht)

### zlib-Payload-Sektionen: gemessen und verworfen

Offen aus Paket Q: zlib-Sektionen wären deutlich kleiner, aber
der Decoder ist synchron; `DecompressionStream` würde ihn
asynchron machen. Paket R hat das end-to-end an den echten
Promzone-Payloads gemessen (GEO5 79,2 MB + CFR4 49,5 MB =
128,8 MB), statt zu schätzen:

- Größe: zlib Level 1 → 59,2 MB (45,9 %/46,1 %), Level 6 →
  55,9 MB. Server-Kompression kalt +2,1 s (Level 1, beide
  Payloads; Level 6 +3,7 s), Python-Dekompression 0,61 s.
- Browser (Headless Chromium, Loopback, beide Payloads parallel,
  `fetch` + `arrayBuffer`, Median aus 5): Identity **219 ms**,
  HTTP-gzip Level 1 **494 ms**, manuelles
  `DecompressionStream('deflate')` **612 ms**. Einzeln: Geom
  136/330/407 ms, CFORM 93/202/234 ms.

Entscheidung: **kein GEO6/CFR5, kein asynchroner Decoder.**
Der Studio-Server bindet nur 127.0.0.1 (nativ zero-socket), es
gibt keine Netzstrecke, auf der Kompression Zeit zurückgewinnen
könnte — Dekompression kostet auf Loopback mehr als der
gesparte Transfer, und sektionweises zlib müsste dieselben
Bytes mit mehr Stream-Overhead dekomprimieren, kann die
Whole-Payload-Zahlen also nicht schlagen. Format bleibt
GEO5/CFR4 mit Legacy-Fallbacks GEO2/CFRM (alte DLL); Tests
pinnen, dass kein `DecompressionStream`/`Content-Encoding`
still einzieht und der Server loopback-only bleibt.
Reproduzierbar: `tools/bench_payload_compression.py`
(Größe/Server-Kosten; Browser-Zahlen oben). Wiederaufnahme nur,
falls Payloads je über ein echtes Netz serviert werden.

### DLL-Build-Vorbereitung

Neu: `tools/build_fast_cform.py` — der dokumentierte Build-Pfad
für Blocker 2 der Release-Checkliste. Baut
`backend/fast_cform.dll` (MSVC `/LD` aus x64 Native Tools oder
MinGW `x86_64-w64-mingw32-gcc`, auch Cross von Linux) bzw.
`libfast_cform.so`, pinnt die Exporte per generierter `.def`
auf exakt die neun Einstiegspunkte (3 Originale + 6 Packer;
die alte MinGW-DLL exportierte die ganze CRT mit, 51 Exporte),
baut in eine Temp-Datei und ersetzt das Ziel erst nach
bestandener Verifikation. Verifikation ist pure Python
(PE-Export-Tabelle inkl. x86-64-Machine-Check, ELF-`.dynsym`),
läuft also auch unter Windows ohne objdump und für eine
cross-gebaute DLL, die hier nicht ladbar ist; `--verify`
prüft vorhandene Libraries, `--dry-run` zeigt den Befehl.

Ehrlich geprüft auf dieser Maschine: **keine Windows-Toolchain
vorhanden** (kein MinGW/MSVC; Clang vorhanden, aber ohne
Windows-Headers — `stdlib.h` fehlt), die DLL wurde hier also
**nicht** neu gebaut und das Skript sagt das mit Exit 2 statt
einen Build zu faken. Verifiziert: `--verify` an der
eingecheckten DLL fällt korrekt durch (PE x64, 51 Exporte, alle
6 Packer fehlen), an der `.so` besteht er (9/9); ein echter
Linux-Build über das Skript in ein Scratch-Ziel verifiziert
9/9 Exporte und lädt per ctypes. Offen bleibt: Bau auf
Windows/MinGW + Smoke-Test (Level laden, Payload-Stats
GEO5/CFR4), dann DLL einchecken — Schritte in
`docs/RELEASE_CHECKLIST.md` (Blocker 2 aktualisiert).

### Security-Audit der neuen APIs (Graph, Config-Index, Gruppen, Export)

Geprüft: Auth (alle `/api`-Routen Token + Host-Allowlist;
POST zusätzlich Origin + JSON-Content-Type; QA-Endpunkte
gated), Traversal (`safe_join`/`sanitize_component` auf
Export-/Download-/Projektpfaden, Symlink-Containment),
Caps, Injection (Lua/XML/LTX-Escaping in Export-Bundle und
Quest-Export, Identifier-Validierung), ehrliche Fehler
(Status-Codes, kein Fake-Erfolg). Gruppen-APIs
(`group_assign`/`group_state`/Autosave) waren bereits
vollständig gecappt (Objekte, IDs, Gruppen, Namenslänge,
Lock-Semantik atomar). Vier Funde gefixt, alle mit Tests:

1. **Graph-Anzahl unbegrenzt über die Graph-API.** Der
   Autosave-Payload cappt `graphs` auf 512, aber
   `save_graph_payload` nicht — beliebig viele `graph_id`s
   konnten den Autosave-State (wird bei jedem Save komplett
   neu geschrieben) unbegrenzt wachsen lassen. Jetzt ein
   gemeinsames `MAX_GRAPHS_PER_PROJECT = 512` für beide
   Schreibpfade; Update eines vorhandenen Graphen bleibt am
   Cap erlaubt, neuer Graph darüber → 400 `GRAPH_LIMIT`,
   nichts geschrieben.
2. **Tief verschachtelte Graph-Felder → 500.** Node-/Edge-
   Felder werden verbatim persistiert; tausende
   Verschachtelungsebenen sprengten das Rekursionslimit in
   `json.dumps`/`deepcopy`. Iterativer Tiefen-/Container-
   Walk in `validate_graph_entry` (Tiefe ≤ 32, ≤ 250.000
   Container) → sauberer 400 `INVALID_GRAPH`.
3. **Config-Index-IDs ohne Längen-Cap.** Ein präparierter
   Config-Eintrag wurde zur Multi-MB-Index-ID (Sektionsname,
   Dialog-/String-IDs, Referenz-Sets). Jetzt
   `MAX_ID_CHARS = 256`; Übersprungenes landet ehrlich in
   `cap_reasons` und degradiert die Completeness statt
   still zu verschwinden.
4. **Export-`mod_name` unbegrenzt → 500.** Wurde zum
   >255-Byte-Dateinamen (`tm_<mod>.ltx`, ZIP-Name, MO2-Ordner)
   und uncaught `OSError`. Jetzt ehrliche Ablehnung über
   128 Zeichen (`INVALID_MOD_NAME` db0 / `INVALID_EXPORT_FIELD`
   ZIP, dort auch `author`/`description` ≤ 4096) statt stiller
   Kürzung. Browser-QA fand zusätzlich: ZIP-Export antwortete
   HTTP 200 mit `ok:false` und das Frontend schwieg bei
   Fehlschlag — jetzt ehrlicher Status (400) + Fehler-Toast.

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte
Studio-Kopie außerhalb des Repos, Testdaten-Mount
`new-levels-053`, Server nur 127.0.0.1, danach beendet.
Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-r/`.

- Promzone lädt unverändert GEO5/CFR4 (`geomBytes: 79247169`,
  `cformBytes: 49524154`, Decode 181/269 ms im Browser),
  Overview texturiert (`01`), keine Löcher/Risse gegenüber
  Paket Q; Meta identisch (3736.0k Tris, 975 Spawns).
- Security-Proben live: `/api/config_index` und
  `/api/quests/graph` ohne Token → 401; mit Session:
  Export `mod_name` 300 Zeichen → 400 `INVALID_MOD_NAME`
  (db0) bzw. 400 `INVALID_EXPORT_FIELD` (ZIP), tief
  verschachtelter Graph → 400 `INVALID_GRAPH`,
  Config-Index 200 (206 Dateien, ehrliche Counts).
  0 Page-Errors; einzige Responses ≥400 sind die drei
  absichtlichen 400-Proben.
- Ehrliche Grenzen: zwei QA-Läufe hingen unter SwiftShader
  (Tab-Klick/Screenshot ohne pausierte Render-Schleife) und
  wurden verworfen; keine FPS-Aussage für die 5600G-APU;
  Basis-Texturen fehlen im Test-Mount weiter.

### Tests

`tests/test_paket_r_zlib_dll_security.py` (19 Tests):
Graph-Cap (neu darüber abgelehnt, Update erlaubt),
Tiefen-Cap (Validierung + API 400, nichts gespeichert),
Normalgraph bleibt valide, Config-Index-Übersize-Sektion/IDs
übersprungen mit Cap-Grund + degradierter Completeness,
Export-Feld-Caps db0/ZIP, ZIP-Export-HTTP-Status + Toast
(Quell-Pin), DLL-Exportliste == C-Definitionen ==
ctypes-Bindings, eingecheckte DLL fällt ehrlich durch
(6 Packer fehlen), `.so` besteht, Garbage/trunkierte PE wird
abgelehnt, `.def`-Pinning, Build-Befehle MinGW/MSVC/Linux,
fehlende Toolchain → Exit 2 ohne Build, Checklisten-Doku,
zlib-Mess-Tool Roundtrip/Ratio + Verdict beide Richtungen,
kein zlib-Format/kein `Content-Encoding` im Bestand,
Loopback-only-Pin. Gesamtsuite: 591 → **610 grün**
(1 env-gated Skip; ein Lauf hatte einen Flaky-Timeout im
Parallel-Fuzz-Test, Wiederholung + Einzeltest grün).
Ruff (CI-Scope + tools) sauber.

### Offene Punkte / nächster Schritt

Unverändert Playtest an Nils' Installation (Blocker 1) und
DLL-Neubau auf Windows/MinGW mit dem neuen Skript inkl.
Smoke-Test (Blocker 2, jetzt ausführbar dokumentiert),
danach Release-Paket (Bump, Archive, CI). zlib ist bis zu
einem echten Netz-Transport erledigt/verworfen, kein
offener Payload-Kandidat mehr vor v0.2.

## Paket S: Gesamt-QA-Endabnahme QA-01–QA-18 + Promzone-Endabnahme + Backup-Update-Vorbereitung (20.12.2026, Nacht)

Methode: alle Testfälle QA-01 bis QA-18 aus dem QA-Bericht
(`qa-bericht-2026-12-20.md`) erneut geprüft, Headless Chromium
(Playwright, SwiftShader) + API, isolierte Studio-Kopie außerhalb
des Repos, Testdaten-Mount `new-levels-053`, Server nur 127.0.0.1,
danach beendet. Screenshots + `qa-results-merged.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-s/`.
Ehrliche Lauf-Grenzen: drei Läufe hingen unter SwiftShader
(Wireframe-Screenshot 3,7 Mio. Tris, Kamera-Drag bei laufender
Render-Schleife) und wurden verworfen; die Endabnahme lief in
Teilen (QA-01–08, QA-09 + Fix-Retest, QA-10–18 mit Render-Pause
wie Paket Q, QA-10 zusätzlich mit echter Maus). Keine FPS-Aussage
für die 5600G-APU, Basis-Texturen fehlen im Test-Mount weiter.

### Endabnahme-Tabelle

| ID | Ergebnis | Beleg (Kurz) |
|---|---|---|
| QA-01 Start/Smoke | PASS | UI lädt, Map-Tab aktiv, Start-Level `bunker_a1` (verfügbar statt blind `l01_escape`, B-01), 183,1k Tris/96 Spawns, kein Fehler-Toast, 0 Page-Errors (`01`) |
| QA-02 Tabs | PASS | Alle 8 Tabs rendern (Original-QA hatte 5; Particles/SDK07 ehrlich als Preview/nicht im Build gekennzeichnet) (`02`) |
| QA-03 Quest-Logik | PASS | Dialogs-Subtab: ehrlich „0 Quests \| 0 Dialogs \| 1 Tips“, „No dialogs found.“ mit Erklärung, Campaign-Select mit Custom-Graph + „No campaigns — base-game configs not mounted“ (B-03); + New Node 1→2 Knoten, Inspector zeigt Felder, Validation OK/2 Warnungen; Pre-Flight-Typecheck API 0/7 ehrlich FAIL ohne Export-Gamedata (`03`–`03c`) |
| QA-04 Dialog-Save | PASS | Ungültig: 400 `BAD_REQUEST` mit klarer Meldung; gültig: 200, Strings gespeichert |
| QA-05 Asset/OGF | PASS nach Fix S-01 | Viewer-Leerzustand ehrlich (B-05), aber Liste leer ohne Erklärung + Fehler-Toast beim Tab-Öffnen → gefixt, Retest `05b`: Leerzustand-Text, kein Toast, API `total: 0` im Addon-Mount |
| QA-06 Export + Spawn-Check | PASS nach Fix S-02 | Spawn-Check ehrlich 2 PASS/2 WARN/1 FAIL auf `bunker_a1` (HTTP 400), 3/2/0 auf Promzone; Pack-Log blieb auf „Ready…“ → gefixt, Retest `06c` zeigt alle Check-Zeilen im Log |
| QA-07 Settings | PASS | „Valid (6 packed .db0 archives detected)“, kein `[MO2]_tex_cache` in der Import-Liste (B-06); angeboten wird nur der echte mod-förmige Ordner `projects` im Scratch-Input (`07`) |
| QA-08 Promzone laden | PASS | Suche + Klick lädt Promzone: 3736,0k Tris, 893.360 AI, 975 Spawns, 4 Transitions, GEO5 79.247.169 B / CFR4 49.524.154 B, Decode 197/147 ms (`08`, `08b`) |
| QA-09 Textur/Grass/Wireframe | PASS | Grass-Label OFF→ON („3D Grass (level.details): ON“, B-07), Texturen sichtbar (`09`); Wireframe-Flag schaltet synchron an/aus, Screenshot timeoutet unter SwiftShader (Headless-Grenze, kein Produktfehler belegt) |
| QA-10 Kamera | PASS | Echte Maus: Drag-Orbit (0,153,240)→(−153,231,8,52,6), Wheel-Zoom →(−126,1,236,2,−5,4) (`10`) |
| QA-11 Platzieren Default | PASS | B-08 bleibt behoben: Preset „Inspector (right)“, Quest Box platziert (−153,5/−22,374/23), Liste sofort „Placed Objects (1)“, Inspector aktuell (`11`) |
| QA-12 Medkit platzieren | PASS | Medkit sofort in Liste (2) + Inspector, schon nach 600 ms (B-09) (`12`) |
| QA-13 Move/Rotate/Snap | PASS | Move →(−151,5/−22,374/25), Rotate 45°/Scale 1,15, Snap Y −22,368; Inspector folgt jedem Schritt (B-10) (`13`) |
| QA-14 Undo/Redo | PASS | Undo nimmt genau den Snap-Schritt zurück, Redo stellt ihn wieder her; Console-Log-API: je genau 1× „Undo applied“/„Redo applied“ (B-11) (`14`) |
| QA-15 Save | PASS | „975 Spawns saved for promzona!“; API: 1 Spawn speichern → Reload 1, leere Liste → count 0, Reload leer (B01-Regression) |
| QA-16 Export-Gate | PASS | `POST /api/export_db0` ehrlich blockiert: 400 `EXPORT_VALIDATION_FAILED`, Warnungen mit Gründen (u. a. fehlendes Medkit-Mesh im Mount), kein Archiv geschrieben (Exports-Ordner leer) |
| QA-17 Layout 1024×700 | PASS | Kein Horizontal-Overflow (scrollWidth 1024), Canvas 599×274, Toolbar wrappt ohne Überlagerung (B-12) (`17`); bedienbar, nicht komfortabel |
| QA-18 Konsole/Netzwerk | PASS | 0 Page-Errors in allen Läufen; Responses ≥400 nur erwartete Proben: QA-Hold 404, SDK07-Overview 503 (ehrlich „not in this build“), absichtliche 400er (QA-04/06/16) |

Neue Funde, beide klein und in Paket S gefixt (mit Tests):
**S-01 (QA-05, niedrig):** OGF-Liste ohne Leerzustand-Erklärung
und Fehler-Toast für das Default-Modell beim bloßen Tab-Öffnen
(B-05-Rest) — jetzt stiller Default-Load + ehrlicher
Listen-Leerzustand, Suche läuft beim Tab-Wiederöffnen erneut.
**S-02 (QA-06, niedrig):** Spawn & Load Check schrieb sein
Ergebnis nicht ins Pack-Tab-Log — jetzt stehen Summary +
Check-Zeilen (`code`/`msg_en`) auch dort. Keine weiteren neuen
Bugs; B-01 bis B-12 bleiben behoben (B-04 war kein Paket-A-Punkt).

### Promzone-Basis Endabnahme

Reproduzierbar in der isolierten Kopie gebaut
(`tools/build_promzone_base.py --all-spawn <New-Levels>/gamedata/spawns/all.spawn --zip …`,
Export + Zip außerhalb des Repos): Standort-Analyse bestätigt
prom_9 (−154,1/−28,5/22,1, GVID 5401, 759 Level-Entities,
32 im 90-m-Radius, 3 Campfires, 5 Animpoints); 15 Platzierungen
(7 Objekte, 8 NPCs: Händler, Mechaniker, 3 Camp-Stalker,
2 Wachen, Patrouille) über die Placement-API, Spawn-Lua mit
15 stabilen story_ids; Definition 4 wiederholbare Quests +
1 Mainquest, Quest-/Dialog-Graph 22 Knoten/30 Kanten/0 Fehler
(Softlock-Validator), 4 verifizierte Dialoge, Smart-Design
3 Jobs/4 Chains. Export-Gate bestanden: 17 Dateien nur
`gamedata/`-Text, Referenz-Gate 5/5 Checks, Config-Referenzen
92 (66 eigene + 10 externe aufgelöst; Rest ehrliche Warnungen
für Basis-Sections, die im Addon-Mount nicht beweisbar sind,
plus GVID-Warnung 5396/5397/5402/5403 gegen all.spawn geprüft
und Smart-Terrain-GVID 0). Neu in Paket S: **MO2-Zip** als
reproduzierbarer Schritt (`write_mo2_zip`, `--zip` im Build-Tool,
nur nach bestandenem Gate): 18 Einträge (`meta.ini` +
17 `gamedata/`-Dateien), 13.844 B, sha256
`0b455fe9…53bbc`, CRC ok, Rebuild mit gleichem Dateinamen
byteidentisch; Game-Data-Endungen (`.ogf`/`.spawn`/`.db0`/…)
werden ehrlich abgelehnt statt verpackt. Weiter offen und
unverändert: kein In-Engine-Test (DLTX-Registrierung, tm-Scan,
Simulation-Merge, `beh`-Routinen, Händler-Inventar,
Mechaniker-Reparatur-Dialog) — Playtest an Nils' Installation.

### Backup-Update-Vorbereitung

Das Nacht-Backup `~/workspace/backups/anomaly-studio-20261220-012654/`
ist der Stand von 01:26 Uhr (vor Paketen B–S) und damit veraltet.
Vorbereitung für das Abschluss-Backup (Schritte in
`docs/RELEASE_CHECKLIST.md`): neues Verzeichnis mit Zeitstempel
(altes nicht überschreiben), Git-Bundle aller lokalen Branches,
Doku (AUDIT, QA-Bericht, Nachtplan, Release-Checkliste),
`SHA256SUMS`, Bundle-Verifikation + Restore-Probe in ein
Wegwerf-Ziel, keine Spieldaten/Testdaten. Auszuführen nach dem
letzten Commit der Nacht, damit der HEAD des Bundles der
Endstand ist; kein Push/Tag.

### Tests

`tests/test_paket_s_qa.py` (6 Tests): OGF-Leerzustand +
stiller Default-Load + Re-Search beim Tab-Wiederöffnen,
Spawn-Check-Pack-Log mit echten Backend-Feldern, MO2-Zip
Layout/meta.ini/Determinismus und Ablehnung von Game-Data/
fehlendem Baum (nichts geschrieben). Gesamtsuite:
610 → **616 grün** (1 env-gated Skip).

### Offene Punkte / nächster Schritt

Unverändert Blocker 1 (Playtest an Nils' Installation, inkl.
Promzone-Basis + MO2-Zip in-game, FPS auf der 5600G-APU) und
Blocker 2 (DLL-Neubau Windows/MinGW), danach Release-Paket
(Bump, Archive, CI) — siehe `docs/RELEASE_CHECKLIST.md`
(Stand Paket S). Go/No-Go: **GO für Alpha-Vorbereitung**,
weiterhin **No-Go für Tag/Release**, bis die Blocker abgehakt
sind. Nächster Schritt: Abschluss-Backup nach Checkliste,
dann Nils' Playtest.

## Paket T: Playtest-Paket + Linux-Archiv + CI-Simulation (20.12.2026, Nacht)

### Playtest-Paket für Nils

Neu: `docs/PLAYTEST.md` — Schritt-für-Schritt für Nobara + echte
Installation (Backup/MO2-Profil-Kopie/Test-Save, Voraussetzungen
Python ≥ 3.10 + Pillow inkl. venv-Weg, Start aus Archiv `--web` oder
Repo, Pfade über „Paths & Settings“ → „Save & Validate All Paths“,
Basis-Level + Promzone mit Textur-Check, Platzieren/Snap/Undo,
FPS-Tabelle, Kaltstart per Cache-Umbenennen, Promzone-Basis als
MO2-Zip bauen/importieren/Quests in-game, Fehler-Melde-Vorlage mit
Log-Pfaden, Ergebnis-Tabelle). Ehrlich gekennzeichnet: Basis war
noch nie in der Engine, Versionsanzeige bleibt bis zum Release
`v0.1.1-alpha`, Start-Tab ist der Quest-Builder (Browser-Fund,
Anleitung korrigiert). Die Anleitung ist Pflichtdatei im
Release-Gate und in beiden Archiven.

**FPS-Anzeige im Editor** (Voraussetzung für den FPS-Schritt, es gab
keine): Overlay unten rechts im Map-Tab, echte Frame-Zählung über
500-ms-Fenster (`FPS: N (X ms)`, `window.__editorFps`), Vsync-Deckel
im Tooltip benannt. Browser-Fund + Fix: Zählung läuft nur, solange
der Map-Tab rendert — sonst wäre der Wert auf anderen Tabs
aufgeblasen (`__editorFps` ist dort `null`, QA-belegt).

### Härtung: Archiv-Build + CI-Matrix lokal

Größtes ohne echte Installation lösbares Risiko aus der
Release-Checkliste (Blocker 4/5): Das Linux-Archiv ließ sich gar
nicht bauen, solange Windows-Launcher + Embedded-Runtime fehlten
(`build_archives` verlangte beides), und die Verifikation fake-te
einen GTK-Self-Test mit geratenem `DISPLAY=:0`. Jetzt:

- `cli/build_releases.py --linux-only|--windows-only|--verify-only
  --out-dir <pfad> --no-smoke`; beide Archive weiterhin atomar
  (Temp + Rename, bei Fehler kein halbfertiges Archiv), Windows-Build
  verweigert ohne Runtime ehrlich.
- Verifikation pro Archiv: Pflichtdateien inkl. `docs/PLAYTEST.md`,
  saubere Default-Settings, keine Local-Settings/`spawns_parsed`,
  **keine Game-Asset-Endungen** (`.db0/.dds/.ogf/.spawn/…`, neu),
  OPSEC-Scan, Launcher `+x`, plus ehrlicher Smoke-Test: entpackten
  Server auf `127.0.0.1` (freier Port) starten und UI fetchen;
  nativer GTK-Self-Test nur bei echtem `DISPLAY`/`WAYLAND_DISPLAY`,
  sonst als übersprungen ausgewiesen statt gefakt.
- CI-Matrix lokal simuliert, soweit hier möglich (nur Python
  3.12/Linux installiert): `compileall`, statisches Release-Gate,
  Node-Syntaxcheck aller `frontend/*.js` + Inline-Skript, Ruff
  exakt in CI-Version 0.17.8 (`backend cli tests tools` sauber),
  Pillow vorhanden (Textur-Tests laufen statt zu skippen). Für die
  3.10/3.11-Legs neu als Test gepinnt: alle Python-Quellen parsen
  mit der 3.10-Grammatik (`ast.parse(feature_version=(3,10))`).
  Ehrliche Grenze: echte 3.10/3.11-Interpreter und Windows laufen
  erst in der GitHub-CI (Blocker 5 bleibt).

### Linux-Archiv gebaut und verifiziert

`Anomaly_Studio_v0.1.1-alpha_Linux_x86_64.tar.gz` außerhalb des
Repos (`~/workspace/your_files/playtest-2026-12-20/paket-t/`),
1,53 MB, 144 Dateien / 9,65 MiB entpackt, deterministisch (Rebuild
byteidentisch, SHA256 im Paket-T-Bericht), 0 Game-Assets, 0
Symlinks, keine Local-Settings. Ehrlicher Inhalt: Allowlist = alle
getrackten Dateien, also auch `tests/` (48 Dateien), `.github/` und
die `.bat` — harmlos und für Nils zum Testlauf nützlich, aber eben
kein schlankes Endnutzer-Paket; Index-JSONs sind die größten Posten.
Versionsname bleibt `v0.1.1-alpha` bis zum Bump (Blocker 3).

### Sichtprüfung (aus dem entpackten Archiv)

Headless Chromium (Playwright, SwiftShader), Archiv nach außerhalb
des Repos entpackt, Testdaten-Mount `new-levels-053`, Server nur
127.0.0.1:8799, danach beendet. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-t/`.

- Start im Quest-Tab (`01`), Map-Tab mit FPS-Overlay (`02`,
  `bunker_a1` 183,1k Tris/96 Spawns), Promzone texturiert (`03`,
  3736,0k Tris, 893.360 AI, 975 Spawns, 4 Transitions — exakt die
  Paket-S-Werte), 0 Page-Errors, 0 Responses ≥ 400 im finalen Lauf.
- Ehrliche Lauf-Funde: Promzone-CFORM 404, weil die `/tmp`-tmpfs
  (512 MB) durch Materialisierungs-Caches voll lief (`Errno 28` im
  Server-Log; Anleitung nennt jetzt Plattenplatz als Voraussetzung);
  Textur-404s in einem Lauf, weil der QA-Server mit einer Python-
  Umgebung ohne Pillow lief; SwiftShader-FPS (0–4) ist keine Aussage
  für die 5600G-APU — dafür ist Teil 5 der Anleitung da.

### Tests

`tests/test_paket_t_playtest_archive.py` (9 Tests): Linux-Build ohne
Windows-Runtime (Inhalt, keine Untracked/Game-Daten, keine
Temp-Reste), Windows-Verweigerung, Game-Asset-Ablehnung in der
Verifikation, PLAYTEST-Pflicht in beiden Archiven + Gate,
CLI-Flag-Konflikt, Anleitungs-Inhalte/Ehrlichkeit, FPS-Wiring,
Python-3.10-Grammatik aller Quellen. Gesamtsuite: 616 → **625 grün**
(1 env-gated Skip). Ruff 0.17.8 + Release-Gate + Node-Checks sauber.

### Offene Punkte / nächster Schritt

Unverändert Blocker 1 (Playtest an Nils' Installation — jetzt mit
`docs/PLAYTEST.md` + Linux-Archiv ausführbar vorbereitet), Blocker 2
(DLL-Neubau Windows/MinGW), Blocker 3 (Versions-Bump), Blocker 5
(GitHub-CI). Blocker 4 ist für Linux erledigt (Archiv gebaut +
verifiziert + Smoke), Windows-Archiv braucht weiter Nils' Maschine.
Go/No-Go unverändert: **GO für Alpha-Vorbereitung, No-Go für
Tag/Release.** Nächster Schritt: Abschluss-Backup, dann Nils'
Playtest nach `docs/PLAYTEST.md`.

## Paket U: LTX-Export-Weg + schlankes Archiv + Native-Guard (20.12.2026, Nacht)

### Priorisierung (ehrlich)

Aus `docs/AUDIT.md`/`docs/RELEASE_CHECKLIST.md` ohne Nils' echte
Installation lösbar, nach Schaden × Sicherheit sortiert:
(1) **LTX-Editor-Export-Weg** — stiller Datenverlust (siehe unten),
(2) **schlankes Endnutzer-Archiv** — expliziter Paket-T-Rest,
(3) ein beim Testlauf gefundener **Native-Segfault** (siehe unten).
Bewusst vertagt: Gruppen-Hierarchie/Multi-Move (flache Gruppen sind
laut Checkliste kein Alpha-Blocker; Multi-Move braucht ein
Gizmo-/Undo-Konzept und Browser-QA am echten Bild), Dialog-Editor-
Tiefe und Spawn-Katalog (ohne Basis-Configs nicht ehrlich
validierbar), Performance-Rest (Payload erledigt, zlib verworfen,
FPS nur auf Nils' APU messbar).

### LTX-Editor: Save erreichte den Export nie (GEFIXT)

`POST /api/save_ltx` schrieb nur in den VFS-Mount-Cache
(`.studio_cache/vfs_mount/configs/<rel>`). Das Export-Bundle
(Spawn-Overrides + Quest-Items) kannte diese Dateien nicht: Wer
eine LTX editierte und exportierte, bekam ein Archiv **ohne** die
Änderung, ohne Warnung; ein Mount-Refresh verschob den Edit
zusätzlich in ein Backup-Verzeichnis. Das war der in Paket N
offene „Export-Weg der gespeicherten Dateien“.

Jetzt: Der dauerhafte Speicher ist ein Projekt-Override
`projects/<id>/ltx_overrides/configs/<rel>.ltx`
(`backend/export_bundle.py`: `save/load/collect_ltx_overrides`),
die Mount-Kopie bleibt für Editor/Config-Index. Das Bundle kopiert
Overrides in beide Exportwege (.db0 und MO2-Zip) als
`gamedata/configs/<rel>`; Report-Felder `ltx_override_count/files`
stehen in der Export-Validierung. Kollision mit einer generierten
Datei gleichen Pfads: der explizite Edit gewinnt mit lauter
Warnung `LTX_OVERRIDE_OVERWRITES_GENERATED` (nie still, Re-Bundle
idempotent). Caps: 16 MiB/Datei, 512 Dateien, 64 MiB gesamt —
Überschreitung ist ein Export-Fehler, keine stille Trunkierung.
`GET /api/ltx/<rel>` bevorzugt den Projekt-Override und nennt die
Quelle (`source: project_override|mounted`); neu
`GET /api/ltx_overrides` listet die Overrides des aktiven
Projekts. Save-Response nennt Projekt + Export-Pfad, die UI zeigt
eine bleibende ehrliche Quittung („Saved to project … — exports
as gamedata/configs/…“, vorher 3,5-s-Toast ohne Zielangabe).
Grenze ehrlich: Es gibt noch keine UI zum Auflisten/Löschen von
Overrides (API-Liste existiert); ein Override bleibt, bis die
Datei im Projektordner entfernt wird. LTX-Tab bleibt im Lab, bis
der Playtest den Weg an echten Configs bestätigt.

### Schlankes Endnutzer-Archiv (Paket-T-Rest erledigt)

`cli/build_releases.py` packt keine Dev-Dateien mehr:
`tests/`, `.github/`, `docs/AUDIT.md`, `docs/RELEASE_CHECKLIST.md`,
Builder/Gate selbst, Bench-/DLL-Build-Tools und die jeweils andere
Plattform (Linux: keine `.bat`/`fast_cform.dll`; Windows: keine
`.sh`/`.so`). Bewusst drin: `docs/PLAYTEST.md`,
`docs/promzone-base.md`, `tools/build_promzone_base.py`
(Playtest-Schritt), `cli/anomaly_db_tool.py`, Launcher-Quellen
(Herkunft der Binaries). Die Archiv-Verifikation lehnt Dev-Dateien
jetzt aktiv ab. README/PLAYTEST sagen ehrlich, dass AUDIT/Tests/
Checkliste nur im Source-Repo liegen. Gemessen (Linux):
1,60 MB / 166 Einträge (Paket T) → **1,32 MB / 106 Einträge**,
deterministischer Rebuild byteidentisch (SHA256 im Paket-U-
Bericht), Verifikation inkl. entpacktem Server-Smoke PASS,
0 Game-Assets/Dev-Dateien.

### Fund beim Testlauf: Native-Packer-Segfault (GEFIXT)

Die volle Suite segfaultete in `test_geom3_u32_index_fallbacks`:
Die Fixture behauptete `vert_count=70000` über 7-Vertex-Puffern,
und die nativen Packer vertrauen dem Count — Out-of-Bounds-Read
in C, vorher nur per Heap-Layout „grün“. Alle Packer-Wrapper
(`pack_floats`, `pack_positions_blocks`,
`pack_indices_local_u16`, `pack_indices_varint`) verweigern jetzt
Counts, die der ctypes-Puffer nicht deckt, und beide Encoder
(`encode_geom_payload`, `encode_cform_payload`) werfen ehrlich
`ValueError` statt eine Legacy-Payload mit lügendem Header zu
bauen. Die Fixture nutzt jetzt echte 70.000-Vertex-Puffer.
Produktions-Caller (Puffer ≥ Count) sind unverändert.

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte Studio-
Kopie außerhalb des Repos, Testdaten-Mount `new-levels-053`,
Server nur 127.0.0.1:8797, danach beendet. Screenshots +
`qa-results.json`: `~/workspace/your_files/playtest-2026-12-20/paket-u/`
(inkl. schlankem Linux-Archiv).

- LTX-Save per API + Reload: Status „Project override (project
  'default') — exports as gamedata/configs/paket_u_qa/
  test_override.ltx“ (`02`); Edit im Editor + echter Save-Button:
  „Saved to project 'default' (23 Bytes) — exports as …“ (`03`).
- `GET /api/ltx_overrides`: 1 Datei mit Export-Pfad.
- `.db0`-Export (force, isolierte Kopie): `ltx_override_count: 1`,
  Datei steht im verifizierten TOC
  (`configs/paket_u_qa/test_override.ltx`).
- 0 Page-Errors, 0 Responses ≥ 400. Ehrlich: LTX-Liste leer
  („LTX CONFIGS (0)“, kein Core-Mount in der Kopie) — der
  Override-Weg ist belegt, echte Basis-Configs bleiben Playtest.

### Tests

`tests/test_paket_u_ltx_archive.py` (11 Tests): LTX-Roundtrip
Save/Load/Collect/Bundle + Projekt-Isolation, Kollision mit
Warnung + Idempotenz, Traversal/Nicht-LTX/Oversize-Ablehnung,
Cap-Fehler statt Trunkierung, Server-/Frontend-Wiring,
Packer-Guards + Encoder-`ValueError`, schlankes Linux-Archiv
(keine Dev-Dateien, Playtest/Promzone-Tool bleiben), Windows-
Ausschlüsse, Verifikation lehnt Dev-Dateien ab, README-Ehrlichkeit.
Gesamtsuite: 625 → **636 grün** (1 env-gated Skip), Node-Checks
sauber, Release-Gate PASS. Ruff hier nicht installiert (CI prüft).

### Offene Punkte / nächster Schritt

Unverändert Blocker 1 (Playtest an Nils' Installation, inkl.
LTX-Override an echten Configs), Blocker 2 (DLL-Neubau), Blocker 3
(Versions-Bump), Blocker 5 (GitHub-CI); Windows-Archiv braucht
weiter Nils' Maschine (wird dann ebenfalls schlank). Neu offen,
klein: Override-Liste/-Löschen in der UI. Go/No-Go unverändert:
**GO für Alpha-Vorbereitung, No-Go für Tag/Release.**

## Paket V: LTX-Override-UI (Liste/Löschen/Undo) + .bak-Härtung (20.12.2026, Nacht)

### LTX-Overrides verwalten statt Ordner-Handarbeit

Paket U ließ als offenen Kleinpunkt: Overrides waren per
`GET /api/ltx_overrides` listbar, aber in der UI weder sichtbar
noch entfernbar — wer einen Edit zurücknehmen wollte, musste
Dateien im Projektordner von Hand löschen. Jetzt im LTX-Tab
(Sidebar unten, Tab-Layout unverändert):

- **Liste** „Project Overrides (N) — <Projekt>“ mit Pfad, Bytes,
  Export-Pfad und Delete-Button pro Eintrag; Klick öffnet die
  Datei im Editor. Refresh beim Tab-Öffnen, nach Save/Delete/Undo
  und per Button, damit ein Projektwechsel keine stale Liste (mit
  stale Delete-Buttons) stehen lässt. Export-blockierende Fehler
  aus der API werden in der Liste gezeigt statt versteckt.
- **Löschen ist Soft-Delete**: `POST /api/ltx_overrides/delete`
  verschiebt Override + `.bak` nach
  `projects/<id>/ltx_overrides_trash/<token>/configs/<rel>`
  (nichts wird unlinkt) und gibt den Token als Undo-Handle zurück.
  `POST /api/ltx_overrides/restore` (Undo-Button in der
  Statuszeile) verschiebt zurück und **verweigert ehrlich (409)**,
  wenn inzwischen ein neuerer Override gleichen Pfads gespeichert
  wurde — Undo überschreibt nie still. Fehlender Override → 404
  `LTX_OVERRIDE_NOT_FOUND`, kaputter Token/Traversal → 400.
  Beide Routen stehen im Projekt-Generations-Guard.
- **Ehrliche Bestätigung** vor dem Löschen: Export-Wirkung,
  Trash statt Erase, Cache-Verhalten und (falls die Datei offen
  ist) Editor-Reload inkl. Verlust ungespeicherter Änderungen.
- **Mount-Cache-Kohärenz**: Beim ersten Save eines Pfads
  snapshottet der Server den Pre-Edit-Inhalt des Mount-Caches nach
  `projects/<id>/ltx_override_originals/configs/<rel>` (erster
  Snapshot gewinnt, außerhalb des Export-Baums). Löschen stellt
  den Cache exakt auf dieses Original zurück, Undo schreibt den
  Override-Inhalt wieder in den Cache. Legacy-Overrides aus Paket
  U ohne Snapshot werden als „no pre-edit snapshot (legacy)“
  markiert; die Delete-Antwort sagt dann ehrlich, dass der Cache
  den Edit bis zum nächsten Remount weiter zeigt, statt ein
  Verschwinden vorzutäuschen.
- **Fund im eigenen Test**: `safe_join` löst Symlinks auf, die im
  Base-Verzeichnis bleiben — ein handgesetztes `link.ltx -> x.ltx`
  hätte Delete/Restore auf `x.ltx` wirken lassen. Neuer
  `_ltx_file_path`-Helper verweigert jede Symlink-Komponente unter
  dem Base-Verzeichnis (auch in `load_ltx_override/original`).

### Härtung: .bak-Namenskollision (Audit-Kleinigkeit 15)

`atomic_io.backup_path_for` ersetzte das Suffix: `state.json` und
`state.txt` teilten sich `state.bak` und überschrieben gegenseitig
ihr Backup. Jetzt wird `.bak` angehängt (`state.json.bak`);
einzige Ausnahme bleiben Spiel-Archive (`mod.db0` → `mod.bak`),
weil `mod.db0.bak` weiter auf das `*.db*`-Glob des Spiels passen
würde. Sichtbare Folge: Autosave-Backup heißt jetzt
`state_latest.json.bak` (Backend-Meldungen, Frontend-Hinweise und
Tests angepasst; ein altes `state_latest.bak` bleibt liegen und
wird nicht gelöscht). Bewusst nicht angefasst: die übrigen
offenen Audit-Punkte brauchen Konzept/Migration (Cache-
Invalidierung, globale Stores, Projekt-Lock) oder Nils' Maschine
(Playtest, DLL, CI) — siehe Release-Checkliste.

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte Studio-
Kopie außerhalb des Repos, eine echte Testdaten-LTX
(`environment/ambients/bunker_a1.ltx` aus `new-levels-053`) in den
Mount-Cache der Kopie gelegt (kein Core-Mount), Server nur
127.0.0.1:8796, danach beendet. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-v/`.

- Leerzustand mit ehrlichem Hinweis (`01`), Edit + echter
  Save-Button → Override gelistet mit Export-Pfad (`02`),
  Delete über echten Button inkl. Bestätigungsdialog (Wortlaut im
  `qa-results.json`) → Liste leer, Editor zeigt wieder das
  Original ohne Edit, Undo-Button sichtbar (`03`), Undo → Override
  zurück, Editor zeigt Edit mit Quelle „Project override“ (`04`).
- API: `has_original: true` nach Save; Delete eines fehlenden
  Overrides → ehrlicher 404. 0 Page-Errors, 0 unerwartete
  Responses ≥ 400. Ehrlich: LTX-Liste weiter leer (kein
  Core-Mount in der Kopie) — echte Basis-Configs bleiben Playtest.
  Ein erster QA-Lauf scheiterte ehrlich daran (Datei nicht im
  Mount, Save blockiert) und ist im Paket-V-Bericht vermerkt.

### Tests

`tests/test_paket_v_ltx_overrides_ui.py` (7 Tests): Soft-Delete +
Undo-Roundtrip inkl. Snapshot-„erster gewinnt“, ehrliche
404/400-Fälle, Undo-Konflikt ohne Clobber, Projekt-Isolation +
Symlink-Verweigerung, Server-/Frontend-Wiring, .bak-Kollision
und .db0-Glob-Ausnahme. Gesamtsuite: 636 → **643 grün**
(1 env-gated Skip), Node-Syntaxchecks (alle `frontend/*.js` +
Inline-Skripte) sauber, Release-Gate PASS.

### Offene Punkte / nächster Schritt

Unverändert Blocker 1 (Playtest an Nils' Installation, jetzt
inkl. Override-Liste/-Löschen an echten Configs), Blocker 2
(DLL-Neubau), Blocker 3 (Versions-Bump), Blocker 5 (GitHub-CI).
Klein offen: Trash-/Originals-Ordner wachsen ohne Rotation
(bewusst: nichts löschen ohne Nils' Entscheidung); Diff-Ansicht
Override vs. Original fehlt weiter. Go/No-Go unverändert:
**GO für Alpha-Vorbereitung, No-Go für Tag/Release.**

## Paket W: LTX-Diff-Ansicht + Storage-Sichtbarkeit (20.12.2026, Nacht)

### Priorisierung (ehrlich)

Paket V ließ genau zwei Kleinpunkte offen: die fehlende
Diff-Ansicht Override vs. Original und die ohne Rotation
wachsenden Trash-/Originals-Ordner. Beides ist ohne Nils' echte
Installation lösbar und wurde hier angegangen. Die übrigen
offenen Punkte brauchen weiter Nils' Maschine (Playtest, DLL,
CI) oder eine Konzeptentscheidung (Rotation = Löschen, das
bleibt Nils' Entscheidung; Gruppen-Hierarchie/Multi-Move,
zlib-Decoder, Atlas-/Payload-Reste). Bewusst nicht angefasst.

### Diff-Ansicht Override vs. Original

- **Backend:** `ltx_override_diff` in `backend/export_bundle.py`
  + `GET /api/ltx_overrides/diff?path=<rel>`: Unified Diff
  (3 Kontextzeilen, cp1251 wie der Editor-Ladepfad) des
  Projekt-Overrides gegen den Pre-Edit-Snapshot aus Paket V,
  mit exakten `added_lines`/`removed_lines`, Byte-/Zeilen-
  zählern und `identical`-Flag.
- **Ehrlich bei Legacy:** Overrides ohne Snapshot (vor Paket V
  gespeichert) liefern `diff_available: false` mit Begründung
  statt eines Diffs gegen den Mount-Cache — der Cache kann den
  Edit bereits enthalten, ein Diff dagegen würde über die
  Änderung lügen. Fehlender Override → 404
  `LTX_OVERRIDE_NOT_FOUND`, fehlender/kaputter Pfad → 400.
- **Caps statt Render-Bombe:** Anzeige max. 2.000 Diff-Zeilen
  (Counts bleiben exakt, Trunkierung wird ausgewiesen);
  Eingaben über 50.000 Zeilen oder mit NUL-Bytes (kein
  Klartext-LTX) werden mit Begründung verweigert statt
  pathologisch verglichen. Identischer Override sagt ehrlich
  „keine Unterschiede“ statt leerem Panel.
- **UI:** Diff-Button pro Override in der Liste (Tooltip nennt
  bei Legacy die fehlende Snapshot-Lage), Diff-Panel unter dem
  Editor im LTX-Tab (Tab-Layout unverändert), +/-/Hunk-Färbung,
  Zeilen per `textContent` gerendert (Dateiinhalt wird nie als
  HTML geparst), Race-Token gegen stale Antworten, Panel wird
  bei Save/Delete/Undo geschlossen statt einen stale Diff
  stehen zu lassen. Fund in der eigenen Sichtprüfung: die
  Legacy-Begründung lief als `pre`-Text horizontal aus dem
  Panel — Fließtext bricht jetzt um, Diff-Zeilen bleiben `pre`.

### Härtung: Trash-/Originals-Wachstum sichtbar

Rotation hieße Löschen und bleibt Nils' Entscheidung — aber
unsichtbares Wachstum war der eigentliche Mangel. 
`GET /api/ltx_overrides` liefert jetzt `storage` (Dateien/Bytes
für Trash und Pre-Edit-Snapshots, Scan ohne Symlink-Folgen,
auf 10.000 Dateien gecappt und ehrlich als gecappt markiert),
die Override-Sidebar zeigt die Zeile dauerhaft inkl. „nothing
is auto-deleted; no rotation yet“.

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte Studio-
Kopie aus `git archive HEAD` außerhalb des Repos, eine echte
Testdaten-LTX (`environment/ambients/bunker_a1.ltx` aus
`new-levels-053`) in den Mount-Cache der Kopie gelegt (kein
Core-Mount), Server nur 127.0.0.1:8795, danach beendet.
Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-w/`.

- Leerzustand mit Storage-Zeile 0/0 (`01`), Edit + echter
  Save-Button → Override gelistet, Snapshots 1 Datei/74 Bytes
  (`02`), echter Diff-Button → Panel „+4 / -1 line(s) vs.
  pre-edit original“ mit gefärbtem Unified Diff (`03`),
  Legacy-Override (Save ohne Mount-Datei, also ohne Snapshot)
  → „Diff unavailable“ mit ehrlicher Begründung statt Fake-Diff
  (`04`).
- API: Diff 200 mit exakten Counts, Legacy 200
  `diff_available: false`, fehlender Override ehrlicher 404,
  fehlender Pfad-Parameter 400 (die einzigen zwei Responses
  ≥ 400, beide absichtliche Proben). 0 Page-Errors. Ehrlich:
  erster QA-Lauf scheiterte am First-Launch-Setup-Wizard der
  frischen Archiv-Kopie (Modal blockierte den Save-Button);
  zweiter Lauf schloss ihn per echtem Close-Button. LTX-Liste
  weiter leer (kein Core-Mount) — echte Basis-Configs bleiben
  Playtest.

### Tests

`tests/test_paket_w_ltx_diff.py` (10 Tests): Diff gegen
Snapshot inkl. Counts, identischer Override, Legacy ohne
Fake-Diff, ehrliche 404/400-Fälle, Binär-/Riesen-Eingabe-
Verweigerung, Anzeige-Trunkierung mit exakten Counts,
Projekt-Isolation, Storage-Zähler + Symlink-Verweigerung,
Server-/Frontend-Wiring. Gesamtsuite: 643 → **653 grün**
(1 env-gated Skip), Node-Syntaxchecks (alle `frontend/*.js` +
Inline-Skripte) sauber, Release-Gate PASS (146 getrackte
Dateien). Ruff hier nicht installiert (CI prüft).

### Offene Punkte / nächster Schritt

Unverändert Blocker 1 (Playtest an Nils' Installation, jetzt
inkl. Diff-Ansicht an echten Configs), Blocker 2 (DLL-Neubau),
Blocker 3 (Versions-Bump), Blocker 5 (GitHub-CI). Klein offen:
Trash-/Originals-Rotation bleibt Nils' Entscheidung (Wachstum
ist jetzt sichtbar, gelöscht wird weiter nichts automatisch).
Go/No-Go unverändert: **GO für Alpha-Vorbereitung, No-Go für
Tag/Release.** Nächster Schritt: Abschluss-Backup aktualisieren
(Checkliste unten), dann Nils' Playtest nach `docs/PLAYTEST.md`.

## Paket X: Gruppen-Multi-Move + Cache-/Guard-Lücken (20.12.2026, Nacht)

### Priorisierung (ehrlich)

Kandidaten waren Gruppen-Multi-Move, Dialog-Editor-Tiefe,
Spawn-Katalog, Cache-Invalidierung und Projekt-Lock. Prüfung
zuerst: Cache-Registry (B17) und Projekt-Generations-Guard
existieren seit Phase 1.6 — aber mit echten Restlücken (unten).
Dialog-Tiefe und Spawn-Katalog bleiben ohne Nils' Basis-Configs
nicht ehrlich validierbar (0 Kampagnen/Dialoge in den Testdaten)
und wurden bewusst nicht angefasst. Größtes lösbares Feature:
Multi-Move — Multi-Select + Set Group gab es seit Paket N,
Verschieben ging nur einzeln.

### Gruppen-Multi-Move (`group_move`)

- **Backend:** neue Placement-Op `group_move` (ids + dx/dy/dz in
  Metern, Cap ±10.000 m/Achse, max. 1.000 IDs): atomar wie
  `group_assign` — jede ID wird vor Mutation/Undo validiert
  (existiert, gleiches Level, numerische Position, keine
  gesperrte Gruppe), sonst verweigert der ganze Move ohne
  Teilverschiebung. Ein Undo-Schritt für alle, Null-Delta ist
  ehrlicher No-op ohne Undo-Verbrauch (auch bei Lock),
  LVID/GVID-Rebind pro Objekt außerhalb des State-Locks mit
  ehrlichem `ai_rebound`-Zähler statt stiller Annahme.
  Rotation/Scale bleiben Einzelobjekt (kein Pivot-Konzept —
  ehrlich so beschriftet, keine Gruppen-Hierarchie).
- **UI:** ΔX/ΔY/ΔZ-Zeile + „Move Selected (N)“ im bestehenden
  Placement-Panel (Tab-Layout unverändert), Auswahl-Label und
  Hilfe-Texte angepasst („Set Group and Move Selected apply to
  all; rotate/delete need a single selection“). Kein
  optimistisches lokales Verschieben: bei Verweigerung zeigt
  der Viewport die unverschobene Wahrheit. Fund in der
  Sichtprüfung: Number-Inputs schnitten Werte durch die
  Spinner ab — jetzt Text+`inputmode=decimal`, Parsing bleibt
  strikt numerisch.

### Cache-Invalidierung: zwei Registry-Lücken + blinder Index

- `config_index` und `spawn_data` waren **nicht** in der
  zentralen Cache-Registry (B17): nur Hot-Reload leerte den
  Config-Index, ein Projektwechsel auf ein Projekt ohne
  `gamedata/` (gleicher Cache-Key) servierte den alten Index
  bis zum Neustart. Beide sind jetzt registriert;
  Levelwechsel nimmt sie aus (nicht level-scoped, sonst
  Config-Rescan/all.spawn-Reparse pro Levelwechsel),
  Projekt-/Pfadwechsel und Hot-Reload droppen sie.
- **Größerer Fund:** Der Config-Index las LTX-Editor-Overrides
  gar nicht (nur project/gamedata > loose > VFS; der
  Mount-Cache wird vom Index ebenfalls nicht gelesen, anders
  als ein Server-Kommentar behauptete). Referenz-Validierung
  urteilte also über den Pre-Edit-Stand, obwohl der Override
  im Export gewinnt. Jetzt: Overrides zuerst (Origin
  `project_override`, spiegelt die Export-Priorität), und
  LTX-Save/Delete/Restore leeren den Index. Grenze ehrlich:
  Hand-Edits im Override-Ordner sieht der Index erst nach
  Hot-Reload/Projektwechsel (kein Datei-Watcher).

### Projekt-Lock: Guard-Lücken geschlossen

Der Generations-Guard kannte zwei projekt-schreibende Routen
nicht: `/api/settings/import_mod` (importiert ins aktive
Projekt) und `/api/export_db0` (exportiert das aktive Projekt).
Ein vor einem Projektwechsel komponierter Request hätte ins
neue Projekt importiert bzw. es exportiert. Beide stehen jetzt
im Guard (Payloads ohne Projekt-/Generations-Felder passieren
weiter, rückwärtskompatibel). Kein neues Locking-Modell —
der Guard bleibt das Konzept, nur vollständig.

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte Kopie
aus `git archive HEAD` außerhalb des Repos, kein Mount
(Level-Geom/Textur-404 ehrlich), Server nur 127.0.0.1:8794,
danach beendet. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-x/`.

- 3 Objekte per API platziert, Reload, alle 3 in der echten
  Liste multi-selektiert („Move Selected (3)“, Label ehrlich,
  `01`), Δ (10, 1.5, -2) eingetragen, echter Button-Klick →
  Positionen exakt (10/12/14, 1.5, -2), Toast „Moved 3
  object(s) … AI ids rebound for 0“ (kein AI-Graph ohne Mount,
  ehrlich 0) (`02`).
- Gruppe per API gesperrt, Move erneut geklickt → 400,
  Positionen unverändert (`03`).
- LTX-Override per API gespeichert → `GET /api/config_index`:
  `origins: {project_override: 1}`, Quelle nennt die neue
  Priorität. 0 Page-Errors; Responses ≥400 nur die
  Mount-404s + der absichtliche Lock-400. Ehrlich: erster
  QA-Lauf scheiterte, weil der Start-Tab nicht Map ist
  (Panel unsichtbar) — zweiter Lauf mit `switchTab('map')`.

### Tests

`tests/test_paket_x_multimove_cache_guard.py` (10 Tests):
Multi-Move atomar + ein Undo + Redo, Null-Delta-No-op,
10 Verweigerungs-Fälle ohne Mutation/Undo (fehlend, falsches
Level, leer/falscher Typ, NaN/Inf/Bool, Delta-/ID-Cap),
Lock verweigert ganz, korrupte Position verweigert,
AI-Rebind ehrlich gezählt (0 bei Fehler, 2 bei Erfolg),
Override schattet Projekt im Index, Registry enthält und
leert beide Caches, Frontend-/Server-Wiring inkl. Guard.
Gesamtsuite: 653 → **663 grün** (1 env-gated Skip),
Node-Syntaxchecks sauber. Ruff hier nicht installiert
(CI prüft).

### Offene Punkte / nächster Schritt

Unverändert Blocker 1 (Playtest an Nils' Installation, jetzt
inkl. Multi-Move + LTX-Override im Config-Index), Blocker 2
(DLL-Neubau), Blocker 3 (Versions-Bump), Blocker 5
(GitHub-CI). Weiter offen, bewusst: Gruppen-Hierarchie/
Rotation um Pivot, Dialog-Editor-Tiefe + Spawn-Katalog
(brauchen Basis-Configs), Trash-/Originals-Rotation (Nils'
Entscheidung), globale Stores (Migration). Go/No-Go
unverändert: **GO für Alpha-Vorbereitung, No-Go für
Tag/Release.** Nächster Schritt: Abschluss-Backup
aktualisieren, dann Nils' Playtest nach `docs/PLAYTEST.md`.

## Paket Y: Gruppen-Multi-Delete/-Duplicate (20.12.2026, Nacht)

### Priorisierung (ehrlich)

Die Release-Blocker brauchen weiter Nils' Maschine (Playtest,
Windows-DLL, GitHub-CI; Versions-Bump erst zum Release).
Dialog-Editor-Tiefe und Spawn-Katalog bleiben ohne Basis-
Configs nicht ehrlich validierbar, Trash-Rotation ist Nils'
Lösch-Entscheidung, Gruppen-Hierarchie/Pivot-Rotation ist ein
Konzeptthema. Größte lösbare Lücke nach Paket X (Multi-Move):
Multi-Select konnte gruppieren und verschieben, aber weder
löschen noch duplizieren — für den Promzone-Basis-Bau hieß das
weiter Einzelarbeit pro Objekt. Genau das wurde geschlossen.

### Multi-Delete + Multi-Duplicate (`group_delete`/`group_duplicate`)

- **Backend:** zwei neue Placement-Ops, atomar wie
  `group_move`: jede ID wird vor Mutation/Undo validiert
  (existiert, gleiches Level, keine gesperrte Gruppe; beim
  Duplizieren zusätzlich numerische Position, Δ-Cap
  ±10.000 m/Achse wie Multi-Move, Placed-Objects-Cap für die
  ganze Kopie statt Teilkopie), sonst verweigert die ganze Op
  ohne Teiländerung und ohne Undo-Verbrauch. Ein Undo-Schritt
  für alle, Redo stellt den Endstand wieder her. Gemeinsame
  Validierungs-Helper (`_placement_ids/_targets/_locked`)
  statt dritter Kopie der ID-Prüfung.
- **Identität der Kopien:** frische UUID-ID und eindeutiger
  Name (`<name>_copy_<uid8>`), alle übrigen Felder (Gruppe,
  Rotation, Scale, Mesh, Section) werden kopiert — aber
  **`story_id` wird auf Kopien geleert** und als
  `story_ids_cleared` gezählt/angezeigt: sie muss eindeutig
  bleiben, eine Kopie mit gleicher Story-ID hätte im Export
  zwei Objekte mit einer Identität erzeugt. Originale bleiben
  unverändert.
- **UI:** „Duplicate Selected (N)“ / „Delete Selected (N)“
  unter der Move-Δ-Zeile im bestehenden Placement-Panel
  (Tab-Layout unverändert). Duplizieren nutzt die Δ-Felder als
  Kopier-Offset (0/0/0 = Kopie an gleicher Stelle); die Kopien
  werden die neue Auswahl, damit Move Selected sie direkt
  verschieben kann. Löschen fragt vorher mit Namen (max. 10 +
  Restzähler) und Undo-Hinweis. Kein optimistisches lokales
  Ändern: bei Verweigerung zeigt die Liste die unveränderte
  Wahrheit. Auswahl-Label/Tooltips ehrlich angepasst
  („Set Group, Move, Duplicate and Delete Selected apply to
  all; rotate/scale need a single selection“).

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte Kopie
aus `git archive HEAD` außerhalb des Repos, kein Mount
(Level-Geom/Textur-404 ehrlich), Server nur 127.0.0.1:8793,
danach beendet. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-y/`.

- 3 Objekte per API platziert (Gruppe „Base“, eines mit
  `story_id`), Reload, alle 3 in der echten Liste
  multi-selektiert („Duplicate/Delete Selected (3)“, Label
  ehrlich, `01`), ΔX=10 eingetragen, echter Duplicate-Button
  → 6 Objekte, Kopien exakt bei x=10/12/14 mit
  `_copy_`-Namen, `story_id` der Kopie leer (Original
  behält sie), Kopien sind die Auswahl, Toast nennt die
  geleerte Story-ID (`02`).
- Echter Delete-Button → Bestätigungsdialog mit den drei
  Kopienamen (Wortlaut im `qa-results.json`) → nur die 3
  Originale bleiben, Auswahl leer (`03`). Gruppe per API
  gesperrt, Delete erneut geklickt → 400, alle 3 Objekte
  unverändert (`04`).
- 0 Page-Errors; Responses ≥400 nur die Mount-404s + der
  absichtliche Lock-400. Ehrlich: erster QA-Lauf scheiterte
  am First-Launch-Setup-Wizard, der nach dem Reload wieder
  erschien und den Duplicate-Button blockierte; zweiter Lauf
  schloss ihn per echtem Close-Button.

### Tests

`tests/test_paket_y_multidelete_duplicate.py` (7 Tests):
Multi-Delete atomar + ein Undo + Redo, 9 Delete- und 9
Duplicate-Verweigerungsfälle ohne Mutation/Undo (fehlend,
falsches Level, leer/falscher Typ, ID-Cap, Lock, korrupte
Position, NaN/Bool/Δ-Cap), Duplicate-Offset + frische
Identität + `story_id`-Leerung + Original unverändert,
Null-Offset-Kopie, Placed-Cap verweigert die ganze Kopie,
Frontend-Wiring. Gesamtsuite: 663 → **670 grün**
(1 env-gated Skip), Node-Syntaxchecks (alle `frontend/*.js`)
sauber. Ruff hier nicht installiert (CI prüft).

### Offene Punkte / nächster Schritt

Unverändert Blocker 1 (Playtest an Nils' Installation, jetzt
inkl. Multi-Delete/-Duplicate), Blocker 2 (DLL-Neubau),
Blocker 3 (Versions-Bump), Blocker 5 (GitHub-CI). Weiter
offen, bewusst: Gruppen-Hierarchie/Rotation um Pivot,
Dialog-Editor-Tiefe + Spawn-Katalog (brauchen Basis-Configs),
Trash-/Originals-Rotation (Nils' Entscheidung), globale
Stores (Migration). Go/No-Go unverändert: **GO für
Alpha-Vorbereitung, No-Go für Tag/Release.** Nächster Schritt:
Abschluss-Backup aktualisieren, dann Nils' Playtest nach
`docs/PLAYTEST.md`.

## Paket Z: Pivot-Rotation für Multi-Select + Härtungsreste (20.12.2026, Nacht)

### Priorisierung (ehrlich)

Die Release-Blocker brauchen weiter Nils' Maschine (Playtest,
Windows-DLL, GitHub-CI; Versions-Bump erst zum Release).
Dialog-Editor-Tiefe und Spawn-Katalog bleiben ohne Basis-
Configs nicht ehrlich validierbar, Trash-Rotation ist Nils'
Lösch-Entscheidung, Gruppen-Hierarchie ein Konzeptthema.
Größte lösbare Lücke nach Paket Y (Multi-Delete/-Duplicate):
Multi-Select konnte gruppieren, verschieben, kopieren und
löschen, aber eine gebaute Basis (z. B. Promzone-Bahnhof)
nicht als Ganzes drehen. Genau das wurde geschlossen.
Bewusst **nicht** gebaut: Multi-Scale um den Pivot — `scale`
ist nicht Teil des Lua-Spawn-Exports, eine Auswahl-Skalierung
würde eine In-Game-Wirkung versprechen, die es nicht gibt.
Scale bleibt Einzelobjekt und ist so beschriftet.

### Pivot-Rotation (`group_rotate`)

- **Backend:** neue Placement-Op `group_rotate` (ids +
  `angle_deg`, Cap ±3.600°, normalisiert auf (−180, 180]):
  jedes Objekt rotiert um das Auswahlzentrum (Mittelwert
  X/Z der dedupten Auswahl, Höhe unverändert), der eigene
  Yaw (`rot_y`) dreht um denselben Winkel mit und wird auf
  (−180, 180] normalisiert. Atomar wie `group_move`: jede ID
  wird vor Mutation/Undo validiert (existiert, gleiches
  Level, numerische Position **und** numerischer Yaw, keine
  gesperrte Gruppe), sonst verweigert die ganze Rotation
  ohne Teiländerung und ohne Undo-Verbrauch. Ein
  Undo-Schritt für alle, Redo stellt den Endstand wieder
  her. Volle Drehung bzw. ein Winkel, der keinen gerundeten
  Wert ändert, ist ehrlicher No-op ohne Undo-Verbrauch
  (auch bei Lock, wie das Null-Delta bei `group_move`).
  LVID/GVID-Rebind nur für Objekte, deren Position sich
  wirklich bewegt hat (Einzelobjekt rotiert auf der Stelle,
  kein Rebind-Aufruf), außerhalb des State-Locks, mit
  ehrlichem `ai_rebound`-Zähler. Antwort nennt Pivot und
  normalisierten Winkel.
- **Vorzeichen-Konvention (geprüft, nicht geraten):** Der
  Viewport rendert `rotation.y = rot_y` Grad bei Position
  `(x, y, z)` (Three.js), also gilt für den Offset
  `dx' = dx·cos + dz·sin`, `dz' = −dx·sin + dz·cos`
  (+90°: `(dx, dz) → (dz, −dx)`). Der Export schreibt
  `yaw_rad = radians(rot_y)` — dieselbe Größe, die der
  Viewport zeigt. Ob die Engine das Yaw-Vorzeichen gleich
  interpretiert, ist eine Alt-Frage aller Rotation im
  Studio und bleibt Playtest-Sache (Blocker 1); Paket Z
  führt keine neue Divergenz zwischen Anzeige und Export
  ein.
- **UI:** „Rotate Δ°“-Zeile + „Rotate Selected (N)“ zwischen
  Move-Δ- und Duplicate/Delete-Zeile im bestehenden
  Placement-Panel (Tab-Layout unverändert), Default 45°.
  Kein optimistisches lokales Rotieren: bei Verweigerung
  zeigt der Viewport die unrotierte Wahrheit. Toast nennt
  Winkel, Auswahlzentrum und AI-Rebind-Zähler.

### Härtungsreste (klein, aber echt)

- **Veraltete Ehrlichkeits-Texte:** Auswahl-Label,
  Listen-Tooltip, Single-Selection-Guard und Handbuch
  behaupteten noch „rotate/delete need a single selection“
  bzw. „multi-select applies to Set Group and Move Selected
  only“ — seit Paket Y falsch. Alle Texte nennen jetzt
  Set Group/Move/Rotate/Duplicate/Delete; nur Scale braucht
  eine Einzelauswahl.
- **Leeres Δ-Feld ist keine stille 0:** Move/Duplicate
  parsten mit `Number("") === 0`; ein geleertes Feld
  bewegte/kopierte um ein nie getipptes Delta. Jetzt
  gemeinsamer strikter Parser (`placedDeltaValues`), leeres
  Feld = ehrlicher Fehler-Toast; gleiches Verhalten beim
  Rotationswinkel.
- **`group_move` nutzt die gemeinsamen Validierungs-Helper**
  (`_placement_ids/_targets/_locked` aus Paket Y) statt der
  zweiten Kopie der ID-/Lock-Prüfung, die von
  Delete/Duplicate/Rotate hätte wegdriften können.
  Meldungen und Reihenfolge (Null-Delta-No-op vor Lock)
  unverändert, Paket-X-Tests decken es ab.

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte Kopie
aus `git archive HEAD` außerhalb des Repos, kein Mount
(Level-Geom/Textur-404 ehrlich), Server nur 127.0.0.1:8792,
danach beendet. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-z/`.

- 3 Objekte per API platziert ((0,2,0) rot 0, (4,2,0) rot 10,
  (2,2,4) rot −20, Gruppe „Base“), Reload, alle 3 in der
  echten Liste multi-selektiert („Rotate Selected (3)“,
  Label ehrlich inkl. Rotate, `01`), Winkel 90 eingetragen,
  echter Button-Klick → Positionen exakt (0.667, 3.333),
  (0.667, −0.667), (4.667, 1.333) um Pivot (2, 1.333),
  Yaws 90/100/70, Höhe unverändert, Toast nennt Pivot und
  „AI ids rebound for 0“ (kein AI-Graph ohne Mount, ehrlich
  0) (`02`).
- Gruppe per API gesperrt, Rotate erneut geklickt → 400,
  Positionen/Yaws unverändert (`03`). Winkel-Feld geleert,
  Rotate geklickt → ehrlicher Toast „angle must be a number
  (degrees, empty is not 0)“, keine Änderung (`04`).
- 0 Page-Errors; Responses ≥400 nur die Mount-404s + der
  absichtliche Lock-400.

### Tests

`tests/test_paket_z_pivot_rotate.py` (8 Tests): 90°-Rotation
um das Zentrum inkl. ID-Dedupe (kein doppeltes Pivot-
Gewicht), Yaw-Normalisierung, ein Undo + Redo; Schwerpunkt-
und Abstandserhaltung bei 37°; Winkel-Normalisierung
(270°→−90°, ±180°-Halbdrehung) + Einzelobjekt auf der
Stelle; volle Drehung/Winz-Winkel als No-op ohne Undo
(auch gesperrt); 12 Verweigerungsfälle ohne Mutation/Undo
(fehlend, falsches Level, leer/falscher Typ, ID-Cap, Lock,
NaN/Inf/Bool/Winkel-Cap); korrupte Position/Yaw verweigert;
AI-Rebind ehrlich gezählt (2 bei Erfolg, 0 bei Fehler, kein
Aufruf beim Einzelobjekt); Frontend-/Handbuch-Wiring inkl.
Abwesenheit der veralteten Texte. Gesamtsuite: 670 →
**678 grün** (1 env-gated Skip), Node-Syntaxchecks (alle
`frontend/*.js`) sauber. Ruff hier nicht installiert
(CI prüft).

### Offene Punkte / nächster Schritt

Unverändert Blocker 1 (Playtest an Nils' Installation, jetzt
inkl. Pivot-Rotation und der Yaw-Vorzeichen-Frage in der
Engine), Blocker 2 (DLL-Neubau), Blocker 3 (Versions-Bump),
Blocker 5 (GitHub-CI). Weiter offen, bewusst:
Gruppen-Hierarchie, Multi-Scale (erst sinnvoll, wenn
`scale` in den Export kommt), Dialog-Editor-Tiefe +
Spawn-Katalog (brauchen Basis-Configs), Trash-/Originals-
Rotation (Nils' Entscheidung), globale Stores (Migration).
Go/No-Go unverändert: **GO für Alpha-Vorbereitung, No-Go für
Tag/Release.** Nächster Schritt: Abschluss-Backup
aktualisieren, dann Nils' Playtest nach `docs/PLAYTEST.md`.

## Paket AA: Scale-Ehrlichkeit statt Fake-Export + Härtung (20.12.2026, Nacht)

### Prüfung: Kann `scale` ehrlich in Export/Lua landen? Nein.

Geprüft, nicht geraten:

- Der Engine-Spawn-Record trägt nur Position + Angle
  (`backend/spawn_parser.py`: `position`, `angle`, LVID/GVID,
  Section/Name — kein Scale-Feld in `all.spawn`/`level.spawn`).
- Das Lua-Spawn-Muster ist vollständig
  `alife_create(section, pos, lvid, gvid)` + `se_obj.angle`
  (Placed-Objekte und Spawn-Overrides). Ein Scale-Parameter
  oder Setter existiert darin nicht.
- In den Addon-Testdaten (`~/workspace/testdata/new-levels-053/`,
  nur gelesen, nichts committet: 167 LTX, 6 Scripts) und im
  ganzen Repo: **0 Treffer** für `set_scale`, `visual_scale`
  oder `scale_factor`. Es gibt also kein belegtes Engine-Muster,
  auf das ein Export ehrlich aufsetzen könnte.
- Ein erfundenes Lua-Feld `scale = …` in der Spawn-Tabelle wäre
  ein Fake (die Engine liest es nie), ein skaliertes OGF-Klon-
  Verfahren wäre ein eigenes, unvalidiertes Großprojekt.
  **Entscheidung: kein Scale-Export, kein Multi-Scale.** Scale
  bleibt Einzelobjekt-Editor-Faktor — aber der stille Verlust
  wird geschlossen (unten).

### Stiller Verlust geschlossen

Vorher: Scale wurde persistiert, im Viewport gezeigt und per
Rotate/Scale-Button/Gizmo geändert, fiel im Export aber
kommentarlos weg — und die `lua_gen`-Warnungen wurden im
Export-Gate gar nicht übernommen. Jetzt:

- **Lua-Generierung** (`project_service.generate_lua_spawn_script`):
  jedes Objekt mit `scale != 1` (inkl. ungültigem Legacy-Scale
  wie `"huge"`/Bool/NaN) wird namentlich in `warnings` genannt
  (max. 10 + Restzähler), als `scale_not_exported_count`/
  `scale_not_exported` (Cap 50) strukturiert zurückgegeben und
  als `-- WARNING:`-Kommentar in den Script-Header geschrieben.
  Die Spawn-Tabelle enthält weiterhin **kein** Scale-Feld.
  `simulate_lua_spawn_script` reicht Warnungen durch (auch im
  Lupa-missing-Pfad).
- **Export-Gate** (`export_project_to_db0`): `lua_gen`-Warnungen
  landen jetzt in den Gate-Warnungen, Scale als
  `PLACED_SCALE_NOT_EXPORTABLE`, Rest als `PLACED_LUA_WARNING`.
  Export bleibt möglich (Warnung, kein Blocker), meldet aber
  ehrlich, dass skalierte Objekte in-game mit Scale 1 spawnen.
- **UI-Warnung:** gelbe Warnbox im Placement-Panel mit exakter
  Zahl („Warning: N placed object(s) here have editor scale
  != 1 … they spawn at scale 1 in-game (export warns too)“),
  aktualisiert bei jedem Listen-Render; Auswahl-Label,
  Rotate/Scale-Button-Tooltip, Scale-Gizmo-Tooltip, Handbuch
  und Toast nach Rotate/Scale („Scale is now X (editor-only
  …)“) sagen dasselbe. Lua-Placer-Simulation und
  „Generate Lua“ zeigen die Backend-Warnungen im Badge/Toast.
- **Scale-Bounds:** `place`/`update`/`rotate_scale` verweigern
  Scale außerhalb 0,05–20 vor Mutation/Undo (0/negativ/riesig
  wurde vorher still persistiert und machte Objekte unsichtbar
  bzw. viewport-sprengend). Rotation wendet sich bei
  verweigertem Scale nicht halb an. Legacy-Scale außerhalb der
  Bounds in alten States bleibt lesbar und wird von der
  Export-Warnung genannt statt weggeworfen.

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte Kopie
aus `git archive HEAD` außerhalb des Repos, kein Mount
(Level-Geom/Textur-404 ehrlich), Server nur 127.0.0.1:8791,
danach beendet. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-aa/`.
Ehrlich: erster QA-Lauf scheiterte am Session-Token (401 bei
API-Calls ohne Cookie); zweiter Lauf über Browser-Fetch.

- 2 Objekte per API platziert (`paket_aa_big` Scale 2,
  `paket_aa_normal` Scale 1), Place mit Scale 0 → 400 mit
  ehrlicher Meldung, Lua-Generierung →
  `scale_not_exported_count: 1`, Warnung nennt `paket_aa_big
  (scale 2.0)`, Header-WARNING im Script, kein `scale =` in
  der Spawn-Tabelle.
- Reload, Map-Tab: gelbe Warnbox sichtbar mit exakter Zahl
  (`01`), skaliertes Objekt in der echten Liste selektiert,
  echter Rotate/Scale-Klick → Scale 2,3, Rot 45°, Toast
  „Scale is now 2.3 (editor-only … spawns at scale 1
  in-game)“, Warnbox bleibt (`02`).
- 0 Page-Errors; Responses ≥400 nur die Mount-404s + der
  absichtliche Scale-400.

### Tests

`tests/test_paket_aa_scale_honesty.py` (7 Tests): Bounds bei
Place (0/negativ/0,01/20,5/1000 verweigert ohne Undo,
0,05/1/1,15/20 ok), Update atomar (verweigerter Scale dreht
nicht halb, ein Undo stellt Scale wieder her), Lua nennt
skalierte + ungültige Objekte und erfindet kein Scale-Feld,
Scale 1 bleibt still, .db0-Export (Subprozess, isolierte
Root) trägt `PLACED_SCALE_NOT_EXPORTABLE` mit Namen,
Frontend-/Handbuch-Wiring inkl. Abwesenheit einer
`group_scale`-Op. Gesamtsuite: 678 → **685 grün**
(1 env-gated Skip), Node-Syntaxchecks (alle `frontend/*.js`)
sauber. Ruff hier nicht installiert (CI prüft).

### Offene Punkte / nächster Schritt

Unverändert Blocker 1 (Playtest an Nils' Installation, jetzt
inkl. Scale-Warnung: skaliertes Objekt exportieren und
in-game Scale 1 + Export-Warnung prüfen), Blocker 2
(DLL-Neubau), Blocker 3 (Versions-Bump), Blocker 5
(GitHub-CI). Scale-Export/Multi-Scale bleiben bewusst
ungebaut, bis ein belegtes Engine-Muster existiert (z. B.
aus Nils' Basis-Configs/Scripts) — dann wäre es ein eigenes
Paket mit In-Game-Validierung. Weiter offen, bewusst:
Gruppen-Hierarchie, Dialog-Editor-Tiefe + Spawn-Katalog
(brauchen Basis-Configs), Trash-/Originals-Rotation (Nils'
Entscheidung), globale Stores (Migration). Go/No-Go
unverändert: **GO für Alpha-Vorbereitung, No-Go für
Tag/Release.** Nächster Schritt: Abschluss-Backup
aktualisieren, dann Nils' Playtest nach `docs/PLAYTEST.md`.

## Paket AB: Echter AI-Node-Snap statt 0,7-m-Raster-Fake (20.12.2026, Nacht)

### Priorisierung (ehrlich)

Die Release-Blocker brauchen weiter Nils' Maschine (Playtest,
Windows-DLL, GitHub-CI; Versions-Bump erst zum Release).
Gruppen-Hierarchie ist ein Konzeptthema, Dialog-Editor-Tiefe +
Spawn-Katalog brauchen Basis-Configs, Trash-Rotation ist Nils'
Lösch-Entscheidung, globale Stores eine Migration. Größter
lösbarer Ehrlichkeits-Fund aus der Audit-Usability-Tabelle
(P1 „echter AI-Snap“): Die Checkbox „Vertex/AI-Snap“ versprach
„snaps to the nearest AI NavMesh node or CFORM vertex while
dragging“, tat aber nur X/Z auf ein 0,7-m-Raster runden — für
platzierte Objekte und Spawns sogar mit zwei verschiedenen
Formeln (`round(sx*0.7)/0.7` vs. `round(sx/0.7)*0.7`), ganz
ohne AI-Daten. Die Nearest-Node-API existierte bereits und
liefert `node_pos`/`distance`/`level_vertex_id`.

### Umgesetzt

- **Echter AI-Node-Snap:** Checkbox heißt jetzt „AI-Node Snap
  (G)“. Mit **Ground (G)** bewegt sich die Auswahl (platziertes
  Objekt oder Level-Spawn) exakt auf den nächsten echten
  `level.ai`-Node (X/Z = `node_pos`, Höhe = Ground-Raycast,
  ohne Ground-Hit ehrlich die Navmesh-Höhe mit Ansage im
  Toast). Der AI-Node schlägt das Grid (Grid-Rundung würde das
  Objekt wieder vom Node schieben). Toast nennt Node-ID und
  Distanz. Beim Gizmo-Draggen snappt die Checkbox weiter nur
  die Höhe auf den Boden — so steht es jetzt auch im Tooltip
  und Handbuch, statt „while dragging“ zu versprechen.
- **Ehrliche Verweigerungen statt Fake:** kein gemountetes
  `level.ai` (404), nächster Node > 10 m entfernt (Off-
  Navmesh, Snap wäre ein Teleport), kaputte API-Antwort oder
  Auswahl-/Level-Wechsel während des Fetch → Fehler-Toast,
  **nichts bewegt sich** (Fetch läuft vor jeder Mutation).
  Statische Visuals: Ansage „gilt für platzierte
  Objekte/Spawns, nicht statische Visuals — nur Ground-Snap“
  statt stillem Raster unter AI-Label. Kein Ground-Hit ohne
  AI-Snap ist jetzt ebenfalls ein ehrlicher Toast statt
  stillem Nichtstun.
- **Backend-Funde beim Verdrahten:** Der Python-Fallback-
  Scanner in `ai_graph.find_nearest_ai_node` (Maschinen ohne
  native Lib) las `rec_size`-25-Records (`level.ai` v13)
  falsch: XZ auf 3 Bytes trunkiert, Y ein Byte zu früh —
  falsche Nodes/Höhen. Jetzt gleiches Layout wie C-Scanner
  und Point-Cloud. Außerdem fehlte im Fallback die
  `game_vertex_id`, die der Native-Pfad liefert; Placement-
  Rebinds behielten dort still eine stale GVID. Kein lesbarer
  Record ergibt einen Fehler statt erfundenem Node 0.
- **QA-Fund:** Nach dem Snap zeigte das Listen-Label weiter
  die alten Koordinaten; die Liste wird jetzt neu gerendert.

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte Kopie
außerhalb des Repos mit synthetischem `level.ai` (v13, 2
Nodes) als Mount-Ersatz — **keine** echten Spieldaten, kein
Testdaten-Commit. Server nur 127.0.0.1:8790, danach beendet.
Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-ab/`.
Ehrlich: zwei QA-Anläufe scheiterten an QA-Fehlern (Map-Tab
nicht aktiv, falscher Placement-Endpunkt in der QA), der
dritte lief sauber.

- Objekt per API bei (2.2, 5, 2.8) platziert, in der echten
  Liste selektiert, „AI-Node Snap (G)“ angehakt (`01`), echter
  Ground-(G)-Klick → Objekt exakt auf Node 0 bei (2, 3.098, 3),
  LVID 0, Toast „Snapped … onto AI node 0 (0.28m away)“,
  Listen-Label zeigt die neuen Koordinaten (`02`).
- Objekt per API auf (100, 5, 100) bewegt (off-navmesh),
  Reload, selektiert, Ground (G) → roter Toast „nearest AI
  node is 130.1m away (limit 10m) -- selection is off the
  navmesh, nothing moved“, Position unverändert (`03`).
- 0 Page-Errors; Responses ≥400 nur die ehrlichen
  Textur-404s ohne Mount (Terrain-Splat/Atlas).

### Tests

`tests/test_paket_ab_ai_snap.py` (8 Tests): synthetisches
`level.ai` v13/rec25 (Node-Position + Y, der alte Fallback
hätte Y=0 geliefert) und rec23, GVID im Fallback wie nativ,
fehlendes `level.ai` = Fehler statt Node 0, Native-vs.-
Python-Übereinstimmung (ID/Position/Distanz) für beide
Record-Größen, Frontend-Wiring inkl. Abwesenheit der
0,7-m-Formeln und des alten Labels, Handbuch-Eintrag.
Gesamtsuite: 685 → **693 grün** (1 env-gated Skip),
Node-Syntaxchecks (alle `frontend/*.js` + Inline-Skript)
sauber. Ruff hier nicht installiert (CI prüft).

### Offene Punkte / nächster Schritt

Unverändert Blocker 1 (Playtest an Nils' Installation, jetzt
inkl. AI-Node-Snap an einem echten Level: Node-Distanz/Toast
plausibel, NPC auf Node spawnt sauber), Blocker 2
(DLL-Neubau), Blocker 3 (Versions-Bump), Blocker 5
(GitHub-CI). Weiter offen, bewusst: Gruppen-Hierarchie,
Dialog-Editor-Tiefe + Spawn-Katalog (brauchen Basis-Configs),
Trash-/Originals-Rotation (Nils' Entscheidung), globale
Stores (Migration), Hover-Highlight und Align/Distribute für
Multi-Select (nächste lösbare Editor-Kandidaten). Go/No-Go
unverändert: **GO für Alpha-Vorbereitung, No-Go für
Tag/Release.** Nächster Schritt: Abschluss-Backup
aktualisieren, dann Nils' Playtest nach `docs/PLAYTEST.md`.

## Paket AC: Align/Distribute + Hover-Highlight + Härtung (20.12.2026, Nacht)

### Priorisierung (ehrlich)

Die Release-Blocker brauchen weiter Nils' Maschine (Playtest,
Windows-DLL, GitHub-CI; Versions-Bump erst zum Release).
Gruppen-Hierarchie ist ein Konzeptthema, Dialog-Editor-Tiefe +
Spawn-Katalog brauchen Basis-Configs, Trash-Rotation ist Nils'
Lösch-Entscheidung, globale Stores eine Migration. Größte
lösbare Editor-Kandidaten aus Paket AB: Align/Distribute für
Multi-Select und Hover-Highlight. Beide gebaut, plus zwei
Härtungsfunde aus derselben Ecke (unten).

### Umgesetzt

- **Align/Distribute (Backend `group_align`/`group_distribute`,
  atomar wie Move/Rotate):** Align (≥ 2 Objekte) setzt die
  Achsen-Koordinate (X/Y/Z) aller Selektierten auf Minimum,
  Mittelwert oder Maximum der Auswahl; Distribute (≥ 3) verteilt
  gleichmäßig zwischen den aktuellen Extremen (Endpunkte
  bleiben, Reihenfolge entlang der Achse bleibt, Ties per ID
  deterministisch). Ehrlich: ausgerichtet wird der
  **Objekt-Ursprung**, nicht die Mesh-Kante — das Backend hat
  keine Mesh-Bounding-Boxes, also verspricht die UI auch keine
  Kanten-Ausrichtung („object origin“ in Tooltip/Toast/
  Handbuch). Alle IDs werden vor Mutation/Undo validiert
  (existiert, gleiches Level, numerische Position, nicht in
  gesperrter Gruppe); ein Undo-Schritt; bereits
  ausgerichtet/gleichmäßig bzw. Spanne 0 ist ein ehrlicher
  No-op ohne Undo-Verbrauch (auch gesperrt, wie Rotates volle
  Drehung); `changed_count` zählt nur wirklich Bewegte;
  AI-IDs werden nur für Bewegte neu gebunden und ehrlich
  gezählt. Zu wenige Objekte, falsche Achse/Modus, fehlende/
  fremde/gesperrte Objekte und korrupte Positionen verweigern
  ganz, ohne Mutation.
- **UI:** Achsen- (X/Y/Z) und Modus-Auswahl (Min/Centre/Max)
  plus „Align Selected (N)“/„Distribute Selected (N)“ im
  Placement-Panel, ehrliche Toasts („Aligned 4 of 4 object(s)
  to X=5 (mean, object origin)“, „step 3.333m, endpoints
  stayed“, No-op- und Mindestanzahl-Ansagen), Auswahl-Label,
  Listen-Tooltip und Handbuch aktualisiert. Kein optimistisches
  lokales Verschieben: bei Verweigerung zeigt der Viewport die
  unbewegte Wahrheit.
- **Hover-Highlight:** `onMapPointerMove` raycastete platzierte
  Objekte schon immer, löste aber nur Spawn-/Patrol-Hits auf —
  platzierte Objekte hatten weder Tooltip noch Cursor noch
  Highlight und verdeckten den Spawn dahinter (nur `hits[0]`
  wurde geprüft). Jetzt gewinnt der erste auflösbare Hit
  (nächster zuerst); platzierte Objekte und Spawns zeigen
  Tooltip (Name/Section/Gruppe/Position bzw. Auswahl-Status)
  plus bernsteinfarbenen Hover-Ring (getrennt vom grünen
  Auswahl-Ring, ohne Pick-IDs, kann sich nicht selbst
  selektieren); Patrol-Linien sind jetzt wirklich in den
  Raycast-Targets (ihr Tooltip war toter Code). Hover wird
  zentral gelöscht (`clearStudioHover`): kein Hit,
  Pointer-Leave, Place-/Quest-Pick-Modus und Gizmo-Drag (dort
  würde der Ring dem gezogenen Objekt hinterherjagen).
  `window.studioHover` macht den Zustand prüfbar.
- **Härtungsfunde:** (1) Nicht-primäre Multi-Selektierte sahen
  im 3D unselektiert aus (nur Primary grün) — jetzt violette
  Ringe/Käfige, Primary bleibt grün mit Gizmo. (2) `F` (Focus)
  zerstörte die Multi-Selektion (Reset auf `[primary]`) und
  flog nur zum Primary — jetzt bleibt die Selektion bestehen
  und die Kamera rahmt die ganze Auswahl (Distanz wächst mit
  der Spanne, gedeckelt).

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte Kopie
aus `git archive HEAD` außerhalb des Repos, kein Mount
(Level-Geom/Textur-404 ehrlich), Server nur 127.0.0.1:8792,
danach beendet. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-ac/`.
Ehrlich: erster QA-Lauf scheiterte an `networkidle` (Polling
erreicht das nie), zweiter Lauf sauber; in der Konsole steht
ein vorbestehender `QA_AUTO_ERROR` aus dem `qa_auto`-Pfad
(`studio_pro_tabs.js`), 0 Page-Errors.

- 4 Objekte per API platziert (X 0/1/9/10), echte
  Multi-Selektion in der Liste, Label + Buttons zeigen
  „Align/Distribute Selected (4)“, violette + grüne Ringe
  (`01`). Echter Align-Klick (X, Centre) → alle X=5, Undo
  stellt 0/1/9/10 wieder her (`02`). Echter Distribute-Klick
  → 0 / 3,333 / 6,667 / 10, Toast „Distributed 2 of 4 …
  step 3.333m, endpoints stayed“ (`03`).
- Maus auf die projizierte Position von `paket_ac_b`: Tooltip
  „paket_ac_b / Section: quest_case_01 / Pos: 3.333, 2, 0 /
  In multi-selection“, bernsteinfarbener Ring sichtbar,
  `studioHover = {kind: "placed", id: …}` (`04`); Maus weg →
  Hover `null`.
- Responses ≥400 nur Mount-/QA-404s ohne Spieldaten.

### Tests

`tests/test_paket_ac_align_distribute_hover.py` (11 Tests):
Align-Mean inkl. ID-Dedupe (kein doppeltes Mean-Gewicht),
ein Undo + Redo, andere Achsen unberührt; Min/Max/Y-Achse
mit ehrlichem `changed_count`/`moved_ids`; No-op auch
gesperrt; 11 Verweigerungsfälle ohne Mutation/Undo (zu
wenig, fehlend, falsches Level, Lock, Dedupe < 2, ID-Cap,
falsche/fehlende Achse, falscher Modus); korrupte Position;
Distribute gleichmäßig mit Endpunkten/Reihenfolge, Z-Achse +
Ties, No-ops (Spanne 0, schon gleichmäßig) und
Verweigerungen; AI-Rebind nur für Bewegte (1 von 3) und 0
beim No-op; Frontend-/Handbuch-Wiring inkl. Hover- und
F-`keepMulti`. Gesamtsuite: 693 → **704 grün**
(1 env-gated Skip), Node-Syntaxchecks (alle `frontend/*.js`
+ Inline-Skripte) sauber. Ruff hier nicht installiert
(CI prüft).

### Offene Punkte / nächster Schritt

Unverändert Blocker 1 (Playtest an Nils' Installation, jetzt
inkl. Align/Distribute an einer echten Basis, Hover-Ring/
Tooltip und F-Rahmung der Multi-Selektion), Blocker 2
(DLL-Neubau), Blocker 3 (Versions-Bump), Blocker 5
(GitHub-CI). Weiter offen, bewusst: Gruppen-Hierarchie,
Dialog-Editor-Tiefe + Spawn-Katalog (brauchen Basis-Configs),
Trash-/Originals-Rotation (Nils' Entscheidung), globale
Stores (Migration), Mesh-Kanten-Align (bräuchte
Bounding-Boxes im Backend). Go/No-Go unverändert: **GO für
Alpha-Vorbereitung, No-Go für Tag/Release.** Nächster
Schritt: Abschluss-Backup aktualisieren, dann Nils' Playtest
nach `docs/PLAYTEST.md`.

## Paket AD: Array-Platzierung + Duplicate-AI-Rebind + ehrliche Trunkierung + dynamische Near-Plane (20.12.2026, Nacht)

### Priorisierung (ehrlich)

Die Release-Blocker brauchen weiter Nils' Maschine (Playtest,
Windows-DLL, GitHub-CI; Versions-Bump erst zum Release).
Gruppen-Hierarchie ist ein Konzeptthema, Dialog-Editor-Tiefe +
Spawn-Katalog brauchen Basis-Configs, Trash-Rotation ist Nils'
Lösch-Entscheidung, globale Stores eine Migration,
Mesh-Kanten-Align bräuchte Bounding-Boxes im Backend.
Größter lösbarer Editor-Kandidat aus der Audit-Usability-
Tabelle („Platzieren: kein Array/Copy-Paste“): Array-
Platzierung für Reihen (Zaunpfosten, Lampen, Kisten) statt
N Duplicate+Move-Runden. Beim Verdrahten kam ein echter Bug
ans Licht (Duplicate-AI-IDs, unten); dazu zwei stille
Trunkierungen und die fixe 1-m-Near-Plane aus derselben
Tabelle („Near-Plane 1 m clippt Nahinspektion“).

### Umgesetzt

- **Array (Backend `group_array`, atomar wie Move/Rotate/
  Align):** N zusätzliche Kopien (1–100) pro selektiertem
  Objekt, jede einen Move-Δ-Schritt weiter; Kopien behalten
  Gruppe/Rotation/Scale, frische IDs/Namen (`_array<i>_`),
  `story_id` geleert und gezählt, Kopien werden die
  Auswahl, ein Undo-Schritt. Alle IDs/Positionen/Lock/
  Count/Schritt werden vor Mutation/Undo validiert;
  Count muss eine echte ganze Zahl sein (kein `"3"`, kein
  2,5, kein Bool), Schritt 0/0/0 wird verweigert (Kopien
  würden auf den Originalen stapeln), Gesamtspanne pro
  Achse ≤ 10.000 m (Tippfehler-Schutz wie `group_move`),
  Placed-Object-Limit verweigert das ganze Array.
- **Duplicate-Bug gefixt:** Duplicate-Kopien erbten LVID/GVID
  der Quelle, auch bei 50 m Offset — der Lua-Export
  (`alife_create(section, pos, lvid, gvid)`) spawnte sie mit
  AI-IDs der Quellposition. Duplicate und Array binden die
  AI-IDs jetzt pro Kopie an deren Position neu
  (`_rebind_placed_ai`, Callback nie unter dem State-Lock)
  und melden `ai_rebound` ehrlich in API, Toast und Log;
  ohne `level.ai` bleiben die geerbten IDs und die Zahl
  sagt 0 statt Erfolg zu behaupten.
- **UI:** „Array copies“-Feld + „Array Selected (N)“ im
  Placement-Panel (Schritt = Move-Δ-Felder), ehrliche
  Toasts/Verweigerungen (leere Felder sind keine stille 0),
  Auswahl-Label, Listen-Tooltip und Handbuch aktualisiert.
  Kein optimistisches lokales Kopieren.
- **Ehrliche Trunkierung:** Die Spawn-Liste renderte still
  nur die ersten 350 Einträge (Promzone: 975 Spawns, Liste
  endete kommentarlos bei 350) und Patrouillen still nur
  400 Linien. Jetzt Fußnote „Showing first 350 of N spawns
  — filter … all spawns are in the 3D view“, ehrlicher
  Leerzustand („No spawns match“) und Meta-Zeile
  „Patrols shown 400/N“, wenn gekappt.
- **Dynamische Near-Plane:** fixe 1 m Near-Plane clippte
  Nahinspektion; fixe 0,05 m würde über ein ganzes Level
  z-fighten. Near folgt jetzt der Orbit-Distanz
  (`clamp(dist/200, 0,05, 1,0)`, Update nur bei >20 %
  Abweichung): Übersicht ~1 m wie bisher, nah 0,05 m.

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte Kopie
der getrackten Dateien außerhalb des Repos, kein Mount
(Level-Geom/Textur-404 ehrlich), Server nur 127.0.0.1:8793,
danach beendet. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-ad/`.
Ehrlich: erster QA-Lauf scheiterte am First-Launch-Setup-
Modal (blockierte die Felder) und am falschen Tab-Klick;
zweiter Lauf sauber, dritter nur für einen ehrlichen
Trunkierungs-Screenshot.

- 2 Objekte per API platziert (`paket_ad_post` x=0,
  `paket_ad_lamp` x=10, Gruppe „Paket AD“, mit story_id),
  echte Multi-Selektion, Label + „Array Selected (2)“
  (`01`). Schritt Δ=(2,0,1), Copies=3, echter Array-Klick →
  6 Kopien exakt bei x/z 2/1, 4/2, 6/3 und 12/1, 14/2,
  16/3, story_ids geleert (6), Kopien selektiert, Toast +
  Log nennen `ai_rebound 0` ehrlich (kein Mount) (`02`).
- Schritt auf 0/0/0, echter Klick → rote Verweigerung
  „copies would stack on the originals“, Objektzahl bleibt
  8 (`03`).
- Spawn-Liste mit 400 synthetischen Einträgen: 350 Items +
  Fußnote „Showing first 350 of 400 spawns“ sichtbar
  (`04`, DOM + Screenshot).
- Near-Plane gemessen: Übersicht 1,0 → Kamera 3 m vor
  Ziel 0,05 → Übersicht wieder 1,0.
- 0 Page-Errors; Responses ≥400 nur die Mount-404s ohne
  Spieldaten (Geom/CFORM/AI/Terrain-Splat).

### Tests

`tests/test_paket_ad_array_honesty.py` (7 Tests): Array
2 Quellen × 3 Schritte (Positionen, Gruppe/Rotation
erhalten, story_id geleert+gezählt, ein Undo/Redo),
AI-Rebind pro Kopie + ehrliche 0 bei Callback-Fehler,
Duplicate-Rebind-Regression (50-m-Kopie bekommt frische
LVID/GVID statt geerbter), 13 Verweigerungsfälle ohne
Mutation/Undo (Count 0/101/2,5/"3"/Bool/fehlend, Null-
Schritt, Spanne, Lock, fehlend, falsches Level), Placed-
Limit + korrupte Position, Frontend-/Handbuch-Wiring inkl.
Trunkierungs- und Near-Plane-Tokens. Gesamtsuite:
704 → **711 grün** (1 env-gated Skip), Node-Syntaxchecks
(alle `frontend/*.js` + Inline-Skripte) sauber. Ruff hier
nicht installiert (CI prüft).

### Offene Punkte / nächster Schritt

Unverändert Blocker 1 (Playtest an Nils' Installation, jetzt
inkl. Array-Reihe an einer echten Basis, Duplicate/Array-
AI-Rebind mit gemountetem `level.ai`, Spawn-Listen-Fußnote
an Promzone mit 975 Spawns, Nahinspektion ohne Clipping/
Z-Fighting), Blocker 2 (DLL-Neubau), Blocker 3
(Versions-Bump), Blocker 5 (GitHub-CI). Weiter offen,
bewusst: Gruppen-Hierarchie, Dialog-Editor-Tiefe +
Spawn-Katalog (brauchen Basis-Configs), Trash-/Originals-
Rotation (Nils' Entscheidung), globale Stores (Migration),
Mesh-Kanten-Align (bräuchte Bounding-Boxes im Backend),
Drag aus der Liste / Copy-Paste über Levels (Array deckt
den Reihen-Fall; Level-übergreifendes Paste wäre ein
eigenes Konzept mit GVID/LVID-Frage). Go/No-Go unverändert:
**GO für Alpha-Vorbereitung, No-Go für Tag/Release.**
Nächster Schritt: Abschluss-Backup aktualisieren, dann
Nils' Playtest nach `docs/PLAYTEST.md`.

## Paket AE: Copy/Paste (auch level-übergreifend) + Select All + letzte stille Trunkierungen (20.12.2026, Nacht)

### Priorisierung (ehrlich)

Die Release-Blocker brauchen weiter Nils' Maschine (Playtest,
Windows-DLL, GitHub-CI; Versions-Bump erst zum Release).
Gruppen-Hierarchie ist ein Konzeptthema, Dialog-Editor-Tiefe +
Spawn-Katalog brauchen Basis-Configs, Trash-Rotation ist Nils'
Lösch-Entscheidung, globale Stores eine Migration,
Mesh-Kanten-Align bräuchte Bounding-Boxes im Backend.
Größter lösbarer Editor-Kandidat: die zweite Hälfte der
Audit-Usability-Zeile „Platzieren: kein Array/Copy-Paste“ —
Paket AD schloss Array, Copy/Paste blieb offen, inklusive der
dort ausdrücklich offenen GVID/LVID-Frage beim
level-übergreifenden Paste. Genau die wird hier ehrlich
beantwortet statt umgangen. Dazu Select All (fehlte komplett)
und die letzten stillen Trunkierungen aus derselben Ecke.

### Umgesetzt

- **Copy/Paste (Backend `group_paste`, atomar wie Move/Rotate/
  Align/Array):** Das Frontend hält einen Clipboard-Snapshot
  der Selektion (`window.studioPlacedClipboard`), der den
  Level-Wechsel überlebt; Paste fügt ihn ins aktuelle Level
  ein, Offset = Move-Δ-Felder. Jede Clipboard-Zeile wird vor
  Mutation/Undo strikt validiert (Section nicht leer,
  String-Caps, Positionen/Yaw/Scale echte endliche Zahlen —
  kein `"1"`, kein Bool, kein NaN/Inf; Scale-Bounds
  0,05–20; max. 1.000 Objekte; Offset ±10.000 m;
  Placed-Limit und gesperrte Zielgruppe verweigern das ganze
  Paste). Frische IDs/Namen (`_paste_…`), Gruppe/Rotation/
  Scale/Mesh/Kategorie bleiben, ein Undo-Schritt, die
  eingefügten Objekte werden die Auswahl.
- **GVID/LVID ehrlich gelöst:** Clipboard-AI-IDs werden
  **nie gelesen** (sie gehören zur Quellposition/dem
  Quell-Level). Eingefügte Objekte starten bei LVID/GVID 0
  und werden an der Paste-Position neu gebunden
  (`_rebind_placed_ai`, Callback nie unter dem State-Lock);
  `ai_ids_missing` meldet exakt, wie viele ohne frische IDs
  blieben (kein `level.ai` gemountet) — API, Toast (Warnung
  statt Erfolgs-Grün) und Log sagen das, statt Export-IDs zu
  behaupten, die es nicht gibt. `story_id` wird nie
  eingefügt, sondern geleert und gezählt. `cross_level`/
  `source_level` machen den Level-Wechsel im Toast sichtbar.
- **UI:** „Copy Selected (N)“/„Paste (N)“/„Select All“ im
  Placement-Panel (Tab-Layout unverändert), Ctrl+C/Ctrl+V/
  Ctrl+A im Map-Tab (Textfelder behalten natives
  Copy/Paste, eine echte Text-Selektion behält natives
  Ctrl+C; Ctrl+V greift nur bei gefülltem Clipboard).
  Auswahl-Label, Listen-Tooltip, Single-Selection-Guard,
  Shortcut-Zeile und Handbuch aktualisiert. Kein
  optimistisches lokales Einfügen.
- **Select All:** selektiert die Objekte, die Suche/
  Gruppenfilter auf dem Level zeigen, und der Toast nennt
  gefiltert-vs-gesamt („Selected 2 of 5 … filter active“)
  statt eine gefilterte Auswahl als ganzes Level zu
  verkaufen; Leerzustand ehrlich.
- **Letzte stille Trunkierungen:** Partikel-Liste renderte
  still nur 300, SDK-0.7-Liste still nur 250 Einträge —
  jetzt Fußnote mit exakten Zahlen plus ehrlicher
  Leerzustand. Schwerer: die Graph-Validierung schickte
  still nur die ersten 2.000 Spawns ans Backend, eine
  Referenz auf Spawn 2.001+ sah unaufgelöst aus; jetzt gehen
  alle Spawns des Levels mit (nur Name/Section/Story-ID).

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte Kopie
aus `git archive HEAD` außerhalb des Repos, kein Mount,
Server nur 127.0.0.1:8794, danach beendet. Screenshots +
`qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-ae/`.

- 2 Objekte per API platziert (`paket_ae_a` mit story_id,
  `paket_ae_b`, Gruppe „Paket AE“), echter Select-All-Klick
  → beide selektiert, Label nennt Copy, „Copy Selected (2)“
  (`01`). Echter Copy-Klick → Clipboard 2 Objekte,
  „Paste (2)“. Move Δ = 3/0/4, echter Paste-Klick → Kopien
  exakt bei (3,2,4) und (9,2,4), story_id geleert,
  LVID/GVID 0/0, Kopien selektiert, Toast ehrlich „AI ids
  rebound for 0, 2 without fresh AI ids (no level.ai
  mounted …); story_id cleared on 1“ (`02`). Ctrl+V per
  Tastatur → 6 Objekte (`03`).
- 0 Page-Errors, 0 Responses ≥ 400 (kein Level geladen,
  also keine Mount-404s in diesem Lauf).

### Tests

`tests/test_paket_ae_copy_paste.py` (8 Tests): Paste mit
Offset/frischen IDs/story_id-Leerung/AI-ehrlich-0, ein Undo
+ Redo; Cross-Level-Paste bindet AI-IDs neu und ignoriert
Clipboard-IDs (111/222 → 777/888 vom Callback);
gesperrte Zielgruppe verweigert ganz ohne Mutation/Undo;
16 Verweigerungsfälle (leer/kein List/Cap/Section leer+Typ/
Name-/Gruppen-Cap/String-/Bool-/NaN-/Inf-Position/
Scale-Bounds/String-Yaw/fehlendes X) plus Offset- und
Source-Level-Fehler, alle ohne Mutation/Undo; Placed-Limit;
Defaults für optionale Felder; Frontend-/Handbuch-Wiring
inkl. Abwesenheit der 2.000er-Slice und der neuen
Trunkierungs-Fußnoten. Gesamtsuite: 711 → **719 grün**
(1 env-gated Skip), Node-Syntaxchecks (alle `frontend/*.js`)
sauber. Ruff hier nicht installiert (CI prüft).

### Offene Punkte / nächster Schritt

Unverändert Blocker 1 (Playtest an Nils' Installation, jetzt
inkl. Copy/Paste einer Basis in ein anderes Level mit
gemountetem `level.ai`: Toast muss volle AI-Rebind-Zahl
melden und die Objekte in-game am Paste-Ort spawnen),
Blocker 2 (DLL-Neubau), Blocker 3 (Versions-Bump), Blocker 5
(GitHub-CI). Weiter offen, bewusst: Gruppen-Hierarchie,
Dialog-Editor-Tiefe + Spawn-Katalog (brauchen
Basis-Configs), Trash-/Originals-Rotation (Nils'
Entscheidung), globale Stores (Migration), Mesh-Kanten-Align
(bräuchte Bounding-Boxes im Backend), Drag aus der Liste
(Copy/Paste deckt den Transfer-Fall; Drag wäre reine
Bedienungs-Variante), Clipboard-Persistenz über
Browser-Neustart (bewusst in-memory; ein persistentes
Clipboard bräuchte ein eigenes Konzept mit
Projekt-/Level-Bezug). Go/No-Go unverändert: **GO für
Alpha-Vorbereitung, No-Go für Tag/Release.** Nächster
Schritt: Abschluss-Backup aktualisieren, dann Nils'
Playtest nach `docs/PLAYTEST.md`.

## Paket AF: History-Panel mit Jump + Eden-RMB-WASD-Fly (20.12.2026, Nacht)

### Priorisierung (ehrlich)

Die Release-Blocker brauchen weiter Nils' Maschine (Playtest,
Windows-DLL, GitHub-CI; Versions-Bump erst zum Release).
Gruppen-Hierarchie ist ein Konzeptthema, Dialog-Editor-Tiefe +
Spawn-Katalog brauchen Basis-Configs, Trash-Rotation ist Nils'
Lösch-Entscheidung, globale Stores eine Migration,
Mesh-Kanten-Align bräuchte Bounding-Boxes im Backend. Die
größten lösbaren Punkte aus der Audit-Usability-Tabelle waren
zwei P1-Zeilen: „kein History-Panel“ (die eine History existierte
seit Phase 1.6, war aber unsichtbar — man musste blind Ctrl+Z
drücken) und „kein WASD-Fly“ (nur Pfeiltasten; Audit forderte
ausdrücklich „WASD-Fly mit RMB-Hold wie Eden“).

### Umgesetzt

- **History-Panel** (rechter Inspector im Map-Tab, einklappbar,
  Tab-Layout unverändert): listet die eine History mit Kind
  (placed/spawn/graph/visual) + Label, Undo neueste zuerst,
  Redo nächste zuerst, Summary nennt Counts + nächsten Undo.
  Klick auf einen Eintrag springt dorthin (Undo/Redo aller
  Schritte bis einschließlich dieses Eintrags). Rendering nur
  per `textContent` (Labels enthalten Nutzer-Objektnamen, kein
  `innerHTML` im History-Modul), max. 30 Zeilen pro Richtung
  mit ehrlicher Fußnote („Ctrl+Z/Y reaches all of them“),
  ehrlicher Leerzustand, Buttons während laufendem Undo
  deaktiviert.
- **Jump im History-Kern** (`jump(direction, steps)` in
  `studio_history.js`, DOM-frei und per Node echt getestet):
  Schritte laufen strikt nacheinander über denselben
  `applyDirection`-Pfad wie Ctrl+Z/Y (gleiche Reihenfolge,
  Busy-Guard, Ablehnung pro Eintrag). Die erste Verweigerung
  stoppt den Jump — spätere Einträge werden nicht übersprungen —
  und Toast/Ergebnis nennen ehrlich `applied/requested` statt
  Fake-Erfolg. Falsche Richtung/Schrittzahl (0, negativ, 1,5,
  String) wird ohne Mutation abgelehnt.
- **Eden-RMB-Fly:** Rechte Maustaste auf dem Map-Canvas halten
  = Mouse-Look (Yaw/Pitch, Pitch auf ±89° geklemmt, kein
  Kamera-Flip), WASD fliegt, Q/E sinken/steigen, Shift schnell
  (gleiche Geschwindigkeiten wie Pfeiltasten). Nur während des
  Holds: ohne RMB behalten W/E/S/Q ihre Gizmo-/Director-
  Bedeutung. Loslassen oder Fenster-Blur löscht die Fly-Tasten
  (kein Drift durch hängende Taste), Kontextmenü unterdrückt,
  Play-Mode unberührt. Ehrlicher Tradeoff: RMB ist jetzt Fly
  statt OrbitControls-Pan; Pan bleibt per Ctrl/Cmd+LMB-Drag —
  HUD, Handbuch und Shortcut-Fenster sagen das ausdrücklich
  (vorher stand dort „right-click pan“).

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte Kopie
aus `git archive HEAD` außerhalb des Repos, kein Mount
(Level-404 ehrlich), Server nur 127.0.0.1:8795, danach
beendet. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-af/`.
Ehrlich: zwei QA-Läufe scheiterten an Testfehlern (falscher
Start-Tab bzw. First-Launch-Settings-Modal blockierte den
Klick), dritter Lauf sauber.

- 3 Objekte über die echte UI-Funktion platziert, History-Panel
  zeigt „3 undo / 0 redo“ + 3 `placed`-Zeilen neueste zuerst
  (`01`). Echter Klick auf die älteste Zeile → Jump-Undo
  3 Schritte, 0 Objekte, Toast „Undo: 3 steps“, Panel zeigt
  0/3 mit Redo-Zeilen in Next-first-Reihenfolge (`02`).
  Klick auf die letzte Redo-Zeile → Jump-Redo 3 Schritte,
  3 Objekte zurück, Toast „Redo: 3 steps“ (`03`).
- RMB auf dem Canvas gehalten (`studioRmbFlyActive() === true`),
  Maus bewegt + W 0,9 s gehalten → Kamera exakt 28,8 m bewegt
  (Position + Ziel gemessen), nach Loslassen `false` (`04`).
  Danach E → Gizmo „rotate“, W ohne RMB → Gizmo „translate“
  und Kamera bewegt sich 0,0 m (W ist kein Fly ohne Hold).
- 0 Page-Errors; Responses ≥400 nur die 4 Mount-404s ohne
  Spieldaten (CFORM/Geom/AI/Terrain-Splat).

### Tests

`tests/history_node_test.js` um 3 echte Node-Checks erweitert
(Jump Undo/Redo in Reihenfolge inkl. Label/Counts; Jump stoppt
an erster Verweigerung, überspringt nichts, meldet partial
1/3; falsche Richtung/Schrittzahlen ohne Mutation, Jump über
das Stack-Ende ehrlich partial). Neu
`tests/test_paket_af_history_fly.py` (10 Tests): Panel-Element,
textContent-only-Rendering, ehrliche Cap-Fußnote, Jump-Toast,
RMB=Fly statt Pan + Pan auf Ctrl+LMB, WASD nur während Hold,
Release/Blur löscht Tasten, Pitch-Klemme/Kontextmenü,
HUD-/Handbuch-Ehrlichkeit. Gesamtsuite: 719 → **729 grün**
(1 env-gated Skip), Node-Syntaxchecks (alle `frontend/*.js`)
sauber. Ruff hier nicht installiert (CI prüft).

### Offene Punkte / nächster Schritt

Unverändert Blocker 1 (Playtest an Nils' Installation, jetzt
inkl. History-Panel-Jump an einer echten Basis und
RMB-WASD-Fly-Gefühl: Look-Sensitivität 0,0035 rad/px und
Pan-Wechsel auf Ctrl+LMB sind Nils' Abnahme), Blocker 2
(DLL-Neubau), Blocker 3 (Versions-Bump), Blocker 5
(GitHub-CI). Weiter offen, bewusst: Gruppen-Hierarchie,
Dialog-Editor-Tiefe + Spawn-Katalog (brauchen Basis-Configs),
Trash-/Originals-Rotation (Nils' Entscheidung), globale
Stores (Migration), Mesh-Kanten-Align (bräuchte
Bounding-Boxes im Backend), Drag aus der Liste,
Clipboard-Persistenz, Plain-Texturmodus für alle Klassen,
History-Persistenz über Browser-Neustart (Panel zeigt die
In-Memory-History; platzierte Objekte werden nach Reload aus
dem Backend geseedet wie bisher). Go/No-Go unverändert:
**GO für Alpha-Vorbereitung, No-Go für Tag/Release.**
Nächster Schritt: Abschluss-Backup aktualisieren, dann Nils'
Playtest nach `docs/PLAYTEST.md`.

## Paket AG: Plain-Texturmodus + Gizmo World/Local + Clipboard-Persistenz (20.12.2026, Nacht)

### Priorisierung (ehrlich)

Release-Blocker brauchen weiter Nils' Maschine (Playtest,
Windows-DLL, GitHub-CI; Versions-Bump erst zum Release).
Gruppen-Hierarchie/Global-Stores sind Konzept/Migration,
Dialog-Tiefe + Spawn-Katalog brauchen Basis-Configs,
Trash-Rotation ist Nils' Lösch-Entscheidung, Mesh-Kanten-Align
bräuchte Bounding-Boxes im Backend, History-Persistenz ein
eigenes Restore-Konzept, Drag aus der Liste ein größerer
Interaktions-Umbau. Die größten hier lösbaren Reste waren:
(1) P1 „echte Texturmodi (Plain/Textur/Wireframe für alle
Klassen)“ — Wireframe gab es, Plain fehlte komplett;
(2) Audit-Tabelle „kein Local/World-Toggle“ am Gizmo;
(3) offener AF-Punkt „Clipboard-Persistenz“ (Clipboard starb
beim Browser-Neustart).

### Umgesetzt

- **Plain-Modus** (Layers-Menü, „Plain (no textures)“):
  versteckt Texturen an Level-Geometrie (CFORM-Klassen inkl.
  Atlas-Seiten und Terrain-Splat), Spawn-OGFs und platzierten
  Objekten. Pro Material werden `map`/`color`/`vertexColors`
  gestasht und beim Ausschalten exakt wiederhergestellt
  (WeakMap, kein Leak über Level-Wechsel). Weiß-getintete
  Textur-Materialien fallen auf das Fallback-Grau `0xb8c2cc`
  zurück statt auszubrennen, andere Tints bleiben; Terrain
  zeigt in Plain wieder seine Vertex-Farben. Materialien ohne
  Map (Marker, Ringe, Cages, Fallbacks) werden nie angefasst —
  Selektionsfarben können nicht versehentlich plattgemacht
  werden; Tooltip/Handbuch nennen diese Grenze (Ghost bleibt
  texturiert). Spät eintreffende Materialien (Atlas-Seiten,
  Splat, Spawn-/Placed-OGFs) laufen erneut durch
  `toggleMapLayers()` und joinen den aktuellen Modus statt
  texturiert aufzuploppen — das fixt nebenbei, dass spät
  geladene Placed-OGFs auch Wireframe ignorierten.
- **Gizmo World/Local** (Toolbar-Select): World = Kartenachsen,
  Local = Achsen des selektierten (gedrehten) Objekts, per
  `TransformControls.setSpace`. Wahl wird im Browser gemerkt
  (`localStorage`), korrupte Werte fallen ehrlich auf World
  zurück. Scale bleibt in TransformControls immer lokal —
  Select-Tooltip und Handbuch sagen es, statt Local für Scale
  zu versprechen.
- **Clipboard-Persistenz:** Copy speichert das Placed-Clipboard
  zusätzlich in `localStorage` (nur dieser Browser, nichts
  verlässt die Maschine), `story_id` wird nie persistiert.
  Restore nur bei bestandener Validierung mit denselben
  Caps wie das Backend (≤1000 Objekte, String-Caps, endliche
  Zahlen, Scale 0,05–20, Section nicht leer) — korrupt/
  übergroß wird ignoriert, nie halb restored. Storage
  blockiert/voll: Copy geht weiter für die Session, der Toast
  sagt ehrlich, dass es nicht persistiert wurde.

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte Kopie
des Arbeitsbaums außerhalb des Repos, kein Mount (Level-404
ehrlich), Server nur 127.0.0.1:8796, danach beendet.
Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-ag/`.
Ehrlich: erster QA-Lauf scheiterte am Start-Tab (Handbuch statt
Map, wie bei AF), zweiter Lauf sauber. Ohne Mount gibt es keine
echte Level-Textur, deshalb wurde eine synthetische texturierte
Box als CFORM-Mesh eingehängt — geprüft ist damit der echte
Material-Stash/Restore-Pfad in der Seite, nicht die Optik an
echten Atlas-Texturen (das bleibt Nils' Playtest).

- Texturierte Box (`01`) → Plain per echter Checkbox an: Box
  grau, `map === null`, Farbe `b8c2cc` (`02`) → Plain aus:
  exakt dieselbe Textur zurück (`map === tex`), Farbe wieder
  weiß (`03`).
- Gizmo-Select auf Local: `transformControl.space === 'local'`,
  in `localStorage` gespeichert (`04`).
- 2 Objekte platziert, Select All + Copy (427 Byte Storage,
  keine `story_id` darin), Seite neu geladen: Clipboard
  restored (2 Objekte, Quelle `l01_escape`), Gizmo weiter
  Local (Select + Control), Paste mit Δ10/0/0 → 4 Objekte,
  Toast ehrlich „AI ids rebound for 0, 2 without fresh AI ids
  (no level.ai mounted …)“ (`05`).
- 0 Page-Errors; Responses ≥400 nur die Mount-404s ohne
  Spieldaten (CFORM/Geom/AI/Terrain-Splat, je 2× wegen Reload).

### Tests

Neu `tests/test_paket_ag_plain_gizmo_clipboard.py` (7 Tests):
die drei Logik-Kerne werden aus den ausgelieferten Frontend-
Dateien extrahiert und echt unter Node ausgeführt (Plain-
Stash/Restore inkl. Tint-/Marker-Schutz und Idempotenz;
Gizmo local/world/korrupter Wert; Clipboard-Restore gültig
inkl. `story_id`-Drop sowie 10 korrupte/übergroße Fälle, die
alle `null` liefern), dazu Wiring-/Handbuch-Pins.
`test_wireframe_state_reapplied_after_atlas` prüft jetzt die
ganze `toggleMapLayers`-Funktion statt eines 1200-Zeichen-
Fensters (Funktion ist durch Plain gewachsen).
Gesamtsuite: 729 → **736 grün** (1 env-gated Skip),
Node-Syntaxchecks aller `frontend/*.js` sauber. Ruff hier
nicht installiert (CI prüft).
Ehrlicher Umgebungs-Fund: der erste Suite-Lauf hatte 1 Error
(`No space left on device` im Streaming-Pack-Test), weil das
512-MB-`/tmp`-tmpfs mit alten Paket-Scratch-Kopien voll war
(3,1 MB frei). Nichts Fremdes gelöscht; Suite mit
`TMPDIR` im Workspace erneut gefahren → grün. Alte
`/tmp/paket-*`-Scratch-Kopien bei Gelegenheit aufräumen
(Entscheidung/Aktion außerhalb dieses Pakets).

### Offene Punkte / nächster Schritt

Unverändert Blocker 1 (Playtest an Nils' Installation, jetzt
inkl. Plain-Modus an echter Atlas-/Splat-Textur, Gizmo-Local-
Gefühl an gedrehten Objekten und Clipboard nach echtem
Browser-Neustart), Blocker 2 (DLL-Neubau), Blocker 3
(Versions-Bump), Blocker 5 (GitHub-CI). Weiter offen, bewusst:
Gruppen-Hierarchie, Dialog-Editor-Tiefe + Spawn-Katalog
(brauchen Basis-Configs), Trash-/Originals-Rotation (Nils'
Entscheidung), globale Stores (Migration), Mesh-Kanten-Align
(Bounding-Boxes im Backend), Drag aus der Liste,
History-Persistenz über Browser-Neustart (eigenes
Restore-Konzept). Go/No-Go unverändert: **GO für
Alpha-Vorbereitung, No-Go für Tag/Release.** Nächster Schritt:
Abschluss-Backup aktualisieren, dann Nils' Playtest nach
`docs/PLAYTEST.md`.

## Paket AH: Per-Objekt-Hide/Solo + Level-Load-Abbrechen + Cloner-Panel (20.12.2026, Nacht)

### Priorisierung (ehrlich)

Release-Blocker brauchen weiter Nils' Maschine (Playtest,
Windows-DLL, GitHub-CI; Versions-Bump erst zum Release).
Gruppen-Hierarchie/Global-Stores sind Konzept/Migration,
Dialog-Tiefe + Spawn-Katalog brauchen Basis-Configs,
Trash-Rotation ist Nils' Lösch-Entscheidung, Mesh-Kanten-Align
bräuchte Bounding-Boxes im Backend, History-Persistenz ein
eigenes Restore-Konzept, Drag aus der Liste ein größerer
Interaktions-Umbau. Die größten hier lösbaren Reste waren zwei
P1-Zeilen der Audit-Tabellen plus eine P2-Zeile:
(1) „Lade-Pipeline mit Progress/Abbrechen“ — Progress gibt es
seit Paket P, Abbrechen fehlte komplett (ein Kaltstart-Load
lief bis zum Ende oder Fehler, egal was man tat);
(2) „Quest-Item-Flow ohne Prompts“ — der Cloner waren drei
gestapelte `window.prompt()`-Dialoge ohne Vorschau, was
geschrieben wird; (3) Layer-Zeile „keine Per-Objekt-Hide/Solo“
— verstecken ging nur pro Gruppe.

### Umgesetzt

- **Per-Objekt-Hide/Solo/Show-All** (Backend-Op
  `object_visibility`, Modi hide/show/solo/show_all, atomar wie
  die anderen Gruppen-Ops): `hidden=true` steht am Objekt
  (fehlend = sichtbar), persistiert im Autosave, ein
  Undo-Schritt stellt die Sichtbarkeit des ganzen Levels
  wieder her. Editor-only wie Gruppen-Hide: versteckte Objekte
  bleiben in der Liste (Suffix `[hidden]`, exakte Zähler-Zeile
  im Panel) und in jedem Export. Sichtbarkeit ist eine
  Ansichtseinstellung, gesperrte Gruppen verweigern sie nicht
  (Gruppen-Hide kann eine gesperrte Gruppe schon verstecken).
  Alle IDs werden vor Mutation/Undo validiert (existiert,
  gleiches Level, Modus gültig); No-op ohne Undo-Verbrauch mit
  ehrlichem `changed_count 0`; Solo berührt andere Level nie.
  Kopien starten sichtbar (Duplicate/Array poppen `hidden`,
  Paste/Copy-Snapshot führen das Feld gar nicht) — eine gerade
  gemachte Kopie darf nicht unsichtbar sein, weil die Quelle
  versteckt war. Lade-Sanitize: nur `hidden=true` überlebt,
  Junk degradiert zu sichtbar statt ein unauffindbares Objekt
  zu verstecken; Autosave-Payload mit Nicht-Bool wird
  abgelehnt. UI: **Hide Selected / Solo Selected / Show All**
  im Placement-Panel mit Selektions-Zählern, kein
  optimistisches Verstecken (Viewport ändert sich erst nach
  Backend-Bestätigung), Toast nennt changed/hidden exakt.
- **Level-Load-Abbrechen:** **Cancel load**-Button an der
  Level-Meta-Zeile, nur während eines Loads sichtbar.
  `AbortController` stoppt die vier Level-Daten-Fetches
  (CFORM/Geom/AI/Spawns inkl. Body-Download); ein Abbruch
  mitten im Body wird als Abbruch gemeldet, nicht als kaputte
  Spawn-Liste. Ehrliche Grenze in Tooltip/Handbuch: schon
  gestartete Textur-Builds (TextureLoader hat kein Abort)
  können serverseitig zu Ende laufen und werden per
  Load-Token verworfen; der Viewport wurde fürs neue Level
  schon geleert, Save bleibt gesperrt, bis ein Level
  erfolgreich lädt — Meta-Zeile und Toast sagen genau das,
  statt ein halb geladenes Level zu behaupten.
- **Cloner-Panel statt Prompts:** Template-Select, Section-ID,
  Anzeigename, Live-Vorschau der exakt geschriebenen Section
  und String-ID (`inv_name = st_<section>_name`, Sanitizing
  wird angesagt), leere Section wird verweigert statt still
  durch einen Backend-Default ersetzt, Ergebnis-Zeile nennt
  Section/Template/`inv_name` und sagt ehrlich, wenn ein
  vorhandenes Custom-Item ersetzt wurde (`replaced`).
  **Bug-Fund dabei:** der alte Prompt-Flow schickte den
  Anzeigenamen als `inv_name` — der landete wörtlich in der
  LTX (`inv_name = Quest-Item (foo)`) und als XML-String-ID,
  wo eine String-ID hingehört. Das Panel schickt nur noch
  `name_en`; der Backend-Default `st_<section>_name` greift.
  In `studio_segment_nav.js` gibt es kein `window.prompt`
  mehr (die anderen Prompt-Stellen — Kamera-Bookmark,
  Mod-Archivname in `studio_pro_tabs.js` — bleiben bewusst
  offen, kleinerer Nutzen).

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte Kopie
der getrackten Dateien außerhalb des Repos, kein Mount
(Level-404 ehrlich), Server nur 127.0.0.1:8797, danach
beendet. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-ah/`.
Ehrlich: QA-Lauf 1 scheiterte am Cancel-Teil, weil der
Playwright-Route-Hold den CFORM-Fetch nicht hielt (Load
scheiterte vorher ehrlich mit 404, Button war schon weg);
Lauf 2 hielt den Fetch per In-Page-Stub (nie auflösend,
Reject bei Abort wie ein langsamer Request) und lief sauber;
in Lauf 2 war Solo noch ein No-op (das selektierte Objekt war
schon das einzig Sichtbare), deshalb Lauf 3 mit Solo auf ein
verstecktes Objekt — erst der beweist den Übergang.

- 3 Objekte per API platziert, a+b in der echten Liste
  selektiert, echter Hide-Klick → a+b `[hidden]` in der Liste,
  Zähler-Zeile „2 placed object(s) hidden…“, nur 1 Objekt in
  3D, Toast exakt (`01`). Solo auf das versteckte a → a
  sichtbar, b+c versteckt, 1 in 3D (`02`). Show All → 0
  versteckt, 3 in 3D, Zähler-Zeile weg (`03`).
- Item Cloner per echtem Button: Panel mit Template-Select,
  Section „My QA Case!“ → Vorschau „Will write [my_qa_case] …
  inv_name = st_my_qa_case_name (section ID was sanitized…)“
  (`04`), Clone → Status nennt Section + `inv_name` (`05`),
  zweiter Clone → „Replaced the existing custom item with
  this section ID.“
- Load mit gehaltenem CFORM-Fetch: Cancel-Button sichtbar
  (`06`), echter Klick → Meta „Level load cancelled
  (l01_escape) — viewport cleared, Save is blocked…“, Toast,
  `__levelLoading === false`, Button weg (`07`).
- 0 Page-Errors; Responses ≥400 nur die Mount-404s ohne
  Spieldaten (CFORM/Geom/AI/Terrain-Splat).

### Tests

Neu `tests/test_paket_ah_visibility_cancel_cloner.py`
(10 Tests): Hide/Show/Solo/Show-All inkl. No-op ohne Undo,
Solo lässt andere Level in Ruhe, ein Undo stellt die
Sichtbarkeit wieder her; 6 Verweigerungen ohne Mutation/Undo
(Modus falsch/fehlend, leere IDs, fehlend, falsches Level,
Nicht-String-ID); Duplicate-Kopie startet sichtbar;
Lade-Sanitize (nur `true` überlebt) + Payload-Ablehnung;
Quest-Wire-Logik echt unter Node (Per-Objekt- + Gruppen-Hide,
Junk-Wert bleibt sichtbar); Cloner-Validierung echt unter
Node (Sanitize wie Backend, `inv_name`-Ableitung, leere
Section/fehlendes Template verweigert) inkl. Abwesenheit von
`window.prompt(` und des alten `inv_name`-Payloads;
Wiring-Pins für Buttons/Cancel (alle vier Fetches tragen das
Signal) und Handbuch. Gesamtsuite: 736 → **746 grün**
(1 env-gated Skip), Node-Syntaxchecks aller `frontend/*.js`
sauber. Ruff hier nicht installiert (CI prüft). Suite mit
`TMPDIR` im Workspace gefahren (`/tmp`-tmpfs weiter voll,
siehe Paket AG; nichts Fremdes gelöscht).

### Offene Punkte / nächster Schritt

Unverändert Blocker 1 (Playtest an Nils' Installation, jetzt
inkl. Hide/Solo an einer echten Basis, Cancel bei einem
echten Kaltstart-Load mit Atlas-Build und Cloner-Panel mit
echtem Template — in-game prüfen, ob das geklonte Item mit
`st_<section>_name` seinen Namen zeigt), Blocker 2
(DLL-Neubau), Blocker 3 (Versions-Bump), Blocker 5
(GitHub-CI). Weiter offen, bewusst: Gruppen-Hierarchie,
Dialog-Editor-Tiefe + Spawn-Katalog (brauchen Basis-Configs),
Trash-/Originals-Rotation (Nils' Entscheidung), globale
Stores (Migration), Mesh-Kanten-Align (Bounding-Boxes im
Backend), Drag aus der Liste, History-Persistenz über
Browser-Neustart (eigenes Restore-Konzept), restliche
`prompt()`-Stellen (Kamera-Bookmark, Mod-Archivname).
Go/No-Go unverändert: **GO für Alpha-Vorbereitung, No-Go für
Tag/Release.** Nächster Schritt: Abschluss-Backup
aktualisieren, dann Nils' Playtest nach `docs/PLAYTEST.md`.

## Paket AI: Letzte prompt()-Flows weg — Mod-Archiv-Panel + Kamera-Bookmarks (20.12.2026, Nacht)

### Priorisierung (ehrlich)

Release-Blocker brauchen weiter Nils' Maschine (Playtest,
Windows-DLL, GitHub-CI; Versions-Bump erst zum Release).
Gruppen-Hierarchie/globale Stores sind Konzept/Migration,
Dialog-Tiefe + Spawn-Katalog brauchen Basis-Configs,
Trash-Rotation ist Nils' Lösch-Entscheidung, Mesh-Kanten-Align
bräuchte Bounding-Boxes im Backend, History-Persistenz ein
eigenes Restore-Konzept, Drag aus der Liste ein größerer
Interaktions-Umbau. Der größte hier lösbare Rest war das Paar,
das Paket AH ausdrücklich offen ließ: die letzten zwei
`window.prompt()`-Flows (Kamera-Bookmark, Mod-Archivname).
Beim Prüfen kamen echte Härtungslücken dazu statt nur
Dialog-Kosmetik: Version/Autor waren hartcodiert, der exakte
Zip-Dateiname (inkl. Sanitizing) war nirgends sichtbar, ein
Doppelklick rannte zwei Exporte auf dieselbe Datei, ein
Netzwerkfehler war eine unbehandelte Rejection ohne jede
Rückmeldung, Backend-Warnungen wurden im Erfolgs-Toast
verschwiegen, Bookmarks ließen sich nie löschen (die Liste
wuchs nur), doppelte Namen stapelten sich ununterscheidbar,
und ein `localStorage`-Fehler warf erst nach dem
In-Memory-Push (Bookmark schien gespeichert, war es nicht).

### Umgesetzt

- **Mod-Archiv-Panel statt Prompt:** **Export All Custom
  (.zip)** öffnet ein Panel (Name/Version/Autor editierbar,
  vorher hartcodiert `1.0.0`/`EternalPain`), Live-Vorschau des
  exakt geschriebenen `exports/<safe>_v<version>.zip`
  (Sanitizing wird angesagt; die JS-Kerne spiegeln
  `build_moddb_addon_zip` + `sanitize_component` exakt und
  werden im Test gegen die Backend-Implementierung geprüft),
  leerer/zu langer Name wird vor jedem Request verweigert
  statt still durch einen Backend-Default ersetzt, leerer
  Autor/Version werden als Backend-Default angesagt.
  Export-Button ist während des Laufs deaktiviert
  (Doppelklick-Race), Netzwerk-/JSON-Fehler landen in der
  Statuszeile („Nothing was downloaded“), Ergebniszeile nennt
  Datei/Größe/Dateizahl und zeigt Backend-Warnungen
  (vorher verschwiegen). Gleicher Dateiname ersetzt das alte
  Archiv — steht im Panel.
- **Bug-Fund dabei:** Der Single-Quest-Export
  (`exportSingleQuestMo2Zip`) gab bei `ok:false` still
  zurück und warf bei Netzwerk-/JSON-Fehlern unbehandelt —
  ein fehlgeschlagener Export sah exakt aus wie ein
  erfolgreicher, der nur noch nicht heruntergeladen hatte.
  Jetzt ehrlicher Fehler-Toast + Inspector-Zeile, Warnungen
  werden auch dort gezeigt. Version/Autor bleiben dort
  bewusst abgeleitet/hartcodiert (Name kommt aus der
  Quest-ID), nur die Fehler-Ehrlichkeit ist gefixt.
- **Kamera-Bookmarks ohne Prompt:** Namensfeld in der
  Map-Toolbar (Enter speichert, „View N“ vorbefüllt),
  **Save view**/**Delete view** (Löschen ging vorher gar
  nicht), doppelte Namen werden case-insensitiv verweigert
  statt überschrieben/gestapelt, Cap 100 Bookmarks / 80
  Zeichen pro Name, Lade-Sanitize verwirft Junk/Duplikate
  und kappt die Liste, `localStorage`-Fehler wird ehrlich
  gemeldet („kept for this session only … gone after a
  reload“ bzw. beim Löschen „may reappear“).
- Im gesamten Frontend gibt es jetzt kein `prompt(` mehr
  (Test pinnt das; die zwei `confirm()` für destruktive
  Aktionen — Multi-Delete, LTX-Override-Delete — bleiben
  bewusst). Handbuch um beide Flows ergänzt.

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte Kopie
der getrackten Dateien außerhalb des Repos, kein Mount
(Level-404 ehrlich), Server nur 127.0.0.1:8798, danach
beendet. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-ai/`.
Ehrlich: QA-Lauf 1 scheiterte, weil das
Erststart-Settings-Modal (kein Mount in der isolierten
Kopie) den Klick abfing; Lauf 2 schloss es über seinen
echten Close-Button und lief sauber.

- Echter Klick auf **Export All Custom (.zip)** → Panel,
  Name „My QA Mod!“ + Version „2.0 beta“ → Vorschau „Will
  write exports/My_QA_Mod_v2.0_beta.zip (name/version
  sanitized to this form)“ (`01`). Export → Download
  `My_QA_Mod_v2.0_beta.zip`, Status „Created … (6110 bytes,
  11 included file(s)). Warnings: Quest item mesh(es) not
  copied …“ — die Warnungen (fehlendes OGF ohne Mount)
  zeigt das Panel jetzt, der alte Toast verschwieg sie
  (`02`). Leerer Name → Vorschau + Status verweigern
  ehrlich, kein Request (`03`).
- Single-Quest-Export mit per Route abgebrochenem
  Export-Request → `{ok:false, error:"Failed to fetch"}` +
  Fehler-Toast statt Stille (`04`).
- Map-Tab: „QA Bahnhof“ ins Feld, echter **Save view**-Klick
  → Kamera-Pos (1), Toast, localStorage enthält Position/
  Target (`05`). Gleicher Name in anderer Schreibweise →
  verweigert, weiter 1 Eintrag (`06`). Eintrag wählen
  (Sprung), **Delete view** → Kamera-Pos (0),
  localStorage `[]` (`07`).
- 0 Page-Errors; Responses ≥400 nur die Mount-404s ohne
  Spieldaten (CFORM/Geom/AI/Terrain-Splat).

### Tests

Neu `tests/test_paket_ai_prompt_panels.py` (11 Tests): kein
`prompt(`-Aufruf mehr im gesamten Frontend; Mod-Archiv-Kern
echt unter Node, Vorschau-Dateiname gegen die
Backend-Sanitizer (`sanitize_component` importiert,
`safe_name`-Regex gespiegelt) für 6 Fälle inkl.
Pfad-/Sonderzeichen; Sanitized-Flag, Leer-/Überlängen-
Verweigerungen, Default-Ansage; Bookmark-Validierung
(Trim/Whitespace-Kollaps, leer, Duplikat case-insensitiv,
80-Zeichen, 100-Cap) und Lade-Sanitize (Junk/Duplikate/
NaN/Überlänge verworfen, Cap) echt unter Node;
Wiring-Pins für Panel/Buttons/Disabled/Warnungen,
Single-Quest-Fehler-Ehrlichkeit und Handbuch. Gesamtsuite:
746 → **757 grün** (1 env-gated Skip), Node-Syntaxchecks
aller `frontend/*.js` sauber. Ruff hier nicht installiert
(CI prüft). Suite mit `TMPDIR` im Workspace gefahren.

### Offene Punkte / nächster Schritt

Unverändert Blocker 1 (Playtest an Nils' Installation, jetzt
inkl. Mod-Archiv-Panel mit echtem Export/Warnungen und
Bookmark Save/Delete an einer echten Basis), Blocker 2
(DLL-Neubau), Blocker 3 (Versions-Bump), Blocker 5
(GitHub-CI). Weiter offen, bewusst: Gruppen-Hierarchie,
Dialog-Editor-Tiefe + Spawn-Katalog (brauchen Basis-Configs),
Trash-/Originals-Rotation (Nils' Entscheidung), globale
Stores (Migration), Mesh-Kanten-Align (Bounding-Boxes im
Backend), Drag aus der Liste, History-Persistenz über
Browser-Neustart (eigenes Restore-Konzept),
Single-Quest-Export-Version/Autor editierbar machen
(braucht Panel-Wiederverwendung mit Quest-Kontext).
Go/No-Go unverändert: **GO für Alpha-Vorbereitung, No-Go für
Tag/Release.** Nächster Schritt: Abschluss-Backup
aktualisieren, dann Nils' Playtest nach `docs/PLAYTEST.md`.

## Paket AJ — Single-Quest-Export Panel (2026-12-20)

Single-Quest-Export nutzt jetzt dasselbe Mod-Archiv-Panel wie
Export-All: Name, Version und Autor editierbar, Live-Vorschau des
exakten Zip-Dateinamens inkl. Sanitizing-Ansage, Validierung vor
Request, Doppelklick-Schutz, Warnungen sichtbar. Vorher hartcodiert
`1.0.0`/`EternalPain`. QA-Automation (`qa_auto`) behält den
direkten Pfad mit den alten Defaults. 4 neue Tests, Suite 761 grün.
Offen unverändert: Blocker 1 Playtest, 2 DLL, 3 Versions-Bump, 5 CI.

## Paket AK: Ehrliche Fehler statt Fake-Erfolg (20.12.2026, Nacht)

### Priorisierung (ehrlich)

Release-Blocker brauchen weiter Nils' Maschine (Playtest,
Windows-DLL, GitHub-CI; Versions-Bump erst zum Release).
Gruppen-Hierarchie/globale Stores sind Konzept/Migration,
Dialog-Tiefe + Spawn-Katalog brauchen Basis-Configs,
Trash-Rotation ist Nils' Lösch-Entscheidung, Mesh-Kanten-Align
bräuchte Bounding-Boxes im Backend, Drag aus der Liste ein
größerer Interaktions-Umbau, History-Persistenz ein eigenes
Restore-Konzept. Beim Scan nach den größten hier lösbaren
Resten kamen echte Fehler statt Kosmetik heraus — vier
Fake-Erfolg-/Stille-Tod-Pfade plus ein Test-/Cache-Bug:

### Umgesetzt

- **Graph-Autosave starb still für immer:** Ein Netzwerk-Throw
  in `persistGraphNow` rejectete die Save-Chain selbst; der
  Debounce-Caller schluckt Rejections, also lief danach kein
  Autosave mehr, ohne jede Meldung. Jetzt wird der Throw
  gefangen, einmal pro Graph-Zustand ehrlich getoastet
  („Graph not saved … autosave will retry on the next edit“),
  die Signatur bleibt dirty (nächster Edit/Flush retryt) und
  die Chain bleibt am Leben. Restore eines gespeicherten
  Graphen meldet einen Netzwerkfehler jetzt per Toast statt
  nur in der Konsole (frischer Graph ohne Hinweis, dass ein
  gespeicherter nicht geladen werden konnte).
- **Validation-Badge log „OK“:** Scheiterte die Live-
  Validierung (Netzwerk/JSON/HTTP), blieb das alte
  „Validation: OK“ stehen und die vorab gesetzte Signatur
  blockierte jeden Retry desselben Graphen. Jetzt:
  Badge „Validation: unavailable“, Panel sagt „The graph was
  not checked — this is not an OK result“, Signatur wird
  gelöscht (Retry beim nächsten Edit/Schedule), Caller
  bekommen ehrlich `{ok:false}` statt eines stale Resultats.
- **Copy-Buttons behaupteten „Copied“:** Launch-Command
  (Play-in-Engine), Quest-Snippets, Console-Log und Lua-Script
  toasteten Erfolg unabhängig vom Clipboard-Ergebnis (fehlende
  API oder Reject = stiller Fake-Erfolg, teils unbehandelte
  Rejection). Neuer Shared-Helper `studioCopyText` in
  `studio_utils.js`: Erfolg erst nach erfolgreichem Write,
  leerer Text wird verweigert (würde das Clipboard des Users
  leeren), Fehler landen im Toast mit manueller Alternative.
- **Letzte native `confirm()`-Dialoge weg:** Multi-Delete und
  LTX-Override-Delete fragen jetzt im In-App-Dialog
  (`studioConfirm`, Shared-Utils): Titel/Message nur per
  `textContent` (Objekt-/Dateinamen werden nie als HTML
  geparst), Cancel ist fokussiert, Esc/Backdrop = Cancel,
  Fokus kehrt zum Auslöser zurück, parallele Aufrufe queuen
  statt zu stapeln, ohne DOM wird nie auto-bestätigt. Im
  Frontend gibt es jetzt weder `prompt(` noch
  `window.confirm(`/`window.alert(`.
- **Cache-Registry + AJ-Test-Isolation (Fund beim Suite-Lauf):**
  Die volle Suite (`unittest discover`) war rot
  (`test_invalidation_clears_real_module_caches`), isoliert
  grün. Ursache: Der AJ-Test importierte
  `backend.quest_logic_service` — eine zweite Modulinstanz,
  deren Cache-Invalidator die Registrierung der ersten
  Instanz ersetzte (`register_cache_invalidator` = replace),
  sodass deren `STRING_CACHE` nie mehr invalidiert wurde.
  Außerdem schrieb der AJ-Test echt ins Repo
  (`qa_aj_quest` in `index/quests_custom_overrides.json`,
  Zip in `exports/`). Fixes: Registry behält jetzt alle
  distinkten Invalidatoren pro Name (doppelt leeren ist
  harmlos, einen auslassen nicht); AJ-Test importiert das
  Top-Level-Modul wie alle anderen Suiten und schreibt nur
  noch in ein Temp-Verzeichnis.

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte Kopie
der getrackten Dateien außerhalb des Repos, kein Mount
(Level-404 ehrlich), Server nur 127.0.0.1:8799, danach
beendet. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-ak/`.
Ehrlich: erster QA-Lauf prüfte den Lua-Copy-Button, der ohne
geöffnetes Projekt-Panel nicht im DOM ist (Klick ins Leere,
kein Fake-Pass — Ergebnis war `false`/`null`); zweiter Lauf
nutzte den echten Console-Copy-Button und lief sauber.

- Validate-Request per Route abgebrochen →
  `{ok:false, error:"Failed to fetch"}`, Badge
  „Validation: unavailable“, Panel ehrlich (`01`); Route
  wieder frei → Retry liefert `error_count 0`, Badge
  „Validation: OK“ (`02`).
- Confirm-Dialog mit HTML im Titel/Message: wörtlich als Text
  gerendert, kein `<img>` injiziert, kein `onerror` gefeuert,
  Cancel fokussiert (`03`), Esc → `false`, Overlay weg.
- Echter Delete-Selected-Flow (2 Objekte selektiert): Dialog
  nennt Zahl + Namen (HTML im Namen als Text, `04`), Cancel →
  `{ok:false, cancelled:true}`, beide Objekte bleiben.
- Clipboard-Write rejectet („denied by QA“) → Toast
  „Copy failed (denied by QA) …“, kein „copied“-Fake (`05`);
  Write ok → Log-Inhalt wirklich übergeben + Erfolgs-Toast
  (`06`).
- 0 Page-Errors; Responses ≥400 nur die Mount-404s ohne
  Spieldaten (CFORM/Geom/AI/Terrain-Splat).

### Tests

Neu `tests/test_paket_ak_honest_failures.py` (10 Tests):
Copy-Kern echt unter Node (leer/null/keine API/Reject/ok,
Confirm ohne DOM = `false`); kein `window.confirm(`/`alert(`
mehr im Frontend, Confirm-Kern text-only + Cancel-Fokus +
Esc; Autosave-Kern aus der ausgelieferten Datei extrahiert
und echt unter Node (Fetch-Throw → ehrlich `ok:false`, dirty,
Retry desselben Graphen speichert, späterer Edit speichert
weiter, genau ein Fehler-Toast); Validierungs-Kern echt unter
Node (Throw + HTTP 500 → Badge unavailable, Panel ehrlich,
Signatur frei, danach OK); Registry behält beide
Invalidatoren. Gesamtsuite: 761 → **771 grün**
(1 env-gated Skip, `unittest discover`, `TMPDIR` im
Workspace; vorher war discover durch den AJ-/Registry-Bug
rot), Node-Syntaxchecks aller `frontend/*.js` sauber, kein
Index-/Exports-Dreck im Arbeitsbaum nach der Suite. Ruff
hier nicht installiert (CI prüft).

### Offene Punkte / nächster Schritt

Unverändert Blocker 1 (Playtest an Nils' Installation, jetzt
inkl. Delete-Selected-/LTX-Delete-Dialoggefühl, Copy-Buttons
und — falls das Backend mal weg ist — Autosave-/Validation-
Fehlermeldungen), Blocker 2 (DLL-Neubau), Blocker 3
(Versions-Bump), Blocker 5 (GitHub-CI). Weiter offen,
bewusst: Gruppen-Hierarchie, Dialog-Editor-Tiefe +
Spawn-Katalog (brauchen Basis-Configs), Trash-/Originals-
Rotation (Nils' Entscheidung), globale Stores (Migration),
Mesh-Kanten-Align (Bounding-Boxes im Backend), Drag aus der
Liste, History-Persistenz über Browser-Neustart (eigenes
Restore-Konzept). Go/No-Go unverändert: **GO für
Alpha-Vorbereitung, No-Go für Tag/Release.** Nächster Schritt:
Abschluss-Backup aktualisieren, dann Nils' Playtest nach
`docs/PLAYTEST.md`.

## Paket AL: Ehrliche Loads/Saves, keine erfundenen AI-IDs (20.12.2026, Nacht)

### Priorisierung (ehrlich)

Release-Blocker brauchen weiter Nils' Maschine (Playtest,
Windows-DLL, GitHub-CI; Versions-Bump erst zum Release).
Gruppen-Hierarchie/globale Stores sind Konzept/Migration,
Dialog-Tiefe + Spawn-Katalog brauchen Basis-Configs,
Trash-Rotation ist Nils' Lösch-Entscheidung, Mesh-Kanten-Align
bräuchte Bounding-Boxes im Backend, Drag aus der Liste ein
größerer Interaktions-Umbau, History-Persistenz ein eigenes
Restore-Konzept. Der Scan nach den größten hier lösbaren
Resten fand nach Paket AK die nächste Schicht derselben
Fehlerklasse — stille Tode und ein Fake:

### Umgesetzt

- **Graph-Load behandelte `ok:false` als leeren Graphen:**
  `loadFreshCampaignGraph`/`loadFreshDialogGraph` prüften
  weder HTTP-Status noch `ok` — eine nicht gefundene
  Kampagne/ein nicht gefundener Dialog wurde eine leere
  Canvas, die als Persistenz-Baseline scharf geschaltet
  wurde: Ein Reset behauptete Erfolg, und der nächste Edit
  hätte den leeren Graphen über den echten gespeichert.
  Jetzt wirft der Load (über das vorhandene
  `studioFetchJson` + Nodes/Edges-Formprüfung), bevor
  History/Canvas angefasst werden. Kampagnen-Load war bei
  Netzwerkfehler nur Konsole: alter Graph unter neuem Namen,
  Autosave entschärft, Edits speicherten still nie. Dialog-
  Klick war eine unbehandelte Rejection. Beide stellen jetzt
  die vorherige Identität/Baseline wieder her (Select
  inklusive) und toasten „previous graph kept, nothing was
  overwritten“.
- **Stille Saves:** Quest-Template-Save, Quest-Item-Spawn,
  Quest-Node-Save (nur nacktes „Error“ ohne Grund),
  Loadscreen-Tip-Save, Partikel-Preset und Zone-Director-
  Save waren bei `ok:false` still und bei Netzwerkfehler
  unbehandelte Rejections. Alle laufen jetzt über
  `studioFetchJson`, die Statuszeile/der Toast nennt den
  Backend-Grund („Template NOT saved: …“ usw.), nichts wird
  als gespeichert behauptet. Dabei fiel der letzte native
  `alert()`-Fallback im Frontend (Eden-Save-Erfolg).
- **Eden erfand AI-IDs:** Scheiterte die Nearest-AI-Node-
  Abfrage (kein `level.ai` gemountet), bekam die neue
  Director-Entity LVID/GVID **1** — ein echter Node irgendwo
  anders auf der Karte. Jetzt 0/0 (Placement-Konvention
  „keine AI-IDs“) plus Toast. Der Eden-Level-Sync schluckte
  Fehler still: Entities des vorherigen Levels blieben als
  vermeintlich aktuelle stehen und `lastCheckedLevel`
  blockierte jeden Retry. Jetzt Formprüfung, Toast und
  Retry beim nächsten Sync.
- **Landscape/SDK07:** Die vier Landscape-Schritte ließen
  bei Netzwerk-Throw „Loading…“ stehen (unbehandelte
  Rejection), Compile ohne Höhen tat gar nichts, der
  Heightmap-FileReader hatte kein `onerror`. Alles meldet
  jetzt in der Statuszeile. Ehrlich dazu: Die Landscape-
  Controls sind als Preview deaktiviert (Paket N), die
  Handler sind aktuell unerreichbar — gehärtet für den Fall,
  dass das Backend kommt. SDK07 rendete nach Netzwerkfehler
  auf `null`-Daten weiter; jetzt ehrlicher Text + Retry
  durch erneutes Öffnen. Handbuch um die neuen
  Ehrlichkeits-Garantien ergänzt.

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte Kopie
der getrackten Dateien (`git archive`) außerhalb des Repos,
kein Mount, Server nur 127.0.0.1:8801, danach beendet.
Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-al/`.

- Kampagnen-Select auf eine injizierte nicht existierende
  Kampagne gewechselt (echter Change-Event, echtes Backend
  antwortet 404/`ok:false`) → Toast „Campaign
  'qa_missing_campaign.ltx' could not be loaded (Campaign
  not found …) -- previous graph kept“, Identität bleibt
  `quest:custom`, Persistenz `ready:true`, Select springt
  auf „Custom graph“ zurück (`01`).
- **Compile & Save Campaign** mit per Route abgebrochenem
  `/api/eden/save` → Toast „was NOT saved: Failed to fetch“
  statt Stille (`02`).
- Landscape-Compile-Button ist ehrlich `disabled`
  (Preview) — der neue Leer-Compile-Text ist damit im
  Browser nicht erreichbar und nur per Test-Pin belegt.
- SDK07-Tab mit abgebrochenem Overview-Request → „SDK 0.7
  preview index could not be loaded (Failed to fetch).
  Nothing is shown; reopen the tab to retry.“ (`03`).
- 0 Page-Errors; Responses ≥400 nur die ehrliche
  Kampagnen-404 plus die Mount-404s ohne Spieldaten
  (CFORM/Geom/AI/Terrain-Splat).

### Tests

Neu `tests/test_paket_al_honest_saves_loads.py` (9 Tests):
Graph-Load-Kerne aus der ausgelieferten Datei extrahiert
und echt unter Node mit dem echten `studioFetchJson`
(`ok:false`-Body, Netzwerk-Throw und malformierte Antwort
werfen alle, Canvas/Layout/History/Baseline bleiben
unberührt); Wiring-Pins für Identitäts-Restore, alle
Save-Fehlermeldungen, kein `|| alert)` mehr im Frontend,
keine erfundenen AI-IDs, Eden-Sync-Retry, Landscape-/SDK07-
Texte und Handbuch. Gesamtsuite: 771 → **780 grün**
(1 env-gated Skip, `unittest discover`, `TMPDIR` im
Workspace), Node-Syntaxchecks aller `frontend/*.js` sauber.
Ruff hier nicht installiert (CI prüft).

### Offene Punkte / nächster Schritt

Unverändert Blocker 1 (Playtest an Nils' Installation, jetzt
inkl. Kampagnen-Wechsel bei gestopptem Backend — alter Graph
bleibt, Toast ehrlich —, Director-Entity ohne `level.ai`
mit LVID/GVID 0 und Save-Fehlermeldungen), Blocker 2
(DLL-Neubau), Blocker 3 (Versions-Bump), Blocker 5
(GitHub-CI). Weiter offen, bewusst: Gruppen-Hierarchie,
Dialog-Editor-Tiefe + Spawn-Katalog (brauchen Basis-Configs),
Trash-/Originals-Rotation (Nils' Entscheidung), globale
Stores (Migration), Mesh-Kanten-Align (Bounding-Boxes im
Backend), Drag aus der Liste, History-Persistenz über
Browser-Neustart (eigenes Restore-Konzept). Go/No-Go
unverändert: **GO für Alpha-Vorbereitung, No-Go für
Tag/Release.** Nächster Schritt: Abschluss-Backup
aktualisieren, dann Nils' Playtest nach `docs/PLAYTEST.md`.

## Paket AM: Ehrliche Overview-/Listen-/Check-/Export-/Settings-Fehler (20.12.2026, Nacht)

### Priorisierung (ehrlich)

Release-Blocker brauchen weiter Nils' Maschine (Playtest,
Windows-DLL, GitHub-CI; Versions-Bump erst zum Release).
Gruppen-Hierarchie/globale Stores sind Konzept/Migration,
Dialog-Tiefe + Spawn-Katalog brauchen Basis-Configs,
Trash-Rotation ist Nils' Lösch-Entscheidung, Mesh-Kanten-Align
bräuchte Bounding-Boxes im Backend, Drag aus der Liste ein
größerer Interaktions-Umbau, History-Persistenz ein eigenes
Restore-Konzept. Der Scan nach den größten hier lösbaren
Resten fand nach Paket AL die nächste Schicht derselben
Fehlerklasse — Backend-Fehler, die als Leerstand, Null-Count
oder PASS verkleidet waren:

### Umgesetzt

- **Level-Overview log „keine Installation“:** Scheiterte
  `/api/overview` (Netzwerk/`ok:false`), war das nur Konsole,
  und die UI sagte danach „No levels found — set the Anomaly
  path in Settings“. Jetzt Toast + Meta-Zeile nennen den
  Backend-Fehler („do not change paths for this“); der
  Leerstand-Text erscheint nur bei wirklich leer geladener
  Overview. OGF-/LTX-Listen-Suche genauso: `ok:false`/Netzwerk
  war „no models/files in the mounted data“ bzw. eine
  unbehandelte Rejection beim Start; jetzt ehrliche
  Fehlerzeile mit Grund, LTX-Header nennt bei Trunkierung
  exakt „N of M shown“ (Backend lieferte `total`/`truncated`
  schon, die UI riet 250).
- **Fake-PASS:** Spawn & Load Check toastete bei `ok:false`
  „complete: undefined PASS, undefined WARN, undefined FAIL“
  als Erfolg (`fail_count` undefined ist nicht > 0) und ließ
  das Pack-Log auf „Ready…“ stehen. Lua-Placer-Simulation
  schrieb „PASS: undefined/undefined“ ins Badge, bevor der
  ok-Check lief. Lua-Regeneration war bei `ok:false` still
  und bei Netzwerkfehler eine unbehandelte Rejection — die
  alte Vorschau sah frisch generiert aus. Alle drei nennen
  jetzt den Grund, Badge/Log sagen ausdrücklich „not a PASS“/
  „NOT regenerated“.
- **DB0-Export hing/stumm:** Der Pack-Tab-Export ließ bei
  Netzwerkfehler „Compiling & packing…“ für immer stehen
  (unbehandelte Rejection, liest sich als „arbeitet noch“),
  der Topbar-/Projekt-Export tat sichtbar gar nichts. Beide
  melden jetzt „export failed … Nothing was packed“ in
  Log/Toast.
- **Settings-Pfade still:** Ordner-Picker öffnete bei
  `list_dirs`-Fehler einfach nicht (oder zeigte den vorigen
  Ordner als aktuell) — jetzt Fehlerpanel mit Retry/Close;
  nativer Browse-Dialog fiel stumm aus — jetzt Toast +
  In-App-Picker als Fallback; Importable-Mods-Fehler sah aus
  wie „keine Mods, erst Pfad speichern“ — jetzt steht der
  Fehler in der Option; Sprach-Save war still (UI umgeschaltet,
  Backend alt, nächster Start revertierte) — jetzt Toast;
  Projekt-Badge behielt bei Backend-Fehler den alten
  Projektnamen als vermeintlich aktuell — jetzt „Project: ?
  (backend error)“ mit Tooltip. Dazu: Der Picker kappte
  Unterordner still bei 250 — Backend meldet jetzt
  `total_subdirs`/`truncated`, UI zeigt die Fußnote mit
  exakten Zahlen.
- **Quest-/Partikel-Loads:** Quest-Overview `ok:false`
  renderte „0 Quests | 0 Dialogs | 0 Tips“ wie eine
  ungemountete Basis; Quest-Presets scheiterten still (leere
  Template-/NPC-/Item-Dropdowns wie „existiert nicht“);
  Partikel-Katalog las einen `ok:false`-Body (z. B. korrupte
  `particles_index.json` → Backend 500) als „no catalog in
  this build“. Alles nennt jetzt den Backend-Grund und
  retryt beim erneuten Öffnen. Handbuch-Ehrlichkeits-Absatz
  entsprechend erweitert.

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte Kopie
der getrackten Dateien plus Paket-AM-Änderungen außerhalb des
Repos, kein Mount, Server nur 127.0.0.1:8803, danach beendet.
Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-am/`.
Hinweis: `/tmp` war voll (512M tmpfs), die QA-Kopie lag im
Workspace-Scratch.

- `/api/overview` per Route abgebrochen → Toast „Level
  overview could not be loaded (Failed to fetch) — no levels
  are shown; this is a backend error, not an empty
  installation“, Meta „…do not change paths for this“ (`01`,
  Settings-First-Run-Modal liegt darüber, Toast sichtbar).
- Spawn-Check abgebrochen → Pack-Log „Spawn & Load Check
  failed: Failed to fetch. No result — this is not a PASS.“
  (`02`); DB0-Export abgebrochen → „ERROR: .db0 export failed
  (Failed to fetch). Nothing was packed.“ statt stehendem
  „Compiling…“ (`03`).
- Partikel abgebrochen → Titel „catalog failed to load“,
  Liste nennt den Grund (`04`).
- `list_dirs` abgebrochen → Fehlerpanel „Folder list could
  not be loaded … No folder was selected“ mit Retry/Close
  (`05`); `/api/projects` abgebrochen → Badge „Project: ?
  (backend error)“.
- 0 Page-Errors, 0 Responses ≥400 (alle Fehler per
  Route-Abort injiziert).

### Tests

Neu `tests/test_paket_am_honest_loads_actions.py` (8 Tests):
OGF-/LTX-Suche und DB0-Export aus der ausgelieferten
`index.html` extrahiert und echt unter Node (`ok:false`-Body,
Netzwerk-Throw und echter Leerstand/Trunkierung/SUCCESS als
Gegenprobe); Backend-`list_filesystem_dirs` meldet Cap
(260 Ordner → 250 + `total_subdirs` 260 + `truncated`);
Wiring-Pins für Overview-Text, Fake-PASS-Reihenfolge
(ok-Check vor PASS-Zeile), alle Settings-Texte, Quest-/
Partikel-Loads und Handbuch. Gesamtsuite: 780 → **788 grün**
(1 env-gated Skip, `unittest discover`, `TMPDIR` im
Workspace), Node-Syntaxchecks aller `frontend/*.js` sauber.
Ruff hier nicht installiert (CI prüft).

### Offene Punkte / nächster Schritt

Unverändert Blocker 1 (Playtest an Nils' Installation, jetzt
inkl. Overview-/Listen-/Check-/Export-/Settings-Fehlerbilder
bei gestopptem Backend), Blocker 2 (DLL-Neubau), Blocker 3
(Versions-Bump), Blocker 5 (GitHub-CI). Weiter offen,
bewusst: Gruppen-Hierarchie, Dialog-Editor-Tiefe +
Spawn-Katalog (brauchen Basis-Configs), Trash-/Originals-
Rotation (Nils' Entscheidung), globale Stores (Migration),
Mesh-Kanten-Align (Bounding-Boxes im Backend), Drag aus der
Liste, History-Persistenz über Browser-Neustart (eigenes
Restore-Konzept). Go/No-Go unverändert: **GO für
Alpha-Vorbereitung, No-Go für Tag/Release.** Nächster Schritt:
Abschluss-Backup aktualisieren, dann Nils' Playtest nach
`docs/PLAYTEST.md`.

## Paket AN: Ehrlicher Stale-/Silent-State (20.12.2026, Nacht)

### Priorisierung (ehrlich)

Release-Blocker brauchen weiter Nils' Maschine (Playtest,
Windows-DLL, GitHub-CI; Versions-Bump erst zum Release).
Gruppen-Hierarchie/globale Stores sind Konzept/Migration,
Dialog-Tiefe + Spawn-Katalog brauchen Basis-Configs,
Trash-Rotation ist Nils' Lösch-Entscheidung, Mesh-Kanten-Align
bräuchte Bounding-Boxes im Backend, Drag aus der Liste ein
größerer Interaktions-Umbau, History-Persistenz ein eigenes
Restore-Konzept. Der Scan nach den größten hier lösbaren
Resten fand nach Paket AM die nächste Schicht derselben
Fehlerklasse — stale Zustand, der als aktuell durchgeht, und
stille Tode ohne Fake-Erfolg im engeren Sinn:

### Umgesetzt

- **First-Run-Wizard log „nicht konfiguriert“:** Der
  Startup-Settings-Check las einen `ok:false`-Body als
  „`first_run_completed` fehlt“ und öffnete den Setup-Wizard,
  als wäre nichts eingerichtet; Netzwerkfehler waren still
  (`.catch(() => {})`). Jetzt öffnet der Wizard nur bei
  gültiger Settings-Payload, sonst Toast „setup state
  unknown, wizard not opened“.
- **Custom-OGF-Import starb still:** Datei-Read, Netzwerk-
  oder Non-JSON-Fehler waren unbehandelte Rejections — der
  Klick tat sichtbar nichts, der Button blieb aktiv. Jetzt
  try/catch/finally: Button während des Imports deaktiviert,
  Toast „nothing was imported“ mit Grund, `r.ok` wird
  geprüft statt nur `d.ok`.
- **SDK07-Inspect ließ altes Item stehen:** Netzwerkfehler
  war eine unbehandelte Rejection, der vorherige Inhalt blieb
  als vermeintlich angeklicktes Item stehen. Jetzt Ladezeile
  plus „inspect unavailable … click it again to retry“.
- **Console-Logs stale/still:** Polling schwieg bei totem
  Backend (alte Logs lasen sich als aktuell), `appendStudioLog`
  prüfte `ok` nie und schluckte Fehler — Einträge verschwanden
  still. Jetzt Toast einmal pro Ausfall („shown logs may be
  stale; polling continues“), Recovery-Toast, und nicht
  aufgezeichnete Einträge werden benannt (Rückgabe `false`).
- **Play-HUD zeigte stale AI-Node:** Scheiterte die
  Nearest-AI-Abfrage oder gab es keinen Node, blieben alte
  ID/Distanz im HUD; langsame alte Responses konnten neuere
  überschreiben. Jetzt `r.ok`/`error`-Prüfung, HUD löscht auf
  „—“/0 und ein Sequenz-Guard verwirft alte Responses.
- **Atlas-/Splat-Texturfehler nur in der Browser-Konsole:**
  Fehlgeschlagene Level-Texturen ließen Geometrie plain/grau
  ohne jedes Signal an den User. Jetzt ein Toast pro Load
  (erster Fehler, weitere nur Konsole — kein Spam bei vielen
  Atlas-Seiten).
- **Undo-History-Seed still:** Scheiterte `/api/undo_state`,
  deckte Ctrl+Z nur neue Edits ab, ohne Hinweis. Jetzt Toast
  mit Grund. Handbuch-Ehrlichkeits-Absatz entsprechend
  erweitert.

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte Kopie
der getrackten Dateien (`git archive`) außerhalb des Repos,
kein Mount, Server nur 127.0.0.1:8805, danach beendet.
Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-an/`.
Ehrlich: Im ersten Lauf überschrieb der Settings-Toast den
Console-Outage-Toast (ein Toast-Slot) — zweiter Lauf nur für
den Poll-Ausfall belegt ihn (`02`).

- `/api/settings` + Console-Routen per Route abgebrochen →
  Toast „Settings could not be loaded (Failed to fetch) --
  setup state unknown, wizard not opened“, Wizard bleibt zu
  (`01`); Poll-Ausfall nach dem Laden → „Console logs
  unavailable … may be stale“ (`02`).
- `appendStudioLog` bei abgebrochener Route → Rückgabe
  `false`, Toast „Console log entry was NOT recorded“ (`02b`).
- SDK07-Inspect abgebrochen (injiziertes File-Item, echter
  Handler) → „SDK07 inspect unavailable: Failed to fetch.
  Nothing is shown for qa/test.ppe; click it again to retry.“
  (`03`).
- Custom-OGF-Import (Dummy-Datei, Route abgebrochen) →
  Toast „nothing was imported“, Button danach wieder aktiv
  (`04`).
- 0 Page-Errors; Responses ≥400 nur die ehrliche SDK07-
  Preview-503 ohne Index (2×).

### Tests

Neu `tests/test_paket_an_honest_stale_state.py` (7 Tests):
Play-AI-Node-Kern aus der ausgelieferten Datei extrahiert und
echt unter Node (Error-Body löscht stale Node, Erfolg setzt,
kein Node löscht, langsame alte Response überschreibt neuere
nicht); Console-Poll-/Append-Kern echt unter Node (Ausfall
toastet genau einmal, Append `false` + „NOT recorded“,
Recovery-Toast, Append danach `true`); Wiring-Pins für
Wizard-Gate, OGF-Import-Button/Toast, SDK07-Inspect-Text,
Seed-/Textur-Toasts (inkl. Ein-Toast-Gate) und Handbuch.
Gesamtsuite: 788 → **795 grün** (1 env-gated Skip,
`unittest discover`, `TMPDIR` im Workspace), Node-Syntaxchecks
aller `frontend/*.js` sauber. Ruff hier nicht installiert
(CI prüft).

### Offene Punkte / nächster Schritt

Unverändert Blocker 1 (Playtest an Nils' Installation, jetzt
inkl. Stale-State-Fehlerbilder bei gestopptem Backend),
Blocker 2 (DLL-Neubau), Blocker 3 (Versions-Bump), Blocker 5
(GitHub-CI). Weiter offen, bewusst: Gruppen-Hierarchie,
Dialog-Editor-Tiefe + Spawn-Katalog (brauchen Basis-Configs),
Trash-/Originals-Rotation (Nils' Entscheidung), globale
Stores (Migration), Mesh-Kanten-Align (Bounding-Boxes im
Backend), Drag aus der Liste, History-Persistenz über
Browser-Neustart (eigenes Restore-Konzept). Go/No-Go
unverändert: **GO für Alpha-Vorbereitung, No-Go für
Tag/Release.** Nächster Schritt: Abschluss-Backup
aktualisieren, dann Nils' Playtest nach `docs/PLAYTEST.md`.

## Paket AO: Ehrliche Placed-/Pick-/Grass-/Modell-Fehler (20.12.2026, Nacht)

### Priorisierung (ehrlich)

Release-Blocker brauchen weiter Nils' Maschine (Playtest,
Windows-DLL, GitHub-CI; Versions-Bump erst zum Release).
Gruppen-Hierarchie/globale Stores sind Konzept/Migration,
Dialog-Tiefe + Spawn-Katalog brauchen Basis-Configs,
Trash-Rotation ist Nils' Lösch-Entscheidung, Mesh-Kanten-Align
bräuchte Bounding-Boxes im Backend, Drag aus der Liste ein
größerer Interaktions-Umbau, History-Persistenz ein eigenes
Restore-Konzept. Der Scan der verbliebenen rohen Fetch-Stellen
fand nach Paket AN die nächste Schicht derselben Fehlerklasse —
stale/divergierter Zustand und stille Tode bei Placed Objects,
Quest-Pick, Grass-Toggle und Spawn-Modellen:

### Umgesetzt

- **Placed-Objects-Refresh still:** `refreshPlacedObjectsForLevel`
  schluckte Netzwerkfehler (`.catch(() => {})`) und ignorierte
  `ok:false`-Bodies — die Objekte des vorherigen Levels blieben
  als vermeintlich aktuelle stehen. Jetzt Formprüfung
  (`ok` + `objects`-Array), Toast „shown objects may be stale;
  reload the level to retry“, Rückgabe `true`/`false`; ein
  Fehler für ein bereits verlassenes Level toastet nicht über
  das aktuelle (Stale-Guard gilt auch im Fehlerpfad).
- **Gizmo-Commit divergierte:** `syncStudioObjectGizmoLive`
  mutiert das lokale Objekt vor der Backend-Bestätigung; bei
  Netzwerk-/Non-JSON-Fehler starb der Commit als unbehandelte
  Rejection — Viewport/Liste zeigten die neue Position, das
  Backend die alte. Jetzt Pre-Drag-Snapshot, Rollback +
  Re-Render + Inspector-Sync + Toast „restored to its previous
  position“.
- **Delete/Quest-Pick stille Tode:** Placed-Object-Delete und
  Quest-3D-Pick waren bei Netzwerkfehler unbehandelte
  Rejections (Klick tat sichtbar nichts bzw. Banner sagte
  weiter „click terrain“). Beide nennen jetzt den Grund;
  der Pick bleibt aktiv, der nächste Terrain-Klick retryt
  (wie im bisherigen `ok:false`-Pfad), nichts wird als
  platziert behauptet.
- **Grass-Toggle revertierte stumm:** Fehlte `level.details`
  oder das Backend, ging der Toggle nur per `console.warn`
  wieder auf OFF. Jetzt Toast mit Grund („toggle is OFF again;
  click it to retry“, inkl. Map-nicht-initialisiert-Fall und
  HTTP-Status bei Non-JSON).
- **Spawn-Modelle/Texturen nur Konsole:** Fehlgeschlagene
  Spawn-3D-Modelle verschwanden still (Batch-Zähler schon
  weiter, kein Retry in diesem Load), Modell-Texturen zeigten
  stumm den grauen Checker-Placeholder. Jetzt je ein Toast
  pro Level bzw. pro Session statt Spam pro Modell/Textur.
- **Wire-/QA-Logs umgingen den ehrlichen Append:** Blueprint-
  Connect/Disconnect und die QA-Harness schrieben per stillem
  Raw-Fetch in die Console-Logs, vorbei an Paket ANs
  `appendStudioLog`. Alle vier Stellen laufen jetzt darüber;
  ein verlorener Eintrag wird benannt. Der alte Audit-Pin
  (`msg_en:` in `studio_pro_tabs.js`) wurde auf die neue
  Routing-Wahrheit aktualisiert. Handbuch-Ehrlichkeits-Absatz
  entsprechend erweitert.

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte Kopie
der getrackten Dateien (`git archive`) plus Paket-AO-Änderungen
außerhalb des Repos, kein Mount, Server nur 127.0.0.1:8807,
danach beendet. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-ao/`.

- `/api/placement/action` per Route abgebrochen, Refresh →
  Rückgabe `false`, Toast „Placed objects … may be stale“ (`01`).
- Injiziertes Placed Object, Delete bei abgebrochener Route →
  „Delete failed“-Toast, Objekt bleibt (Anzahl 1) (`02`);
  Gizmo-Commit (Fake-Group auf 99/99/99) → Rückgabe
  `[false, x=1]`, Toast „Transform failed: Failed to fetch --
  object restored to its previous position“ (`03`, im
  Screenshot sichtbar).
- Quest-3D-Pick bei abgebrochener Route → Banner „Pick failed:
  Failed to fetch — nothing was placed; click terrain to
  retry“, Pick bleibt aktiv (`04`).
- Grass-Toggle bei abgebrochenem `level_details` → Toggle
  wieder `false`, „Not enabled“-Toast (`05`).
- 0 Page-Errors, 0 Responses ≥400 (alle Fehler per
  Route-Abort injiziert).

### Tests

Neu `tests/test_paket_ao_honest_placed_pick_grass.py` (6 Tests):
Refresh-/Delete-/Gizmo-Kerne aus der ausgelieferten Datei
extrahiert und echt unter Node (Netzwerk-Throw und `ok:false`/
Non-JSON-500 → Rollback auf x=1/rot=10, Objekt bleibt, Liste
unberührt + Stale-Toast, Erfolg ersetzt Liste, Stale-Level-
Fehler toastet nicht); Wiring-Pins für Quest-Pick-Banner/Retry,
kein Raw-Append-Fetch mehr in `studio_pro_tabs.js`,
Grass-Revert-Texte, Ein-Toast-Gates für Spawn-Modelle/Texturen
und Handbuch. Gesamtsuite: 795 → **801 grün** (1 env-gated
Skip, `unittest discover`, `TMPDIR` im Workspace),
Node-Syntaxchecks aller `frontend/*.js` sauber. Ruff hier
nicht installiert (CI prüft).

### Offene Punkte / nächster Schritt

Unverändert Blocker 1 (Playtest an Nils' Installation, jetzt
inkl. Placed-Refresh-/Gizmo-Rollback-/Delete-/Quest-Pick-/
Grass-Fehlerbildern bei gestopptem Backend), Blocker 2
(DLL-Neubau), Blocker 3 (Versions-Bump), Blocker 5
(GitHub-CI). Weiter offen, bewusst: Gruppen-Hierarchie,
Dialog-Editor-Tiefe + Spawn-Katalog (brauchen Basis-Configs),
Trash-/Originals-Rotation (Nils' Entscheidung), globale
Stores (Migration), Mesh-Kanten-Align (Bounding-Boxes im
Backend), Drag aus der Liste, History-Persistenz über
Browser-Neustart (eigenes Restore-Konzept). Go/No-Go
unverändert: **GO für Alpha-Vorbereitung, No-Go für
Tag/Release.** Nächster Schritt: Abschluss-Backup
aktualisieren, dann Nils' Playtest nach `docs/PLAYTEST.md`.

## Paket AP: Ehrliche Teil-Loads, Preset-Warnung, Storage, Caps (20.12.2026, Nacht)

### Priorisierung (ehrlich)

Release-Blocker brauchen weiter Nils' Maschine (Playtest,
Windows-DLL, GitHub-CI; Versions-Bump erst zum Release).
Gruppen-Hierarchie/globale Stores sind Konzept/Migration,
Dialog-Tiefe + Spawn-Katalog brauchen Basis-Configs,
Trash-Rotation ist Nils' Lösch-Entscheidung, Mesh-Kanten-Align
bräuchte Bounding-Boxes im Backend, Drag aus der Liste ein
größerer Interaktions-Umbau, History-Persistenz ein eigenes
Restore-Konzept. Der Scan der verbliebenen `catch(() => null)`-/
`except: pass`- und Cap-Stellen fand nach Paket AO die nächste
Schicht derselben Fehlerklasse — Teilfehler, die als fehlende
Daten/Leerstand durchgingen, und stille Caps:

### Umgesetzt

- **Level-Teil-Loads logen „keine Daten“:** `level.geom`- und
  `level.ai`-Fetches waren `.catch(() => null)` — ein totes
  Backend las sich exakt wie ein Level ohne diese Dateien
  (plain Gebäude, „0 AI“, kein Grund; gesampelte AI-Punkte
  ungezählt). Jetzt klassifiziert der Load ehrlich: HTTP 404 =
  wirklich fehlend (nur Meta-Notiz „no level.geom (plain CFORM
  buildings)“ / „no level.ai (AI overlay empty)“), Netzwerk/
  5xx/leere-trunkierte/invalide Antwort = Meta-Notiz + Toast
  „Level partially loaded: … Reload the level to retry“;
  korrupte Geom-Payload steht jetzt auch in der Meta-Zeile
  statt nur im transienten Toast; AI-Sampling wird gezählt
  („AI points sampled 25,000/893,360“). Reiner Helper
  `describeLevelPartialLoad` (Node-getestet); Cancel-Signal
  bleibt auf allen vier Fetches (AH-Pin auf die neue
  `_optionalFetch`-Wahrheit aktualisiert).
- **Korrupte Partikel-Presets verschwanden still:** Der
  Backend-Handler schluckte ein kaputtes/nicht-objektiges
  `particles_custom.json` per `except: pass` — gespeicherte
  Preview-Presets waren einfach weg, der Katalog sah plain
  aus. Neuer Helper `_particles_catalog_payload`: Katalog
  lädt weiter, Payload trägt `custom_overrides_warning`
  (Grund + „preset file was not changed“), UI toastet und
  zeigt die Warnung in der Liste. Speichern verweigerte das
  Überschreiben schon vorher.
- **Meta-Autosave hing am Browser-Backup:** Das
  `localStorage`-Backup wurde vor dem Backend-Fetch
  geschrieben — warf es (voll/blockiert), landete der Fehler
  im Autosave-Catch, Badge „error“, und es wurde nirgends
  gespeichert. Jetzt läuft der Backend-Save immer, der
  Backup-Fehler toastet einmal pro Session („saved to the
  backend, but the browser backup could not be written“).
  Autosave-Toggle starb bei werfendem `setItem` (Zustand
  geflippt, kein Toast, nichts persistiert) — jetzt
  „session only“-Toast; das Init-`getItem` ist ebenfalls
  abgesichert.
- **Stille Caps benannt:** Quest-Bind-Dropdown kappte
  Level-Spawns still bei 400 — ein gebundener Spawn dahinter
  verschwand aus dem Select (sah „not bound“ aus). Jetzt
  Cap-Notiz („Showing first 400 of N …“) und der gebundene
  Spawn bleibt als Extra-Option wählbar. Typecheck-Toast
  kappte Fehlerzeilen still bei 5 — jetzt „… +N more
  error(s)“. Handbuch-Ehrlichkeits-Absatz erweitert.

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte Kopie
der getrackten Dateien (`git archive`) plus Paket-AP-Änderungen
außerhalb des Repos, kein Mount, Server nur 127.0.0.1:8809,
danach beendet. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-ap/`.
Ehrlich: Ohne Mount lädt hier kein echtes Level (CFORM fehlt),
der Teil-Load-Helper + Toast wurden im echten Page-Kontext
ausgeführt, nicht über einen echten Level-Load.

- Helper: missing → nur Meta-Notizen, kein Toast; error →
  Toast „Level partially loaded: level.geom unavailable:
  Failed to fetch …; level.ai unavailable: HTTP 500 …
  Reload the level to retry“ (`01`); sampled →
  „AI points sampled 25,000/893,360“.
- Korruptes `particles_custom.json` in der QA-Kopie →
  Warnung in Liste + Toast, Katalog (`qa_fire`) lädt (`02`).
- `Storage.setItem` für den Backup-Key werfend gemacht →
  `runStudioAutosaveNow()` gibt `true` zurück (Backend-Save
  lief), Toast nennt den Backup-Fehler (`03`).
- 0 Page-Errors, 0 Responses ≥400.

### Tests

Neu `tests/test_paket_ap_honest_partial_loads.py` (11 Tests):
Teil-Load-Helper und Autosave-Kerne aus der ausgelieferten
Datei extrahiert und echt unter Node (missing ohne Toast,
error mit Toast, Sampling-Count; Backup-Throw blockiert den
Backend-Save nicht, Toast genau einmal, Toggle session-only);
Particles-Helper gegen echtes Backend in Temp-Dirs (korrupt/
nicht-objektig → Warnung + Katalog, valide Overrides mergen
ohne Warnung); Wiring-Pins für 404-Klassifikation, Bind-Cap/
Extra-Option, Typecheck-Cap und Handbuch. Gesamtsuite:
801 → **812 grün** (1 env-gated Skip, `unittest discover`,
`TMPDIR` im Workspace), Node-Syntaxchecks aller
`frontend/*.js` sauber. Ruff hier nicht installiert (CI prüft).

### Offene Punkte / nächster Schritt

Unverändert Blocker 1 (Playtest an Nils' Installation, jetzt
inkl. Teil-Load-Meta/Toast an einem Level ohne
`level.geom`/`level.ai` und bei gestopptem Backend),
Blocker 2 (DLL-Neubau), Blocker 3 (Versions-Bump), Blocker 5
(GitHub-CI). Weiter offen, bewusst: Gruppen-Hierarchie,
Dialog-Editor-Tiefe + Spawn-Katalog (brauchen Basis-Configs),
Trash-/Originals-Rotation (Nils' Entscheidung), globale
Stores (Migration), Mesh-Kanten-Align (Bounding-Boxes im
Backend), Drag aus der Liste, History-Persistenz über
Browser-Neustart (eigenes Restore-Konzept). Go/No-Go
unverändert: **GO für Alpha-Vorbereitung, No-Go für
Tag/Release.** Nächster Schritt: Abschluss-Backup
aktualisieren, dann Nils' Playtest nach `docs/PLAYTEST.md`.

## Paket AQ: Storage-feste Prefs, gezählter OGF-Cap, geloggte Stille (20.12.2026, Nacht)

### Priorisierung (ehrlich)

Release-Blocker brauchen weiter Nils' Maschine (Playtest,
Windows-DLL, GitHub-CI; Versions-Bump erst zum Release).
Gruppen-Hierarchie/globale Stores sind Konzept/Migration,
Dialog-Tiefe + Spawn-Katalog brauchen Basis-Configs,
Trash-Rotation ist Nils' Lösch-Entscheidung. Der Scan der
verbliebenen ungeschützten `localStorage`-Zugriffe und
`except: pass`-Stellen fand nach Paket AP die nächste Schicht:
Storage, das die UI töten kann, und Backend-Fehler ohne jede
Spur.

### Umgesetzt

- **Blockiertes/volles Browser-Storage konnte die UI töten:**
  `localStorage` wirft in blockierten/privaten Kontexten und
  bei voller Quota. Ungeschützt waren die Sprach-Init im
  Inline-Skript (`index.html`) und auf Top-Level in
  `studio_v010_alpha.js` (ein Throw bricht das ganze Skript
  ab), Inspector-Breite (lesen + Drag-Schreiben), Sprach-Save
  und alle Play-in-Engine-Prefs (Launch-Modus/MO2-Profil/-Pfad,
  Modal-Init + Change-Handler + Launch-Buttons + Fallback-
  Reads). Neuer gemeinsamer Helfer `studioStorageGet/Set` in
  `studio_utils.js` (lädt vor allem anderen): Fallback/`false`
  statt Throw, genau ein Toast pro Session („preferences apply
  to this session only“); fällt der erste Fehler vor dem
  Toast-System an (Sprach-Init), wird der Toast kurz nach-
  gereicht statt verloren. Bereits ehrlich abgesicherte
  Stellen (Autosave AP, Bookmarks AI, Clipboard AG, Gizmo AG)
  bleiben unverändert. Handbuch-Ehrlichkeits-Absatz erweitert.
- **OGF-Texturliste kappte still bei 30:** Payload trägt jetzt
  `textures_total`/`textures_truncated`, ein Modell mit mehr
  Submesh-Texturen sieht nicht mehr komplett aus.
- **Korrupte Spawn-Summary zählte still 0:** Nicht-Listen- und
  unlesbare `*_spawns.json` in `_load_spawns_summary` loggen
  jetzt eine Warnung mit Dateiname statt still als Level mit
  0 Spawns durchzugehen.
- **`except: pass` → Log an sechs Stellen:** VFS-Textur-Lookup,
  Textur-Disk-Cache-Schreiben, Textur-Dekodierung (fehlende/
  plain Textur ohne Grund), Terrain-Mask-Ensure (Splat ohne
  Maske), Atlas-Disk-Cache-Schreiben (Sekunden-Rebuild bei
  jedem Kaltload), Quest-Item-Template-Liste im Export-Gate
  (Vanilla-Visuals blockierten als „fehlend“), Config-Index-
  Clear im Hot-Reload (Erfolgsmeldung bei stale Index) und
  `ensure_vfs_file` im OGF-Loader („Modell fehlt“ statt
  VFS-Fehler). Verhalten sonst unverändert, nur die Spur ist
  jetzt da.

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte Kopie
der getrackten Dateien (`git archive`) außerhalb des Repos,
kein Mount, Server nur 127.0.0.1:8810, danach beendet.
Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-aq/`.
Ehrlich: `/tmp` war voll (Altlasten früherer Pakete, nichts
gelöscht), Scratch lag deshalb im Workspace.

- Normal: Helper-Roundtrip `set/get = true/"1"`, Sprache `en`
  (`01`).
- Storage wirft ab dem ersten Zugriff (`localStorage`-Getter
  per Init-Skript ersetzt): UI lädt komplett (Wizard ohne
  Mount ist erwartet), Sprache fällt auf `en` zurück,
  Helper liefert Fallback/`false`, Session-only-Toast unten
  rechts sichtbar (`02`).
- 0 Page-Errors, 0 Responses ≥400 in beiden Läufen.

### Tests

Neu `tests/test_paket_aq_storage_honest_logs.py` (5 Tests):
Storage-Helfer echt unter Node aus der ausgelieferten Datei
(Roundtrip, werfendes Storage → Fallback/`false`, genau ein
Toast), Wiring-Pins für alle umgestellten Stellen (Play-Mode
ohne direkten `localStorage.`-Zugriff), OGF-Cap-Zähler,
korrupte/nicht-listenförmige Spawn-Summary gegen echtes
Backend in Temp-Dir (Log-Warnungen + ehrliche Zählung),
Log-Pins der ehemaligen `except: pass`-Stellen. Gesamtsuite:
812 → **817 grün** (1 env-gated Skip, `unittest discover`,
`TMPDIR` im Workspace), Node-Syntaxchecks aller
`frontend/*.js` sauber. Ruff hier nicht installiert (CI prüft).

### Offene Punkte / nächster Schritt

Unverändert Blocker 1 (Playtest an Nils' Installation, jetzt
inkl. blockiertem Browser-Storage: UI muss laden, Toast
„session only“), Blocker 2 (DLL-Neubau), Blocker 3
(Versions-Bump), Blocker 5 (GitHub-CI). Weiter offen,
bewusst: Gruppen-Hierarchie, Dialog-Editor-Tiefe +
Spawn-Katalog (brauchen Basis-Configs), Trash-/Originals-
Rotation (Nils' Entscheidung), globale Stores (Migration),
Mesh-Kanten-Align (Bounding-Boxes im Backend), Drag aus der
Liste, History-Persistenz über Browser-Neustart (eigenes
Restore-Konzept). Go/No-Go unverändert: **GO für
Alpha-Vorbereitung, No-Go für Tag/Release.** Nächster Schritt:
Abschluss-Backup aktualisieren, dann Nils' Playtest nach
`docs/PLAYTEST.md`.

## Paket AR: Ehrlicher MO2-PIE-Sync, Modell-/Pointer-Lock-Fehler (20.12.2026, Nacht)

### Priorisierung (ehrlich)

Release-Blocker brauchen weiter Nils' Maschine (Playtest,
Windows-DLL, GitHub-CI; Versions-Bump erst zum Release).
Gruppen-Hierarchie/globale Stores sind Konzept/Migration,
Dialog-Tiefe + Spawn-Katalog brauchen Basis-Configs,
Trash-Rotation ist Nils' Lösch-Entscheidung, Mesh-Kanten-Align
bräuchte Bounding-Boxes im Backend, Drag aus der Liste ein
größerer Interaktions-Umbau, History-Persistenz ein eigenes
Restore-Konzept. Der Scan der verbliebenen `except: pass`- und
leeren Catch-Stellen fand nach Paket AQ die nächste Schicht —
und die größte war ein Fake-Erfolg mit Spielwirkung:

### Umgesetzt

- **Play-in-Engine log „synchronized“:** Der MO2-Live-Mod-Sync
  in `backend/play_in_engine.py` (Teleport-LTX/Lua/meta.ini
  schreiben + `+ZZZ_Anomaly_Studio_Live_PIE` in die
  `modlist.txt`) endete in `except Exception: pass`; fehlte die
  `modlist.txt`, wurde der Mod still nicht aktiviert. Payload
  und UI behaupteten trotzdem „Teleport hook synchronized“ —
  das Spiel wäre mit veraltetem/fehlendem Teleport-Hook
  gestartet. Jetzt trägt die Payload `mo2_synced`/
  `mo2_sync_error` (inkl. „modlist.txt not found … mod is not
  enabled“), der Fehler wird geloggt, die Modal-Meta sagt
  „teleport hook NOT synchronized“ + Toast, und ein Launch bei
  fehlgeschlagenem Sync wird verweigert („Not launched …
  launching would use a stale teleport hook“) statt falsch zu
  teleportieren.
- **Placed-/Ghost-Modelle blieben stumm Platzhalter:**
  Fehlgeschlagene OGFs platzierter Objekte ließen nur den
  Wireframe-Käfig stehen, der Placement-Ghost nur Ring/Pfeil
  (Spawn-Modelle toasten seit Paket AO). Jetzt ein Toast pro
  Level (Placed) bzw. pro Mesh (Ghost, Name genannt); ein
  Throw beim Modellbau ist ebenfalls gefangen statt
  unbehandelte Rejection.
- **Pointer-Lock-Fehler geschluckt:** Play-Mode schluckte
  Sync-Throw und (Chrome) Promise-Rejection von
  `requestPointerLock` — kein Mouse-Look, keine Erklärung.
  Neuer Helper `requestStudioPointerLock`: ein Toast pro
  Session („hold and drag the mouse to look around“), der
  Drag-Look-Fallback bleibt.
- **Gizmo-Space umging den Storage-Helfer:** World/Local-Pref
  in `index.html` nutzte noch rohes `localStorage` mit stillem
  Session-only-Fallback (in AQ übersehen). Jetzt über
  `studioStorageGet/Set` inkl. Session-only-Toast; der alte
  AG-Test wurde auf die neue Routing-Wahrheit aktualisiert.
  Handbuch-Ehrlichkeits-Absatz erweitert.

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte Kopie
der getrackten Dateien (`git archive`) außerhalb des Repos,
kein Mount (First-Run-Wizard erwartet), Fake-MO2 im Scratch,
Server nur 127.0.0.1:8811, danach beendet. Screenshots +
`qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-ar/`.
Ehrlich: Das PIE-Modal lag hinter dem Wizard; Meta-Text per
DOM geprüft, Toasts in den Screenshots sichtbar.

- Fake-MO2 ohne `modlist.txt`, echte `triggerPlayInEngine` →
  `mo2_synced=false`, Meta „MO2 live-mod sync failed …
  teleport hook NOT synchronized“, Toast sichtbar (`02`).
- `modlist.txt` angelegt, erneut → `mo2_synced=true`, Meta
  „Teleport hook synchronized“, `+ZZZ_Anomaly_Studio_Live_PIE`
  steht in der modlist (`03`).
- Pointer-Lock-Rejection + Sync-Throw → genau ein Toast mit
  Drag-Fallback (`04`); injiziertes Placed Object bei
  abgebrochener OGF-Route → Käfig-Toast, Gate pro Level (`05`).
- Gizmo `local` persistiert (Storage + Select); blockiertes
  Storage → UI lädt, Gizmo fällt auf `world`, Session-only-
  Toast (`06`).
- 0 Page-Errors, 0 Responses ≥400 in beiden Läufen.

### Tests

Neu `tests/test_paket_ar_honest_pie_models.py` (5 Tests):
MO2-Sync gegen echtes Backend in Temp-Dirs (Erfolg inkl.
modlist-Eintrag + Live-Dateien, fehlende modlist benannt,
Schreibfehler geloggt + Launch verweigert), Pointer-Lock-
Helper echt unter Node (Rejection + Sync-Throw → genau ein
Toast), Wiring-Pins für Modal-Meta, Placed-/Ghost-Toasts,
Gizmo-Storage-Routing und Handbuch. Gesamtsuite: 817 →
**822 grün** (1 env-gated Skip, `unittest discover`,
`TMPDIR` im Workspace), Node-Syntaxchecks aller
`frontend/*.js` sauber. Ruff hier nicht installiert
(CI prüft).

### Offene Punkte / nächster Schritt

Unverändert Blocker 1 (Playtest an Nils' Installation, jetzt
inkl. PIE gegen echtes MO2: Sync-Erfolg, fehlende
`modlist.txt`/schreibgeschützter MO2-Ordner → benannter
Fehler + Launch-Verweigerung; Placed-/Ghost-Modellfehler;
Pointer-Lock-Verweigerung im Play-Mode), Blocker 2
(DLL-Neubau), Blocker 3 (Versions-Bump), Blocker 5
(GitHub-CI). Weiter offen, bewusst: Gruppen-Hierarchie,
Dialog-Editor-Tiefe + Spawn-Katalog (brauchen Basis-Configs),
Trash-/Originals-Rotation (Nils' Entscheidung), globale
Stores (Migration), Mesh-Kanten-Align (Bounding-Boxes im
Backend), Drag aus der Liste, History-Persistenz über
Browser-Neustart (eigenes Restore-Konzept). Go/No-Go
unverändert: **GO für Alpha-Vorbereitung, No-Go für
Tag/Release.** Nächster Schritt: Abschluss-Backup
aktualisieren, dann Nils' Playtest nach `docs/PLAYTEST.md`.

## Paket AS: Korrupte Index-/Meta-Dateien ehrlich (20.12.2026, Nacht)

### Priorisierung (ehrlich)

Release-Blocker brauchen weiter Nils' Maschine (Playtest,
Windows-DLL, GitHub-CI; Versions-Bump erst zum Release). Der
Scan nach der nächsten Schicht stiller Fehler fand diesmal
korrupte Index-/Meta-Dateien, die still degradierten — die
größte mit Export-Wirkung: eine korrupte Legacy-Spawn-Claim-
Datei zählte als „unclaimed“ und landete im Export des aktiven
Projekts, auch wenn sie einem anderen Projekt gehörte.

### Umgesetzt

- **Korrupte Spawn-Claim-Datei ≠ unclaimed:**
  `collect_spawn_overrides` (`backend/export_bundle.py`) fing
  jeden Meta-Lesefehler als `claim = None` und nahm die
  Legacy-Datei per Migrations-Annahme in den Export des aktiven
  Projekts auf. Jetzt: korrupte/nicht-objektförmige Meta →
  Warnung `SPAWN_OVERRIDE_LEGACY_META_CORRUPT`, Datei
  ausgeschlossen (Besitzer unbekannt); fehlende Meta behält die
  dokumentierte Legacy-Annahme samt Warnung; Claim eines
  anderen Projekts bleibt still ausgeschlossen.
- **Korrupter GVID-Index = still GVID 0:**
  `lookup_exact_game_vertex_id` (`backend/ai_graph.py`) schluckte
  jeden Lesefehler als leeren Cache — jede Platzierung bekam
  GVID 0, ununterscheidbar von „Level ohne Game-Vertices“;
  fehlerhafte Einträge crashen den Lookup. Jetzt Log-Warnung,
  Payload trägt `gvid_index_status`
  (`ok`/`missing`/`corrupt: …`/`ok (N malformed entries
  skipped)`) und bei GVID 0 `gvid_unavailable_reason`;
  fehlerhafte Einträge werden gezählt übersprungen statt zu
  crashen.
- **Export-Gate validierte still gegen falsches Level:** War
  das aktive Level nicht lesbar, fiel
  `backend/quest_logic_service.py` kommentarlos auf
  `l01_escape` zurück — GVID-Fehler konnten als Pass durchgehen
  (oder umgekehrt). Jetzt Log-Warnung + Export-Warnung „export
  validation ran against l01_escape“.
- **Stille Caps/Counts:** Spawns-Summary
  (`backend/studio_context.py`) droppte `*_spawns.json` über
  dem 512er-Cap kommentarlos — jetzt Log + `truncated_files`
  in der Summary. Projekt-Summary
  (`backend/project_service.py`): korruptes Autosave las sich
  als „0 Objekte/0 Quests“ (nur Debug-Log) — jetzt
  `stats_warning` in der Payload + gelbe Warnzeile in der
  Projektliste; Snapshot-Liste nennt ihren 15er-Cap
  (`snapshots_returned`/`snapshots_truncated`).
- **Korrupter VFS-Mount-Marker** (`backend/db0_vfs.py`) erzwang
  still einen vollen Remount — jetzt Log-Warnung, einmal pro
  Marker-Version (Cache-Schlüssel mtime+size), kein Spam.
- **Frontend:** Play-Mode-Audio-Fehler (kein AudioContext,
  Konstruktor-Throw, `resume()`-Rejection, Beep-/Click-Throw)
  waren leere Catches — Geiger/Taschenlampen-Klick blieben
  stumm ohne Erklärung. Jetzt ein Toast pro Session
  („Play-mode sound unavailable …“). Tab-Switch-Handler-Fehler
  (`studio_pro_tabs.js` leerer Catch, `studio_segment_nav.js`
  nur Konsole) toasten einmal, dass die Fallback-Navigation
  benutzt wurde. Handbuch-Ehrlichkeits-Absatz erweitert.

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte Kopie
der getrackten Dateien (`git archive`) außerhalb des Repos,
kein Mount (First-Run-Wizard erwartet), korrupte Fixtures nur
im Scratch (GVID-Index, Legacy-Claim-Meta, Projekt-Autosave,
17 Snapshots), Server nur 127.0.0.1:8812, danach beendet.
Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-as/`.

- Korrupter GVID-Index → `gvid_index_status: "corrupt:
  JSONDecodeError …"` + `gvid_unavailable_reason` statt plain 0.
- Korrupte Claim-Meta → `levels: {}`, Warnung
  `SPAWN_OVERRIDE_LEGACY_META_CORRUPT` (kein Unclaimed-Import).
- `/api/projects` im Browser: `projqa` mit `stats_warning`
  („autosave unreadable … counts … not the real project
  size“), `snapshots_returned: 15`, `snapshots_truncated: true`.
- Audio-Helper zweimal → ein Toast, im Screenshot sichtbar
  (`02`); Handbuch-Text vorhanden (`03`).
- 0 Page-Errors, 0 Responses ≥400. Ehrlich: Tab-Fallback-Toast
  und Projekt-Warnzeile sind per Test-Pin/Node geprüft, nicht
  im Screenshot (Wizard verdeckt die Projektliste).

### Tests

Neu `tests/test_paket_as_corrupt_indexes.py` (10 Tests):
GVID-Index korrupt/fehlend/fehlerhafte Einträge gegen echtes
Backend in Temp-Dirs, Legacy-Claim korrupt/fehlend/fremd,
Summary-512er-Cap mit 513 Dateien, Mount-Marker-Log einmal,
Projekt-Autosave/Snapshot-Cap, Audio-Helper echt unter Node
(zwei Aufrufe → ein Toast), Wiring-Pins. Gesamtsuite:
822 → **832 grün** (1 env-gated Skip, `unittest discover`,
`TMPDIR` im Workspace, da `/tmp` voll war — nichts gelöscht),
Node-Syntaxchecks aller `frontend/*.js` sauber. Ruff hier
nicht installiert (CI prüft).

### Offene Punkte / nächster Schritt

Unverändert Blocker 1 (Playtest an Nils' Installation, jetzt
inkl. korrupter Index-/Claim-/Autosave-Dateien an echter
Installation), Blocker 2 (DLL-Neubau), Blocker 3
(Versions-Bump), Blocker 5 (GitHub-CI). Weiter offen,
bewusst: Gruppen-Hierarchie, Dialog-Editor-Tiefe +
Spawn-Katalog (brauchen Basis-Configs), Trash-/Originals-
Rotation (Nils' Entscheidung), globale Stores (Migration),
Mesh-Kanten-Align (Bounding-Boxes im Backend), Drag aus der
Liste, History-Persistenz über Browser-Neustart (eigenes
Restore-Konzept). Go/No-Go unverändert: **GO für
Alpha-Vorbereitung, No-Go für Tag/Release.** Nächster
Schritt: Abschluss-Backup aktualisieren, dann Nils' Playtest
nach `docs/PLAYTEST.md`.

## Paket AT: Korrupte Stores ehrlich, kein Überschreiben (20.12.2026, Nacht)

### Priorisierung (ehrlich)

Release-Blocker brauchen weiter Nils' Maschine (Playtest,
Windows-DLL, GitHub-CI; Versions-Bump erst zum Release). Der
Scan nach der nächsten Schicht stiller Fehler fand die
Datenverlust-Klasse hinter Paket AS: korrupte Store-Dateien, die
als leer/Defaults gelesen und beim nächsten Save überschrieben
wurden — plus einen echten Cross-Project-Leak auf dem Lesepfad.

### Umgesetzt

- **Korrupte Spawn-Claim-Datei leakte auf dem Lesepfad:** Paket
  AS schloss sie nur aus dem Export aus; `GET /api/level_spawns`
  (`backend/server.py`) zählte sie weiter als „unclaimed“ und
  servierte den Legacy-Cache dem aktiven Projekt. Jetzt:
  `_legacy_spawn_claim` liefert `(claim, corrupt_reason)`, nur
  fehlende Meta (oder Meta ohne Claim) behält die Legacy-Annahme,
  korrupt/nicht-objektförmig schließt aus + Log +
  `legacy_spawn_claim_warning`/`warning` in der Payload (Meta-
  Zeile zeigt die Warnung jetzt auch auf dem Parsed-Pfad), und
  der Claim-Meta-Stat ist Teil des Response-Cache-Keys (Reparatur
  invalidiert). **QA-Fund dabei:** Ohne `index/spawns_parsed`
  fällt `SPAWNS_PARSED_DIR` auf den Cache-Ordner zurück — der
  „Base“-Kandidat war dann dieselbe Legacy-Datei und umging die
  Claim-Prüfung komplett (auch bei gültigem Fremd-Claim). Der
  Base-Kandidat wird jetzt nur angehängt, wenn er nicht dieselbe
  Datei ist.
- **Korrupter Custom-Quest-Template-Store:** las sich als „keine
  eigenen Templates“ (nur Log), der nächste Save überschrieb ihn
  mit nur dem neuen Template. Jetzt `custom_templates_warning`
  in der Payload + Toast beim Preset-Load, Nicht-Listen-Form ist
  ebenfalls korrupt, Save verweigert
  (`CUSTOM_TEMPLATES_CORRUPT`, Datei unberührt).
- **Korrupter Custom-Quest-Item-Store:** gleiches Muster —
  Clone/Delete überschrieben ihn, Bundle schrieb leere LTX.
  Jetzt `store_warning` in Liste/Clone-Ergebnis, lesbarer Mirror
  recovered benannt („recovered N item(s) from …“), ohne lesbare
  Kopie verweigern Clone/Delete/Bundle
  (`CUSTOM_QUEST_ITEMS_CORRUPT`, Datei unberührt).
- **Korruptes Projekt-Manifest:** las sich still als Defaults
  (Fake-Titel/Version/Entry-Points in der Projektliste), der
  nächste `save_manifest` überschrieb es mit Defaults. Jetzt
  `manifest_warning` in der Projekt-Summary + Warnzeile in der
  Projektliste, Nicht-Objekt-Manifest loggt, `save_manifest`
  verweigert mit benanntem Grund (POST meldet ehrlich 500 statt
  Fake-Erfolg; Datei unberührt).
- **Fake-ok-Fallbacks:** Fehlende Services für Custom-Items/
  Campaign-Templates/Spawn-Katalog antworteten `ok:true` mit
  leerer Liste — jetzt ehrlich 503 wie beim Item-Template-
  Endpoint. Handbuch-Ehrlichkeits-Absatz erweitert.

### Sichtprüfung

Headless Chromium (Playwright, SwiftShader), isolierte Kopie
der getrackten Dateien (`git archive`) außerhalb des Repos,
kein Mount (First-Run-Wizard erwartet), korrupte Fixtures nur
im Scratch (Legacy-Claim + Legacy-Spawns, Template-/Item-
Store, Projekt-Manifest), Server nur 127.0.0.1:8813, danach
beendet. Screenshots + `qa-results.json`:
`~/workspace/your_files/playtest-2026-12-20/paket-at/`.

- Erster QA-Lauf fing den Same-Dir-Bypass: `foreign_spawn`
  wurde trotz Warnung serviert → gefixt, zweiter Lauf
  `spawn_names: []` + `legacy_spawn_claim_warning` benannt.
- Campaign-Templates: 4 Builtins + `custom_templates_warning`,
  Toast im Screenshot sichtbar (`02`); Custom-Items `count: 0`
  + `store_warning`, Clone verweigert
  (`CUSTOM_QUEST_ITEMS_CORRUPT`); `/api/projects`: `projqa` mit
  `manifest_warning`, andere Projekte `null`.
- Alle vier korrupten Fixtures nachher byte-identisch
  (nichts überschrieben), Handbuch-Text vorhanden.
- 0 Page-Errors, 0 Responses ≥400. Ehrlich: Projekt-Warnzeile
  ist per Test-Pin geprüft, nicht im Screenshot (Wizard
  verdeckt die Projektliste); der Toast wurde über denselben
  `showStudioToast`-Pfad ausgelöst, den der Preset-Load nutzt.

### Tests

Neu `tests/test_paket_at_corrupt_stores.py` (14 Tests):
Claim fehlend/korrupt/nicht-objekt/gültig/ohne Claim gegen
echtes Backend, Same-Dir-Bypass als Integrationstest über
`dispatch_inprocess_request` (korrupt + Fremd-Claim servieren
keine Spawns), Template-/Item-Store korrupt (Warnung, Save/
Clone/Delete-Verweigerung, Datei unberührt), Mirror-Recovery
benannt, Manifest korrupt (Summary-Warnung, Save-Verweigerung,
Datei unberührt) + fehlendes Manifest unverändert, Wiring-Pins
(Frontend-Warnungen, keine Fake-ok-Fallbacks). Gesamtsuite:
832 → **846 grün** (1 env-gated Skip, `unittest discover`,
`TMPDIR` im Workspace), Node-Syntaxchecks aller
`frontend/*.js` sauber. Ruff hier nicht installiert
(CI prüft).

### Offene Punkte / nächster Schritt

Unverändert Blocker 1 (Playtest an Nils' Installation, jetzt
inkl. korrupter Claim-/Template-/Item-/Manifest-Dateien an
echter Installation), Blocker 2 (DLL-Neubau), Blocker 3
(Versions-Bump), Blocker 5 (GitHub-CI). Weiter offen, bewusst:
Gruppen-Hierarchie, Dialog-Editor-Tiefe + Spawn-Katalog
(brauchen Basis-Configs), Trash-/Originals-Rotation (Nils'
Entscheidung), globale Stores (Migration), Mesh-Kanten-Align
(Bounding-Boxes im Backend), Drag aus der Liste,
History-Persistenz über Browser-Neustart (eigenes
Restore-Konzept). Go/No-Go unverändert: **GO für
Alpha-Vorbereitung, No-Go für Tag/Release.** Nächster Schritt:
Abschluss-Backup aktualisieren, dann Nils' Playtest nach
`docs/PLAYTEST.md`.

## UI-Cleanup Schwarz/Gelb (20.12.2026)

Nils' Vorgabe: UI aufräumen, schwarz/gelb wie die GitHub-Page,
Vorlage `frontend/assets/anomaly_studio_banner_yellow_black.png`.
Tab-Ansicht, Sprache, Funktionen und APIs unverändert.

- Neue Präsentationsschicht `frontend/studio_cleanup.css`
  (als letztes Stylesheet geladen): fast schwarze Flächen
  (`#050505`/`#0a0a0a`/`#111111`), Signalgelb `#f7c500` nur für
  aktive Tabs, primäre Aktionen, Auswahl, Fokus und wichtige
  Status; neutrale Grautöne für alles andere. Blaue/grüne/
  violette Aktionsflächen im Header, in der 3D-Toolbar und im
  Inspector auf Schwarz/Gelb/Grau zurückgeführt.
- Banner wiederverwendet: Ausschnitt des gelb-schwarzen Banners
  als Markenzeichen im Header, dezente Hazard-Linie unter dem
  Header wie im Banner.
- Hierarchie: Tabs als eine gruppierte Leiste, Export als einzige
  gelbe Primäraktion im Header, sekundäre Aktionen neutral,
  Badges/Status zurückgenommen, Fokus-Ringe in Gelb,
  konsistente Radien/Abstände/Scrollbars.
- 3D-Toolbar liegt jetzt im Layoutfluss statt über der Karte
  (keine abgeschnittene dritte Zeile mehr), scrollt bei Bedarf.
- Konsole von 185 px auf 132 px reduziert (Einklappen und
  Ziehen unverändert), gibt der Arbeitsfläche Höhe zurück.
- Kleine Fenster: bei 1024×700 schmalere Sidebars, Tabs in
  eigener scrollbarer Zeile, Tech-Demo-Badge ausgeblendet,
  Toolbar begrenzt und scrollbar; Desktop-Layout unverändert
  in der Struktur.
- Verifikation: Playwright-Headless, alle fünf Tabs plus
  1024×700 vorher/nachher unter
  `~/workspace/your_files/ui-cleanup-2026-12-20/`, 0 Page-Errors.
  Volle Suite: **846 Tests grün** (1 env-gated Skip),
  `node --check` für alle `frontend/*.js` sauber.
- Offen: einzelne Inline-Farben in seltenen Dialogen/Modals
  sind noch blau/grün; doppeltes Undo/Redo (Header + Inspector)
  bewusst nicht entfernt, weil beide Arbeitsweisen genutzt
  werden. Kein Push, kein Tag.

## Modulares responsives UI-System (20.12.2026)

Nils' Vorgabe: Fenster und Größen müssen passen, komplettes
adaptiertes modulares System für spätere Erweiterungen,
responsiv von 4K bis 720p. Tab-Ansicht, Funktionen, Sprache
und APIs unverändert, Design schwarz/gelb.

Ist-Zustand (Playwright, 3840×2160 bis 640×800, alle Tabs):
- Bei 4K wirkten Schrift und Panels verloren (fixe 310/350 px,
  13 px Schrift auf 3840 px Breite).
- Bei 1280×720 blieben nur 438 px Workspace-Höhe (Header-Umbruch
  plus Konsole), Inspector-Buttons liefen rechts aus dem Bild.
- Bei 640 px Breite waren Sidebars nicht volle Breite und der
  Story-Viewport 2882 px hoch; Asset-Tab hatte ein überlaufendes
  Code-Element bei 720p.

Umsetzung: neue Schicht `frontend/studio_design_system.css`
(als letztes Stylesheet geladen), Doku `docs/UI_DESIGN_SYSTEM.md`.
- Tokens (`--ds-*`): Farben, Abstände, Radien, Schatten,
  Typografie, Control-Höhe, Panel-Breiten mit Min/Max.
- Layout-Primitive: App-Shell (100dvh), Sidebar/Inspector
  (Token-Breite, ziehbar, Innen-Scroll), Viewport füllt Restplatz.
- Komponenten: Buttons, Tabs, Badges, Inputs, Listen, Toolbars
  (umbrechen + scrollen), Blueprint-Knoten, Dialoge (Viewport-Fit,
  Innen-Scroll), Konsole höhenbegrenzt.
- Breakpoints: ≥2560 (QHD/4K, größere Schrift/Panels),
  1920–2559, 1440–1919 Standard, ≤1439 kompakt,
  ≤1024 720p-Klasse (Panels 215/240 px, Tabs scrollbare Zeile,
  Konsole ≤30dvh), ≤760 gestapelt (Panels volle Breite,
  Viewport 52dvh).
- Erweiterungsregeln in der UI-Doku: neue Panels erben Sizing,
  Scrollen und Breakpoints; Farben nur über Tokens.

Verifikation: Playwright-Headless alle Tabs bei 3840×2160,
2560×1440, 1920×1080, 1600×900, 1280×720, 640×800 plus
Settings-Dialog bei 4K/720p, 0 Page-Errors, kein horizontaler
Scroll im Hauptlayout (scrollWidth == Viewport-Breite),
Screenshots `~/workspace/your_files/ui-modular-2026-12-20/`
(before/after). Volle Suite: **851 Tests grün** (1 env-gated
Skip, +5 neue Design-System-Tests), `node --check` sauber.
Kein Push, kein Tag. Offen: einzelne Inline-Farben in seltenen
JS-Dialogen sind per Token-Regeln überstimmt, aber nicht aus
dem JS entfernt.

## UI-Redesign (20.12.2026)

Nach Nils' Kritik („sieht noch nicht gut aus“, Design-Vorgabe nicht zu
streng) wurde zuerst ein Layout-Plan erstellt und dann umgesetzt:
`frontend/studio_redesign.css`/`studio_redesign.js` als neue, rückrollbare
Schicht. Ruhiges Graphit, Gelb sparsam, einzeilige Kopfzeile, gruppierte
Toolbar, Inspector-Abschnitte, Konsole als Statusleiste. Tabs, Funktionen
und APIs unverändert. Verifikation: Playwright-Screenshots aller Tabs bei
1920×1080 und 1280×720 (`~/workspace/your_files/ui-redesign-2026-12-20/`),
0 Page-Errors, volle Suite 851 Tests grün (1 Skip), `node --check` sauber.
Offen: Quest-Toolbar ist noch nicht in Gruppen gegliedert, einzelne
Inline-Farben in seltenen Dialogen bleiben überstimmt statt entfernt.


## UI-Farbpalette Graphit/Beton/Oliv/Petrol/Amber (20.12.2026)

Nils hat die Palette festgelegt: Graphit `#292D30` (Grundflächen),
Beton `#777873` (Betonoptik/Ränder), Oliv `#51583B` (Zone/Auswahl),
Petrol `#174B50` (Technik/Info), Amber `#C58A3A` (Primäraktion,
Fokus, Warnung). Alle Design-Tokens und die Legacy-Inline-Farben in
HTML/JS/CSS wurden auf diese Anker und daraus abgeleitete Abstufungen
umgestellt; kein grelles Gelb, kein Blau/Grün/Türkis außerhalb der
Palette (3D-Gizmo-Achsen ausgenommen). Textkontraste WCAG AA
(Haupttext 11,1:1, Sekundär 7,0:1, Kleinsttext 5,0:1 auf Graphit).
Tabs, Funktionen, APIs, EternalPainModding-Icon und Responsive
4K–720p unverändert. Verifikation: Playwright-Screenshots aller Tabs
bei 1920×1080 und 1280×720
(`~/workspace/your_files/ui-palette-2026-12-20/`), 0 Page-Errors,
volle Suite und `node --check` siehe Commit. Kein Push, kein Tag.

## Quest-Toolbar-Gruppen + UI-Polish (20.12.2026)

Quest-/Story-Toolbar wie die 3D-Toolbar in Gruppen gegliedert:
Nodes, Check (Validation/Pre-Flight), Layout (Auto-Layout),
History (Undo/Redo), Export (Export Quest, Amber-Primäraktion) und
More-Overflow (Grid Snap, Align to Grid, Export All Custom, Quest
Logic Guide, Item Cloner, Auto-Start, Reset Graph). Eine ruhige
Zeile bei 1920×1080 (Labels/Badge unter 2100 px ausgeblendet),
horizontales Scrollen bei 1280×720 wie die 3D-Toolbar. Aktive
Zustände Oliv, Status Petrol, Primäraktion/Fokus Amber. Nur
bestehende Knoten verschoben, keine IDs/Handler/APIs geändert,
keine Funktion entfernt. Polish: Sub-Tab-Aktivzustand,
Leerzustände, Disabled-/Pressed-Zustände, Abstände.
Verifikation: Playwright alle Tabs 1920×1080 + 1280×720 inkl.
geöffnetem More-Menü, 0 Page-Errors, Screenshots
`~/workspace/your_files/ui-polish-2026-12-20/`; Tests und
`node --check` siehe Commit. Kein Push, kein Tag.
Offen: einzelne Inline-Farben in seltenen Dialogen bleiben
überstimmt statt aus dem Code entfernt; Quest-Toolbar scrollt bei
720p horizontal (Export/More dann per Scroll erreichbar).

## EXE-/Linux-Launcher-Prüfung (20.12.2026)

Geprüft: `launch_anomaly_studio.sh/.bat`, native Launcher-Quellen
(`tools/native_launcher_linux64.c`, `tools/native_launcher_win64.c`),
Release-Builder (`cli/build_releases.py`), `backend/fast_cform.dll`,
`backend/libfast_cform.so`, `backend/native/libxr_unpack.so`.

Befunde:
- **Keine `AnomalyStudio.exe` und kein `tools/win_runtime/` im Repo**
  (gitignored, nur auf Nils' Maschine). Ein frischer Klon kann das
  Windows-Archiv nicht bauen; der Builder meldet das ehrlich.
  Die EXE selbst konnte hier nicht analysiert oder ausgeführt werden.
- **`backend/fast_cform.dll` ist veraltet**: PE32+ x86-64, 150 KB,
  aber 6 Packer-Exporte fehlen (`pack_f32_s8/u8/s16`,
  `pack_indices_local_u16`, `pack_positions_u16_blocks`,
  `pack_indices_delta_varint`); `tools/build_fast_cform.py --verify`
  schlägt fehl. Folge: Windows nutzt langsamere Legacy-Payloads.
  Vor 0.2 auf Windows neu bauen. Linux-`.so` verifiziert OK.
- **Linux-Archiv baut und startet**: 3,11 MB, entpackter Server
  Smoke-Test PASS, nativer Launcher `--web` liefert HTTP 200,
  Shell-Launcher liefert HTTP 200. GTK-Self-Test ohne Display
  ehrlich übersprungen.
- **Linux-Launcher ließ verwaisten Server zurück** und meldete immer
  Exit 0; `system("xdg-open ...")` ersetzt. Gefixt: Signal-Handler
  beendet und wartet auf Kind, Exit-Code des Servers wird propagiert.
- **Shell-Launcher tötete fremde Prozesse** per `fuser -k` auf dem
  Port und meldete Erfolg auch bei Health-Timeout. Gefixt: Port
  belegt = ehrlicher Fehler, Timeout/Startabbruch = Exit 1,
  python3/curl-Prüfung, veraltete Versionsangabe entfernt.
- **Windows-Launcher-Quelle**: kein Fehlerdialog, Browser öffnete
  auch bei totem Server, Port wurde zwangsüberschrieben. Gefixt:
  MessageBox bei Startfehler, Prozess-Lebensprüfung vor Browser,
  vorhandener Port bleibt. Weiter offen (nur auf Windows prüfbar):
  ANSI-Pfade (`GetModuleFileNameA`, Unicode-Pfade brechen),
  fester 1,2-s-Sleep statt Health-Check, Server läuft nach
  Launcher-Ende als Orphan weiter, keine Signierung.
- **Batch-Launcher** startete eine fehlende EXE kommentarlos.
  Gefixt: Existenzprüfung mit Fehlermeldung, CRLF.
- Native Binaries: `libxr_unpack.so` weiterhin ohne Quelle/Hash-Doku
  (bekannt); SHA256 am 20.12.2026: fast_cform.dll
  `9a5c3ef7…ba8f`, libfast_cform.so `26cee8f9…0df3`,
  libxr_unpack.so `264d911c…eb22`.

Empfehlung Release-Builds: Windows-EXE + Embedded-Runtime in CI
bauen statt nur auf Nils' Maschine, DLL neu bauen und Export-Verify
als Gate, Launcher signieren, Health-Check statt Sleep, Unicode-API
im Windows-Launcher. Kein Push, kein Tag.

## SDK-Viewer-Fix (20.12.2026, Nils: „die SDK macht's halt korrekt")

Umgesetzt nach `sdk-viewer-analyse-2026-12-20.md` und
`viewer-regression-011-2026-12-20.md`:

- **P0 Farbe:** Atlas-LUT ×1,38 und Detail-/Gebäude-LUTs entfernt,
  sRGB-Ausgabe + ACES-Tonemapping, Editor-Lichter reduziert.
- **P0 Ehrlichkeit:** Fehlende Atlas-Texturen sind Amber/Beton-
  Schachbrett statt beige Tarnung, gezählt im `X-Studio-Atlas`-
  Header und per Toast gemeldet. FPS unter 1 heißt `<1 FPS (ms)`.
- **P0 Plain:** Echter View-Modus mit Kategorie-Farben, keine
  Neon-Vertexfarben; Terrain-Shader-Material wird getauscht.
- **P1 Terrain-Shader:** Farbkarte × RGBA-Maske × vier Detail-
  Texturen im GPU-Shader mit normalisierten Gewichten statt
  Splat-PNG-Baking (Splat bleibt Fallback ohne Terrain-Set).
  Detail-Zuordnung ist Fallback-Default; `shaders.xr` wird noch
  nicht geparst — ehrlich offen.
- **P1 Alpha-Wahrheit:** `.thm`-Sidecar (Chunk 0x0812,
  flBinaryAlpha/flHasAlpha, Detail-/Bump-Namen) schlägt die
  Dateinamen-Heuristik, die nur noch Fallback ohne `.thm` ist.
- **P1 Atlas:** 256-px-Kacheln (4096-px-Seiten) statt 128 px,
  Cap-Accounting unverändert ehrlich.
- **P2 Vegetation/LOD:** Baum-Aus­dünnung per Hartcode-Bereichen
  und Hash entfernt — alle Bäume. MT_LOD (mtype 6) wird mit
  Transform aufgenommen statt still verworfen. Distanz-LOD-
  Stufen und Wind-Shader bleiben offen.

Offen / nur mit Nils' echter Installation verifizierbar:
Farbwirkung mit vollständigen Basis-Texturen, Detail-Texturen
aus Basis-Anomaly (in New-Levels-Testdaten fehlen sie, Ersatz-
farben greifen), Tower-/Baum-Texturen, FPS auf der APU.

## NPC-/Item-Meshes im Viewer (2026-12-20)

- Befund: Mesh-Pfade der Promzone-Basis waren korrekt, aber Basis-OGFs
  fehlen in den New-Levels-Testdaten; Fallback war nur ein blasser
  Drahtkäfig, die Basis wirkte leer. Lagerfeuer hatte gar keinen Mesh-Pfad
  und fiel auf eine falsche Standard-Box zurück.
- Fix: Sichtbare Rollen-Platzhalter (humanoide Silhouette für NPCs,
  Kiste/Schlafsack/Werkbank/Lagerfeuer für Items) mit Rollen-Label,
  sofort sichtbar und durch das echte OGF ersetzt, sobald es lädt.
  Fehlende Meshes behalten Silhouette + Label statt Unsichtbarkeit.
  Lagerfeuer nutzt jetzt `dynamics/campfires/fireplace_1.ogf`.
- Verifikation: Screenshots `npc-item-meshes-2026-12-20/`, 878 Tests grün.
- Offen: Echte Basis-Meshes erst mit Anomaly-Installation/Download
  verifizierbar; Platzhalter sind Editor-Marker, keine Spiel-Assets.

## Real-Data-Test gegen Anomaly 1.5.3 (2026-12-20)

Setup: echte Installation (17 GB entpackt, MD5-verifiziert) plus
New-Levels-Addon per Symlink-Kombination als `anomaly_path`,
Server nur 127.0.0.1:8780, Projekt `prom_station_base`.
Screenshots: `real-data-test-2026-12-20/` (11 Bilder).

- **Texturabdeckung:** Promzona Atlas missing=0 (589 Texturen,
  3 Seiten; vorher 409/604 fehlend ohne Basisdaten). Garbage
  (l02_garbage) missing=0 (274 Texturen, 2 Seiten). Kein
  Schachbrett mehr in Level-Atlasen.
- **Viewer:** Bäume grün texturiert statt grau, Terrain blass-beige
  statt Neon, Plain klar unterscheidbar. Garbage-Bäume erst weiß,
  nach Textur-Ladezeit grün (Screenshot zu früh = Ladezustand).
  Stationsfläche bleibt sehr dunkel/schwarz (echte Textur, kein
  Checker). Terrain-Details weiterhin Fallback-Defaults
  (`shaders.xr` ungeparst).
- **Basis-Meshes:** NPC-OGFs laden echt (stalker_neutral-Varianten
  1,5–1,8 MB Payload), Figuren sichtbar statt Platzhalter;
  Item-OGFs (Box, Instrument, Equipment-Case, Sleepbag) liefern
  200. Campfire zeigt weiterhin Checker-Box in Nahaufnahme —
  offen prüfen. Platzierte Objekte aus Distanz klein; Ringe
  sichtbar.
- **Performance (Headless/SwiftShader, nicht APU):** Serverstart
  ~45 s (Indexierung 17 GB), Promzona-Geom-Payload 65 MB in
  12,2 s kalt, Garbage 47 MB in 4,5 s, Atlas-Seiten 2,7–28,6 MB,
  Level-Load im Browser ~47–49 s, RSS Server bis ~1,8 GB nach
  zwei Levels. Keine Page-Errors.
- **Bug gefunden+gefixt:** Test
  `test_missing_smart_errors_missing_npc_does_not` war nicht von
  lokalen Settings isoliert — mit echter Installation löste der
  Config-Index den NPC korrekt auf und der Test fiel. Config-Index
  im Test gemockt.
- Offen: FPS/Farben auf Nils' APU, Campfire-Checker, schwarze
  Stationsfläche, Basis nie in Engine gelaufen.

## Schwarze Stationsfläche + Campfire-Checker (2026-12-20)

- **Schwarze Fläche = Loch, kein Material:** Pixel exakt
  Szenen-Hintergrund (0x202326), texturiert und plain identisch.
  Ursache: Geometrie-Budget. Texturen waren nach Index-Anzahl
  absteigend sortiert; Baum-/LOD-Meshes (mtype 6/7/11) fraßen den
  24M-Index-Cap allein (Promzona gesamt 35,4M Indizes), kleine
  Gebäude-Texturen (roof/floor/walls) fielen komplett raus, Terrain
  unterm Gebäude ist engine-seitig ausgeschnitten -> Hintergrund.
  Fix: Statik (mtype 0/2) wird zuerst budgetiert, Vegetation/LOD
  füllt den Rest; innerhalb der Klasse kleine Texturen zuerst.
  Cap-verworfene Draws/Indizes werden jetzt in Stats/Header gezählt
  statt nur geloggt (Atlas missing=0 kaschierte das Loch).
- **Campfire:** Zwei Bugs. (1) Platziertes Campfire trug im State
  ein Ecolog-NPC-Mesh: leeres `mesh` wurde per Placement-Default
  still zu `stalker_ecolog.ogf`. Fix: explizit leeres Mesh bleibt
  leer (Platzhalter), nur fehlender Key behält NPC-Default. Basis
  unter kombiniertem Mount neu angewendet, State trägt jetzt
  `dynamics/campfires/fireplace_1.ogf`. (2) Amber Checker-Box war
  Level-Geometrie aus stale Atlas-Disk-Cache (Addon-Daten) ohne
  Mount-Bindung, Stats meldeten trotzdem missing=0. Fix: Atlas-
  Cache-Key enthält Mount-Version (v13), Missing-Stats als Sidecar
  auch bei Cache-Hit ehrlich.
- **Nebenbefund Flora-Alpha:** Einige Flora-.thm ohne Alpha-Flags
  trotz bimodalem DDS-Cutout renderten als schwarze Karten
  (Akazie 69 % Schwarzpixel). Flora-Name-Hint schlägt jetzt das
  fehlende Flag, Bark/Trunk bleiben opak.
- Tests: `tests/test_station_campfire_fix.py` (7 neu).
  Screenshots: `station-campfire-fix-2026-12-20/`.
- Offen: Cap verwirft weiterhin Vegetations-Geometrie bei großen
  Levels (jetzt ehrlich gezählt); FPS/APU und Engine-Lauf der
  Basis unverifiziert.

## UI-Overlap + Listen-Navigation (20.12.2026)

- **Ursache Header-Overlap:** Iteration-2-Grid (`auto 1fr auto`)
  überschrieb die ≤1024-px-Wrap-Regeln; die Auto-Spalte rechts
  behielt Min-Content-Breite und überlappte die scrollende Nav
  (1024×700: Project/Core/Export/EN/Tabs kollidierten).
- **Fix:** Grid-Areas, ≤1400 px zwei Zeilen, Project-Ellipsis,
  Export Amber primär, Icon oben links entfernt. Ultrawide-
  Breakpoints 21:10 und 3:1 mit Panel-clamps.
- **Listen:** Spawns (Promzone 975) Default 7 Gruppen eingeklappt
  + 8 Chips, 0 flache Zeilen; Levels Base/Addon/Unavailable;
  OGF/LTX Ordner-Gruppen; Quests Tasks/Conditions/Actions;
  Dialoge ID-Präfix; Tips/Partikel Cap 100 + Show-more.
  Platzierte Objekte bereits Suche/Gruppen/optgroup.
- **Verifikation:** Playwright 1024×700, 1280×720, 1920×1080,
  2560×1440 alle Tabs + 3440×1440, 0 Page-Errors, kein
  horizontaler Scroll (scrollWidth = Viewport). Headless-
  Screenshot-Timeouts bei Map-Canvas/5120 dokumentiert, Layout
  per Rect-Messung geprüft. Screenshots:
  `ui-overlap-fix-2026-12-20/`.
- Gebäude-Verstecken/Etagen (Nils-Frage, nicht gebaut):
  machbar per Three.js-Clipping-Plane (Y-Schnitt + Slider) bzw.
  Sichtbarkeit pro Draw-Gruppe (mtype Statik); Dach-only braucht
  Geometrie-Klassifikation, die es noch nicht gibt.

## Tutorial-Shot-Fixes: Ghost-Mesh, F-Framing, Zoom (20.12.2026)

- **Personal Box unsichtbar:** `equipment_box_01_case.ogf` ist ein
  absichtlich unsichtbares Ghost-Mesh (`glow/glow_ghost`, Alpha 0
  auf 100 % der Pixel, `models\model_aref`). Editor verwarf mit
  pauschalem `alphaTest: 0.1` alle Fragmente und entfernte nach
  "erfolgreichem" Load den Role-Placeholder. Fix: Ghost-Visuals
  flaggen (`invisibleVisual`), Placeholder behalten, Spawn-Marker
  nicht verstecken, OGF-Viewer/Ghost zeigen Amber-Wireframe,
  `alphaTest` nur für aref-Shader. Engine-Mesh/Section unverändert
  (im Spiel Interaktions-Proxy; sichtbares Prop ggf. zusätzlich).
- **F-Framing:** Distanz aus gerenderten Objekt-Bounds + FOV statt
  fix ~20 m; einzelnes NPC/Item rahmt jetzt bei ~4 m, Blickrichtung
  bleibt, Mindest-Elevation gegen Boden-Level-Shots.
- **Zoom:** Wheel-Dolly gedämpft (`zoomSpeed 0.9`), min 0.4 m /
  max 2500 m, dynamische Near-Plane (Paket AD) hält Nahaufnahmen
  unbeschnitten. Verifiziert: 288.4 m -> 275.4 m pro Wheel-Schritt.
- **Auswahl:** Cage als saubere Amber-Edges (LineSegments) statt
  Wireframe-Dreiecken, Ring Amber, Gizmo-Größe 0.85 -> 1.15,
  OGF-Material ohne Metalness (NPCs weniger dunkel).
- Tests: `tests/test_tutorial_shot_fixes.py` (5 neu).
- Tutorial-Screenshots neu aufgenommen (Shot-Plan), PDF erst nach
  Nils' Abnahme. Offen: NPC-T-Pose (kein Bone-Posing), Basis nie
  in Engine gelaufen, FPS/APU unverifiziert.

## Merc-Basis + lebendiges Promzone-Ökosystem (20.12.2026)

- Standort prom_12 „Gas station" (-17.5,-28.7,-334.5), 381,8 m
  südlich der Stationsbasis. Kollisionsprüfung gegen New Levels
  0.53: Redemption nutzt prom_1/5/6/7/8/10/15, prom_12 wird von
  keiner Quest/Dialog/Script referenziert; 35 eigene
  `prom_merc_*`-IDs gegen 8.401 externe IDs, 0 Kollisionen.
  Registrierung additiv DLTX, keine Datei überschrieben.
- Basis: Commander/Medic/Trader/Wachen/Fighter/Patrouille
  (Route Tankstelle → Wagon Camp → Mitte → Stations-Außenposten),
  4 wiederholbare Quests, Dialoge EN/RU, Fraktion killer.
- Ökosystem Garbage-Dichte (normaler PC, nicht APU-optimiert):
  Simulations-Squads prom_11 (Bandit vs. Loner, Hangar-Muster),
  prom_12 (Merc), prom_13/14 (Radar, umkämpft), Roaming-Props
  killer=1, Mutanten-Lairs unverändert. Respawn per Simulation.
- Export-Gate grün (88 Referenzen, 0 unaufgelöst), 18 Dateien,
  MO2-Zip deterministisch. Doku `docs/promzone-merc-base.md`.
- Offen ehrlich: nie in Engine gelaufen, DLTX-Merge/beh-Langroute/
  Fraktions-Relationen/Balancing unverifiziert, Playtest ab 25.12.
