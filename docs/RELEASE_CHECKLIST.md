# Release-Checkliste v0.2.0-alpha (Stand Paket AT, 20.12.2026)

Ehrlicher Stand: **No-Go für Tag/Release, bis die Blocker unten
abgehakt sind.** Code, Tests und Doku sind vorbereitet
(Branch `refactor/phase1-6-hardening`, kein Push/Tag ohne Nils'
Abnahme). Diese Liste ist die Arbeitsgrundlage für Nils und den
Release-Gang; Befunde und Messungen stehen in `docs/AUDIT.md`
(Pakete A–AT).

## Offene Blocker

1. **Playtest an Nils' echter Anomaly-Installation** (hier lief
   alles nur gegen Addon-Testdaten ohne Basis-Configs, 0
   Kampagnen/Dialoge). Konkrete Schritte unten.
2. **`fast_cform.dll` (Windows) neu bauen.** Die eingecheckte DLL
   stammt aus v0.1.0 und exportiert nur `build_cform_multilayer`,
   `extract_level_geom_draws` und `find_nearest_ai_node` — **keine**
   Packer. Windows serviert damit aktuell die Legacy-Payloads
   GEO2/CFRM (Promzone-Größenordnung 239 + 111 MB statt GEO5/CFR4
   79 + 50 MB). Die Fallbacks sind getestet, aber die Ersparnis
   kommt erst mit neuer DLL. Build-Skript seit Paket R:
   `python tools/build_fast_cform.py --target windows`
   (MSVC x64 Native Tools oder MinGW `x86_64-w64-mingw32-gcc`,
   auch als Cross-Compile von Linux). Das Skript baut in eine
   Temp-Datei, pinnt die Exporte per generierter `.def` auf
   exakt die neun Einstiegspunkte (`build_cform_multilayer`,
   `extract_level_geom_draws`, `find_nearest_ai_node` +
   `pack_f32_s8`, `pack_f32_u8`, `pack_f32_s16`,
   `pack_indices_local_u16`, `pack_positions_u16_blocks`,
   `pack_indices_delta_varint`) und ersetzt die DLL erst nach
   bestandener Export-/x64-Verifikation (pure Python, kein
   objdump nötig; `--verify backend/fast_cform.dll` prüft eine
   vorhandene DLL — die eingecheckte fällt ehrlich durch).
   Auf der Paket-R-Maschine war keine Windows-Toolchain
   vorhanden (kein MinGW/MSVC, Clang ohne Windows-Headers), die
   DLL ist also **noch nicht neu gebaut**; nach dem Bau auf
   Windows Smoke-Test: Level laden, Payload-Stats müssen
   GEO5/CFR4 zeigen.
3. **Versions-Bump** an allen Stellen (Liste unten), erst zum
   Release-Zeitpunkt, damit README-Downloads nicht auf
   nicht existierende Assets zeigen.
4. **Archive bauen + verifizieren:** Linux ist seit Paket T
   erledigt (`--linux-only`, Archiv gebaut + verifiziert + Smoke,
   siehe AUDIT Paket T); Windows-EXE/Runtime weiter nur auf Nils'
   Maschine, danach Release-Gate gegen eine isolierte Instanz.
5. **CI auf GitHub grün** (Push/PR): lokal ist nur
   Python 3.12/Linux verifiziert, die Windows-/3.10-/3.11-Matrix
   nicht.

Erledigt seit Paket AT: korrupte Stores ehrlich, kein Überschreiben — korrupte Legacy-Spawn-Claim-Datei leakt auch auf dem Level-Load-Lesepfad nicht mehr ins aktive Projekt (`legacy_spawn_claim_warning`, ausgeschlossen; QA-Fund: Same-Dir-Parsed-Fallback umging die Claim-Prüfung komplett), korrupte Custom-Quest-Template-/Quest-Item-Stores und korruptes Projekt-Manifest werden benannt (`custom_templates_warning`/`store_warning`/`manifest_warning` + UI-Warnung/Toast) und Save/Clone/Delete/Bundle verweigern statt leer/Defaults drüberzuschreiben, Service-missing-Fallbacks sind ehrlich 503 statt Fake-ok-Leerliste. Suite 846 grün.
Erledigt seit Paket AS: korrupte Index-/Meta-Dateien ehrlich — korrupte Legacy-Spawn-Claim-Datei zählt nicht mehr als „unclaimed“ und landet nicht im Export des aktiven Projekts (Warnung `SPAWN_OVERRIDE_LEGACY_META_CORRUPT`, ausgeschlossen), korrupter GVID-Index meldet `gvid_index_status`/`gvid_unavailable_reason` statt still GVID 0 (fehlerhafte Einträge gezählt übersprungen statt Crash), Export-Gate nennt den `l01_escape`-Fallback bei unlesbarem aktivem Level, Spawns-Summary nennt ihren 512er-Cap (`truncated_files`), korruptes Projekt-Autosave flaggt die Counts (`stats_warning` + Warnzeile) statt 0, Snapshot-15er-Cap benannt, korrupter VFS-Mount-Marker loggt den Remount einmal, Play-Mode-Audio- und Tab-Switch-Fehler toasten einmal statt still. Suite 832 grün.
Erledigt seit Paket AR: ehrlicher MO2-PIE-Sync — der Live-Mod-Sync schluckt Schreibfehler/fehlende `modlist.txt` nicht mehr per `except: pass`, während die UI „Teleport hook synchronized“ behauptete (Payload `mo2_synced`/`mo2_sync_error`, Meta „NOT synchronized“ + Toast, Launch bei Sync-Fehler verweigert statt stale Teleport-Hook); fehlgeschlagene Placed-/Ghost-Modelle toasten einmal statt still Wireframe-Käfig/Ring zu bleiben; Pointer-Lock-Verweigerung im Play-Mode nennt den Drag-Look-Fallback; Gizmo-World/Local-Pref läuft über den Storage-Helfer (Session-only-Toast statt stillem Vergessen). Suite 822 grün.
Erledigt seit Paket AQ: Storage-feste Prefs + geloggte Stille — blockiertes/volles Browser-Storage tötet die UI nicht mehr (Sprach-Init, Inspector-Breite, Play-in-Engine-Prefs über gemeinsamen `studioStorageGet/Set`-Helfer, ein „session only“-Toast pro Session, auch wenn der erste Fehler vor dem Toast-System anfällt), OGF-Texturliste nennt ihren 30er-Cap (`textures_total`/`textures_truncated`), korrupte Spawn-Summary-Dateien loggen statt still 0 zu zählen, sechs `except: pass`-Stellen (VFS-Textur-Lookup/-Dekodierung, Textur-/Atlas-Cache-Schreiben, Terrain-Maske, Export-Gate-Templates, Hot-Reload-Config-Clear, OGF-VFS-Ensure) loggen jetzt den Grund. Suite 817 grün.
Erledigt seit Paket AP: ehrliche Teil-Loads/Caps/Storage — `level.geom`/`level.ai`-Fehler beim Level-Load werden klassifiziert (404 = wirklich fehlend, nur Meta-Notiz; Netzwerk/5xx/invalid = Meta-Notiz + „Level partially loaded“-Toast, AI-Sampling gezählt) statt als „plain/0 AI“ durchzugehen, korrupte Partikel-Preset-Datei wird benannt (`custom_overrides_warning`) statt still zu verschwinden, Meta-Autosave speichert trotz werfendem Browser-Backup ins Backend (Toast einmal, Toggle „session only“), Quest-Bind-Dropdown nennt seinen 400-Spawn-Cap und behält den gebundenen Spawn, Typecheck-Toast zählt Fehlerzeilen über dem 5er-Cap. Suite 812 grün.
Erledigt seit Paket AO: ehrliche Placed-/Pick-/Grass-/Modell-Fehler — Placed-Objects-Refresh toastet „may be stale“ statt Objekte des vorigen Levels stehen zu lassen, Gizmo-Commit rollt bei Netzwerk-/Non-JSON-Fehler auf die alte Position zurück, Delete/Quest-3D-Pick nennen Netzwerkfehler (Pick bleibt aktiv), Grass-Toggle nennt den Revert-Grund, fehlende Spawn-Modelle/Texturen toasten einmal statt nur Konsole, Wire-/QA-Logs laufen über den ehrlichen Append. Suite 801 grün.
Erledigt seit Paket AN: ehrlicher Stale-/Silent-State — fehlgeschlagener Startup-Settings-Check öffnet den First-Run-Wizard nicht mehr als wäre nichts konfiguriert (Netzwerkfehler nicht mehr still), Custom-OGF-Import meldet Datei-/Netzwerk-/Non-JSON-Fehler („nothing was imported“, Button während Import deaktiviert) statt unbehandelter Rejection, SDK07-Inspect zeigt Ladezeile + Netzwerkfehler statt altem Item, Console-Poll toastet einmal pro Ausfall („may be stale“) + Recovery und nicht aufgezeichnete Log-Einträge werden benannt, Play-HUD löscht AI-Node bei Fehler/keinem Node statt stale ID (Race-Guard gegen alte Responses), Atlas-/Splat-Texturfehler toasten einmal pro Load statt nur Browser-Konsole, fehlgeschlagenes Undo-History-Seeding wird getoastet. Suite 795 grün.
Erledigt seit Paket AM: ehrliche Overview-/Listen-/Check-/Export-/Settings-Fehler — Level-Overview-Fehler sagt nicht mehr „keine Level, Pfad setzen“, OGF-/LTX-Listen und Quest-Overview/Presets/Partikel-Katalog verkleiden Backend-Fehler nicht als Leerstand/Null-Counts/„kein Katalog“, Spawn-Check und Lua-Simulation toasten kein „undefined PASS“ mehr, Lua-Regeneration und beide DB0-Exporte melden Fehler statt still/„Compiling…“ stehen zu lassen, Ordner-Picker (inkl. ehrlicher 250er-Fußnote mit exakter Zahl), nativer Browse-Fallback, Importable-Mods-Liste, Sprach-Save und Projekt-Badge („Project: ?“ statt stale Name) sprechen. Suite 788 grün.
Erledigt seit Paket AL: ehrliche Loads/Saves — ein fehlgeschlagener Kampagnen-/Dialog-Load (`ok:false`/Netzwerk) wird nicht mehr als leerer Graph scharf geschaltet (Reset behauptete Erfolg, nächster Edit hätte leer über echt gespeichert), sondern behält den vorherigen Graphen samt Identität und toastet den Grund; Quest-Template-/Node-/Tip-Saves, Quest-Item-Spawn, Partikel-Preset und Zone-Director-Save melden Fehler mit Backend-Grund statt still zu scheitern (letzter `alert()`-Fallback weg); Director-Entities ohne `level.ai` bekommen LVID/GVID 0 statt erfundener 1, Eden-Level-Sync meldet Fehler und retryt; Landscape-Schritte/SDK07 lassen kein „Loading…“/Null-Render stehen. Suite 780 grün.
Erledigt seit Paket AK: ehrliche Fehler statt Fake-Erfolg — Graph-Autosave stirbt bei einem Netzwerkfehler nicht mehr still für immer (Toast + Retry beim nächsten Edit), Live-Validierung zeigt bei Backend-Ausfall „Validation: unavailable“ statt eines stale „OK“ und retryt, Copy-Buttons (Launch-Command, Snippets, Console-Log, Lua-Script) behaupten „copied“ erst nach erfolgreichem Clipboard-Write, die letzten nativen `confirm()`-Dialoge (Multi-Delete, LTX-Override-Delete) sind In-App-Dialoge (Cancel fokussiert, Esc = Cancel, Namen als Text). Fund dabei: Cache-Registry behält jetzt alle Invalidatoren (eine doppelt geladene Modulinstanz stahl sonst die Registrierung) und der AJ-Test schreibt nicht mehr ins echte Repo. Suite 771 grün.
Erledigt seit Paket AJ: Single-Quest-Export nutzt dasselbe Mod-Archiv-Panel wie Export-All (Name/Version/Autor editierbar, Vorschau, Warnungen; vorher hartcodiert).
Erledigt seit Paket AI: letzte `prompt()`-Flows weg — Mod-Archiv-Panel (Name/Version/Autor editierbar statt hartcodiert, Vorschau des exakten `exports/<name>_v<version>.zip` inkl. Sanitizing-Ansage, leerer Name verweigert, Button während Export deaktiviert, Netzwerkfehler + Backend-Warnungen ehrlich in der Statuszeile; Single-Quest-Export meldet Fehler jetzt statt still zu scheitern) + Kamera-Bookmarks per Namensfeld (Save/Delete view, Duplikate verweigert, Cap 100/80, Storage-Fehler ehrlich gemeldet; Löschen ging vorher gar nicht). Im Frontend kein `prompt(` mehr.
Erledigt seit Paket AH: Per-Objekt-Hide/Solo/Show-All (Placement-Panel, persistiert, ein Undo-Schritt, versteckte Objekte `[hidden]` in der Liste + Zähler, still exportiert, Kopien starten sichtbar) + Level-Load-Abbrechen (Cancel-Button während des Loads, AbortController auf den vier Daten-Fetches, ehrlicher Abbruch-Zustand mit Save-Sperre; gestartete Textur-Builds werden verworfen statt abgebrochen) + Quest-Item-Cloner als Panel statt drei `prompt()`-Dialogen (Vorschau der exakten Section/String-ID, leere Section verweigert, Replace wird angesagt; Bug-Fund: Anzeigename landete als `inv_name` in LTX/XML, jetzt `st_<section>_name`).
Erledigt seit Paket AG: Plain-Texturmodus (Layers-Menü,
Level-Geometrie/Spawn-OGFs/platzierte Objekte ohne Texturen,
exakter Restore, Marker/Ringe/Ghost ehrlich ausgenommen,
spät geladene Materialien joinen den Modus) + Gizmo
World/Local (Toolbar-Select, im Browser gemerkt, Scale
bleibt immer lokal und wird so beschriftet) + Clipboard-
Persistenz (Copy überlebt Browser-Neustart per localStorage,
`story_id` nie gespeichert, Restore nur validiert mit
Backend-Caps, Storage-Fehler ehrlich im Toast).
Erledigt seit Paket AF: History-Panel im Map-Inspector (eine
History sichtbar: Kind + Label, Undo neueste/Redo nächste
zuerst, Klick springt dorthin, erste Verweigerung stoppt den
Jump und der Toast nennt applied/requested ehrlich; max. 30
Zeilen pro Richtung mit Fußnote) + Eden-RMB-Fly (RMB halten =
Mouse-Look, WASD/QE fliegen, Shift schnell; ohne RMB behalten
W/E/S/Q ihre Gizmo-Bedeutung; RMB ist jetzt Fly statt Pan,
Pan bleibt Ctrl/Cmd+LMB — HUD/Handbuch sagen es).
Erledigt seit Paket AE: Copy/Paste platzierter Objekte
(Ctrl+C/Ctrl+V + Buttons; Clipboard überlebt den
Level-Wechsel, Paste ins aktuelle Level mit Move-Δ-Offset,
atomar, ein Undo-Schritt, gesperrte Zielgruppe verweigert
ganz; `story_id` geleert, Clipboard-AI-IDs werden nie
gelesen — LVID/GVID starten bei 0 und werden an der
Paste-Position neu gebunden, `ai_ids_missing` meldet
ehrlich, wie viele ohne frische IDs blieben) + Select All
(Ctrl+A, respektiert Suche/Gruppenfilter und nennt
gefiltert-vs-gesamt) + letzte stille Trunkierungen
(Partikel-Liste 300, SDK-0.7-Liste 250 mit Fußnote/
Leerzustand; Graph-Validierung sah still nur die ersten
2000 Spawns, jetzt alle).
Erledigt seit Paket AD: Array-Platzierung (N zusätzliche
Kopien pro selektiertem Objekt, je einen Move-Δ-Schritt
weiter, atomar, ein Undo-Schritt, Lock verweigert ganz,
Null-Schritt/Spanne/Count ehrlich verweigert, story_id auf
Kopien geleert) + Duplicate-/Array-Kopien binden LVID/GVID
an ihrer Position neu (vorher erbten sie die AI-IDs der
Quelle, auch bei großem Offset; Rebind-Zahl ehrlich in
Toast/Log) + Spawn-Liste (350) und Patrouillen (400)
trunkieren nicht mehr still (Fußnote/Meta mit exakten
Zahlen) + dynamische Kamera-Near-Plane (Übersicht ~1 m,
Nahinspektion 0,05 m statt Clipping).
Erledigt seit Paket AC: Align/Distribute für Multi-Select
(Align ≥ 2 auf Min/Mean/Max der Achse, Distribute ≥ 3
gleichmäßig zwischen den Extremen, Endpunkte bleiben;
Objekt-Ursprung, keine Mesh-Kanten-Behauptung; atomar, ein
Undo-Schritt, Lock verweigert ganz, No-op ohne Undo) +
Hover-Highlight im 3D-Editor (platzierte Objekte/Spawns:
Tooltip + bernsteinfarbener Ring, erster auflösbarer Hit
gewinnt, Patrol-Tooltip war toter Code und geht jetzt;
Hover löscht bei Leave/Place-Modus/Gizmo-Drag) +
Multi-Selektierte violett statt unsichtbar-selektiert und
F rahmt die ganze Auswahl statt sie auf den Primary zu
reduzieren.
Erledigt seit Paket AB: echter AI-Node-Snap (die alte
„Vertex/AI-Snap“-Checkbox war ein 0,7-m-Raster-Fake ohne
AI-Daten; jetzt bewegt Ground (G) die Auswahl auf den
nächsten echten `level.ai`-Node, max. 10 m, Toast nennt
Node-ID/Distanz, ohne `level.ai`/off-navmesh ehrliche
Verweigerung ohne Bewegung; Python-Fallback-Scanner liest
v13-Records jetzt korrekt und liefert die GVID wie nativ).
Erledigt seit Paket AA: Scale-Ehrlichkeit (geprüft: Engine-
Spawn/Lua hat kein Scale-Muster — kein Fake-Export, kein
Multi-Scale; stattdessen Warnbox im Placement-Panel mit
exakter Zahl, Lua-Warnung + Script-Header, Export-Gate trägt
`PLACED_SCALE_NOT_EXPORTABLE`, Scale-Bounds 0,05–20).
Erledigt seit Paket Z: Pivot-Rotation für Multi-Select
(„Rotate Selected“ dreht die Auswahl atomar um ihr
Zentrum, Höhe unverändert, Yaw dreht mit und wird auf
(−180, 180] normalisiert, ein Undo-Schritt, Lock
verweigert ganz; Scale bleibt bewusst Einzelobjekt, weil
`scale` nicht im Lua-Export landet); veraltete
Multi-Select-Texte korrigiert; leeres Δ-/Winkel-Feld ist
keine stille 0 mehr; `group_move` nutzt die gemeinsamen
Validierungs-Helper.
Erledigt seit Paket Y: Gruppen-Multi-Delete/-Duplicate
(Multi-Select atomar löschen mit Bestätigung/ein Undo-Schritt
bzw. mit Move-Δ als Kopier-Offset duplizieren; Kopien frische
IDs/Namen, `story_id` auf Kopien geleert, Kopien werden die
Auswahl; Lock verweigert ganz).
Erledigt seit Paket X: Gruppen-Multi-Move (Multi-Select per
ΔX/ΔY/ΔZ atomar verschieben, ein Undo-Schritt, Lock verweigert
ganz); Config-Index liest LTX-Overrides mit höchster Priorität
und wird bei LTX-Save/Delete/Restore geleert; `config_index`
und `spawn_data` in der zentralen Cache-Registry;
Generations-Guard deckt auch `import_mod`/`export_db0`.
Erledigt seit Paket W: LTX-Diff-Ansicht Override vs.
Pre-Edit-Snapshot in der UI (Legacy-Overrides ohne Snapshot
ehrlich als „Diff unavailable“ statt Fake-Diff gegen den
Mount-Cache; Anzeige-/Eingabe-Caps mit exakten Counts);
Trash-/Originals-Größen in API + Sidebar sichtbar (Rotation
bleibt Nils' Entscheidung, nichts wird auto-gelöscht).
Erledigt seit Paket V: LTX-Override-Liste/-Löschen/-Undo in der
UI (Soft-Delete in Projekt-Trash, Pre-Edit-Snapshot stellt den
Mount-Cache exakt zurück, Legacy-Overrides ehrlich markiert);
`.bak`-Backups hängen das Suffix an statt es zu ersetzen (keine
Kollision mehr, Autosave-Backup jetzt `state_latest.json.bak`).
Erledigt seit Paket U: LTX-Editor-Edits sind Projekt-Overrides
und landen im .db0-/MO2-Export (vorher still nur im Mount-Cache);
Endnutzer-Archiv schlank (keine tests/.github/AUDIT/Builder,
Linux 1,32 MB/106 Einträge, Verifikation lehnt Dev-Dateien ab);
Native-Packer verweigern ungedeckte Counts (Segfault-Fund).
Erledigt seit Paket T: Playtest-Anleitung `docs/PLAYTEST.md` +
FPS-Anzeige im Editor + Linux-Archiv-Build/Verify ohne
Windows-Runtime + CI-Schritte lokal simuliert (Ruff 0.17.8, Gate,
Node, Python-3.10-Grammatik-Test; echte 3.10/3.11/Windows-Legs
erst in GitHub-CI). Erledigt seit Paket M: Scope-Entscheidung Preview-Panels
(Paket N, ehrlich als Preview gekennzeichnet), Geom-Payload
GEO5 und Batch-Mounts (Paket Q), zlib verworfen + DLL-Build-
Skript + Security-Audit (Paket R), Gesamt-QA-Endabnahme
QA-01–QA-18 alle PASS (zwei kleine Funde S-01/S-02 gefixt)
und Promzone-Basis-Endabnahme inkl. MO2-Zip (Paket S,
Tabelle in `docs/AUDIT.md`).

Nicht blocker für eine Alpha: flache Gruppen, Functor-Gates nur
markiert statt evaluiert, RU experimentell, Kaltstart-Rest
(Erst-Materialisierung aus den `.db0`), zlib-Payload-Sektionen
(Decoder ist synchron; siehe AUDIT Paket Q).

## Playtest an Nils' Installation (Blocker 1)

Ausführliche Schritt-für-Schritt-Anleitung: **`docs/PLAYTEST.md`**
(inkl. FPS-Tabelle, MO2-Zip, Melde-Vorlage, Ergebnis-Tabelle).
Kurzliste zur Abnahme unten. Vorher: Backup der
Installation/MO2-Profile, Studio aus dem Branch starten, Server
nur lokal.

- [ ] Studio startet, Setup erkennt Anomaly-/MO2-Pfad, Level-Liste
      zeigt Basis- + Addon-Level mit echten Zahlen (keine
      Fake-Counts).
- [ ] Ein Basis-Level und Promzone laden: Texturen mit
      Basis-Texturen sichtbar, keine Löcher/Risse, Ladezeit und
      FPS auf der Ryzen-5-5600G-APU notieren (hier nur
      SwiftShader-Software-Rendering, keine FPS-Aussage möglich).
- [ ] Objekt platzieren, Snap-to-Ground, verschieben, Undo/Redo,
      löschen; Platzier-Höhe plausibel.
- [ ] Kampagnen-Graph: öffnen, ändern, Autosave, Reload
      (Restore), **Reset Graph…** auf frischen Config-Stand,
      Ctrl+Z stellt wieder her.
- [ ] Dialog-Graph-Reset und Custom-Graph neben echter Kampagne.
- [ ] Gruppen: Multi-Assign, Hide/Lock, Persistenz nach Reload;
      Multi-Move (ΔX/ΔY/ΔZ) mit mehreren Objekten + Undo,
      Lock verweigert den ganzen Move; Multi-Delete +
      Multi-Duplicate (Kopien ausgewählt, `story_id` geleert);
      Pivot-Rotation (Rotate Selected, z. B. 90°) — im Spiel
      prüfen, ob die Objekte wie im Viewport gedreht stehen
      (Yaw-Vorzeichen Engine vs. Editor). Scale: Objekt
      skalieren (Warnbox im Panel), exportieren
      (Export-Warnung `PLACED_SCALE_NOT_EXPORTABLE`), in-game
      spawnt es mit Scale 1 (Engine hat kein Scale).
      AI-Node Snap (G) an echtem Level: Objekt nahe am
      Navmesh snappt auf den Node (Toast: ID/Distanz),
      weit off-navmesh ehrliche Verweigerung.
      Align/Distribute: 4+ Objekte selektieren (violette
      Ringe, Primary grün), Align X/Centre + Distribute X
      (Endpunkte bleiben), Undo; Hover über Objekt/Spawn
      zeigt Tooltip + bernsteinfarbenen Ring; F rahmt die
      ganze Auswahl, Selektion bleibt bestehen.
      Array: Objekt selektieren, Move Δ als Schritt (z. B.
      2/0/0), Array copies 3, **Array Selected** → 3 Kopien
      in Reihe, Kopien selektiert, Toast nennt AI-Rebind-
      Zahl; Schritt 0/0/0 verweigert ehrlich. Spawn-Liste
      an Promzone: Fußnote „Showing first 350 of …“ statt
      stillem Ende; Kamera ganz nah ans Objekt (kein
      Clipping) und Übersicht (kein Z-Fighting).
      Copy/Paste: Ctrl+A (Select All), Ctrl+C, Move Δ als
      Offset, Ctrl+V → Kopien selektiert, Toast nennt
      AI-Rebind-Zahl, `story_id` auf Kopien leer; Level
      wechseln und erneut Ctrl+V → Basis im anderen Level,
      Toast nennt Quell-Level.
      Hide/Solo/Cancel/Cloner: 3 Objekte selektieren,
      **Hide Selected** (Liste zeigt `[hidden]` + Zähler,
      Export enthält sie weiter), **Solo Selected** auf ein
      verstecktes Objekt, **Show All**. Kaltstart-Load eines
      großen Levels mit **Cancel load** abbrechen (Meta sagt
      Abbruch + Save-Sperre, danach Level normal laden).
      **Item Cloner** im Quest-Tab: Panel statt Prompts,
      Vorschau prüfen, klonen, in-game Name des Items prüfen
      (`st_<section>_name`), erneut klonen → Replace-Ansage.
      Ehrliche Fehler/Dialoge: **Delete Selected** mit 2+
      Objekten → In-App-Dialog (Cancel fokussiert, Esc bricht
      ab, Objekte bleiben), erneut + **Delete** → weg, Ctrl+Z
      zurück. Console-**Copy**-Button → „copied“ nur bei
      Erfolg. Backend kurz stoppen, Graph editieren →
      Autosave-Toast „Graph not saved … retry“, Badge
      „Validation: unavailable“ (kein stale OK); Backend
      wieder starten, editieren → speichert/validiert wieder.
      Ehrliche Fehlerbilder (Paket AM): Backend stoppen,
      Studio neu laden → Overview-Toast „backend error, not an
      empty installation“ (kein „Pfad setzen“), Projekt-Badge
      „Project: ? (backend error)“. Backend starten, dann
      **Spawn & Load Check** und **Export .db0** bei gestopptem
      Backend → Log nennt den Fehler („not a PASS“/„Nothing
      was packed“), kein „undefined PASS“, kein stehendes
      „Compiling…“. Settings → **Navigator** bei gestopptem
      Backend → Fehlerpanel mit Retry; Ordner mit >250
      Unterordnern → Fußnote „Showing first 250 of N“.
      Ehrlicher Stale-State (Paket AN): Backend stoppen,
      Studio neu laden → Settings-Toast „wizard not opened“
      (kein First-Run-Wizard), Console-Toast einmal
      „may be stale“, nach Start „connection restored“.
      Custom-OGF-Import + SDK07-Inspect bei gestopptem
      Backend → ehrliche Fehlermeldung statt Stille/altem
      Inhalt; Play-HUD-AI-Node „—“ ohne Node/Backend.
      Ehrliche Placed-/Pick-/Grass-Fehler (Paket AO): Backend
      stoppen, Level laden → „Placed objects … may be stale“;
      Gizmo-Drag loslassen → „Transform failed … restored“,
      Objekt zurück an alter Position; Delete → „Delete
      failed“, Objekt bleibt; Quest-3D-Pick → Banner „nothing
      was placed; click terrain to retry“; Grass-Toggle →
      Toast mit Grund, Toggle OFF; fehlende Spawn-Modelle/
      Texturen → ein Toast statt nur Konsole.
      Ehrliche Teil-Loads (Paket AP): Level ohne
      `level.geom`/`level.ai` laden → Meta-Zeile nennt es
      („no level.geom …“/„no level.ai …“, AI-Sampling
      gezählt); Backend während des Loads stoppen →
      „Level partially loaded“-Toast statt stillem Plain/0-AI.
      Quest-Node an Spawn >400 binden → Bind-Dropdown nennt
      den Cap und behält den gebundenen Spawn.
      Storage-feste Prefs (Paket AQ): Browser-Storage
      blockieren (privater Modus/Seiten-Einstellung) → Studio
      lädt komplett, ein Toast „Browser storage unavailable …
      session only“, Sprache/Inspector-Breite/PIE-Prefs gelten
      nur für die Session.
      Ehrlicher PIE-Sync (Paket AR): Play-in-Engine gegen echtes
      MO2 → „Teleport hook synchronized“ nur bei echtem Sync;
      `modlist.txt` des Profils umbenennen (nicht löschen) bzw.
      MO2-Ordner schreibschützen → Meta „NOT synchronized“ +
      Toast mit Grund, **Launch** verweigert statt stale Hook;
      danach zurückbenennen → Sync geht wieder. Objekt mit
      fehlendem Mesh platzieren → Käfig-Toast einmal pro Level;
      Pointer-Lock im Play-Mode verweigern (Esc + sofort wieder
      Play) → Toast nennt Drag-Look.
      Ehrliche Loads/Saves (Paket AL): Backend stoppen,
      Kampagne wechseln → Toast „could not be loaded …
      previous graph kept“, alter Graph bleibt und speichert
      nach Backend-Start weiter. Zone Director: Entity auf
      Level ohne `level.ai` setzen → Toast, LVID/GVID 0
      (nicht 1); **Compile & Save Campaign** bei gestopptem
      Backend → „was NOT saved“-Toast. Quest-Node-**Save**
      bei gestopptem Backend → Statuszeile nennt den Grund.
      Mod-Archiv/Bookmarks: **Export All Custom (.zip)** →
      Panel, Name/Version ändern, Vorschau-Dateiname prüfen,
      exportieren (Warnungen in der Statuszeile?), Zip in MO2
      installieren. Kamera-Bookmark: Name eintippen, **Save
      view**, wegbewegen, Eintrag wählen (Sprung zurück),
      gleicher Name → Verweigerung, **Delete view**.
      Plain/Gizmo/Clipboard: Layers-Menü → **Plain (no
      textures)** an echter Level-Textur (Gebäude/Terrain/
      Spawns flach, Marker farbig), aus → Texturen exakt
      zurück. Gizmo-Select **Local** an gedrehtem Objekt
      (Achsen drehen mit), Browser neu starten → Local und
      kopiertes Clipboard (Ctrl+C vorher) sind noch da,
      Ctrl+V pastet. History-Panel (rechter Inspector, aufklappen): Einträge
      mit Kind/Label, Klick auf älteren Eintrag springt
      dorthin (Toast nennt Schrittzahl), Redo-Zeile springt
      zurück. Kamera: RMB halten + Maus = Look, WASD/QE
      fliegen (Shift schnell), Loslassen stoppt; W ohne RMB
      bleibt Gizmo-Move; Pan per Ctrl+LMB-Drag.
- [ ] Config-Index gegen echte Configs (Treffer für bekannte
      Sections/Items), Quest-Blueprint-Validierung ohne Softlock.
- [ ] LTX-Tab an echten Basis-Configs: Datei editieren + Save
      (Override erscheint in der Liste), **Diff**-Button zeigt
      die Änderung gegen das Pre-Edit-Original, Delete + Undo;
      Export enthält die Datei als `gamedata/configs/<rel>`.
- [ ] Promzone-Basis: Export in Testordner/MO2, im Spiel laden,
      Bahnhof-Basis + Quests in-game prüfen
      (`docs/promzone-base.md`).
- [ ] Export-Gate: fehlerhafter Export wird ehrlich abgelehnt,
      kein Fake-Erfolg.
- [ ] Kaltstart nach Cache-Löschen (`.studio_cache` umbenennen,
      nicht löschen): Core-Mount + Level-Mount + Atlas-Zeit
      notieren, Fortschrittsanzeige ehrlich (Phase/Sekunden/
      ausstehende Texturen, kein Fake-Prozentwert).

## Versions-Bump v0.1.1-alpha → v0.2.0-alpha (Blocker 3)

- [ ] `frontend/index.html`: Titel/Badge/Handbook-Version.
- [ ] Backend-Strings: `backend/db0_vfs.py` (Docstring +
      Creator-Zeile), `backend/native_desktop_app.py`,
      `backend/settings_service.py`, `backend/v010_core_service.py`
      (Docstring, Generated-by, `sdk_version` `0.1.1-alpha` →
      `0.2.0-alpha`), `cli/anomaly_db_tool.py`.
- [ ] `cli/build_releases.py`: `VERSION` (Asset-Namen folgen).
- [ ] Release-Gate-Assert in `cli/release_gate_check.py` prüfen.
- [ ] `pyproject.toml`: `0.1.1a0` → `0.2.0a0`.
- [ ] `README.md`: Titel, Download-Links, Feature-/Status-Abschnitt
      (Unreleased → Release), `DISCLAIMER.md`, `INSTALL_STANDALONE.md`
      falls Versionsbezug.
- [ ] `CHANGELOG.md`: `[Unreleased]` → `[v0.2.0-alpha]` mit Datum.
- [ ] `launch_anomaly_studio.sh` / `.bat`: Versionsausgabe.
- [ ] Danach Volltext-Suche `v0.1.1` / `0.1.1a0`: Treffer nur noch
      in Historie (CHANGELOG-Altsektionen, AUDIT).

## Archive + Gate (Blocker 4)

- [ ] `fast_cform.dll` neu (Blocker 2), `libfast_cform.so` aktuell
      (Paket P/Q, keine neuen C-Symbole in Q).
- [ ] Windows: `AnomalyStudio.exe` + `tools/win_runtime/`
      (gitignored, nur lokal) bereitstellen.
- [x] Linux: `python3 cli/build_releases.py --linux-only
      --out-dir <außerhalb Repo>` (Paket T, deterministisch,
      verifiziert inkl. entpacktem Server-Smoke-Test; seit Paket U
      schlank ohne Dev-Dateien, erneut gebaut + verifiziert).
- [ ] Windows bzw. beide: `python3 cli/build_releases.py` (baut +
      verifiziert beide Archive deterministisch aus getrackten
      Dateien; braucht Windows-Launcher + Embedded-Runtime).
- [ ] `python3 cli/release_gate_check.py` (statisches Gate, auch
      in CI) und `--full-qa` nur gegen eine isolierte
      Wegwerf-Instanz (Mutationen brauchen
      `ANOMALY_STUDIO_QA_MUTATING=1` + Nicht-Default-Base-URL).
- [ ] Archive entpacken, Smoke-Test: Start, Level laden, Export.
- [ ] Keine Spieldaten/Testdaten im Archiv (Gate prüft
      Asset-Endungen/Symlinks; Builder packt nur Allowlist).

## CI + Veröffentlichung (Blocker 5)

- [ ] Branch pushen / PR öffnen, CI-Matrix
      (Linux/Windows × Python 3.10–3.12) grün.
- [ ] Tag `v0.2.0-alpha` erst nach Nils' Abnahme, Release-Notes
      aus CHANGELOG, Archive anhängen, Download-Links prüfen.
- [ ] Backup des Release-Stands (Git-Bundle + Archive) ablegen.

## Abschluss-Backup aktualisieren (Paket S, vorbereitet)

Das Nacht-Backup `~/workspace/backups/anomaly-studio-20261220-012654/`
ist der Stand von 01:26 Uhr (vor Paketen B–S). Nach dem letzten
Commit der Nacht ein neues Backup daneben legen (altes nicht
überschreiben, nichts löschen):

- [ ] Neues Verzeichnis `~/workspace/backups/anomaly-studio-<Zeitstempel>/`.
- [ ] Git-Bundle aller lokalen Branches:
      `git bundle create <backup>/anomaly-studio-all-branches.bundle --all`
      (kein Push/Tag; `experimental`/`dev`/Cursor werden nur
      mitgebündelt, nicht übernommen).
- [ ] Dokumente kopieren: `docs/AUDIT.md`,
      `docs/RELEASE_CHECKLIST.md`, `docs/promzone-base.md`,
      QA-Bericht und Nachtplan aus `~/workspace/your_files/`.
- [ ] Branch-/HEAD-Stand notieren (`git branch -vv`, HEAD-Hash
      muss der Nacht-Endstand sein) in `branches-head.txt`.
- [ ] `SHA256SUMS` über alle Backup-Dateien erzeugen.
- [ ] Verifizieren: `git bundle verify` gegen das Repo und
      Restore-Probe (`git clone <bundle> <wegwerf-ziel>`,
      HEAD + Testlauf-Smoke), Original unverändert.
- [ ] Keine Spieldaten/Testdaten im Backup (nur Bundle + Doku);
      Größen und Prüfsummen im Abschlussbericht nennen.
