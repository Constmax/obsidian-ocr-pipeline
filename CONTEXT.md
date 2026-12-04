# OCR pipeline

Turns scanned legal study materials into searchable PDFs (Stage 1) and lets the user run that from inside Obsidian (the plugin). Stage 2 (PDF → Markdown) and its review are archived at the git tag `pdf2md-archiv`; their terms are in `CONTEXT.md` there.

## Language

### Stage 1

**OCR text layer**:
The invisible text Stage 1 adds to the user's PDF itself, replacing the file only after all checks pass (#180).
_Avoid_: searchable copy, -ocr.pdf

### Recognition

**Recognized line**:
One line of text an engine read from a source page, with its position in page coordinates and its column where known.
_Avoid_: Zeile, element, span, line list

**Page coordinates**:
Positions measured on the whole source page, as opposed to positions within a column half or a crop.
_Avoid_: absolute coordinates, global coordinates
