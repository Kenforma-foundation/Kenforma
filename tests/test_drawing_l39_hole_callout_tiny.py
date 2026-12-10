"""
tests/test_drawing_l39_hole_callout_tiny.py
===========================================
L39 #62: a hole-callout length that rounds to zero keeps two
significant digits instead of lettering ``0`` / ``.000`` (Andrew,
11:47 CST: Option A of briefs/needs_andrew_hole_callout_fmt_len.md).

On main ``_fmt_len`` rounded to ``precision`` places (mm 1, inch 3),
so a 0.04 mm hole lettered ``⌀0 ↧ 5`` and a 0.0004 in hole
``⌀.000 ↧ .250``. The fallback applies only when the rounded text is
all zeros; every other value is byte-identical. No new wording.

Literal pins on ``format_hole_callout`` (every length field: diameter,
depth, counterbore, countersink, spotface) and on the presentation
hole-stack text, which calls it. No Qt.

Mutant table:

=====  ==========================================  ==============================
id     mutant                                      pin
=====  ==========================================  ==============================
A1     never fall back (main)                      ``test_tiny_length``
A2     always use significant digits               ``test_control_is_unchanged``
A3     three significant digits                    ``test_tiny_length`` (inch)
A4     one significant digit                       ``test_tiny_length`` (inch)
=====  ==========================================  ==============================
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from kenforma.drawing.annotation.hole_callout import format_hole_callout
from kenforma.geometry.presentation_view import _hole_stack_text

MM = 1e-3
IN = 0.0254


def _p(kind, **kw):
    return dict(hole_kind=kind, **kw)


TINY = [
    (_p('simple', hole_diameter_si=0.04 * MM, hole_depth_si=5 * MM), 'mm', '⌀0.04 ↧ 5'),
    (_p('simple', hole_diameter_si=0.004 * MM, hole_depth_si=5 * MM), 'mm', '⌀0.004 ↧ 5'),
    (_p('simple', hole_diameter_si=0.0004 * MM, hole_depth_si=5 * MM), 'mm', '⌀0.0004 ↧ 5'),
    (_p('simple', hole_diameter_si=3 * MM, hole_depth_si=0.04 * MM), 'mm', '⌀3 ↧ 0.04'),
    (_p('simple', hole_diameter_si=0.0004 * IN, hole_depth_si=0.25 * IN), 'inch', '⌀.00040 ↧ .250'),
    (_p('simple', hole_diameter_si=0.00004 * IN, hole_depth_si=0.25 * IN), 'inch', '⌀.000040 ↧ .250'),
    (_p('counterbore', hole_diameter_si=3 * MM, hole_depth_si=5 * MM,
        hole_counterbore_dia_si=0.04 * MM, hole_counterbore_depth_si=0.004 * MM),
     'mm', '⌀3 ↧ 5 ⌴ ⌀0.04 ↧ 0.004'),
    (_p('counterbore', hole_diameter_si=0.25 * IN, hole_depth_si=0.25 * IN,
        hole_counterbore_dia_si=0.0004 * IN, hole_counterbore_depth_si=0.00004 * IN),
     'inch', '⌀.250 ↧ .250 ⌴ ⌀.00040 ↧ .000040'),
    (_p('countersink', hole_diameter_si=3 * MM, hole_depth_si=5 * MM,
        hole_countersink_dia_si=0.04 * MM, hole_countersink_angle_deg=90),
     'mm', '⌀3 ↧ 5 ⌵ ⌀0.04 × 90°'),
    (_p('spotface', hole_diameter_si=3 * MM, hole_depth_si=5 * MM,
        hole_spotface_dia_si=0.04 * MM, hole_spotface_depth_si=0.004 * MM),
     'mm', '⌀3 ↧ 5 ⌴ SF ⌀0.04 ↧ 0.004'),
]

CONTROL = [
    (_p('simple', hole_diameter_si=0.05 * MM, hole_depth_si=5 * MM), 'mm', '⌀0.1 ↧ 5'),
    (_p('simple', hole_diameter_si=10 * MM, hole_depth_si=5 * MM), 'mm', '⌀10 ↧ 5'),
    (_p('simple', hole_diameter_si=6.6 * MM, hole_depth_si=12.5 * MM), 'mm', '⌀6.6 ↧ 12.5'),
    (_p('simple', hole_diameter_si=0.0005 * IN, hole_depth_si=0.25 * IN), 'inch', '⌀.001 ↧ .250'),
    (_p('simple', hole_diameter_si=0.25 * IN, hole_depth_si=0.25 * IN), 'inch', '⌀.250 ↧ .250'),
    (_p('simple', hole_diameter_si=1 * IN, hole_depth_si=0.5625 * IN), 'inch', '⌀1.000 ↧ .562'),
    (_p('counterbore', hole_diameter_si=3 * MM, hole_depth_si=5 * MM,
        hole_counterbore_dia_si=6 * MM, hole_counterbore_depth_si=2.5 * MM),
     'mm', '⌀3 ↧ 5 ⌴ ⌀6 ↧ 2.5'),
]


@pytest.mark.parametrize('params, units, want', TINY)
def test_tiny_length(params, units, want):
    assert format_hole_callout(params, units=units) == want


@pytest.mark.parametrize('params, units, want', CONTROL)
def test_control_is_unchanged(params, units, want):
    assert format_hole_callout(params, units=units) == want


@pytest.mark.parametrize('units, params, want', [
    ('mm', TINY[0][0], '⌀0.04 ↧ 5'),
    ('inch', TINY[4][0], '⌀.00040 ↧ .250'),
    ('mm', CONTROL[1][0], '⌀10 ↧ 5'),
])
def test_presentation_hole_stack(units, params, want):
    part = SimpleNamespace(units=SimpleNamespace(length=units))
    assert _hole_stack_text(params, part) == want


def test_explicit_precision_is_a_minimum():
    params = _p('simple', hole_diameter_si=0.004 * MM, hole_depth_si=5 * MM)
    assert format_hole_callout(params, units='mm', precision=2) == '⌀0.004 ↧ 5'
    params = _p('simple', hole_diameter_si=0.04 * MM, hole_depth_si=5 * MM)
    assert format_hole_callout(params, units='mm', precision=4) == '⌀0.04 ↧ 5'


def test_zero_still_refuses():
    params = _p('simple', hole_diameter_si=0.0, hole_depth_si=5 * MM)
    with pytest.raises(ValueError, match='must be greater than zero'):
        format_hole_callout(params, units='mm')
