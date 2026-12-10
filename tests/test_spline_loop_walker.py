"""Closed-loop walker for a mixed spline and line profile.

Line ends within 1e-4 mm attach to the spline edge's own end vertex.
A 2e-4 mm gap does not. More than one open spline may share the cycle.
"""

from __future__ import annotations

from kenforma.sketch._spline_loop import (
    JOIN_TOL_M, lines_form_closed_cycle, walk_closed_spline_loop,
)


def test_join_tolerance_is_1e_4_mm():
    assert JOIN_TOL_M == 1e-7


def test_a_5e_5_mm_gap_uses_the_spline_vertex():
    """5e-5 mm is 5e-8 m, inside 1e-7 m. The line end becomes the
    spline vertex, not an independent point 5e-5 mm away.
    """
    loop = walk_closed_spline_loop([
        ('spline', 'suction', (0.0, 0.0), (0.01, 0.0)),
        ('line', 'right', (0.01 + 5e-8, 0.0), (0.01, 0.01)),
        ('line', 'top', (0.01, 0.01), (0.0, 0.01)),
        ('line', 'left', (0.0, 0.01), (0.0, 0.0)),
    ])
    assert loop is not None
    assert loop.edge_names[0] == 'suction'
    assert loop.vertices[('line', 'right', 'start')] == (0.01, 0.0)
    assert loop.vertices[('spline', 'suction', 'end')] == (0.01, 0.0)


def test_a_2e_4_mm_gap_does_not_close():
    """2e-4 mm is 2e-7 m, outside the tolerance. The loop is not dropped
    into a successful walk; the walker returns None.
    """
    loop = walk_closed_spline_loop([
        ('spline', 'suction', (0.0, 0.0), (0.01, 0.0)),
        ('line', 'right', (0.01 + 2e-7, 0.0), (0.01, 0.01)),
        ('line', 'top', (0.01, 0.01), (0.0, 0.01)),
        ('line', 'left', (0.0, 0.01), (0.0, 0.0)),
    ])
    assert loop is None


def test_construction_lines_are_not_a_profile_cycle():
    """N5: ``sk.construction`` lines do not break a four-line cycle."""
    from kenforma.color import ColorRegistry
    from kenforma.sketch import Sketch, SketchPlane
    from kenforma.units import UnitSystem, degree, meter

    sk = Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem(length=meter, angle=degree),
        registry=ColorRegistry(),
        name='cycle',
    )
    a = sk.point(0 * meter, 0 * meter, name='A')
    b = sk.point(1 * meter, 0 * meter, name='B')
    c = sk.point(1 * meter, 1 * meter, name='C')
    d = sk.point(0 * meter, 1 * meter, name='D')
    sk.line(a, b, name='l1')
    sk.line(b, c, name='l2')
    sk.line(c, d, name='l3')
    sk.line(d, a, name='l4')
    diagonal = sk.line(a, c, name='diag')
    sk.construction(diagonal, name='CL_diag')
    assert lines_form_closed_cycle(sk) is True


def test_two_open_splines_and_a_trailing_edge_line_are_one_cycle():
    loop = walk_closed_spline_loop([
        ('spline', 'suction', (0.0, 0.0), (0.04, 0.002)),
        ('line', 'te', (0.04, 0.002), (0.04, -0.002)),
        ('spline', 'pressure', (0.04, -0.002), (0.0, 0.0)),
    ])
    assert loop is not None
    assert set(loop.edge_names) == {'suction', 'te', 'pressure'}
    assert loop.vertices[('line', 'te', 'start')] == (0.04, 0.002)
    assert loop.vertices[('spline', 'suction', 'end')] == (0.04, 0.002)
