"""Plain-tier tests for Wave 30 PR 1/2: _fast_subs xreplace & _sketch_solve_cache _canon."""

from __future__ import annotations

import enum
import math

import numpy as np
import pytest
import sympy as sp

from kenforma.color import ColorRegistry
from kenforma.sketch import ConstraintExpr, Sketch, SketchPlane
from kenforma.solver import ConstraintSolver, SolverConfig
from kenforma.solver.config import ConstraintSystemStatus
from kenforma.solver._sketch_solve_cache import (
    _canon,
    clear_memory_cache,
    sketch_disk_cache_scope,
    sketch_solve_cache_key,
)
from kenforma.solver.hierarchical import (
    ConstraintItem,
    HierarchicalLoop,
    _fast_subs,
    _seed_residual_rms,
)
from kenforma.solver.pcg import PCGSolver
from kenforma.solver.reduction import SympyReducer
from kenforma.solver.variables import VariableRegistry
from kenforma.units import UnitSystem, mm


class _ConstraintTag(enum.Enum):
    PRIMARY = 'primary'
    SECONDARY = 2


def test_fast_subs_exact_parity_with_sympy_subs():
    """_fast_subs matches expr.subs(values) across polynomial, trig, and constant exprs."""
    syms = [sp.Symbol(f'x{i}') for i in range(40)]
    values = {s: 0.01 * (i + 1) for i, s in enumerate(syms)}
    exprs = [
        (syms[0] - syms[1]) ** 2 + (syms[2] - syms[3]) ** 2 - sp.Float(0.0025),
        sp.sin(syms[5]) * syms[10] - sp.cos(syms[15]) * syms[20],
        sp.sqrt(syms[4] ** 2 + syms[8] ** 2) - sp.Float(0.1),
        sp.Float(0.0),
        sp.Symbol('unrelated_var') + 1.0,
    ]
    for expr in exprs:
        got = _fast_subs(expr, values)
        expected = expr.subs(values)
        if not got.free_symbols:
            assert float(got.evalf()) == pytest.approx(float(expected.evalf()), abs=1e-12)
        else:
            assert got == expected


def test_seed_residual_rms_matches_naive_subs():
    """_seed_residual_rms using _fast_subs equals naive full-dict .subs() RMS."""
    reg = VariableRegistry()
    reg.add_point('A', 0.0, 0.0, fixed=True)
    reg.add_point('B', 0.052, 0.003, fixed=False)
    reg.add_point('C', 0.050, 0.041, fixed=False)
    for k in range(15):
        reg.add_point(f'P{k}', 0.01 * k, 0.02 * k, fixed=False)

    ax, ay = reg.get('A_x').sym, reg.get('A_y').sym
    bx, by = reg.get('B_x').sym, reg.get('B_y').sym
    cx, cy = reg.get('C_x').sym, reg.get('C_y').sym
    residuals = [
        (bx - ax) ** 2 + (by - ay) ** 2 - 0.050 ** 2,
        by - ay,
        (cx - bx) ** 2 + (cy - by) ** 2 - 0.040 ** 2,
    ]
    items = [ConstraintItem(expr=None, residuals=residuals)]
    got_rms = _seed_residual_rms(items, reg)
    vals = reg.full_substitution_dict()
    naive = [float(r.subs(vals).evalf()) for r in residuals]
    expected_rms = math.sqrt(sum(v * v for v in naive) / len(naive))
    assert got_rms == pytest.approx(expected_rms, rel=1e-12, abs=1e-15)


def test_canon_supports_enum_numpy_scalars_sets_and_arrays():
    """_canon serializes Enum, np.integer, np.floating, set/frozenset, and ndarray."""
    emap = {}
    assert _canon(_ConstraintTag.PRIMARY, emap) == ['enum', '_ConstraintTag', ['s', 'primary']]
    assert _canon(_ConstraintTag.SECONDARY, emap) == ['enum', '_ConstraintTag', ['f', '2.0']]
    assert _canon(np.int64(7), emap) == ['f', '7.0']
    assert _canon(np.float32(0.25), emap) == ['f', '0.25']
    s1 = _canon({'b', 'a'}, emap)
    s2 = _canon(frozenset(('a', 'b')), emap)
    assert s1 == s2 and s1[0] == 'set'
    arr = _canon(np.asarray([1.0, 2.5]), emap)
    assert arr == ['arr', ['seq', [['f', '1.0'], ['f', '2.5']]]]


def _make_seg(name: str, bx: float, by: float) -> tuple[Sketch, object, object]:
    sk = Sketch(plane=SketchPlane.XY, units=UnitSystem('mm', 'degree'),
                registry=ColorRegistry(), name=name)
    a, b = sk.point(0.0 * mm, 0.0 * mm, name='A'), sk.point(bx * mm, by * mm, name='B')
    return sk, a, sk.line(a, b, name='L1')


def _forbid_solve(*_args, **_kwargs):
    raise AssertionError('Solver must not run on disk cache hit')


def test_disk_cache_hits_with_enum_and_numpy_constraint_params(tmp_path, monkeypatch):
    """Sketch with Enum, np.float64, and frozenset in constraint params hits disk cache."""
    monkeypatch.setenv('KENFORMA_SKETCH_CACHE_DIR', str(tmp_path))
    monkeypatch.delenv('KENFORMA_DISABLE_SKETCH_CACHE', raising=False)
    clear_memory_cache()

    def _build() -> Sketch:
        sk, a, l1 = _make_seg('enum_np_cached', 48.0, 2.0)
        c_len = sk.length(l1) == float(np.float64(50.0)) * mm
        c_len.params.update(tag=_ConstraintTag.PRIMARY, weight=np.float64(1.0),
                            flags=frozenset(('drive', 'axis')))
        sk.constrain(sk.coincident(a, sk.origin), sk.horizontal(l1), c_len)
        return sk

    solver = ConstraintSolver(SolverConfig(tol=1e-8))
    sk1 = _build()
    assert sketch_solve_cache_key(sk1, solver._build_variable_registry(sk1), solver._config)
    with sketch_disk_cache_scope():
        r1 = solver.solve(sk1)
    assert r1.converged and len(list(tmp_path.glob('*.json'))) == 1

    clear_memory_cache()
    monkeypatch.setattr(SympyReducer, 'reduce', _forbid_solve)
    monkeypatch.setattr(PCGSolver, 'solve', _forbid_solve)
    with sketch_disk_cache_scope():
        r2 = solver.solve(_build())
    assert r2.converged and r2.iterations == 0
    assert r2.positions['B'] == pytest.approx((0.050, 0.0), abs=1e-9)


def test_disk_cache_hits_already_solved_and_warning_sketches(tmp_path, monkeypatch):
    """Already-solved (moved=False) and benign-warning sketches hit disk cache."""
    monkeypatch.setenv('KENFORMA_SKETCH_CACHE_DIR', str(tmp_path))
    monkeypatch.delenv('KENFORMA_DISABLE_SKETCH_CACHE', raising=False)
    clear_memory_cache()

    def _build_exact() -> Sketch:
        sk, a, l1 = _make_seg('already_solved', 50.0, 0.0)
        sk.constrain(sk.coincident(a, sk.origin), sk.horizontal(l1), sk.length(l1) == 50.0 * mm)
        return sk

    def _build_warn() -> Sketch:
        sk, a, l1 = _make_seg('warn_underconstrained', 50.0, 0.0)
        sk.constrain(sk.coincident(a, sk.origin), sk.horizontal(l1),
                     ConstraintExpr(kind='note_hint', lhs=None))
        return sk

    solver = ConstraintSolver(SolverConfig(tol=1e-8))
    with sketch_disk_cache_scope():
        r1_exact, r1_warn = solver.solve(_build_exact()), solver.solve(_build_warn())
    assert r1_exact.converged and r1_warn.converged
    assert r1_warn.system_status == ConstraintSystemStatus.UNDERCONSTRAINED
    assert len(r1_warn.warnings) == 1
    assert len(list(tmp_path.glob('*.json'))) == 2

    clear_memory_cache()
    monkeypatch.setattr(HierarchicalLoop, 'run', _forbid_solve)
    monkeypatch.setattr(PCGSolver, 'solve', _forbid_solve)
    with sketch_disk_cache_scope():
        r2_exact, r2_warn = solver.solve(_build_exact()), solver.solve(_build_warn())
    assert r2_exact.converged and r2_exact.iterations == 0
    assert r2_warn.converged and r2_warn.iterations == 0
    assert r2_warn.warnings == r1_warn.warnings
    assert r2_warn.dof_after == r1_warn.dof_after
    assert r2_warn.system_status == r1_warn.system_status
