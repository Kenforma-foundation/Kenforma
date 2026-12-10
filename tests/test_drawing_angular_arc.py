"""
tests/test_drawing_angular_arc.py
==================================
The angular dimension's arc, on the shared four-backend contract.

`angular.py` wrote the same arc arithmetic four times, once per backend —
each normalising the sweep the short way round and each deciding for
itself what to do about a clockwise one. That is precisely the shape
that lets one backend draw the **complementary** arc: the same circle
the other way round, which is most of the circle rather than a small
error and looks entirely deliberate in whichever emitter gets it wrong.
The four copies are now one ``_AngGeometry.arc_angles`` and four calls
to the primitives that shipped with the weld grooves.

Why this file exists rather than an assertion in the B5 tests
--------------------------------------------------------------
Because the B5 tests could not have caught the migration going wrong.
What they say about the arc is ``'<path d="M ' in out and ' A ' in out``
— true of any arc, including the complement. Nothing anywhere compared
one backend's arc against another's, and no shipped drawing carries an
angular dimension, so nothing would have noticed. That gap is the whole
reason the arc arithmetic was left un-migrated when the primitives
landed, and closing it is most of this change.

So the tests here compare **the set of points each backend traces**,
recovered from its own emitted text in its own vocabulary. Not endpoint
labels: a clockwise sweep is legitimately renamed as the same arc from
its other end (R12's ``ARC`` has always required that), which swaps the
labels and changes nothing a stroke can show.

A reflex angle is dimensioned as the reflex
-------------------------------------------
``_compute`` takes the sweep from ``from_`` to ``to_`` that contains
``pos``. A 270° placement is lettered 270° and drawn as the major arc
(large-arc flag 1). The complementary 90° is the other side of the
chord. ``TestTheLargeArcFlagFollowsTheSweep`` pins both halves.
"""

from __future__ import annotations

import math
import re

import pytest

from kenforma.drawing import Drawing, DrawingMetadata, Sheet
from kenforma.drawing.annotation import AngularDimension
from kenforma.drawing.backend import get_backend

VERTEX = (120.0, 140.0)


class _P:
    """A view point resolving to a fixed sheet position."""

    def __init__(self, xy):
        self.xy = xy


#: vertex, from_, to_, pos — offsets from ``VERTEX``. Chosen for the
#: sweep each produces: both directions, and a quadrant.
CASES = {
    'ccw_45':   ((30, 0), (21, 21), (25, 10)),
    'cw_45':    ((21, 21), (30, 0), (25, 10)),
    # pos sits in the minor 135° sector (Q4), not in Q1: ``pos`` now
    # picks the sweep, so a Q1 placement would be the 225° complement.
    'ccw_135':  ((-21, -21), (30, 0), (10, -25)),
    'cw_135':   ((30, 0), (-21, -21), (10, -25)),
    'quadrant': ((30, 0), (0, 30), (21, 21)),
}


@pytest.fixture
def resolved(monkeypatch):
    """Every ``ViewPoint`` resolves to its own canned sheet position.

    The seam is ``dimension._view_point_to_sheet``, which ``_compute``
    imports at call time — the same one the B5 tests patch.
    """
    import kenforma.drawing.annotation.dimension as dim_mod
    monkeypatch.setattr(dim_mod, '_view_point_to_sheet', lambda p: p.xy)


def _shift(q):
    return (q[0] + VERTEX[0], q[1] + VERTEX[1])


def _dimension(case):
    a, b, pos = CASES[case]
    return AngularDimension(vertex=_P(VERTEX), from_=_P(_shift(a)),
                            to_=_P(_shift(b)), pos=_shift(pos))


def _drawing(case):
    d = Drawing(sheet=Sheet.B(), metadata=DrawingMetadata(
        title='ANGULAR', drawing_number='ANG'))
    d.annotate(_dimension(case))
    return d


def _geometry(case):
    geom, _text = _dimension(case)._compute(None, _drawing(case))
    return geom


def _arc(centre, radius, start_deg, end_deg):
    """One arc reduced to ``(cx, cy, r, start°, span°)``, sweeping
    counter-clockwise.

    A canonical form rather than a sampled point set, so that two
    descriptions of one arc compare equal however each names its ends —
    and so the comparison has a *tolerance*. It needs one: SVG names its
    arc by endpoints written at the sheet's own 0.001 mm, so the angles
    recovered from it differ from the exact ones in the fourth decimal
    place. Sampling would turn that into two disjoint point sets.
    """
    return (centre[0], centre[1], radius,
            start_deg % 360.0, (end_deg - start_deg) % 360.0)


def _same(a, b, why=''):
    """Two arcs agree to the emitted file's own precision."""
    assert a[:3] == pytest.approx(b[:3], abs=1e-3), why or 'centre or radius'
    assert a[3:] == pytest.approx(b[3:], abs=0.02), why or 'start or span'


def _trace(centre, radius, start_deg, end_deg, n=720):
    """The arc as points, for the one question a canonical form cannot
    answer: does the curve pass through a given place."""
    span = (end_deg - start_deg) % 360.0
    return [(centre[0] + radius * math.cos(
        math.radians(start_deg + span * i / n)),
        centre[1] + radius * math.sin(
            math.radians(start_deg + span * i / n)))
        for i in range(n + 1)]


# ── What each backend actually emitted ───────────────────────────────────────

def _svg_arc(text, centre):
    m = re.search(r'<path d="M (\S+) (\S+) A (\S+) \S+ 0 (\d) (\d) (\S+) (\S+)"',
                  text)
    assert m, 'no arc path in the SVG'
    x0, y0, r, large, sweep, x1, y1 = (float(g) for g in m.groups())
    a0 = math.degrees(math.atan2(y0 - centre[1], x0 - centre[0]))
    a1 = math.degrees(math.atan2(y1 - centre[1], x1 - centre[0]))
    # Flag 1 is counter-clockwise in these raw sheet numbers: the path
    # lives inside the backend's Y-flip, so the ellipse formula runs
    # in Y-up user space (#4210).
    return (_arc(centre, r, a0, a1) if sweep
            else _arc(centre, r, a1, a0)), int(large)


def _tex_arc(text, centre):
    m = re.search(r'\((-?[\d.]+),(-?[\d.]+)\) arc\[start angle=(-?[\d.]+), '
                  r'end angle=(-?[\d.]+), radius=(-?[\d.]+)\]', text)
    assert m, 'no arc in the TikZ'
    _x0, _y0, s, e, r = (float(g) for g in m.groups())
    return _arc(centre, r, s, e)


def _dxf_arc(path):
    ezdxf = pytest.importorskip('ezdxf')
    doc = ezdxf.readfile(str(path))
    arc, = [e for e in doc.modelspace() if e.dxftype() == 'ARC']
    return _arc((arc.dxf.center.x, arc.dxf.center.y), arc.dxf.radius,
                arc.dxf.start_angle, arc.dxf.end_angle)


def _render(case, backend, ext, tmp_path):
    return get_backend(backend).render(
        _drawing(case), tmp_path / f'{case}.{ext}', strict=True)


# ── The contract ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize('case', list(CASES))
class TestEveryBackendDrawsTheSameArc:
    """The claim the shared primitive exists for, and the one nothing
    checked before."""

    def test_svg_matches_the_geometry(self, case, resolved, tmp_path):
        geom = _geometry(case)
        svg = _render(case, 'svg', 'svg', tmp_path).read_text(encoding='utf-8')
        drawn, _large = _svg_arc(svg, geom.vertex)

        _same(drawn, _arc(geom.vertex, geom.arc_radius, *geom.arc_angles))

    def test_tikz_matches_the_geometry(self, case, resolved, tmp_path):
        geom = _geometry(case)
        tex = _render(case, 'latex', 'tex', tmp_path).read_text(encoding='utf-8')

        _same(_tex_arc(tex, geom.vertex),
              _arc(geom.vertex, geom.arc_radius, *geom.arc_angles))

    def test_r12_matches_the_geometry(self, case, resolved, tmp_path):
        geom = _geometry(case)
        out = _render(case, 'dxf', 'dxf', tmp_path)

        _same(_dxf_arc(out),
              _arc(geom.vertex, geom.arc_radius, *geom.arc_angles))

    def test_and_the_three_match_each_other(self, case, resolved, tmp_path):
        """Stated separately from the three above because it is the
        failure that matters: one backend drawing the complement is
        invisible until two are compared."""
        geom = _geometry(case)
        svg, _large = _svg_arc(
            _render(case, 'svg', 'svg', tmp_path).read_text(encoding='utf-8'), geom.vertex)
        tex = _tex_arc(
            _render(case, 'latex', 'tex', tmp_path).read_text(encoding='utf-8'), geom.vertex)
        dxf = _dxf_arc(_render(case, 'dxf', 'dxf', tmp_path))

        _same(svg, tex, 'SVG and TikZ disagree')
        _same(tex, dxf, 'TikZ and R12 disagree')

    def test_the_arc_runs_between_the_two_rays(self, case, resolved):
        """Whichever end it is named from, it touches both ray
        intersections and is centred on the vertex."""
        geom = _geometry(case)
        traced = _trace(geom.vertex, geom.arc_radius, *geom.arc_angles)

        for end in (geom.arc_a, geom.arc_b):
            assert min(math.dist(end, p) for p in traced) < 0.05

    def test_pdf_draws_exactly_one_arc(self, case, resolved, tmp_path):
        """The PDF backend has no readable arc in its output, so what is
        checked is that it asks for one — and only one."""
        pytest.importorskip('reportlab')
        import kenforma.drawing.annotation._pdf_helpers as helpers

        asked = []
        original = helpers.pdf_draw_arc
        helpers.pdf_draw_arc = lambda c, *a: asked.append(a)
        try:
            _render(case, 'pdf', 'pdf', tmp_path)
        finally:
            helpers.pdf_draw_arc = original

        geom = _geometry(case)
        (cx, cy, r, start, end), = asked
        assert (cx, cy) == pytest.approx(geom.vertex)
        assert r == pytest.approx(geom.arc_radius)
        assert (start, end) == pytest.approx(geom.arc_angles)


class TestArcAnglesSweepCounterClockwise:
    """``arc_angles`` is the one description all four are given, so the
    direction it promises is the whole contract."""

    @pytest.mark.parametrize('case', list(CASES))
    def test_the_span_is_positive_and_at_most_a_half_turn(self, case,
                                                          resolved):
        start, end = _geometry(case).arc_angles

        assert 0.0 < (end - start) % 360.0 <= 180.0

    @pytest.mark.parametrize('case', list(CASES))
    def test_it_names_the_ends_low_to_high(self, case, resolved):
        """A decreasing pair would be the complement in TikZ and in
        R12 alike."""
        start, end = _geometry(case).arc_angles

        assert end >= start

    def test_swapping_the_rays_gives_the_same_arc(self, resolved):
        """Ordering ``from_`` and ``to_`` picks the sweep *direction*,
        which is a fact about the arrowheads rather than about the
        curve: a clockwise sweep is the same arc named from its other
        end."""
        ccw = _geometry('ccw_45')
        cw = _geometry('cw_45')

        _same(_arc(ccw.vertex, ccw.arc_radius, *ccw.arc_angles),
              _arc(cw.vertex, cw.arc_radius, *cw.arc_angles))

    def test_but_not_the_same_arrowheads(self, resolved):
        """Guarding the test above: if the direction stopped mattering
        at all, it would pass while the dimension had lost the thing
        the ray order is for."""
        assert _geometry('ccw_45').ta_inward != _geometry('cw_45').ta_inward


class TestTheLargeArcFlagFollowsTheSweep:
    """A reflex placement is the reflex — see the module docstring."""

    @pytest.mark.parametrize('case', list(CASES))
    def test_the_flag_is_zero_for_a_minor_arc(self, case, resolved, tmp_path):
        geom = _geometry(case)
        svg = _render(case, 'svg', 'svg', tmp_path).read_text(encoding='utf-8')
        _drawn, large = _svg_arc(svg, geom.vertex)

        assert large == 0

    def test_a_270_placement_is_lettered_and_drawn_270(self, resolved,
                                                       tmp_path):
        """``pos`` at 135° sits in the CCW 270° sector from 0° to 270°.
        On main this folded to 90° and large-arc 0 (#4210)."""
        import kenforma.drawing.annotation.dimension as dim_mod

        reflex = AngularDimension(
            vertex=_P(VERTEX), from_=_P(_shift((30.0, 0.0))),
            to_=_P(_shift((30.0 * math.cos(math.radians(270.0)),
                           30.0 * math.sin(math.radians(270.0))))),
            pos=_shift((21.0, 21.0)))
        assert dim_mod._view_point_to_sheet  # the patch is in place

        geom, text = reflex._compute(None, _drawing('quadrant'))
        start, end = geom.arc_angles

        assert (end - start) % 360.0 == pytest.approx(270.0, abs=0.01)
        assert text.startswith('270'), (
            f'the value and the arc must agree; got {text!r}')

        drawing = Drawing(sheet=Sheet.B(), metadata=DrawingMetadata(
            title='ANGULAR', drawing_number='ANG'))
        drawing.annotate(reflex)
        svg = get_backend('svg').render(
            drawing, tmp_path / 'reflex.svg', strict=True,
        ).read_text(encoding='utf-8')
        _drawn, large = _svg_arc(svg, geom.vertex)
        assert large == 1
