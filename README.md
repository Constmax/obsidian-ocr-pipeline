# obsidian-ocr-pipeline

![CI](https://github.com/Constmax/obsidian-ocr-pipeline/actions/workflows/ci.yml/badge.svg)

OCR-Pipeline für gescannte juristische Skripte, Fälle und Klausuren — von der
Ordnerfotografie bis zum durchsuchbaren PDF im Obsidian-Vault.

Entstanden als Werkzeugkasten innerhalb eines Jura-Vaults, hier herausgelöst,
weil es Code ist und in ein Notizen-Repo nicht gehört. Die Bedienung läuft
über ein **Obsidian-Plugin** (Stufe 3), das die installierten CLIs startet —
Architekturentscheidung in [docs/plugin-roadmap.md](docs/plugin-roadmap.md).

## Two Stages

| | Stage 1 — `bin/` | Stage 3 — `plugin/` |
|---|---|---|
| Output | searchable PDF (text layer) | the OCR text layer action inside the vault |
| Engine | Tesseract / Apple Vision / PaddleOCR (via ocrmypdf) | calls Stage 1 |
| State | **stable, in daily use** | usable, in development |
| Runtime | seconds to minutes per file | — |
| Platform | macOS + Linux (Apple engine macOS only) | Obsidian desktop |

Stage 3 is a thin client: the plugin starts the installed CLIs and reads their
output according to the contract in [docs/cli-contract.md](docs/cli-contract.md).

Stufe 2 (`pdf2md`, PDF → Markdown) und die Markdown-Begutachtung im Plugin
sind archiviert: Der Git-Tag `pdf2md-archiv` hält den letzten Stand samt
Historie (`git checkout pdf2md-archiv`).

## Stufe 1 — PDF → durchsuchbares PDF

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

## Stufe 3 — Plugin

`plugin/` ist ein Obsidian-Plugin. Aus dem Vault heraus startet es die
Stufe-1-Aktion **Add OCR text layer**, die die Textebene direkt ins PDF
schreibt: Pfad und Links bleiben gleich, ersetzt wird erst nach allen
Prüfungen und in einem Schritt. Bilder und Anmerkungen bleiben unverändert,
das ersetzte Original landet im Papierkorb, und ein PDF, dessen Seiten alle
schon Text haben, wird abgelehnt. Zweck und Bedienung:
[docs/plugin.md](docs/plugin.md).

## Neuer Laptop — Einmal-Setup

Vier Schritte, dann ist alles einsatzbereit (Stufe 1 und Plugin):

```bash
gh auth login                          # einmalig, Zugriff aufs private Repo
gh repo clone Constmax/obsidian-ocr-pipeline <vault>/obsidian-ocr-pipeline
cd <vault>/obsidian-ocr-pipeline && ./setup.sh
# Obsidian öffnen (Cmd+R) — Plugin ist automatisch aktiv
```

`setup.sh` installiert selbst: Xcode-CLT-Hinweis, Homebrew (falls fehlt),
Systempakete per `brew bundle` (Brewfile), ocrmypdf-venv mit
Apple-Vision-Plugin, `~/bin`-Verknüpfungen inkl. PATH (`.zshrc`) und das
Plugin (Kopie, ohne Node) — und aktiviert es. Idempotent: nach `git pull`
einfach erneut ausführen.

### Bausteine

Die Einzel-Skripte, die `setup.sh` intern zusammenruft — nützlich einzeln nach
einem `git pull`, ausdrücklich **kein paralleler Installationsweg**:

```bash
./install.sh                                # Stufe-1-Symlinks nach ~/bin + Prüfung
VAULT_ROOT=~/JuraExamenVault plugin/install-plugin.sh --enable   # Plugin (Stufe 3)
```

- `install.sh` verlinkt `pdf-auto`, `pdf-combine`, `pdf-workflow`,
  `reprocess-raw` nach `~/bin` und prüft die Abhängigkeiten.
- `plugin/install-plugin.sh` kopiert `main.js`, `manifest.json` und
  `styles.css` nach `$VAULT_ROOT/.obsidian/plugins/<id>/` — die ID steht nur in
  `plugin/manifest.json` (ohne Build, kein Node nötig; `--build` baut aus `src/`
  auf der Dev-Maschine). `--enable` trägt das Plugin in
  `community-plugins.json` ein und schaltet die alte ID `ocr-vorschau` ab.
  Kopie ist Default (Symlinks verlieren in iCloud Dateien), `--symlink` bleibt
  als Dev-Opt-in.

Systempakete installiert `setup.sh` über das `brew bundle` aus dem
[Brewfile](Brewfile). `ocrmypdf` steht dort bewusst **nicht**: der brew-Build
hat auf macOS den pyexpat-Bug — ocrmypdf kommt deshalb aus einem eigenen
Python-3.12-venv (`~/.venvs/ocrmypdf`, via uv). `poppler` (pdfinfo,
pdftotext) gehört dagegen dazu. Troubleshooting:
[docs/installation.md](docs/installation.md).

### venvs

Stufe 1 läuft im venv `~/.venvs/ocrmypdf` (Python 3.12, via uv). Diese Stelle
benennt die Konvention; überschreibbar via `VENV_ROOT=<pfad> ./setup.sh`.
`bin/pdf-lib.sh` und `bin/reprocess-raw.sh` leiten ihre Kandidaten-Pfade
daraus ab. Ein altes `~/.venvs/mlxocr` (Stufe 2) wird nicht mehr gebraucht.

## Verwendung

```bash
# Ordner mit Scans batch-verarbeiten, Originale archivieren
pdf-auto ~/scans --cleanup --engine tesseract

# Zweispaltiges Skript sauber durch die Pipeline
pdf-combine ~/scans/skript skript-arbeitsrecht --split-columns

# Bestehende Datei neu verarbeiten, nur bei bestandenem Gate überschreiben
reprocess-raw "raw/StR/Rep-Faelle/fall-01.pdf" --force-ocr --split-columns
```

Komplette Flag-Referenz: [docs/scripts-detail.md](docs/scripts-detail.md).

## OCR-Engine wählen (Stufe 1)

| Situation | Engine | Grund |
|---|---|---|
| Fließtext, Urteile, saubere Scans | `apple` | schnell, exzellente Umlaute |
| Zweispaltiges Layout (Hemmer, Kaiser) | `tesseract` + `--split-columns` | Vision verliert die Spaltenstruktur |
| Handschriftliche Notizen | `apple` | Vision liest Handschrift, Tesseract nicht |
| Tabellen mit Gitternetz | `tesseract` | PSM 1 erkennt Zellstruktur besser |

## Repo-Aufbau

```
bin/             Stufe 1 — pdf-lib.sh + 4 CLIs + column_tools.py
ocrmypdf_paddle/ Stufe 1 — OCRmyPDF-Engine-Plugin mit PaddleOCR (RapidOCR),
                 von setup.sh über install-paddle.sh installiert
plugin/          Stufe 3 — Obsidian-Plugin „OCR Text Layer“ (TypeScript)
contracts/       CLI-Vertrag zwischen Stufe 1 und dem Plugin (docs/cli-contract.md)
bench/           Stufe-1-Benchmarks (Lesereihenfolge, Textlayer) und Messergebnisse
docs/            Installation, Flag-Referenz, CLI-Vertrag, Plugin-Ansicht,
                 Pläne (stage1-ui, paddle-textlayer), Vault-Integration des Skills
skill/           Claude-Code-Skill (SKILL.md) zum Einbinden in einen Vault
setup.sh         Einmal-Setup (Einstiegstür): Brewfile + venvs + Links + Plugin
Brewfile         Systempakete für das Setup (brew bundle)
Makefile         make check / make test-fast — dieselben Schritte wie die CI
```

Die Benchmark-**Seitenbilder** liegen bewusst nicht im Repo: sie sind Scans aus
urheberrechtlich geschütztem Kursmaterial und werden über `VAULT_ROOT` aus dem
eigenen Bestand gelesen. Die unterstützten Befehle stehen in
[bench/README.md](bench/README.md).

## CI

One command checks everything CI checks:

```bash
make check      # plugin (tsc, eslint, tests, build, main.js), shellcheck, pytest, OCRmyPDF tests
make test-fast  # fast tests only (pytest -m "not slow" + plugin tests), a few seconds
```

Every pull request and every push to `main` runs four jobs in
`.github/workflows/ci.yml`; each calls one `make` target, and CI only installs
the tools. Feature branches run through their PR — an unrestricted `push`
would start every job twice.

- **plugin** (`make plugin`) — `npm ci`, tsc, eslint, tests, build and the
  core check: `main.js` must be versioned *and* match the build from `src/`.
  A PR that changes `src/` without rebuilding turns red, as does one that
  removes `main.js` from version control.
- **shell** (`make shellcheck`) — shellcheck (pinned version) over all
  tracked shell scripts (`setup.sh`, `install.sh`, `bin/*.sh`,
  `plugin/install-plugin.sh`).
- **python** (`make test-py`) — `pytest bin/test`: Stage 1 with stubbed
  tools, including its side of the CLI contract; plus the benchmark tests
  (reading order, entry-point imports, text metrics).
- **ocrmypdf** (`make test-ocrmypdf`) — with the pinned ocrmypdf 17.8.0: the
  hOCR text-layer order and the PaddleOCR engine plugin
  (`ocrmypdf_paddle/test`, without RapidOCR or models). Locally `make` uses
  `~/.venvs/ocrmypdf` once pytest is installed there; otherwise these tests
  are skipped.

## Stand

Stufe 1 läuft produktiv über ~1.500 Scanseiten. Stufe 2 ist archiviert
(Tag `pdf2md-archiv`); ihre Messungen stehen weiter in
[bench/ERGEBNIS.md](bench/ERGEBNIS.md).

Offene Fehler, was noch nicht gebaut ist und die Reihenfolge stehen in den
[GitHub-Issues](https://github.com/Constmax/obsidian-ocr-pipeline/issues); die
Architekturentscheidung für das Plugin steht in
[docs/plugin-roadmap.md](docs/plugin-roadmap.md).

## Lizenz

MIT — siehe [LICENSE](LICENSE).
