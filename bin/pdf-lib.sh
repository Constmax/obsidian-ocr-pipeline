#!/bin/bash
# ============================================================
# pdf-lib.sh — the OCR step of reprocess-raw
# ============================================================
# Sourced by reprocess-raw.sh:
#   SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
#   source "$SCRIPT_DIR/pdf-lib.sh"
#
# Provides:
#   - Defaults & option parsing (--engine, --paddle-mode, --jobs,
#     --no-quality-gate)
#   - Dependency + engine detection, `--check-engine`
#   - OCR args construction: a text layer only, pages kept as they are
#   - Post-OCR quality gate with the engine fallback
#   - ocr_text_layer: one PDF in, the same PDF with a text layer out
# ============================================================

# ── Defaults ────────────────────────────────────────────────
DEFAULT_JOBS=2
MAX_IMAGE_MPIXELS=400    # ocrmypdf --max-image-mpixels (Default 250): pixel-sized pages are not refitted

# ── Global state (set by callers or detect_*) ───────────────
APPLE_AVAILABLE=false
PADDLE_AVAILABLE=false
PADDLE_PROBLEM=""         # why an installed PaddleOCR cannot run (set by detect_paddle_ocr)
RESOLVED_ENGINE=""        # apple|tesseract|paddle — the one engine state (set by resolve_engine)
ENGINE_DESC=""            # RESOLVED_ENGINE for humans, e.g. "Apple Vision (auto)"
OCR_RESULT_DESC=""        # Engine behind the last OCR result, with fallback (set by ocr_with_retry)
OCR_GATE_FAILED=false     # true when an attempt of ocr_with_retry produced a result that failed the gate
QUALITY_FAIL_REASON=""    # Metric the last quality_check failed on (set by quality_check)
ENGINE="auto"             # --engine flag
PADDLE_MODE=""            # --paddle-mode flag (accurate|fast; only with --engine paddle); `auto` sets fast
JOBS=$DEFAULT_JOBS
JOBS_SET=false            # true once --jobs was given (even with the default value)
NO_QUALITY_GATE=false     # --no-quality-gate flag
# The gate's floor for characters per page on average. The B5 gate of
# reprocess-raw checks every page, so the average only has to catch a result
# with (next to) no text: slide decks stay far under 200 (#218).
MIN_AVERAGE_CHARS=1

# ════════════════════════════════════════════════════════════
#  OPTION PARSING
# ════════════════════════════════════════════════════════════

# usage_error <message>
# Prints a one-line usage error to stderr and exits 1.
usage_error() {
    echo "❌ $1" >&2
    echo "   Run $(basename "$0") without arguments for usage." >&2
    exit 1
}

# require_option_value "$@"
# Exits with a usage error unless option $1 is followed by a value.
require_option_value() {
    if [ $# -lt 2 ] || [ -z "$2" ] || [ "${2#--}" != "$2" ]; then
        usage_error "$1 needs a value"
    fi
}

# parse_common_option "$@"
# Parses an OCR option at $1, validates its value and sets OPTION_SHIFT to the
# number of arguments consumed. Any other option is a usage error, so call
# this from the CLI's fallback case branch:
#   *) parse_common_option "$@"; shift "$OPTION_SHIFT" ;;
# ENGINE and OPTION_SHIFT are read by reprocess-raw, which shellcheck does
# not see from here.
# shellcheck disable=SC2034
parse_common_option() {
    OPTION_SHIFT=1
    case "$1" in
        --engine)
            require_option_value "$@"
            case "$2" in
                auto|apple|tesseract|paddle) ENGINE="$2" ;;
                *) usage_error "--engine must be 'auto', 'apple', 'tesseract', or 'paddle', got '$2'" ;;
            esac
            OPTION_SHIFT=2 ;;
        --paddle-mode)
            require_option_value "$@"
            case "$2" in
                accurate|fast) PADDLE_MODE="$2" ;;
                *) usage_error "--paddle-mode must be 'accurate' or 'fast', got '$2'" ;;
            esac
            OPTION_SHIFT=2 ;;
        --jobs)
            require_option_value "$@"
            case "$2" in
                *[!0-9]*) usage_error "--jobs must be a positive whole number, got '$2'" ;;
            esac
            if [ $((10#$2)) -lt 1 ]; then
                usage_error "--jobs must be a positive whole number, got '$2'"
            fi
            JOBS=$((10#$2)); JOBS_SET=true
            OPTION_SHIFT=2 ;;
        --no-quality-gate)   NO_QUALITY_GATE=true ;;
        *) usage_error "Unknown option: $1" ;;
    esac
}

# ════════════════════════════════════════════════════════════
#  DETECTION FUNCTIONS
# ════════════════════════════════════════════════════════════

# check_deps <tool1> <tool2> ...
# Verifies required tools exist; exits with message if not.
check_deps() {
    local missing=()
    for cmd in "$@"; do
        command -v "$cmd" >/dev/null 2>&1 || missing+=("$cmd")
    done
    if [ ${#missing[@]} -gt 0 ]; then
        echo "❌ Missing tools: ${missing[*]}" >&2
        return 1
    fi
    return 0
}

# check_ocr_tools
# check_deps for a run: OCRmyPDF 17.8 needs tesseract with every engine
# plugin, Apple Vision and PaddleOCR too (#217).
check_ocr_tools() {
    check_deps ocrmypdf qpdf gs pdftotext tesseract && return 0
    if ! command -v tesseract >/dev/null 2>&1; then
        echo "   OCRmyPDF needs tesseract with every engine: ./setup.sh (brew install tesseract)" >&2
    fi
    return 1
}

# find_pikepdf_python
# Prints the Python that imports pikepdf (for verify_pages.py): the ocrmypdf
# venv's, else python3. Returns 1 when neither does.
find_pikepdf_python() {
    local candidate
    for candidate in "${VENV_ROOT:-$HOME/.venvs}/ocrmypdf/bin/python3" "python3"; do
        if "$candidate" -c "import pikepdf" 2>/dev/null; then
            echo "$candidate"
            return 0
        fi
    done
    return 1
}

# detect_apple_ocr
# Sets APPLE_AVAILABLE=true if the Apple Vision plugin is usable.
detect_apple_ocr() {
    APPLE_AVAILABLE=false
    if ocrmypdf --plugin ocrmypdf_appleocr --help >/dev/null 2>&1; then
        APPLE_AVAILABLE=true
    fi
}

# detect_paddle_ocr
# Sets PADDLE_AVAILABLE=true if the PaddleOCR engine plugin (ocrmypdf_paddle)
# loads and `--paddle-check` reports its runtime, models and (fast mode)
# Apple Vision ready for PADDLE_MODE. A plugin that loads but is not ready
# leaves the reason in PADDLE_PROBLEM, so a run fails before OCR instead of
# quietly falling back to another engine (issue #73).
detect_paddle_ocr() {
    PADDLE_AVAILABLE=false
    PADDLE_PROBLEM=""
    if ! ocrmypdf --plugin ocrmypdf_paddle --help >/dev/null 2>&1; then
        return 0
    fi
    local rc=0
    PADDLE_PROBLEM="$(ocrmypdf --plugin ocrmypdf_paddle \
        --paddle-check "${PADDLE_MODE:-fast}" 2>&1 >/dev/null)" || rc=$?
    case "$rc" in
        0) PADDLE_AVAILABLE=true; PADDLE_PROBLEM="" ;;
        # argparse: an ocrmypdf_paddle from before --paddle-check.
        2) PADDLE_PROBLEM="The ocrmypdf_paddle that ocrmypdf loads is too old for this pipeline (no --paddle-check).
   Update it: git pull in the checkout of an editable install, or pip install <repo>/ocrmypdf_paddle (docs/installation.md)" ;;
        *) [ -n "$PADDLE_PROBLEM" ] || PADDLE_PROBLEM="PaddleOCR engine readiness check failed" ;;
    esac
    return 0
}

# probe_auto_paddle
# Under `auto`, probes PaddleOCR in fast mode, the mode the Stage-1 benchmark
# retained (#71, #198).
probe_auto_paddle() {
    PADDLE_MODE=fast
    detect_paddle_ocr
    if [ -n "$PADDLE_PROBLEM" ]; then
        echo "⚠️  PaddleOCR fast is not ready, so auto passes over it: $PADDLE_PROBLEM" >&2
    fi
    return 0
}

# engine_label <apple|tesseract|paddle>
# Prints the engine's name for messages and summaries.
engine_label() {
    case "$1" in
        apple)     echo "Apple Vision" ;;
        tesseract) echo "Tesseract" ;;
        paddle)    echo "PaddleOCR ${PADDLE_MODE:-fast}" ;;
    esac
}

# resolve_engine <auto|apple|tesseract|paddle>
# The single source of truth for the engine (issue #70): sets
# RESOLVED_ENGINE (apple|tesseract|paddle) and ENGINE_DESC. `auto` prefers
# PaddleOCR fast when probe_auto_paddle found it ready, then Apple Vision,
# then Tesseract. Returns 1 if the requested engine is not installed.
# ENGINE_DESC is read by the CLIs — usage is not seen by shellcheck here.
# shellcheck disable=SC2034
resolve_engine() {
    local engine="${1:-auto}"
    case "$engine" in
        auto)
            if [ "$PADDLE_AVAILABLE" = true ]; then
                RESOLVED_ENGINE=paddle
                ENGINE_DESC="$(engine_label paddle) (auto)"
            elif [ "$APPLE_AVAILABLE" = true ]; then
                RESOLVED_ENGINE=apple
                ENGINE_DESC="Apple Vision (auto)"
            else
                RESOLVED_ENGINE=tesseract
                ENGINE_DESC="Tesseract (auto-fallback)"
            fi ;;
        apple)
            if [ "$APPLE_AVAILABLE" != true ]; then
                echo "❌ Apple Vision plugin not installed." >&2
                echo "   Install: pip install ocrmypdf-appleocr" >&2
                return 1
            fi
            RESOLVED_ENGINE=apple
            ENGINE_DESC="Apple Vision (manual)" ;;
        tesseract)
            RESOLVED_ENGINE=tesseract
            ENGINE_DESC="Tesseract (manual)" ;;
        paddle)
            if [ -n "$PADDLE_PROBLEM" ]; then
                echo "❌ $PADDLE_PROBLEM" >&2
                return 1
            fi
            if [ "$PADDLE_AVAILABLE" != true ]; then
                echo "❌ PaddleOCR engine plugin not installed (ocrmypdf_paddle)." >&2
                echo "   Put its venv first on PATH, or PYTHONPATH=<repo>/ocrmypdf_paddle/src: docs/installation.md" >&2
                return 1
            fi
            RESOLVED_ENGINE=paddle
            ENGINE_DESC="$(engine_label paddle) (manual)" ;;
        *)
            echo "❌ --engine must be 'auto', 'apple', 'tesseract', or 'paddle'" >&2
            return 1 ;;
    esac
    return 0
}

# fallback_engine <apple|tesseract|paddle>
# Prints the engine the quality gate switches to after <engine> failed:
# Apple Vision → Tesseract, Tesseract → Apple Vision, PaddleOCR → Apple
# Vision or, without it, Tesseract (ocr_with_retry adds Tesseract after Apple
# Vision for PaddleOCR). Prints nothing if that is not installed.
fallback_engine() {
    case "$1" in
        apple) echo tesseract ;;
        tesseract)
            if [ "$APPLE_AVAILABLE" = true ]; then echo apple; fi ;;
        paddle)
            if [ "$APPLE_AVAILABLE" = true ]; then echo apple; else echo tesseract; fi ;;
    esac
    return 0
}

# detect_safe_jobs
# Sets JOBS based on available RAM to prevent OOM on low-memory machines.
# Called by lib_init when --jobs did not choose JOBS. macOS answers
# `sysctl -n hw.memsize`; Linux has no such key and reads /proc/meminfo.
detect_safe_jobs() {
    local ram_gb meminfo="${PDF_LIB_MEMINFO:-/proc/meminfo}"
    ram_gb=$(sysctl -n hw.memsize 2>/dev/null | awk '{print int($1/1073741824)}' || true)
    if [ -z "$ram_gb" ] && [ -r "$meminfo" ]; then
        ram_gb=$(awk '/^MemTotal:/ {print int($2/1048576)}' "$meminfo")
    fi
    if [ -z "$ram_gb" ] || [ "$ram_gb" -le 8 ]; then
        JOBS=1    # 8 GB: serial OCR — avoids swap thrashing
    elif [ "$ram_gb" -le 16 ]; then
        JOBS=2
    else
        JOBS=4
    fi
}

# ════════════════════════════════════════════════════════════
#  OCR EXECUTION
# ════════════════════════════════════════════════════════════

# build_ocr_args <output_var_name> [--engine E]
# Builds the ocrmypdf argument array for engine E (default RESOLVED_ENGINE):
# a text layer only. --skip-text keeps pages that already carry text as they
# are, no --rotate-pages or --deskew keeps every page image and /Rotate
# (#180), --optimize 0 leaves the images alone.
# Sets the variable named by $1 to the array of arguments.
build_ocr_args() {
    local outvar="$1"; shift
    local engine="$RESOLVED_ENGINE"
    while [ $# -gt 0 ]; do
        case "$1" in
            --engine) engine="$2"; shift 2 ;;
            *) shift ;;
        esac
    done

    # PaddleOCR runs one OCR job: parallel workers each load the models.
    local jobs="$JOBS"
    [ "$engine" = paddle ] && jobs=1
    # --output-type pdf: the default PDF/A conversion runs Ghostscript over
    # the whole file, which drops annotations and splits an existing text
    # layer into one font per glyph (#210).
    local args=(
        -l deu
        --skip-text
        --output-type pdf
        --optimize 0
        --jobs "$jobs"
        --max-image-mpixels "$MAX_IMAGE_MPIXELS"
    )

    case "$engine" in
        apple)
            # appleocr_no_boxes.py drops the red line boxes appleocr draws (#209).
            args=(--plugin ocrmypdf_appleocr --plugin "$SCRIPT_DIR/appleocr_no_boxes.py" "${args[@]}") ;;
        paddle)
            args=(--plugin ocrmypdf_paddle --paddle-mode "${PADDLE_MODE:-fast}" "${args[@]}") ;;
        tesseract)
            args+=(--tesseract-pagesegmode 1) ;;
    esac

    # Indirect assignment: set the caller's variable (%q keeps paths with spaces whole)
    printf -v "$outvar" '%q ' "${args[@]}"
    eval "$outvar=(${!outvar})"
}

# run_ocr <input.pdf> <output.pdf> <ocr-args-array-name>
# Runs ocrmypdf with the given arguments.
# The array is passed by name for bash 3.2 compatibility.
# --max-image-mpixels is baked into the args by build_ocr_args.
# Returns 0 on success, non-zero on failure.
run_ocr() {
    local input="$1" output="$2" array_name="$3"
    eval ocrmypdf "\"\${${array_name}[@]}\"" "\"\$input\"" "\"\$output\""
}

# ════════════════════════════════════════════════════════════
#  QUALITY GATE (Post-OCR)
# ════════════════════════════════════════════════════════════

# quality_check <pdf>
# Checks OCR quality of a PDF. Exits 0 if OK, 1 if garbage, with
# QUALITY_FAIL_REASON set to the failed metric.
# Metrics:
#   1. chars/page on average ≥ MIN_AVERAGE_CHARS (1)
#   2. garbage_score < 0.40 (column-mixing / symbol corruption)
quality_check() {
    local pdf="$1" threshold="$MIN_AVERAGE_CHARS"
    local text chars pages chars_per_page

    # -raw: stream order, the reading order the engine wrote, not Poppler's
    # reconstructed one. The garbage heuristic below is per-word and
    # order-independent either way.
    text=$(pdftotext -raw "$pdf" - 2>/dev/null || true)
    # pdftotext ends every page in a form feed, an empty page too: not text.
    chars=$(printf '%s' "$text" | tr -d '\f' | wc -c | tr -d ' ')
    pages=$(pdfinfo "$pdf" 2>/dev/null | awk '/^Pages:/ {print $2}')

    if [ -z "$pages" ] || [ "$pages" -eq 0 ]; then
        echo "   🔍 Quality: Cannot determine page count → evaluated as OK"
        return 0
    fi

    chars_per_page=$((chars / pages))

    # ── Metric 1: raw character density ──
    if [ "$chars_per_page" -lt "$threshold" ]; then
        echo "   🗑️  Quality-FAIL: Only $chars_per_page chars/page (min: $threshold)"
        QUALITY_FAIL_REASON="only $chars_per_page characters per page (min: $threshold)"
        return 1
    fi
    echo "   📊 Quality: $chars_per_page chars/page ✓"

    # ── Metric 2: garbage heuristic ──
    _garbage_heuristic "$text" "$pdf"
}

# _garbage_heuristic <text> <pdf_path>
# Internal: computes a garbage score from extracted text.
# Returns 0 (OK) or 1 (garbage detected).
_garbage_heuristic() {
    local text="$1" pdf="$2"

    # Word-shape analysis (isolated fragments, Binnengroßbuchstaben,
    # digit/alpha mixing) runs entirely in Python, not bash: bash's
    # `[[ =~ ]]` bracket expressions with German umlauts (ä/ö/ü/ß) are
    # unreliable — verified empirically, "für" (no uppercase at all)
    # false-matched `[a-zäöüß][A-ZÄÖÜ]` even under LC_ALL=C (likely a
    # multi-byte-UTF-8 handling issue in bash's regex engine). This
    # silently inflated the garbage score specifically on umlaut-heavy
    # legal German (Verwaltungsrecht vocabulary especially: "für",
    # "Behörde", "gemäß", "Zuverlässigkeit", "Verhältnismäßigkeit", ...),
    # causing false quality-gate failures unrelated to actual OCR quality
    # — confirmed: 417 of 529 "mixed-case" hits on one such document had
    # no uppercase letter at all. Python's per-character .islower()/
    # .isupper() are Unicode-correct with no locale dependency.
    local stats total_words isolated mixed_case digit_alpha
    stats=$(printf '%s' "$text" | python3 -c '
import sys

words = [w for w in sys.stdin.read().split() if any(c.isalpha() for c in w)]
total = len(words)
isolated = mixed_case = digit_alpha = 0
for w in words:
    if len(w) <= 2:
        isolated += 1
    if any(a.islower() and b.isupper() for a, b in zip(w, w[1:])):
        mixed_case += 1
    if any(c.isdigit() for c in w) and any(c.isalpha() for c in w):
        digit_alpha += 1
print(total, isolated, mixed_case, digit_alpha)
' 2>/dev/null)

    read -r total_words isolated mixed_case digit_alpha <<< "$stats"

    if [ -z "$total_words" ] || [ "$total_words" -lt 50 ]; then
        # Too few words to compute reliable stats — defer to metric 1
        # (and to reprocess-raw's per-page B5 gate)
        return 0
    fi

    # Compute ratios
    local isolated_r mixed_r digit_r garbage_score
    isolated_r=$(python3 -c "print(round($isolated / $total_words, 3))" 2>/dev/null || echo "0")
    mixed_r=$(python3 -c "print(round($mixed_case / $total_words, 3))" 2>/dev/null || echo "0")
    digit_r=$(python3 -c "print(round($digit_alpha / $total_words, 3))" 2>/dev/null || echo "0")
    garbage_score=$(python3 -c "print(round(($isolated + $mixed_case * 3 + $digit_alpha * 2) / $total_words, 3))" 2>/dev/null || echo "0")

    echo "   🔬 Garbage Score: $garbage_score (iso=$isolated_r mixed=$mixed_r digit=$digit_r | $total_words words)"

    # Threshold: garbage_score > 0.40 → likely corrupted
    # Set at 0.40 (not lower) to tolerate minor OCR errors in older Hemmer scans.
    # iso-ratio > 0.40 is still caught below as column-mixing (separate check).
    if [ "$(python3 -c "print(1 if $garbage_score > 0.40 else 0)")" = "1" ]; then
        echo "   🗑️  Quality-FAIL: Garbage score $garbage_score > 0.40"
        QUALITY_FAIL_REASON="garbage score $garbage_score (max: 0.40)"
        return 1
    fi

    # Special case: extremely high isolated-char ratio (>40 %) → guaranteed column mixing
    if [ "$(python3 -c "print(1 if $isolated_r > 0.40 else 0)")" = "1" ]; then
        echo "   🗑️  Quality-FAIL: Column mixing detected (iso=$isolated_r)"
        QUALITY_FAIL_REASON="columns mixed (short-word ratio $isolated_r, max: 0.40)"
        return 1
    fi

    echo "   ✅ Quality gate passed"
    return 0
}

# _ocr_attempt <input.pdf> <output.pdf> <args_array_name>
# Internal: one OCR run plus the quality gate. Returns 0 if <output.pdf>
# passed; otherwise 1 with OCR_FAIL_REASON set, and OCR_GATE_FAILED when the
# run produced a result that failed the gate.
_ocr_attempt() {
    local input="$1" output="$2" args_name="$3"
    if ! run_ocr "$input" "$output" "$args_name"; then
        echo "   ❌ OCR failed"
        rm -f "$output"
        OCR_FAIL_REASON="OCR failed"
        return 1
    fi
    if quality_check "$output"; then
        return 0
    fi
    OCR_FAIL_REASON="quality gate failed"
    OCR_GATE_FAILED=true
    return 1
}

# ocr_with_retry <pre_ocr.pdf> <output.pdf> <args_array_name> <scratch_dir>
# Runs OCR with RESOLVED_ENGINE, checks quality and walks the fallback
# matrix on failure (issue #70):
#   Apple Vision → Tesseract
#   Tesseract    → Apple Vision
#   PaddleOCR    → Apple Vision → Tesseract (Tesseract alone without Apple
#                  Vision)
# Every attempt reads <pre_ocr.pdf> with --skip-text, never an earlier
# result, so there is no earlier text layer to clear (#215). Every switch is
# printed on stderr with its reason. Sets OCR_RESULT_DESC for the summary.
# <args_array_name> is passed by name (bash 3.2).
# Returns 0 and writes <output.pdf> if an attempt passes the gate, otherwise
# returns 1 and writes nothing. OCR_GATE_FAILED tells whether any attempt
# produced a result (QUALITY_FAIL_REASON: why the last one failed the gate)
# or every run failed.
#
# Scratch files are placed in <scratch_dir> (the caller removes it) rather
# than next to $output — otherwise an interrupted run can leave a
# "<output>.tmp_qc.pdf" behind in the vault.
ocr_with_retry() {
    local input="$1" output="$2" args_name="$3" scratch_dir="$4"
    local ocr_tmp="$scratch_dir/ocr_retry_tmp_qc.pdf"
    local engine="$RESOLVED_ENGINE" status=1
    OCR_RESULT_DESC="$ENGINE_DESC"
    OCR_FAIL_REASON=""
    OCR_GATE_FAILED=false
    QUALITY_FAIL_REASON=""

    echo "   🔤 OCR (attempt 1): $ENGINE_DESC"
    if _ocr_attempt "$input" "$ocr_tmp" "$args_name"; then
        status=0
    else
        local fallback from to
        fallback=$(fallback_engine "$engine")
        from=$(engine_label "$engine")
        if [ -z "$fallback" ]; then
            echo "   ⚠️  No fallback engine: Apple Vision is not installed" >&2
        else
            to=$(engine_label "$fallback")
            echo "   🔄 Fallback: $from → $to ($OCR_FAIL_REASON)" >&2
            OCR_RESULT_DESC="$to (fallback from $from: $OCR_FAIL_REASON)"
            # retry_args is passed by name to build_ocr_args/run_ocr
            # (pass-by-name, bash 3.2) — usage is not seen by shellcheck.
            # shellcheck disable=SC2034
            local retry_args=()
            build_ocr_args retry_args --engine "$fallback"
            if _ocr_attempt "$input" "$ocr_tmp" retry_args; then
                status=0
            # PaddleOCR fast reads with Apple Vision too, so its chain ends on
            # Tesseract, whole pages as well (#198).
            elif [ "$engine" = paddle ] && [ "$fallback" = apple ]; then
                to=$(engine_label tesseract)
                echo "   🔄 Fallback: $(engine_label apple) → $to ($OCR_FAIL_REASON)" >&2
                OCR_RESULT_DESC="$to (fallback from $from: $OCR_FAIL_REASON)"
                build_ocr_args retry_args --engine tesseract
                if _ocr_attempt "$input" "$ocr_tmp" retry_args; then
                    status=0
                fi
            fi
        fi
    fi

    [ "$status" -eq 0 ] || return 1
    mv "$ocr_tmp" "$output"
}

# ════════════════════════════════════════════════════════════
#  TEXT LAYER
# ════════════════════════════════════════════════════════════

# ocr_text_layer <input.pdf> <output.pdf>
# OCR of one PDF into a text layer, with the quality gate (unless
# NO_QUALITY_GATE), then <output.pdf> is published. Intermediate files live
# in a run folder under $WORK_DIR (the caller's, which its EXIT trap removes
# on interrupt), removed on every return. <output.pdf> is renamed into place
# last, so it is the finished file or absent.
#
# Sets OCR_RESULT_DESC to the engine behind the result (with any fallback,
# see ocr_with_retry). Returns 0 when <output.pdf> was written; otherwise
# prints a ❌ line that names the cause (the plugin shows the last one,
# #217), removes <output.pdf> and returns 1. Call it in a condition (`if`,
# `||`), where `set -e` is off, so every step is checked explicitly.
ocr_text_layer() {
    local input="$1" output="$2"
    local run_dir status=0
    run_dir=$(mktemp -d "${WORK_DIR:?}/ocr.XXXXXX") || {
        echo "   ❌ Cannot create a work folder in $WORK_DIR"; return 1
    }
    _ocr_text_layer_steps "$run_dir" "$input" "$output" || status=1
    rm -rf "$run_dir"
    [ "$status" -eq 0 ] || rm -f "$output"
    return "$status"
}

# _ocr_text_layer_steps <run_dir> <input.pdf> <output.pdf>
# Internal: the steps of ocr_text_layer, which owns cleanup.
_ocr_text_layer_steps() {
    local run_dir="$1" input="$2" output="$3"
    # ocr_args is passed by name to run_ocr/ocr_with_retry
    # (pass-by-name, bash 3.2) — usage is not seen by shellcheck.
    # shellcheck disable=SC2034
    local ocr_args
    build_ocr_args ocr_args
    local result="$run_dir/ocr.pdf"
    if [ "$NO_QUALITY_GATE" = true ]; then
        echo "   🔤 OCR: $ENGINE_DESC"
        # Read by reprocess-raw's summary, which shellcheck does not see here.
        # shellcheck disable=SC2034
        OCR_RESULT_DESC="$ENGINE_DESC"
        if ! run_ocr "$input" "$result" ocr_args; then
            echo "   ❌ OCR failed — no file written"; return 1
        fi
    elif ! ocr_with_retry "$input" "$result" ocr_args "$run_dir"; then
        # Not `WORK_DIR=... ocr_with_retry`: a trap that runs during the call
        # would see that WORK_DIR and leave the caller's behind. Returns 1
        # when no attempt passed the gate.
        if [ "$OCR_GATE_FAILED" = true ]; then
            echo "   ❌ Quality gate failed: $QUALITY_FAIL_REASON — no file written"
        else
            echo "   ❌ OCR failed on every attempt — no file written"
        fi
        return 1
    fi

    # Moved beside the output first (the run folder may be on another
    # volume), then renamed: <output> is never a half-copied file.
    local staged="$output.partial"
    if ! { mv "$result" "$staged" && mv "$staged" "$output"; }; then
        rm -f "$staged"
        echo "   ❌ Cannot write $output"; return 1
    fi
}

# ════════════════════════════════════════════════════════════
#  INIT: Run common setup (call once at script start)
# ════════════════════════════════════════════════════════════

# require_paddle_engine_for_mode <engine>
# Usage error for --paddle-mode without --engine paddle.
require_paddle_engine_for_mode() {
    if [ -n "$PADDLE_MODE" ] && [ "$1" != paddle ]; then
        usage_error "--paddle-mode needs --engine paddle"
    fi
}

# check_engine <engine>
# `reprocess-raw --check-engine`: resolves <engine> with the same checks as
# lib_init (tools, Apple Vision, PaddleOCR readiness) plus pikepdf, which
# reprocess-raw's B5 gate needs (#217), and exits without touching a file: 0
# if a run would start on it, 4 (`check-failed`, contracts/cli-contract.json)
# with the reason on stderr otherwise. The plugin asks this before it offers
# an engine.
check_engine() {
    local engine="${1:-auto}"
    require_paddle_engine_for_mode "$engine"
    check_ocr_tools || exit 4
    if ! find_pikepdf_python >/dev/null; then
        echo "❌ pikepdf not found — reprocess-raw needs it for the B5 gate" >&2
        echo "   Install: ./setup.sh (or pip install pikepdf into the ocrmypdf venv)" >&2
        exit 4
    fi
    detect_apple_ocr
    if [ "$engine" = paddle ]; then
        detect_paddle_ocr
    elif [ "$engine" = auto ]; then
        probe_auto_paddle
    fi
    resolve_engine "$engine" || exit 4
    echo "✅ Engine usable"
    echo "   🧠 Engine:    $ENGINE_DESC"
    exit 0
}

# lib_init <engine_string>
# One-shot: dependency check + engine resolve + jobs default.
# Call this once after argument parsing.
lib_init() {
    local engine="${1:-auto}"

    # A usage error, so it comes before any check or processing.
    require_paddle_engine_for_mode "$engine"

    echo "🔍 Checking dependencies..."
    check_ocr_tools || exit 1

    # Apple Vision is probed for every engine: it is also a fallback.
    detect_apple_ocr
    if [ "$engine" = paddle ]; then
        detect_paddle_ocr
    elif [ "$engine" = auto ]; then
        probe_auto_paddle
    fi

    if ! resolve_engine "$engine"; then
        exit 1
    fi

    # The RAM-aware jobs default fills in only what the user did not set
    # explicitly: `--jobs 2` stays 2 on every machine.
    if [ "$JOBS_SET" != true ]; then
        detect_safe_jobs
    fi

    echo "✅ Tools OK"
    echo "   🧠 Engine:    $ENGINE_DESC"
    echo "   ⚙️  Jobs: $JOBS"
    if [ "$RESOLVED_ENGINE" = paddle ]; then
        echo "   ⚙️  PaddleOCR runs one OCR job; --jobs applies to a fallback engine"
    fi
    return 0
}

