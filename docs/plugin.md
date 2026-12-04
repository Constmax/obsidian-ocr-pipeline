# Obsidian plugin: OCR Text Layer

The plugin offers two actions: **Add OCR text layer** adds an invisible,
searchable text layer to a scanned PDF in the vault, in place, and **Add OCR
text layer to a copy** does the same to a new copy and leaves the original
unchanged. Plugin id `ocr-text-layer`, name "OCR Text Layer"; the code is in
`plugin/`.

Until #260 the plugin was "OCR Preview" (id `ocr-preview`) with a three-column
review view for Stage-2 previews. That view left with pdf2md (archived under
the tag `pdf2md-archiv`). A vault that had the old plugin keeps its folder
`.obsidian/plugins/ocr-preview/`: disable and delete it there, then enable
"OCR Text Layer". The OCR engine has to be chosen again, and a hotkey bound
to the old command (`ocr-preview:create-searchable-copy`) has to be bound to
the new one; everything else the old plugin saved belonged to the review
view.

## The action

- **PDF file menu:** "Add OCR text layer" and "Add OCR text layer to a copy"
  on every PDF.
- **Command palette:** "OCR Text Layer: Add text layer to PDF" (command id
  `add-text-layer`) and "OCR Text Layer: Add text layer to a copy of a PDF"
  (`add-text-layer-to-copy`) ask for a PDF from the vault, then run the same
  action.

Only PDFs are offered: `reprocess-raw` takes PDF input only (#100). One run at
a time; a second request shows a notice instead.

It adds the text layer to the PDF itself with `reprocess-raw --in-place`
(#180), so the path and every link stay the same. In-place adds only the text
layer: no downscaling, MediaBox fix, rotation, deskew, optimization or column
split, so images and annotations stay as they were. A PDF whose pages all have
text is refused. The CLI replaces the file only after all checks passed, in
one rename; failure, cancellation or a PDF changed during the run leave it
unchanged and write nothing else.

Every run can be undone: the plugin passes `--keep-original
.ocr-originals/<timestamp>/<file name>`, the CLI keeps the replaced file there
(a hard link, or a copy), and after success the plugin moves it to the system
trash, or to the vault's `.trash` when the system trash is unavailable. The
success notice says so. If neither works, the notice names the path where the
original stays. Afterwards the empty run folder is removed. Without a run
folder the action does not start.

**Add OCR text layer to a copy** runs `reprocess-raw <pdf> --output <copy>
--text-only` instead. The copy
gets the same treatment as in-place (text layer only, a PDF whose pages all
have text is refused, the B5 gate), but the original is never written and
nothing goes to the trash. The copy is `<name>-ocr.pdf`, next to the original
or in the copy folder (setting **Copy location**); when that name is taken, the next free one
(`<name>-ocr 2.pdf`, …), so an existing file is never overwritten. The copy
folder is created when it is missing; if that fails, the action does not
start. On failure or cancellation no copy is written. The success notice names
the copy.

**Progress:** a persistent notice with **Hide** and **Cancel** follows the run,
and the status bar (bottom right) shows it too until the run ends. The run has
no page count. **Hide** (or a click on the notice) only removes the notice; a
click on the status-bar item brings it back, with **Cancel** unless the run is
already being cancelled. Cancel stops `reprocess-raw` with its whole process
group, so OCRmyPDF and its children end too.

**Page exemptions:** when the B5 gate reports pages with fewer than 50
characters, the notice offers **Run with page exemptions…**. The dialog shows
the short pages, prefilled with this run's exemptions plus the new pages, and
reruns with `--allow-pages <list>` only after the user confirms. The rerun
is the same action as the first run: it replaces the original or makes a
copy. Every page not
in the list is still checked. There is no way to skip the check for the whole
document.

**Failures** name the CLI's reason (its `❌` line). A missing `reprocess-raw`
links to `docs/installation.md`. Notices start with `OCR Text Layer:`.

## Settings

One tab, desktop only; Obsidian on mobile shows a desktop-only notice instead.

- **OCR engine:** Automatic, Apple Vision, Tesseract, Apple Vision + RapidOCR
  (Paddle fast), which reads with Apple Vision and re-reads citation lines
  with RapidOCR. Default Automatic, which uses Paddle fast when it is ready,
  then Apple Vision, then Tesseract (#198). `parseOcrSettings()` in
  `src/ocr-settings.ts` validates it on load: data from before this setting and
  an engine this version does not know fall back to Automatic.
- **Copy location:** where *Add OCR text layer to a copy* saves the copy: Next
  to the original (default) or In the copy folder. An unknown stored value
  falls back to Next to the original.
- **Copy folder** (shown with In the copy folder): a vault path, default
  `OCR copies`. While typing, the field suggests the vault's visible folders
  whose path contains the text (path prefix matches first); a new path is
  allowed too. Outer slashes, empty and `.` segments are dropped; an empty
  path, a backslash, a `..` segment or a hidden segment (`.name`, which
  Obsidian does not show) is not saved (on load it falls back to the default).
- **Installation → Check installation:** names where `reprocess-raw` was found
  (`~/bin`, `/usr/local/bin`, then `PATH`) and runs `reprocess-raw
  --check-engine` for the chosen engine on the button.

PaddleOCR (#73) runs as `--engine paddle --paddle-mode fast` and appears in the
list only after `reprocess-raw --check-engine` passes on this machine (the
settings tab runs it each time it opens); otherwise the setting names the
reason. A stored PaddleOCR is checked again before every run: when it is not
usable (another Mac, a removed venv), the run uses Automatic and a notice says
why. The benchmark in #71 retained it (`bench/ERGEBNIS.md`, Nachtrag 26).
PaddleOCR reads whole pages and keeps two-column pages in reading order (#153).

The column split and Maximum scan resolution (#201) settings were removed with
#180: both would re-render the pages with Ghostscript. The CLI keeps both flags
for shell use.

**minAppVersion 1.11.0**: the settings tab builds its groups with
`SettingGroup` (Obsidian 1.11).

## Testing

`cd plugin` — `npm run check` (tsc), `npm run lint` (eslint with
`eslint-plugin-obsidianmd`), `npm test` (plain `node --test`, without
Obsidian), `npm run build`.

### Vault smoke test

1. `VAULT_ROOT=<vault> plugin/install-plugin.sh --enable`, reload Obsidian.
2. Settings → OCR Text Layer → **Check** → the chosen engine reads "ready".
3. Right-click a scanned PDF → **Add OCR text layer** → the notice and the
   status bar show the run. **Hide** → the run continues; click the
   status-bar item → the notice is back with **Cancel**.
4. At the end the notice says the original is in the trash; the PDF keeps its
   path and its text is now selectable and searchable.
5. Command palette → **OCR Text Layer: Add text layer to PDF** → the PDF search opens; pick a PDF
   that already has text everywhere → the run is refused and the PDF is
   unchanged.
6. Start a run and **Cancel** → the notice says the PDF is unchanged.
7. Right-click a scanned PDF → **Add OCR text layer to a copy** →
   `<name>-ocr.pdf` appears beside it with selectable text, the original is
   unchanged. Run it again → `<name>-ocr 2.pdf`.
8. Settings → **Copy location** → In the copy folder → type part of an
   existing folder name → the field suggests matching folders; pick one. Then
   set a folder that does not exist yet → the copy action creates it and puts the copy there.
