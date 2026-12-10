"""
tests/test_coverage_ownership_map.py
====================================
The coverage script's module → seat map, pinned.

``scripts/coverage_report.py`` attributes every module in ``kenforma/``
to the seat that owns it, and the per-seat table in each coverage
document is built from that map. A prefix that no longer matches
anything, or a new package that matches nothing, does not fail loudly —
it quietly moves statements into ``unassigned`` and the seat whose
number moved never hears about it.

That is not hypothetical. ``kenforma/collab/`` landed as 456 statements
with no entry, and the round-seven baseline
(``docs/coverage-2026-09-06-round7.md`` §5) had to raise it as a written
question because nothing in the suite noticed. This file is the answer:
the next unowned package is a red test with the fix in its message.

Owned by the QA seat. Pure Python — it reads the tree, runs nothing.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent
PACKAGE = REPO_ROOT / 'kenforma'

sys.path.insert(0, str(REPO_ROOT / 'scripts'))

from coverage_report import (            # noqa: E402  (after the path insert)
    SEAT_BY_PREFIX,
    TIER_MARKERS,
    owning_seat,
)


#: Modules that legitimately belong to no seat: package plumbing and
#: shared constants that every seat reads and none owns. Anything else
#: reaching `unassigned` is a map that has fallen behind the tree.
ALLOWED_UNASSIGNED = {
    'kenforma/__init__.py',
    'kenforma/constants.py',
}


def _module_paths() -> list[str]:
    """Every module the coverage run would measure, repo-relative."""
    return sorted(
        p.relative_to(REPO_ROOT).as_posix()
        for p in PACKAGE.rglob('*.py')
        if '__pycache__' not in p.parts
    )


class TestEveryPrefixStillMatchesTheTree:
    """A stale prefix silently stops attributing anything."""

    @pytest.mark.parametrize(
        'prefix', [p for p, _ in SEAT_BY_PREFIX],
        ids=[p for p, _ in SEAT_BY_PREFIX],
    )
    def test_the_prefix_exists(self, prefix):
        target = REPO_ROOT / prefix
        assert target.exists(), (
            f'{prefix} is in SEAT_BY_PREFIX but not in the tree. Either the '
            f'module moved and the entry needs updating, or it was deleted '
            f'and the entry should go.'
        )

    def test_a_directory_prefix_ends_in_a_slash(self):
        # Without the slash, 'kenforma/ui' would also claim a future
        # 'kenforma/units.py'. Every directory entry carries one today
        # and this keeps it that way.
        for prefix, seat in SEAT_BY_PREFIX:
            if (REPO_ROOT / prefix).is_dir():
                assert prefix.endswith('/'), (
                    f'{prefix} ({seat}) is a directory, so it needs a '
                    f'trailing slash or it will claim sibling modules by '
                    f'name prefix.'
                )


class TestLongestPrefixWins:
    """The specific entries have to beat the general ones."""

    @pytest.mark.parametrize('module, seat', [
        ('kenforma/ui/gl/viewport.py',       'seat 4 (GPU)'),
        ('kenforma/ui/mainwindow.py',        'seat 5 (UI)'),
        ('kenforma/runner.py',               'seat 5 (UI/CLI)'),
        ('kenforma/export/step.py',          'seat 2 (OCC)'),
        ('kenforma/export/_step/evaluator.py', 'seat 2 (OCC)'),
        ('kenforma/export/stl.py',           'seat 2 (OCC)'),
        ('kenforma/analysis/clearance.py',   'seat 2 (OCC)'),
        ('kenforma/drawing/view/_hidden_line.py', 'seat 2 (OCC)'),
        ('kenforma/drawing/sheet.py',        'seat 3 (drawings)'),
        ('kenforma/drawing/autodim/_rules.py',    'seat 3 (drawings)'),
        ('kenforma/collab/_git.py',          'seat 6 (AI)'),
        ('kenforma/thread.py',               'seat 1 (kernel)'),
        ('kenforma/routing/weldment.py',     'seat 1 (kernel)'),
        ('kenforma/hole.py',                 'seat 1 (kernel)'),
        ('kenforma/hole_data.py',            'seat 1 (kernel)'),
        ('kenforma/solver/variational.py',   'seat 1 (kernel)'),
        ('kenforma/_jax_env.py',             'seat 1 (kernel)'),
        ('kenforma/fem/mesh.py',             'FEM'),
    ])
    def test_the_expected_seat_owns_it(self, module, seat):
        assert owning_seat(module) == seat


class TestNothingIsQuietlyUnowned:
    """The test the collab package should have tripped."""

    def test_every_module_has_an_owner(self):
        orphans = sorted(
            m for m in _module_paths()
            if owning_seat(m) == 'unassigned' and m not in ALLOWED_UNASSIGNED
        )
        assert orphans == [], (
            'These modules map to no seat, so their statements land in the '
            'coverage report\'s `unassigned` bucket and no seat sees the '
            'delta:\n  ' + '\n  '.join(orphans) + '\n\n'
            'Fix: add a prefix to SEAT_BY_PREFIX in scripts/coverage_report.py '
            '(the coordinator names the seat), or, for genuine package '
            'plumbing that no seat owns, add the module to '
            'ALLOWED_UNASSIGNED in this file.'
        )

    def test_the_allowlist_has_not_gone_stale(self):
        missing = sorted(m for m in ALLOWED_UNASSIGNED
                         if not (REPO_ROOT / m).exists())
        assert missing == [], (
            f'ALLOWED_UNASSIGNED names modules that no longer exist: '
            f'{missing}'
        )

    def test_the_allowlist_stays_small(self):
        # Not a style rule: this list is the escape hatch, and an escape
        # hatch that grows is the map failing by another route.
        assert len(ALLOWED_UNASSIGNED) <= 5


class TestTheTiersAreWhatTheDocumentsClaim:
    """The coverage documents quote these marker expressions verbatim."""

    def test_cloud_deselects_every_hardware_tier(self):
        # The same four the `quick` job in hardware.yml deselects. A
        # tier added to pytest.ini and not to this string makes the
        # script's cloud number quietly stop matching CI's.
        cloud = TIER_MARKERS['cloud']
        for marker in ('occ', 'gpu', 'display', 'latex'):
            assert f'not {marker}' in cloud

    def test_the_cloud_tier_matches_the_workflow(self):
        # Read the live workflow rather than a copy of the string, so
        # the two cannot drift apart silently. The cloud tier's contract
        # moved from ci.yml's `python` job to hardware.yml's `quick` job
        # on 2026-09-07, when everything but gitleaks moved off hosted
        # runners (docs/draft-workflows/README.md); this reads whichever
        # file actually runs the tier today.
        hardware = (REPO_ROOT / '.github' / 'workflows' /
                    'hardware.yml').read_text(encoding='utf-8')
        assert f'-m "{TIER_MARKERS["cloud"]}"' in hardware, (
            'scripts/coverage_report.py TIER_MARKERS["cloud"] is '
            f'{TIER_MARKERS["cloud"]!r}, which does not appear in '
            ".github/workflows/hardware.yml's `quick` job. One of the "
            'two moved.'
        )

    def test_occ_runs_occ_marked_tests(self):
        assert 'not occ' not in TIER_MARKERS['occ']

    def test_all_applies_no_filter(self):
        assert TIER_MARKERS['all'] is None
