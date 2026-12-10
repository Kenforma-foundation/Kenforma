"""
tests/test_f821_graduation.py
==============================
F821 ("undefined name") graduated from `ruff.toml`'s `ignore` list on
2026-09-09 — same shape as F811's graduation (#209, `docs/decisions.md`
2026-09-08): each owning seat cleared its own sites (kernel in #196, QA's
own single site here), then QA flipped the rule on in the same commit
that emptied this file's tracking ledger.

While sites remained, every one of them was a string annotation for a
type never imported at module scope — never evaluated at runtime, so not
a bug in itself, but exactly the kind of thing that looks harmless right
up until someone deletes the wrong import and it stays silently wrong.
Each site was closed the same way: a `TYPE_CHECKING`-guarded import,
which resolves the name for ruff's static analysis and for any future
type checker, without changing runtime behaviour or risking a circular
import at import time.

What is left now that `ruff check .` enforces F821 directly: this
regression guard, kept as belt-and-suspenders for the same reason
`test_f811_graduation.py` is — `ruff check .` is a separate gate from
the test suite, and a `pytest` invocation that skips it should not be
the only thing standing between a new F821 site and `main`.

`tests/*` carries no blanket per-file-ignore for F821 (unlike F811's,
which exists for real fixture/import-shadowing patterns pytest needs).
QA's one site was fixed rather than exempted, so there is no reason to
carve out an exemption that would just invite a new one.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip('ruff')

REPO_ROOT = Path(__file__).parent.parent

#: Empty since graduation (2026-09-09) and meant to stay that way — F821
#: is a live ruff gate now, not a tracked backlog. A future regression
#: reported here means `ruff check .` was skipped somewhere upstream of
#: this test run, not that this dict needs an entry.
KNOWN_F821_SITES: dict[str, str] = {}


def _current_f821_sites() -> set[str]:
    """`path:line` for every F821 ruff reports right now.

    `--extend-select` is redundant now that F821 is a live rule, kept so
    this test does not silently stop checking anything if F821 is ever
    moved back into `ignore` for some file-specific reason.
    """
    proc = subprocess.run(
        [sys.executable, '-m', 'ruff', 'check', '.',
         '--select', 'F821', '--extend-select', 'F821',
         '--output-format', 'concise'],
        cwd=REPO_ROOT, capture_output=True, text=True,
    )
    sites = set()
    for line in proc.stdout.splitlines():
        parts = line.split(':', 3)
        if len(parts) >= 4 and 'F821' in parts[3]:
            sites.add(f'{parts[0]}:{parts[1]}')
    return sites


def test_no_untracked_f821_site_exists():
    """No F821 site should exist anywhere — the ledger this once tracked
    is empty and stays empty. A failure here names exactly what
    regressed, straight from ruff's own output."""
    current = _current_f821_sites()
    untracked = current - set(KNOWN_F821_SITES)
    assert untracked == set(), (
        f'New F821 site(s): {sorted(untracked)}. F821 graduated to a '
        'live ruff gate on 2026-09-09 (docs/decisions.md) — fix it, '
        "don't re-add it to ruff.toml's ignore list."
    )
