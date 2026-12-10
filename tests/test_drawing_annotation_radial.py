"""
tests/test_drawing_annotation_radial.py
========================================
Tests for the symbol registry, ``ViewCircle``, ``RadialDimension``,
and ``DiametralDimension`` — Phase D3 Thread B, Commit B4.

Two layers:

1. **Pure-Python** — symbol-registry lookups, ViewCircle dataclass,
   view.circle() factory, RadialDimension and DiametralDimension
   attribute model, validation, value formatting, SVG render via a
   stub ViewCircle that returns canned (centre, radius).

2. **OCC-gated** — full _resolve_circle roundtrip on a real
   cylindrical face. Lives in ``test_drawing_annotation_radial_occ.py``.
"""

from __future__ import annotations

import math
import re

import pytest

from kenforma.drawing.annotation import (
    RadialDimension,
    DiametralDimension,
    BilateralTol,
    LimitTol,
)
from kenforma.drawing.annotation._symbols import (
    DIAMETER_SYMBOL,
    RADIUS_PREFIX,
    glyph_for,
)
from kenforma.drawing.view import (
    OrthographicView,
    ViewCircle,
    HiddenLineData,
)


# ── Symbol registry ───────────────────────────────────────────────────────────

class TestSymbolRegistry:

    def test_diameter_svg_is_unicode(self):
        assert DIAMETER_SYMBOL['svg'] == '\u2300'

    def test_diameter_latex_is_diameter_macro(self):
        # Thread C's LaTeX backend reads this. Lock the value.
        assert DIAMETER_SYMBOL['latex'] == r'\diameter'

    def test_radius_prefix_just_r(self):
        assert RADIUS_PREFIX['svg'] == 'R'
        assert RADIUS_PREFIX['latex'] == 'R'

    def test_glyph_for_known_backend(self):
        assert glyph_for(DIAMETER_SYMBOL, 'svg') == '\u2300'
        assert glyph_for(DIAMETER_SYMBOL, 'latex') == r'\diameter'

    def test_glyph_for_unknown_backend_falls_back_to_svg(self):
        # Defensive: if a future backend isn't registered, SVG glyph
        # is the fallback rather than raising KeyError.
        assert glyph_for(DIAMETER_SYMBOL, 'pdf') == '\u2300'


# ── ViewCircle + view.circle() ────────────────────────────────────────────────

class _FakePart:
    def __init__(self, name='fake'):
        self.name = name

    def named_faces(self):
        return []


class TestViewCircleConstruction:

    def test_view_circle_is_a_dataclass(self):
        view = OrthographicView(part=_FakePart(), projection='front')
        # Construct directly (the user-facing path is view.circle()).
        face = object()
        vc = ViewCircle(view=view, geom_ref=face)
        assert vc.view is view
        assert vc.geom_ref is face

    def test_view_circle_factory_returns_view_circle(self):
        view = OrthographicView(part=_FakePart(), projection='front')
        face = object()
        vc = view.circle(face)
        assert isinstance(vc, ViewCircle)
        assert vc.view is view
        assert vc.geom_ref is face


# ── _CircularDimension common validation ──────────────────────────────────────

class TestCircularDimensionValidation:

    def _make_circle(self):
        view = OrthographicView(part=_FakePart(), projection='front')
        return ViewCircle(view=view, geom_ref=object())

    def test_radial_requires_circle(self):
        with pytest.raises(ValueError, match='requires a circle'):
            RadialDimension(pos=(0, 0))

    def test_diametral_requires_circle(self):
        with pytest.raises(ValueError, match='requires a circle'):
            DiametralDimension(pos=(0, 0))

    def test_radial_negative_precision_rejected(self):
        with pytest.raises(ValueError, match='precision must be >= 0'):
            RadialDimension(circle=self._make_circle(), precision=-1)

    def test_diametral_negative_precision_rejected(self):
        with pytest.raises(ValueError, match='precision must be >= 0'):
            DiametralDimension(circle=self._make_circle(), precision=-1)

    def test_radial_zero_count_rejected(self):
        # Y14.5 §1.7.5 count prefix is 1, 2, 3, ...; count=0 makes no
        # physical sense and would render an empty prefix.
        with pytest.raises(ValueError, match='count must be >= 1'):
            RadialDimension(circle=self._make_circle(), count=0)

    def test_diametral_negative_count_rejected(self):
        with pytest.raises(ValueError, match='count must be >= 1'):
            DiametralDimension(circle=self._make_circle(), count=-1)

    def test_default_count_is_one(self):
        # count=1 is the default — preserves the no-prefix rendering for
        # single-hole callouts written before D4 added the count
        # parameter.
        d = DiametralDimension(circle=self._make_circle())
        assert d.count == 1


class TestUsesDefaultTolerance:

    def _make_circle(self):
        view = OrthographicView(part=_FakePart(), projection='front')
        return ViewCircle(view=view, geom_ref=object())

    def test_radial_without_tolerance_uses_default(self):
        d = RadialDimension(circle=self._make_circle())
        assert d.uses_default_tolerance() is True

    def test_radial_with_explicit_tolerance(self):
        d = RadialDimension(
            circle=self._make_circle(),
            tolerance=BilateralTol(0.01),
        )
        assert d.uses_default_tolerance() is False

    def test_diametral_without_tolerance(self):
        d = DiametralDimension(circle=self._make_circle())
        assert d.uses_default_tolerance() is True

    def test_diametral_with_explicit_tolerance(self):
        d = DiametralDimension(
            circle=self._make_circle(),
            tolerance=BilateralTol(0.01),
        )
        assert d.uses_default_tolerance() is False


# ── Value-formatting differences ──────────────────────────────────────────────

class TestDisplayedValue:

    def _make_circle(self):
        view = OrthographicView(part=_FakePart(), projection='front')
        return ViewCircle(view=view, geom_ref=object())

    def test_radial_displays_radius(self):
        d = RadialDimension(circle=self._make_circle())
        display, for_tol = d._displayed_value(5.0)
        assert display == 5.0
        assert for_tol == 5.0

    def test_diametral_displays_2x_radius(self):
        d = DiametralDimension(circle=self._make_circle())
        display, for_tol = d._displayed_value(5.0)
        assert display == 10.0
        assert for_tol == 10.0

    def test_radial_prefix(self):
        d = RadialDimension(circle=self._make_circle())
        assert d._prefix('svg') == 'R'

    def test_diametral_prefix(self):
        d = DiametralDimension(circle=self._make_circle())
        assert d._prefix('svg') == '\u2300'


# ── SVG render path with a stub ViewCircle ────────────────────────────────────

class _StubViewCircle:
    """A ViewCircle stand-in that returns canned (centre, radius)
    without invoking OCC. The parent view has a pre-populated HLR
    bbox so the dimension's sheet-coordinate transform works."""

    def __init__(self, view, centre=(0.0, 0.0), radius=5.0):
        self.view = view
        self.geom_ref = object()
        self._centre = centre
        self._radius = radius

    def resolve(self):
        return (self._centre, self._radius)


class _StubView(OrthographicView):
    def __post_init__(self):
        super().__post_init__()
        # Bbox centred at origin so view-local (0,0) ↔ sheet (pos).
        data = HiddenLineData()
        data.bbox = (-10.0, -10.0, 10.0, 10.0)
        self._hidden_line_data = data


class _StubDrawing:
    """Minimal Drawing-like object — just default_tolerance access."""
    default_tolerance = BilateralTol(0.005)


class TestSVGRender:

    def _render(self, dim, view_pos=(200, 150), view_scale=1.0):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, _StubDrawing())
        return '\n'.join(backend._lines)

    def test_radial_emits_circular_dimension_group(self):
        view = _StubView(part=_FakePart(), projection='front',
                         pos=(200, 150), scale=1.0)
        circle = _StubViewCircle(view=view, centre=(0.0, 0.0), radius=5.0)
        dim = RadialDimension(circle=circle, pos=(220, 170))
        out = self._render(dim)
        assert 'class="circular-dimension' in out
        assert re.search(r'class="circular-dimension[^"]*\sradial\b', out)

    def test_diametral_emits_circular_dimension_group(self):
        view = _StubView(part=_FakePart(), projection='front',
                         pos=(200, 150), scale=1.0)
        circle = _StubViewCircle(view=view, centre=(0.0, 0.0), radius=5.0)
        dim = DiametralDimension(circle=circle, pos=(220, 170))
        out = self._render(dim)
        assert 'class="circular-dimension' in out
        assert re.search(r'class="circular-dimension[^"]*\sdiametral\b', out)

    def test_radial_text_starts_with_R(self):
        view = _StubView(part=_FakePart(), projection='front',
                         pos=(200, 150), scale=1.0)
        circle = _StubViewCircle(view=view, centre=(0.0, 0.0), radius=5.0)
        dim = RadialDimension(
            circle=circle, pos=(220, 170),
            tolerance=BilateralTol(0.005),
        )
        out = self._render(dim)
        # Look for the text element with 'R5.000' (radius prefix + value).
        assert '>R5.000' in out

    def test_diametral_text_starts_with_diameter_symbol(self):
        view = _StubView(part=_FakePart(), projection='front',
                         pos=(200, 150), scale=1.0)
        circle = _StubViewCircle(view=view, centre=(0.0, 0.0), radius=5.0)
        dim = DiametralDimension(
            circle=circle, pos=(220, 170),
            tolerance=BilateralTol(0.005),
        )
        out = self._render(dim)
        # The XML escaper escapes unicode codepoints as numeric entities;
        # the diameter sign U+2300 may appear either raw or as &#8960;.
        # Check both forms.
        assert ('\u2300' + '10.000') in out or '&#8960;10.000' in out

    def test_diametral_value_is_2x_radius(self):
        # radius=7.5 → diameter=15.0. Make sure the doubling actually
        # happens in the rendered text.
        view = _StubView(part=_FakePart(), projection='front',
                         pos=(200, 150), scale=1.0)
        circle = _StubViewCircle(view=view, centre=(0.0, 0.0), radius=7.5)
        dim = DiametralDimension(
            circle=circle, pos=(220, 170),
            tolerance=BilateralTol(0.005),
        )
        out = self._render(dim)
        assert '15.000' in out
        assert '7.500' not in out      # the radius shouldn't appear

    def test_radial_emits_leader_line_and_arrowhead(self):
        view = _StubView(part=_FakePart(), projection='front',
                         pos=(200, 150), scale=1.0)
        circle = _StubViewCircle(view=view, centre=(0.0, 0.0), radius=5.0)
        dim = RadialDimension(circle=circle, pos=(220, 170))
        out = self._render(dim)
        # Leader is a <line>; arrowhead is a filled <polygon>.
        assert '<line ' in out
        assert '<polygon ' in out

    def test_text_pos_at_centre_skips_render(self):
        # If the user's pos coincides with the circle centre, leader
        # direction is undefined; render should bail without crashing.
        view = _StubView(part=_FakePart(), projection='front',
                         pos=(200, 150), scale=1.0)
        circle = _StubViewCircle(view=view, centre=(0.0, 0.0), radius=5.0)
        # circle resolves to sheet centre (200, 150); set pos to same.
        dim = RadialDimension(circle=circle, pos=(200, 150))
        out = self._render(dim)
        # Render skipped: no group output (the function returns before
        # opening the <g>).
        assert 'class="circular-dimension"' not in out

    def test_render_with_explicit_tolerance(self):
        # Verify tolerance.render_suffix is consulted.
        view = _StubView(part=_FakePart(), projection='front',
                         pos=(200, 150), scale=1.0)
        circle = _StubViewCircle(view=view, centre=(0.0, 0.0), radius=5.0)
        dim = DiametralDimension(
            circle=circle, pos=(220, 170),
            tolerance=BilateralTol(0.025),
        )
        out = self._render(dim)
        # Bilateral tolerance renders as ±0.025
        assert '±0.025' in out or '&#177;0.025' in out

    def test_count_prefix_when_count_greater_than_one(self):
        # Y14.5 §1.7.5: when the same diameter applies to multiple
        # identical features, one leader points at a representative
        # hole and the text reads 'N× ⌀X.XXX'.
        view = _StubView(part=_FakePart(), projection='front',
                         pos=(200, 150), scale=1.0)
        circle = _StubViewCircle(view=view, centre=(0.0, 0.0), radius=4.7625)
        dim = DiametralDimension(
            circle=circle, pos=(220, 170),
            tolerance=BilateralTol(0.025),
            count=4,
        )
        out = self._render(dim)
        # The × may be raw or XML-escaped depending on the SVG writer.
        assert '4× ' in out or '4&#215; ' in out

    def test_no_count_prefix_when_count_is_one(self):
        # Default (count=1) preserves pre-D4 single-hole behaviour:
        # no prefix on the value text.
        view = _StubView(part=_FakePart(), projection='front',
                         pos=(200, 150), scale=1.0)
        circle = _StubViewCircle(view=view, centre=(0.0, 0.0), radius=4.7625)
        dim = DiametralDimension(
            circle=circle, pos=(220, 170),
            tolerance=BilateralTol(0.025),
        )
        out = self._render(dim)
        assert '1× ' not in out and '1&#215; ' not in out

    def test_text_position_offset_from_pos(self):
        # The text-anchor is at pos + small gap outward. Centre at
        # sheet (200,150), pos at (220,150) → outward direction is +X
        # → text x is slightly to the right of 220.
        view = _StubView(part=_FakePart(), projection='front',
                         pos=(200, 150), scale=1.0)
        circle = _StubViewCircle(view=view, centre=(0.0, 0.0), radius=5.0)
        dim = RadialDimension(circle=circle, pos=(220, 150))
        out = self._render(dim)
        # Check for the text-anchor transform near pos. DIM_TEXT_GAP=1.0.
        # text_x should be 221 (220 + 1*1.0).
        assert 'translate(221' in out


# ── precision parameter ───────────────────────────────────────────────────────

class TestPrecision:

    def _setup(self, precision, radius=5.0):
        from kenforma.drawing.backend.svg import SVGBackend
        view = _StubView(part=_FakePart(), projection='front',
                         pos=(200, 150), scale=1.0)
        circle = _StubViewCircle(view=view, centre=(0.0, 0.0), radius=radius)
        dim = RadialDimension(circle=circle, pos=(220, 170),
                              precision=precision,
                              tolerance=BilateralTol(0.005))
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, _StubDrawing())
        return '\n'.join(backend._lines)

    def test_precision_0(self):
        assert '>R5 ' in self._setup(0)

    def test_precision_2(self):
        assert '>R5.00' in self._setup(2)

    def test_precision_4(self):
        assert '>R5.0000' in self._setup(4)


# ── Exports ───────────────────────────────────────────────────────────────────

class TestExports:

    def test_radial_in_annotation_package(self):
        from kenforma.drawing.annotation import RadialDimension as RD
        assert RD is RadialDimension

    def test_diametral_in_annotation_package(self):
        from kenforma.drawing.annotation import DiametralDimension as DD
        assert DD is DiametralDimension

    def test_view_circle_in_view_package(self):
        from kenforma.drawing.view import ViewCircle as VC
        assert VC is ViewCircle
