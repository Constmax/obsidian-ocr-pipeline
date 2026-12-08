# Benchmark tools

The benchmark directory measures Stage 1: the text layer it writes and its
reading order. Copyrighted page images and source PDFs are deliberately
excluded from the repository. The Stage-2 benchmarks (`bench_ocr.py`,
`structure_bench.py`, the regression and footnote scripts) were archived with
pdf2md at the git tag `pdf2md-archiv`.

## Supported entry points

Run these commands from the repository root. Commands that read source PDFs
resolve their paths against `VAULT_ROOT`; when the repository is located
directly inside the vault, the parent directory is detected automatically.

| Command | Purpose | Requires model inference |
| --- | --- | --- |
| `python bench/reading_order.py COMMAND` | Build the hand-checked reading-order truth set and compare Stage-1 workflows on it (`prepare`, `recognize`, `overlay`, `run`, `score`, `ablate`; issues #69, #273) | `recognize` and the Paddle workflows |
| `python bench/stage1_bench.py COMMAND` | Compare Stage-1 engines on the text layer they write (`select`, `prepare`, `run`, `score`; issue #71) | The engines under test |

Example with an explicit vault location:

```bash
VAULT_ROOT=/path/to/vault python bench/reading_order.py prepare
```

`reading_order.py` reads its truth from `bench/reading_order_truth.json`
(source pages and hand-drawn regions, no page text) and writes page images,
recognized lines, overlays and workflow outputs below
`bench/reading-order-lauf/`. `--truth bench/reading_order_holdout.json`
selects the validation pages of issue #87 (`holdout2`–`holdout4` are the later
validation sets of #94, #114 and #124/#125); give each its own `--run-dir`.
`stage1_bench.py` names its source pages in `bench/stage1_cohorts.json`,
writes below `bench/stage1-lauf/` and scores pages with `text_metrics.py`.
Its `select` step reads `bench/bench-lauf/herkunft.json`, which only the
archived `bench_ocr.py` writes; the committed cohorts make it unnecessary for
`prepare`, `run` and `score`.

CI imports every supported entry point without loading the ML model or reading
vault assets. This catches renamed or deleted internal modules while keeping
the smoke check cheap.

## Other scripts

Scripts of finished experiments were removed; git history keeps them
(under `bench/archive/` until PR #174). The direct Apple Vision comparison
(`apple_vision.py`, ERGEBNIS.md addendum 22) compared against Stage 2 and was
archived with it.

Benchmark results and methodology live in [ERGEBNIS.md](ERGEBNIS.md).
