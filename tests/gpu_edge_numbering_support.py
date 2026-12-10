"""Shared helpers for the gpu-edge numbering occ file and its session guard.

Kept out of ``test_gpu_edge_numbering_occ.py`` so ``tests/conftest.py``
can fail a partial shard publish without importing that OCC-marked
module (and without importing ``fcntl`` on Windows).
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

#: Must match ``N_SHARDS`` in ``tests/test_gpu_edge_numbering_occ.py``.
N_SHARDS = 4

STATS_PREFIX = 'kenforma-gpu-edge-numbering-'

#: Set by the stem-pool initializer so a measure child does not open
#: its own match pool (C3).
NESTED_ENV = 'KENFORMA_GPU_EDGE_NESTED'

#: Set on the xdist controller in ``pytest_configure`` and inherited
#: by popen workers. ``PYTEST_XDIST_TESTRUNUID`` is worker-only, so
#: a controller that keyed on it looked at ``local-<pid>`` and never
#: saw the workers' publish dir (C2 / N1).
RUN_ENV = 'KENFORMA_GPU_EDGE_RUN'


def drop_inherited_run_env(env: dict[str, str]) -> dict[str, str]:
    """Nested pytest must not share the parent's publish key (#3080)."""
    env.pop(RUN_ENV, None)
    env.pop(NESTED_ENV, None)
    return env


def stats_dir_path() -> Path:
    """Session-shared publish path. Does not create the directory."""
    uid = (
        os.environ.get(RUN_ENV)
        or os.environ.get('PYTEST_XDIST_TESTRUNUID')
        or f'local-{os.getpid()}'
    )
    return Path(tempfile.gettempdir()) / f'{STATS_PREFIX}{uid}'


def stats_dir() -> Path:
    """Session-shared publish dir. Creates it for a worker that writes."""
    path = stats_dir_path()
    path.mkdir(parents=True, exist_ok=True)
    return path


def incomplete_kind_bins(path: Path, n_shards: int = N_SHARDS) -> list[str]:
    """Kinds whose publish file has 1..n_shards-1 bins (a vacuous pass)."""
    found = []
    if not path.exists():
        return found
    for json_path in sorted(path.glob('*.json')):
        try:
            data = json.loads(json_path.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        n = len(data)
        if 1 <= n < n_shards:
            found.append(f'{json_path.stem}:{n}')
    return found
