"""
tests/test_sketch_dimension_at.py
=================================
K5: ``at=`` label placement on a sketch dimension.

Spec: ``docs/ux/sketch-smart-dimension.md`` D1 — optional factory
keyword ``at=(x, y)``, an offset from the measured midpoint in the
file's unit. Stored on the dimension and re-read from authored
``.kenforma`` source (the kernel has no source writer). ``at=``
never affects the solve.
"""

from __future__ import annotations

import struct
import textwrap

import pytest

from kenforma.color import ColorRegistry
from kenforma.sketch import Sketch, SketchPlane
from kenforma.solver import ConstraintSolver, SolveMethod, SolverConfig
from kenforma.units import UnitSystem, degree, execute_kenforma_source, mm


@pytest.fixture
def sk():
    return Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
    )


@pytest.fixture
def solver():
    return ConstraintSolver(SolverConfig(
        method=SolveMethod.LBFGS, tol=1e-6, max_iter=3000,
        verbose=False, sympy_simplify=False,
    ))


def _pack_positions(positions):
    return b''.join(
        struct.pack(
            '<dd',
            float(positions[name][0]),
            float(positions[name][1]),
        )
        for name in sorted(positions)
    )


def _driven_line(sketch, *, at=None):
    a = sketch.point(0.0 * mm, 0.0 * mm, name='A')
    b = sketch.point(3.0 * mm, 0.0 * mm, name='B')
    line = sketch.line(a, b, name='L')
    dim = sketch.length(line, at=at) == 10.0 * mm
    sketch.constrain(sketch.fixed_point(a), sketch.horizontal(line), dim)
    return dim


def test_at_stores_the_label_offset(sk, solver):
    """``at=`` is stored and re-read from authored source.

    The driving length starts at 3 mm and solves to 10 mm. The same
    drive with and without ``at=`` produces byte-identical positions.
    """
    offset = (4.0 * mm, 6.0 * mm)
    dim = _driven_line(sk, at=offset)

    assert dim.label_at is not None
    assert float(dim.label_at[0].to(mm).magnitude) == pytest.approx(4.0)
    assert float(dim.label_at[1].to(mm).magnitude) == pytest.approx(6.0)

    source = textwrap.dedent('''\
        from kenforma.color import ColorRegistry
        from kenforma.sketch import Sketch, SketchPlane
        from kenforma.units import UnitSystem, mm

        sk = Sketch(
            plane=SketchPlane.XY,
            units=UnitSystem('mm', 'degree'),
            registry=ColorRegistry(),
        )
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(3.0 * mm, 0.0 * mm, name='B')
        line = sk.line(a, b, name='L')
        sk.constrain(
            sk.fixed_point(a),
            sk.horizontal(line),
            sk.length(line, at=(4 * mm, 6 * mm)) == 10.0 * mm,
        )
        ''')
    namespace = execute_kenforma_source(source)
    reread = namespace['sk']
    stored = next(c for c in reread.constraints if c.kind == 'length')
    assert stored.label_at is not None
    assert float(stored.label_at[0].to(mm).magnitude) == pytest.approx(4.0)
    assert float(stored.label_at[1].to(mm).magnitude) == pytest.approx(6.0)

    other = Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
    )
    _driven_line(other, at=None)

    with_at = solver.solve(sk)
    without_at = solver.solve(other)
    assert with_at.converged, with_at.summary()
    assert without_at.converged, without_at.summary()
    assert _pack_positions(with_at.positions) == _pack_positions(
        without_at.positions)


def test_at_is_omitted_until_placed(sk):
    """D1: the keyword is omitted until the author places the label."""
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(10.0 * mm, 0.0 * mm, name='B')
    line = sk.line(a, b, name='L')
    dim = sk.length(line) == 10.0 * mm
    assert dim.label_at is None


def test_at_on_distance_angle_and_radius_does_not_enter_the_residual(sk, solver):
    """``at=`` is stored on every dimension kind and is not a residual."""
    o = sk.point(0.0 * mm, 0.0 * mm, name='O')
    p = sk.point(8.0 * mm, 0.0 * mm, name='P')
    q = sk.point(0.0 * mm, 6.0 * mm, name='Q')
    first = sk.line(o, p, name='first')
    second = sk.line(o, q, name='second')
    circle = sk.circle(o, 5.0 * mm, name='C')
    offset = (1.0 * mm, 2.0 * mm)
    dist = sk.distance(o, p, at=offset) == 8.0 * mm
    ang = sk.angle(first, second, at=offset) == 90.0 * degree
    rad = sk.radius(circle, at=offset) == 5.0 * mm
    assert dist.label_at is not None
    assert ang.label_at is not None
    assert rad.label_at is not None
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p), sk.fixed_point(q),
                 dist, ang, rad)
    result = solver.solve(sk)
    assert result.converged, result.summary()
    ox, oy = result.positions['O']
    px, py = result.positions['P']
    qx, qy = result.positions['Q']
    assert abs(px - ox) == pytest.approx(0.008, abs=1e-9)
    assert abs(qy - oy) == pytest.approx(0.006, abs=1e-9)
    assert abs(py - oy) == pytest.approx(0.0, abs=1e-9)
    assert abs(qx - ox) == pytest.approx(0.0, abs=1e-9)
