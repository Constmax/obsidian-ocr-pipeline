"""Behavioral tests for `reprocess-raw --output` (issue #63).

The output mode must never modify the source, never overwrite a destination
(including one created while OCR runs), publish atomically, and leave no
partial PDF, hidden temporary file or `_FAILED_` artifact after failure or
cancellation. The B5 gate keeps its 50-character floor and exact
`--allow-pages` exemptions.

ocrmypdf, pdfinfo and pdftotext are stubs; the real verify_pages.py runs
the B5 gate against a fake pikepdf, so the tests need neither ocrmypdf nor
pikepdf. A fake PDF is plain text with a form feed after each page, which is
how `pdftotext -raw` separates pages.

Run with: python3 -m pytest bin/test -q
"""
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest


pytestmark = pytest.mark.slow  # end-to-end runs; `make test-fast` skips them


BIN = Path(__file__).resolve().parent.parent
LONG = "x" * 60


def _write_exe(path, body):
    path.write_text("#!/bin/bash\n" + body)
    path.chmod(0o755)
    return path


def _fake_pdf(pages):
    return "".join(page + "\f" for page in pages)


FAKE_PIKEPDF = '''
class _Document:
    def __init__(self, path):
        with open(path, "rb") as f:
            self.pages = [None] * f.read().count(b"\\f")


class Pdf:
    @staticmethod
    def open(path):
        return _Document(path)
'''

# ocrmypdf [options] <in> <out>, steered by FAKE_* variables. Plugin probes
# (`--plugin X --help`) fail, so every run uses Tesseract.
FAKE_OCRMYPDF = '''
[ "${@: -1}" = "--help" ] && exit 1
echo "$*" >> "$FAKE_LOG"
if [ -n "${FAKE_CREATE_FILE:-}" ]; then echo intruder > "$FAKE_CREATE_FILE"; fi
if [ -n "${FAKE_CREATE_DIR:-}" ]; then mkdir "$FAKE_CREATE_DIR"; fi
if [ -n "${FAKE_READ_ONLY:-}" ]; then chmod 444 "$FAKE_READ_ONLY"; fi
if [ -n "${FAKE_BLOCK:-}" ]; then touch "$FAKE_BLOCK"; sleep 60; fi
[ "${FAKE_OCR_EXIT:-0}" = 0 ] || exit "$FAKE_OCR_EXIT"
cp "$FAKE_RESULT" "${@: -1}"
'''


@pytest.fixture
def sb(tmp_path):
    """A vault with casebook.pdf, a stubbed toolchain and a private TMPDIR."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    shutil.copy(BIN / "reprocess-raw.sh", bin_dir)
    shutil.copy(BIN / "verify_pages.py", bin_dir)
    shutil.copy(BIN / "pdf-lib.sh", bin_dir)

    # Tests put per-test stubs (ln, python3) here, ahead of everything else.
    override = tmp_path / "override"
    override.mkdir()
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    _write_exe(stubs / "pdfinfo", 'printf "Pages: %s\\n" "$(tr -cd "\\f" < "$1" | wc -c | tr -d " ")"\n')
    _write_exe(stubs / "pdftotext", 'cat "$2"\n')
    _write_exe(stubs / "ocrmypdf", FAKE_OCRMYPDF)
    for tool in ("qpdf", "gs", "tesseract"):
        _write_exe(stubs / tool, "exit 0\n")

    fakes = tmp_path / "fakes" / "pikepdf"
    fakes.mkdir(parents=True)
    (fakes / "__init__.py").write_text(FAKE_PIKEPDF)
    venv_python = tmp_path / "venvs" / "ocrmypdf" / "bin" / "python3"
    venv_python.parent.mkdir(parents=True)
    _write_exe(venv_python, f'PYTHONPATH="{fakes.parent}" exec "{sys.executable}" "$@"\n')

    vault = tmp_path / "vault"
    vault.mkdir()
    source = vault / "casebook.pdf"
    # A scan: no page has text yet (--in-place refuses a PDF whose pages all do).
    source.write_text(_fake_pdf(["", "", ""]))
    result = tmp_path / "result.pdf"
    result.write_text(_fake_pdf(["y" * 60] * 3))
    tmp = tmp_path / "tmp"
    tmp.mkdir()
    (tmp_path / "home").mkdir()

    env = dict(
        os.environ,
        PATH=os.pathsep.join([str(override), str(stubs), os.environ["PATH"]]),
        HOME=str(tmp_path / "home"),
        VENV_ROOT=str(tmp_path / "venvs"),
        TMPDIR=str(tmp),
        FAKE_LOG=str(tmp_path / "ocr.log"),
        FAKE_RESULT=str(result),
    )
    return SimpleNamespace(
        root=tmp_path, script=bin_dir / "reprocess-raw.sh", override=override,
        vault=vault, source=source, source_bytes=source.read_bytes(),
        source_mtime=source.stat().st_mtime_ns, result=result, tmp=tmp,
        log=tmp_path / "ocr.log", dest=vault / "casebook-ocr.pdf", env=env,
    )


def _command(sb, args):
    return ["bash", str(sb.script), str(sb.source), *map(str, args)]


def _run(sb, *args, **env):
    result = subprocess.run(
        _command(sb, args), env=dict(sb.env, **env),
        capture_output=True, text=True, timeout=30,
    )
    result.output = result.stdout + result.stderr
    return result


def _assert_clean(sb, names):
    """Only `names` in the vault, no temporary directory left, source untouched."""
    assert sorted(p.name for p in sb.vault.iterdir()) == sorted(names)
    assert list(sb.tmp.iterdir()) == []
    assert sb.source.read_bytes() == sb.source_bytes
    assert sb.source.stat().st_mtime_ns == sb.source_mtime


def _ocr_call(sb):
    """The one OCRmyPDF call of a run: text layer only, existing text kept."""
    calls = sb.log.read_text().splitlines()
    assert len(calls) == 1, calls
    assert "--skip-text" in calls[0] and "--force-ocr" not in calls[0], calls[0]
    return calls[0]


# ── Success ────────────────────────────────────────────────────────────────

def test_output_publishes_result_and_keeps_source(sb):
    result = _run(sb, "--output", sb.dest, "--engine", "tesseract")

    assert result.returncode == 0, result.output
    assert sb.dest.read_text() == sb.result.read_text()
    _assert_clean(sb, ["casebook.pdf", "casebook-ocr.pdf"])
    assert "--tesseract-pagesegmode 1" in _ocr_call(sb)


def test_output_into_another_folder(sb):
    other = sb.root / "elsewhere"
    other.mkdir()
    result = _run(sb, "--output", other / "copy.pdf")

    assert result.returncode == 0, result.output
    assert [p.name for p in other.iterdir()] == ["copy.pdf"]
    _assert_clean(sb, ["casebook.pdf"])


# ── Rejection before processing ────────────────────────────────────────────

@pytest.mark.parametrize("spelling", ["same", "dotted", "symlinked-folder", "hard-link"])
def test_output_rejects_the_source_itself(sb, spelling):
    names = ["casebook.pdf"]
    if spelling == "same":
        dest = sb.source
    elif spelling == "dotted":
        dest = f"{sb.vault}/./../vault/casebook.pdf"
    elif spelling == "symlinked-folder":
        alias = sb.root / "alias"
        alias.symlink_to(sb.vault)
        dest = alias / "casebook.pdf"
    else:
        dest = sb.vault / "alias.pdf"
        os.link(sb.source, dest)
        names.append("alias.pdf")

    result = _run(sb, "--output", dest)

    assert result.returncode != 0
    assert "source file itself" in result.output, result.output
    assert not sb.log.exists()
    _assert_clean(sb, names)


@pytest.mark.parametrize("kind", ["file", "directory", "dangling-symlink"])
def test_output_rejects_existing_destination(sb, kind):
    if kind == "file":
        sb.dest.write_text("keep me")
    elif kind == "directory":
        sb.dest.mkdir()
    else:
        sb.dest.symlink_to(sb.vault / "missing.pdf")

    result = _run(sb, "--output", sb.dest)

    assert result.returncode != 0
    assert "already exists" in result.output, result.output
    assert not sb.log.exists()
    if kind == "file":
        assert sb.dest.read_text() == "keep me"
    _assert_clean(sb, ["casebook.pdf", "casebook-ocr.pdf"])


def test_output_without_pikepdf_fails_before_ocr(sb):
    _write_exe(sb.override / "python3", "exit 1\n")

    result = _run(sb, "--output", sb.dest, VENV_ROOT=str(sb.root / "no-venvs"))

    assert result.returncode != 0
    assert "pikepdf" in result.output, result.output
    assert not sb.log.exists()
    _assert_clean(sb, ["casebook.pdf"])


# ── Own-flag values fail fast ──────────────────────────────────────────────

@pytest.mark.parametrize("args,message", [
    (["--min-chars"], "--min-chars needs a value"),
    (["--allow-pages"], "--allow-pages needs a value"),
    (["--output"], "--output needs a value"),
    (["--min-chars", "--force-ocr"], "--min-chars needs a value"),
    (["--allow-pages", "--force-ocr"], "--allow-pages needs a value"),
    (["--output", "--force-ocr"], "--output needs a value"),
    (["--min-chars", "abc"], "--min-chars must be a whole number"),
    (["--min-chars", "-5"], "--min-chars must be a whole number"),
    (["--output", "a.pdf", "--output", "b.pdf"], "--output needs exactly one file name"),
])
def test_own_flag_values_fail_before_processing(sb, args, message):
    result = _run(sb, *args)

    assert result.returncode != 0, result.output
    assert message in result.output, result.output
    assert "unbound variable" not in result.output, result.output
    assert not sb.log.exists()
    _assert_clean(sb, ["casebook.pdf"])


# ── Publication without overwriting ────────────────────────────────────────

@pytest.mark.parametrize("kind", ["file", "directory"])
def test_output_created_during_run_is_not_overwritten(sb, kind):
    create = "FAKE_CREATE_FILE" if kind == "file" else "FAKE_CREATE_DIR"

    result = _run(sb, "--output", sb.dest, **{create: str(sb.dest)})

    assert result.returncode != 0
    assert "appeared during processing" in result.output, result.output
    if kind == "file":
        assert sb.dest.read_text() == "intruder\n"
    else:
        # BSD ln would have linked the result inside the new directory.
        assert list(sb.dest.iterdir()) == []
    _assert_clean(sb, ["casebook.pdf", "casebook-ocr.pdf"])


def test_output_link_failure_writes_nothing(sb):
    _write_exe(sb.override / "ln", 'echo "ln: Operation not supported" >&2\nexit 1\n')

    result = _run(sb, "--output", sb.dest)

    assert result.returncode != 0
    assert "hard links" in result.output, result.output
    _assert_clean(sb, ["casebook.pdf"])


# ── Failure and cancellation ───────────────────────────────────────────────

@pytest.mark.parametrize("failure", ["combine-fails", "empty-output", "page-count", "short-page"])
def test_output_failure_leaves_nothing(sb, failure):
    env = {}
    if failure == "combine-fails":
        env["FAKE_OCR_EXIT"] = "1"
    elif failure == "empty-output":
        sb.result.write_text("")
    elif failure == "page-count":
        sb.result.write_text(_fake_pdf([LONG] * 4))
    else:
        sb.result.write_text(_fake_pdf([LONG, "short", LONG]))

    result = _run(sb, "--output", sb.dest, **env)

    assert result.returncode != 0
    assert "No file written" in result.output or "remains unchanged" in result.output
    # No destination, no hidden temporary copy, no _FAILED_ artifact.
    _assert_clean(sb, ["casebook.pdf"])


@pytest.mark.parametrize("phase", ["ocr", "publish"])
def test_output_cancellation_leaves_nothing(sb, phase):
    blocked = sb.root / "blocked"
    env = dict(sb.env)
    if phase == "ocr":
        env["FAKE_BLOCK"] = str(blocked)
    else:
        # Block inside publication: the hidden copy exists, the link does not.
        _write_exe(sb.override / "ln", f'touch "{blocked}"\nsleep 60\n')

    # Cancellation targets the process group, like the plugin will (#64).
    proc = subprocess.Popen(
        _command(sb, ["--output", sb.dest]), env=env, start_new_session=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    try:
        deadline = time.monotonic() + 20
        while not blocked.exists():
            assert proc.poll() is None, proc.communicate()[0]
            assert time.monotonic() < deadline, "script never reached the blocking step"
            time.sleep(0.05)
        if phase == "publish":
            hidden = [p.name for p in sb.vault.iterdir() if p.name.startswith(".")]
            assert len(hidden) == 1 and hidden[0].startswith(".casebook-ocr.pdf.")
        os.killpg(proc.pid, signal.SIGTERM)
        output = proc.communicate(timeout=20)[0]
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()

    assert proc.returncode != 0, output
    _assert_clean(sb, ["casebook.pdf"])


# ── B5 gate ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("chars,passes", [(49, False), (50, True)])
def test_output_b5_floor_is_50_characters_per_page(sb, chars, passes):
    sb.result.write_text(_fake_pdf([LONG, "y" * chars, LONG]))

    result = _run(sb, "--output", sb.dest)

    if passes:
        assert result.returncode == 0, result.output
        _assert_clean(sb, ["casebook.pdf", "casebook-ocr.pdf"])
    else:
        assert result.returncode != 0
        assert f"Page 2: only {chars} characters (min: 50)" in result.output, result.output
        _assert_clean(sb, ["casebook.pdf"])


def test_output_allow_pages_exempts_only_listed_pages(sb):
    sb.result.write_text(_fake_pdf(["", LONG, "cover"]))

    partial = _run(sb, "--output", sb.dest, "--allow-pages", "1")

    assert partial.returncode != 0
    assert "Page 3: only 5 characters" in partial.output, partial.output
    assert "Page 1:" not in partial.output
    _assert_clean(sb, ["casebook.pdf"])

    full = _run(sb, "--output", sb.dest, "--allow-pages", "1,3")

    assert full.returncode == 0, full.output
    # Exemptions change neither page numbering nor order.
    assert sb.dest.read_text() == sb.result.read_text()
    _assert_clean(sb, ["casebook.pdf", "casebook-ocr.pdf"])


# ── --output --text-only (the plugin's copy modes) ────────────────────────

def test_output_text_only_publishes_a_text_layer_copy(sb):
    result = _run(sb, "--output", sb.dest, "--text-only", "--engine", "tesseract")

    assert result.returncode == 0, result.output
    assert sb.dest.read_text() == sb.result.read_text()
    _assert_clean(sb, ["casebook.pdf", "casebook-ocr.pdf"])
    assert "--tesseract-pagesegmode 1" in _ocr_call(sb)


def test_output_text_only_refuses_a_pdf_whose_pages_all_have_text(sb):
    sb.source.write_text(_fake_pdf([LONG, "a", LONG]))
    sb.source_bytes = sb.source.read_bytes()
    sb.source_mtime = sb.source.stat().st_mtime_ns

    result = _run(sb, "--output", sb.dest, "--text-only")

    assert result.returncode != 0
    assert "❌ Every page already has a text layer, nothing to add:" in result.output, result.output
    assert not sb.log.exists()
    _assert_clean(sb, ["casebook.pdf"])


@pytest.mark.parametrize("mode", [["--in-place"], ["--output", "DEST"]], ids=["in-place", "output"])
@pytest.mark.parametrize("flags", [["--force-ocr"], ["--dpi", "300"]])
def test_options_that_rewrite_pages_are_unknown(sb, mode, flags):
    """#276: every run adds only a text layer; the page-rewriting options are gone."""
    mode = [str(sb.dest) if m == "DEST" else m for m in mode]
    result = _run(sb, *mode, *flags)

    assert result.returncode != 0
    assert f"Unknown option: {flags[0]}" in result.output, result.output
    assert not sb.log.exists()
    _assert_clean(sb, ["casebook.pdf"])


def test_text_only_is_still_accepted(sb):
    """The plugin passes --text-only; it is the only mode left (#276)."""
    result = _run(sb, "--in-place", "--text-only")

    assert result.returncode == 0, result.output
    _ocr_call(sb)


# ── Legacy in-place mode ───────────────────────────────────────────────────

def test_in_place_mode_is_unchanged(sb):
    failing = _fake_pdf([LONG, "short", LONG])
    sb.result.write_text(failing)

    rejected = _run(sb)

    assert rejected.returncode != 0
    assert (sb.vault / "casebook_FAILED_pages.pdf").read_text() == failing
    assert sb.source.read_bytes() == sb.source_bytes

    sb.result.write_text(_fake_pdf(["y" * 60] * 3))
    accepted = _run(sb)

    assert accepted.returncode == 0, accepted.output
    assert sb.source.read_text() == sb.result.read_text()


# ── --in-place (the plugin's mode, issue #180) ─────────────────────────────

def _assert_only_source(sb):
    """The vault holds only the source, no hidden copy, no temporary directory."""
    assert [p.name for p in sb.vault.iterdir()] == ["casebook.pdf"]
    assert list(sb.tmp.iterdir()) == []


def test_in_place_replaces_source_and_keeps_its_mode(sb):
    sb.source.chmod(0o640)

    result = _run(sb, "--in-place", "--engine", "tesseract")

    assert result.returncode == 0, result.output
    assert sb.source.read_text() == sb.result.read_text()
    assert sb.source.stat().st_mode & 0o777 == 0o640
    _assert_only_source(sb)
    assert "--tesseract-pagesegmode 1" in _ocr_call(sb)


@pytest.mark.parametrize("failure", ["combine-fails", "page-count", "short-page"])
def test_in_place_failure_writes_nothing(sb, failure):
    env = {}
    if failure == "combine-fails":
        env["FAKE_OCR_EXIT"] = "1"
    elif failure == "page-count":
        sb.result.write_text(_fake_pdf([LONG] * 4))
    else:
        sb.result.write_text(_fake_pdf([LONG, "short", LONG]))

    result = _run(sb, "--in-place", **env)

    assert result.returncode != 0
    assert "remains unchanged" in result.output, result.output
    # No _FAILED_ artifact, unlike the legacy mode.
    _assert_clean(sb, ["casebook.pdf"])


@pytest.mark.parametrize("mode", [["--in-place"], []], ids=["in-place", "legacy"])
def test_read_only_source_fails_before_ocr(sb, mode):
    sb.source.chmod(0o444)

    result = _run(sb, *mode)

    assert result.returncode != 0
    assert "Source is read-only or locked" in result.output, result.output
    assert not sb.log.exists()
    _assert_clean(sb, ["casebook.pdf"])


@pytest.mark.parametrize("mode, left", [
    (["--in-place"], ["casebook.pdf"]),
    ([], ["casebook.pdf", "casebook_FAILED_readonly.pdf"]),
], ids=["in-place", "legacy"])
def test_source_made_read_only_during_ocr_is_not_replaced(sb, mode, left):
    result = _run(sb, *mode, FAKE_READ_ONLY=str(sb.source))

    assert result.returncode != 0
    assert "Source became read-only or locked" in result.output, result.output
    assert sb.source.read_bytes() == sb.source_bytes
    assert sorted(p.name for p in sb.vault.iterdir()) == left
    assert list(sb.tmp.iterdir()) == []


def test_in_place_refuses_a_source_changed_during_ocr(sb):
    result = _run(sb, "--in-place", FAKE_CREATE_FILE=str(sb.source))

    assert result.returncode != 0
    assert "Source changed during processing" in result.output, result.output
    assert sb.source.read_text() == "intruder\n"
    _assert_only_source(sb)


@pytest.mark.parametrize("phase", ["ocr", "replace"])
def test_in_place_cancellation_leaves_source(sb, phase):
    blocked = sb.root / "blocked"
    env = dict(sb.env)
    if phase == "ocr":
        env["FAKE_BLOCK"] = str(blocked)
    else:
        # Block before the rename: the hidden copy exists, the source is old.
        # `cp -p` only runs there; the rename itself ignores SIGTERM.
        _write_exe(sb.override / "cp", f'[ "$1" = -p ] && {{ touch "{blocked}"; sleep 60; }}\nexec /bin/cp "$@"\n')

    proc = subprocess.Popen(
        _command(sb, ["--in-place"]), env=env, start_new_session=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    try:
        deadline = time.monotonic() + 20
        while not blocked.exists():
            assert proc.poll() is None, proc.communicate()[0]
            assert time.monotonic() < deadline, "script never reached the blocking step"
            time.sleep(0.05)
        if phase == "replace":
            hidden = [p.name for p in sb.vault.iterdir() if p.name.startswith(".")]
            assert len(hidden) == 1 and hidden[0].startswith(".casebook.pdf.")
        os.killpg(proc.pid, signal.SIGTERM)
        output = proc.communicate(timeout=20)[0]
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()

    assert proc.returncode != 0, output
    _assert_clean(sb, ["casebook.pdf"])


def test_in_place_and_output_exclude_each_other(sb):
    result = _run(sb, "--in-place", "--output", sb.dest)

    assert result.returncode != 0
    assert "exclude each other" in result.output, result.output
    assert not sb.log.exists()
    _assert_clean(sb, ["casebook.pdf"])


def test_in_place_sigterm_during_rename_still_finishes(sb):
    blocked = sb.root / "blocked"
    # Only the rename over the source blocks; the OCR step moves files too.
    _write_exe(sb.override / "mv", f'case "${{@: -1}}" in */casebook.pdf) touch "{blocked}"; sleep 1 ;; esac\n'
                                   'exec /bin/mv "$@"\n')

    proc = subprocess.Popen(
        _command(sb, ["--in-place"]), env=sb.env, start_new_session=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    deadline = time.monotonic() + 20
    while not blocked.exists():
        assert proc.poll() is None, proc.communicate()[0]
        assert time.monotonic() < deadline, "script never reached the rename"
        time.sleep(0.05)
    os.killpg(proc.pid, signal.SIGTERM)
    output = proc.communicate(timeout=20)[0]

    # A run that reached the rename reports what happened: the PDF was replaced.
    assert proc.returncode == 0, output
    assert sb.source.read_text() == sb.result.read_text()
    _assert_only_source(sb)


def test_legacy_refuses_a_source_changed_during_ocr_and_keeps_the_result(sb):
    result = _run(sb, FAKE_CREATE_FILE=str(sb.source))

    assert result.returncode != 0
    assert "Source changed during processing" in result.output, result.output
    assert sb.source.read_text() == "intruder\n"
    assert (sb.vault / "casebook_FAILED_changed.pdf").read_text() == sb.result.read_text()


# ── --in-place safeguards (1.0 decision on #180) ──────────────────────────

def test_in_place_refuses_a_pdf_whose_pages_all_have_text(sb):
    sb.source.write_text(_fake_pdf([LONG, "a", LONG]))
    sb.source_bytes = sb.source.read_bytes()
    sb.source_mtime = sb.source.stat().st_mtime_ns

    result = _run(sb, "--in-place")

    assert result.returncode != 0
    assert "❌ Every page already has a text layer, nothing to add:" in result.output, result.output
    assert not sb.log.exists()
    _assert_clean(sb, ["casebook.pdf"])


def test_in_place_runs_when_one_page_has_no_text(sb):
    sb.source.write_text(_fake_pdf([LONG, "", LONG]))

    result = _run(sb, "--in-place")

    assert result.returncode == 0, result.output
    assert sb.source.read_text() == sb.result.read_text()


def test_folder_not_writable_fails_before_ocr(sb):
    sb.vault.chmod(0o555)
    try:
        result = _run(sb, "--in-place")
    finally:
        sb.vault.chmod(0o755)

    assert result.returncode != 0
    assert "❌ Folder is not writable, cannot replace the PDF in it:" in result.output, result.output
    assert not sb.log.exists()
    _assert_clean(sb, ["casebook.pdf"])


RENAME_FAILS = 'case "${@: -1}" in */casebook.pdf) exit 1 ;; esac\nexec /bin/mv "$@"\n'


def test_failed_rename_reports_and_leaves_the_source(sb):
    _write_exe(sb.override / "mv", RENAME_FAILS)

    result = _run(sb, "--in-place")

    assert result.returncode != 0
    assert "❌ Cannot replace" in result.output, result.output
    _assert_clean(sb, ["casebook.pdf"])


# ── --keep-original: the plugin moves the replaced file to the trash ──────

def test_keep_original_holds_the_replaced_bytes(sb):
    keep = sb.root / "originals" / "casebook.pdf"
    keep.parent.mkdir()

    result = _run(sb, "--in-place", "--keep-original", keep)

    assert result.returncode == 0, result.output
    assert keep.read_bytes() == sb.source_bytes
    assert sb.source.read_text() == sb.result.read_text()
    _assert_only_source(sb)


def test_keep_original_copies_where_hard_links_fail(sb):
    keep = sb.root / "originals" / "casebook.pdf"
    keep.parent.mkdir()
    _write_exe(sb.override / "ln", "exit 1\n")

    result = _run(sb, "--in-place", "--keep-original", keep)

    assert result.returncode == 0, result.output
    assert keep.read_bytes() == sb.source_bytes
    assert sb.source.read_text() == sb.result.read_text()


@pytest.mark.parametrize("failure", ["short-page", "rename"])
def test_keep_original_is_left_out_when_nothing_is_replaced(sb, failure):
    keep = sb.root / "originals" / "casebook.pdf"
    keep.parent.mkdir()
    if failure == "short-page":
        sb.result.write_text(_fake_pdf([LONG, "short", LONG]))
    else:
        _write_exe(sb.override / "mv", RENAME_FAILS)

    result = _run(sb, "--in-place", "--keep-original", keep)

    assert result.returncode != 0
    assert not keep.exists()
    _assert_clean(sb, ["casebook.pdf"])


@pytest.mark.parametrize("problem", ["exists", "no-folder"])
def test_keep_original_target_is_checked_before_ocr(sb, problem):
    keep = sb.root / "originals" / "casebook.pdf"
    if problem == "exists":
        keep.parent.mkdir()
        keep.write_text("older")

    result = _run(sb, "--in-place", "--keep-original", keep)

    assert result.returncode != 0
    assert "❌ --keep-original" in result.output, result.output
    assert not sb.log.exists()
    _assert_clean(sb, ["casebook.pdf"])


def test_keep_original_needs_in_place(sb):
    result = _run(sb, "--keep-original", sb.root / "keep.pdf")

    assert result.returncode != 0
    assert "--keep-original needs --in-place" in result.output, result.output
    assert not sb.log.exists()


# ── --scan-as-pattern: the scan is repainted for PdfCraft (#284) ──────────

# Stands in for scan_as_pattern.py: marks the file it got, or fails.
FAKE_REPAINT = '''
import os, sys
if os.environ.get("FAKE_REPAINT_EXIT", "0") != "0":
    print("❌ Cannot repaint the scan as a pattern: broken")
    sys.exit(int(os.environ["FAKE_REPAINT_EXIT"]))
with open(sys.argv[1], "a") as f:
    f.write("repainted")
'''


def _stub_repaint(sb):
    (sb.script.parent / "scan_as_pattern.py").write_text(FAKE_REPAINT)


@pytest.mark.parametrize("mode", ["--in-place", "--output"])
def test_scan_as_pattern_repaints_the_published_result(sb, mode):
    _stub_repaint(sb)
    args = [mode] if mode == "--in-place" else [mode, sb.dest]

    result = _run(sb, *args, "--scan-as-pattern")

    assert result.returncode == 0, result.output
    written = sb.source if mode == "--in-place" else sb.dest
    assert written.read_text() == sb.result.read_text() + "repainted"


def test_without_scan_as_pattern_nothing_is_repainted(sb):
    _stub_repaint(sb)

    result = _run(sb, "--in-place")

    assert result.returncode == 0, result.output
    assert sb.source.read_text() == sb.result.read_text()


def test_a_failed_repaint_leaves_the_source_unchanged(sb):
    _stub_repaint(sb)

    result = _run(sb, "--in-place", "--scan-as-pattern", FAKE_REPAINT_EXIT="1")

    assert result.returncode != 0
    assert "❌ Cannot repaint" in result.output, result.output
    _assert_clean(sb, ["casebook.pdf"])
