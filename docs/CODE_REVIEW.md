# Anomaly Studio — Unabhängiger Code Review (`experimental`)

**Datum:** 2026-12-21  
**Geprüfter Stand:** `/home/nils/Downloads/anomaly-studio-experimental/anomaly-153-studio-experimental`  
**Bezug:** Ergänzung zu `docs/AUDIT.md` und `docs/BUG_REPORT_EXPERIMENTAL.md` (bereits bekannte, offene Punkte werden referenziert und nicht erneut ausformuliert).

## Umfang und Methodik

- Vollständig bzw. weitgehend gelesen: `backend/server.py`, `path_security.py`, `atomic_io.py`, `export_bundle.py`, `v010_core_service.py` (Export, Placement, Manifest, Debug-Konsole), `db0_vfs.py`, `play_in_engine.py`, `settings_service.py`, `project_service.py`, `texture_pipeline.py`, `ogf_geometry.py`, `fast_cform.c`, `cform_service.py`, `native_desktop_app.py`, `xray_typechecker_service.py` (Einstieg/OGF-Check), `quest_logic_service.py` (Export-ZIP), `quest_item_cloner_service.py` (Clone/Bundle), `level_details_grass_service.py`, `studio_context.py`, `studio_root.py`, `project_scope.py`, `parser_caps.py`, `cache_registry.py`.
- CLI/Tools: `cli/build_releases.py`, `cli/release_gate_check.py`, `cli/anomaly_db_tool.py`, Launcher in `tools/`, `tools/build_fast_cform.py`.
- Frontend: `frontend/studio_utils.js`, relevante Teile von `studio_v010_alpha.js`, `studio_play_mode.js`, `studio_pro_tabs.js`, `index.html` (LTX-Overrides, Export, OGF-Upload, Settings); XSS-Heuristik über alle JS-Dateien und `index.html`.
- Tests/CI: Teststruktur, CI-Workflow, `pyproject.toml`, lokaler Testlauf.
- Weitere Service-Module (`spawn_parser`, `config_index_service`, `dialog_dxml_linker_service`, `promzone_*`, `graph_persistence`, `level_geometry`, `ai_graph` u. a.) wurden per Grep auf öffentliche Einstiegspunkte, Pfad-/Schreibmuster und offensichtliche Fehler geprüft, nicht Zeile für Zeile gelesen.

### Testbasis

```text
Python 3.14.10, Node v24.22.2
python3 -m unittest discover -s tests
Ran 933 tests in 11.523s — OK (skipped=1)
```

Lokal meldete der Lauf eine `ResourceWarning: unclosed <socket.socket ...>` (nicht blockierend; CI testet Python 3.10–3.12). CI führt zusätzlich `compileall`, `release_gate_check.py`, Node-Syntaxchecks inkl. Inline-Skript aus `index.html` und Ruff mit dem engen Regelwerk (`E9`, `F63`, `F7`, `F82`) aus.

### Kurzfazit

Der Kern ist für ein Experimental-Projekt erstaunlich stark gehärtet: zentrale Pfadprüfung (`path_security.py`), atomare Schreibvorgänge (`atomic_io.py`), Validierung vor dem Öffnen von ZIP-Archiven, Größen-/Mengen-Caps, sorgfältiges Escaping im Frontend und 933 laufende Tests. Die schwerwiegendsten Probleme liegen an Stellen, die diese Muster umgehen: eine eigene Pfadfunktion mit Traversal-Lücke im LTX-Override-Code, ein Play-in-Engine-Pfad, der die konfigurierte Spielinstallation ignoriert, und ein Export, der sein `gamedata`-Arbeitsverzeichnis nie bereinigt.

| ID | Schwere | Bereich | Kurzfassung |
|----|---------|---------|-------------|
| C-1 | **Kritisch** | Sicherheit / LTX-Overrides | `_ltx_file_path` erlaubt `..`-Traversal: Lesen, Diff, Verschieben von `*.ltx` außerhalb der Basis |
| H-1 | **Hoch** | Play in Engine | Nutzt Studio-`ROOT` statt `anomaly_path`/`mo2_path`; ungeprüfter MO2-Pfad, nicht-atomare `modlist.txt` |
| H-2 | **Hoch** | Export | `projects/<p>/gamedata` wird nie bereinigt; blockierte Exporte hinterlassen bereits geschriebene Dateien/Manifest-Änderungen |
| M-1 | Mittel | Export | Absturz (HTTP 500) bei nicht-dikt-basierten `quest_edits` im String-Tabellen-Schritt |
| M-2 | Mittel | Settings | Leerer Pfad wird zu `Path("")` = aktuelles Arbeitsverzeichnis; falsche „valid“-Anzeige |
| M-3 | Mittel | Settings | `validate_paths` legt Verzeichnisse an und wird von GET-Routen aufgerufen (B07-Verstoß) |
| M-4 | Mittel | DB0-VFS | CRC32 wird beim Lesen nicht geprüft; Archiv-Glob `*.db*` ist zu breit |
| M-5 | Mittel | Typechecker / Bündelung | Payload-gesteuertes `gamedata_dir` darf unter Home/`/tmp`/Studio-Root liegen; unbegrenzter `rglob`; Schreib-Nebenwirkungen |
| M-6 | Mittel | Quest-Item-Cloner | Ungeprüfte Typkonvertierungen → 500; projektübergreifendes Überschreiben und Bündeln fremder Items |
| M-7 | Mittel | Native Desktop | IPC-Bridge wandelt jeden POST in GET + Base64-Query; Längenlimits, deprecated `unescape`, Optionsverlust |
| M-8 | Mittel | Native Launcher | `waitpid`-Endlosschleife, nicht abgeräumter `xdg-open`-Prozess, Windows-Server bleibt verwaist |
| M-9 | Mittel | Release/QA | Gate und Builder driften auseinander; `git`-Abhängigkeit; `assert`-QA; hartkodierte Pfade |
| N-1…N-8 | Niedrig | diverse | Siehe Abschnitt „Niedrig / Aufräumarbeiten“ |

---

## Kritisch

### C-1 — Path Traversal in `export_bundle._ltx_file_path`

**Dateien/Zeilen:** `backend/export_bundle.py:705–721` (Funktion), `:386–392` (`_validate_ltx_rel`), Aufrufer `:430–453`, `:444–453`, `:511–538`, `:644–701`; HTTP-Einstiege `backend/server.py:1115–1145` (`GET /api/ltx_overrides/diff`), `:1713–1813` (Delete/Restore).

**Ursache:** `_ltx_file_path` soll verhindern, dass ein `rel`-Pfad die Basis verlässt, und dabei einen finalen Symlink nicht auflösen. Der Code prüft aber:

```python
candidate = resolved_base / rel
...
if resolved_base not in candidate.parents:
    raise PathTraversalError(...)
```

`candidate` wird weder normalisiert noch aufgelöst. Enthält `rel` `..`-Segmente, ist `resolved_base` lexikalisch weiterhin in `candidate.parents` enthalten (die `Path`-Elternkette enthält die Präfixkomponenten), obwohl der tatsächliche Dateisystempfad die Basis verlässt. Die Symlink-Schleife läuft ebenfalls nur über die lexikalischen Teile und verhindert das nicht. `_validate_ltx_rel` prüft ausschließlich die Endung `.ltx`; `..`-Segmente werden nicht abgelehnt.

**Verifiziert (Reproduktion):**

```python
# root/projects/p/ltx_overrides/configs ist die Basis
export_bundle.load_ltx_override(root, "p", "../../../../secret.ltx")
# -> b'SECRET'

export_bundle.restore_ltx_override(root, "p", "../../../../outside.ltx",
                                   "20260101-000000-deadbeef")
# -> verschiebt root/projects/outside.ltx nach root/outside.ltx
#    (und legt ggf. Zielverzeichnisse an)
```

**Auswirkung:**

- `ltx_override_diff` (`GET /api/ltx_overrides/diff?path=../../...`) liefert für passende Paare von Original-/Override-Dateien außerhalb der Projektbasis einen echten Unified Diff; `load_ltx_override`/`load_ltx_original` lesen beliebige `*.ltx`-Dateien.
- `delete_ltx_override` nutzt `_ltx_file_path` für die Quelle und `safe_join` für das Ziel; der Traversal wird dort zwar beim Ziel abgefangen, wirkt aber als Existenz-Orakel.
- `restore_ltx_override` nutzt `_ltx_file_path` für **Quelle und Ziel**. Da das Trash-Verzeichnis eine Ebene tiefer liegt als das Override-Verzeichnis (`.../ltx_overrides_trash/<token>/configs` vs. `.../ltx_overrides/configs`), lässt sich mit demselben `rel` eine Datei zwischen vorhersagbaren übergeordneten Verzeichnissen verschieben. Der Token muss nur das Format `^\d{8}-\d{6}-[0-9a-f]{8}$` erfüllen; das Trash-Verzeichnis muss nicht existieren. Zusätzlich werden Zielverzeichnisse per `mkdir(parents=True)` angelegt.
- Beschränkung: betroffen sind nur Dateien mit Endung `.ltx`; die POST-Routen benötigen das Session-Token. Innerhalb des lokalen Token-Modells (Website-Schutz, aber kein Schutz gegen lokale Prozesse) bleibt das eine klare Durchbrechung der zentralen Pfadgarantie.

**Empfohlener Fix:**

1. In `_validate_ltx_rel` (oder besser zentral vor jedem Join) `..`-Segmente und absolute Pfade ablehnen; die Funktion normalisiert bereits Backslashes und führende Slashes.
2. Zusätzlich in `_ltx_file_path` die Komponenten einzeln aufbauen und jede Komponente auf Symlink prüfen, ohne `..` zu erlauben; erst am Ende mit `resolve()` verifizieren, dass der Pfad innerhalb der Basis liegt.
3. Alternativ den Symlink-Schutz in `safe_join` integrieren (`os.open`/`O_NOFOLLOW` oder `lstat`-Komponentenprüfung) und diese Sonderfunktion entfernen.
4. Regressionstests für `../`, `..\\`, `/abs.ltx`, Symlink-Komponenten sowie Delete/Restore/Diff mit Traversal ergänzen (bisher fehlen solche Tests in `tests/test_paket_w_ltx_diff.py` / `test_paket_v_ltx_overrides_ui.py`).

---

## Hoch

### H-1 — Play in Engine ignoriert die konfigurierte Anomaly-/MO2-Installation und schreibt ins Studio-Quellverzeichnis

**Datei/Zeilen:** `backend/play_in_engine.py:18`, `:56–75`, `:117–147`, `:158–202`, `:204–213`, `:240–284`; Route `backend/server.py:1857–1859`.

**Befund:**

- `play_in_engine.py` importiert `ROOT` aus `studio_context` (Studio-Wurzel) statt `settings_service.load_settings()` zu verwenden. Es lädt die Settings an keiner Stelle.
- Die Teleport-Dateien werden nach `UNPACKED_DIR/configs/scripts/studio_play_here.ltx`, `ROOT/gamedata/configs/scripts/studio_play_here.ltx` und `ROOT/gamedata/scripts/studio_play_here.script` geschrieben (`:117–147`). Das ist nicht die Anomaly-Spielinstallation, sondern der Studio-Quellbaum bzw. der VFS-Mount-Cache. Die eigentliche Spielinstallation (`anomaly_path`) wird weder gelesen noch beschrieben.
- Die Binärsuche (`:204–213`) und das Arbeitsverzeichnis (`:253`) verwenden `ROOT`, das heißt `ROOT/bin/AnomalyDX11AVX.exe` usw. Bei einer normalen Installation liegt das Spiel unter `anomaly_path`; der Start schlägt fehl oder startet die falsche Installation. Das Frontend meldet dennoch „Teleport hook synchronized for Direct Launch (Vanilla gamedata/)" (`frontend/studio_play_mode.js:1537–1550`), obwohl die Dateien nur im Studio-Baum gelandet sind.
- MO2: Der Body-Parameter `mo2_path` wird nur gegen `is_system_path` geprüft (`:56–59`), nicht gegen die gespeicherten Settings. Jeder existierende Benutzerordner, der kein Systemordner ist, wird als MO2-Verzeichnis akzeptiert, sobald `mo2_dir.is_dir()` gilt; dort werden `mods/ZZZ_Anomaly_Studio_Live_PIE/...` angelegt (`:149–180`). Ein gespeicherter `mo2_path` aus den Settings wird ignoriert; stattdessen wird eine feste Kandidatenliste inklusive `~/Downloads/Mod.Organizer-2.5.2` durchprobiert.
- `profiles/<profile>/modlist.txt` wird direkt mit `read_text`/`write_text` bearbeitet (`:181–197`) — nicht atomar, ohne Backup und ohne Berücksichtigung eines laufenden MO2. Bei einem Fehler nach dem Schreiben der Mod-Dateien kann ein halb synchronisierter Zustand entstehen.
- `env_launch.setdefault("DISPLAY", ":0")` (`:272`) rät ein X-Display, wenn keines gesetzt ist. Das kann auf headless Systemen einen sinnlosen Startversuch auslösen; die Umgebung sollte geerbt oder der Start sauber abgelehnt werden.

**Empfohlener Fix:**

- `anomaly_path` und `mo2_path` aus `settings_service` als primäre Quellen verwenden; Body-Overrides nur akzeptieren, wenn sie den Settings entsprechen oder explizit als bestätigter Override validiert werden.
- Teleport-Dateien in einem Studio-Cache bzw. im aktiven MO2-Mod ablegen; niemals in `ROOT/gamedata` schreiben. Den VFS-Mount nur als Quelle nutzen.
- `bin/` unter `anomaly_path` suchen und Prozess mit `cwd=anomaly_path` starten.
- MO2-Schreibvorgänge über temporäre Dateien + `os.replace` mit Backup ausführen und `modlist.txt` nur bei Bedarf atomar aktualisieren; optional Warnung bei laufendem MO2.
- `DISPLAY` nicht synthetisieren.
- Tests: gezielt eine temporäre `anomaly_path`-Struktur und `mo2_path`-Struktur setzen und prüfen, dass ausschließlich dort geschrieben wird und der Studio-`ROOT` unverändert bleibt.

### H-2 — Export-Arbeitsverzeichnis wird nie bereinigt; Validierungs-Gate greift erst nach Schreibvorgängen

**Datei/Zeilen:** `backend/v010_core_service.py:3313–3390` (Schreiben in `projects/<project>/gamedata`), `:3355` (`save_manifest`), `:3356` (`generate_lua_spawn_script(write_to_disk=True)`), `:3400–3475` (Gate), `:3503` (`pack_directory_to_db0`), `backend/db0_vfs.py:745–754` (Packen aller Dateien unter `root_for_rel`).

**Befund:**

1. `gd_dir = projects/<project>/gamedata` wird nur per `mkdir` ergänzt und dann befüllt. Es gibt keine Bereinigung alter generierter Dateien. Wird z. B. `mod_name` geändert, bleiben `configs/misc/task/tm_<alter_name>.ltx`, `configs/text/<lang>/st_<alter_name>.xml`, `scripts/mod_studio_spawns_<alter_slug>.script` zurück. Entfernte Quest-Items, Spawn-Overrides oder Meshes bleiben ebenfalls liegen. `pack_directory_to_db0(gd_dir, ...)` packt anschließend **alle** Dateien in diesem Baum in das neue `.db0`. Das führt zu veralteten oder widersprüchlichen Inhalten im ausgelieferten Mod.
2. Das Validierungs-Gate (`gate_errors and not payload.get("force")`) läuft erst nach dem Schreiben von Task-LTX, Manifest-Update, Lua-Spawn-Skript, String-Tabellen und dem Bündeln von Quest-Items/Overrides. Ein mit `EXPORT_VALIDATION_FAILED` abgelehnter Export meldet „export blocked“, hat aber bereits Projektdateien verändert. Ein anschließender erfolgreicher Export packt diese Reste mit ein. `save_manifest(project, {"archive_name": archive_name})` aktualisiert zudem das Manifest, bevor feststeht, ob der Export überhaupt gelingt.

**Empfohlener Fix:**

- Export in einem frischen Staging-Verzeichnis (z. B. temporäres Unterverzeichnis unter `projects/<p>/` oder `tempfile.TemporaryDirectory`) aufbauen, erst alle Validierungen und Referenzprüfungen darauf laufen lassen und erst nach Erfolg in den endgültigen `gamedata`-Baum übernehmen bzw. direkt aus dem Staging packen.
- Manifest- und Lua-Spawn-Schreibvorgänge erst nach bestandenem Gate ausführen oder ebenfalls im Staging vorbereiten.
- Tests: Mod-Name ändern und prüfen, dass alte Dateien nicht mehr im Archiv sind; Export mit absichtlich fehlerhaftem Gate und prüfen, dass `gamedata`, Manifest und vorhandenes `.db0` unverändert bleiben.

---

## Mittel

### M-1 — Export stürzt bei nicht-dikt-basierten `quest_edits` ab (HTTP 500)

**Datei/Zeilen:** `backend/v010_core_service.py:3105–3169` (`_validate_quest_edits_for_export`), `:3326–3351` (Task-LTX), `:3368–3372` (String-Tabellen); `backend/server.py:1196–1208` (generischer POST-Fehler).

`_validate_quest_edits_for_export` behandelt nicht-Dict-Einträge als WARN und exportiert sie „mit Defaults“, und der Task-LTX-Loop weist lokal `tdata = {}` zu. Der Schritt für die String-Tabellen ruft aber ungeschützt `tdata.get(...)` auf. Enthält der gespeicherte State z. B. `quest_edits: {"q1": "kaputt"}` oder `null`, bricht der Export mit `AttributeError` ab; die Route antwortet mit 500 (`BACKEND_POST_ERROR`). Durch die Reihenfolge sind zu diesem Zeitpunkt bereits Task-LTX und Manifest geschrieben (siehe H-2).

**Fix:** `quest_edits_snapshot` einmal zentral normalisieren (nicht-Dict → `{}` oder überspringen) und dieselbe normalisierte Struktur in allen Schritten verwenden; Typfehler an der State-Grenze abfangen; Regressionstest mit `null`/String/Liste als Quest-Wert.

### M-2 — Settings-Validierung behandelt leere Pfade als aktuelles Arbeitsverzeichnis

**Datei/Zeilen:** `backend/settings_service.py:253–274`, Rückgabe `:291–307`; Aufrufer `backend/server.py:525–544`, `backend/settings_service.py:455–467`.

```python
anom_p = Path(anomaly_path).expanduser() if anomaly_path else Path("")
mo2_p = Path(mo2_path).expanduser() if mo2_path else Path("")
```

`Path("")` ist `Path(".")`. Bei leerem `anomaly_path` wird daher `./db` relativ zum Prozess-Arbeitsverzeichnis (üblicherweise Studio-Root) geprüft. Existiert dort ein `db`-Ordner mit irgendeiner `*.db*`-Datei, meldet `validate_paths` `anomaly_valid: true` und `anomaly_db_dir: "db"`, obwohl kein Pfad konfiguriert ist. Entsprechend gilt für leeren `mo2_path`: `Path("").is_dir()` ist wahr; existiert im CWD ein `mods`-Ordner (wird z. B. von `/api/pack_db` unter `ROOT/mods` angelegt), wird `mo2_valid: true` und `mo2_mods_dir: "mods"` zurückgegeben.

Verifiziert mit temporärem CWD, das `db/x.db0` und `mods/` enthält:

```text
validate_paths("", "") -> anomaly_valid=True, anomaly_db_dir='db',
                         mo2_valid=True, mo2_mods_dir='mods'
```

**Fix:** Leere Pfade vor der Pfadbildung abfangen (`if not anomaly_path: anom_valid = False`, `anom_db = None` usw.) und niemals `Path("")` als Installationspfad interpretieren. Test mit leerem Pfad und passenden Verzeichnissen im CWD.

### M-3 — GET-Routen legen Verzeichnisse an (`validate_paths` mit Seiteneffekt)

**Datei/Zeilen:** `backend/settings_service.py:279–286` (`in_p.mkdir`, `out_p.mkdir`), Aufrufe in `validate_paths` u. a. von `GET /api/settings` (`backend/server.py:525–532`) und `GET /api/settings/importable_mods` (`server.py:522–523` → `settings_service.py:461–467`).

`_load_settings_uncached` dokumentiert ausdrücklich (B07), dass GETs keine Verzeichnisse anlegen dürfen; `validate_paths` tut genau das für `addons_input_path` und `mods_output_path` (und läuft bei jedem Settings-GET sowie beim Laden der importierbaren Mods). Die Kommentare `:120–123` und `validate_paths` widersprechen sich damit. Neben dem unerwünschten Seiteneffekt können so über GETs Verzeichnisse an vom Nutzer konfigurierten Pfaden erstellt werden, bevor irgendeine Schreibaktion stattfindet.

**Fix:** `validate_paths(..., create_dirs=False)` als Default; nur `save_settings` bzw. explizite Setup-Aktionen rufen `ensure_dirs()`/`mkdir` auf. `input_valid`/`output_valid` sollten ohne Anlegen prüfen, ob das Verzeichnis existiert und beschreibbar ist (oder klar zwischen „existiert“ und „wäre anlegbar“ unterscheiden). Tests: GET `/api/settings` in leerem Temp-Root hinterlässt keine neuen Verzeichnisse.

### M-4 — DB0-VFS prüft CRC32 nicht und findet Archive über ein zu breites Glob

**Datei/Zeilen:** `backend/db0_vfs.py:297` (`Db0Entry.crc`), `:346`, `:374` (TOC-Parsing), `:417–467` (`extract_db0_entry`), `:784–797` (CRC-Berechnung beim Packen), `:538–542` und `:266` (`*.db*`-Glob); `backend/settings_service.py:266` ebenfalls `*.db*`.

- Der Packer schreibt für jeden Eintrag einen CRC32 in die TOC. `extract_db0_entry` liest die komprimierten Bytes, dekomprimiert sie mit LZO (nativ oder Python) bzw. LZHUF, prüft aber weder `entry.crc` noch allgemein, dass das Ergebnis unverändert ist. Bei beschädigten oder inkonsistenten Archiven kann stiller Datenmüll entstehen (oder erst später beim Parser ein schwer zuzuordnender Fehler). Die Größenprüfung fängt nur Längenfehler ab, nicht Bitfehler.
- `glob("*.db*")` passt auf jede Datei, deren Name `.db` gefolgt von beliebigem Text enthält, also z. B. `x.db0.tmp`, `x.dbx`, `x.db.bak` oder `foo.db0.bak` (letzteres wird durch `backup_path_for` für `.db0` zwar zu `x.bak` vermieden, aber andere `.db*`-Namen bleiben möglich). In `db/` oder `mods/` abgelegte temporäre/Backup-Dateien können so als Archive indexiert werden. `pack_directory_to_db0` überspringt nur Dotfiles, keine `.bak`-Dateien; ein `foo.ltx.bak` in einem Quellbaum würde mitgepackt.
- `extract_db0_entry` dekomprimiert im Fehlerfall mehrfach (nativ, Python, LZHUF) und loggt nur auf Debug; bei fehlerhaften Archiven wäre eine klare Fehlermeldung mit CRC-/Größeninfo hilfreich.

**Fix:** Nach der Dekompression `zlib.crc32(result) & 0xFFFFFFFF` gegen `entry.crc` prüfen (sofern CRC ungleich 0; ggf. dokumentieren, ob 0 „nicht gesetzt“ bedeutet) und bei Abweichung eine `RuntimeError`/`Db0CorruptError` mit Pfad und Archiv werfen. Archiv-Suche auf `re.fullmatch(r".*\.db\d+", name, re.I)` bzw. `Path.glob("*.db[0-9]*")` mit Nachfilter einschränken; `.bak`/`.tmp`/Dotfiles ausschließen; im Packer ebenfalls `.bak`/Temporärdateien ignorieren. Test: manipuliertes Archivbyte → Extraktion schlägt mit CRC-Fehler fehl; `x.db0.tmp` wird nicht indexiert.

### M-5 — Payload-gesteuertes `gamedata_dir` im Typechecker/Quest-Item-Bundler ist zu weit gefasst; unbegrenzter Verzeichnis-Scan

**Datei/Zeilen:** `backend/xray_typechecker_service.py:1035–1053` (`validate_write_target(..., allowed_roots=[ROOT_DIR])`, `rglob("*")`), `:780–828` (`ogf_visual_check` kopiert Meshes nach `<gamedata_dir>/meshes`), `backend/quest_item_cloner_service.py:467–469`, `:499–502` (`allowed_roots=[ROOT]`); `backend/server.py:1530–1539` (`POST /api/quests/typecheck`), `:1544–1558`; `backend/path_security.py:227–231` (erlaubt zusätzlich Home, `/mnt`, `/media`, `/tmp`).

- `validate_write_target` akzeptiert neben den explizit erlaubten Roots immer `$HOME`, `/mnt`, `/media` und `/tmp`. Damit kann ein Request mit `gamedata_dir` (oder `gamedata_dir` beim Clone) ein beliebiges Verzeichnis unter Home oder `/tmp` als „gamedata“ wählen. Der Typechecker liest darin rekursiv alle Dateien und kopiert bei passenden `visual`-Einträgen Meshes in `<Ziel>/meshes/`. Der Quest-Item-Bundler schreibt LTX/DLTX und kopiert Meshes in den gewählten Baum.
- `any(p.is_file() for p in gd_dir.rglob("*"))` (`:1053`) ist ein ungecapter vollständiger Baumlauf; auf einem großen oder verschachtelten Verzeichnis kann ein einzelner Request den Server lange blockieren. Andere Stellen nutzen bereits `glob_capped`/Parser-Caps.
- Der Fallback in `server.py` wählt ohne `gamedata_dir` das neueste `exports/*/gamedata`; das ist okay, aber der Body-Override sollte auf bekannte Export-/Projektverzeichnisse beschränkt sein.
- Dies überschneidet sich mit `docs/AUDIT.md`, „Funde: Mittel/Niedrig (offen)“, Punkt 6 (API als Schreibprimitiv), wird hier aber konkretisiert und um den ungecappten Scan ergänzt.

**Fix:** Für beide Endpunkte nur explizit erlaubte `gamedata`-Verzeichnisse akzeptieren (z. B. `exports/*/gamedata`, `projects/<active>/gamedata` oder ein frisches Export-Staging-Verzeichnis) und die allgemeinen Home-/`/tmp`-Roots für diese Aufrufe deaktivieren. Baumläufe mit Datei- und Tiefen-Cap versehen und bei Überschreitung mit `WARN`/`ERROR` abbrechen. Tests mit `gamedata_dir=/tmp/...` und mit tiefem Baum.

### M-6 — Quest-Item-Cloner: ungeprüfte Eingaben (500), projektübergreifende Kollisionen und ungefiltertes Bündeln

**Datei/Zeilen:** `backend/quest_item_cloner_service.py:343–469`, `:457–463`, `:491–590`; Route `backend/server.py:1544–1561`.

- **Absturz statt 400:** `_sanitize_section_id(raw_sec)` erwartet einen String (`(raw_id or "").strip()`, `:159–165`); bereits `section_id: 123` wirft `AttributeError`. Ebenso `template_id = (...).strip()` (`:359`) sowie `float(...)`/`int(...)` für `weight`, `cost`, `inv_grid_*` (`:390–395`). Ungültige Werte wie `"weight": "schwer"` oder `template_id: 7` führen zu einem ungefangenen `ValueError`/`AttributeError` → HTTP 500 über den generischen POST-Handler.
- **Projektübergreifendes Überschreiben:** `index/custom_quest_items.json` ist ein globaler Store. Beim Clone wird nur `existing.get("section_id") == section_id` verglichen (`:457–458`), ohne Projekt-Tag. Legt Projekt B ein Item mit derselben `section_id` an wie Projekt A, wird der Datensatz von Projekt A ersetzt (obwohl `PROJECT_TAG` gesetzt wird).
- **Ungefiltertes Bündeln:** `clone_quest_item_to_ltx` übergibt bei `gamedata_dir` die komplette `items`-Liste an `bundle_quest_items_into_gamedata` (`:469`). Die Funktion filtert nur, wenn `items is None` (`:507–515`); mit expliziter Liste werden alle Items aller Projekte in die LTX/DLTX des aktuellen Projekts geschrieben und deren Meshes referenziert/kopiert.
- Der globale Store ist bereits in `docs/AUDIT.md` (offener Punkt 2) erwähnt; die fehlende Validierung und das konkrete Überschreib-/Bündelverhalten sind zusätzliche, gut reproduzierbare Aspekte.

**Fix:** Alle Payload-Felder vor der Verwendung typisieren und validieren (`str`, endliche `float`-Werte, ints in sinnvollen Grenzen) und bei Fehlern eine strukturierte 400-Antwort liefern. Items nach `(project_id, section_id)` identifizieren; beim Bündeln immer `project_scope.scoped_list(...)` verwenden, auch beim Clone. Tests: ungültige Typen → 400; zwei Projekte mit gleicher Section-ID; Bundle in Projekt B enthält keine Items aus Projekt A.

### M-7 — Native-Desktop-IPC-Bridge: POST als GET-Query mit Base64, deprecated `unescape`, Optionsverlust

**Datei/Zeilen:** `backend/native_desktop_app.py:75–100` (`NATIVE_IPC_BRIDGE_JS`), `:103–137` (`__ipc_method`/`__ipc_body_b64`), `:154–159`; `backend/studio_context.py:59` (`MAX_BODY_BYTES = 64 MiB`).

Die Bridge ersetzt jedes `POST` an `anomaly://studio/...` durch ein `GET` mit dem vollständigen Body als Base64 in der Query:

```js
const b64 = btoa(unescape(encodeURIComponent(rawBody)));
const ipcUrl = url + sep + "__ipc_method=POST&__ipc_body_b64=" + encodeURIComponent(b64);
return origFetch(ipcUrl, { method: "GET" });
```

Probleme:

- **Längenlimits:** Der Server erlaubt bis zu 64 MiB Request-Body (OGF-Uploads, Exporte, Spawns, LTX-Saves bis 16 MiB). Base64 vergrößert den Body um ~33 %; als Query-String landen schnell mehrere MiB in einer URI. WebKit/Soup/GLib-URI-Längen sind praktisch begrenzt; große Requests können im Native-Modus fehlschlagen, obwohl sie im Web-Modus funktionieren.
- **Encoding:** `unescape` ist deprecated. `encodeURIComponent` wirft bei einzelnen Lone Surrogates einen `URIError`; ein solcher String in einem JSON-Body lässt den `fetch` scheitern, bevor der Request abgesetzt wird. `TextEncoder` + Base64 oder ein binärer Kanal wäre korrekt.
- **Optionsverlust:** `origFetch(ipcUrl, { method: "GET" })` verwirft `headers`, `signal`, `credentials`, `cache` usw. `AbortController` funktioniert für laufende POSTs nicht mehr. Nicht-String-Bodies werden per `JSON.stringify` serialisiert; echte Binär-Uploads (`ArrayBuffer`, `Blob`, `FormData`) werden nicht unterstützt (aktuell sendet das Frontend JSON-Strings, aber die Bridge ist als genereller `fetch`-Ersatz dokumentiert).
- **Query-Parsing:** `__ipc_*`-Parameter werden per `parse_qs` entfernt; Fehler beim Base64-Decode werden nur geloggt und als leerer Body weiterverarbeitet (`:127–134`), was zu irreführenden Validierungsfehlern führen kann.

**Fix:** Native Requests über `WebKit2.UserContentManager`-Message-Handler oder einen lokalen, nur auf Loopback/Domain-Socket gebundenen Kanal mit echten POST-Bodies abwickeln; alternativ die Größe im Native-Modus begrenzen und chunked/streamingfähig machen. Wenigstens `TextEncoder`/`btoa` ohne `unescape`, `signal` weiterreichen und Fehler explizit als 400 zurückmelden. Test mit mehreren MiB Nutzlast im Native-IPC-Pfad.

### M-8 — Native Launcher: Endlosschleife bei `waitpid`, Zombie-Prozess, verwaister Windows-Server

**Dateien/Zeilen:** `tools/native_launcher_linux64.c:13–22`, `:82–105`; `tools/native_launcher_win64.c:17–53`.

- **Linux `waitpid`-Schleifen:** Sowohl im Signal-Handler (`:17–19`) als auch im Hauptpfad (`:103–105`) wird `waitpid` bei **jedem** Fehler wiederholt. Bei `ECHILD` (Kind bereits von anderem Handler geerbt/abgeholt) oder `EINVAL` läuft die Schleife endlos. Nur `EINTR` darf wiederholt werden; andere Fehler müssen die Schleife verlassen.
- **Linux `xdg-open`:** Der in `:93–99` geforkte Prozess wird nicht abgewartet. Bis zum Beenden des Launchers bleibt ein Zombie stehen; bei langlaufendem Server kann das unschön werden. Besser doppelt forken oder den Prozess mit `waitpid` abräumen.
- **Linux `execlp("python3")`:** Verlässt sich auf `PATH`; das ist für die Release-Variante ohne gebündeltes Python dokumentiert, sollte aber als Voraussetzung geprüft und mit klarer Meldung statt `perror` behandelt werden.
- **Windows:** Der Launcher startet `pythonw.exe` und beendet sich nach `Sleep(1200)` (`:36–53`), ohne den Serverprozess weiter zu verwalten. Der Server läuft als verwaister Prozess weiter, wenn der Nutzer den Browser-Tab schließt; ein zweiter Start kollidiert mit dem belegten Port. Das feste `Sleep(1200)` ist zudem eine willkürliche Startannahme; besser auf Port/Health oder Prozessende warten. Die `cmdLine`-Puffer (`MAX_PATH * 2`) können bei sehr langen Pfaden abgeschnitten werden, ohne Truncation-Prüfung.
- Die Launcher-Tests (`tests/test_launcher_hardening.py`) prüfen nur das Vorhandensein bestimmter Strings und können diese Laufzeitfehler nicht erkennen.

**Fix:** `EINTR`-saubere Wait-Helfer; `xdg-open`-Kind abräumen; Windows-Launcher mit Prozess-Handle-Lebensdauer, Port-/Health-Check und sauberer Fehlermeldung bei Truncation; mindestens eine kleine native/Unit-Prüfung der Wait-Logik bzw. ein Smoke-Test des Launcher-Verhaltens.

### M-9 — Release-Gate und Release-Builder sind inkonsistent und umgebungsabhängig

**Dateien/Zeilen:** `cli/build_releases.py:37–54`, `:211`, `:142–164`, `:379–422`; `cli/release_gate_check.py:36`, `:43–45`, `:161–192`, `:317–335`.

- **Abweichende Verbotsliste:** `build_releases.py` führt 8 `FORBIDDEN_SUBSTRINGS`-Einträge, darunter den hex-kodierten achten Eintrag `73696c656e636533393934`; `release_gate_check.py` enthält nur 7 und lässt genau diesen Eintrag weg. Das statische Gate kann damit etwas durchlassen, das der Archive-Check später ablehnt (oder umgekehrt je nach Pfad). Eine gemeinsame Quelle (Import oder gemeinsame Konstante) würde Drift verhindern.
- **`git ls-files`-Abhängigkeit:** Beide Skripte setzen ein Git-Repository mit `.git` voraus (`build_releases.py:211`; `release_gate_check.py:45`). In einem Quell-Tarball oder exportierten Checkout (wie diesem Arbeitsverzeichnis ohne `.git`) schlägt das Gate mit einer rohen `subprocess.CalledProcessError`/`FileNotFoundError` fehl statt mit einer klaren Meldung oder einem Dateibaum-Fallback. Für CI mit Git okay, für lokale Release-Prüfung fragil.
- **`assert`-QA:** `run_full_best_practices_qa` verwendet durchgehend `assert` (`:186–...`). Mit `python -O` werden alle Prüfungen entfernt; das Skript kann dann erfolgreich durchlaufen, ohne zu prüfen. Besser explizite Fehler sammeln und mit Exitcode 1 beenden.
- **Hartkodierte Umgebung:** `/usr/bin/firefox`, `/run/user/1000`, `/run/user/1000/bus`, `~/.cache/ff_qa_profile`, `/tmp/qa_headless_verified.png` (`:321–330`) funktionieren nur für eine bestimmte Linux-Installation/Benutzer-ID. `shutil.which("firefox")`, `XDG_RUNTIME_DIR` und `tempfile` verwenden oder die Stufe sauber als „übersprungen“ markieren, wenn die Umgebung fehlt.
- Positiv: Die Archive werden vor dem Extrahieren validiert (`_safe_extract_tar` / `_safe_extract_zip`), und die QA-Mutating-Stufe ist an `ANOMALY_STUDIO_QA_MUTATING=1` plus abweichende Base-URL gebunden. Ein zusätzliches `filter="data"` (Python 3.12+) wäre Defense-in-Depth, ist aber kein akuter Fehler.

**Fix:** Verbotsliste zentralisieren, Git-Fallback bzw. klare Fehlermeldung, `assert` durch explizite Checks ersetzen, QA-Pfade konfigurierbar machen und Tests für die gemeinsame Verbotsliste ergänzen.

---

## Niedrig / Aufräumarbeiten

- **N-1 — `ensure_vfs_level`-Fast-Path verlangt `level.ai`:** `backend/db0_vfs.py:1401–1406` prüft `level.cform` und `level.ai`, obwohl der Docstring weitere Dateien nennt und nicht jede Level-Variante `level.ai` besitzt. Fehlt sie, wird bei jedem Aufruf der Mount-Pfad erneut durchlaufen. Fast-Path an die tatsächlich benötigten Dateien koppeln bzw. das Vorhandensein explizit dokumentieren.
- **N-2 — `/api/pack_db` fängt `TimeoutExpired` nicht:** `backend/server.py:1879` ruft `subprocess.run(..., timeout=120)` ohne lokales `try/except`; bei Überschreitung gibt der generische Handler 500 statt einer klaren 504/Fehlermeldung. Außerdem kann die CLI ein unvollständiges Ausgabearchiv hinterlassen; Rückgabepfad und Timeout-Fall prüfen.
- **N-3 — `/api/save_ltx` ist nicht transaktional über beide Ziele:** `backend/server.py:1686–1690` speichert zuerst den Projekt-Override und schreibt danach den Mount-Cache. Schlägt der zweite Schreibvorgang fehl, meldet die Route 500 („LTX save failed“), obwohl der Override bereits dauerhaft gespeichert ist. Entweder Reihenfolge/ Rollback definieren oder die Teilhaftigkeit explizit in der Antwort ausweisen.
- **N-4 — OGF-Upload im Frontend:** `frontend/studio_v010_alpha.js:2495–2503` liest die gesamte Datei in einen `ArrayBuffer`, baut byteweise einen Binärstring und base64-kodiert ihn. Bei großen Dateien ist das langsam und speicherintensiv; es gibt keine clientseitige Größenprüfung (der Server begrenzt den JSON-Body auf 64 MiB, was Base64-inflated etwa 48 MiB Dateigröße entspricht). Vorab `file.size` prüfen und chunked/`FileReader`-basiert kodieren.
- **N-5 — Wiederverwendete Button-ID im LTX-Override-UI:** `frontend/index.html:4953` und `:4991` verwenden beide `id="ltxOverrideUndoBtn"`. Aktuell unkritisch, weil `setLtxOverrideStatus` (`:4755–4760`) den Container per `innerHTML` vollständig ersetzt und immer nur ein Button existiert. Bei künftigen mehreren Statusmeldungen kollidiert die ID; besser eine Klasse oder `data-action` mit delegiertem Event-Handler verwenden.
- **N-6 — Unbenutzte/doppelte Imports und `print`:** `backend/play_in_engine.py:9–13` importiert `re` bereits oben und `:24` nochmals `re, shutil`; `backend/texture_pipeline.py` nutzt `print` statt `logger` für die fehlende Pillow-Abhängigkeit. Kosmetisch, aber im Sinne der Logging-Konsistenz bereinigen.
- **N-7 — Testlücken zu den obigen Befunden:** Es fehlen gezielte Regressionstests für (a) `..`-Traversal in `export_bundle._ltx_file_path`, (b) `play_in_engine` mit gesetzten `anomaly_path`/`mo2_path` (Test patcht derzeit `ROOT`/`UNPACKED_DIR`, `tests/test_paket_ar_honest_pie_models.py:45–51`), (c) CRC-Fehler in `db0_vfs.extract_db0_entry`, (d) leere Pfade in `validate_paths`, (e) nicht-Dict-`quest_edits` beim Export, (f) Bereinigung alter Dateien im Export-Staging. Die Launcher-Tests sind reine String-Assertions (`tests/test_launcher_hardening.py`).
- **N-8 — Lokale Testumgebung:** Der Testlauf auf Python 3.14 meldet einen nicht geschlossenen Socket (`ResourceWarning`). CI deckt nur Python 3.10–3.12 ab; `pyproject.toml` erlaubt `>=3.10`. Entweder die Socket-/Server-Testhilfen sauber schließen oder 3.13/3.14 in die CI-Matrix aufnehmen. Die in `docs/AUDIT.md` genannte feste Portnummer in `tests/test_api_security.py` bleibt ein bekanntes Flakiness-Risiko.

---

## Positiv bestätigte Muster

- `path_security.safe_join` widerlegt Absolute-Pfade, Backslash-Traversal und Symlink-Escapes zuverlässig; `sanitize_component`, `validate_identifier`, `escape_lua_string`, `escape_xml_*`, `sanitize_ltx_value` werden an den meisten kritischen Generierungsstellen konsistent eingesetzt.
- `atomic_io` schreibt grundsätzlich über temporäre Datei + `os.replace`; DB-Archive nutzen bewusst `.bak` statt `.db0.bak`, um den Engine-Glob nicht zu treffen.
- `export_bundle.save_ltx_override`/`collect_ltx_overrides` kapseln Größen- und Mengenlimits, lehnen Symlinks ab und behandeln korrupte/legacy Overrides ehrlich; `quest_logic_service.build_moddb_addon_zip` validiert vor dem Öffnen des ZIPs und schreibt atomar.
- Das Frontend escaped nutzerbeeinflusste Ausgaben fast durchgängig über `escapeHtml`/`studioBackendError`; die heuristische Suche nach ungeschützten `innerHTML`-Interpolationen fand keine eindeutigen XSS-Pfade.
- Testsuite und CI sind für ein Projekt dieser Größe überdurchschnittlich: 933 Tests, Syntaxchecks für Python/JS/Inline-HTML, Release-Gate und kompilierbare Launcher/CForm-Härtungstests.

## Priorisierte Empfehlung

1. **Sofort:** C-1 fixen (Traversal + Regressionstests) und H-1/H-2 angehen; diese drei betreffen Sicherheitsgrenze, Spielstart und ausgelieferte Mod-Inhalte.
2. **Kurzfristig:** M-1 bis M-4 (Exportrobustheit, Settings-Validierung, DB0-Integrität) sowie M-6 (Cloner-Validierung/Projekt-Scope).
3. **Danach:** M-5, M-7, M-8, M-9 und die Testlücken N-7 schließen; N-1 bis N-6 als Aufräum-Backlog.
