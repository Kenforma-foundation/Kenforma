"""
tests/test_drawing_view_scale.py
=================================
What a view's scale does, and what it must not do.

Two defects live here, and they are the same defect seen from two ends:

**A dimension printed the length as drawn, not as built.** Every
annotation resolves its anchors through ``_view_point_to_sheet``, which
has already applied the view's scale, and the value text was measured
between those results. At ``view.scale=0.5`` the `bracket`'s 114.300 mm
plate printed **57.150** — with the tolerance still reading ±0.130,
because tolerances never went through the transform. Two halves of one
string in two different spaces.

**And ``Sheet.scale`` never reached the geometry.** ``View.scale``'s
docstring has said since D2 that ``None`` inherits the drawing's sheet
scale; eleven separate sites read ``1.0`` instead, so ``Sheet.C(scale=
'1:4')`` labelled the title block and drew the part at 1:1.

Neither had ever produced a wrong shipped sheet: nothing sets a view
scale, and all four shipped drawings are 1:1. That is also why they were
invisible — and why they had to be fixed together, because making sheet
scale effective without fixing the value would have turned a latent
wrong number into every scaled drawing's wrong number.

The sweep at the bottom is the check that found the first one: render a
real sheet twice at two scales and compare the text.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from kenforma.drawing import Drawing, Sheet, DrawingMetadata
from kenforma.drawing.annotation.dimension import _same_view, to_model_mm



def _bare_view(scale=None):
    """The smallest thing the ``View`` ABC will accept.

    ``OrthographicView`` refuses ``part=None`` — it would have nothing
    to project — and nothing here projects anything, so this subclasses
    the ABC directly rather than standing up a part for the sake of one
    float.
    """
    from kenforma.drawing._abc import View

    class _V(View):
        def __init__(self, scale):
            self.part = None
            self.pos = (0.0, 0.0)
            self.scale = scale

        def endpoint(self, geom_ref, at='center'):
            raise NotImplementedError

    return _V(scale)


def _ortho(part, scale):
    from kenforma.drawing import OrthographicView

    return OrthographicView(part=part, projection='front', pos=(216, 150),
                            scale=scale)


# ── The boundary ──────────────────────────────────────────────────────────────

class TestScaleIsNormalisedAtConstruction:
    """A third defect of the same family, found 2026-09-08 while writing
    the fillet radius-callout tests.

    ``Sheet`` takes ``scale='1:2'``; ``View`` took a multiplier. Two
    same-named arguments an author writes within a few lines of each
    other, and the string was **accepted** by the view and raised
    ``Unknown format code 'f' for object of type 'str'`` from inside the
    SVG backend's ``fmt`` — a boundary taking the wrong type and failing
    somewhere else, `docs/STATUS.md` §4 item 24's shape.

    No new parser and no new policy: ``parse_scale_ratio`` has always
    accepted both forms and always refused the bad ones, and
    ``Sheet.__post_init__`` has always run it. One parser with two
    callers, and this one was not calling it.
    """

    @pytest.mark.parametrize('given,expected', [
        ('1:1', 1.0), ('1:2', 0.5), ('2:1', 2.0), ('1:50', 0.02),
        (0.5, 0.5), (2, 2.0),
    ])
    def test_both_forms_land_on_the_multiplier(self, given, expected):
        view = _bare_view(given)
        view._normalise_scale()

        assert view.scale == pytest.approx(expected)
        assert isinstance(view.scale, float)

    def test_none_stays_none(self):
        """``None`` is not "no scale", it is "inherit the sheet's" — the
        promise ``effective_scale`` keeps. Normalising it to 1.0 would
        silently reintroduce the defect this file's second paragraph is
        about."""
        view = _bare_view(None)
        view._normalise_scale()

        assert view.scale is None
        assert view.effective_scale == 1.0

    @pytest.mark.parametrize('bad', ['1:0', 0, -1, 'nonsense', '1:2:3'])
    def test_a_bad_scale_is_refused_here_rather_than_in_a_backend(self,
                                                                  bad):
        view = _bare_view(bad)

        with pytest.raises(ValueError):
            view._normalise_scale()

    @pytest.mark.parametrize('bad', ['1:0', 0, -1, 'nonsense', [1, 2]])
    def test_the_refusal_names_both_spellings(self, bad):
        """``parse_scale_ratio``'s own messages are written from
        ``Sheet``'s vocabulary, where the ratio string is idiomatic and
        the multiplier is the form that also happens to work. An author
        who gets a *view's* scale wrong needs telling that either is
        allowed here — which is the whole point of the argument agreeing
        with ``Sheet``'s."""
        view = _bare_view(bad)

        with pytest.raises((ValueError, TypeError)) as exc:
            view._normalise_scale()

        assert "'1:2'" in str(exc.value)
        assert '0.5' in str(exc.value)
        assert repr(bad) in str(exc.value)

    def test_the_parsers_own_reason_survives(self):
        """Kept as the second sentence rather than replaced: 'parts must
        both be positive' is the specific half, and a message that only
        listed the two spellings would say less than the parser did."""
        view = _bare_view('1:0')

        with pytest.raises(ValueError, match='parts must both be positive'):
            view._normalise_scale()

    def test_a_wrong_type_stays_a_type_error(self):
        """A malformed ratio is a bad value; a list is a bad type.
        Collapsing them would tell a caller less than the parser does."""
        view = _bare_view([1, 2])

        with pytest.raises(TypeError):
            view._normalise_scale()

    @pytest.mark.occ
    def test_a_real_view_takes_the_string_the_sheet_takes(self):
        """Through the constructor, not the helper — the point is that an
        author writing ``OrthographicView(scale='1:2')`` gets a working
        view rather than an error from the SVG backend three calls
        later."""
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.color import ColorRegistry
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='p', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(20.0 * mm, 0.0 * mm)
            C = sk.point(20.0 * mm, 10.0 * mm)
            D = sk.point(0.0 * mm, 10.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(sk.coincident(A, sk.origin),
                         sk.horizontal(L1), sk.horizontal(L3),
                         sk.vertical(L2), sk.vertical(L4),
                         sk.length(L1) == 20.0 * mm,
                         sk.length(L2) == 10.0 * mm)
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')

        assert _ortho(part, '1:2').scale == pytest.approx(0.5)
        assert _ortho(part, 0.5).scale == pytest.approx(0.5)
        assert _ortho(part, None).scale is None

        with pytest.raises(ValueError, match='positive'):
            _ortho(part, -1)


# ── The conversion ────────────────────────────────────────────────────────────

class _ScaledView:
    """The only thing ``to_model_mm`` asks of a view."""

    def __init__(self, scale):
        self.effective_scale = scale


class TestToModelMm:
    """Sheet millimetres back to model millimetres."""

    def test_one_to_one_is_the_identity(self):
        assert to_model_mm(114.300, _ScaledView(1.0)) == 114.300

    def test_a_half_scale_view_doubles_the_drawn_length(self):
        """The measured case: 57.150 mm of paper is 114.300 mm of part."""
        assert to_model_mm(57.150, _ScaledView(0.5)) == pytest.approx(114.300)

    def test_an_enlargement_shrinks_it(self):
        assert to_model_mm(20.0, _ScaledView(2.0)) == pytest.approx(10.0)

    def test_it_is_exact_rather_than_approximate(self):
        """The view transform is a uniform scale, so this is a division,
        not a fit. Round-tripping must return the input bit for bit."""
        for scale in (0.125, 0.25, 0.5, 2.0, 4.0):
            view = _ScaledView(scale)
            assert to_model_mm(114.3 * scale, view) == pytest.approx(114.3)


class TestBothEndpointsShareAView:
    """A dimension measures one projection, so its endpoints must live in
    one view. Two views have their own scales *and* their own projection
    planes: the distance between a point in one and a point in the other
    is a distance across paper, not a dimension."""

    class _V:
        def __init__(self, projection):
            self.projection = projection

    class _P:
        def __init__(self, view):
            self.view = view

    def test_one_view_is_accepted(self):
        v = self._V('front')
        assert _same_view(self._P(v), self._P(v)) is None

    def test_two_views_are_refused(self):
        with pytest.raises(ValueError, match='same view'):
            _same_view(self._P(self._V('front')), self._P(self._V('top')))

    def test_the_refusal_names_both_views(self):
        with pytest.raises(ValueError) as exc:
            _same_view(self._P(self._V('front')), self._P(self._V('top')))

        assert "'front'" in str(exc.value) and "'top'" in str(exc.value)


# ── Sheet scale reaches the geometry ──────────────────────────────────────────

class TestTheSheetScaleIsEffective:
    """``Sheet.scale`` is the drawing's scale, and a view that does not
    override it is drawn at it. Eleven sites used to read 1.0."""

    def _view(self, sheet_scale, view_scale=None):
        d = Drawing(sheet=Sheet.C(scale=sheet_scale),
                    metadata=DrawingMetadata(title='T', drawing_number='X'))
        return d.view(_bare_view(scale=view_scale))

    def test_a_view_inherits_the_sheet(self):
        assert self._view('1:4').effective_scale == pytest.approx(0.25)

    def test_a_view_may_override_the_sheet(self):
        assert self._view('1:4', view_scale=1.0).effective_scale == 1.0

    def test_one_to_one_is_still_one(self):
        assert self._view('1:1').effective_scale == 1.0

    def test_an_enlargement_carries_through(self):
        assert self._view('2:1').effective_scale == pytest.approx(2.0)

    def test_a_view_never_registered_falls_back_to_one(self):
        """A view built but not handed to a drawing has no sheet to
        inherit from. 1.0 rather than an error: half the test suite and
        the whole autodim layout pass build views this way, and a view
        with no drawing is not a wrong drawing."""
        assert _bare_view().effective_scale == 1.0

    def test_the_sheet_is_read_at_registration(self):
        """The view is told its sheet scale, not given the drawing. A
        float, because that is all it needs."""
        view = self._view('1:2')

        assert view._sheet_scale == pytest.approx(0.5)
        assert not hasattr(view, 'drawing')


# ── The sweep that found it ───────────────────────────────────────────────────

@pytest.mark.occ
class TestAScaledSheetPrintsTheSameValues:
    """Render each shipped drawing at two view scales and compare every
    annotation value. The geometry must move; the numbers must not.

    This is the check that found the defect, kept as a test because it
    is the only one that covers every annotation kind at once —
    ``LinearDimension``, ``OrdinateDimension``, ``BaselineDimension``,
    the diametral callout and the GD&T frames — on real parts rather
    than on a stub whose scale nobody applied.
    """

    STEMS = ['bracket', 'bracket_gdt', 'coffee_mug', 'starfighter_wing']

    def _render(self, stem, view_scale, tmp_path):
        import runpy

        from kenforma.drawing._runner import _locate_drawing
        from kenforma.drawing.backend import get_backend

        source = Path('drawings') / f'{stem}.kendraw'
        ns = runpy.run_path(str(source), run_name='__kendraw__')
        drawing = _locate_drawing(ns)
        for view in drawing.views:
            view.scale = view_scale
        out = tmp_path / f'{stem}-{view_scale}.svg'
        get_backend('svg').render(drawing, out)
        return out.read_text(encoding='utf-8')

    def _values(self, svg):
        """Annotation text carrying a number, title block excluded."""
        body = svg.split('<g class="title-block-wrapper"')[0]
        return re.findall(r'>([^<>]*[0-9]\.[0-9]{2,}[^<>]*)<', body)

    @pytest.mark.parametrize('stem', STEMS)
    def test_the_values_do_not_move_with_the_scale(self, stem, tmp_path):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')

        full = self._render(stem, 1.0, tmp_path)
        half = self._render(stem, 0.5, tmp_path)

        assert self._values(full) == self._values(half), (
            f'{stem} prints different numbers at a different view scale. '
            f'A dimension states the part, not the paper.'
        )

    @pytest.mark.parametrize('stem', STEMS)
    def test_the_geometry_does_move(self, stem, tmp_path):
        """So the comparison above cannot pass by nothing happening."""
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')

        full = self._render(stem, 1.0, tmp_path)
        half = self._render(stem, 0.5, tmp_path)

        assert 'scale(1)' in full and 'scale(0.5)' in half
        assert full != half

    @pytest.mark.parametrize('stem', STEMS)
    def test_every_shipped_sheet_still_carries_values(self, stem, tmp_path):
        """A sheet that lost its annotations would pass the comparison
        with two empty lists."""
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')

        assert self._values(self._render(stem, 1.0, tmp_path))
