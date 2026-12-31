"""Plain-tier tests for Wave 34 PR 2/2: Sketch.__deepcopy__ via _fast_deepcopy."""

from __future__ import annotations

import copy

import pytest

from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.part import _part_rollback_copy as rollback_copy
from kenforma.sketch import Sketch, SketchPlane
from kenforma.solver import ConstraintSolver, SolverConfig
from kenforma.units import UnitSystem, degree, mm


def _build_rich_sketch() -> Sketch:
    sk = Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
        name='w34_rich',
    )
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(40.0 * mm, 0.0 * mm, name='B')
    c = sk.point(40.0 * mm, 20.0 * mm, name='C')
    l1 = sk.line(a, b, name='L1')
    l2 = sk.line(b, c, name='L2')
    sk.circle(sk.point(10.0 * mm, 10.0 * mm, name='C0'), 4.0 * mm, name='Circ1')
    sk.arc(
        sk.point(25.0 * mm, 10.0 * mm, name='A0'),
        5.0 * mm,
        0.0 * degree,
        90.0 * degree,
        name='Arc1',
    )
    sk.polyline(
        [(0.0 * mm, 0.0 * mm), (5.0 * mm, 0.0 * mm), (5.0 * mm, 5.0 * mm)],
        name='Poly1',
    )
    sk.constrain(
        sk.coincident(a, sk.origin),
        sk.horizontal(l1),
        sk.vertical(l2),
        sk.length(l1) == 40.0 * mm,
        sk.length(l2) == 20.0 * mm,
    )
    return sk


def test_sketch_deepcopy_uses_fast_deepcopy_and_isolates_all_entities(monkeypatch):
    """copy.deepcopy(sketch) routes through _fast_deepcopy and isolates all state."""
    calls = {'n': 0}
    orig_fast = rollback_copy._fast_deepcopy

    def _spy(obj, memo):
        calls['n'] += 1
        return orig_fast(obj, memo)

    monkeypatch.setattr(rollback_copy, '_fast_deepcopy', _spy)

    sk = _build_rich_sketch()
    sk._solve_cache_id = 'stale-token'
    cloned = copy.deepcopy(sk)

    assert calls['n'] >= 1
    assert cloned is not sk
    assert not hasattr(cloned, '_solve_cache_id')

    # Mutate points, lines, circles, arcs, polylines, and constraints on clone
    cloned._points['B']._x = 0.099
    cloned._lines.clear()
    cloned._circles.clear()
    cloned._arcs.clear()
    cloned._polylines.clear()
    cloned._constraints.clear()

    assert sk._points['B'].x == pytest.approx(0.040, abs=1e-9)
    assert 'L1' in sk._lines and 'Circ1' in sk._circles
    assert 'Arc1' in sk._arcs and 'Poly1' in sk._polylines
    assert len(sk._constraints) == 5


def test_sketch_deepcopy_solves_independently_and_with_part_independent_copy():
    """Copied sketch and Part.independent_copy() solve cleanly without sharing state."""
    part = Part(
        name='w34_part',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane, name='Profile')
    def profile(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(48.0 * mm, 2.0 * mm, name='B')
        l1 = sk.line(a, b, name='L1')
        sk.constrain(sk.coincident(a, sk.origin), sk.horizontal(l1), sk.length(l1) == 50.0 * mm)
        return sk

    part.extrude(profile, depth=10.0 * mm, name='Pad')
    clone_part = part.independent_copy()

    sk_orig = part._features[0].params['sketch']
    sk_copy = copy.deepcopy(sk_orig)
    sk_clone = clone_part._features[0].params['sketch']

    res = ConstraintSolver(SolverConfig(tol=1e-8)).solve(sk_copy)
    assert res.converged
    assert res.positions['B'] == pytest.approx((0.050, 0.0), abs=1e-9)

    sk_clone._points['B']._x = 0.123
    # Solving sk_copy and mutating sk_clone must not mutate sk_orig (authored at 48 mm)
    assert sk_orig._points['B'].x == pytest.approx(0.048, abs=1e-9)
