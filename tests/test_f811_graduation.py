"""
tests/test_f811_graduation.py
==============================
F811 ("redefined while unused") graduated from `ruff.toml`'s `ignore`
list on 2026-09-08 — Andrew's sequencing decision (`docs/decisions.md`):
each owning seat cleared its own sites (kernel in #181/#196, seat 5 in
#219, seat 4 in #212), then QA flipped the rule on in the same commit
that emptied this file's tracking ledger.

While sites remained, this file was that ledger: `KNOWN_F811_SITES`
mapped `path:line` to owner, and one always-skipped test per site put
the remaining count in every run's `-rs` short summary
(`pytest.ini`'s `addopts`) instead of a PR body or a `ruff.toml`
comment that goes stale the moment a tracked file grows and shifts
line numbers (it did, once, mid-graduation — GPU's two sites moved
714/869 -> 719/881 from unrelated work in #211).

What is left now that `ruff check .` enforces F811 directly: this
regression guard, kept as belt-and-suspenders. `ruff check .` is a
separate gate from the test suite; a `pytest` invocation that skips it
(which happens — see the pre-push checklist in `docs/team-plan.md`
§4.4, a habit, not something the suite itself enforces) would
otherwise let a new F811 site outside `tests/` land undetected until
someone runs ruff by hand. This test closes that gap from inside the
suite itself.

`tests/*`'s own F811 sites are exempt permanently via `ruff.toml`'s
`[lint.per-file-ignores]` — a fixture shadowing its own name is normal
pytest, not debt — and are not, and never were, this test's concern.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip('ruff')

REPO_ROOT = Path(__file__).parent.parent

#: Empty since graduation (2026-09-08) and meant to stay that way —
#: F811 is a live ruff gate now, not a tracked backlog. A future
#: regression reported here means `ruff check .` was skipped somewhere
#: upstream of this test run, not that this dict needs an entry.
KNOWN_F811_SITES: dict[str, str] = {}


def _current_f811_sites() -> set[str]:
    """`path:line` for every F811 ruff reports right now.

    `--extend-select` is redundant now that F811 is a live rule, kept
    so this test does not silently stop checking anything if F811 is
    ever moved back into `ignore` for some file-specific reason
    (`--isolated` would also drop `[lint.per-file-ignores]`, so
    `tests/*`'s blanket exemption stays honoured either way).
    """
    proc = subprocess.run(
        [sys.executable, '-m', 'ruff', 'check', '.',
         '--select', 'F811', '--extend-select', 'F811',
         '--output-format', 'concise'],
        cwd=REPO_ROOT, capture_output=True, text=True,
    )
    sites = set()
    for line in proc.stdout.splitlines():
        parts = line.split(':', 3)
        if len(parts) >= 4 and 'F811' in parts[3]:
            sites.add(f'{parts[0]}:{parts[1]}')
    return sites


def test_no_untracked_f811_site_exists():
    """No F811 site should exist anywhere outside `tests/` — the
    ledger this once tracked is empty and stays empty. A failure here
    names exactly what regressed, straight from ruff's own output."""
    current = _current_f811_sites()
    untracked = current - set(KNOWN_F811_SITES)
    assert untracked == set(), (
        f'New F811 site(s): {sorted(untracked)}. F811 graduated to a '
        'live ruff gate on 2026-09-08 (docs/decisions.md) — fix it, '
        "don't re-add it to ruff.toml's ignore list."
    )
