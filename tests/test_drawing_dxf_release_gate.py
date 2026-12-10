"""
tests/test_drawing_dxf_release_gate.py
=======================================
The DXF release gate — Andrew's D6 Q3, and the third of the three PRs
the DXF answers were split into.

What the gate is, and what it is not
------------------------------------
Q3: **DXF is draft-only until its curves are exact.** They are exact now
for a curve HLR can name — a hole comes out as a ``CIRCLE`` of the
dimensioned radius — and they are not for one it cannot, which is a real
case rather than a hypothetical. HLR returns a B-spline for the coffee
mug's swept handle and nothing is fitted to it, because a *wrong* circle
in a DXF is a hole cut in the wrong place.

So the gate is **per sheet** rather than a blanket refusal. That is the
reading the tests below pin, and it is worth being explicit that the
other reading exists: a flat "no DXF is ever releasable" would also
satisfy the words.

The gate scales — Andrew, 2026-09-09
------------------------------------
Refusing *any* approximated curve fired across four orders of magnitude
and could not tell the ends apart: ``bracket``'s holes at 0.02293 mm
against ±0.025 spend 92% of the band before the machine moves, and
``sae_manifold``'s R1/8 edge break at 0.000955 mm against ±0.400 spends
0.24%. **A curve is now refused only when its sagitta exceeds 10% of
the tightest tolerance band on the sheet.**

Both of those numbers are still pinned below, and they now read the way
round they always meant: the manifold's break passes, the bracket
32-gon is refused.

**But the bracket case is pinned as a rule test, not a sheet test, and
that is a fact about the tree rather than a shortcut.** Measured on
``main``: ``bracket`` has *zero* approximated curves. Its holes have
reached the sheet as exact ``CIRCLE`` entities since Andrew took option
(3) in §4 and curve identity was carried through the HLR seam, so there
is no run on that sheet for any sagitta rule to weigh. The 0.02293 mm
figure is what the polygon *would* cost, and §4 measured it before the
fix; the test below rebuilds exactly that 32-gon at ``bracket``'s own
r = 4.76250 and holds it to ``bracket``'s own ±0.025.

Only the release path
---------------------
``export`` never refuses. A draft is the thing you look at while
deciding, and one that could not be produced because its geometry is
imperfect would be useless exactly when it is needed.
"""

from __future__ import annotations

import math
import tempfile
from pathlib import Path

import pytest

from kenforma.drawing.document import (            # noqa: E402
    DRAFT_ONLY_UNTIL_EXACT_BACKEND,
    RELEASE_BACKEND,
    RELEASE_SAGITTA_FRACTION,
    ReleaseRefused,
)
from kenforma.drawing.view._hidden_line import (   # noqa: E402
    ProjectedCurve,
    ProjectedPolyline,
    approximated_polylines,
    polyline_sagitta,
)

DRAWINGS = Path(__file__).parent.parent / 'drawings'


def _shipped_sheet_names():
    """Stems of shipped ``.kendraw`` files, in a stable order.

    ``Path.glob`` matches a leading dot, so a scratch file in
    ``drawings/`` would be treated as a sheet. Sorted so two runs agree.
    """
    return sorted(
        path.stem for path in DRAWINGS.glob('*.kendraw')
        if not path.name.startswith('.'))


def _drawing(name):
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    from kenforma.drawing._runner import draw_kendraw_file

    out = Path(tempfile.mkdtemp()) / 'preview.svg'
    result = draw_kendraw_file(DRAWINGS / f'{name}.kendraw', out=out,
                               backend='svg')
    assert result.success, result.errors
    return result.drawing


# ── What counts as an approximation ──────────────────────────────────────────

class TestWhatCountsAsAnApproximation:
    """Kernel-free: the rule is about the polyline, not about the part."""

    class _Data:
        def __init__(self, polylines):
            self.visible_sharp = list(polylines)
            self.visible_smooth = []
            self.visible_outline = []
            self.hidden_sharp = []
            self.hidden_smooth = []

    def test_a_named_curve_is_not_one(self):
        exact = ProjectedPolyline([(0, 0), (1, 1), (2, 0)],
                                  curve=ProjectedCurve(kind='circle'))

        assert approximated_polylines(self._Data([exact])) == []

    def test_an_unnamed_run_of_samples_is_one(self):
        sampled = ProjectedPolyline([(0, 0), (1, 1), (2, 0)])

        assert len(approximated_polylines(self._Data([sampled]))) == 1

    def test_a_run_of_collinear_points_is_not_one_either(self):
        """Added 2026-09-08, and the commonest case in any view showing
        a hole edge-on: a circle viewed along its own plane projects to
        a line segment, HLR cannot name it a circle there, and every
        sample lands exactly on the segment. The error a DXF would
        introduce by drawing the chord instead is zero, which is not
        what §4's 0.02293 mm measurement is about.

        Measured on the sheets that ship before this rule existed:
        ``coffee_mug`` flagged 14 runs of which 12 were straight lines,
        ``starfighter_wing`` 20 of which 18. Both are still refused —
        two genuinely curved runs each — but their refusals had been
        quoting counts that were mostly lines."""
        flat = ProjectedPolyline([(0, 0), (2.5, 0), (5, 0), (7.5, 0), (10, 0)])

        assert approximated_polylines(self._Data([flat])) == []

    def test_a_shallow_curve_is_still_one(self):
        """The guard on the rule above. A shallow arc is an
        approximation however shallow it is, so the tolerance is
        numeric — a thousandth of a micron — rather than dimensional.
        0.001 mm of sag is a thousand times that and must not pass."""
        shallow = ProjectedPolyline([(0, 0), (2.5, 0.00075), (5, 0.001),
                                     (7.5, 0.00075), (10, 0)])

        assert len(approximated_polylines(self._Data([shallow]))) == 1

    def test_a_closed_run_is_not_collinear(self):
        """Its chord has no length, so there is no line to be on."""
        closed = ProjectedPolyline([(0, 0), (5, 1), (10, 0), (5, -1), (0, 0)])

        assert len(approximated_polylines(self._Data([closed]))) == 1

    def test_two_points_with_no_curve_is_not_one(self):
        """A straight run is not an approximation of anything: two
        points is all a straight run needs."""
        straight = ProjectedPolyline([(0, 0), (10, 0)])

        assert approximated_polylines(self._Data([straight])) == []

    def test_hidden_categories_count_too(self):
        """A hidden edge is cut like a visible one."""
        data = self._Data([])
        data.hidden_sharp = [ProjectedPolyline([(0, 0), (1, 1), (2, 0)])]

        assert len(approximated_polylines(data)) == 1


# ── The scaled rule, on the two figures that named it ────────────────────────

class TestTheRuleScalesWithTheSheet:
    """Andrew's 2026-09-09 decision, pinned on its own two cases.

    Kernel-free and sheet-free: the rule is arithmetic over a sagitta
    and a band, and pinning it here means it stays right even as the
    sheets that motivated it gain and lose curves — which both of them
    have already done once.
    """

    #: ``bracket``'s hole radius, and the polygon HLR used to hand over.
    #: ``docs/phase-d6-dxf-design.md`` §4 measured a 32-gon inscribed in
    #: this circle standing **0.02293 mm** inside it.
    BRACKET_HOLE_RADIUS_MM = 4.76250
    BRACKET_POLYGON_SIDES = 32

    @staticmethod
    def _inscribed_polygon(radius, sides):
        return ProjectedPolyline([
            (radius * math.cos(2 * math.pi * i / sides),
             radius * math.sin(2 * math.pi * i / sides))
            for i in range(sides + 1)])

    def test_the_sagitta_of_brackets_polygon_is_the_documented_number(self):
        """The estimator, against the closed form, on the one geometry
        this project has a published figure for.

        ``r(1 - cos(π/n))`` is the exact sagitta of an inscribed regular
        polygon. The three-sample circumradius comes out a hair under —
        sampled points imply a slightly smaller circle than they lie on
        — and 0.2% is the size of that bias, not slack in the test.
        """
        exact = self.BRACKET_HOLE_RADIUS_MM * (
            1 - math.cos(math.pi / self.BRACKET_POLYGON_SIDES))
        assert exact == pytest.approx(0.02293, abs=5e-6), (
            'the closed form no longer gives §4\'s published number; '
            'the geometry in this test has drifted from the sheet')

        measured = polyline_sagitta(self._inscribed_polygon(
            self.BRACKET_HOLE_RADIUS_MM, self.BRACKET_POLYGON_SIDES))
        assert measured == pytest.approx(exact, rel=0.005)

    def test_brackets_polygon_is_refused_against_brackets_own_band(self):
        """0.02293 mm against ±0.025 — 92% of the band, and refused.

        The sheet-level version of this case is gone and cannot come
        back: ``bracket``'s holes are exact ``CIRCLE`` entities now, so
        the sheet has nothing to refuse. See the module docstring.
        """
        band = 0.025
        sagitta = polyline_sagitta(self._inscribed_polygon(
            self.BRACKET_HOLE_RADIUS_MM, self.BRACKET_POLYGON_SIDES))

        assert sagitta > RELEASE_SAGITTA_FRACTION * band
        assert sagitta / band > 0.9, 'the 92%-of-band figure has moved'

    def test_the_manifolds_edge_break_passes_against_its_own_band(self):
        """0.000955 mm against ±0.400 — 0.24% of the band, released.

        The sagitta here is §4's own: a 0.15570 mm mean chord on a
        3.175 mm radius. The gate measures the *worst* chord instead
        and gets 2.3× this on the real run; both are far under the
        0.040 mm limit, which is the whole point of the case.
        """
        band = 0.400
        sagitta = 0.000955

        assert sagitta < RELEASE_SAGITTA_FRACTION * band
        assert sagitta / band < 0.005, 'the 0.24%-of-band figure has moved'

    def test_the_same_curve_flips_on_the_band_alone(self):
        """The property the whole change is for: one geometry, two
        sheets, two answers. Nothing about the curve decides it."""
        sagitta = polyline_sagitta(self._inscribed_polygon(
            self.BRACKET_HOLE_RADIUS_MM, self.BRACKET_POLYGON_SIDES))

        assert sagitta > RELEASE_SAGITTA_FRACTION * 0.025      # jig plate
        assert sagitta < RELEASE_SAGITTA_FRACTION * 0.400      # shop part

    def test_it_reports_the_worst_chord_and_not_the_mean(self):
        """The distinction the gate is built on, and it was untested
        until a mutation run showed a mean-chord estimator passing every
        case here. Sampled arcs really do arrive unevenly: the
        manifold's edge break measures 0.002184 mm worst against §4's
        0.000955 mm mean, 2.3×.

        **One** coarse step among fine ones, deliberately. A run with
        two adjacent coarse steps does not separate the two estimators —
        the triple spanning both gives them the same chord, and the
        first version of this test made exactly that mistake and passed
        under the mutation it was written to catch.
        """
        radius = 10.0
        degrees = [0, 5, 10, 15, 20, 45, 50, 55, 60]   # one 25° step
        run = ProjectedPolyline([
            (radius * math.cos(math.radians(a)),
             radius * math.sin(math.radians(a))) for a in degrees])

        def sag(step_deg):
            chord = 2 * radius * math.sin(math.radians(step_deg) / 2)
            return chord ** 2 / (8 * radius)

        measured = polyline_sagitta(run)
        coarse, fine = 2 * radius * math.sin(math.radians(25) / 2), \
            2 * radius * math.sin(math.radians(5) / 2)
        mean_estimator = ((coarse + fine) / 2) ** 2 / (8 * radius)

        assert measured == pytest.approx(sag(25), rel=0.02), (
            'the estimator is not reporting the coarsest chord')
        assert measured > 2.5 * mean_estimator, (
            'a mean-chord estimator lands here and must not pass; the '
            'two are 2.8x apart on this run by construction')

    def test_a_straight_run_has_no_sagitta(self):
        """Collinear samples imply no curvature, and a circumradius
        formula that divides by the triangle's area has to say so
        rather than reporting a vast radius."""
        assert polyline_sagitta(
            ProjectedPolyline([(0, 0), (5, 0), (10, 0), (15, 0)])) == 0.0

    def test_two_points_have_no_sagitta_either(self):
        assert polyline_sagitta(ProjectedPolyline([(0, 0), (10, 0)])) == 0.0


# ── The tightest band on a sheet ─────────────────────────────────────────────

class TestTheTightestBand:
    """What the fraction is a fraction *of*."""

    def _drawing_with(self, *tolerances, default=None):
        from kenforma.drawing import Drawing, Sheet
        from kenforma.drawing.annotation.tolerance import BilateralTol

        kwargs = {'sheet': Sheet.B()}
        if default is not None:
            kwargs['default_tolerance'] = default
        drawing = Drawing(**kwargs)
        for tol in tolerances:
            drawing.annotations.append(_Toleranced(tol))
        return drawing, BilateralTol

    def test_it_is_the_plus_minus_value_not_the_whole_zone(self):
        """±0.025 is a 0.050 mm zone. The band this package quotes
        percentages against is 0.025, because §4 says '0.02293 against
        ±0.025 is 92%' and 0.02293/0.050 is 46%."""
        from kenforma.drawing.annotation.tolerance import BilateralTol

        drawing, _ = self._drawing_with(BilateralTol(0.025))
        assert drawing.tightest_tolerance_band() == pytest.approx(0.025)

    def test_the_tightest_wins_not_the_loosest_or_the_mean(self):
        from kenforma.drawing.annotation.tolerance import BilateralTol

        drawing, _ = self._drawing_with(BilateralTol(0.400),
                                        BilateralTol(0.025),
                                        BilateralTol(0.130))
        assert drawing.tightest_tolerance_band() == pytest.approx(0.025)

    def test_an_untoleranced_dimension_counts_at_the_sheet_default(self):
        """Not as absent. It will be held to the default once printed,
        so a sheet cannot dodge the gate by leaving the field off."""
        from kenforma.drawing.annotation.tolerance import BilateralTol

        drawing, _ = self._drawing_with(BilateralTol(0.400), None,
                                        default=BilateralTol(0.005))
        assert drawing.tightest_tolerance_band() == pytest.approx(0.005)

    def test_a_sheet_with_no_toleranced_dimension_falls_back(self):
        """The proposed default, pinned. ``default_tolerance`` is the
        sheet's own answer to 'what is a dimension held to if it does
        not say', so it is the band for a sheet that never says."""
        from kenforma.drawing import Drawing, Sheet

        drawing = Drawing(sheet=Sheet.B())
        assert drawing.annotations == []
        assert drawing.tightest_tolerance_band() == pytest.approx(
            drawing.default_tolerance.width() / 2.0)

    def test_and_that_default_is_tight_enough_to_refuse(self):
        """Which is the direction a release gate should fail in. The
        shipped default is ±0.005: a 0.0005 mm limit, under which
        ``bracket``'s 32-gon is refused forty-fold."""
        from kenforma.drawing import Drawing, Sheet

        band = Drawing(sheet=Sheet.B()).tightest_tolerance_band()
        assert band == pytest.approx(0.005)
        assert 0.02293 > 40 * RELEASE_SAGITTA_FRACTION * band


class _Toleranced:
    """The smallest thing ``tightest_tolerance_band`` looks at: something
    with a ``tolerance`` attribute. Not an Annotation subclass on
    purpose — the band is read off the attribute, and a test that needed
    a real dimension would be testing ViewPoint resolution instead."""

    def __init__(self, tolerance):
        self.tolerance = tolerance


def _coarse_polygon_drawing():
    """A one-view sheet carrying ``bracket``'s 32-gon at ``bracket``'s
    own ±0.025 — the case the gate exists for, built rather than found.

    No OCC: ``HiddenLineData`` is handed to the view directly, because
    what the gate weighs is a polyline and a tolerance and neither needs
    a kernel to exist.
    """
    import math

    from kenforma.drawing import (
        Drawing, HiddenLineData, OrthographicView, Sheet,
    )
    from kenforma.drawing.annotation.tolerance import BilateralTol

    radius, sides = 4.76250, 32
    polygon = ProjectedPolyline([
        (radius * math.cos(2 * math.pi * i / sides),
         radius * math.sin(2 * math.pi * i / sides))
        for i in range(sides + 1)])

    class _Part:
        name = 'coarse'

    view = OrthographicView(part=_Part(), projection='top', pos=(100.0, 100.0))
    data = HiddenLineData()
    data.visible_sharp.append(polygon)
    data.recompute_bbox()
    view._hidden_line_data = data

    drawing = Drawing(sheet=Sheet.B())
    drawing.views.append(view)
    drawing.annotations.append(_Toleranced(BilateralTol(0.025)))
    return drawing


# ── The gate ─────────────────────────────────────────────────────────────────

@pytest.mark.occ
class TestTheGate:

    def test_a_sheet_whose_curves_are_all_exact_can_be_released(self,
                                                                tmp_path):
        """``bracket``: four holes, all of them true circles."""
        drawing = _drawing('bracket')
        assert drawing.approximated_curves() == []

        out = drawing.release(tmp_path / 'bracket.dxf', backend='dxf')

        assert out.exists() and out.stat().st_size > 0

    def test_a_sheet_with_visible_unnameable_curves_still_releases(self,
                                                                   tmp_path):
        """``starfighter_wing_detail``: approximated curves on the sheet,
        three of them *visible* in the detail view, and it releases.

        This used to be ``coffee_mug``. #2777 empties a section's hidden
        lists, and every approximated run the mug had was hidden behind
        its section cut (one 33-point run), so the mug now reaches the
        gate with none and could no longer be the subject. Measured at
        #2777 on OCC 7.9.0 and 8.0.1 alike: ten runs, all 33 points —
        three visible and five hidden in the detail view, two hidden in
        the top view. The visible three are the point: a reader of the
        DXF sees them, and they are still inside the band (worst run
        0.00279 mm against a 0.005 mm limit; the margin itself is pinned
        in ``test_the_curve_gate_now_refuses_no_shipped_sheet``).
        """
        from kenforma.drawing import HiddenLineData

        drawing = _drawing('starfighter_wing_detail')
        approximated = drawing.approximated_curves()
        assert len(approximated) == 10
        assert all(len(list(curve)) == 33 for curve in approximated)

        visible = []
        for view in drawing.views:
            data = view.hidden_line_data()
            visible.extend(approximated_polylines(HiddenLineData(
                visible_sharp=data.visible_sharp,
                visible_smooth=data.visible_smooth,
                visible_outline=data.visible_outline)))
        assert len(visible) == 3, (
            'the subject is here for its visible approximated curves; '
            'if it lost them this test has lost its subject')

        assert drawing.curves_outside_release_tolerance() == []
        out = drawing.release(tmp_path / 'wing_detail.dxf', backend='dxf')
        assert out.exists() and out.stat().st_size > 0

    def test_hidden_section_curves_contribute_nothing(self, monkeypatch):
        """#2777: a section's hidden runs are not part of the cut, so
        they add 0 to ``approximated_curves()``.

        Non-vacuous by construction: the section's projection is caught
        *before* ``_clear_hidden_edges`` empties it, and must hold at
        least one hidden curved run (measured: one 33-point corner round
        in ``hidden_sharp`` on 7.9.0 and 8.0.1). ``sae_manifold_section``
        is used because its top view carries no approximations of its
        own, so the sheet total is the section's alone.
        """
        from kenforma.drawing import HiddenLineData
        from kenforma.drawing.view import section as section_module

        before = []
        clear = section_module._clear_hidden_edges

        def _spy(data):
            before.extend(approximated_polylines(HiddenLineData(
                hidden_sharp=data.hidden_sharp,
                hidden_smooth=data.hidden_smooth)))
            return clear(data)

        monkeypatch.setattr(section_module, '_clear_hidden_edges', _spy)
        drawing = _drawing('sae_manifold_section')

        assert before, ('the section held no hidden curved run before '
                        'clearing, so this proves nothing')
        assert all(len(list(curve)) == 33 for curve in before)

        sections = [v for v in drawing.views
                    if type(v).__name__ == 'SectionView']
        assert len(sections) == 1
        data = sections[0].hidden_line_data()
        assert data.hidden_sharp == [] and data.hidden_smooth == []
        assert approximated_polylines(data) == []
        assert drawing.approximated_curves() == []

    def test_and_which_sheets_actually_release(self, tmp_path):
        """The claim the test above does *not* make, measured through
        ``release`` itself rather than through the gate's own predicate.

        Four release; three are refused for GD&T. Pinned because the
        two numbers are easy to conflate — this seat conflated them in
        #428's body — and because a future change that made a GD&T sheet
        releasable through DXF would be a real regression that no
        curve-gate assertion could see.
        """
        from kenforma.drawing.document import ReleaseRefused

        releases, refused = set(), set()
        for name in _shipped_sheet_names():
            try:
                _drawing(name).release(tmp_path / f'{name}.dxf', backend='dxf')
                releases.add(name)
            except ReleaseRefused:
                refused.add(name)

        assert releases == {'bracket', 'coffee_mug', 'hole_plate',
                            'sae_manifold',
                            'sae_manifold_section',
                            'starfighter_wing_detail'}
        assert refused == {'bracket_gdt', 'gusset_weldment',
                           'starfighter_wing'}

    def test_the_curve_gate_now_refuses_no_shipped_sheet(self):
        """The blast radius of Andrew's decision, stated as a test so
        nobody has to take the PR body's word for it.

        **This gate** refused three sheets before the decision and
        refuses none now. ``starfighter_wing`` is the closest: 0.00279 mm
        against a 0.00500 mm limit, **56% of the way to a refusal**. It
        is the sheet to watch if the rule is ever revisited, and the one
        whose margin a tighter dimension would eat first.

        **Not the same as "every sheet releases as DXF", and this test
        was named that until it was checked against the release path.**
        Measured on ``main``: ``bracket_gdt``, ``gusset_weldment`` and
        ``starfighter_wing`` are still refused, by the *GD&T* gate — a
        separate condition in ``release`` that this decision does not
        touch and that ``test_gdt_is_still_refused_for_its_own_reason``
        covers. Four sheets release; three do not, for a reason that has
        nothing to do with curves. A test whose name overstates its own
        assertion is how a reader ends up believing the wider claim.
        """
        margins = {}
        # Globbed rather than listed: a sheet added to ``drawings/``
        # after this was written would otherwise sit outside the
        # assertion silently, which is the failure mode a by-name list
        # has. ``starfighter_wing_detail`` joined the set this way.
        for name in _shipped_sheet_names():
            drawing = _drawing(name)
            over = drawing.curves_outside_release_tolerance()
            assert over == [], f'{name} is refused: {over}'
            limit = RELEASE_SAGITTA_FRACTION * drawing.tightest_tolerance_band()
            worst = max((polyline_sagitta(p)
                         for p in drawing.approximated_curves()), default=0.0)
            margins[name] = worst / limit

        # Two sheets share this margin, and not by coincidence: the
        # detail sheet magnifies the same hinge geometry, so the run
        # that costs the most sagitta is the same run.
        for sheet in ('starfighter_wing', 'starfighter_wing_detail'):
            assert margins[sheet] == pytest.approx(0.558, abs=0.02), (
                f'{sheet}: the tightest margin on any shipped sheet has '
                f'moved; if it is now near 1.0 the next tightened '
                f'dimension refuses that sheet')

    def test_the_manifold_is_released_over_its_own_edge_break(self,
                                                              tmp_path):
        """``sae_manifold``, and the number is the point.

        The sheet exists to call out the R1/8 edge break, and the curves
        that used to refuse it *are* that edge break, each arriving as
        33 sampled points. It was refused for them until 2026-09-09.
        Under the scaled rule it is released, because the approximation
        is a fraction of a percent of what the sheet asks for.

        Seven of them: three from each orthographic view and one from
        the section. The count has moved four times and each move is
        this assertion doing its job:

        - six to eight when the section view was added, the two being
          the bottom corner rounds the cutting plane passes through;
        - eight back to six under #387, which flipped which side every
          canonical view shows;
        - six back to eight on 2026-09-27, when named views turned 180°
          about Z and the section camera sat on the kept side of the
          +Y cut. The two extra runs were again 33-point fillets;
        - eight to seven once the section normal flipped to (0, −1, 0)
          so that camera stands on the removed side. One section fillet
          is an arc again; the other stays 33 points.

        The #387 move needs saying carefully, because the obvious
        reading of it is wrong. **The cut face did not change** —
        measured, one region of 448 points over the same bbox, x
        [-76.200, 0.000] and y [0.000, 38.100], before and after. The
        cut is a 3D half-space operation and #387 does not reach it.
        What changed is the section view's hidden-line pass: its
        polyline count is unmoved at 22, but which side the camera is on
        moved the visible/hidden split (7/15 before, 16/6 after) and two
        runs then arrived carrying exact circular arcs. The 2026-09-27
        turn put the camera back on the side where those two runs are
        polygons. Flipping the explicit normal to (0, −1, 0) puts the
        camera on the removed side, and one of those two runs is an
        arc again.
        """
        # 6, not 7, since #2777: the section's hidden runs are emptied
        # and the backends never drew them (OCC review 5334922791, B2).
        drawing = _drawing('sae_manifold')
        approximated = drawing.approximated_curves()
        assert len(approximated) == 6
        for curve in approximated:
            assert len(list(curve)) == 33

        # Still approximations — the rule did not stop seeing them, it
        # started weighing them.
        assert drawing.curves_outside_release_tolerance() == []

        out = drawing.release(tmp_path / 'manifold.dxf', backend='dxf')
        assert out.exists() and out.stat().st_size > 0

    def test_the_manifold_still_exports_as_a_draft(self, tmp_path):
        """Which is what the sheet is for: an R callout a reader can
        look at, not a released DXF."""
        out = _drawing('sae_manifold').export(tmp_path / 'manifold.dxf',
                                              backend='dxf')
        assert out.exists() and out.stat().st_size > 0

    def test_a_refused_release_writes_nothing(self, tmp_path):
        """The check runs before the export, so a refusal does not leave
        a file somebody could send.

        Synthetic rather than a shipped sheet, and that is the finding:
        **after Andrew's decision no sheet in ``drawings/`` is refused**,
        so there is no released document left to demonstrate this on.
        The subject is a coarse polygon on a jig-plate tolerance, which
        is the case the gate still exists for.
        """
        out = tmp_path / 'refused.dxf'

        with pytest.raises(ReleaseRefused):
            _coarse_polygon_drawing().release(out, backend='dxf')

        assert not out.exists()

    def test_the_refusal_names_the_band_it_measured_against(self, tmp_path):
        """A refusal a reader cannot act on is a refusal that gets
        overridden. It has to say what the error was, what the limit
        was, and where the limit came from — the old message quoted one
        fixed number from a design doc regardless of the sheet."""
        with pytest.raises(ReleaseRefused) as excinfo:
            _coarse_polygon_drawing().release(tmp_path / 'r.dxf',
                                              backend='dxf')

        message = str(excinfo.value)
        assert '0.02' in message, 'the measured sagitta is not in the message'
        assert '±0.0250' in message, 'the band it was weighed against is not'
        assert '10%' in message, 'nor is the fraction that set the limit'

    def test_a_draft_export_is_never_refused(self, tmp_path):
        """A draft is what you look at while deciding, and one that
        could not be produced because its geometry is imperfect would be
        useless exactly when it is wanted."""
        out = _drawing('coffee_mug').export(tmp_path / 'mug.dxf',
                                            backend='dxf')

        assert out.exists() and out.stat().st_size > 0

    def test_the_other_backends_are_unaffected(self, tmp_path):
        """The gate is DXF's. A sheet with a B-spline on it releases to
        LaTeX exactly as it did — the samples draw a curve there."""
        drawing = _drawing('coffee_mug')

        out = drawing.release(tmp_path / 'mug.tex', backend=RELEASE_BACKEND)

        assert out.exists()

    def test_gdt_is_still_refused_for_its_own_reason(self, tmp_path):
        """Two independent refusals. ``bracket_gdt``'s curves are all
        exact, so if it were released the reason could only be the
        typography — and it is."""
        drawing = _drawing('bracket_gdt')
        assert drawing.approximated_curves() == []

        with pytest.raises(ReleaseRefused, match='GD&T'):
            drawing.release(tmp_path / 'gdt.dxf', backend='dxf')


@pytest.mark.occ
def test_a_dxf_draft_carries_the_draft_marking(tmp_path):
    """Read out of the written file rather than reasoned about from the
    slot dict: the title block's GD&T draft marking fires for this
    backend like it does for PDF."""
    pytest.importorskip('ezdxf')
    import ezdxf

    out = _drawing('bracket_gdt').export(tmp_path / 'gdt.dxf', backend='dxf')
    texts = [e.dxf.text for e in ezdxf.readfile(out).modelspace()
             if e.dxftype() == 'TEXT']

    assert any('DRAFT' in t for t in texts)


def test_the_release_backend_is_unchanged():
    """Q3 did not promote DXF. ``latex`` is still the one that releases
    a GD&T sheet, and ``dxf`` is the one with the extra condition."""
    assert RELEASE_BACKEND == 'latex'
    assert DRAFT_ONLY_UNTIL_EXACT_BACKEND == 'dxf'
