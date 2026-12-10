#!/usr/bin/env python3
"""#3266: dump sketch solves, or check the O/P/Q sweep against as-drawn.

The product test is ``tests/test_solver_hinge_as_drawn.py``. This
script dumps corpus / sweep JSON for a head-vs-main report.

    python scripts/angle_hinge_position_parity.py dump > /tmp/hinge_dump.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from kenforma.color import ColorRegistry
from kenforma.runner import KenformaRunner
from kenforma.solver import ConstraintSolver, SolveMethod, SolverConfig

TOL_M = 1e-6
ROOT = Path(__file__).resolve().parents[1]


def _solver():
    return ConstraintSolver(SolverConfig(
        method=SolveMethod.LBFGS, tol=1e-6, max_iter=3000,
        verbose=False, sympy_simplify=False,
    ))


def _rec(tag, result):
    return {
        'id': tag,
        'converged': bool(result.converged),
        'status': result.system_status.name,
        'pos': {n: [float(x), float(y)] for n, (x, y) in result.positions.items()},
    }


def dump_corpus():
    runner = KenformaRunner()
    out = []
    for path in sorted((ROOT / 'examples').rglob('*.kenforma')):
        try:
            run = runner.run(str(path))
        except Exception as exc:
            out.append({
                'id': f'corpus:{path.relative_to(ROOT)}',
                'error': type(exc).__name__,
            })
            continue
        sketches = runner._extract_sketches(run.namespace) if run.namespace else []
        rel = path.relative_to(ROOT)
        for i, sk in enumerate(sketches):
            try:
                sol = _solver().solve(sk)
                out.append(_rec(
                    f'corpus:{rel}:{i}:{getattr(sk, "name", "")}', sol,
                ))
            except Exception as exc:
                out.append({'id': f'corpus:{rel}:{i}', 'error': type(exc).__name__})
    return out


def dump_sweep():
    # Imported lazily so the script still dumps corpus if tests are absent.
    from tests.test_solver_hinge_as_drawn import (
        build_case, case_id, iter_sweep_cases,
    )
    out = []
    solver = _solver()
    for n, kw in iter_sweep_cases():
        tag = case_id(n, kw)
        try:
            sk, _drawn = build_case(kw)
            out.append(_rec(tag, solver.solve(sk)))
        except Exception as exc:
            out.append({'id': tag, 'error': type(exc).__name__})
    return out


def dump_all():
    return {'tol_m': TOL_M, 'corpus': dump_corpus(), 'sweep': dump_sweep()}


def _pos_diff(a, b):
    names = set(a) & set(b)
    worst = 0.0
    for name in names:
        dx = a[name][0] - b[name][0]
        dy = a[name][1] - b[name][1]
        worst = max(worst, (dx * dx + dy * dy) ** 0.5)
    return worst


def compare(head, main):
    def idx(rows):
        return {r['id']: r for r in rows}

    report = {'tol_m': TOL_M, 'corpus': {}, 'sweep': {}}
    for bucket in ('corpus', 'sweep'):
        H, M = idx(head[bucket]), idx(main[bucket])
        keys = sorted(set(H) | set(M))
        identical = 0
        status_change = []
        position_change = []
        other = []
        for key in keys:
            h, m = H.get(key), M.get(key)
            if h is None or m is None:
                other.append({'id': key, 'why': 'missing', 'head': h, 'main': m})
                continue
            if 'error' in h or 'error' in m:
                if h.get('error') == m.get('error'):
                    identical += 1
                else:
                    other.append({'id': key, 'head': h, 'main': m})
                continue
            pdiff = _pos_diff(h.get('pos') or {}, m.get('pos') or {})
            same_status = h.get('converged') == m.get('converged') and (
                h.get('status') == m.get('status')
            )
            if same_status and pdiff <= TOL_M:
                identical += 1
            elif not same_status:
                status_change.append({
                    'id': key,
                    'head': h.get('status'),
                    'main': m.get('status'),
                    'head_conv': h.get('converged'),
                    'main_conv': m.get('converged'),
                    'pos_diff_m': pdiff,
                })
            else:
                position_change.append({
                    'id': key,
                    'status': h.get('status'),
                    'pos_diff_m': pdiff,
                })
        report[bucket] = {
            'total': len(keys),
            'identical': identical,
            'status_change': status_change,
            'position_change': position_change,
            'other': other,
        }
    return report


def main(argv):
    if len(argv) >= 2 and argv[1] == 'dump':
        json.dump(dump_all(), sys.stdout, separators=(',', ':'))
        sys.stdout.write('\n')
        return 0
    if len(argv) >= 4 and argv[1] == 'compare':
        head = json.loads(Path(argv[2]).read_text(encoding='utf-8'))
        main_d = json.loads(Path(argv[3]).read_text(encoding='utf-8'))
        report = compare(head, main_d)
        json.dump(report, sys.stdout, indent=2)
        sys.stdout.write('\n')
        return 0
    print('usage: dump | compare HEAD.json MAIN.json', file=sys.stderr)
    return 2


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
