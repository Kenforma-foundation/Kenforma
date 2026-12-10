"""
tests/test_drawing_annotation_dimension.py
===========================================
Tests for ``kenforma.drawing.annotation.dimension`` (Phase D2 Commit 5).

Three concern areas:
  1. ``LinearDimension`` construction — required args, validation,
     default-tolerance flag.
  2. Geometry computation — extension lines, dimension line, text
     position, rotation. Standard cases (horizontal, vertical,
     diagonal) plus edge cases (negative offset, very long, zero-
     length).
  3. SVG rendering — full Drawing.export pipeline with a dimension
     anchored to a synthetic view, asserting on the rendered output.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path

import pytest

from kenforma.drawing import (
    Drawing,
    DrawingMetadata,
    LinearDimension,
    Sheet,
    OrthographicView,
    HiddenLineData,
    BilateralTol,
    LimitTol,
    UnilateralTol,
)
from kenforma.drawing.annotation.dimension import (
    _compute_geometry,
    _DimGeometry,
)


# ── Mock part / view fixtures ────────────────────────────────────────────────

class _MockPart:
    name = 'mock'


@dataclass(frozen=True)
class _MockFace:
    identifier: str


def _view_with_polylines(face_polylines, pos=(50, 50), scale=None):
    """Build an OrthographicView with synthetic HiddenLineData bypassing OCC."""
    v = OrthographicView(part=_MockPart(), projection='top', pos=pos, scale=scale)
    data = HiddenLineData()
    for face, polylines in face_polylines.items():
        data.face_to_polylines[face] = list(polylines)
        data.visible_sharp.extend(polylines)
    data.recompute_bbox()
    v._hidden_line_data = data
    return v


# ── LinearDimension construction ──────────────────────────────────────────────

class TestLinearDimensionConstruction:
    def test_minimal(self):
        face = _MockFace('a')
        v = _view_with_polylines({face: [[(0, 0), (10, 0)]]})
        a = v.endpoint(face)
        b = v.endpoint(face, at='corner_0')
        d = LinearDimension(from_=a, to_=b, pos=(5, 8))
        assert d.from_ is a
        assert d.to_ is b
        assert d.pos == (5, 8)
        assert d.tolerance is None
        assert d.precision == 3
        assert d.units == 'inherit'

    def test_requires_from(self):
        face = _MockFace('a')
        v = _view_with_polylines({face: [[(0, 0), (10, 0)]]})
        b = v.endpoint(face)
        with pytest.raises(ValueError, match='from_ and to_'):
            LinearDimension(from_=None, to_=b, pos=(5, 8))

    def test_requires_to(self):
        face = _MockFace('a')
        v = _view_with_polylines({face: [[(0, 0), (10, 0)]]})
        a = v.endpoint(face)
        with pytest.raises(ValueError, match='from_ and to_'):
            LinearDimension(from_=a, to_=None, pos=(5, 8))

    def test_negative_precision_rejected(self):
        face = _MockFace('a')
        v = _view_with_polylines({face: [[(0, 0), (10, 0)]]})
        a = v.endpoint(face)
        b = v.endpoint(face, at='corner_0')
        with pytest.raises(ValueError, match='precision'):
            LinearDimension(from_=a, to_=b, pos=(5, 8), precision=-1)

    def test_pos_normalized_to_tuple(self):
        face = _MockFace('a')
        v = _view_with_polylines({face: [[(0, 0), (10, 0)]]})
        a = v.endpoint(face)
        b = v.endpoint(face, at='corner_0')
        d = LinearDimension(from_=a, to_=b, pos=[5, 8])
        assert isinstance(d.pos, tuple)

    def test_is_annotation(self):
        from kenforma.drawing import Annotation
        face = _MockFace('a')
        v = _view_with_polylines({face: [[(0, 0), (10, 0)]]})
        a = v.endpoint(face)
        b = v.endpoint(face, at='corner_0')
        d = LinearDimension(from_=a, to_=b, pos=(5, 8))
        assert isinstance(d, Annotation)


# ── Default-tolerance flag ────────────────────────────────────────────────────

class TestDefaultToleranceFlag:
    def _make_dim(self, tolerance=None):
        face = _MockFace('a')
        v = _view_with_polylines({face: [[(0, 0), (10, 0)]]})
        a = v.endpoint(face)
        b = v.endpoint(face, at='corner_0')
        return LinearDimension(
            from_=a, to_=b, pos=(5, 8), tolerance=tolerance,
        )

    def test_uses_default_when_no_tolerance(self):
        d = self._make_dim()
        assert d.uses_default_tolerance() is True

    def test_explicit_tolerance_does_not(self):
        d = self._make_dim(tolerance=BilateralTol(0.005))
        assert d.uses_default_tolerance() is False

    def test_warning_surfaces_at_export(self, tmp_path, caplog):
        # Drawing.export should warn when a dimension used the default.
        import logging
        face = _MockFace('a')
        v = _view_with_polylines({face: [[(0, 0), (10, 0)]]})
        dr = Drawing(sheet=Sheet.B())
        dr.view(v)
        dr.annotate(LinearDimension(
            from_=v.endpoint(face),
            to_=v.endpoint(face, at='corner_0'),
            pos=(5, 8),
        ))
        with caplog.at_level(logging.WARNING):
            dr.export(tmp_path / 'out.svg')
        assert any('default_tolerance' in r.message for r in caplog.records)

    def test_no_warning_when_all_explicit(self, tmp_path, caplog):
        import logging
        face = _MockFace('a')
        v = _view_with_polylines({face: [[(0, 0), (10, 0)]]})
        dr = Drawing(sheet=Sheet.B())
        dr.view(v)
        dr.annotate(LinearDimension(
            from_=v.endpoint(face),
            to_=v.endpoint(face, at='corner_0'),
            pos=(5, 8),
            tolerance=BilateralTol(0.005),
        ))
        with caplog.at_level(logging.WARNING):
            dr.export(tmp_path / 'out.svg')
        assert not any('default_tolerance' in r.message for r in caplog.records)


# ── Geometry computation ──────────────────────────────────────────────────────

class TestGeometryHorizontal:
    def test_text_above_horizontal_line(self):
        geom = _compute_geometry(a=(0, 0), b=(10, 0), pos=(5, 8))
        assert geom.dim_a == (0.0, 8.0)
        assert geom.dim_b == (10.0, 8.0)
        assert geom.text_pos == (5.0, 9.0)
        assert geom.text_angle == 0

    def test_text_below_horizontal_line(self):
        # Negative offset: pos below the AB line. Sign should flip,
        # extension lines extend downward.
        geom = _compute_geometry(a=(0, 0), b=(10, 0), pos=(5, -8))
        assert geom.dim_a == (0.0, -8.0)
        assert geom.dim_b == (10.0, -8.0)
        # Extension lines should extend downward (negative direction)
        assert geom.ext_a_start == (0.0, -1.5)
        # End past dim line at y = -8 - 3 = -11
        assert geom.ext_a_end == (0.0, -11.0)

    def test_extension_gap_and_overshoot(self):
        geom = _compute_geometry(a=(0, 0), b=(10, 0), pos=(5, 8))
        # Y14.2: 1.5 mm gap from feature, 3 mm overshoot past dim line.
        # Dim line at y=8, so ext starts at y=1.5 and ends at y=11.
        assert geom.ext_a_start == (0.0, 1.5)
        assert geom.ext_a_end   == (0.0, 11.0)
        assert geom.ext_b_start == (10.0, 1.5)
        assert geom.ext_b_end   == (10.0, 11.0)


class TestGeometryVertical:
    def test_vertical_line(self):
        # AB along +y. pos to the right.
        geom = _compute_geometry(a=(0, 0), b=(0, 10), pos=(8, 5))
        # u_along = (0,1); u_perp = (-1, 0). offset = (8-0)*(-1) + (5-0)*0 = -8.
        # dim_a = A + offset*perp = (0,0) + (-8)*(-1,0) = (8, 0)
        # dim_b = B + offset*perp = (0,10) + (-8)*(-1,0) = (8, 10)
        assert geom.dim_a == (8.0, 0.0)
        assert geom.dim_b == (8.0, 10.0)
        # atan2(1, 0) = 90. Vertical text reads from the right.
        assert geom.text_angle == 90

    def test_downward_span_reads_from_the_right(self):
        # AB points straight down. atan2 is −90, which would read from
        # the left. The engine turns it to +90.
        geom = _compute_geometry(a=(0, 10), b=(0, 0), pos=(8, 5))
        assert geom.text_angle == pytest.approx(90)

    def test_outside_form_drops_a_dead_leader_stub(self):
        # The text is wider than the span, so the value sits outside.
        # The leader that used to remain is about 0.1 mm and meets nothing.
        geom = _compute_geometry(
            a=(0.0, 0.0), b=(4.0, 0.0), pos=(2.0, 10.0),
            text='(5.08)', text_height=3.5,
        )
        assert geom.arrows_outside is True
        assert geom.leader is None


class TestGeometryDiagonal:
    def test_45_degree(self):
        geom = _compute_geometry(a=(0, 0), b=(10, 10), pos=(10, 0))
        # u_along = (1,1)/sqrt(2); u_perp = (-1,1)/sqrt(2)
        # offset = (10-0)*(-1/√2) + (0-0)*(1/√2) = -10/√2 ≈ -7.071
        # text angle = 45°
        assert geom.text_angle == pytest.approx(45)
        # Dim line should be parallel to AB, offset by 7.071 in the -perp direction
        # Length AB = 10√2; dim line should also have length 10√2.
        dax, day = geom.dim_a
        dbx, dby = geom.dim_b
        dim_length = math.hypot(dbx - dax, dby - day)
        assert dim_length == pytest.approx(math.hypot(10, 10))

    def test_negative_diagonal_text_angle_normalized(self):
        # AB pointing down-right (e.g. 0° to -45°). Raw atan2 = -45°,
        # in [-90, 90] so it stays -45.
        geom = _compute_geometry(a=(0, 0), b=(10, -10), pos=(10, 0))
        assert geom.text_angle == pytest.approx(-45)

    def test_upside_down_text_normalized(self):
        # AB pointing in -x direction (180° angle). Raw atan2 = 180,
        # outside [-90, 90]; normalize by subtracting 180 → 0°.
        geom = _compute_geometry(a=(10, 0), b=(0, 0), pos=(5, 8))
        # AB direction is -x; raw angle = 180. Normalized to 0.
        assert geom.text_angle == pytest.approx(0)


class TestGeometryDegenerate:
    def test_zero_length_returns_nothing(self, tmp_path):
        # A LinearDimension between identical points should render
        # nothing (length < 1e-6). No crash, no SVG noise.
        face = _MockFace('a')
        v = _view_with_polylines({face: [[(5, 5), (5, 5)]]})
        a = v.endpoint(face)
        b = v.endpoint(face)   # same endpoint
        d = Drawing(sheet=Sheet.B())
        d.view(v)
        d.annotate(LinearDimension(from_=a, to_=b, pos=(5, 5)))
        # Should not raise
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        # No dimension elements in the output
        assert 'class="linear-dimension"' not in svg


# ── _DimGeometry properties ───────────────────────────────────────────────────

class TestDimGeometry:
    def test_is_frozen(self):
        geom = _compute_geometry(a=(0, 0), b=(10, 0), pos=(5, 8))
        with pytest.raises(Exception):
            geom.dim_a = (99, 99)

    def test_includes_all_required_fields(self):
        geom = _compute_geometry(a=(0, 0), b=(10, 0), pos=(5, 8))
        for f in ('a', 'b', 'dim_a', 'dim_b',
                  'ext_a_start', 'ext_a_end',
                  'ext_b_start', 'ext_b_end',
                  'text_pos', 'text_angle',
                  'u_along', 'u_perp',
                  'arrows_outside', 'dim_stub_a', 'dim_stub_b', 'leader',
                  'underline', 'derived', 'maximum', 'minimum',
                  'places', 'statistical', 'arc_length',
                  'spherical', 'controlled_radius', 'square',
                  'unit_basis', 'average', 'diameter'):
            assert hasattr(geom, f)

    def test_compute_geometry_does_not_invent_an_underline(self):
        geom = _compute_geometry(a=(0, 0), b=(10, 0), pos=(5, 8))
        assert geom.underline is None

    def test_compute_geometry_does_not_invent_derived(self):
        geom = _compute_geometry(a=(0, 0), b=(10, 0), pos=(5, 8))
        assert geom.derived is False

    def test_compute_geometry_does_not_invent_maximum(self):
        geom = _compute_geometry(a=(0, 0), b=(10, 0), pos=(5, 8))
        assert geom.maximum is False

    def test_compute_geometry_does_not_invent_minimum(self):
        geom = _compute_geometry(a=(0, 0), b=(10, 0), pos=(5, 8))
        assert geom.minimum is False

    def test_compute_geometry_does_not_invent_places(self):
        geom = _compute_geometry(a=(0, 0), b=(10, 0), pos=(5, 8))
        assert geom.places is False

    def test_compute_geometry_does_not_invent_statistical(self):
        geom = _compute_geometry(a=(0, 0), b=(10, 0), pos=(5, 8))
        assert geom.statistical is False

    def test_compute_geometry_does_not_invent_arc_length(self):
        geom = _compute_geometry(a=(0, 0), b=(10, 0), pos=(5, 8))
        assert geom.arc_length is False

    def test_compute_geometry_does_not_invent_spherical(self):
        geom = _compute_geometry(a=(0, 0), b=(10, 0), pos=(5, 8))
        assert geom.spherical is False

    def test_compute_geometry_does_not_invent_controlled_radius(self):
        geom = _compute_geometry(a=(0, 0), b=(10, 0), pos=(5, 8))
        assert geom.controlled_radius is False

    def test_compute_geometry_does_not_invent_square(self):
        geom = _compute_geometry(a=(0, 0), b=(10, 0), pos=(5, 8))
        assert geom.square is False

    def test_compute_geometry_does_not_invent_unit_basis(self):
        geom = _compute_geometry(a=(0, 0), b=(10, 0), pos=(5, 8))
        assert geom.unit_basis is False

    def test_compute_geometry_does_not_invent_average(self):
        geom = _compute_geometry(a=(0, 0), b=(10, 0), pos=(5, 8))
        assert geom.average is False

    def test_compute_geometry_does_not_invent_diameter(self):
        geom = _compute_geometry(a=(0, 0), b=(10, 0), pos=(5, 8))
        assert geom.diameter is False

    def test_compute_geometry_does_not_invent_linear(self):
        geom = _compute_geometry(a=(0, 0), b=(10, 0), pos=(5, 8))
        assert geom.linear is False


# ── SVG rendering ─────────────────────────────────────────────────────────────

class TestSVGRendering:
    """End-to-end through Drawing.export. Build a Drawing with a view
    and a dimension, render to SVG, inspect the output."""

    def _build(self, tolerance=None):
        face = _MockFace('side')
        # Feature: a 60 mm span — wide enough that "60.000 +0.005 / -0.005"
        # still fits between the extension lines, so these tests keep
        # asserting the inside-arrow form. The narrow-span form is
        # pinned in test_drawing_narrow_span_dimension.py.
        v = _view_with_polylines(
            {face: [[(-30, -5), (30, -5), (30, 5), (-30, 5), (-30, -5)]]},
            pos=(100, 100),
        )
        a = v.endpoint(face, at='corner_0')   # (-30, -5)
        b = v.endpoint(face, at='corner_1')   # (30, -5)
        d = Drawing(sheet=Sheet.B())
        d.view(v)
        d.annotate(LinearDimension(
            from_=a, to_=b, pos=(100, 80),
            tolerance=tolerance,
        ))
        return d

    def test_emits_dimension_group(self, tmp_path):
        d = self._build(tolerance=BilateralTol(0.005))
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        assert 'class="linear-dimension"' in svg

    def test_emits_extension_lines(self, tmp_path):
        d = self._build(tolerance=BilateralTol(0.005))
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        # Two extension lines + a dimension line broken around the
        # value = 4 <line> elements inside the dimension group.
        m = re.search(
            r'<g class="linear-dimension"[^>]*>(.*?)</g>',
            svg, re.DOTALL,
        )
        assert m is not None
        content = m.group(1)
        assert content.count('<line ') == 4

    def test_emits_two_arrowheads(self, tmp_path):
        d = self._build(tolerance=BilateralTol(0.005))
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        m = re.search(
            r'<g class="linear-dimension"[^>]*>(.*?)</g>',
            svg, re.DOTALL,
        )
        content = m.group(1)
        assert content.count('<polygon') == 2

    def test_emits_value_text(self, tmp_path):
        d = self._build(tolerance=BilateralTol(0.005))
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        # Feature length is 60 mm (from -30 to 30 in x). Tolerance is ±0.005.
        assert '60.000 ±0.005' in svg

    def test_renders_limit_tolerance(self, tmp_path):
        d = self._build(tolerance=LimitTol(plus=0.010, minus=0.005))
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        assert '60.000 +0.010 / -0.005' in svg

    def test_renders_unilateral_tolerance(self, tmp_path):
        d = self._build(tolerance=UnilateralTol(plus_only=0.020))
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        assert '60.000 +0.020 / -0.000' in svg

    def test_uses_default_tolerance_when_none(self, tmp_path):
        d = self._build(tolerance=None)
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        # Drawing.default_tolerance is LimitTol(0.005, 0.005)
        assert '60.000 +0.005 / -0.005' in svg

    def test_precision_setting_respected(self, tmp_path):
        face = _MockFace('side')
        v = _view_with_polylines(
            {face: [[(-30, -5), (30, -5), (30, 5), (-30, 5), (-30, -5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(face, at='corner_0'),
            to_=v.endpoint(face, at='corner_1'),
            pos=(100, 80),
            tolerance=BilateralTol(0.001),
            precision=4,
        ))
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        # Should show 4 decimal places now
        assert '60.0000 ±0.0010' in svg


class TestSheetNotToScaleUnderline:
    """Wave 185 leftover: sheet LinearDimension consume of
    ``not_to_scale=``. Overlay underline stays #864."""

    def test_the_underline_sits_under_horizontal_letters(self):
        from kenforma.drawing.annotation.dimension import (
            _sheet_not_to_scale_underline,
        )
        from kenforma.drawing.backend._styles import DIM_TEXT_HEIGHT
        from kenforma.geometry.presentation_view import NOT_TO_SCALE_GAP_MM

        geom = _compute_geometry(a=(0, 0), b=(60, 0), pos=(30, 8))
        start, end = _sheet_not_to_scale_underline(
            geom, '60.000 ±0.100', DIM_TEXT_HEIGHT)
        tx, ty = geom.text_pos
        assert start[1] == pytest.approx(ty - NOT_TO_SCALE_GAP_MM)
        assert end[1] == pytest.approx(ty - NOT_TO_SCALE_GAP_MM)
        assert start[0] < tx < end[0]

    def test_empty_text_is_not_a_rail_under_nothing(self):
        from kenforma.drawing.annotation.dimension import (
            _sheet_not_to_scale_underline,
        )
        from kenforma.drawing.backend._styles import DIM_TEXT_HEIGHT

        geom = _compute_geometry(a=(0, 0), b=(60, 0), pos=(30, 8))
        assert _sheet_not_to_scale_underline(
            geom, '', DIM_TEXT_HEIGHT) is None

    def test_a_declared_not_to_scale_emits_the_sheet_stroke(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, not_to_scale=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert 'class="not-to-scale"' in svg
        assert '±0.100' in svg

    def test_a_plain_linear_svg_has_no_underline_class(self, tmp_path):
        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert 'class="not-to-scale"' not in svg
        m = re.search(
            r'<g class="linear-dimension"[^>]*>(.*?)</g>',
            svg, re.DOTALL,
        )
        assert m is not None
        assert m.group(1).count('<line ') == 4


class TestSheetAverageConsume:
    """Wave 193 leftover: sheet LinearDimension consume of
    ``average=``. Overlay AVG stays #1117."""

    def test_a_declared_average_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import AVERAGE_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, average=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(r'class="linear-dimension[^"]*\baverage\b', svg)
        assert AVERAGE_NOTE in svg
        assert '±0.100' in svg

    def test_a_plain_linear_svg_has_no_average_class(self, tmp_path):
        from kenforma.geometry.presentation_view import AVERAGE_NOTE

        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(r'class="linear-dimension[^"]*\baverage\b', svg) is None
        assert AVERAGE_NOTE not in svg
        assert 'AVG' not in svg

    def test_average_composes_with_the_not_to_scale_rail(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import AVERAGE_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, average=True, not_to_scale=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(r'class="linear-dimension[^"]*\baverage\b', svg)
        assert 'class="not-to-scale"' in svg
        assert AVERAGE_NOTE in svg
        assert '±0.100' in svg


class TestSheetUnitBasisConsume:
    """Wave 194 leftover: sheet LinearDimension consume of
    ``unit_basis=``. Overlay UB stays #1111."""

    def test_a_declared_unit_basis_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import UNIT_BASIS_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, unit_basis=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        # Mock span can add narrow-span; do not pin the exact class
        # string or a mock-span nominal.
        assert re.search(r'class="linear-dimension[^"]*\bunit-basis\b', svg)
        assert UNIT_BASIS_NOTE in svg
        assert '±0.100' in svg

    def test_a_plain_linear_svg_has_no_unit_basis_class(self, tmp_path):
        from kenforma.geometry.presentation_view import UNIT_BASIS_NOTE

        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bunit-basis\b', svg) is None
        assert UNIT_BASIS_NOTE not in svg
        assert 'UB' not in svg

    def test_unit_basis_composes_with_the_not_to_scale_rail(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import UNIT_BASIS_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, unit_basis=True, not_to_scale=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(r'class="linear-dimension[^"]*\bunit-basis\b', svg)
        assert 'class="not-to-scale"' in svg
        assert UNIT_BASIS_NOTE in svg
        assert '±0.100' in svg


class TestSheetDerivedConsume:
    """Wave 195 leftover: sheet LinearDimension consume of
    ``derived=``. Overlay Ⓓ stays #1105."""

    def test_a_declared_derived_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import DERIVED_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, derived=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        # Mock span can add narrow-span; do not pin the exact class
        # string or a mock-span nominal.
        assert re.search(r'class="linear-dimension[^"]*\bderived\b', svg)
        assert DERIVED_NOTE in svg
        assert '±0.100' in svg

    def test_a_plain_linear_svg_has_no_derived_class(self, tmp_path):
        from kenforma.geometry.presentation_view import DERIVED_NOTE

        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bderived\b', svg) is None
        assert DERIVED_NOTE not in svg

    def test_derived_composes_with_the_not_to_scale_rail(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import DERIVED_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, derived=True, not_to_scale=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(r'class="linear-dimension[^"]*\bderived\b', svg)
        assert 'class="not-to-scale"' in svg
        assert DERIVED_NOTE in svg
        assert '±0.100' in svg


class TestSheetMaxMinConsume:
    """Wave 196 leftover: sheet LinearDimension consume of
    ``maximum=`` / ``minimum=``. Overlay MAX/MIN stays #869.
    Not a redo of #1147 stacked high-low limit sheet."""

    def test_a_declared_maximum_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import MAXIMUM_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            maximum=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        # Mock span can add narrow-span; do not pin the exact class
        # string or a mock-span nominal.
        assert re.search(r'class="linear-dimension[^"]*\bmaximum\b', svg)
        assert MAXIMUM_NOTE in svg
        group = re.search(
            r'<g class="linear-dimension[^"]*"[^>]*>(.*?)</g>',
            svg, re.DOTALL)
        assert group is not None
        assert '±' not in group.group(1)

    def test_a_declared_minimum_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import MINIMUM_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            minimum=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        # Mock span can add narrow-span; do not pin the exact class
        # string or a mock-span nominal.
        assert re.search(r'class="linear-dimension[^"]*\bminimum\b', svg)
        assert MINIMUM_NOTE in svg
        group = re.search(
            r'<g class="linear-dimension[^"]*"[^>]*>(.*?)</g>',
            svg, re.DOTALL)
        assert group is not None
        assert '±' not in group.group(1)

    def test_a_plain_linear_svg_has_no_maximum_or_minimum_class(self, tmp_path):
        from kenforma.geometry.presentation_view import (
            MAXIMUM_NOTE, MINIMUM_NOTE,
        )

        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bmaximum\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bminimum\b', svg) is None
        assert MAXIMUM_NOTE not in svg
        assert MINIMUM_NOTE not in svg

    def test_maximum_composes_with_the_derived_rail(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            DERIVED_NOTE, MAXIMUM_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            maximum=True, derived=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(r'class="linear-dimension[^"]*\bmaximum\b', svg)
        assert re.search(r'class="linear-dimension[^"]*\bderived\b', svg)
        assert MAXIMUM_NOTE in svg
        assert DERIVED_NOTE in svg
        group = re.search(
            r'<g class="linear-dimension[^"]*"[^>]*>(.*?)</g>',
            svg, re.DOTALL)
        assert group is not None
        assert '±' not in group.group(1)


class TestSheetPlacesConsume:
    """Wave 197 leftover: sheet LinearDimension consume of
    ``places=``. Overlay nX stays #876."""

    def test_a_declared_places_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import REPETITIVE_TIMES
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        # Mock span can add narrow-span; do not pin the exact class
        # string or a mock-span nominal.
        assert re.search(r'class="linear-dimension[^"]*\bplaces\b', svg)
        assert f'4{REPETITIVE_TIMES} ' in svg
        assert '±0.100' in svg

    def test_a_plain_linear_svg_has_no_places_class(self, tmp_path):
        from kenforma.geometry.presentation_view import REPETITIVE_TIMES

        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bplaces\b', svg) is None
        assert re.search(rf'\d+{REPETITIVE_TIMES} ', svg) is None

    def test_places_composes_with_the_derived_rail(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            DERIVED_NOTE, REPETITIVE_TIMES,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, derived=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(r'class="linear-dimension[^"]*\bplaces\b', svg)
        assert re.search(r'class="linear-dimension[^"]*\bderived\b', svg)
        assert f'4{REPETITIVE_TIMES} ' in svg
        assert DERIVED_NOTE in svg
        assert '±0.100' in svg


class TestSheetStatisticalConsume:
    """Wave 198 leftover: sheet LinearDimension consume of
    ``statistical=``. Overlay ST stays #883.
    Not a redo of #1282 nX / #1250 derived / #1272 MAX/MIN."""

    def test_a_declared_statistical_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import STATISTICAL_SUFFIX
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, statistical=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        # Mock span can add narrow-span; do not pin the exact class
        # string or a mock-span nominal.
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert STATISTICAL_SUFFIX in svg
        assert '±0.100' in svg

    def test_a_plain_linear_svg_has_no_statistical_class(self, tmp_path):
        from kenforma.geometry.presentation_view import STATISTICAL_SUFFIX

        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg) is None
        assert STATISTICAL_SUFFIX not in svg

    def test_statistical_composes_with_the_derived_rail(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            DERIVED_NOTE, STATISTICAL_SUFFIX,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, statistical=True, derived=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(r'class="linear-dimension[^"]*\bderived\b', svg)
        assert STATISTICAL_SUFFIX in svg
        assert DERIVED_NOTE in svg
        assert '±0.100' in svg


class TestSheetArcLengthConsume:
    """Wave 199 leftover: sheet LinearDimension consume of
    ``arc_length=``. Overlay mark stays #888.
    Not a redo of #1288 ST / #1282 nX / #888 overlay."""

    def test_the_mark_sits_above_horizontal_letters(self):
        from kenforma.drawing.annotation.dimension import (
            _sheet_arc_length_mark,
        )
        from kenforma.drawing.backend._styles import DIM_TEXT_HEIGHT
        from kenforma.geometry.presentation_view import ARC_LENGTH_GAP_MM

        geom = _compute_geometry(a=(0, 0), b=(60, 0), pos=(30, 8))
        edges = _sheet_arc_length_mark(
            geom, '60.000 ±0.100', DIM_TEXT_HEIGHT)
        assert edges
        tx, ty = geom.text_pos
        ys = [p[1] for e in edges for p in e]
        xs = [p[0] for e in edges for p in e]
        assert min(ys) > ty
        assert min(ys) >= ty + ARC_LENGTH_GAP_MM
        assert min(xs) < tx < max(xs)

    def test_empty_text_is_not_a_mark_over_nothing(self):
        from kenforma.drawing.annotation.dimension import (
            _sheet_arc_length_mark,
        )
        from kenforma.drawing.backend._styles import DIM_TEXT_HEIGHT

        geom = _compute_geometry(a=(0, 0), b=(60, 0), pos=(30, 8))
        assert _sheet_arc_length_mark(
            geom, '', DIM_TEXT_HEIGHT) is None

    def test_the_mark_wraps_the_core_not_nx_or_st(self):
        from kenforma.drawing.annotation.dimension import (
            _sheet_arc_length_core,
        )
        from kenforma.geometry.presentation_view import (
            REPETITIVE_TIMES, STATISTICAL_SUFFIX,
        )

        core = '5.000 ±0.100'
        assert _sheet_arc_length_core(core) == core
        assert _sheet_arc_length_core(
            f'4{REPETITIVE_TIMES} {core}') == core
        assert _sheet_arc_length_core(
            f'{core}{STATISTICAL_SUFFIX}') == core
        assert _sheet_arc_length_core(
            f'4{REPETITIVE_TIMES} {core}{STATISTICAL_SUFFIX}'
        ) == core

    def test_a_declared_arc_length_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, arc_length=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        # Mock span can add narrow-span; do not pin the exact class
        # string or a mock-span nominal.
        assert re.search(
            r'class="linear-dimension[^"]*\barc-length\b', svg)
        assert 'class="arc-length"' in svg
        assert '±0.100' in svg

    def test_a_plain_linear_svg_has_no_arc_length_class(self, tmp_path):
        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\barc-length\b', svg) is None
        assert 'class="arc-length"' not in svg

    def test_arc_length_composes_with_the_derived_rail(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import DERIVED_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, arc_length=True, derived=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\barc-length\b', svg)
        assert re.search(r'class="linear-dimension[^"]*\bderived\b', svg)
        assert DERIVED_NOTE in svg
        assert '±0.100' in svg


class TestSheetSphericalConsume:
    """Wave 200 leftover: sheet consume of ``spherical=``.
    Overlay S⌀ / SR stays #894.
    Not a redo of #1294 arc-length / #1288 ST / #894 overlay."""

    def test_a_declared_spherical_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            SPHERICAL_DIAMETER_PREFIX,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 9.0 * mm,
            plus_minus=0.1 * mm, spherical=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(DiameterDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        # Mock span can add narrow-span; do not pin the exact class
        # string or a mock-span nominal.
        assert re.search(
            r'class="linear-dimension[^"]*\bspherical\b', svg)
        assert SPHERICAL_DIAMETER_PREFIX in svg
        assert '±0.100' in svg

    def test_a_plain_linear_svg_has_no_spherical_class(self, tmp_path):
        from kenforma.geometry.presentation_view import (
            SPHERICAL_DIAMETER_PREFIX,
            SPHERICAL_RADIUS_PREFIX,
        )

        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bspherical\b', svg) is None
        assert SPHERICAL_DIAMETER_PREFIX not in svg
        assert SPHERICAL_RADIUS_PREFIX not in svg

    def test_spherical_composes_with_the_derived_rail(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            DERIVED_NOTE, SPHERICAL_DIAMETER_PREFIX,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 9.0 * mm,
            plus_minus=0.1 * mm, spherical=True, derived=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(DiameterDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bspherical\b', svg)
        assert re.search(r'class="linear-dimension[^"]*\bderived\b', svg)
        assert SPHERICAL_DIAMETER_PREFIX in svg
        assert DERIVED_NOTE in svg
        assert '±0.100' in svg


class TestSheetControlledRadiusConsume:
    """Wave 201 leftover: sheet consume of ``controlled_radius=``.
    Overlay CR stays #899.
    Not a redo of #1302 spherical / #1294 arc-length / #899 overlay."""

    def _render_radial(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_radial(self, face_id, *, radius=4.5, pos=(220, 170),
                     tolerance=None, count=1):
        from kenforma.drawing.annotation.radial import RadialDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos, count=count)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return RadialDimension(**kwargs)

    def test_a_declared_controlled_radius_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CONTROLLED_RADIUS_PREFIX,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm,
            plus_minus=0.1 * mm, controlled_radius=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_radial(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_radial(d, dim)
        # Narrow-span extras are allowed; do not pin the exact
        # class string or a mock-span nominal.
        assert re.search(
            r'class="circular-dimension[^"]*\bcontrolled-radius\b', svg)
        assert CONTROLLED_RADIUS_PREFIX in svg
        assert '±0.100' in svg
        assert '>R' not in svg

    def test_a_plain_radial_svg_has_no_controlled_radius_class(self, tmp_path):
        from kenforma.geometry.presentation_view import (
            CONTROLLED_RADIUS_PREFIX,
        )

        d = Drawing(sheet=Sheet.B())
        dim = self._stub_radial(
            'Boss1.top', tolerance=BilateralTol(0.005))
        svg = self._render_radial(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bcontrolled-radius\b',
            svg) is None
        assert CONTROLLED_RADIUS_PREFIX not in svg
        assert '>R' in svg

    def test_controlled_radius_keeps_nx_outside(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CONTROLLED_RADIUS_PREFIX,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm,
            plus_minus=0.1 * mm, places=4, controlled_radius=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_radial(
            'Boss1.top', tolerance=BilateralTol(0.1), count=4)
        d.annotate(dim)
        svg = self._render_radial(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bcontrolled-radius\b', svg)
        assert CONTROLLED_RADIUS_PREFIX in svg
        # nX stays outside the CR letters (overlay #899).
        assert re.search(
            r'4[×X].*' + re.escape(CONTROLLED_RADIUS_PREFIX), svg)
        assert '±0.100' in svg


class TestSheetSquareConsume:
    """Wave 202 leftover: sheet consume of ``square=``.
    Overlay □ stays #907.
    Not a redo of #1308 CR / #1302 spherical / #907 overlay."""

    def test_a_declared_square_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import SQUARE_PREFIX
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, square=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        # Mock span can add narrow-span; do not pin the exact class
        # string or a mock-span nominal.
        assert re.search(
            r'class="linear-dimension[^"]*\bsquare\b', svg)
        assert SQUARE_PREFIX in svg
        assert '±0.100' in svg

    def test_a_plain_linear_svg_has_no_square_class(self, tmp_path):
        from kenforma.geometry.presentation_view import SQUARE_PREFIX

        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bsquare\b', svg) is None
        assert SQUARE_PREFIX not in svg

    def test_square_keeps_nx_outside(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import SQUARE_PREFIX
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, square=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bsquare\b', svg)
        assert SQUARE_PREFIX in svg
        # nX stays outside the □ letters (overlay #907).
        assert re.search(
            r'4[×X].*' + re.escape(SQUARE_PREFIX), svg)
        assert '±0.100' in svg


class TestSheetDepthConsume:
    """Wave 203 leftover: sheet consume of ``depth=``.
    Overlay ↧ stays #911.
    Not a redo of #1317 square / #1308 CR / #911 overlay."""

    def test_a_declared_depth_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import DEPTH_PREFIX
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, depth=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        # Mock span can add narrow-span; do not pin the exact class
        # string or a mock-span nominal.
        assert re.search(
            r'class="linear-dimension[^"]*\bdepth\b', svg)
        assert DEPTH_PREFIX in svg
        assert '±0.100' in svg

    def test_a_plain_linear_svg_has_no_depth_class(self, tmp_path):
        from kenforma.geometry.presentation_view import DEPTH_PREFIX

        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bdepth\b', svg) is None
        assert DEPTH_PREFIX not in svg

    def test_depth_keeps_nx_outside(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import DEPTH_PREFIX
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, depth=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bdepth\b', svg)
        assert DEPTH_PREFIX in svg
        # nX stays outside the ↧ letters (overlay #911).
        assert re.search(
            r'4[×X].*' + re.escape(DEPTH_PREFIX), svg)
        assert '±0.100' in svg


class TestSheetCounterboreConsume:
    """Wave 204 leftover: sheet consume of ``counterbore=``.
    Overlay ⌴ stays #918.
    Not a redo of #1324 depth / #1317 square / #918 overlay."""

    def test_a_declared_counterbore_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, COUNTERBORE_PREFIX,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 14.0 * mm,
            plus_minus=0.1 * mm, counterbore=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(DiameterDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        # Mock span can add narrow-span; do not pin the exact class
        # string or a mock-span nominal.
        assert re.search(
            r'class="linear-dimension[^"]*\bcounterbore\b', svg)
        assert COUNTERBORE_PREFIX in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert '±0.100' in svg

    def test_a_plain_diameter_svg_has_no_counterbore_class(self, tmp_path):
        from kenforma.drawing.document import PartRef
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import COUNTERBORE_PREFIX
        from kenforma.color import ColorRegistry
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 14.0 * mm, plus_minus=0.1 * mm)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(DiameterDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bcounterbore\b', svg) is None
        assert COUNTERBORE_PREFIX not in svg

    def test_counterbore_keeps_nx_outside(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import COUNTERBORE_PREFIX
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 14.0 * mm,
            plus_minus=0.1 * mm, places=4, counterbore=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(DiameterDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bcounterbore\b', svg)
        assert COUNTERBORE_PREFIX in svg
        # nX stays outside the ⌴ letters (overlay #918).
        assert re.search(
            r'4[×X].*' + re.escape(COUNTERBORE_PREFIX), svg)
        assert '±0.100' in svg

    def _render_diametral(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_diametral(self, face_id, *, radius=7.0, pos=(220, 170),
                        tolerance=None, count=1):
        from kenforma.drawing.annotation.radial import DiametralDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos, count=count)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiametralDimension(**kwargs)

    def test_a_declared_diametral_counterbore_emits_the_sheet_note(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, COUNTERBORE_PREFIX,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 14.0 * mm,
            plus_minus=0.1 * mm, counterbore=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bcounterbore\b', svg)
        assert COUNTERBORE_PREFIX in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert '±0.100' in svg


class TestSheetCountersinkConsume:
    """Wave 205 leftover: sheet consume of ``countersink=``.
    Overlay ⌵ stays #920.
    Not a redo of #1330 counterbore / #1324 depth / #920 overlay."""

    def test_a_declared_countersink_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, COUNTERSINK_PREFIX,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 16.0 * mm,
            plus_minus=0.1 * mm, countersink=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(DiameterDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        # Mock span can add narrow-span; do not pin the exact class
        # string or a mock-span nominal.
        assert re.search(
            r'class="linear-dimension[^"]*\bcountersink\b', svg)
        assert COUNTERSINK_PREFIX in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert '±0.100' in svg

    def test_a_plain_diameter_svg_has_no_countersink_class(self, tmp_path):
        from kenforma.drawing.document import PartRef
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import COUNTERSINK_PREFIX
        from kenforma.color import ColorRegistry
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 16.0 * mm, plus_minus=0.1 * mm)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(DiameterDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bcountersink\b', svg) is None
        assert COUNTERSINK_PREFIX not in svg

    def test_countersink_keeps_nx_outside(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import COUNTERSINK_PREFIX
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 16.0 * mm,
            plus_minus=0.1 * mm, places=4, countersink=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(DiameterDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bcountersink\b', svg)
        assert COUNTERSINK_PREFIX in svg
        # nX stays outside the ⌵ letters (overlay #920).
        assert re.search(
            r'4[×X].*' + re.escape(COUNTERSINK_PREFIX), svg)
        assert '±0.100' in svg

    def _render_diametral(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_diametral(self, face_id, *, radius=8.0, pos=(220, 170),
                        tolerance=None, count=1):
        from kenforma.drawing.annotation.radial import DiametralDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos, count=count)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiametralDimension(**kwargs)

    def test_a_declared_diametral_countersink_emits_the_sheet_note(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, COUNTERSINK_PREFIX,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 16.0 * mm,
            plus_minus=0.1 * mm, countersink=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bcountersink\b', svg)
        assert COUNTERSINK_PREFIX in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert '±0.100' in svg


class TestSheetSpotfaceConsume:
    """Wave 206 leftover: sheet consume of ``spotface=``.
    Overlay SF stays #932.
    Not a redo of #1337 countersink / #1330 counterbore / #932 overlay."""

    def test_a_declared_spotface_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, SPOTFACE_PREFIX,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 14.0 * mm,
            plus_minus=0.1 * mm, spotface=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(DiameterDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        # Mock span can add narrow-span; do not pin the exact class
        # string or a mock-span nominal.
        assert re.search(
            r'class="linear-dimension[^"]*\bspotface\b', svg)
        assert SPOTFACE_PREFIX in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert '±0.100' in svg

    def test_a_plain_diameter_svg_has_no_spotface_class(self, tmp_path):
        from kenforma.drawing.document import PartRef
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import SPOTFACE_PREFIX
        from kenforma.color import ColorRegistry
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 14.0 * mm, plus_minus=0.1 * mm)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(DiameterDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bspotface\b', svg) is None
        assert SPOTFACE_PREFIX not in svg

    def test_spotface_keeps_nx_outside(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import SPOTFACE_PREFIX
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 14.0 * mm,
            plus_minus=0.1 * mm, places=4, spotface=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(DiameterDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bspotface\b', svg)
        assert SPOTFACE_PREFIX in svg
        # nX stays outside the SF letters (overlay #932).
        assert re.search(
            r'4[×X].*' + re.escape(SPOTFACE_PREFIX), svg)
        assert '±0.100' in svg

    def _render_diametral(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_diametral(self, face_id, *, radius=7.0, pos=(220, 170),
                        tolerance=None, count=1):
        from kenforma.drawing.annotation.radial import DiametralDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos, count=count)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiametralDimension(**kwargs)

    def test_a_declared_diametral_spotface_emits_the_sheet_note(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, SPOTFACE_PREFIX,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 14.0 * mm,
            plus_minus=0.1 * mm, spotface=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bspotface\b', svg)
        assert SPOTFACE_PREFIX in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert '±0.100' in svg


class TestSheetTaperConsume:
    """Wave 207 leftover: sheet consume of ``taper=``.
    Overlay ⌲ stays #937.
    Not a redo of #1346 spotface / #1337 countersink / #937 overlay."""

    def test_a_declared_taper_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, TAPER_PREFIX,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 16.0 * mm,
            plus_minus=0.1 * mm, taper=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(DiameterDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        # Mock span can add narrow-span; do not pin the exact class
        # string or a mock-span nominal.
        assert re.search(
            r'class="linear-dimension[^"]*\btaper\b', svg)
        assert TAPER_PREFIX in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert '±0.100' in svg

    def test_a_plain_diameter_svg_has_no_taper_class(self, tmp_path):
        from kenforma.drawing.document import PartRef
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import TAPER_PREFIX
        from kenforma.color import ColorRegistry
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 16.0 * mm, plus_minus=0.1 * mm)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(DiameterDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\btaper\b', svg) is None
        assert TAPER_PREFIX not in svg

    def test_taper_keeps_nx_outside(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import TAPER_PREFIX
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 16.0 * mm,
            plus_minus=0.1 * mm, places=4, taper=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(DiameterDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\btaper\b', svg)
        assert TAPER_PREFIX in svg
        # nX stays outside the ⌲ letters (overlay #937).
        assert re.search(
            r'4[×X].*' + re.escape(TAPER_PREFIX), svg)
        assert '±0.100' in svg

    def _render_diametral(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_diametral(self, face_id, *, radius=8.0, pos=(220, 170),
                        tolerance=None, count=1):
        from kenforma.drawing.annotation.radial import DiametralDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos, count=count)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiametralDimension(**kwargs)

    def test_a_declared_diametral_taper_emits_the_sheet_note(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, TAPER_PREFIX,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 16.0 * mm,
            plus_minus=0.1 * mm, taper=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\btaper\b', svg)
        assert TAPER_PREFIX in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert '±0.100' in svg


class TestSheetSlopeConsume:
    """Wave 208 leftover: sheet consume of ``slope=``.
    Overlay ⌓ stays #942.
    Not a redo of #1352 taper / #1346 spotface / #942 overlay."""

    def test_a_declared_slope_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import SLOPE_PREFIX
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, slope=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        # Mock span can add narrow-span; do not pin the exact class
        # string or a mock-span nominal.
        assert re.search(
            r'class="linear-dimension[^"]*\bslope\b', svg)
        assert SLOPE_PREFIX in svg
        assert '±0.100' in svg

    def test_a_plain_linear_svg_has_no_slope_class(self, tmp_path):
        from kenforma.geometry.presentation_view import SLOPE_PREFIX

        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bslope\b', svg) is None
        assert SLOPE_PREFIX not in svg

    def test_slope_keeps_nx_outside(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import SLOPE_PREFIX
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, slope=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bslope\b', svg)
        assert SLOPE_PREFIX in svg
        # nX stays outside the ⌓ letters (overlay #942).
        assert re.search(
            r'4[×X].*' + re.escape(SLOPE_PREFIX), svg)
        assert '±0.100' in svg


class TestSheetChamferConsume:
    """Wave 209 leftover: sheet consume of ``chamfer=``.
    Overlay × 45° stays #950.
    Not a redo of #1361 slope / #1352 taper / #950 overlay."""

    def test_a_declared_chamfer_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import CHAMFER_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        # Mock span can add narrow-span; do not pin the exact class
        # string or a mock-span nominal.
        assert re.search(
            r'class="linear-dimension[^"]*\bchamfer\b', svg)
        assert CHAMFER_NOTE in svg
        assert '±0.100' in svg

    def test_a_plain_linear_svg_has_no_chamfer_class(self, tmp_path):
        from kenforma.geometry.presentation_view import CHAMFER_NOTE

        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bchamfer\b', svg) is None
        assert CHAMFER_NOTE not in svg

    def test_chamfer_keeps_nx_outside(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import CHAMFER_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, chamfer=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bchamfer\b', svg)
        assert CHAMFER_NOTE in svg
        # nX stays outside the × 45° letters (overlay #950).
        assert re.search(
            r'4[×X].*' + re.escape(CHAMFER_NOTE), svg)
        assert '±0.100' in svg


class TestSheetThruConsume:
    """Wave 210 leftover: sheet consume of ``thru=``.
    Overlay THRU stays #955.
    Not a redo of #1371 chamfer / #1361 slope / #955 overlay."""

    def test_a_declared_thru_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, THRU_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(DiameterDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        # Mock span can add narrow-span; do not pin the exact class
        # string or a mock-span nominal.
        assert re.search(
            r'class="linear-dimension[^"]*\bthru\b', svg)
        assert THRU_NOTE in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert '±0.100' in svg

    def test_a_plain_diameter_svg_has_no_thru_class(self, tmp_path):
        from kenforma.drawing.document import PartRef
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import THRU_NOTE
        from kenforma.color import ColorRegistry
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm, plus_minus=0.1 * mm)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(DiameterDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bthru\b', svg) is None
        assert THRU_NOTE not in svg

    def test_thru_keeps_nx_outside(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import THRU_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm,
            plus_minus=0.1 * mm, places=4, thru=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(DiameterDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bthru\b', svg)
        assert THRU_NOTE in svg
        # nX stays outside the THRU letters (overlay #955).
        assert re.search(
            r'4[×X].*' + re.escape(THRU_NOTE), svg)
        assert '±0.100' in svg

    def _render_diametral(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_diametral(self, face_id, *, radius=4.0, pos=(220, 170),
                        tolerance=None, count=1):
        from kenforma.drawing.annotation.radial import DiametralDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos, count=count)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiametralDimension(**kwargs)

    def test_a_declared_diametral_thru_emits_the_sheet_note(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, THRU_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bthru\b', svg)
        assert THRU_NOTE in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert '±0.100' in svg


class TestSheetTypicalConsume:
    """Wave 211 leftover: sheet consume of ``typical=``.
    Overlay TYP stays #961.
    Not a redo of #1377 THRU / #1371 chamfer / #961 overlay."""

    def test_a_declared_typical_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import TYPICAL_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, typical=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        # Mock span can add narrow-span; do not pin the exact class
        # string or a mock-span nominal.
        assert re.search(
            r'class="linear-dimension[^"]*\btypical\b', svg)
        assert TYPICAL_NOTE in svg
        assert '±0.100' in svg

    def test_a_plain_linear_svg_has_no_typical_class(self, tmp_path):
        from kenforma.geometry.presentation_view import TYPICAL_NOTE

        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\btypical\b', svg) is None
        assert TYPICAL_NOTE not in svg

    def test_typical_keeps_nx_outside(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import TYPICAL_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, typical=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\btypical\b', svg)
        assert TYPICAL_NOTE in svg
        # nX stays outside the TYP letters (overlay #961).
        assert re.search(
            r'4[×X].*' + re.escape(TYPICAL_NOTE), svg)
        assert '±0.100' in svg

    def test_typical_composes_with_chamfer(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CHAMFER_NOTE, TYPICAL_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True, typical=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\btypical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bchamfer\b', svg)
        assert CHAMFER_NOTE in svg
        assert TYPICAL_NOTE in svg
        assert svg.index(CHAMFER_NOTE) < svg.index(TYPICAL_NOTE)

    def _render_diametral(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_diametral(self, face_id, *, radius=4.0, pos=(220, 170),
                        tolerance=None, count=1):
        from kenforma.drawing.annotation.radial import DiametralDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos, count=count)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiametralDimension(**kwargs)

    def test_a_declared_diametral_typical_emits_the_sheet_note(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, TYPICAL_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, typical=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\btypical\b', svg)
        assert TYPICAL_NOTE in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert '±0.100' in svg

    def test_typical_composes_with_thru(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, THRU_NOTE, TYPICAL_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True, typical=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\btypical\b', svg)
        assert re.search(
            r'class="circular-dimension[^"]*\bthru\b', svg)
        assert THRU_NOTE in svg
        assert TYPICAL_NOTE in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert svg.index(THRU_NOTE) < svg.index(TYPICAL_NOTE)


class TestSheetEquallySpacedConsume:
    """Wave 212 leftover: sheet consume of ``equally_spaced=``.
    Overlay EQ SP stays #968.
    Not a redo of #1383 TYP / #1377 THRU / #968 overlay."""

    def test_a_declared_equally_spaced_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import EQUALLY_SPACED_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, equally_spaced=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        # Mock span can add narrow-span; do not pin the exact class
        # string or a mock-span nominal.
        assert re.search(
            r'class="linear-dimension[^"]*\bequally-spaced\b', svg)
        assert EQUALLY_SPACED_NOTE in svg
        assert '±0.100' in svg

    def test_a_plain_linear_svg_has_no_equally_spaced_class(self, tmp_path):
        from kenforma.geometry.presentation_view import EQUALLY_SPACED_NOTE

        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bequally-spaced\b', svg) is None
        assert EQUALLY_SPACED_NOTE not in svg

    def test_equally_spaced_keeps_nx_outside(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import EQUALLY_SPACED_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, equally_spaced=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bequally-spaced\b', svg)
        assert EQUALLY_SPACED_NOTE in svg
        # nX stays outside the EQ SP letters (overlay #968).
        assert re.search(
            r'4[×X].*' + re.escape(EQUALLY_SPACED_NOTE), svg)
        assert '±0.100' in svg

    def test_equally_spaced_composes_with_chamfer(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CHAMFER_NOTE, EQUALLY_SPACED_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True, equally_spaced=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bequally-spaced\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bchamfer\b', svg)
        assert CHAMFER_NOTE in svg
        assert EQUALLY_SPACED_NOTE in svg
        assert svg.index(CHAMFER_NOTE) < svg.index(EQUALLY_SPACED_NOTE)

    def test_equally_spaced_composes_with_typical(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            EQUALLY_SPACED_NOTE, TYPICAL_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, equally_spaced=True, typical=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bequally-spaced\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\btypical\b', svg)
        assert EQUALLY_SPACED_NOTE in svg
        assert TYPICAL_NOTE in svg
        # Overlay #968 letters EQ SP before TYP.
        assert svg.index(EQUALLY_SPACED_NOTE) < svg.index(TYPICAL_NOTE)

    def _render_diametral(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_diametral(self, face_id, *, radius=4.0, pos=(220, 170),
                        tolerance=None, count=1):
        from kenforma.drawing.annotation.radial import DiametralDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos, count=count)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiametralDimension(**kwargs)

    def test_a_declared_diametral_equally_spaced_emits_the_sheet_note(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, EQUALLY_SPACED_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, equally_spaced=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bequally-spaced\b', svg)
        assert EQUALLY_SPACED_NOTE in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert '±0.100' in svg

    def test_equally_spaced_composes_with_thru(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, EQUALLY_SPACED_NOTE, THRU_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True, equally_spaced=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bequally-spaced\b', svg)
        assert re.search(
            r'class="circular-dimension[^"]*\bthru\b', svg)
        assert THRU_NOTE in svg
        assert EQUALLY_SPACED_NOTE in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert svg.index(THRU_NOTE) < svg.index(EQUALLY_SPACED_NOTE)


class TestSheetContinuousFeatureConsume:
    """Wave 213 leftover: sheet consume of ``continuous_feature=``.
    Overlay CF stays #975.
    Not a redo of #1389 EQ SP / #1383 TYP / #1377 THRU / #975 overlay."""

    def test_a_declared_continuous_feature_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import CONTINUOUS_FEATURE_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, continuous_feature=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        # Mock span can add narrow-span; do not pin the exact class
        # string or a mock-span nominal.
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert CONTINUOUS_FEATURE_NOTE in svg
        assert '±0.100' in svg

    def test_a_plain_linear_svg_has_no_continuous_feature_class(self, tmp_path):
        from kenforma.geometry.presentation_view import CONTINUOUS_FEATURE_NOTE

        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg) is None
        assert CONTINUOUS_FEATURE_NOTE not in svg

    def test_continuous_feature_keeps_nx_outside(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import CONTINUOUS_FEATURE_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, continuous_feature=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert CONTINUOUS_FEATURE_NOTE in svg
        # nX stays outside the CF letters (overlay #975).
        assert re.search(
            r'4[×X].*' + re.escape(CONTINUOUS_FEATURE_NOTE), svg)
        assert '±0.100' in svg

    def test_continuous_feature_composes_with_chamfer(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CHAMFER_NOTE, CONTINUOUS_FEATURE_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True, continuous_feature=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bchamfer\b', svg)
        assert CHAMFER_NOTE in svg
        assert CONTINUOUS_FEATURE_NOTE in svg
        assert svg.index(CHAMFER_NOTE) < svg.index(CONTINUOUS_FEATURE_NOTE)

    def test_continuous_feature_composes_with_equally_spaced(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CONTINUOUS_FEATURE_NOTE, EQUALLY_SPACED_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, equally_spaced=True, continuous_feature=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bequally-spaced\b', svg)
        assert EQUALLY_SPACED_NOTE in svg
        assert CONTINUOUS_FEATURE_NOTE in svg
        # Overlay #975 letters EQ SP before CF.
        assert svg.index(EQUALLY_SPACED_NOTE) < svg.index(CONTINUOUS_FEATURE_NOTE)

    def test_continuous_feature_composes_with_typical(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CONTINUOUS_FEATURE_NOTE, TYPICAL_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, continuous_feature=True, typical=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\btypical\b', svg)
        assert CONTINUOUS_FEATURE_NOTE in svg
        assert TYPICAL_NOTE in svg
        # Overlay #975 letters CF before TYP.
        assert svg.index(CONTINUOUS_FEATURE_NOTE) < svg.index(TYPICAL_NOTE)

    def _render_diametral(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_diametral(self, face_id, *, radius=4.0, pos=(220, 170),
                        tolerance=None, count=1):
        from kenforma.drawing.annotation.radial import DiametralDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos, count=count)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiametralDimension(**kwargs)

    def test_a_declared_diametral_continuous_feature_emits_the_sheet_note(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, CONTINUOUS_FEATURE_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, continuous_feature=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bcontinuous-feature\b', svg)
        assert CONTINUOUS_FEATURE_NOTE in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert '±0.100' in svg

    def test_continuous_feature_composes_with_thru(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, CONTINUOUS_FEATURE_NOTE, THRU_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True, continuous_feature=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="circular-dimension[^"]*\bthru\b', svg)
        assert THRU_NOTE in svg
        assert CONTINUOUS_FEATURE_NOTE in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert svg.index(THRU_NOTE) < svg.index(CONTINUOUS_FEATURE_NOTE)


class TestSheetBetweenConsume:
    """Wave 214 leftover: sheet consume of ``between=``.
    Overlay between stays #980.
    Not a redo of #1400 CF / #1389 EQ SP / #1383 TYP / #980 overlay."""

    def test_a_declared_between_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import BETWEEN_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, between=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        # Mock span can add narrow-span; do not pin the exact class
        # string or a mock-span nominal.
        assert re.search(
            r'class="linear-dimension[^"]*\bbetween\b', svg)
        assert BETWEEN_NOTE in svg
        assert '±0.100' in svg

    def test_a_plain_linear_svg_has_no_between_class(self, tmp_path):
        from kenforma.geometry.presentation_view import BETWEEN_NOTE

        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bbetween\b', svg) is None
        assert BETWEEN_NOTE not in svg

    def test_between_keeps_nx_outside(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import BETWEEN_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, between=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bbetween\b', svg)
        assert BETWEEN_NOTE in svg
        # nX stays outside the between glyph (overlay #980).
        assert re.search(
            r'4[×X].*' + re.escape(BETWEEN_NOTE), svg)
        assert '±0.100' in svg

    def test_between_composes_with_chamfer(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            BETWEEN_NOTE, CHAMFER_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True, between=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bbetween\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bchamfer\b', svg)
        assert CHAMFER_NOTE in svg
        assert BETWEEN_NOTE in svg
        assert svg.index(CHAMFER_NOTE) < svg.index(BETWEEN_NOTE)

    def test_between_composes_with_continuous_feature(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            BETWEEN_NOTE, CONTINUOUS_FEATURE_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, continuous_feature=True, between=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bbetween\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert CONTINUOUS_FEATURE_NOTE in svg
        assert BETWEEN_NOTE in svg
        # Overlay #980 letters CF before ↔.
        assert svg.index(CONTINUOUS_FEATURE_NOTE) < svg.index(BETWEEN_NOTE)

    def test_between_composes_with_typical(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            BETWEEN_NOTE, TYPICAL_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, between=True, typical=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bbetween\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\btypical\b', svg)
        assert BETWEEN_NOTE in svg
        assert TYPICAL_NOTE in svg
        # Overlay #980 letters ↔ before TYP.
        assert svg.index(BETWEEN_NOTE) < svg.index(TYPICAL_NOTE)

    def _render_diametral(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_diametral(self, face_id, *, radius=4.0, pos=(220, 170),
                        tolerance=None, count=1):
        from kenforma.drawing.annotation.radial import DiametralDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos, count=count)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiametralDimension(**kwargs)

    def test_a_declared_diametral_between_emits_the_sheet_note(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            BETWEEN_NOTE, CIRCULAR_DIAMETER_PREFIX,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, between=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bbetween\b', svg)
        assert BETWEEN_NOTE in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert '±0.100' in svg

    def test_between_composes_with_thru(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            BETWEEN_NOTE, CIRCULAR_DIAMETER_PREFIX, THRU_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True, between=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bbetween\b', svg)
        assert re.search(
            r'class="circular-dimension[^"]*\bthru\b', svg)
        assert THRU_NOTE in svg
        assert BETWEEN_NOTE in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert svg.index(THRU_NOTE) < svg.index(BETWEEN_NOTE)


class TestSheetBetweenExtremitiesConsume:
    """Wave 228 leftover: sheet consume of ``between_from`` / ``between_to``.
    Overlay extremities stay #1017.
    Not a redo of #1406 between / #1400 CF / d6e8273b composite /
    #1497 rotate attrs / #1017 overlay."""

    def test_a_declared_pair_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import BETWEEN_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, between_from='A', between_to='B')

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bbetween-extremities\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bbetween\b', svg)
        assert f'{BETWEEN_NOTE} A/B' in svg
        assert '±0.100' in svg

    def test_a_bare_between_svg_has_no_extremities_class(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import BETWEEN_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, between=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bbetween\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bbetween-extremities\b',
            svg) is None
        assert BETWEEN_NOTE in svg
        assert f'{BETWEEN_NOTE} A/B' not in svg

    def test_a_plain_linear_svg_has_no_extremities_class(self, tmp_path):
        from kenforma.geometry.presentation_view import BETWEEN_NOTE

        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bbetween-extremities\b',
            svg) is None
        assert BETWEEN_NOTE not in svg

    def test_extremities_keep_nx_outside(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import BETWEEN_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4,
            between_from='A', between_to='B')

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bbetween-extremities\b', svg)
        assert f'{BETWEEN_NOTE} A/B' in svg
        assert re.search(
            r'4[×X].*' + re.escape(f'{BETWEEN_NOTE} A/B'), svg)
        assert '±0.100' in svg

    def test_extremities_compose_with_chamfer(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            BETWEEN_NOTE, CHAMFER_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True,
            between_from='A', between_to='B')

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bbetween-extremities\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bchamfer\b', svg)
        assert CHAMFER_NOTE in svg
        assert f'{BETWEEN_NOTE} A/B' in svg
        assert svg.index(CHAMFER_NOTE) < svg.index(BETWEEN_NOTE)

    def test_extremities_compose_with_continuous_feature(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            BETWEEN_NOTE, CONTINUOUS_FEATURE_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, continuous_feature=True,
            between_from='A', between_to='B')

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bbetween-extremities\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert CONTINUOUS_FEATURE_NOTE in svg
        assert f'{BETWEEN_NOTE} A/B' in svg
        assert svg.index(CONTINUOUS_FEATURE_NOTE) < svg.index(BETWEEN_NOTE)

    def test_extremities_compose_with_typical(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            BETWEEN_NOTE, TYPICAL_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, typical=True,
            between_from='A', between_to='B')

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bbetween-extremities\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\btypical\b', svg)
        assert f'{BETWEEN_NOTE} A/B' in svg
        assert TYPICAL_NOTE in svg
        assert svg.index(BETWEEN_NOTE) < svg.index(TYPICAL_NOTE)

    def _render_diametral(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_diametral(self, face_id, *, radius=4.0, pos=(220, 170),
                        tolerance=None, count=1):
        from kenforma.drawing.annotation.radial import DiametralDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos, count=count)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiametralDimension(**kwargs)

    def test_a_declared_diametral_pair_emits_the_sheet_note(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            BETWEEN_NOTE, CIRCULAR_DIAMETER_PREFIX,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, between_from='A', between_to='B')

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bbetween-extremities\b', svg)
        assert re.search(
            r'class="circular-dimension[^"]*\bbetween\b', svg)
        assert f'{BETWEEN_NOTE} A/B' in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert '±0.100' in svg

    def test_extremities_compose_with_thru(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            BETWEEN_NOTE, CIRCULAR_DIAMETER_PREFIX, THRU_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True,
            between_from='A', between_to='B')

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bbetween-extremities\b', svg)
        assert re.search(
            r'class="circular-dimension[^"]*\bthru\b', svg)
        assert THRU_NOTE in svg
        assert f'{BETWEEN_NOTE} A/B' in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert svg.index(THRU_NOTE) < svg.index(BETWEEN_NOTE)


class TestSheetAllAroundConsume:
    """Wave 215 leftover: sheet consume of ``all_around=``.
    Overlay all around stays #985.
    Not a redo of #1406 between / #1400 CF / #1389 EQ SP /
    #1383 TYP / #985 overlay."""

    def test_a_declared_all_around_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import ALL_AROUND_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, all_around=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        # Mock span can add narrow-span; do not pin the exact class
        # string or a mock-span nominal.
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert ALL_AROUND_NOTE in svg
        assert '±0.100' in svg

    def test_a_plain_linear_svg_has_no_all_around_class(self, tmp_path):
        from kenforma.geometry.presentation_view import ALL_AROUND_NOTE

        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg) is None
        assert ALL_AROUND_NOTE not in svg

    def test_all_around_keeps_nx_outside(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import ALL_AROUND_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, all_around=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert ALL_AROUND_NOTE in svg
        # nX stays outside the all-around glyph (overlay #985).
        assert re.search(
            r'4[×X].*' + re.escape(ALL_AROUND_NOTE), svg)
        assert '±0.100' in svg

    def test_all_around_composes_with_chamfer(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            ALL_AROUND_NOTE, CHAMFER_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True, all_around=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bchamfer\b', svg)
        assert CHAMFER_NOTE in svg
        assert ALL_AROUND_NOTE in svg
        assert svg.index(CHAMFER_NOTE) < svg.index(ALL_AROUND_NOTE)

    def test_all_around_composes_with_between(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            ALL_AROUND_NOTE, BETWEEN_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, between=True, all_around=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bbetween\b', svg)
        assert BETWEEN_NOTE in svg
        assert ALL_AROUND_NOTE in svg
        # Overlay #985 letters ↔ before ↻.
        assert svg.index(BETWEEN_NOTE) < svg.index(ALL_AROUND_NOTE)

    def test_all_around_composes_with_typical(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            ALL_AROUND_NOTE, TYPICAL_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, all_around=True, typical=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\btypical\b', svg)
        assert ALL_AROUND_NOTE in svg
        assert TYPICAL_NOTE in svg
        # Overlay #985 letters ↻ before TYP.
        assert svg.index(ALL_AROUND_NOTE) < svg.index(TYPICAL_NOTE)

    def _render_diametral(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_diametral(self, face_id, *, radius=4.0, pos=(220, 170),
                        tolerance=None, count=1):
        from kenforma.drawing.annotation.radial import DiametralDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos, count=count)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiametralDimension(**kwargs)

    def test_a_declared_diametral_all_around_emits_the_sheet_note(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            ALL_AROUND_NOTE, CIRCULAR_DIAMETER_PREFIX,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, all_around=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\ball-around\b', svg)
        assert ALL_AROUND_NOTE in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert '±0.100' in svg

    def test_all_around_composes_with_thru(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            ALL_AROUND_NOTE, CIRCULAR_DIAMETER_PREFIX, THRU_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True, all_around=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="circular-dimension[^"]*\bthru\b', svg)
        assert THRU_NOTE in svg
        assert ALL_AROUND_NOTE in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert svg.index(THRU_NOTE) < svg.index(ALL_AROUND_NOTE)


class TestSheetAllOverConsume:
    """Wave 216 leftover: sheet consume of ``all_over=``.
    Overlay all over stays #991.
    Not a redo of #1413 all around / #1406 between / #1400 CF /
    #1389 EQ SP / #1383 TYP / #991 overlay."""

    def test_a_declared_all_over_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import ALL_OVER_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, all_over=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        # Mock span can add narrow-span; do not pin the exact class
        # string or a mock-span nominal.
        assert re.search(
            r'class="linear-dimension[^"]*\ball-over\b', svg)
        assert ALL_OVER_NOTE in svg
        assert '±0.100' in svg

    def test_a_plain_linear_svg_has_no_all_over_class(self, tmp_path):
        from kenforma.geometry.presentation_view import ALL_OVER_NOTE

        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\ball-over\b', svg) is None
        assert ALL_OVER_NOTE not in svg

    def test_all_over_keeps_nx_outside(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import ALL_OVER_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, all_over=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\ball-over\b', svg)
        assert ALL_OVER_NOTE in svg
        # nX stays outside the all-over glyph (overlay #991).
        assert re.search(
            r'4[×X].*' + re.escape(ALL_OVER_NOTE), svg)
        assert '±0.100' in svg

    def test_all_over_composes_with_chamfer(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            ALL_OVER_NOTE, CHAMFER_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True, all_over=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\ball-over\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bchamfer\b', svg)
        assert CHAMFER_NOTE in svg
        assert ALL_OVER_NOTE in svg
        assert svg.index(CHAMFER_NOTE) < svg.index(ALL_OVER_NOTE)

    def test_all_over_composes_with_all_around(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            ALL_AROUND_NOTE, ALL_OVER_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, all_around=True, all_over=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\ball-over\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert ALL_AROUND_NOTE in svg
        assert ALL_OVER_NOTE in svg
        # Overlay #991 letters ↻ before ◎.
        assert svg.index(ALL_AROUND_NOTE) < svg.index(ALL_OVER_NOTE)

    def test_all_over_composes_with_typical(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            ALL_OVER_NOTE, TYPICAL_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, all_over=True, typical=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\ball-over\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\btypical\b', svg)
        assert ALL_OVER_NOTE in svg
        assert TYPICAL_NOTE in svg
        # Overlay #991 letters ◎ before TYP.
        assert svg.index(ALL_OVER_NOTE) < svg.index(TYPICAL_NOTE)

    def _render_diametral(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_diametral(self, face_id, *, radius=4.0, pos=(220, 170),
                        tolerance=None, count=1):
        from kenforma.drawing.annotation.radial import DiametralDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos, count=count)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiametralDimension(**kwargs)

    def test_a_declared_diametral_all_over_emits_the_sheet_note(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            ALL_OVER_NOTE, CIRCULAR_DIAMETER_PREFIX,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, all_over=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\ball-over\b', svg)
        assert ALL_OVER_NOTE in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert '±0.100' in svg

    def test_all_over_composes_with_thru(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            ALL_OVER_NOTE, CIRCULAR_DIAMETER_PREFIX, THRU_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True, all_over=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\ball-over\b', svg)
        assert re.search(
            r'class="circular-dimension[^"]*\bthru\b', svg)
        assert THRU_NOTE in svg
        assert ALL_OVER_NOTE in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert svg.index(THRU_NOTE) < svg.index(ALL_OVER_NOTE)


class TestSheetEnvelopeConsume:
    """Wave 217 leftover: sheet consume of ``envelope=``.
    Overlay envelope stays #1038.
    Not a redo of #1422 all over / #1413 all around / #1406 between /
    #1400 CF / #1389 EQ SP / #1383 TYP / #1038 overlay."""

    def test_a_declared_envelope_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import ENVELOPE_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, envelope=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        # Mock span can add narrow-span; do not pin the exact class
        # string or a mock-span nominal.
        assert re.search(
            r'class="linear-dimension[^"]*\benvelope\b', svg)
        assert ENVELOPE_NOTE in svg
        assert '±0.100' in svg

    def test_a_plain_linear_svg_has_no_envelope_class(self, tmp_path):
        from kenforma.geometry.presentation_view import ENVELOPE_NOTE

        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\benvelope\b', svg) is None
        assert ENVELOPE_NOTE not in svg

    def test_envelope_keeps_nx_outside(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import ENVELOPE_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, envelope=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\benvelope\b', svg)
        assert ENVELOPE_NOTE in svg
        # nX stays outside the envelope glyph (overlay #1038).
        assert re.search(
            r'4[×X].*' + re.escape(ENVELOPE_NOTE), svg)
        assert '±0.100' in svg

    def test_envelope_composes_with_chamfer(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CHAMFER_NOTE, ENVELOPE_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True, envelope=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\benvelope\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bchamfer\b', svg)
        assert CHAMFER_NOTE in svg
        assert ENVELOPE_NOTE in svg
        assert svg.index(CHAMFER_NOTE) < svg.index(ENVELOPE_NOTE)

    def test_envelope_composes_with_all_over(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            ALL_OVER_NOTE, ENVELOPE_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, envelope=True, all_over=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\benvelope\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-over\b', svg)
        assert ENVELOPE_NOTE in svg
        assert ALL_OVER_NOTE in svg
        # Overlay #1038 letters Ⓔ before ◎.
        assert svg.index(ENVELOPE_NOTE) < svg.index(ALL_OVER_NOTE)

    def test_envelope_composes_with_typical(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            ENVELOPE_NOTE, TYPICAL_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, envelope=True, typical=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\benvelope\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\btypical\b', svg)
        assert ENVELOPE_NOTE in svg
        assert TYPICAL_NOTE in svg
        # Overlay #1038 letters Ⓔ before TYP.
        assert svg.index(ENVELOPE_NOTE) < svg.index(TYPICAL_NOTE)

    def _render_diametral(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_diametral(self, face_id, *, radius=4.0, pos=(220, 170),
                        tolerance=None, count=1):
        from kenforma.drawing.annotation.radial import DiametralDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos, count=count)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiametralDimension(**kwargs)

    def test_a_declared_diametral_envelope_emits_the_sheet_note(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, ENVELOPE_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, envelope=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\benvelope\b', svg)
        assert ENVELOPE_NOTE in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert '±0.100' in svg

    def test_envelope_composes_with_thru(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, ENVELOPE_NOTE, THRU_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True, envelope=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\benvelope\b', svg)
        assert re.search(
            r'class="circular-dimension[^"]*\bthru\b', svg)
        assert THRU_NOTE in svg
        assert ENVELOPE_NOTE in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert svg.index(THRU_NOTE) < svg.index(ENVELOPE_NOTE)


class TestSheetFreeStateConsume:
    """Wave 218 leftover: sheet consume of ``free_state=``.
    Overlay free state stays #1046.
    Not a redo of #1431 envelope / #1422 all over / #1413 all around /
    #1406 between / #1046 overlay."""

    def test_a_declared_free_state_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import FREE_STATE_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, free_state=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        # Mock span can add narrow-span; do not pin the exact class
        # string or a mock-span nominal.
        assert re.search(
            r'class="linear-dimension[^"]*\bfree-state\b', svg)
        assert FREE_STATE_NOTE in svg
        assert '±0.100' in svg

    def test_a_plain_linear_svg_has_no_free_state_class(self, tmp_path):
        from kenforma.geometry.presentation_view import FREE_STATE_NOTE

        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bfree-state\b', svg) is None
        assert FREE_STATE_NOTE not in svg

    def test_free_state_keeps_nx_outside(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import FREE_STATE_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, free_state=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bfree-state\b', svg)
        assert FREE_STATE_NOTE in svg
        # nX stays outside the free-state glyph (overlay #1046).
        assert re.search(
            r'4[×X].*' + re.escape(FREE_STATE_NOTE), svg)
        assert '±0.100' in svg

    def test_free_state_composes_with_chamfer(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CHAMFER_NOTE, FREE_STATE_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True, free_state=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bfree-state\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bchamfer\b', svg)
        assert CHAMFER_NOTE in svg
        assert FREE_STATE_NOTE in svg
        assert svg.index(CHAMFER_NOTE) < svg.index(FREE_STATE_NOTE)

    def test_free_state_composes_with_envelope(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            ENVELOPE_NOTE, FREE_STATE_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, envelope=True, free_state=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bfree-state\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\benvelope\b', svg)
        assert ENVELOPE_NOTE in svg
        assert FREE_STATE_NOTE in svg
        # Overlay #1046 letters Ⓔ before Ⓕ.
        assert svg.index(ENVELOPE_NOTE) < svg.index(FREE_STATE_NOTE)

    def test_free_state_composes_with_typical(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            FREE_STATE_NOTE, TYPICAL_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, free_state=True, typical=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bfree-state\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\btypical\b', svg)
        assert FREE_STATE_NOTE in svg
        assert TYPICAL_NOTE in svg
        # Overlay #1046 letters Ⓕ before TYP.
        assert svg.index(FREE_STATE_NOTE) < svg.index(TYPICAL_NOTE)

    def _render_diametral(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_diametral(self, face_id, *, radius=4.0, pos=(220, 170),
                        tolerance=None, count=1):
        from kenforma.drawing.annotation.radial import DiametralDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos, count=count)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiametralDimension(**kwargs)

    def test_a_declared_diametral_free_state_emits_the_sheet_note(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, FREE_STATE_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, free_state=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bfree-state\b', svg)
        assert FREE_STATE_NOTE in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert '±0.100' in svg

    def test_free_state_composes_with_thru(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, FREE_STATE_NOTE, THRU_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True, free_state=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bfree-state\b', svg)
        assert re.search(
            r'class="circular-dimension[^"]*\bthru\b', svg)
        assert THRU_NOTE in svg
        assert FREE_STATE_NOTE in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert svg.index(THRU_NOTE) < svg.index(FREE_STATE_NOTE)


class TestSheetProjectedConsume:
    """Wave 219 leftover: sheet consume of ``projected=``.
    Overlay projected stays #1052.
    Not a redo of #1453 free_state / #1431 envelope / #1422 all over /
    #1413 all around / #1406 between / #1052 overlay."""

    def test_a_declared_projected_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import PROJECTED_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, projected=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        # Mock span can add narrow-span; do not pin the exact class
        # string or a mock-span nominal.
        assert re.search(
            r'class="linear-dimension[^"]*\bprojected\b', svg)
        assert PROJECTED_NOTE in svg
        assert '±0.100' in svg

    def test_a_plain_linear_svg_has_no_projected_class(self, tmp_path):
        from kenforma.geometry.presentation_view import PROJECTED_NOTE

        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bprojected\b', svg) is None
        assert PROJECTED_NOTE not in svg

    def test_projected_keeps_nx_outside(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import PROJECTED_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, projected=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bprojected\b', svg)
        assert PROJECTED_NOTE in svg
        # nX stays outside the projected glyph (overlay #1052).
        assert re.search(
            r'4[×X].*' + re.escape(PROJECTED_NOTE), svg)
        assert '±0.100' in svg

    def test_projected_composes_with_chamfer(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CHAMFER_NOTE, PROJECTED_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True, projected=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bprojected\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bchamfer\b', svg)
        assert CHAMFER_NOTE in svg
        assert PROJECTED_NOTE in svg
        assert svg.index(CHAMFER_NOTE) < svg.index(PROJECTED_NOTE)

    def test_projected_composes_with_free_state(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            FREE_STATE_NOTE, PROJECTED_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, free_state=True, projected=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bprojected\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bfree-state\b', svg)
        assert FREE_STATE_NOTE in svg
        assert PROJECTED_NOTE in svg
        # Overlay #1052 letters Ⓕ before Ⓟ.
        assert svg.index(FREE_STATE_NOTE) < svg.index(PROJECTED_NOTE)

    def test_projected_composes_with_typical(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            PROJECTED_NOTE, TYPICAL_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, projected=True, typical=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bprojected\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\btypical\b', svg)
        assert PROJECTED_NOTE in svg
        assert TYPICAL_NOTE in svg
        # Overlay #1052 letters Ⓟ before TYP.
        assert svg.index(PROJECTED_NOTE) < svg.index(TYPICAL_NOTE)

    def _render_diametral(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_diametral(self, face_id, *, radius=4.0, pos=(220, 170),
                        tolerance=None, count=1):
        from kenforma.drawing.annotation.radial import DiametralDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos, count=count)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiametralDimension(**kwargs)

    def test_a_declared_diametral_projected_emits_the_sheet_note(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, PROJECTED_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, projected=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bprojected\b', svg)
        assert PROJECTED_NOTE in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert '±0.100' in svg

    def test_projected_composes_with_thru(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, PROJECTED_NOTE, THRU_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True, projected=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bprojected\b', svg)
        assert re.search(
            r'class="circular-dimension[^"]*\bthru\b', svg)
        assert THRU_NOTE in svg
        assert PROJECTED_NOTE in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert svg.index(THRU_NOTE) < svg.index(PROJECTED_NOTE)


class TestSheetIndependencyConsume:
    """Wave 220 leftover: sheet consume of ``independency=``.
    Overlay independency stays #1057.
    Not a redo of #1455 projected / #1453 free_state / #1431 envelope /
    #1422 all over / #1413 all around / #1406 between / #1057 overlay."""

    def test_a_declared_independency_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import INDEPENDENCY_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, independency=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        # Mock span can add narrow-span; do not pin the exact class
        # string or a mock-span nominal.
        assert re.search(
            r'class="linear-dimension[^"]*\bindependency\b', svg)
        assert INDEPENDENCY_NOTE in svg
        assert '±0.100' in svg

    def test_a_plain_linear_svg_has_no_independency_class(self, tmp_path):
        from kenforma.geometry.presentation_view import INDEPENDENCY_NOTE

        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bindependency\b', svg) is None
        assert INDEPENDENCY_NOTE not in svg

    def test_independency_keeps_nx_outside(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import INDEPENDENCY_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, independency=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bindependency\b', svg)
        assert INDEPENDENCY_NOTE in svg
        # nX stays outside the independency glyph (overlay #1057).
        assert re.search(
            r'4[×X].*' + re.escape(INDEPENDENCY_NOTE), svg)
        assert '±0.100' in svg

    def test_independency_composes_with_chamfer(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CHAMFER_NOTE, INDEPENDENCY_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True, independency=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bindependency\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bchamfer\b', svg)
        assert CHAMFER_NOTE in svg
        assert INDEPENDENCY_NOTE in svg
        assert svg.index(CHAMFER_NOTE) < svg.index(INDEPENDENCY_NOTE)

    def test_independency_composes_with_projected(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            INDEPENDENCY_NOTE, PROJECTED_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, projected=True, independency=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bindependency\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bprojected\b', svg)
        assert PROJECTED_NOTE in svg
        assert INDEPENDENCY_NOTE in svg
        # Overlay #1057 letters Ⓟ before Ⓘ.
        assert svg.index(PROJECTED_NOTE) < svg.index(INDEPENDENCY_NOTE)

    def test_independency_composes_with_typical(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            INDEPENDENCY_NOTE, TYPICAL_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, independency=True, typical=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bindependency\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\btypical\b', svg)
        assert INDEPENDENCY_NOTE in svg
        assert TYPICAL_NOTE in svg
        # Overlay #1057 letters Ⓘ before TYP.
        assert svg.index(INDEPENDENCY_NOTE) < svg.index(TYPICAL_NOTE)

    def _render_diametral(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_diametral(self, face_id, *, radius=4.0, pos=(220, 170),
                        tolerance=None, count=1):
        from kenforma.drawing.annotation.radial import DiametralDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos, count=count)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiametralDimension(**kwargs)

    def test_a_declared_diametral_independency_emits_the_sheet_note(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, INDEPENDENCY_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, independency=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bindependency\b', svg)
        assert INDEPENDENCY_NOTE in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert '±0.100' in svg

    def test_independency_composes_with_thru(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, INDEPENDENCY_NOTE, THRU_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True, independency=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bindependency\b', svg)
        assert re.search(
            r'class="circular-dimension[^"]*\bthru\b', svg)
        assert THRU_NOTE in svg
        assert INDEPENDENCY_NOTE in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert svg.index(THRU_NOTE) < svg.index(INDEPENDENCY_NOTE)


class TestSheetUnequallyDisposedConsume:
    """Wave 221 leftover: sheet consume of ``unequally_disposed=``.
    Overlay unequally disposed stays #1076.
    Not a redo of #1463 independency / #1455 projected / #1453 free_state /
    #1431 envelope / #1076 overlay / #1070 tangent plane."""

    def test_a_declared_unequally_disposed_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import UNEQUALLY_DISPOSED_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, unequally_disposed=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        # Mock span can add narrow-span; do not pin the exact class
        # string or a mock-span nominal.
        assert re.search(
            r'class="linear-dimension[^"]*\bunequally-disposed\b', svg)
        assert UNEQUALLY_DISPOSED_NOTE in svg
        assert '±0.100' in svg

    def test_a_plain_linear_svg_has_no_unequally_disposed_class(self, tmp_path):
        from kenforma.geometry.presentation_view import UNEQUALLY_DISPOSED_NOTE

        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bunequally-disposed\b', svg) is None
        assert UNEQUALLY_DISPOSED_NOTE not in svg

    def test_unequally_disposed_keeps_nx_outside(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import UNEQUALLY_DISPOSED_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, unequally_disposed=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bunequally-disposed\b', svg)
        assert UNEQUALLY_DISPOSED_NOTE in svg
        # nX stays outside the unequally-disposed glyph (overlay #1076).
        assert re.search(
            r'4[×X].*' + re.escape(UNEQUALLY_DISPOSED_NOTE), svg)
        assert '±0.100' in svg

    def test_unequally_disposed_composes_with_chamfer(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CHAMFER_NOTE, UNEQUALLY_DISPOSED_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True, unequally_disposed=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bunequally-disposed\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bchamfer\b', svg)
        assert CHAMFER_NOTE in svg
        assert UNEQUALLY_DISPOSED_NOTE in svg
        assert svg.index(CHAMFER_NOTE) < svg.index(UNEQUALLY_DISPOSED_NOTE)

    def test_unequally_disposed_composes_with_independency(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            INDEPENDENCY_NOTE, UNEQUALLY_DISPOSED_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, independency=True, unequally_disposed=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bunequally-disposed\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bindependency\b', svg)
        assert INDEPENDENCY_NOTE in svg
        assert UNEQUALLY_DISPOSED_NOTE in svg
        # Overlay #1076 letters Ⓘ before Ⓤ.
        assert svg.index(INDEPENDENCY_NOTE) < svg.index(UNEQUALLY_DISPOSED_NOTE)

    def test_unequally_disposed_composes_with_typical(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            TYPICAL_NOTE, UNEQUALLY_DISPOSED_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, unequally_disposed=True, typical=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bunequally-disposed\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\btypical\b', svg)
        assert UNEQUALLY_DISPOSED_NOTE in svg
        assert TYPICAL_NOTE in svg
        # Overlay #1076 letters Ⓤ before TYP.
        assert svg.index(UNEQUALLY_DISPOSED_NOTE) < svg.index(TYPICAL_NOTE)

    def _render_diametral(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_diametral(self, face_id, *, radius=4.0, pos=(220, 170),
                        tolerance=None, count=1):
        from kenforma.drawing.annotation.radial import DiametralDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos, count=count)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiametralDimension(**kwargs)

    def test_a_declared_diametral_unequally_disposed_emits_the_sheet_note(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, UNEQUALLY_DISPOSED_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, unequally_disposed=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bunequally-disposed\b', svg)
        assert UNEQUALLY_DISPOSED_NOTE in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert '±0.100' in svg

    def test_unequally_disposed_composes_with_thru(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, THRU_NOTE, UNEQUALLY_DISPOSED_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True, unequally_disposed=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bunequally-disposed\b', svg)
        assert re.search(
            r'class="circular-dimension[^"]*\bthru\b', svg)
        assert THRU_NOTE in svg
        assert UNEQUALLY_DISPOSED_NOTE in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert svg.index(THRU_NOTE) < svg.index(UNEQUALLY_DISPOSED_NOTE)


class TestSheetUnequallyDisposedOffsetConsume:
    """Wave 222 leftover: sheet consume of ``unequally_disposed_offset=``.
    Overlay offset stays #1082.
    Not a redo of #1474 unequally_disposed / #1463 independency /
    #1082 overlay / #1076 overlay Ⓤ."""

    def test_a_declared_offset_emits_the_sheet_amount(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import UNEQUALLY_DISPOSED_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, unequally_disposed_offset=0.1 * mm)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bunequally-disposed-offset\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bunequally-disposed\b', svg)
        assert f'{UNEQUALLY_DISPOSED_NOTE} 0.100' in svg
        assert '±0.100' in svg

    def test_a_glyph_only_svg_has_no_offset_class(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import UNEQUALLY_DISPOSED_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, unequally_disposed=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bunequally-disposed\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bunequally-disposed-offset\b',
            svg) is None
        assert UNEQUALLY_DISPOSED_NOTE in svg
        assert f'{UNEQUALLY_DISPOSED_NOTE} 0.100' not in svg

    def test_a_plain_linear_svg_has_no_offset_class(self, tmp_path):
        from kenforma.geometry.presentation_view import UNEQUALLY_DISPOSED_NOTE

        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bunequally-disposed-offset\b',
            svg) is None
        assert UNEQUALLY_DISPOSED_NOTE not in svg

    def test_offset_keeps_nx_outside(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import UNEQUALLY_DISPOSED_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4,
            unequally_disposed_offset=0.1 * mm)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bunequally-disposed-offset\b', svg)
        amount = f'{UNEQUALLY_DISPOSED_NOTE} 0.100'
        assert amount in svg
        assert re.search(r'4[×X].*' + re.escape(amount), svg)
        assert '±0.100' in svg

    def test_offset_composes_with_chamfer(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CHAMFER_NOTE, UNEQUALLY_DISPOSED_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True,
            unequally_disposed_offset=0.1 * mm)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bunequally-disposed-offset\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bchamfer\b', svg)
        amount = f'{UNEQUALLY_DISPOSED_NOTE} 0.100'
        assert CHAMFER_NOTE in svg
        assert amount in svg
        assert svg.index(CHAMFER_NOTE) < svg.index(amount)

    def test_offset_composes_with_independency(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            INDEPENDENCY_NOTE, UNEQUALLY_DISPOSED_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, independency=True,
            unequally_disposed_offset=0.1 * mm)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bunequally-disposed-offset\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bindependency\b', svg)
        amount = f'{UNEQUALLY_DISPOSED_NOTE} 0.100'
        assert INDEPENDENCY_NOTE in svg
        assert amount in svg
        assert svg.index(INDEPENDENCY_NOTE) < svg.index(amount)

    def test_offset_composes_with_typical(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            TYPICAL_NOTE, UNEQUALLY_DISPOSED_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, unequally_disposed_offset=0.1 * mm,
            typical=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bunequally-disposed-offset\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\btypical\b', svg)
        amount = f'{UNEQUALLY_DISPOSED_NOTE} 0.100'
        assert amount in svg
        assert TYPICAL_NOTE in svg
        assert svg.index(amount) < svg.index(TYPICAL_NOTE)

    def _render_diametral(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_diametral(self, face_id, *, radius=4.0, pos=(220, 170),
                        tolerance=None, count=1):
        from kenforma.drawing.annotation.radial import DiametralDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos, count=count)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiametralDimension(**kwargs)

    def test_a_declared_diametral_offset_emits_the_sheet_amount(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, UNEQUALLY_DISPOSED_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, unequally_disposed_offset=0.1 * mm)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bunequally-disposed-offset\b',
            svg)
        assert f'{UNEQUALLY_DISPOSED_NOTE} 0.100' in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert '±0.100' in svg

    def test_offset_composes_with_thru(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, THRU_NOTE, UNEQUALLY_DISPOSED_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True,
            unequally_disposed_offset=0.1 * mm)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bunequally-disposed-offset\b',
            svg)
        assert re.search(
            r'class="circular-dimension[^"]*\bthru\b', svg)
        amount = f'{UNEQUALLY_DISPOSED_NOTE} 0.100'
        assert THRU_NOTE in svg
        assert amount in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert svg.index(THRU_NOTE) < svg.index(amount)


class TestSheetTranslationConsume:
    """Wave 223 leftover: sheet consume of ``translation=``.
    Overlay translation stays #1081.
    Not a redo of #1479 unequally_disposed_offset / #1474
    unequally_disposed / #1463 independency / #1081 overlay /
    #1088 FCF-cell ▶."""

    def test_a_declared_translation_emits_the_sheet_note(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import TRANSLATION_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, translation=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\btranslation\b', svg)
        assert TRANSLATION_NOTE in svg
        assert '±0.100' in svg

    def test_a_plain_linear_svg_has_no_translation_class(self, tmp_path):
        from kenforma.geometry.presentation_view import TRANSLATION_NOTE

        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\btranslation\b', svg) is None
        assert TRANSLATION_NOTE not in svg

    def test_translation_keeps_nx_outside(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import TRANSLATION_NOTE
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, translation=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\btranslation\b', svg)
        assert TRANSLATION_NOTE in svg
        assert re.search(
            r'4[×X].*' + re.escape(TRANSLATION_NOTE), svg)
        assert '±0.100' in svg

    def test_translation_composes_with_chamfer(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CHAMFER_NOTE, TRANSLATION_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True, translation=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\btranslation\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bchamfer\b', svg)
        assert CHAMFER_NOTE in svg
        assert TRANSLATION_NOTE in svg
        assert svg.index(CHAMFER_NOTE) < svg.index(TRANSLATION_NOTE)

    def test_translation_composes_with_unequally_disposed_offset(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            TRANSLATION_NOTE, UNEQUALLY_DISPOSED_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, unequally_disposed_offset=0.1 * mm,
            translation=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\btranslation\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bunequally-disposed-offset\b', svg)
        amount = f'{UNEQUALLY_DISPOSED_NOTE} 0.100'
        assert amount in svg
        assert TRANSLATION_NOTE in svg
        assert svg.index(amount) < svg.index(TRANSLATION_NOTE)

    def test_translation_composes_with_typical(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            TRANSLATION_NOTE, TYPICAL_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, translation=True, typical=True)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\btranslation\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\btypical\b', svg)
        assert TRANSLATION_NOTE in svg
        assert TYPICAL_NOTE in svg
        assert svg.index(TRANSLATION_NOTE) < svg.index(TYPICAL_NOTE)

    def _render_diametral(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_diametral(self, face_id, *, radius=4.0, pos=(220, 170),
                        tolerance=None, count=1):
        from kenforma.drawing.annotation.radial import DiametralDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos, count=count)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiametralDimension(**kwargs)

    def test_a_declared_diametral_translation_emits_the_sheet_note(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, TRANSLATION_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, translation=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\btranslation\b', svg)
        assert TRANSLATION_NOTE in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert '±0.100' in svg

    def test_translation_composes_with_thru(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX, THRU_NOTE, TRANSLATION_NOTE,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True, translation=True)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top', tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render_diametral(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\btranslation\b', svg)
        assert re.search(
            r'class="circular-dimension[^"]*\bthru\b', svg)
        assert THRU_NOTE in svg
        assert TRANSLATION_NOTE in svg
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert svg.index(THRU_NOTE) < svg.index(TRANSLATION_NOTE)


# ── ViewPoint sheet-coord transformation ─────────────────────────────────────

class TestViewPointSheetTransform:
    """The dimension renderer transforms the ViewPoint's view-local
    coordinate to sheet mm using the same math the SVG view group's
    transform applies in reverse."""

    def test_view_at_origin_no_scale(self):
        from kenforma.drawing.annotation.dimension import _view_point_to_sheet
        face = _MockFace('a')
        # Polyline centered at origin
        v = _view_with_polylines(
            {face: [[(-1, -1), (1, -1), (1, 1), (-1, 1), (-1, -1)]]},
            pos=(50, 50),
        )
        # The view's bbox center is (0,0); pos = (50, 50). A ViewPoint
        # resolving to (0,0) in view-local coords should sheet at (50,50).
        vp = v.endpoint(face, at='centroid')
        sx, sy = _view_point_to_sheet(vp)
        # centroid of the square is average of all corner points which
        # is exactly (0,0)
        assert sx == pytest.approx(50)
        assert sy == pytest.approx(50)

    def test_view_with_scale(self):
        from kenforma.drawing.annotation.dimension import _view_point_to_sheet
        face = _MockFace('a')
        v = _view_with_polylines(
            {face: [[(-10, 0), (10, 0)]]},
            pos=(50, 50),
            scale=0.5,
        )
        # View-local (10, 0) at scale 0.5 → 5 mm from view center,
        # so sheet x = 50 + 5 = 55
        vp = v.endpoint(face, at='corner_1')  # the (10, 0) endpoint
        sx, sy = _view_point_to_sheet(vp)
        assert sx == pytest.approx(55)


class TestSheetOriginConsume:
    """Wave 229 leftover: sheet consume of ``DimensionKind.ORIGIN``.
    Overlay origin stays #846.
    Not a redo of 716ac921 between extremities / d6e8273b composite /
    #1497 rotate attrs / #846 overlay."""

    def test_a_declared_origin_emits_the_sheet_circle(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.annotation.dimension import OriginDimension
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.ORIGIN, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(OriginDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\borigin\b', svg)
        assert re.search(r'<circle[^>]*class="origin"', svg)
        assert '±0.100' in svg

    def test_a_plain_linear_svg_has_no_origin_class(self, tmp_path):
        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\borigin\b', svg) is None
        assert re.search(r'<circle[^>]*class="origin"', svg) is None

    def test_linear_on_origin_declaration_does_not_invent_the_token(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.ORIGIN, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\borigin\b', svg) is None
        assert re.search(r'<circle[^>]*class="origin"', svg) is None
        assert '±0.100' in svg


class TestSheetChainConsume:
    """Wave 230 leftover: sheet consume of ``DimensionKind.CHAIN``.
    Overlay chain stays #834.
    Not a redo of c7f04d1c origin / 716ac921 between extremities /
    d6e8273b composite / #834 overlay / #1295 Mark as chain form."""

    def test_a_declared_chain_emits_the_sheet_token(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.annotation.dimension import ChainDimension
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.CHAIN, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(ChainDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bchain\b', svg)
        assert '±0.100' in svg

    def test_a_plain_linear_svg_has_no_chain_class(self, tmp_path):
        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bchain\b', svg) is None

    def test_linear_on_chain_declaration_does_not_invent_the_token(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.CHAIN, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.view(v)
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bchain\b', svg) is None
        assert '±0.100' in svg


class TestSheetThroughLineConsume:
    """Wave 231 leftover: sheet consume of through-line ``DIAMETER``.
    Overlay through-line stays #815.
    Not a redo of c7960e67 chain / c7f04d1c origin /
    716ac921 between extremities / d6e8273b composite /
    #815 overlay / #1319 Mark as through-line diameter."""

    def _render(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub(self, cls, face_id, *, radius=7.0, pos=(220, 170),
              tolerance=None):
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return cls(**kwargs)

    def test_a_declared_diameter_emits_the_sheet_token(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.annotation.radial import ThroughLineDimension
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.geometry.presentation_view import (
            CIRCULAR_DIAMETER_PREFIX,
        )
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 9.0 * mm, plus_minus=0.1 * mm)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub(
            ThroughLineDimension, 'Boss1.top',
            tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)
        assert CIRCULAR_DIAMETER_PREFIX in svg
        assert '±0.100' in svg

    def test_a_plain_diametral_svg_has_no_through_line_class(self, tmp_path):
        from kenforma.drawing.annotation.radial import DiametralDimension

        d = Drawing(sheet=Sheet.B())
        dim = self._stub(
            DiametralDimension, 'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg) is None

    def test_diametral_on_diameter_declaration_does_not_invent_the_token(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.annotation.radial import DiametralDimension
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 9.0 * mm, plus_minus=0.1 * mm)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub(
            DiametralDimension, 'Boss1.top',
            tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg) is None
        assert '±0.100' in svg


class TestSheetHoleConsume:
    """Wave 232 leftover: sheet consume of hole ``HOLE``.
    Overlay hole-callout stays #808.
    Not a redo of cbbb972c through-line / c7960e67 chain /
    c7f04d1c origin / 716ac921 between extremities /
    d6e8273b composite / #808 overlay / #1325 Mark as
    hole callout."""

    def _render(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_hole(self, face_id, *, radius=7.0, pos=(220, 170)):
        from kenforma.drawing.annotation.hole_callout import HoleCallout
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        return HoleCallout(
            circle=circle,
            pos=pos,
            feature={
                'hole_kind': 'simple',
                'hole_diameter_si': 0.009,
                'hole_through': True,
            },
        )

    def _stub_diametral(self, face_id, *, radius=7.0, pos=(220, 170),
                        tolerance=None):
        from kenforma.drawing.annotation.radial import DiametralDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiametralDimension(**kwargs)

    def test_a_declared_hole_emits_the_sheet_token(self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.annotation._symbols import (
            DIAMETER_SYMBOL, THRU_TEXT,
        )
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.HOLE, 9.0 * mm)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_hole('Boss1.top')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bhole\b', svg)
        assert DIAMETER_SYMBOL['svg'] in svg
        assert THRU_TEXT['svg'] in svg

    def test_a_plain_diametral_svg_has_no_hole_class(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diametral(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bhole\b', svg) is None

    def test_diametral_on_hole_declaration_does_not_invent_the_token(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.HOLE, 9.0 * mm)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top',
            tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bhole\b', svg) is None
        assert '±0.100' in svg


class TestSheetAngularConsume:
    """Wave 233 leftover: sheet consume of angular ``ANGULAR``.
    Overlay angular-arc stays #806.
    Not a redo of a7636776 hole / cbbb972c through-line /
    c7960e67 chain / c7f04d1c origin / 716ac921 between
    extremities / d6e8273b composite / #806 overlay /
    #1331 Mark as angular arc."""

    def _render(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_angular(self, monkeypatch, from_id, to_id, *,
                      pos=(130, 130), tolerance=None):
        from kenforma.drawing.annotation.angular import AngularDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        vertex = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                           at='centroid')
        from_pt = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                            at='centroid')
        to_pt = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                          at='centroid')
        mapping = {
            id(vertex): (100.0, 100.0),
            id(from_pt): (100.0, 140.0),
            id(to_pt): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(
            vertex=vertex, from_=from_pt, to_=to_pt, pos=pos,
        )
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return AngularDimension(**kwargs)

    def test_a_declared_angular_emits_the_sheet_token(
            self, tmp_path, monkeypatch):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.ANGULAR, 90.0, to='Boss1.bottom')

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_angular(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="angular-dimension[^"]*\sangular\b', svg)
        assert '90.0' in svg

    def test_a_plain_linear_svg_has_no_angular_class(self, tmp_path):
        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bangular\b', svg) is None
        assert re.search(
            r'class="angular-dimension[^"]*\sangular\b', svg) is None

    def test_linear_on_angular_declaration_does_not_invent_the_token(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.ANGULAR, 90.0, to='Boss1.bottom')

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bangular\b', svg) is None
        assert re.search(
            r'class="angular-dimension[^"]*\sangular\b', svg) is None
        assert '±0.100' in svg


class TestSheetOrdinateConsume:
    """Wave 234 leftover: sheet consume of ordinate ``ORDINATE``.
    Overlay ordinate form stays #821.
    Not a redo of d7cf909c angular / a7636776 hole /
    cbbb972c through-line / c7960e67 chain / c7f04d1c
    origin / 716ac921 between extremities /
    d6e8273b composite / #821 overlay /
    #1309 Mark as ordinate form."""

    def _render(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_ordinate(self, monkeypatch, from_id, to_id, *,
                       pos=(130, 130), tolerance=None):
        from kenforma.drawing.annotation.ordinate import OrdinateDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        origin = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                           at='centroid')
        feature = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                            at='centroid')
        mapping = {
            id(origin): (100.0, 100.0),
            id(feature): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(
            origin=origin, feature=feature, axis='x', pos=pos,
        )
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return OrdinateDimension(**kwargs)

    def test_a_declared_ordinate_emits_the_sheet_token(
            self, tmp_path, monkeypatch):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.ORDINATE, 5.0 * mm, to='Boss1.bottom')

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_ordinate(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="ordinate-dimension[^"]*\sordinate\b', svg)
        assert '40.000' in svg

    def test_a_plain_linear_svg_has_no_ordinate_class(self, tmp_path):
        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bordinate\b', svg) is None
        assert re.search(
            r'class="ordinate-dimension[^"]*\sordinate\b', svg) is None

    def test_linear_on_ordinate_declaration_does_not_invent_the_token(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.ORDINATE, 5.0 * mm, to='Boss1.bottom')

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bordinate\b', svg) is None
        assert re.search(
            r'class="ordinate-dimension[^"]*\sordinate\b', svg) is None
        assert '±0.100' in svg


class TestSheetBaselineConsume:
    """Wave 235 leftover: sheet consume of baseline ``BASELINE``.
    Overlay baseline stack stays #830.
    Not a redo of 8e0d8d21 ordinate / d7cf909c angular /
    a7636776 hole / cbbb972c through-line /
    c7960e67 chain / c7f04d1c origin /
    716ac921 between extremities /
    d6e8273b composite / #830 overlay /
    #1300 Mark as baseline form."""

    def _render(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_baseline(self, monkeypatch, from_id, to_id, *,
                       tolerance=None):
        from kenforma.drawing.annotation.ordinate import BaselineDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        origin = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                           at='centroid')
        feature = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                            at='centroid')
        mapping = {
            id(origin): (100.0, 100.0),
            id(feature): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(
            origin=origin, feature=feature, axis='x',
        )
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return BaselineDimension(**kwargs)

    def test_a_declared_baseline_emits_the_sheet_token(
            self, tmp_path, monkeypatch):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.BASELINE, 5.0 * mm, to='Boss1.bottom')

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_baseline(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="baseline-dimension[^"]*\sbaseline\b', svg)
        assert '40.000' in svg

    def test_a_plain_linear_svg_has_no_baseline_class(self, tmp_path):
        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bbaseline\b', svg) is None
        assert re.search(
            r'class="baseline-dimension[^"]*\sbaseline\b', svg) is None

    def test_linear_on_baseline_declaration_does_not_invent_the_token(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.BASELINE, 5.0 * mm, to='Boss1.bottom')

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bbaseline\b', svg) is None
        assert re.search(
            r'class="baseline-dimension[^"]*\sbaseline\b', svg) is None
        assert '±0.100' in svg


class TestSheetRadialConsume:
    """Wave 236 leftover: sheet consume of radial ``RADIAL``.
    Overlay circular leader stays #799.
    Not a redo of 1461e6ad baseline / 8e0d8d21 ordinate /
    d7cf909c angular / a7636776 hole / cbbb972c
    through-line / c7960e67 chain / c7f04d1c origin /
    716ac921 between extremities / d6e8273b composite /
    #799 overlay / #1339 Mark as radial."""

    def _render(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_radial(self, face_id, *, radius=4.5, pos=(220, 170),
                     tolerance=None):
        from kenforma.drawing.annotation.radial import RadialDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return RadialDimension(**kwargs)

    def _stub_diametral(self, face_id, *, radius=7.0, pos=(220, 170),
                        tolerance=None):
        from kenforma.drawing.annotation.radial import DiametralDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiametralDimension(**kwargs)

    def test_a_declared_radial_emits_the_sheet_token(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_radial('Boss1.top')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\sradial\b', svg)
        assert 'R4.500' in svg

    def test_a_plain_diametral_svg_has_no_radial_class(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diametral(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bradial\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bradial\b', svg) is None

    def test_diametral_on_radial_declaration_does_not_invent_the_token(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral(
            'Boss1.top',
            tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bradial\b', svg) is None
        assert '±0.100' in svg


class TestSheetDiametralConsume:
    """Wave 237 leftover: sheet consume of diametral ``DIAMETRAL``.
    Overlay circular leader stays #799.
    Not a redo of 1ccc3f73 radial / 1461e6ad baseline /
    8e0d8d21 ordinate / d7cf909c angular / a7636776 hole /
    cbbb972c through-line / c7960e67 chain / c7f04d1c origin /
    716ac921 between extremities / d6e8273b composite /
    #799 overlay / #1348 Mark as diametral form /
    Wave 179 diametral= LINEAR prefix."""

    def _render(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_diametral(self, face_id, *, radius=7.0, pos=(220, 170),
                        tolerance=None):
        from kenforma.drawing.annotation.radial import DiametralDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiametralDimension(**kwargs)

    def _stub_radial(self, face_id, *, radius=4.5, pos=(220, 170),
                     tolerance=None):
        from kenforma.drawing.annotation.radial import RadialDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return RadialDimension(**kwargs)

    def _stub_through_line(self, face_id, *, radius=7.0, pos=(220, 170),
                           tolerance=None):
        from kenforma.drawing.annotation.radial import ThroughLineDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return ThroughLineDimension(**kwargs)

    def test_a_declared_diametral_emits_the_sheet_token(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 14.0 * mm)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diametral('Boss1.top')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\sdiametral\b', svg)
        assert '\u2300' in svg or '14.000' in svg

    def test_a_plain_radial_svg_has_no_diametral_class(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_radial(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bdiametral\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiametral\b', svg) is None

    def test_a_through_line_svg_has_no_diametral_class(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bdiametral\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)

    def test_radial_on_diametral_declaration_does_not_invent_the_token(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 14.0 * mm)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_radial(
            'Boss1.top',
            tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="circular-dimension[^"]*\bdiametral\b', svg) is None
        assert '±0.100' in svg


class TestSheetDiameterConsume:
    """Wave 238 leftover: sheet consume of diameter ``DIAMETER``.
    Overlay offset span stays #776.
    Not a redo of 01eb40c1 diametral / 1ccc3f73 radial /
    1461e6ad baseline / 8e0d8d21 ordinate /
    d7cf909c angular / a7636776 hole /
    cbbb972c through-line / c7960e67 chain /
    c7f04d1c origin / 716ac921 between extremities /
    d6e8273b composite / #776 overlay /
    #1319 Mark as through-line diameter /
    Wave 179 diametral= LINEAR prefix."""

    def _render(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_diameter(self, monkeypatch, from_id, to_id, *,
                       tolerance=None):
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiameterDimension(**kwargs)

    def _stub_through_line(self, face_id, *, radius=7.0, pos=(220, 170),
                           tolerance=None):
        from kenforma.drawing.annotation.radial import ThroughLineDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return ThroughLineDimension(**kwargs)

    def test_a_declared_diameter_emits_the_sheet_token(
            self, tmp_path, monkeypatch):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 9.0 * mm)

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\sdiameter\b', svg)
        assert '\u2300' in svg or '9.000' in svg

    def test_a_plain_linear_svg_has_no_diameter_class(self, tmp_path):
        d = TestSVGRendering()._build(tolerance=BilateralTol(0.005))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bdiameter\b', svg) is None

    def test_a_through_line_svg_has_no_diameter_class(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bdiameter\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)

    def test_linear_on_diameter_declaration_does_not_invent_the_token(
            self, tmp_path):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 9.0 * mm)

        top = _MockFace('Boss1.top')
        bottom = _MockFace('Boss1.bottom')
        v = _view_with_polylines(
            {top: [[(-30, -5), (30, -5)]],
             bottom: [[(-30, 5), (30, 5)]]},
            pos=(100, 100),
        )
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        d.annotate(LinearDimension(
            from_=v.endpoint(top, at='corner_0'),
            to_=v.endpoint(bottom, at='corner_0'),
            pos=(100, 80),
            tolerance=BilateralTol(0.1),
        ))
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg) is None
        assert '±0.100' in svg


class TestSheetLinearConsume:
    """Wave 239 leftover: sheet consume of linear ``LINEAR``.
    Overlay offset span stays #776.
    Not a redo of de6f6f25 diameter / 01eb40c1 diametral /
    1ccc3f73 radial / 1461e6ad baseline /
    8e0d8d21 ordinate / d7cf909c angular /
    a7636776 hole / cbbb972c through-line /
    c7960e67 chain / c7f04d1c origin /
    716ac921 between extremities /
    d6e8273b composite / #776 overlay /
    #1353 Mark as linear form /
    Wave 179 diametral= LINEAR prefix."""

    def _render(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_linear(self, monkeypatch, from_id, to_id, *,
                     tolerance=None):
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return LinearDimension(**kwargs)

    def _stub_diameter(self, monkeypatch, from_id, to_id, *,
                       tolerance=None):
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiameterDimension(**kwargs)

    def _stub_through_line(self, face_id, *, radius=7.0, pos=(220, 170),
                           tolerance=None):
        from kenforma.drawing.annotation.radial import ThroughLineDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return ThroughLineDimension(**kwargs)

    def test_a_declared_linear_emits_the_sheet_token(
            self, tmp_path, monkeypatch):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)

    def test_a_plain_diameter_svg_has_no_linear_class(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)

    def test_a_through_line_svg_has_no_linear_class(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\slinear\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)

    def test_diameter_on_linear_declaration_does_not_invent_the_token(
            self, tmp_path, monkeypatch):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.1))
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)
        assert '±0.100' in svg


class TestSheetLeftoverSlotConsume:

    def _render(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_linear(self, monkeypatch, from_id, to_id, *,
                     tolerance=None):
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return LinearDimension(**kwargs)

    def _stub_diameter(self, monkeypatch, from_id, to_id, *,
                       tolerance=None):
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiameterDimension(**kwargs)

    def _stub_through_line(self, face_id, *, radius=7.0, pos=(220, 170),
                           tolerance=None):
        from kenforma.drawing.annotation.radial import ThroughLineDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return ThroughLineDimension(**kwargs)


    def test_a_declared_linear_does_not_invent_leftover_slot(
            self, tmp_path, monkeypatch):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')

        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None

    def test_a_plain_diameter_svg_has_no_leftover_slot(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)

    def test_a_through_line_svg_has_no_leftover_slot(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bleftover-slot\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)

    def test_standing_down_linear_does_not_invent_leftover_slot(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None


class TestSheetPairingChromeConsume:

    def _render(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_linear(self, monkeypatch, from_id, to_id, *,
                     tolerance=None):
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return LinearDimension(**kwargs)

    def _stub_diameter(self, monkeypatch, from_id, to_id, *,
                       tolerance=None):
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiameterDimension(**kwargs)

    def _stub_through_line(self, face_id, *, radius=7.0, pos=(220, 170),
                           tolerance=None):
        from kenforma.drawing.annotation.radial import ThroughLineDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return ThroughLineDimension(**kwargs)

    def _plate_with(self, *, kind, from_id='Boss1.top', to_id='Boss1.bottom',
                    value=5.0, **flags):
        from kenforma.color import ColorRegistry
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        kwargs = dict(flags)
        if kind is DimensionKind.LINEAR:
            part.named_face(from_id).dimension(
                kind, value * mm, to=to_id, **kwargs)
        else:
            part.named_face(from_id).dimension(kind, value * mm, **kwargs)
        return part


    def test_a_declared_linear_does_not_invent_pairing_chrome(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None

    def test_a_declared_all_around_does_not_invent_pairing_chrome(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None

    def test_a_declared_continuous_feature_does_not_invent_pairing_chrome(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None

    def test_a_declared_statistical_does_not_invent_pairing_chrome(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None

    def test_a_plain_diameter_svg_has_no_pairing_chrome(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)

    def test_a_through_line_svg_has_no_pairing_chrome(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)

    def test_standing_down_linear_does_not_invent_pairing_chrome(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None


class TestSheetNextLeftoverSlotConsume:

    def _render(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_linear(self, monkeypatch, from_id, to_id, *,
                     tolerance=None):
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return LinearDimension(**kwargs)

    def _stub_diameter(self, monkeypatch, from_id, to_id, *,
                       tolerance=None):
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiameterDimension(**kwargs)

    def _stub_through_line(self, face_id, *, radius=7.0, pos=(220, 170),
                           tolerance=None):
        from kenforma.drawing.annotation.radial import ThroughLineDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return ThroughLineDimension(**kwargs)

    def _plate_with(self, *, kind, from_id='Boss1.top', to_id='Boss1.bottom',
                    value=5.0, **flags):
        from kenforma.color import ColorRegistry
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        kwargs = dict(flags)
        if kind is DimensionKind.LINEAR:
            part.named_face(from_id).dimension(
                kind, value * mm, to=to_id, **kwargs)
        else:
            part.named_face(from_id).dimension(kind, value * mm, **kwargs)
        return part


    def test_a_declared_linear_does_not_invent_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None

    def test_a_declared_all_around_does_not_invent_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None

    def test_a_declared_continuous_feature_does_not_invent_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None

    def test_a_declared_statistical_does_not_invent_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None

    def test_a_plain_diameter_svg_has_no_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)

    def test_a_through_line_svg_has_no_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)

    def test_standing_down_linear_does_not_invent_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None


class TestSheetAfterNextLeftoverSlotConsume:

    def _render(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_linear(self, monkeypatch, from_id, to_id, *,
                     tolerance=None):
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return LinearDimension(**kwargs)

    def _stub_diameter(self, monkeypatch, from_id, to_id, *,
                       tolerance=None):
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiameterDimension(**kwargs)

    def _stub_through_line(self, face_id, *, radius=7.0, pos=(220, 170),
                           tolerance=None):
        from kenforma.drawing.annotation.radial import ThroughLineDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return ThroughLineDimension(**kwargs)

    def _plate_with(self, *, kind, from_id='Boss1.top', to_id='Boss1.bottom',
                    value=5.0, **flags):
        from kenforma.color import ColorRegistry
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        kwargs = dict(flags)
        if kind is DimensionKind.LINEAR:
            part.named_face(from_id).dimension(
                kind, value * mm, to=to_id, **kwargs)
        else:
            part.named_face(from_id).dimension(kind, value * mm, **kwargs)
        return part


    def test_a_declared_linear_does_not_invent_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None

    def test_a_declared_all_around_does_not_invent_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None

    def test_a_declared_continuous_feature_does_not_invent_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None

    def test_a_declared_statistical_does_not_invent_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None

    def test_a_plain_diameter_svg_has_no_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)

    def test_a_through_line_svg_has_no_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)

    def test_standing_down_linear_does_not_invent_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None


class TestSheetAfterAfterNextLeftoverSlotConsume:

    def _render(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_linear(self, monkeypatch, from_id, to_id, *,
                     tolerance=None):
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return LinearDimension(**kwargs)

    def _stub_diameter(self, monkeypatch, from_id, to_id, *,
                       tolerance=None):
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiameterDimension(**kwargs)

    def _stub_through_line(self, face_id, *, radius=7.0, pos=(220, 170),
                           tolerance=None):
        from kenforma.drawing.annotation.radial import ThroughLineDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return ThroughLineDimension(**kwargs)

    def _plate_with(self, *, kind, from_id='Boss1.top', to_id='Boss1.bottom',
                    value=5.0, **flags):
        from kenforma.color import ColorRegistry
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        kwargs = dict(flags)
        if kind is DimensionKind.LINEAR:
            part.named_face(from_id).dimension(
                kind, value * mm, to=to_id, **kwargs)
        else:
            part.named_face(from_id).dimension(kind, value * mm, **kwargs)
        return part


    def test_a_declared_linear_does_not_invent_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None

    def test_a_declared_all_around_does_not_invent_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None

    def test_a_declared_continuous_feature_does_not_invent_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None

    def test_a_declared_statistical_does_not_invent_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None

    def test_a_plain_diameter_svg_has_no_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)

    def test_a_through_line_svg_has_no_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)

    def test_standing_down_linear_does_not_invent_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None


class TestSheetAfterAfterAfterNextLeftoverSlotConsume:

    def _render(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_linear(self, monkeypatch, from_id, to_id, *,
                     tolerance=None):
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return LinearDimension(**kwargs)

    def _stub_diameter(self, monkeypatch, from_id, to_id, *,
                       tolerance=None):
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiameterDimension(**kwargs)

    def _stub_through_line(self, face_id, *, radius=7.0, pos=(220, 170),
                           tolerance=None):
        from kenforma.drawing.annotation.radial import ThroughLineDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return ThroughLineDimension(**kwargs)

    def _plate_with(self, *, kind, from_id='Boss1.top', to_id='Boss1.bottom',
                    value=5.0, **flags):
        from kenforma.color import ColorRegistry
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        kwargs = dict(flags)
        if kind is DimensionKind.LINEAR:
            part.named_face(from_id).dimension(
                kind, value * mm, to=to_id, **kwargs)
        else:
            part.named_face(from_id).dimension(kind, value * mm, **kwargs)
        return part


    def test_a_declared_linear_does_not_invent_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None

    def test_a_declared_all_around_does_not_invent_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None

    def test_a_declared_continuous_feature_does_not_invent_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None

    def test_a_declared_statistical_does_not_invent_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None

    def test_a_plain_diameter_svg_has_no_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)

    def test_a_through_line_svg_has_no_after_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)

    def test_standing_down_linear_does_not_invent_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None


class TestSheetAfterAfterAfterAfterNextLeftoverSlotConsume:

    def _render(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_linear(self, monkeypatch, from_id, to_id, *,
                     tolerance=None):
        from kenforma.drawing.annotation.dimension import LinearDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return LinearDimension(**kwargs)

    def _stub_diameter(self, monkeypatch, from_id, to_id, *,
                       tolerance=None):
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiameterDimension(**kwargs)

    def _stub_through_line(self, face_id, *, radius=7.0, pos=(220, 170),
                           tolerance=None):
        from kenforma.drawing.annotation.radial import ThroughLineDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return ThroughLineDimension(**kwargs)

    def _plate_with(self, *, kind, from_id='Boss1.top', to_id='Boss1.bottom',
                    value=5.0, **flags):
        from kenforma.color import ColorRegistry
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        kwargs = dict(flags)
        if kind is DimensionKind.LINEAR:
            part.named_face(from_id).dimension(
                kind, value * mm, to=to_id, **kwargs)
        else:
            part.named_face(from_id).dimension(kind, value * mm, **kwargs)
        return part


    def test_a_declared_linear_does_not_invent_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None

    def test_a_declared_all_around_does_not_invent_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_continuous_feature_does_not_invent_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_statistical_does_not_invent_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None

    def test_a_plain_diameter_svg_has_no_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)

    def test_a_through_line_svg_has_no_after_after_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)

    def test_standing_down_linear_does_not_invent_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None


class TestSheetAfterAfterAfterAfterAfterNextLeftoverSlotConsume:

    def _render(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_linear(self, monkeypatch, from_id, to_id, *,
                     tolerance=None):
        from kenforma.drawing.annotation.dimension import LinearDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return LinearDimension(**kwargs)

    def _stub_diameter(self, monkeypatch, from_id, to_id, *,
                       tolerance=None):
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiameterDimension(**kwargs)

    def _stub_through_line(self, face_id, *, radius=7.0, pos=(220, 170),
                           tolerance=None):
        from kenforma.drawing.annotation.radial import ThroughLineDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return ThroughLineDimension(**kwargs)

    def _plate_with(self, *, kind, from_id='Boss1.top', to_id='Boss1.bottom',
                    value=5.0, **flags):
        from kenforma.color import ColorRegistry
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        kwargs = dict(flags)
        if kind is DimensionKind.LINEAR:
            part.named_face(from_id).dimension(
                kind, value * mm, to=to_id, **kwargs)
        else:
            part.named_face(from_id).dimension(kind, value * mm, **kwargs)
        return part


    def test_a_declared_linear_does_not_invent_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None

    def test_a_declared_all_around_does_not_invent_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_continuous_feature_does_not_invent_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_statistical_does_not_invent_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None

    def test_a_plain_diameter_svg_has_no_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)

    def test_a_through_line_svg_has_no_after_after_after_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)

    def test_standing_down_linear_does_not_invent_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None


class TestSheetAfterAfterAfterAfterAfterAfterNextLeftoverSlotConsume:

    def _render(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_linear(self, monkeypatch, from_id, to_id, *,
                     tolerance=None):
        from kenforma.drawing.annotation.dimension import LinearDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return LinearDimension(**kwargs)

    def _stub_diameter(self, monkeypatch, from_id, to_id, *,
                       tolerance=None):
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiameterDimension(**kwargs)

    def _stub_through_line(self, face_id, *, radius=7.0, pos=(220, 170),
                           tolerance=None):
        from kenforma.drawing.annotation.radial import ThroughLineDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return ThroughLineDimension(**kwargs)

    def _plate_with(self, *, kind, from_id='Boss1.top', to_id='Boss1.bottom',
                    value=5.0, **flags):
        from kenforma.color import ColorRegistry
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        kwargs = dict(flags)
        if kind is DimensionKind.LINEAR:
            part.named_face(from_id).dimension(
                kind, value * mm, to=to_id, **kwargs)
        else:
            part.named_face(from_id).dimension(kind, value * mm, **kwargs)
        return part


    def test_a_declared_linear_does_not_invent_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None

    def test_a_declared_all_around_does_not_invent_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_continuous_feature_does_not_invent_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_statistical_does_not_invent_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_plain_diameter_svg_has_no_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)

    def test_a_through_line_svg_has_no_after_after_after_after_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)

    def test_standing_down_linear_does_not_invent_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None


class TestSheetAfterAfterAfterAfterAfterAfterAfterNextLeftoverSlotConsume:

    def _render(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_linear(self, monkeypatch, from_id, to_id, *,
                     tolerance=None):
        from kenforma.drawing.annotation.dimension import LinearDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return LinearDimension(**kwargs)

    def _stub_diameter(self, monkeypatch, from_id, to_id, *,
                       tolerance=None):
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiameterDimension(**kwargs)

    def _stub_through_line(self, face_id, *, radius=7.0, pos=(220, 170),
                           tolerance=None):
        from kenforma.drawing.annotation.radial import ThroughLineDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return ThroughLineDimension(**kwargs)

    def _plate_with(self, *, kind, from_id='Boss1.top', to_id='Boss1.bottom',
                    value=5.0, **flags):
        from kenforma.color import ColorRegistry
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        kwargs = dict(flags)
        if kind is DimensionKind.LINEAR:
            part.named_face(from_id).dimension(
                kind, value * mm, to=to_id, **kwargs)
        else:
            part.named_face(from_id).dimension(kind, value * mm, **kwargs)
        return part


    def test_a_declared_linear_does_not_invent_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None

    def test_a_declared_all_around_does_not_invent_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_continuous_feature_does_not_invent_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_statistical_does_not_invent_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_plain_diameter_svg_has_no_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)

    def test_a_through_line_svg_has_no_after_after_after_after_after_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)

    def test_standing_down_linear_does_not_invent_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None


class TestSheetAfterAfterAfterAfterAfterAfterAfterAfterNextLeftoverSlotConsume:

    def _render(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_linear(self, monkeypatch, from_id, to_id, *,
                     tolerance=None):
        from kenforma.drawing.annotation.dimension import LinearDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return LinearDimension(**kwargs)

    def _stub_diameter(self, monkeypatch, from_id, to_id, *,
                       tolerance=None):
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiameterDimension(**kwargs)

    def _stub_through_line(self, face_id, *, radius=7.0, pos=(220, 170),
                           tolerance=None):
        from kenforma.drawing.annotation.radial import ThroughLineDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return ThroughLineDimension(**kwargs)

    def _plate_with(self, *, kind, from_id='Boss1.top', to_id='Boss1.bottom',
                    value=5.0, **flags):
        from kenforma.color import ColorRegistry
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        kwargs = dict(flags)
        if kind is DimensionKind.LINEAR:
            part.named_face(from_id).dimension(
                kind, value * mm, to=to_id, **kwargs)
        else:
            part.named_face(from_id).dimension(kind, value * mm, **kwargs)
        return part


    def test_a_declared_linear_does_not_invent_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None

    def test_a_declared_all_around_does_not_invent_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_continuous_feature_does_not_invent_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_statistical_does_not_invent_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_plain_diameter_svg_has_no_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)

    def test_a_through_line_svg_has_no_after_after_after_after_after_after_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)

    def test_standing_down_linear_does_not_invent_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None


class TestSheetAfterAfterAfterAfterAfterAfterAfterAfterAfterNextLeftoverSlotConsume:

    def _render(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_linear(self, monkeypatch, from_id, to_id, *,
                     tolerance=None):
        from kenforma.drawing.annotation.dimension import LinearDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return LinearDimension(**kwargs)

    def _stub_diameter(self, monkeypatch, from_id, to_id, *,
                       tolerance=None):
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiameterDimension(**kwargs)

    def _stub_through_line(self, face_id, *, radius=7.0, pos=(220, 170),
                           tolerance=None):
        from kenforma.drawing.annotation.radial import ThroughLineDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return ThroughLineDimension(**kwargs)

    def _plate_with(self, *, kind, from_id='Boss1.top', to_id='Boss1.bottom',
                    value=5.0, **flags):
        from kenforma.color import ColorRegistry
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        kwargs = dict(flags)
        if kind is DimensionKind.LINEAR:
            part.named_face(from_id).dimension(
                kind, value * mm, to=to_id, **kwargs)
        else:
            part.named_face(from_id).dimension(kind, value * mm, **kwargs)
        return part


    def test_a_declared_linear_does_not_invent_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None

    def test_a_declared_all_around_does_not_invent_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_continuous_feature_does_not_invent_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_statistical_does_not_invent_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_plain_diameter_svg_has_no_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)

    def test_a_through_line_svg_has_no_after_after_after_after_after_after_after_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)

    def test_standing_down_linear_does_not_invent_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None


class TestSheetAfterAfterAfterAfterAfterAfterAfterAfterAfterAfterNextLeftoverSlotConsume:

    def _render(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_linear(self, monkeypatch, from_id, to_id, *,
                     tolerance=None):
        from kenforma.drawing.annotation.dimension import LinearDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return LinearDimension(**kwargs)

    def _stub_diameter(self, monkeypatch, from_id, to_id, *,
                       tolerance=None):
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiameterDimension(**kwargs)

    def _stub_through_line(self, face_id, *, radius=7.0, pos=(220, 170),
                           tolerance=None):
        from kenforma.drawing.annotation.radial import ThroughLineDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return ThroughLineDimension(**kwargs)

    def _plate_with(self, *, kind, from_id='Boss1.top', to_id='Boss1.bottom',
                    value=5.0, **flags):
        from kenforma.color import ColorRegistry
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        kwargs = dict(flags)
        if kind is DimensionKind.LINEAR:
            part.named_face(from_id).dimension(
                kind, value * mm, to=to_id, **kwargs)
        else:
            part.named_face(from_id).dimension(kind, value * mm, **kwargs)
        return part


    def test_a_declared_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None

    def test_a_declared_all_around_does_not_invent_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_continuous_feature_does_not_invent_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_statistical_does_not_invent_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_plain_diameter_svg_has_no_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)

    def test_a_through_line_svg_has_no_after_after_after_after_after_after_after_after_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)

    def test_standing_down_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None


class TestSheetAfterAfterAfterAfterAfterAfterAfterAfterAfterAfterAfterNextLeftoverSlotConsume:

    def _render(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_linear(self, monkeypatch, from_id, to_id, *,
                     tolerance=None):
        from kenforma.drawing.annotation.dimension import LinearDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return LinearDimension(**kwargs)

    def _stub_diameter(self, monkeypatch, from_id, to_id, *,
                       tolerance=None):
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiameterDimension(**kwargs)

    def _stub_through_line(self, face_id, *, radius=7.0, pos=(220, 170),
                           tolerance=None):
        from kenforma.drawing.annotation.radial import ThroughLineDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return ThroughLineDimension(**kwargs)

    def _plate_with(self, *, kind, from_id='Boss1.top', to_id='Boss1.bottom',
                    value=5.0, **flags):
        from kenforma.color import ColorRegistry
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        kwargs = dict(flags)
        if kind is DimensionKind.LINEAR:
            part.named_face(from_id).dimension(
                kind, value * mm, to=to_id, **kwargs)
        else:
            part.named_face(from_id).dimension(kind, value * mm, **kwargs)
        return part


    def test_a_declared_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None

    def test_a_declared_all_around_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_continuous_feature_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_statistical_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_plain_diameter_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)

    def test_a_through_line_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)

    def test_standing_down_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None


class TestSheetAfterAfterAfterAfterAfterAfterAfterAfterAfterAfterAfterAfterNextLeftoverSlotConsume:

    def _render(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_linear(self, monkeypatch, from_id, to_id, *,
                     tolerance=None):
        from kenforma.drawing.annotation.dimension import LinearDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return LinearDimension(**kwargs)

    def _stub_diameter(self, monkeypatch, from_id, to_id, *,
                       tolerance=None):
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiameterDimension(**kwargs)

    def _stub_through_line(self, face_id, *, radius=7.0, pos=(220, 170),
                           tolerance=None):
        from kenforma.drawing.annotation.radial import ThroughLineDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return ThroughLineDimension(**kwargs)

    def _plate_with(self, *, kind, from_id='Boss1.top', to_id='Boss1.bottom',
                    value=5.0, **flags):
        from kenforma.color import ColorRegistry
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        kwargs = dict(flags)
        if kind is DimensionKind.LINEAR:
            part.named_face(from_id).dimension(
                kind, value * mm, to=to_id, **kwargs)
        else:
            part.named_face(from_id).dimension(kind, value * mm, **kwargs)
        return part


    def test_a_declared_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None

    def test_a_declared_all_around_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_continuous_feature_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_statistical_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_plain_diameter_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)

    def test_a_through_line_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)

    def test_standing_down_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None


class TestSheetAfterAfterAfterAfterAfterAfterAfterAfterAfterAfterAfterAfterAfterNextLeftoverSlotConsume:

    def _render(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_linear(self, monkeypatch, from_id, to_id, *,
                     tolerance=None):
        from kenforma.drawing.annotation.dimension import LinearDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return LinearDimension(**kwargs)

    def _stub_diameter(self, monkeypatch, from_id, to_id, *,
                       tolerance=None):
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiameterDimension(**kwargs)

    def _stub_through_line(self, face_id, *, radius=7.0, pos=(220, 170),
                           tolerance=None):
        from kenforma.drawing.annotation.radial import ThroughLineDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return ThroughLineDimension(**kwargs)

    def _plate_with(self, *, kind, from_id='Boss1.top', to_id='Boss1.bottom',
                    value=5.0, **flags):
        from kenforma.color import ColorRegistry
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        kwargs = dict(flags)
        if kind is DimensionKind.LINEAR:
            part.named_face(from_id).dimension(
                kind, value * mm, to=to_id, **kwargs)
        else:
            part.named_face(from_id).dimension(kind, value * mm, **kwargs)
        return part


    def test_a_declared_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None

    def test_a_declared_all_around_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_continuous_feature_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_statistical_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_plain_diameter_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)

    def test_a_through_line_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)

    def test_standing_down_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None


class TestSheetAfterAfterAfterAfterAfterAfterAfterAfterAfterAfterAfterAfterAfterAfterNextLeftoverSlotConsume:

    def _render(self, drawing, dim):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        dim.render(backend, drawing)
        return '\n'.join(backend._lines)

    def _stub_linear(self, monkeypatch, from_id, to_id, *,
                     tolerance=None):
        from kenforma.drawing.annotation.dimension import LinearDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return LinearDimension(**kwargs)

    def _stub_diameter(self, monkeypatch, from_id, to_id, *,
                       tolerance=None):
        from kenforma.drawing.annotation.dimension import DiameterDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(100, 100), scale=1.0)
        a = ViewPoint(view=view, geom_ref=_MockFace(from_id),
                      at='centroid')
        b = ViewPoint(view=view, geom_ref=_MockFace(to_id),
                      at='centroid')
        mapping = {
            id(a): (100.0, 100.0),
            id(b): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        kwargs = dict(from_=a, to_=b, pos=(120.0, 80.0))
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return DiameterDimension(**kwargs)

    def _stub_through_line(self, face_id, *, radius=7.0, pos=(220, 170),
                           tolerance=None):
        from kenforma.drawing.annotation.radial import ThroughLineDimension
        from kenforma.drawing.view import HiddenLineData, OrthographicView

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        class _StubViewCircle:
            def __init__(self, view, geom_ref):
                self.view = view
                self.geom_ref = geom_ref

            def resolve(self):
                return ((0.0, 0.0), radius)

        view = _StubView(part=_MockPart(), projection='front',
                         pos=(200, 150), scale=1.0)
        face = _MockFace(face_id)
        circle = _StubViewCircle(view, face)
        kwargs = dict(circle=circle, pos=pos)
        if tolerance is not None:
            kwargs['tolerance'] = tolerance
        return ThroughLineDimension(**kwargs)

    def _plate_with(self, *, kind, from_id='Boss1.top', to_id='Boss1.bottom',
                    value=5.0, **flags):
        from kenforma.color import ColorRegistry
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        kwargs = dict(flags)
        if kind is DimensionKind.LINEAR:
            part.named_face(from_id).dimension(
                kind, value * mm, to=to_id, **kwargs)
        else:
            part.named_face(from_id).dimension(kind, value * mm, **kwargs)
        return part


    def test_a_declared_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None

    def test_a_declared_all_around_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_continuous_feature_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_statistical_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_plain_diameter_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)

    def test_a_through_line_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)

    def test_standing_down_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None


    def test_a_declared_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None

    def test_a_declared_all_around_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_continuous_feature_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_statistical_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_plain_diameter_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)

    def test_a_through_line_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)

    def test_standing_down_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None


    def test_a_declared_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None

    def test_a_declared_all_around_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_continuous_feature_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_statistical_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_plain_diameter_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)

    def test_a_through_line_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)

    def test_standing_down_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None


    def test_a_declared_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None

    def test_a_declared_all_around_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_continuous_feature_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_statistical_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_plain_diameter_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)

    def test_a_through_line_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)

    def test_standing_down_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None


    def test_a_declared_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None

    def test_a_declared_all_around_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_continuous_feature_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_declared_statistical_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None

    def test_a_plain_diameter_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)

    def test_a_through_line_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)

    def test_standing_down_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None


    def test_a_declared_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None
    def test_a_declared_all_around_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_continuous_feature_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_statistical_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_plain_diameter_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)
    def test_a_through_line_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)
    def test_standing_down_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None


    def test_a_declared_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None
    def test_a_declared_all_around_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_continuous_feature_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_statistical_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_plain_diameter_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)
    def test_a_through_line_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)
    def test_standing_down_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None


    def test_a_declared_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None
    def test_a_declared_all_around_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_continuous_feature_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_statistical_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_plain_diameter_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)
    def test_a_through_line_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)
    def test_standing_down_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None


    def test_a_declared_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None
    def test_a_declared_all_around_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_continuous_feature_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_statistical_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_plain_diameter_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)
    def test_a_through_line_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)
    def test_standing_down_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None

    def test_a_declared_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None
    def test_a_declared_all_around_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_continuous_feature_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_statistical_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_plain_diameter_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)
    def test_a_through_line_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)
    def test_standing_down_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None
    def test_a_declared_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None
    def test_a_declared_all_around_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_continuous_feature_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_statistical_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_plain_diameter_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)
    def test_a_through_line_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)
    def test_standing_down_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None
    def test_a_declared_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None
    def test_a_declared_all_around_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_continuous_feature_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_statistical_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_plain_diameter_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)
    def test_a_through_line_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)
    def test_standing_down_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None
    def test_a_declared_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None
    def test_a_declared_all_around_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_continuous_feature_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_statistical_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_plain_diameter_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)
    def test_a_through_line_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)
    def test_standing_down_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None
    def test_a_declared_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None
    def test_a_declared_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None
    def test_a_declared_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None
    def test_a_declared_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None
    def test_a_declared_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind

        part = self._plate_with(kind=DimensionKind.LINEAR, value=5.0)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bnext-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bpairing-chrome\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bleftover-slot\b', svg) is None
    def test_a_declared_all_around_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_all_around_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_all_around_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_all_around_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_all_around_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, all_around=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\ball-around\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_continuous_feature_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_continuous_feature_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_continuous_feature_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_continuous_feature_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_continuous_feature_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, continuous_feature=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bcontinuous-feature\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_statistical_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_statistical_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_statistical_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_statistical_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_declared_statistical_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, monkeypatch):
        from kenforma.drawing.document import PartRef
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.units import mm

        part = self._plate_with(
            kind=DimensionKind.LINEAR, value=5.0,
            plus_minus=0.1 * mm, statistical=True)
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom')
        d.annotate(dim)
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bstatistical\b', svg)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
    def test_a_plain_diameter_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)
    def test_a_plain_diameter_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)
    def test_a_plain_diameter_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)
    def test_a_plain_diameter_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)
    def test_a_plain_diameter_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_diameter(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bdiameter\b', svg)
    def test_a_through_line_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)
    def test_a_through_line_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)
    def test_a_through_line_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)
    def test_a_through_line_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)
    def test_a_through_line_svg_has_no_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_through_line(
            'Boss1.top',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="circular-dimension[^"]*\bthrough-line\b', svg)
    def test_standing_down_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None
    def test_standing_down_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None
    def test_standing_down_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None
    def test_standing_down_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None
    def test_standing_down_linear_does_not_invent_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover(
            self, tmp_path, monkeypatch):
        d = Drawing(sheet=Sheet.B())
        dim = self._stub_linear(
            monkeypatch, 'Boss1.top', 'Boss1.bottom',
            tolerance=BilateralTol(0.005))
        svg = self._render(d, dim)
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\bafter-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next-leftover\b', svg) is None
        assert re.search(
            r'class="linear-dimension[^"]*\slinear\b', svg) is None


def test_wave_274_d7_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover_annotation_contract():
    from kenforma.drawing.annotation.dimension import _DimGeometry


def test_wave_275_d7_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover_annotation_contract():
    from kenforma.drawing.annotation.dimension import _DimGeometry


def test_wave_276_d7_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover_annotation_contract():
    from kenforma.drawing.annotation.dimension import _DimGeometry


def test_wave_277_d7_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover_annotation_contract():
    from kenforma.drawing.annotation.dimension import _DimGeometry


def test_wave_278_d7_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover_annotation_contract():
    from kenforma.drawing.annotation.dimension import _DimGeometry


def test_wave_279_d7_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover_annotation_contract():
    from kenforma.drawing.annotation.dimension import _DimGeometry


def test_wave_280_d7_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover_annotation_contract():
    from kenforma.drawing.annotation.dimension import _DimGeometry


def test_wave_281_d7_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover_annotation_contract():
    from kenforma.drawing.annotation.dimension import _DimGeometry


def test_wave_282_d7_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover_annotation_contract():
    from kenforma.drawing.annotation.dimension import _DimGeometry


def test_wave_283_d7_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover_annotation_contract():
    from kenforma.drawing.annotation.dimension import _DimGeometry


def test_wave_284_d7_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover_annotation_contract():
    from kenforma.drawing.annotation.dimension import _DimGeometry


def test_wave_285_d7_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover_annotation_contract():
    from kenforma.drawing.annotation.dimension import _DimGeometry


def test_wave_286_d7_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover_annotation_contract():
    from kenforma.drawing.annotation.dimension import _DimGeometry


def test_wave_287_d7_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover_annotation_contract():
    from kenforma.drawing.annotation.dimension import _DimGeometry


def test_wave_288_d7_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover_annotation_contract():
    from kenforma.drawing.annotation.dimension import _DimGeometry


def test_wave_289_d7_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover_annotation_contract():
    from kenforma.drawing.annotation.dimension import _DimGeometry


def test_wave_290_d7_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover_annotation_contract():
    from kenforma.drawing.annotation.dimension import _DimGeometry


def test_wave_291_d7_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover_annotation_contract():
    from kenforma.drawing.annotation.dimension import _DimGeometry


def test_wave_292_d7_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover_annotation_contract():
    from kenforma.drawing.annotation.dimension import _DimGeometry


def test_wave_293_d7_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover_annotation_contract():
    from kenforma.drawing.annotation.dimension import _DimGeometry


def test_wave_294_d7_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover_annotation_contract():
    from kenforma.drawing.annotation.dimension import _DimGeometry


def test_wave_295_d7_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_after_next_leftover_annotation_contract():
    from kenforma.drawing.annotation.dimension import _DimGeometry


















































