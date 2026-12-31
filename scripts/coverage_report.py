#!/usr/bin/env python3
"""
scripts/coverage_report.py
==========================
Line coverage for ``kenforma/``, per hardware tier, with the owning seat
named for every module.

Owned by the QA seat (docs/team-plan.md §2, seat Q). ``pytest-cov`` is
already in setup.py's ``dev`` extra; this script is the documented way to
invoke it so the numbers are comparable between runs, between machines
and between tiers.

Usage
-----
    # The pure-Python tier, the one hardware.yml's `quick` job runs on
    # every pull request:
    python scripts/coverage_report.py --tier cloud

    # With pythonocc-core available (conda env, or the laptop runner):
    python scripts/coverage_report.py --tier occ

    # Everything the interpreter can reach, no marker filter:
    python scripts/coverage_report.py --tier all

    # Re-summarise without re-running the suite:
    python scripts/coverage_report.py --from-json coverage-cloud.json

Each tier writes ``coverage-<tier>.json`` next to the working directory
and prints an overall percentage plus the least-covered modules.

Wiring this into CI
-------------------
Deliberately NOT a workflow edit — seats cannot push under
``.github/workflows/``. When someone with the ``workflow`` scope wants it
in CI, the step is:

    - name: Coverage
      run: python scripts/coverage_report.py --tier cloud --fail-under 0

``--fail-under`` is accepted and defaults to 0, i.e. reporting only. Pick
a real floor once the numbers below have been acted on; setting one today
would either be so low it is meaningless or so high it blocks work that
nobody has scheduled yet.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent

#: Marker expression per tier. `all` applies no filter at all, so what it
#: measures depends on what the interpreter has installed.
#:
#: `cloud` mirrors the `quick` job in .github/workflows/hardware.yml
#: exactly, including its `not latex` — a coverage number for that tier
#: is only comparable to CI if the selection is the same string. Moved
#: here from ci.yml's `python` job on 2026-09-07, when everything but
#: gitleaks moved off hosted runners; `test_the_cloud_tier_matches_the_
#: workflow` in tests/test_coverage_ownership_map.py enforces it against
#: whichever file is current. `occ` and `all` are not CI jobs and
#: deliberately stay wider: they measure what an interpreter can reach,
#: so a machine that has TeX should run the latex tier rather than
#: deselect it.
TIER_MARKERS = {
    'cloud': 'not occ and not gpu and not display and not latex',
    'occ':   'not gpu and not display',
    'all':   None,
}

#: Directory / file prefix → owning seat, from docs/team-plan.md §2.
#: Longest prefix wins, so the specific entries above the general ones.
SEAT_BY_PREFIX: list[tuple[str, str]] = [
    ('kenforma/ai/',                         'seat 6 (AI)'),
    ('kenforma/collab/',                     'seat 6 (AI)'),
    ('kenforma/diagnostics/',                'seat 6 (AI)'),
    ('kenforma/mcp/',                        'seat 6 (AI)'),
    ('kenforma/drawing/view/_hidden_line.py','seat 2 (OCC)'),
    ('kenforma/drawing/view/_section_cut.py','seat 2 (OCC)'),
    ('kenforma/drawing/view/_detail_clip.py','seat 2 (OCC)'),
    ('kenforma/drawing/binding/',            'seat 2 (OCC)'),
    ('kenforma/export/step.py',              'seat 2 (OCC)'),
    ('kenforma/export/_step/',               'seat 2 (OCC)'),
    ('kenforma/analysis/',                   'seat 2 (OCC)'),
    ('kenforma/_native/occ_bridge.py',       'seat 2 (OCC)'),
    ('kenforma/drawing/autodim/_rules.py',   'seat 3 (drawings)'),
    ('kenforma/drawing/annotation/',         'seat 3 (drawings)'),
    ('kenforma/drawing/backend/',            'seat 3 (drawings)'),
    ('kenforma/drawing/layout/',             'seat 3 (drawings)'),
    ('kenforma/drawing/document.py',         'seat 3 (drawings)'),
    ('kenforma/drawing/sheet.py',            'seat 3 (drawings)'),
    ('kenforma/drawing/',                    'seat 3 (drawings)'),
    ('kenforma/ui/gl/',                      'seat 4 (GPU)'),
    ('kenforma/gpu/',                        'seat 4 (GPU)'),
    ('kenforma/optimize/',                   'seat 4 (GPU)'),
    ('kenforma/bvh.py',                      'seat 4 (GPU)'),
    ('kenforma/color/',                      'seat 4 (GPU)'),
    ('kenforma/render/',                     'seat 4 (GPU)'),
    ('kenforma/runner.py',                   'seat 5 (UI/CLI)'),
    # Project configuration (kenforma.toml). Read by the drawing
    # and STEP defaults but owned here: seat 5 added it in round
    # ten and holds the loader and its tests.
    ('kenforma/config.py',                   'seat 5 (UI/CLI)'),
    ('kenforma/blender/',                    'seat 5 (UI/CLI)'),
    ('kenforma/ui/',                         'seat 5 (UI)'),
    # The clash pool is the product interference path. Kernel reviews
    # the decision in kenforma/assembly/clash.py, which the worker calls.
    ('kenforma/tools/',                      'seat 5 (UI)'),
    ('kenforma/sketch/',                     'seat 1 (kernel)'),
    ('kenforma/sketch3d/',                   'seat 1 (kernel)'),
    ('kenforma/part/',                       'seat 1 (kernel)'),
    ('kenforma/features/',                   'seat 1 (kernel)'),
    ('kenforma/geometry/',                   'seat 1 (kernel)'),
    ('kenforma/solver/',                     'seat 1 (kernel)'),
    ('kenforma/_native/solver_bridge.py',    'seat 1 (kernel)'),
    ('kenforma/assembly/',                   'seat 1 (kernel)'),
    # Minimal ISO fastener catalogue + insert_fastener (#4486 G4b).
    ('kenforma/fasteners/',                  'seat 1 (kernel)'),
    ('kenforma/units/',                      'seat 1 (kernel)'),
    ('kenforma/polygon_validation.py',       'seat 1 (kernel)'),
    ('kenforma/build_order.py',              'seat 1 (kernel)'),
    ('kenforma/parameters.py',               'seat 1 (kernel)'),
    ('kenforma/utils/',                      'seat 1 (kernel)'),
    # Process-start XLA preallocate gate. Kernel owns JAX.
    ('kenforma/_jax_env.py',                 'seat 1 (kernel)'),
    # Optional C++20 + OpenMP native accelerator foundation.
    ('kenforma/_native/',                    'seat 1 (kernel)'),
    # The top-level catalogue modules. Assigned by the coordinator in
    # round eight; they had been landing in `unassigned` since the map
    # was written, which the 2026-09-06 round-seven baseline §5 flagged.
    ('kenforma/flange.py',                   'seat 1 (kernel)'),
    ('kenforma/oring.py',                    'seat 1 (kernel)'),
    ('kenforma/pipe.py',                     'seat 1 (kernel)'),
    # Pipe-routing M1 primitive (Part.pipe_run / fillet_route).
    ('kenforma/routing/',                    'seat 1 (kernel)'),
    # Sheet-metal unfold API (#4662, l39_664).
    ('kenforma/sheet_metal/',                'seat 1 (kernel)'),
    # Pure-Python CAM, mold, tolerance, physics, toolbox, additive & PLM engines.
    ('kenforma/cam/',                        'seat 1 (kernel)'),
    ('kenforma/mold/',                       'seat 1 (kernel)'),
    ('kenforma/tolerance/',                  'seat 1 (kernel)'),
    ('kenforma/physics/',                    'seat 1 (kernel)'),
    ('kenforma/toolbox/',                    'seat 1 (kernel)'),
    ('kenforma/additive/',                   'seat 1 (kernel)'),
    ('kenforma/plm/',                        'seat 1 (kernel)'),
    ('kenforma/rtj.py',                      'seat 1 (kernel)'),
    ('kenforma/sae_port.py',                 'seat 1 (kernel)'),
    ('kenforma/thread.py',                   'seat 1 (kernel)'),
    ('kenforma/hole.py',                     'seat 1 (kernel)'),
    ('kenforma/hole_data.py',                'seat 1 (kernel)'),
    ('kenforma/export/',                     'seat 2 (OCC)'),
    # Product FEM path (MOOSE). The hand-written decks under fem/ stay
    # examples; this package is the study mesh and linear-static study.
    ('kenforma/fem/',                        'FEM'),
    # P&ID toolchain. Lead 2 owns the package, the demo_loop example,
    # and tests/test_pid_*.py (Andrew approved the public API 2026-11-26).
    ('kenforma/pid/',                        'Lead 2'),
]


def owning_seat(path: str) -> str:
    """The seat that owns `path`, by the longest matching prefix."""
    best = ''
    seat = 'unassigned'
    for prefix, owner in SEAT_BY_PREFIX:
        if path.startswith(prefix) and len(prefix) > len(best):
            best, seat = prefix, owner
    return seat


def run_suite(tier: str, json_path: Path) -> int:
    """Run the suite for `tier` under coverage. Returns pytest's exit code."""
    cmd = [
        sys.executable, '-m', 'pytest', 'tests', '-q',
        '--cov=kenforma',
        '--cov-report=', f'--cov-report=json:{json_path}',
    ]
    marker = TIER_MARKERS[tier]
    if marker:
        cmd += ['-m', marker]
    print(f'$ {" ".join(cmd)}\n', flush=True)
    return subprocess.call(cmd, cwd=REPO_ROOT)


def summarise(json_path: Path, worst: int) -> float:
    data  = json.loads(json_path.read_text(encoding='utf-8'))
    files = data['files']
    total = data['totals']['percent_covered']

    print(f'\noverall line coverage: {total:.1f}% '
          f'({data["totals"]["covered_lines"]}/'
          f'{data["totals"]["num_statements"]} statements, '
          f'{len(files)} modules)\n')

    ranked = sorted(
        (
            (f['summary']['percent_covered'],
             f['summary']['num_statements'],
             f['summary']['missing_lines'],
             name)
            for name, f in files.items()
            # A module with no statements cannot be under-covered.
            if f['summary']['num_statements'] > 0
        ),
        key=lambda row: (row[0], -row[1]),
    )

    print(f'{"module":52} {"cov":>6} {"stmts":>6} {"miss":>6}  owner')
    print('-' * 100)
    for pct, stmts, missing, name in ranked[:worst]:
        print(f'{name:52} {pct:5.1f}% {stmts:6} {missing:6}  {owning_seat(name)}')
    return total


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--tier', choices=sorted(TIER_MARKERS), default='cloud')
    ap.add_argument('--worst', type=int, default=10,
                    help='how many least-covered modules to list (default 10)')
    ap.add_argument('--from-json', type=Path,
                    help='summarise an existing coverage json, no test run')
    ap.add_argument('--fail-under', type=float, default=0.0,
                    help='exit non-zero below this overall percentage '
                         '(default 0, i.e. report only)')
    args = ap.parse_args()

    if args.from_json:
        total = summarise(args.from_json, args.worst)
    else:
        json_path = REPO_ROOT / f'coverage-{args.tier}.json'
        rc = run_suite(args.tier, json_path)
        if rc != 0:
            print(f'\npytest exited {rc}; coverage numbers below are from a '
                  f'run that was not green.', file=sys.stderr)
        total = summarise(json_path, args.worst)
        if rc != 0:
            return rc

    if total < args.fail_under:
        print(f'\nFAIL: {total:.1f}% is below --fail-under {args.fail_under}')
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
