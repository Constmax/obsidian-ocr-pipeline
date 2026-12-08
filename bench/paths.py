"""Repository and vault paths shared by benchmark tools.

Benchmark tools run from this repository. Source PDFs remain outside the
repository and are resolved against ``VAULT_ROOT``. When the repository is
stored directly inside a vault, its parent is detected as a convenience.
"""

import os
from pathlib import Path


BENCH = Path(__file__).resolve().parent
REPOSITORY = BENCH.parent
configured_vault = os.environ.get("VAULT_ROOT")
if configured_vault:
    VAULT_ROOT = Path(configured_vault).expanduser().resolve()
elif (REPOSITORY.parent / "raw").is_dir():
    VAULT_ROOT = REPOSITORY.parent
else:
    VAULT_ROOT = REPOSITORY

REPROCESS_RAW = REPOSITORY / "bin" / "reprocess-raw.sh"
PADDLE_SRC = REPOSITORY / "ocrmypdf_paddle" / "src"


def stage1_env(run_dir):
    """Environment for running this checkout's reprocess-raw from a benchmark."""
    env = dict(os.environ)
    # The checkout's ocrmypdf_paddle, whatever an editable install points to.
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(PADDLE_SRC), env.get("PYTHONPATH")]))
    # reprocess-raw may find tools under $HOME/bin that belong to another
    # checkout. An empty HOME keeps it on this one; the venvs and models that
    # depend on HOME are named explicitly.
    home = Path.home()
    env.setdefault("VENV_ROOT", str(home / ".venvs"))
    env.setdefault("OCRMYPDF_PADDLE_MODEL_DIR", str(home / ".cache" / "ocrmypdf-paddle" / "models"))
    env["HOME"] = str(Path(run_dir) / "home")
    Path(env["HOME"]).mkdir(parents=True, exist_ok=True)
    return env
