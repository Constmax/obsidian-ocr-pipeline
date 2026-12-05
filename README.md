# OCR Text Layer für Obsidian

![CI](https://github.com/Constmax/obsidian-ocr-pipeline/actions/workflows/ci.yml/badge.svg)

Macht gescannte PDFs im Obsidian-Vault durchsuchbar. Das Plugin **OCR Text
Layer** legt eine unsichtbare Textebene direkt in das PDF: Pfad und Links
bleiben gleich, Bilder und Markierungen unverändert, und die Obsidian-Suche
findet danach den Text der Seiten. Gebaut für juristische Skripte, Fälle und
Klausuren, auch zweispaltig.

Das Plugin ist ein dünner Client: Die eigentliche Arbeit machen die
Kommandozeilen-Werkzeuge in `bin/` (Stufe 1), die `setup.sh` auf dem Mac
oder unter Linux installiert. Architekturentscheidung: [docs/plugin-roadmap.md](docs/plugin-roadmap.md).

> **Stand: Release-Kandidat 0.9.0.** Zum Ausprobieren im kleinen Kreis;
> 1.0.0 folgt nach den Rückmeldungen ([Tracking-Issue #234](https://github.com/Constmax/obsidian-ocr-pipeline/issues/234)).
> Änderungen je Version: [CHANGELOG.md](CHANGELOG.md).

## Voraussetzungen

- Mac mit Apple Silicon, macOS 13 oder neuer, **oder** Linux mit `apt`
  (Debian, Ubuntu) bzw. `dnf` (Fedora)
- Obsidian (Desktop) 1.11 oder neuer
- zsh als Shell (macOS-Standard); für bash und fish gibt `setup.sh` die
  PATH-Zeile zum Selbsteintragen aus
- Windows und Intel-Macs werden nicht unterstützt (Windows braucht erst eine
  Python-Fassung der Werkzeuge in `bin/`)

**Linux ist ein Übergang:** Dort gibt es kein Apple Vision, die Texterkennung
läuft mit Tesseract, das Zitate wie „§ 823 Abs. 1 BGB“ deutlich schlechter
liest. Ziel ist PaddleOCR im Modus *accurate*, sobald er auf echten Seiten
gemessen ist (`SETUP_PADDLE=1 ./setup.sh` installiert ihn zum Messen; das
Plugin nutzt ihn noch nicht).

## Installation

Das Plugin braucht die Werkzeuge aus diesem Repo, deshalb läuft die
Installation über einen Checkout **außerhalb des Vaults** und `setup.sh`.
Das installiert Werkzeuge und Plugin aus demselben Stand:

```bash
git clone --branch 0.9.0 https://github.com/Constmax/obsidian-ocr-pipeline.git ~/obsidian-ocr-pipeline
cd ~/obsidian-ocr-pipeline
VAULT_ROOT=~/Pfad/zu/deinem/Vault ./setup.sh
```

Danach Obsidian neu laden (Cmd+R, unter Linux Strg+R): **OCR Text Layer** ist installiert und
aktiviert. Unter *Einstellungen → OCR Text Layer → Check installation* prüft
das Plugin, ob alle Werkzeuge gefunden werden.

`setup.sh` erledigt dabei: Hinweis auf die Xcode Command Line Tools, Homebrew
(falls es fehlt), Systempakete per `brew bundle` ([Brewfile](Brewfile)) bzw.
unter Linux per `apt`/`dnf` (mit `sudo`) und `uv` (nach Rückfrage), das
ocrmypdf-venv mit Apple-Vision- und PaddleOCR-Engine, Verknüpfungen in `~/bin`
samt PATH-Eintrag in `.zshrc` und das Plugin (kopiert, ohne Node). Das Skript
ist idempotent: Man kann es jederzeit erneut ausführen.

Ohne `VAULT_ROOT` nimmt `setup.sh` den Ordner über dem Checkout als Vault
(alte Variante: Repo liegt im Vault). Hat der Ordner kein `.obsidian/`, wird
nur Stufe 1 installiert.

**Aktualisieren** auf eine neue Version:

```bash
cd ~/obsidian-ocr-pipeline
git fetch --tags && git checkout <version>
VAULT_ROOT=~/Pfad/zu/deinem/Vault ./setup.sh
```

**Nur das Plugin von GitHub:** Jedes
[Release](https://github.com/Constmax/obsidian-ocr-pipeline/releases) hat
`main.js`, `manifest.json`, `styles.css` und ein Zip mit dem Ordner
`ocr-text-layer/`. Den Ordner nach `<Vault>/.obsidian/plugins/` kopieren
genügt für ein Plugin-Update, solange die Werkzeuge schon installiert sind;
für eine Erstinstallation braucht es trotzdem `setup.sh`.

**Deinstallieren:** `VAULT_ROOT=~/Pfad/zu/deinem/Vault ./uninstall.sh` zeigt,
was `setup.sh` angelegt hat, und entfernt es nach Rückfrage (Links in
`~/bin`, venvs, Modell-Cache, die markierten Zeilen in `~/.zshrc`, das
Plugin). Homebrew und seine Pakete bleiben (unter Linux die Systempakete
und `uv`); den passenden `brew uninstall`-Befehl gibt das Skript aus.

Wenn etwas schiefgeht: [docs/installation.md](docs/installation.md).

## Benutzung

Im Vault per Rechtsklick auf ein PDF **Add OCR text layer** wählen, oder in
der Befehlspalette **OCR Text Layer: Add text layer to PDF**.

- Der Fortschritt steht in einer Meldung und in der Statusleiste; **Cancel**
  bricht ab, ohne die Datei zu verändern.
- Das PDF wird erst nach allen Prüfungen in einem Schritt ersetzt. Das
  ersetzte Original landet im Papierkorb, jeder Lauf lässt sich also
  rückgängig machen.
- Ein PDF, dessen Seiten alle schon Text haben, wird abgelehnt.
- Hat eine Seite danach kaum Text (zum Beispiel eine Leerseite), bietet die
  Meldung an, genau diese Seiten auszunehmen.

Soll das Original unverändert bleiben, stellt man in den Einstellungen unter
**Save result** eine Kopie ein: `<name>-ocr.pdf` neben dem Original oder in
einem Kopieordner (beim Tippen schlägt das Feld vorhandene Ordner vor). Der
Knopf in der linken Leiste schaltet zwischen Ersetzen und Kopie um; der
Menüeintrag heißt dann **Add OCR text layer to a copy**. Eine vorhandene Datei
wird nie überschrieben.

In den Einstellungen wählt man außerdem die OCR-Engine. *Automatic* nimmt Apple Vision
mit RapidOCR (Paddle fast), sobald das eingerichtet ist, sonst Apple Vision,
sonst Tesseract. Alle Einzelheiten: [docs/plugin.md](docs/plugin.md).

## Die Werkzeuge (Stufe 1)

Auch ohne Obsidian nutzbar, im Terminal.

Vier CLIs über einer gemeinsamen Bibliothek (`bin/pdf-lib.sh`):

```
Input                                 → Script          → Output
─────────────────────────────────────────────────────────────────
Bilder (jpg/png/tiff) + evtl. PDFs    → pdf-workflow    → 1 PDF
Mehrere PDFs zu einem zusammenfassen  → pdf-combine     → 1 PDF
Ordner voller PDFs, Batch             → pdf-auto        → n PDFs
Bestehende Datei neu verarbeiten      → reprocess-raw   → dieselbe Datei
                                        (--output X)    → neue Datei X
```

Was die Pipeline über nacktes `ocrmypdf` hinaus tut:

- **MediaBox-Korrektur** — Hemmer-PDFs kommen mit 72-PPI-Seitengeometrie; ohne
  Korrektur rastert Ghostscript bei 300 DPI 140-Megapixel-Seiten.
- **Downscaling vor OCR** — hält den RAM-Bedarf unter der macOS-OOM-Grenze.
- **Spaltentrennung** (`--split-columns`) — zweispaltige Skriptseiten werden
  erkannt, in Halbseiten geschnitten, einzeln OCR-t und wieder zusammengesetzt.
  Ohne das vermischt jede Engine die Spalten im Textlayer. Die Erkennung sitzt
  in `bin/column_tools.py`; die Schwellwerte sind an 14 handgeprüften Seiten
  kalibriert (Begründung in [bench/ERGEBNIS.md](bench/ERGEBNIS.md)).
- **Quality-Gate mit Auto-Retry** — misst das Ergebnis und läuft bei schlechtem
  Ausgang automatisch mit der anderen Engine nochmal.
- **B5-Gate** in `reprocess-raw` — überschreibt das Original nur, wenn
  Seitenzahl exakt erhalten ist *und* jede einzelne Seite Text hat. Ein
  dokumentweiter Durchschnitt versteckt sonst eine komplett leere Seite.
  Mit `--output X` bleibt das Original unangetastet: `X` erscheint erst nach
  bestandenem Gate, wird nie überschrieben und fehlt bei Fehler oder Abbruch
  ganz.

Warum das B5-Gate existiert: [docs/BUGREPORT-2026-07-06-split-merge.md](docs/BUGREPORT-2026-07-06-split-merge.md).

### Beispiele

```bash
# Ordner mit Scans batch-verarbeiten, Originale archivieren
pdf-auto ~/scans --cleanup --engine tesseract

# Zweispaltiges Skript sauber durch die Pipeline
pdf-combine ~/scans/skript skript-arbeitsrecht --split-columns

# Bestehende Datei neu verarbeiten, nur bei bestandenem Gate überschreiben
reprocess-raw "raw/StR/Rep-Faelle/fall-01.pdf" --force-ocr --split-columns
```

Komplette Flag-Referenz: [docs/scripts-detail.md](docs/scripts-detail.md).

### OCR-Engine wählen

Ohne `--engine` gilt `auto`: PaddleOCR im schnellen Modus (Apple Vision liest,
PP-OCRv5 liest Zitatzeilen nach), wenn es eingerichtet ist, sonst Apple Vision,
sonst Tesseract. Das Plugin macht es genauso.

| Situation | Engine | Grund |
|---|---|---|
| Normalfall, auch zweispaltig | `auto` (= `paddle` fast) | im Stufe-1-Benchmark übernommen (#71), hält zwei Spalten in Lesereihenfolge |
| Fließtext, Urteile, saubere Scans | `apple` | schnell, exzellente Umlaute |
| Zweispaltig, ohne PaddleOCR (Hemmer, Kaiser) | `tesseract` + `--split-columns` | Vision allein verliert die Spaltenstruktur |
| Handschriftliche Notizen | `apple` | Vision liest Handschrift, Tesseract nicht |
| Tabellen mit Gitternetz | `tesseract` | PSM 1 erkennt Zellstruktur besser |

### venvs

Stufe 1 läuft im venv `~/.venvs/ocrmypdf` (Python 3.12, via uv). Diese Stelle
benennt die Konvention; überschreibbar via `VENV_ROOT=<pfad> ./setup.sh`.
`bin/pdf-lib.sh` und `bin/reprocess-raw.sh` leiten ihre Kandidaten-Pfade
daraus ab. Ein altes `~/.venvs/mlxocr` (Stufe 2) wird nicht mehr gebraucht.

## Entwicklung

Das Plugin startet die Werkzeuge und liest ihre Ausgabe nach dem Vertrag in
[docs/cli-contract.md](docs/cli-contract.md) (`contracts/`). Hinweise für
Agenten und Mitwirkende: [AGENTS.md](AGENTS.md).

### Installations-Bausteine

Die Einzel-Skripte, die `setup.sh` intern zusammenruft — nützlich einzeln nach
einem `git pull`, ausdrücklich **kein paralleler Installationsweg**:

```bash
./install.sh                                # Stufe-1-Symlinks nach ~/bin + Prüfung
VAULT_ROOT=<vault> plugin/install-plugin.sh --enable   # Plugin (Stufe 3)
```

- `install.sh` verlinkt `pdf-auto`, `pdf-combine`, `pdf-workflow`,
  `reprocess-raw` nach `~/bin` und prüft die Abhängigkeiten.
- `plugin/install-plugin.sh` kopiert `main.js`, `manifest.json` und
  `styles.css` nach `$VAULT_ROOT/.obsidian/plugins/<id>/` — die ID steht nur in
  `plugin/manifest.json` (ohne Build, kein Node nötig; `--build` baut aus `src/`
  auf der Dev-Maschine). `--enable` trägt das Plugin in
  `community-plugins.json` ein und schaltet die alten IDs `ocr-vorschau` und `ocr-preview` ab.
  Kopie ist Default (Symlinks verlieren in iCloud Dateien), `--symlink` bleibt
  als Dev-Opt-in.

Systempakete installiert `setup.sh` über das `brew bundle` aus dem
[Brewfile](Brewfile). `ocrmypdf` steht dort bewusst **nicht**: der brew-Build
hat auf macOS den pyexpat-Bug — ocrmypdf kommt deshalb aus einem eigenen
Python-3.12-venv (`~/.venvs/ocrmypdf`, via uv), installiert aus dem Lockfile
`requirements/ocrmypdf.lock`. `poppler` (pdfinfo,
pdftotext) gehört dagegen dazu. Troubleshooting:
[docs/installation.md](docs/installation.md).

### Repo-Aufbau

```
bin/             Stufe 1 — pdf-lib.sh + 4 CLIs + column_tools.py
ocrmypdf_paddle/ Stufe 1 — OCRmyPDF-Engine-Plugin mit PaddleOCR (RapidOCR),
                 von setup.sh über install-paddle.sh installiert
plugin/          Stufe 3 — Obsidian-Plugin „OCR Text Layer“ (TypeScript)
contracts/       CLI-Vertrag zwischen Stufe 1 und dem Plugin (docs/cli-contract.md)
bench/           Stufe-1-Benchmarks (Lesereihenfolge, Textlayer) und Messergebnisse
docs/            Installation, Flag-Referenz, CLI-Vertrag, Plugin,
                 Pläne (stage1-ui, paddle-textlayer), Vault-Integration des Skills
skill/           Claude-Code-Skill (SKILL.md) zum Einbinden in einen Vault
setup.sh         Einmal-Setup (Einstiegstür): Brewfile + venvs + Links + Plugin
uninstall.sh     entfernt, was setup.sh angelegt hat (außer Homebrew-Paketen)
requirements/    Lockfile des ocrmypdf-venvs (ocrmypdf.in → ocrmypdf.lock)
CHANGELOG.md     Änderungen je Version
Brewfile         Systempakete für das Setup (brew bundle)
Makefile         make check / make test-fast — dieselben Schritte wie die CI
```

Die Benchmark-**Seitenbilder** liegen bewusst nicht im Repo: sie sind Scans aus
urheberrechtlich geschütztem Kursmaterial und werden über `VAULT_ROOT` aus dem
eigenen Bestand gelesen. Die unterstützten Befehle stehen in
[bench/README.md](bench/README.md).

### Tests und CI

Ein Befehl prüft alles, was die CI prüft:

```bash
make check      # plugin (tsc, eslint, tests, build, main.js), shellcheck, pytest, OCRmyPDF tests
make test-fast  # fast tests only (pytest -m "not slow" + plugin tests), a few seconds
```

Jeder Pull Request und jeder Push auf `main` startet vier Jobs in
`.github/workflows/ci.yml` (plugin, shell, python, ocrmypdf); jeder ruft ein
`make`-Ziel auf. Wichtig für das Plugin: `plugin/main.js` ist eingecheckt und
muss dem Build aus `src/` entsprechen, sonst wird die CI rot.

### Release

1. Version in `plugin/manifest.json`, `plugin/package.json`,
   `plugin/package-lock.json` und `plugin/versions.json` setzen (ein
   Plugin-Test prüft, dass sie übereinstimmen) und den Eintrag in
   [CHANGELOG.md](CHANGELOG.md) schreiben.
2. Auf GitHub ein Release mit dem Tag `<version>` (ohne `v`) auf `main`
   veröffentlichen, unter 1.0.0 als Pre-Release.
3. `.github/workflows/release.yml` prüft Tag gegen Manifest, baut das Plugin
   und hängt `main.js`, `manifest.json`, `styles.css` und das Zip an.

## Stand

Stufe 1 läuft produktiv über ~1.500 Scanseiten.

Stufe 2 (`pdf2md`, PDF → Markdown) und die Markdown-Begutachtung im Plugin
sind archiviert: Der Git-Tag `pdf2md-archiv` hält den letzten Stand samt
Historie (`git checkout pdf2md-archiv`); ihre Messungen stehen weiter in
[bench/ERGEBNIS.md](bench/ERGEBNIS.md).

Bekannte Grenzen:

- Um 90° gedrehte Seiten werden nicht aufgerichtet
  ([#152](https://github.com/Constmax/obsidian-ocr-pipeline/issues/152)).
- Bei stark gewölbten Spalten können schräge Zeilen innerhalb einer Zeile die
  Reihenfolge tauschen
  ([#246](https://github.com/Constmax/obsidian-ocr-pipeline/issues/246)).
- Der Kopie-Weg der CLIs mit Herunterrechnen kann eine Anmerkung mit
  kaputtem Erscheinungsbild verlieren
  ([#243](https://github.com/Constmax/obsidian-ocr-pipeline/issues/243)); das
  Plugin schreibt nur die Textebene und rechnet nicht herunter.

Offene Fehler, was noch nicht gebaut ist und die Reihenfolge stehen in den
[GitHub-Issues](https://github.com/Constmax/obsidian-ocr-pipeline/issues); die
Architekturentscheidung für das Plugin steht in
[docs/plugin-roadmap.md](docs/plugin-roadmap.md).

## Lizenz

MIT — siehe [LICENSE](LICENSE).
