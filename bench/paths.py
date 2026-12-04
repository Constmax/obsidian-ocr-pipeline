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
