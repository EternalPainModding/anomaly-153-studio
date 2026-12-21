# Playtest-Anleitung für Nils (Nobara + echte Anomaly-Installation)

Stand: Paket T, 20.12.2026. Branch `refactor/phase1-6-hardening`,
kein Release, kein Tag. Die Versionsanzeige im Studio sagt noch
`v0.1.1-alpha` — das ist **kein Fehler**, der Versions-Bump kommt erst
zum Release.

**Warum dieser Playtest:** Alles bisher lief nur gegen Addon-Testdaten
(New Levels 0.53) ohne Basis-Configs und ohne echte Engine. Ob das
Studio an deiner echten Installation (Basis + deine MO2-Mods) und die
Promzone-Basis im Spiel wirklich funktionieren, kann nur dieser Test
zeigen. Ehrlich melden schlägt „läuft schon irgendwie“: Wenn ein
Schritt anders aussieht als hier beschrieben, ist genau das der Fund.

Zeitbedarf: ca. 45–90 Minuten für alles, Teil 1–5 ca. 20 Minuten.

---

## 0. Sicherheit zuerst (5 Minuten, nicht überspringen)

1. **MO2-Profil kopieren:** In Mod Organizer 2 dein Profil duplizieren
   (z. B. `Playtest`) und nur in dieser Kopie arbeiten. Dein echtes
   Profil bleibt unangetastet.
2. **Test-Savegame:** Für den In-Game-Teil (Teil 7) ein eigenes
   Savegame bzw. einen neuen Spielstand verwenden, nie deinen
   Hauptspielstand. Die Basis spawnt NPCs per Lua in den Spielstand;
   ob das sauber wieder rausgeht, ist ungetestet.
3. **Nichts löschen:** Wenn du Caches zurücksetzen willst (Teil 6),
   Ordner **umbenennen** statt löschen, dann kannst du zurück.
4. Das Studio liest deine `.db0`-Archive nur lesend. Exporte landen in
   den eingestellten Output-Ordnern bzw. im MO2-`mods/`-Ordner, nicht
   in deiner Installation — solange du in Teil 3 die Pfade richtig
   setzt.

## 1. Voraussetzungen prüfen (Nobara)

Im Terminal:

```bash
python3 --version            # muss >= 3.10 sein
python3 -c "import PIL; print(PIL.__version__)"
```

- **Pillow ist für Texturen nötig.** Fehlt es, startet das Studio
  trotzdem, aber Level bleiben grau bzw. Texturen fehlen (das ist dann
  kein Grafik-Bug, sondern fehlendes Pillow — bitte trotzdem notieren,
  ob die Fehlermeldung verständlich war). Nachinstallieren z. B. über
  den Paketmanager oder in einer venv:

  ```bash
  python3 -m venv ~/.venvs/anomaly-studio
  ~/.venvs/anomaly-studio/bin/pip install "Pillow>=10"
  ```

  Dann das Studio mit `~/.venvs/anomaly-studio/bin/python` statt
  `python3` starten (siehe Teil 2).
- Browser: ein aktueller Chromium/Firefox reicht. Notiere für den
  Bericht, welchen du benutzt hast.
- **Freier Plattenplatz:** Das Studio materialisiert Level-/Textur-
  Daten aus den `.db0` in einen Cache (`.studio_cache`). Plane dafür
  mehrere GB auf dem Laufwerk des Studio-Ordners ein; ist die Platte
  voll, schlägt das Level-Laden mit HTTP 404/500 fehl (Log prüfen,
  Teil 8).
- Hardware-Referenz für FPS: Ryzen 5 5600G (APU), 32 GB RAM.

## 2. Studio starten

**Variante A — aus dem Linux-Archiv** (falls du das Archiv hast):

```bash
tar -xzf Anomaly_Studio_v0.1.1-alpha_Linux_x86_64.tar.gz
cd AnomalyStudio
./AnomalyStudio --web
```

`--web` startet den lokalen Server und öffnet den Browser. Ohne
`--web` versucht der Launcher das native GTK-Fenster — für den
Playtest ist `--web` besser, weil du Browser-Konsole und Log hast.

**Variante B — aus dem Repo:**

```bash
cd anomaly-153-studio
python3 backend/server.py --port 8780
```

(`./launch_anomaly_studio.sh` geht auch, beendet aber vorher jeden
Prozess auf Port 8780 und schreibt das Log nach
`.studio_cache/server.log`.)

Dann im Browser: <http://127.0.0.1:8780> — der Server bindet nur
`127.0.0.1`, nichts geht ins Netz.

**Erwartet:** UI lädt ohne Fehler-Toast und startet im Tab
„1. Story, Dialog & Quest Builder“. Für die Level-Liste auf Tab
„2. 3D World & Eden Placement“ wechseln: links steht eine Level-Liste
(oder eine ehrliche „keine Level / Pfad in Settings setzen“-Meldung,
wenn noch kein Pfad gesetzt ist). **Melden, wenn:** weiße Seite,
Dauer-Spinner, Toast mit Fehler, falsche/fake Zahlen in der
Level-Liste.

Stoppen: `Strg+C` im Terminal.

## 3. Pfade setzen (echte Installation)

1. Oben auf **Paths & Settings** klicken.
2. **1. Anomaly-Installation:** Wurzelordner deiner Anomaly 1.5.3
   (der Ordner, der `db/` und `bin/` enthält). Erwartet:
   `Valid (N packed .db0 archives detected)` mit deiner echten Zahl.
3. **2. MO2-Pfad (optional, aber für den Test erwünscht):** dein
   MO2-Ordner bzw. die Instanz mit `mods/`. Erwartet:
   `Valid MO2 directory (N mods found in …)`.
4. **3./4. Addons-Input / Mods-Output:** Ordner außerhalb deiner
   Installation, z. B. `~/anomaly-studio-playtest/input` und
   `.../output`. Werden auf Wunsch angelegt.
5. **Save & Validate All Paths** klicken.

**Melden, wenn:** Pfad wird abgelehnt, obwohl er stimmt; die
`.db0`-Zahl ist offensichtlich falsch; MO2-Mods werden nicht gefunden;
irgendein Ordner wird ohne Rückfrage angelegt oder verändert.

## 4. Level laden: Basis + Promzone, Texturen prüfen

Tab „2. 3D World & Eden Placement“ öffnen.

1. Links in der Level-Liste ein **Basis-Level** wählen (z. B.
   `l01_escape`). Ladezeit mit Stoppuhr notieren (Klick → texturiertes
   Bild + Meta-Zeile ohne „loading textures … pending“).
2. **Texturen:** Boden, Gebäude, Bäume texturiert? Löcher/Risse im
   Mesh? Graue Flächen (fehlende Texturen)? Farbverschiebungen?
   Screenshot machen (Übersicht + nah an einem Gebäude).
3. Dasselbe mit **`promzona`** (Suche oben links in der Level-Liste,
   falls New Levels bei dir aktiv ist). Erwartete Größenordnung aus
   den Testdaten: ca. 3.736k Tris, 975 Spawns, 4 Transitions — deine
   Zahlen dürfen abweichen (andere Mods), aber nicht absurd sein.
   Zum Bahnhof fliegen (Pfeiltasten Kamera, Maus Orbit/Zoom):
   Bahnhofsgelände um die Gleise/Bürogebäude ansehen, Screenshot.
4. **Objekt platzieren:** Preset „Item: Medkit“ wählen, `R` (Add),
   auf den Boden klicken. Erwartet: Objekt erscheint sofort in der
   Liste „Placed Objects“ und im Inspector, Höhe plausibel auf dem
   Boden (nicht schwebend/versunken). Dann `G` (Ground Snap),
   danach Checkbox **AI-Node Snap (G)** an + `G`: Objekt muss
   auf den nächsten Navmesh-Node springen (Toast nennt Node-ID
   + Distanz, max. 10 m; weit off-navmesh ehrliche
   Verweigerung statt Teleport),
   verschieben, `Strg+Z` / `Strg+Y` (Undo/Redo), Objekt wieder
   löschen. **Align/Distribute/Hover (Paket AC):** 4 Objekte
   platzieren, alle in der Liste selektieren (Primary grün,
   Rest violett), **Align Selected** (Achse X, Centre) →
   alle gleiche X-Koordinate (Objekt-Ursprung), `Strg+Z`,
   **Distribute Selected** (X) → gleichmäßige Abstände,
   Endpunkte bleiben. Maus über ein Objekt/einen Spawn:
   Tooltip + bernsteinfarbener Ring; `F` rahmt die ganze
   Auswahl, ohne die Selektion zu verlieren.
   **Array (Paket AD):** ein Objekt selektieren, Move Δ als
   Schritt (z. B. 2/0/0), „Array copies“ 3, **Array
   Selected** → drei Kopien in Reihe, Kopien selektiert,
   Toast nennt die AI-Rebind-Zahl; Schritt 0/0/0 wird
   ehrlich verweigert. Spawn-Liste links an Promzone muss
   unten „Showing first 350 of … spawns“ sagen statt still
   zu enden; Kamera ganz nah ans Objekt zoomen (kein
   Clipping) und wieder Übersicht (kein Flackern).
   **Copy/Paste (Paket AE):** Objekte selektieren (oder
   `Strg+A` = Select All, respektiert Suche/Gruppenfilter),
   `Strg+C`, Move Δ als Offset (z. B. 3/0/4), `Strg+V` →
   Kopien selektiert, Toast nennt AI-Rebind-Zahl;
   `story_id` ist auf Kopien leer. Dann Level wechseln und
   erneut `Strg+V`: die Basis landet im anderen Level, Toast
   nennt das Quell-Level, AI-IDs werden an der Paste-Position
   neu gebunden (ohne gemountetes `level.ai` warnt der Toast
   ehrlich statt Fake-IDs).
   **History + Fly (Paket AF):** rechts im Inspector
   „History“ aufklappen → Einträge mit Kind/Label; Klick auf
   einen älteren Eintrag springt dorthin (Toast: Schrittzahl),
   Klick auf eine Redo-Zeile springt zurück. Kamera: rechte
   Maustaste halten + Maus bewegen = umsehen, `WASD` fliegen,
   `Q/E` sinken/steigen, `Shift` schnell; Loslassen stoppt.
   `W` ohne RMB bleibt Gizmo-Move, Pan geht per
   `Strg`+Links-Drag. **Melden, wenn:** Look zu schnell/langsam
   oder Pan-Wechsel stört.
   **Plain/Gizmo/Clipboard (Paket AG):** Layers-Menü →
   **Plain (no textures)** an: Gebäude/Terrain/Spawns flach
   ohne Texturen (Marker bleiben farbig), aus → Texturen
   exakt zurück, nichts bleibt grau. Toolbar **Gizmo: Local**
   an einem gedrehten Objekt: Achsen drehen mit dem Objekt
   (Scale bleibt immer lokal). Objekte kopieren (`Strg+C`),
   Browser komplett neu starten, Studio öffnen, `Strg+V`:
   Clipboard und Gizmo-Local sind noch da. **Melden, wenn:**
   Plain etwas Graues zurücklässt oder das Clipboard nach
   Neustart leer ist.
   **Hide/Solo/Cancel/Cloner (Paket AH):** 3 Objekte
   selektieren, **Hide Selected** → Liste zeigt
   `[hidden]` + Zähler-Zeile, Objekte sind in 3D weg,
   Export enthält sie weiter. **Solo Selected** auf ein
   verstecktes Objekt → nur das ist sichtbar, **Show
   All** → alles zurück, Undo stellt die Sichtbarkeit
   wieder her. Großes Level kalt laden und mit **Cancel
   load** abbrechen → Meta sagt Abbruch + Save-Sperre,
   danach Level normal laden. **Item Cloner** im
   Quest-Tab → Panel (keine Prompt-Dialoge), Vorschau
   der Section/String-ID prüfen, klonen, in-game den
   Item-Namen prüfen, erneut klonen → Replace-Ansage.
   **Melden, wenn:** versteckte Objekte im Export fehlen,
   Cancel einen halb geladenen Zustand hinterlässt oder
   das geklonte Item in-game keinen/falschen Namen zeigt.
   **Mod-Archiv/Bookmarks (Paket AI):** Quest-Tab →
   **Export All Custom (.zip)** → Panel (kein Prompt),
   Name z. B. „Mein Mod!“ + Version ändern → Vorschau muss
   den exakten Zip-Dateinamen zeigen (Sanitizing angesagt),
   exportieren → Download + Statuszeile mit Größe/Dateizahl
   (Warnungen werden gezeigt, nicht verschwiegen), Zip in
   MO2 installieren und prüfen. Map-Tab: Bookmark-Namen
   neben **Kamera-Pos** eintippen, **Save view**, Kamera
   wegbewegen, Eintrag wählen → Sprung zurück; gleicher
   Name nochmal → Verweigerung; **Delete view** löscht.
   **Ehrliche Fehler (Paket AK):** 2+ Objekte selektieren →
   **Delete Selected** → In-App-Dialog (kein Browser-Dialog,
   Cancel fokussiert), Esc → Objekte bleiben; erneut +
   **Delete** → weg, Ctrl+Z → zurück. Console-**Copy** →
   Erfolgs-Toast nur bei Erfolg. Optional: Backend stoppen,
   Graph editieren → „Graph not saved … retry“-Toast +
   Badge „Validation: unavailable“; Backend starten,
   editieren → speichert und validiert wieder.
   **Ehrliche Loads/Saves (Paket AL):** Backend stoppen,
   Kampagne im Select wechseln → Toast „could not be
   loaded … previous graph kept“, alter Graph bleibt
   sichtbar; Backend starten, editieren → speichert weiter.
   Zone Director auf einem Level ohne `level.ai`: Entity
   setzen → Toast nennt fehlende AI-IDs, LVID/GVID 0
   (nicht 1). **Compile & Save Campaign** und Quest-Node-
   **Save** bei gestopptem Backend → Fehlermeldung mit
   Grund statt Stille.
   **Ehrliche Fehlerbilder (Paket AM):** Backend stoppen,
   Studio neu laden → Overview-Toast „backend error, not an
   empty installation“ (nicht „Pfad setzen“), Projekt-Badge
   „Project: ? (backend error)“. **Spawn & Load Check** und
   **Export .db0** bei gestopptem Backend → Log nennt den
   Fehler („not a PASS“/„Nothing was packed“), kein
   „undefined PASS“, kein stehendes „Compiling…“. Settings →
   **Navigator** bei gestopptem Backend → Fehlerpanel mit
   Retry; Ordner mit >250 Unterordnern → Fußnote „Showing
   first 250 of N“.
   **Ehrlicher Stale-State (Paket AN):** Backend stoppen,
   Studio neu laden → Settings-Toast „setup state unknown,
   wizard not opened“ (kein First-Run-Wizard), Console-Toast
   „Console logs unavailable … may be stale“ (einmal, nicht
   alle 2,5 s), nach Backend-Start „connection restored“.
   Custom-OGF-Import bei gestopptem Backend → Toast
   „nothing was imported“, Button danach wieder aktiv.
   SDK07-Datei anklicken bei gestopptem Backend → „inspect
   unavailable … click it again to retry“ statt altem Inhalt.
   Play-Modus: HUD-AI-Node wird „—“, wenn kein Node/Backend
   da ist (keine alte ID).
   **Ehrliche Placed-/Pick-/Grass-Fehler (Paket AO):** Backend
   stoppen, Level laden → Toast „Placed objects … may be stale“.
   Objekt per Gizmo ziehen + loslassen → Toast „Transform
   failed … restored to its previous position“, Objekt springt
   zurück. **Delete** bei gestopptem Backend → „Delete failed“,
   Objekt bleibt. Quest-3D-Pick bei gestopptem Backend → Banner
   „Pick failed … nothing was placed; click terrain to retry“.
   3D-Grass-Toggle ohne `level.details`/Backend → Toast mit
   Grund, Toggle wieder OFF. Fehlende Spawn-3D-Modelle/Texturen
   → ein Toast pro Level/Session statt nur Browser-Konsole.
   **Ehrliche Teil-Loads (Paket AP):** Level ohne
   `level.geom`/`level.ai` laden → Meta-Zeile nennt es
   („no level.geom (plain CFORM buildings)“ / „no level.ai
   (AI overlay empty)“, gesampelte AI-Punkte gezählt), kein
   Fehler-Toast. Backend während eines Level-Loads stoppen →
   Toast „Level partially loaded: … Reload the level to
   retry“ statt stillem Plain/0-AI. Quest-Node an einen Spawn
   jenseits der ersten 400 binden → Bind-Dropdown nennt den
   Cap („Showing first 400 of N …“) und der gebundene Spawn
   bleibt im Dropdown wählbar.
   **Melden, wenn:** ein Dialog wie ein Browser-`confirm`
   aussieht, „copied“/„Validation: OK“ behauptet wird,
   obwohl Backend/Clipboard nicht erreichbar waren, oder
   Autosave nach einem Ausfall nie wieder speichert.
   **Melden, wenn:** Vorschau-Dateiname ≠ echte Datei,
   Warnungen fehlen oder ein Bookmark nach Browser-Neustart
   weg ist, obwohl der Toast „stored in this browser“ sagte. **Melden, wenn:** Höhe falsch, Liste/Inspector hinkt
   hinterher, Undo nimmt mehr/weniger als einen Schritt zurück.

## 5. FPS messen (Editor)

Seit Paket T zeigt der Map-Tab unten rechts eine gemessene
**FPS-Anzeige** (`FPS: N (X ms)`, zweimal pro Sekunde aktualisiert,
echte Frame-Zählung, kein Zielwert). Achtung: Sie ist durch die
Bildwiederholrate deines Monitors gedeckelt (Vsync) — 60 FPS bei
60-Hz-Monitor heißt „mindestens 60“, nicht „genau 60“.

Notieren (jeweils ca. 10 s Kamera bewegen, dann Wert ablesen):

| Szene | Level | FPS | ms | Notiz (Auflösung, Browser) |
|---|---|---|---|---|
| Übersicht von oben | `l01_escape` | | | |
| Nah am Boden | `l01_escape` | | | |
| Übersicht von oben | `promzona` | | | |
| Am Bahnhof | `promzona` | | | |

**Melden, wenn:** FPS-Anzeige fehlt/steht still, Kamera ruckelt trotz
hoher FPS, oder FPS bricht beim Drehen stark ein.

## 6. Kaltstart (optional, 5 Minuten)

1. Studio stoppen, `.studio_cache` im Studio-Ordner in
   `.studio_cache.bak` **umbenennen**.
2. Studio starten, `promzona` laden, Zeit bis zum texturierten Bild
   notieren. Die Fortschrittsanzeige muss ehrlich Phase + Sekunden +
   ausstehende Texturen zeigen, kein Fake-Prozentwert.
3. Danach kannst du den alten Cache-Ordner zurück-umbenennen.

## 7. Promzone-Basis im Spiel (der eigentliche Abnahmetest)

Die Basis (freie Stalker im Bahnhof Yuzhniy, Händler, Mechaniker,
Quests) ist in `docs/promzone-base.md` beschrieben. Sie ist
**noch nie in der Engine gelaufen** — DLTX-Registrierung, Task-Scan,
Simulation und Dialoge sind Muster-übernommen, aber unbewiesen.
Genau das prüft dieser Teil. Voraussetzung: New Levels ist in deinem
MO2-Profil aktiv (die Basis ergänzt dessen Smart Terrain `prom_9`).

1. **MO2-Zip bauen** (im Studio-Repo, Ausgabe außerhalb des Repos):

   ```bash
   python3 tools/build_promzone_base.py \
       --output ~/anomaly-studio-playtest/promzone-export \
       --zip ~/anomaly-studio-playtest/prom_station_base_mo2.zip
   ```

   Erwartet: Gate bestanden, Zip mit `meta.ini` + `gamedata/…`
   (17 Dateien). Bei Gate-Fehler: Ausgabe kopieren und melden, nicht
   von Hand „reparieren“.
2. **In MO2 importieren:** Im kopierten `Playtest`-Profil die Zip als
   Mod installieren (MO2: „Install a new mod from an archive“), oder
   manuell nach `<MO2>/mods/prom_station_base/` entpacken, sodass
   `meta.ini` und `gamedata/` direkt in diesem Ordner liegen.
   Mod aktivieren und in der Ladereihenfolge **nach** New Levels
   einsortieren.
3. **Spiel starten** (Test-Savegame, Teil 0), zur Promzone / zum
   Bahnhof Yuzhniy reisen.
4. **Prüfen und notieren:**
   - [ ] Spiel startet ohne Crash, keine roten Fehler beim Laden?
   - [ ] Am Bahnhof stehen neue NPCs: Händler **Vokzal** (Büro Ost),
         Mechaniker **Shpal** (Süd-Werkstatt), 3 freie Stalker an den
         Lagerfeuern, 2 Wachen, 1 Patrouille?
   - [ ] Neues Lagerfeuer Osthof, Kiste am Büro, 3 Schlafplätze,
         Werkbank Süd vorhanden und benutzbar?
   - [ ] Händler-Dialog: Intro („A place at Yuzhniy“) und Handel
         funktionieren? Mainquest wird angenommen, PDA-Marker zeigt
         zum Mechaniker, danach zurück zum Händler?
   - [ ] Wiederholbare Quests beim Händler (Artefakt-Fetch,
         Mutantenjagd) und Mechaniker (Mutantenteile, Kopfgeld)
         werden angeboten, lassen sich abschließen, Belohnung kommt?
   - [ ] Quest abbrechen/fehlschlagen → erneut annehmbar (kein
         Softlock)?
   - [ ] Nach Speichern + Laden: NPCs noch da, nicht doppelt?
   - [ ] FPS im Spiel am Bahnhof (dein übliches Overlay, falls
         vorhanden; sonst gefühlte Flüssigkeit + Auflösung notieren).
5. **Danach:** Mod im Playtest-Profil deaktivieren. Dein echtes Profil
   und dein Hauptspielstand wurden nie angefasst.

**Melden, wenn:** Crash (mit Log, siehe Teil 8), NPCs fehlen/doppelt,
Dialoge fehlen, Quest hängt, Marker zeigt ins Leere, Händler hat kein
Inventar, Mechaniker repariert nicht (das ist ein bekannter offener
Punkt, siehe `docs/promzone-base.md` §5 — trotzdem bestätigen).

## 8. Fehler melden (Vorlage)

Pro Fund kurz kopieren und ausfüllen — lieber drei ehrliche Zeilen als
ein Roman:

```text
Was: <ein Satz>
Wo: <Teil/Schritt oben, Level, Tab>
Erwartet: <…>
Passiert: <…>
Reproduzierbar: ja/nein, Schritte: <1. 2. 3.>
Screenshot: <Dateiname>
Log-Auszug: <siehe unten>
```

Logs, die helfen:

- **Studio-Server:** Terminal-Ausgabe bzw. `.studio_cache/server.log`
  (bei Start über `launch_anomaly_studio.sh`), letzte ~50 Zeilen um
  den Fehler.
- **Browser-Konsole:** `F12` → Console, rote Einträge kopieren.
- **Spiel-Crash:** Anomaly-Log aus deinem MO2-Profil
  (`logs/` bzw. `appdata/logs/xray_*.log` — je nach Setup), letzte
  Zeilen vor dem Crash.

Bitte **keine** Spieldateien, keine `.db0`, keine Savegames und keine
persönlichen Pfade/Usernamen in Logs mitschicken — Pfade ggf. durch
`~/…` ersetzen.

## 9. Ergebnis-Tabelle (ausfüllen und zurückgeben)

| Teil | OK? | Zahlen/Notiz |
|---|---|---|
| 2 Start | | Browser: |
| 3 Pfade | | `.db0`-Zahl: , MO2-Mods: |
| 4 Basis-Level | | Ladezeit: , Tris/Spawns: |
| 4 Promzone | | Ladezeit: , Tris/Spawns: |
| 4 Platzieren/Snap/Undo | | |
| 5 FPS Editor | | Tabelle oben |
| 6 Kaltstart | | Zeit: |
| 7 Basis im Spiel | | NPCs/Quests/Crash: |
| 7 FPS im Spiel | | |

Offene Punkte, die dieser Playtest **nicht** klären muss (bekannt,
siehe `docs/RELEASE_CHECKLIST.md` im Source-Repo, nicht im Archiv): Windows-DLL-Neubau, Versions-Bump,
CI auf GitHub, Mechaniker-Reparatur-Dialog, Balancing der Quests.
