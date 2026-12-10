"""#3280: example-sketch corpus hinge parity vs the committed baseline.

Baseline generated at ``1ee88ef0e0a1ea51fc9102066ae18a73a7ed9ed8``
and matched main ``65df6d99fcd8318945d11d3f69bb3594527d4611``
except the radius residuals on ``bracket`` ``hole_profile``, the
``micro_turbojet`` ``fixed_point``-only circles, and
``starfighter_wing`` ``boss_profile`` / ``bore_profile`` (#3506).
This branch also replaces the four micro-turbojet blade-row
sketches (hub/tip closed polylines, LE/TE rails; ``section_mid``
retired). Diffuser ``le`` / ``te`` were rewritten for the r–θ
row (rail span is the 6 mm z-stack, not the old axial run).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kenforma.runner import KenformaRunner
from kenforma.solver import ConstraintSolver, SolveMethod, SolverConfig

REPO = Path(__file__).resolve().parent.parent
BASELINE = Path(__file__).resolve().parent / 'data' / 'hinge_corpus_baseline.json'
TOL_M = 1e-6
GENERATED_FROM = '1ee88ef0e0a1ea51fc9102066ae18a73a7ed9ed8'
MATCHES_MAIN = '65df6d99fcd8318945d11d3f69bb3594527d4611'


def _solver():
    return ConstraintSolver(SolverConfig(
        method=SolveMethod.LBFGS, tol=1e-6, max_iter=3000,
        verbose=False, sympy_simplify=False,
    ))


def _dump_corpus():
    runner = KenformaRunner()
    solver = _solver()
    out = []
    for path in sorted((REPO / 'examples').rglob('*.kenforma')):
        tag = f'corpus:{path.relative_to(REPO)}'
        try:
            run = runner.run(str(path))
        except Exception as exc:
            out.append({'id': tag, 'error': type(exc).__name__})
            continue
        sketches = runner._extract_sketches(run.namespace) if run.namespace else []
        for i, sk in enumerate(sketches):
            try:
                sol = solver.solve(sk)
                out.append({
                    'id': f'{tag}:{i}:{getattr(sk, "name", "")}',
                    'converged': bool(sol.converged),
                    'status': sol.system_status.name,
                    'pos': {
                        n: [round(float(x), 9), round(float(y), 9)]
                        for n, (x, y) in sol.positions.items()
                    },
                })
            except Exception as exc:
                out.append({
                    'id': f'{tag}:{i}',
                    'error': type(exc).__name__,
                })
    return out


@pytest.mark.timeout(900)
def test_example_sketch_corpus_matches_baseline():
    """385 example sketches: status and positions match the baseline.

    348 WELL / 37 UNDER / 0 non-converged after the radius residuals
    and the two-guide blade-row ids.

    Generating sha: 1ee88ef0e0a1ea51fc9102066ae18a73a7ed9ed8.
    Matches main 65df6d99fcd8318945d11d3f69bb3594527d4611
    except the radius residuals recorded in the module docstring.
    Turbojet blade-row ids are the two-guide set
    (``section_mid`` retired; ``le`` / ``te`` added).
    """
    assert BASELINE.is_file(), f'missing {BASELINE}'
    assert GENERATED_FROM == '1ee88ef0e0a1ea51fc9102066ae18a73a7ed9ed8'
    assert MATCHES_MAIN == '65df6d99fcd8318945d11d3f69bb3594527d4611'
    baseline = json.loads(BASELINE.read_text(encoding='utf-8'))
    got = {row['id']: row for row in _dump_corpus()}
    want = {row['id']: row for row in baseline}
    assert set(got) == set(want), (
        f'corpus id mismatch extra={sorted(set(got) - set(want))[:8]} '
        f'missing={sorted(set(want) - set(got))[:8]}'
    )
    mismatches = []
    for key, exp in want.items():
        row = got[key]
        if row.get('error') or exp.get('error'):
            if row.get('error') != exp.get('error'):
                mismatches.append(f'{key}: error {row.get("error")} vs {exp.get("error")}')
            continue
        if row.get('converged') != exp.get('converged') or row.get('status') != exp.get('status'):
            mismatches.append(
                f'{key}: {row.get("status")}/{row.get("converged")} '
                f'vs {exp.get("status")}/{exp.get("converged")}'
            )
            continue
        names = set(row.get('pos') or {}) & set(exp.get('pos') or {})
        worst = 0.0
        for name in names:
            dx = row['pos'][name][0] - exp['pos'][name][0]
            dy = row['pos'][name][1] - exp['pos'][name][1]
            worst = max(worst, (dx * dx + dy * dy) ** 0.5)
        if worst > TOL_M:
            mismatches.append(f'{key}: pos_diff {worst:.3e} m')
    assert not mismatches, (
        f'{len(mismatches)} / {len(want)} corpus rows drifted\n'
        + '\n'.join(mismatches[:20])
    )
    assert len(want) >= 300
