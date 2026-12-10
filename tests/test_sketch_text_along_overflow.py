"""
tests/test_sketch_text_along_overflow.py
========================================
#3651 "Long text on a path": text longer than its ``along=`` curve
used to stack every remaining glyph on the curve's end point. Past the
end of an open curve (and before its start) the baseline now runs on
along the end tangent; a circle, ellipse, or closed polyline wraps.

Plain tier, no OCC.
"""

from __future__ import annotations

import math

import pytest

from kenforma.sketch import Sketch
from kenforma.sketch._entities_text import (
    _CLOSE_TOL_M,
    _arc_length,
    _curve_path_si,
    _is_closed_path,
    _point_tangent,
)
from kenforma.sketch._font_outlines import layout_text
from kenforma.units import mm

LONG = 'ABCDEFGH'


def _same_loops(a, b, tol=1e-12):
    assert len(a) == len(b)
    for la, lb in zip(a, b):
        assert len(la) == len(lb)
        for (xa, ya), (xb, yb) in zip(la, lb):
            assert abs(xa - xb) <= tol and abs(ya - yb) <= tol


def test_long_text_on_a_short_line_matches_straight_text():
    sk = Sketch('s')
    line = sk.line(sk.point(0 * mm, 0 * mm), sk.point(12 * mm, 0 * mm))
    along = sk.text(LONG, at=(0 * mm, 0 * mm), height=5 * mm, along=line)
    flat = sk.text(LONG, at=(0 * mm, 0 * mm), height=5 * mm, name='Flat')
    _same_loops(along.profile_loops, flat.profile_loops)
    # The old clamp put the last five glyphs' left edges at <= 13.4 mm.
    assert max(min(p[0] for p in loop) for loop in along.profile_loops) > 0.030


def test_negative_offset_runs_back_along_the_start_tangent():
    sk = Sketch('s')
    line = sk.line(sk.point(0 * mm, 0 * mm), sk.point(12 * mm, 0 * mm))
    along = sk.text('AB', at=(-8 * mm, 0 * mm), height=5 * mm, along=line)
    flat = sk.text('AB', at=(-8 * mm, 0 * mm), height=5 * mm, name='Flat')
    _same_loops(along.profile_loops, flat.profile_loops)


def test_in_range_glyphs_do_not_move():
    sk = Sketch('s')
    line = sk.line(sk.point(0 * mm, 0 * mm), sk.point(80 * mm, 0 * mm))
    along = sk.text(LONG, at=(0 * mm, 0 * mm), height=5 * mm, along=line)
    flat = sk.text(LONG, at=(0 * mm, 0 * mm), height=5 * mm, name='Flat')
    _same_loops(along.profile_loops, flat.profile_loops)


def test_open_path_extends_along_end_tangent():
    samples, total = _arc_length([(0.0, 0.0), (0.01, 0.0), (0.01, 0.01)])
    x, y, tang = _point_tangent(samples, total, total + 0.005)
    assert (x, y) == pytest.approx((0.01, 0.015), abs=1e-15)
    assert tang == pytest.approx(math.pi / 2)
    x, y, tang = _point_tangent(samples, total, -0.004)
    assert (x, y) == pytest.approx((-0.004, 0.0), abs=1e-15)
    assert tang == pytest.approx(0.0)


def test_ends_unchanged():
    samples, total = _arc_length([(0.0, 0.0), (0.01, 0.0), (0.01, 0.01)])
    assert _point_tangent(samples, total, 0.0)[:2] == (0.0, 0.0)
    assert _point_tangent(samples, total, total)[:2] == (0.01, 0.01)


def test_closed_path_wraps():
    square = [(0.0, 0.0), (0.01, 0.0), (0.01, 0.01), (0.0, 0.01), (0.0, 0.0)]
    samples, total = _arc_length(square)
    assert total == pytest.approx(0.04)
    for s in (0.005, 0.015, 0.025):
        assert _point_tangent(samples, total, s + total, True) == pytest.approx(
            _point_tangent(samples, total, s, True), abs=1e-15)
        assert _point_tangent(samples, total, s - total, True) == pytest.approx(
            _point_tangent(samples, total, s, True), abs=1e-15)


@pytest.mark.parametrize('kind', ['circle', 'ellipse'])
def test_full_curve_paths_are_closed(kind):
    sk = Sketch('s')
    c = sk.point(0 * mm, 0 * mm)
    if kind == 'circle':
        ent = sk.circle(c, 10 * mm)
    else:
        ent = sk.ellipse(c, 12 * mm, 6 * mm)
    path = _curve_path_si(ent)
    assert path[0] == path[-1]


def test_long_text_wraps_around_a_circle():
    sk = Sketch('s')
    ring = sk.circle(sk.point(0 * mm, 0 * mm), 6 * mm)
    text = sk.text('ABCDEFGHIJKLMNOPQRSTUVWX', at=(0 * mm, 0 * mm), height=3 * mm,
                   along=ring)
    r = 0.006
    for loop in text.profile_loops:
        for x, y in loop:
            # On the ring's band; a tangent run-off would leave it.
            assert math.hypot(x, y) <= r + 0.0015


def _on_square_perim(x, y, side=0.01, tol=1e-12):
    on_x = ((abs(x) <= tol or abs(x - side) <= tol)
            and -tol <= y <= side + tol)
    on_y = ((abs(y) <= tol or abs(y - side) <= tol)
            and -tol <= x <= side + tol)
    return on_x or on_y


def test_closed_polyline_path_is_closed_and_wraps():
    # B1: sk.polyline(..., closed=True) must include the last span.
    sk = Sketch('s')
    z, side = 0 * mm, 10 * mm
    square = sk.polyline(
        [(z, z), (side, z), (side, side), (z, side)],
        closed=True,
        name='sq',
    )
    path = _curve_path_si(square)
    assert path[0] == path[-1]
    samples, total = _arc_length(path)
    assert total == pytest.approx(0.040)
    letters = 'ABCDEFGHIJKLMNOPQRSTUVWX'
    text = sk.text(letters, at=(0 * mm, 0 * mm), height=3 * mm, along=square)
    _, advances = layout_text(letters, text.font, 0.003)
    s = 0.0
    for adv in advances:
        x, y, _ = _point_tangent(samples, total, s, True)
        assert _on_square_perim(x, y)
        s += adv
    for loop in text.profile_loops:
        for x, y in loop:
            # Glyph boxes stick out a few mm; a last-edge run-off hits x ≈ −12 mm.
            assert -0.005 <= x <= 0.015
            assert -0.005 <= y <= 0.015


def test_nearly_closed_gap_follows_close_tol():
    # Gap 1e-9 m is open (run-off); a gap of _CLOSE_TOL_M still wraps.
    open_path = [
        (0.0, 0.0), (0.01, 0.0), (0.01, 0.01), (0.0, 0.01), (1e-9, 0.0),
    ]
    at_tol = [
        (0.0, 0.0), (0.01, 0.0), (0.01, 0.01), (0.0, 0.01),
        (_CLOSE_TOL_M, 0.0),
    ]
    assert not _is_closed_path(open_path)
    assert _is_closed_path(at_tol)
    samples, total = _arc_length(open_path)
    x, y, tang = _point_tangent(samples, total, total + 0.005)
    # Last span is (0, 0.01) → (1e-9, 0); overflow continues that tangent.
    expected = math.atan2(-0.01, 1e-9)
    assert tang == pytest.approx(expected)
    assert (x, y) == pytest.approx((
        1e-9 + 0.005 * math.cos(expected),
        0.005 * math.sin(expected),
    ), abs=1e-15)


def test_zero_length_end_span_uses_incoming_tangent():
    # Duplicate last vertex: overflow follows the vertical incoming span.
    samples, total = _arc_length([(0.0, 0.0), (0.0, 0.01), (0.0, 0.01)])
    x, y, tang = _point_tangent(samples, total, total + 0.005)
    assert (x, y) == pytest.approx((0.0, 0.015), abs=1e-15)
    assert tang == pytest.approx(math.pi / 2)
    # Duplicate first vertex: a negative offset follows the start span.
    samples, total = _arc_length([(0.0, 0.0), (0.0, 0.0), (0.01, 0.0)])
    x, y, tang = _point_tangent(samples, total, -0.004)
    assert (x, y) == pytest.approx((-0.004, 0.0), abs=1e-15)
    assert tang == pytest.approx(0.0)


def test_second_wrap_on_a_circle():
    sk = Sketch('s')
    ring = sk.circle(sk.point(0 * mm, 0 * mm), 6 * mm)
    samples, total = _arc_length(_curve_path_si(ring))
    for s in (0.001, 0.01, 0.03):
        assert _point_tangent(samples, total, s + 2 * total, True) == pytest.approx(
            _point_tangent(samples, total, s, True), abs=1e-15)
        assert _point_tangent(samples, total, s - 2 * total, True) == pytest.approx(
            _point_tangent(samples, total, s, True), abs=1e-15)
