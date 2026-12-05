"""uninstall.sh removes what setup.sh wrote, and nothing else (#228).

HOME, VENV_ROOT and VAULT_ROOT point into tmp_path. The script must remove the
~/bin links into this checkout, the venvs, the model caches, the marked shell
lines and the plugin with its community-plugins.json entry; it keeps foreign
links, other shell lines, other plugins and every brew package (it only lists
them). Without --yes it changes nothing unless the answer is y.

Run with: python3 -m pytest bin/test -q
"""
import json
import os
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "uninstall.sh"
PLUGIN_ID = json.loads((REPO / "plugin" / "manifest.json").read_text())["id"]

pytestmark = pytest.mark.slow  # runs the script end to end


@pytest.fixture
def home(tmp_path):
    home = tmp_path / "home"
    bin_dir = home / "bin"
    bin_dir.mkdir(parents=True)
    for name in ("pdf-auto", "pdf-combine", "pdf-workflow", "reprocess-raw"):
        (bin_dir / name).symlink_to(REPO / "bin" / f"{name}.sh")
    venvs = home / ".venvs"
    for venv in ("ocrmypdf", "mlxocr"):
        (venvs / venv / "bin").mkdir(parents=True)
    (bin_dir / "ocrmypdf").symlink_to(venvs / "ocrmypdf" / "bin" / "ocrmypdf")
    (bin_dir / "foreign").symlink_to("/usr/bin/true")
    (home / ".cache" / "ocrmypdf-paddle" / "models").mkdir(parents=True)
    (home / ".zshrc").write_text(
        'alias ll="ls -l"\n\n# obsidian-ocr-pipeline\nexport PATH="$HOME/bin:$PATH"\n'
        'export EDITOR=vim\n')
    (home / ".zprofile").write_text(
        '\n# obsidian-ocr-pipeline\neval "$(/opt/homebrew/bin/brew shellenv)"\n')
    vault = tmp_path / "vault"
    plugins = vault / ".obsidian" / "plugins"
    for plugin_id in (PLUGIN_ID, "ocr-preview", "other-plugin"):
        (plugins / plugin_id).mkdir(parents=True)
        (plugins / plugin_id / "main.js").write_text("")
    (vault / ".obsidian" / "community-plugins.json").write_text(
        json.dumps([PLUGIN_ID, "other-plugin", "ocr-preview"]))
    return home, vault


def _run(home, vault, *args, answer="", system="Darwin"):
    # A fake uname picks the platform (setup.sh supports macOS and Linux).
    fake = home.parent / "fake-uname"
    fake.mkdir(exist_ok=True)
    (fake / "uname").write_text(f"#!/bin/sh\necho {system}\n")
    (fake / "uname").chmod(0o755)
    env = dict(os.environ, HOME=str(home), VENV_ROOT=str(home / ".venvs"),
               VAULT_ROOT=str(vault), PATH=f"{fake}:{os.environ['PATH']}")
    return subprocess.run(["bash", str(SCRIPT), *args], input=answer,
                          capture_output=True, text=True, env=env, timeout=60, check=False)


def test_yes_removes_what_setup_wrote_and_keeps_the_rest(home):
    home, vault = home
    result = _run(home, vault, "--yes")

    assert result.returncode == 0, result.stdout + result.stderr
    assert sorted(p.name for p in (home / "bin").iterdir()) == ["foreign"]
    assert not (home / ".venvs" / "ocrmypdf").exists()
    assert not (home / ".venvs" / "mlxocr").exists()
    assert not (home / ".cache" / "ocrmypdf-paddle").exists()
    # setup.sh writes a blank line, the marker and one line; all three go.
    assert (home / ".zshrc").read_text() == 'alias ll="ls -l"\nexport EDITOR=vim\n'
    # Homebrew stays installed, so its shellenv line stays too.
    assert "brew shellenv" in (home / ".zprofile").read_text()
    plugins = vault / ".obsidian" / "plugins"
    assert sorted(p.name for p in plugins.iterdir()) == ["other-plugin"]
    assert json.loads((vault / ".obsidian" / "community-plugins.json").read_text()) == ["other-plugin"]
    # brew packages are listed, never removed.
    assert "brew uninstall" in result.stdout
    assert "tesseract-lang" in result.stdout
    assert "Cmd+R" in result.stdout


def test_on_linux_it_lists_the_distro_packages_and_uv_instead_of_homebrew(home):
    home, vault = home
    result = _run(home, vault, "--yes", system="Linux")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "brew" not in result.stdout.replace("brew shellenv", "")
    assert "apt or dnf" in result.stdout
    assert "uv in ~/.local/bin" in result.stdout
    assert "Ctrl+R" in result.stdout


def test_without_yes_a_no_changes_nothing(home):
    home, vault = home
    result = _run(home, vault, answer="n\n")

    assert result.returncode == 1, result.stdout + result.stderr
    assert (home / "bin" / "reprocess-raw").is_symlink()
    assert (home / ".venvs" / "ocrmypdf").exists()
    assert (vault / ".obsidian" / "plugins" / PLUGIN_ID).exists()
    assert "# obsidian-ocr-pipeline" in (home / ".zshrc").read_text()


def test_dry_run_lists_without_removing(home):
    home, vault = home
    result = _run(home, vault, "--dry-run")

    assert result.returncode == 0, result.stdout + result.stderr
    assert str(home / ".venvs" / "ocrmypdf") in result.stdout
    assert (home / ".venvs" / "ocrmypdf").exists()
    assert (home / "bin" / "pdf-auto").is_symlink()
