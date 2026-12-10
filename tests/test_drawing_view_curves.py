"""
tests/test_drawing_view_curves.py
==================================
Curve identity through the HLR seam — the projection contract change
Andrew agreed to as D6's DXF Q2.

What was wrong with throwing it away
------------------------------------
``HiddenLineData`` carried five lists of polylines and nothing else, so
the fact that an edge *was a circle* died at projection. For SVG, PDF
and LaTeX that costs nothing: a 32-gon at sheet scale is a circle to the
eye. For DXF it is the difference between a drill cycle and 32 straight
moves, and ``docs/phase-d6-dxf-design.md`` §4 measured the cost on a
shipped sheet — a ⌀9.525 hole arriving as a regular 32-gon inscribed in
the true circle, **0.02293 mm** of chord sagitta against the ±0.025 the
sheet dimensions it to. 92% of the tolerance band, one-sided, before the
machine moves.

The pin this file exists for is that number going to zero: the same hole
recovered as an exact circle whose radius is the dimensioned one and
whose samples lie on it to a millionth of a millimetre.

``None`` is a real answer
-------------------------
HLR returns a B-spline for a hole seen edge-on and there is no circle to
recover. Nothing is fitted in that case — a *wrong* circle in a DXF is a
hole drilled in the wrong place, which is worse than the polygon it
would have replaced. ``coffee_mug`` is the sheet that exercises it.

Nothing downstream may notice
-----------------------------
The five lists still hold point sequences and every existing consumer
indexes, iterates and compares them exactly as before. That is asserted
here rather than left to the fact that the suite passes, because it is
the property the change was allowed to rest on.
"""

from __future__ import annotations

import math
import tempfile
from pathlib import Path

import pytest

from kenforma.drawing.view._hidden_line import (       # noqa: E402
    ProjectedCurve,
    ProjectedPolyline,
    _arc_angles,
)


# ── The container, which nothing downstream may notice ───────────────────────

class TestAProjectedPolylineIsStillAList:
    """Every consumer that existed before the change keeps working. The
    curve rides along; it does not get in the way."""

    def test_it_compares_equal_to_a_plain_list_of_points(self):
        points = [(0.0, 0.0), (1.0, 1.0), (2.0, 0.0)]
        assert ProjectedPolyline(points) == points

    def test_indexing_iteration_and_len_are_unchanged(self):
        pl = ProjectedPolyline([(0.0, 0.0), (1.0, 2.0)])

        assert len(pl) == 2
        assert pl[0] == (0.0, 0.0)
        assert pl[-1] == (1.0, 2.0)
        assert [x for x, _y in pl] == [0.0, 1.0]

    def test_it_is_a_list(self):
        assert isinstance(ProjectedPolyline([(0.0, 0.0)]), list)

    def test_the_curve_defaults_to_none(self):
        assert ProjectedPolyline([(0.0, 0.0)]).curve is None

    def test_a_slice_degrades_to_a_plain_list(self):
        """The safe direction. A consumer that lost the curve falls back
        to the samples and draws the same picture, slightly coarser."""
        pl = ProjectedPolyline([(0.0, 0.0), (1.0, 1.0)],
                               curve=ProjectedCurve(kind='line'))

        assert not hasattr(pl[:], 'curve')


# ── Arc angles, taken from the points ────────────────────────────────────────

def _arc_samples(centre, radius, start_deg, end_deg, n=17):
    """Points along the CCW sweep from ``start_deg`` to ``end_deg``."""
    span = (end_deg - start_deg) % 360.0
    out = []
    for i in range(n):
        a = math.radians(start_deg + span * i / (n - 1))
        out.append((centre[0] + radius * math.cos(a),
                    centre[1] + radius * math.sin(a)))
    return out


class TestArcAnglesFollowTheSamples:
    """Derived from the points, never from the OCC circle's own frame.

    ``_to_sheet`` reflects the projection, so a frame-derived angle has
    to be un-reflected by hand and the handedness argument got right
    from a comment — which is how two wrong view-frame tables happened
    in one day (``docs/drawings-view-convention.md``). The points are
    already in sheet coordinates before an angle is taken.
    """

    def test_a_counter_clockwise_quarter(self):
        pts = _arc_samples((0.0, 0.0), 10.0, 0.0, 90.0)
        start, end = _arc_angles((0.0, 0.0), pts)

        assert start == pytest.approx(0.0)
        assert end == pytest.approx(90.0)

    def test_the_same_endpoints_swept_the_other_way(self):
        """0° and 90° bound two different arcs. Only the middle sample
        says which one this is, which is why it is consulted."""
        pts = _arc_samples((0.0, 0.0), 10.0, 90.0, 0.0)      # the long way
        start, end = _arc_angles((0.0, 0.0), pts)

        assert start == pytest.approx(90.0)
        assert (end - start) % 360.0 == pytest.approx(270.0)

    def test_an_arc_across_the_plus_minus_180_seam(self):
        pts = _arc_samples((0.0, 0.0), 5.0, 170.0, -170.0)
        start, end = _arc_angles((0.0, 0.0), pts)

        assert start == pytest.approx(170.0)
        assert end == pytest.approx(-170.0)
        assert (end - start) % 360.0 == pytest.approx(20.0)

    def test_an_offset_centre(self):
        pts = _arc_samples((30.0, -12.0), 4.0, 200.0, 260.0)
        start, end = _arc_angles((30.0, -12.0), pts)

        assert start == pytest.approx(-160.0)      # 200° normalised
        assert end == pytest.approx(-100.0)


# ── On real parts ────────────────────────────────────────────────────────────

@pytest.mark.occ
class TestOnShippedSheets:

    @staticmethod
    def _views(name):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.drawing._runner import draw_kendraw_file

        out = Path(tempfile.mkdtemp()) / 'x.svg'
        result = draw_kendraw_file(Path('drawings') / f'{name}.kendraw',
                                   out=out, backend='svg')
        assert result.success, result.errors
        return result.drawing.views

    @staticmethod
    def _curves(view, kind):
        data = view.hidden_line_data()
        return [pl.curve for pl in data.all_visible()
                if getattr(pl, 'curve', None) is not None
                and pl.curve.kind == kind]

    def test_the_brackets_four_holes_come_back_as_circles(self):
        circles = self._curves(self._views('bracket')[0], 'circle')

        assert len(circles) == 4
        for circle in circles:
            assert circle.radius == pytest.approx(9.525 / 2, abs=1e-9), (
                'the recovered radius has to be the dimensioned one, not '
                'a fit to the samples')

    def test_the_sagitta_the_design_section_measured_goes_to_zero(self):
        """The pin. ``docs/phase-d6-dxf-design.md`` §4 measured the
        32-gon's chord error at 0.02293 mm against a ±0.025 tolerance;
        this asserts both halves — that the polyline really is that far
        out, and that the curve beside it is not."""
        view = self._views('bracket')[0]
        data = view.hidden_line_data()

        holes = [pl for pl in data.all_visible()
                 if getattr(pl, 'curve', None) is not None
                 and pl.curve.kind == 'circle']
        assert holes, 'no hole came back as a circle'
        hole = holes[0]
        centre, radius = hole.curve.center, hole.curve.radius

        # The samples sit exactly on the circle...
        worst_vertex = max(
            abs(math.hypot(x - centre[0], y - centre[1]) - radius)
            for x, y in hole)
        assert worst_vertex < 1e-6

        # ...and the chords between them do not.
        unique = list(dict.fromkeys(hole))
        sagitta = max(
            radius - math.hypot((unique[i][0] + unique[(i + 1) % len(unique)][0]) / 2
                                - centre[0],
                                (unique[i][1] + unique[(i + 1) % len(unique)][1]) / 2
                                - centre[1])
            for i in range(len(unique)))
        assert sagitta == pytest.approx(0.02293, abs=5e-5), (
            'the polygon error the curve identity exists to remove')
        assert sagitta > 0.9 * 0.025, (
            'and it is most of the ±0.025 the sheet dimensions the hole to')

    def test_the_wings_hinge_boss_comes_back_as_two_arcs(self):
        """PR #86 measured that the panel splits the boss into two
        disjoint cylinders. The recovered arcs agree with that, which is
        a cross-check against a fact established another way.

        **Visible and hidden arcs both**, and that is the point of the
        fact being a 3D one: the two pieces are the boss's two ends,
        proud of the panel's two faces, and a top view can only ever see
        one of them. Reading ``all_visible()`` alone made a claim about
        the part depend on which side the camera was standing — and
        passed until 2026-09-09 only because the camera was standing on
        both, which is what
        ``docs/drawings-view-convention.md`` §"Which side each view
        shows" turned out to mean. The two arcs are unmoved by that fix:
        same centre, same 76.43° span, one of them now dashed.
        """
        views = self._views('starfighter_wing')
        arcs = [pl.curve for v in views
                for pl in (v.hidden_line_data().all_visible()
                           + v.hidden_line_data().all_hidden())
                if getattr(pl, 'curve', None) is not None
                and pl.curve.kind == 'arc']

        def span_of(arc):
            return (arc.end_angle - arc.start_angle) % 360.0

        boss = [a for a in arcs
                if a.radius == pytest.approx(17.78 / 2, abs=1e-6)
                and span_of(a) == pytest.approx(76.43, abs=0.05)]
        assert len(boss) == 2, (
            f'expected the boss circle in two pieces, got {len(boss)}')
        for arc in boss:
            assert 0.0 < span_of(arc) < 180.0, 'each piece is less than half'

    def test_only_one_end_of_the_wings_boss_is_drawn_solid(self):
        """The boss stands proud of both faces of the panel, so a `top`
        view is looking at one end of it and through the panel at the
        other. Exactly one of the two pieces above may be solid.

        Both were, before 2026-09-09. That is what a projector aimed
        from behind the part looks like on a shipped sheet, and it is
        the reason this assertion is worth a test of its own rather than
        a line in the one above: the two-pieces fact survived the bug
        and this one did not.
        """
        views = self._views('starfighter_wing')
        counts = {}
        for tag in ('all_visible', 'all_hidden'):
            counts[tag] = sum(
                1 for v in views
                for pl in getattr(v.hidden_line_data(), tag)()
                if getattr(pl, 'curve', None) is not None
                and pl.curve.kind == 'arc'
                and pl.curve.radius == pytest.approx(17.78 / 2, abs=1e-6)
                and ((pl.curve.end_angle - pl.curve.start_angle) % 360.0
                     == pytest.approx(76.43, abs=0.05)))
        assert counts == {'all_visible': 1, 'all_hidden': 1}, (
            f'the two ends of the boss are drawn {counts} — a top view '
            f'sees one end and the panel hides the other.')

    def test_a_curve_hlr_cannot_name_reads_as_none(self):
        """The mug's swept handle comes back as B-splines.

        view[0] is a face-on ``SectionView`` (the far rim is a real
        edge and may be a named spline). The handle lives on view[1]
        (end-on ``OrthographicView``) and keeps its eight hidden
        splines.

        Phase-2 D1 names those as ``spline``. Nothing is fitted to a
        circle — a wrong circle here is a handle drilled in the wrong
        place. ``None`` is still a real answer for hyperbola / parabola
        / other; those kinds stay off the identity.
        """
        view = self._views('coffee_mug')[1]
        data = view.hidden_line_data()
        polylines = data.all_visible() + data.all_hidden()

        named = [pl for pl in polylines if getattr(pl, 'curve', None) is not None]
        splines = [pl for pl in named if pl.curve.kind == 'spline']
        assert splines, (
            'the mug handle is the sheet that exercises a named B-spline')
        assert len(splines) == 8, (
            'the end-on handle keeps its eight hidden splines')
        assert all(pl.curve.kind != 'circle' for pl in splines)
        for pl in polylines:
            if getattr(pl, 'curve', None) is None:
                assert len(pl) >= 2, 'the samples are still there to fall back on'

    def test_the_mug_section_keeps_the_far_rim(self):
        """view[0] is the face-on profile section. The far rim is a
        real visible edge of the remaining mug (Y14.3), not a chord
        through a hole. A convex hull of the U-cut dropped it."""
        from kenforma.drawing.view.section import SectionView

        view = self._views('coffee_mug')[0]
        assert isinstance(view, SectionView)
        data = view.hidden_line_data()
        regions = view.cut_face_regions_2d()
        assert regions, 'mug section has no cut face'
        rim = max(p[1] for outer, _holes in regions for p in outer)
        closers = []
        for pl in data.all_visible():
            if len(pl) < 2:
                continue
            xs = [p[0] for p in pl]
            ys = [p[1] for p in pl]
            if min(ys) < rim - 2.0:
                continue
            if min(xs) < -5.0 and max(xs) > 5.0:
                closers.append((min(xs), max(xs), min(ys), max(ys)))
        assert closers, (
            'mug section dropped the far rim line across the open top'
        )
        span = max(c[1] - c[0] for c in closers)
        assert span > 50.0, (
            f'far rim span {span:.1f} mm is a wall tick, not the rim'
        )

    def test_sae_section_keeps_the_shoulder_and_top_rim(self):
        """VAS-0005-01 and VAS-0005-02: the counterbore shoulder and
        the Block.top line across the port mouth are remaining edges
        of the solid, seen edge-on. The hull leftover pass dropped
        both."""
        from kenforma.drawing.view.section import SectionView

        for name in ('sae_manifold_section', 'sae_manifold'):
            views = self._views(name)
            section = next(v for v in views if isinstance(v, SectionView))
            vis = section.hidden_line_data().all_visible()
            top = False
            shoulder = False
            for pl in vis:
                if len(pl) < 2:
                    continue
                xs = [p[0] for p in pl]
                ys = [p[1] for p in pl]
                y0, y1 = min(ys), max(ys)
                x0, x1 = min(xs), max(xs)
                width = x1 - x0
                if y0 > 37.8 and y1 < 38.4 and width > 15.0:
                    top = True
                if y0 > 35.2 and y1 < 35.9 and width > 8.0:
                    shoulder = True
            assert top, f'{name} dropped the top-rim line across the port'
            assert shoulder, (
                f'{name} dropped the counterbore shoulder across the bore'
            )

    def test_every_polyline_is_still_a_plain_sequence_of_points(self):
        """The property the whole change rests on: no consumer notices."""
        for name in ('bracket', 'coffee_mug', 'starfighter_wing'):
            for view in self._views(name):
                data = view.hidden_line_data()
                for pl in data.all_visible() + data.all_hidden():
                    assert isinstance(pl, list)
                    for point in pl:
                        assert isinstance(point, tuple) and len(point) == 2


@pytest.mark.occ
class TestNoBackendReadsTheCurve:
    """The guarantee that let this change land without re-reviewing three
    backends: adding curve identity cannot move a single byte of what
    they draw.

    Verified once against ``origin/main`` — all four shipped sheets, SVG
    and LaTeX, byte-identical — and pinned here in a form that keeps
    working: render each sheet as it is, render it again with every
    ``curve`` stripped off, and compare. If a backend ever starts
    reading the attribute, the two stop matching and this fails, which
    is the moment to think about it rather than a year later.
    """

    @pytest.mark.parametrize('name', ['bracket', 'bracket_gdt',
                                      'coffee_mug', 'starfighter_wing'])
    @pytest.mark.parametrize('backend', ['svg', 'latex'])
    def test_stripping_the_curves_changes_nothing(self, name, backend,
                                                  tmp_path):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.drawing._runner import draw_kendraw_file

        source = Path('drawings') / f'{name}.kendraw'

        # Same basename in two directories: the rendered file records
        # its own name, so 'with' vs 'without' would differ for a reason
        # that has nothing to do with curves.
        (tmp_path / 'a').mkdir()
        (tmp_path / 'b').mkdir()
        with_curves = tmp_path / 'a' / f'sheet.{backend}'
        stripped = tmp_path / 'b' / f'sheet.{backend}'

        result = draw_kendraw_file(source, out=with_curves, backend=backend)
        assert result.success, result.errors

        result = draw_kendraw_file(source, out=stripped, backend=backend)
        assert result.success, result.errors

        removed = 0
        for view in result.drawing.views:
            data = view.hidden_line_data()
            for pl in data.all_visible() + data.all_hidden():
                if getattr(pl, 'curve', None) is not None:
                    pl.curve = None
                    removed += 1
        assert removed, (
            'nothing was stripped, so this comparison proves nothing — '
            'either the sheet stopped carrying curves or hidden_line_data '
            'stopped being cached and the mutation went to a copy')

        result.drawing.export(stripped, backend=backend)

        assert with_curves.read_bytes() == stripped.read_bytes()
