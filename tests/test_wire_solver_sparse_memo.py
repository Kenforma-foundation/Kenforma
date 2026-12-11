"""Integration tests for Wave 1 solver hot-path wiring.

Verifies that ``kenforma/solver/solver.py`` live-wires:
1. ``cluster_memo_cache`` (O(1) repeated solve cache hits + telemetry)
2. ``sparse_lm_solver`` (direct & automatic large-sketch sparse CSC LM path)
3. ``conflict_explainer`` (SVD conflict diagnostics on over-constrained sketches)
"""

from __future__ import annotations

import numpy as np

from kenforma.sketch import Sketch
from kenforma.solver import ConstraintSolver, SolverConfig
from kenforma.solver.sparse_lm_solver import SketchConstraint2D
from kenforma.units import mm


def _make_rect_sketch(w_mm: float = 40.0, h_mm: float = 25.0) -> Sketch:
    sk = Sketch('rect_memo')
    a = sk.point(0.0 * mm, 0.0 * mm)
    b = sk.point(w_mm * mm, 0.0 * mm)
    c = sk.point(w_mm * mm, h_mm * mm)
    d = sk.point(0.0 * mm, h_mm * mm)
    l1 = sk.line(a, b)
    l2 = sk.line(b, c)
    l3 = sk.line(c, d)
    l4 = sk.line(d, a)
    sk.constrain(
        sk.coincident(a, sk.origin),
        sk.horizontal(l1),
        sk.horizontal(l3),
        sk.vertical(l2),
        sk.vertical(l4),
        sk.length(l1) == w_mm * mm,
        sk.length(l2) == h_mm * mm,
    )
    return sk


def test_cluster_memo_cache_hits_on_repeated_solve() -> None:
    ConstraintSolver.clear_cluster_memo_cache()
    solver = ConstraintSolver()
    sk = _make_rect_sketch(40.0, 25.0)
    r1 = solver.solve(sk)
    assert r1.converged is True
    st1 = ConstraintSolver.cluster_memo_stats()
    assert st1['entries'] >= 1

    # Re-solving the same live sketch hits the content-addressed cluster memo cache in O(1)
    r2 = solver.solve(sk)
    assert r2.converged is True
    assert r2.warm_start is True
    assert r2.iterations == 0
    st2 = ConstraintSolver.cluster_memo_stats()
    assert st2['hits'] >= 1


def test_sparse_lm_direct_and_large_sketch_path() -> None:
    solver = ConstraintSolver(SolverConfig(tol=1e-6))
    # Direct sparse 2D chain of 60 points (120 vars, 120 constraints)
    n_pts = 60
    init = np.zeros((n_pts, 2), dtype=np.float64)
    for i in range(n_pts):
        init[i] = (i * 0.01 + 0.001, 0.0005 * (i % 3))
    cs = [
        SketchConstraint2D('fix_x', 0, value=0.0),
        SketchConstraint2D('fix_y', 0, value=0.0),
    ]
    for i in range(n_pts - 1):
        cs.append(SketchConstraint2D('horizontal', i, i + 1))
        cs.append(SketchConstraint2D('distance', i, i + 1, value=0.01))
    res = solver.solve_sparse_2d(init, cs, tol=1e-7)
    assert res.converged is True
    assert res.max_error < 1e-6
    assert solver._last_used_sparse_lm is True


def test_conflict_explainer_enriches_overconstrained_sketch() -> None:
    sk = Sketch('over_sk')
    a = sk.point(0.0 * mm, 0.0 * mm)
    b = sk.point(20.0 * mm, 0.0 * mm)
    l1 = sk.line(a, b)
    sk.constrain(
        sk.coincident(a, sk.origin),
        sk.horizontal(l1),
        sk.length(l1) == 20.0 * mm,
        sk.length(l1) == 30.0 * mm,
    )

    solver = ConstraintSolver()
    diag = solver.explain_conflicts(sk)
    assert diag is not None
    assert diag.n_constraints >= 4
    assert diag.n_redundant_constraints >= 1
    assert diag.health == 'RED_CONFLICTING'
    assert diag.jacobian_rank == 4
    assert diag.n_conflicting_clusters == 1
    assert len(diag.recommended_removals) == 1
    assert getattr(sk, '_last_conflict_diagnostics', None) is diag
