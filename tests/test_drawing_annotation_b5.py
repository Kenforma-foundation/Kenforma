"""
tests/test_drawing_annotation_b5.py
====================================
Tests for the three B5 dimension types: ``AngularDimension``,
``OrdinateDimension``, ``BaselineDimension``.

All pure-Python. Render tests use a stub `_view_point_to_sheet` patch
to bypass OCC's HLR pipeline, the same trick that B4's render tests
used. The three classes share validation + tolerance behaviour so
their attribute-model tests share a parametrize.
"""

from __future__ import annotations

import math
from unittest import mock

import pytest

from kenforma.drawing.annotation import (
    AngularDimension,
    OrdinateDimension,
    BaselineDimension,
    BilateralTol,
    LimitTol,
)
from kenforma.drawing.annotation._symbols import (
    DEGREE_SYMBOL,
    glyph_for,
)
from kenforma.drawing.view import OrthographicView, ViewPoint, HiddenLineData


# ── Fakes ─────────────────────────────────────────────────────────────────────

class _FakePart:
    def __init__(self, name='fake'):
        self.name = name

    def named_faces(self):
        return []


class _StubDrawing:
    default_tolerance = BilateralTol(0.005)


class _StubView(OrthographicView):
    """Pre-populated bbox so the render path doesn't bail."""
    def __post_init__(self):
        super().__post_init__()
        data = HiddenLineData()
        data.bbox = (-10.0, -10.0, 10.0, 10.0)
        self._hidden_line_data = data


def _make_viewpoint_returning(sheet_x: float, sheet_y: float):
    """Build a ViewPoint that resolves to a known sheet position.

    The render code calls ``_view_point_to_sheet(vp)`` which in turn
    resolves the view-frame point then transforms to sheet mm. For
    tests we patch ``_view_point_to_sheet`` directly via a per-call
    side-effect mapping.
    """
    view = _StubView(part=_FakePart(), projection='front',
                     pos=(0, 0), scale=1.0)
    # ViewPoint is frozen; we wrap with the canned values.
    return ViewPoint(view=view, geom_ref=object(), at='centroid'), (sheet_x, sheet_y)


def _patch_view_point_to_sheet(monkeypatch, mapping):
    """Patch ``_view_point_to_sheet`` so every ViewPoint in the test
    resolves to its canned sheet coordinates.

    ``mapping`` is a dict of id(viewpoint) → (sheet_x, sheet_y).
    """
    def fake(vp):
        return mapping[id(vp)]
    import kenforma.drawing.annotation.dimension as dim_mod
    monkeypatch.setattr(dim_mod, '_view_point_to_sheet', fake)


def _render(dim) -> str:
    from kenforma.drawing.backend.svg import SVGBackend
    backend = SVGBackend()
    backend._sheet_height_mm = 297.0
    dim.render(backend, _StubDrawing())
    return '\n'.join(backend._lines)


# ── DEGREE_SYMBOL registry ────────────────────────────────────────────────────

class TestDegreeSymbol:

    def test_svg_unicode(self):
        assert DEGREE_SYMBOL['svg'] == '\u00B0'

    def test_latex_math_mode(self):
        # Math-mode superscript circle — render in $...$ or \(...\).
        assert DEGREE_SYMBOL['latex'] == r'^{\circ}'

    def test_glyph_for(self):
        assert glyph_for(DEGREE_SYMBOL, 'svg') == '°'


# ── AngularDimension construction + validation ────────────────────────────────

class TestAngularConstruction:

    def _vp(self):
        v = _StubView(part=_FakePart(), projection='front')
        return ViewPoint(view=v, geom_ref=object(), at='centroid')

    def test_minimal_construction(self):
        d = AngularDimension(
            vertex=self._vp(), from_=self._vp(), to_=self._vp(),
            pos=(50, 50),
        )
        assert d.precision == 1
        assert d.tolerance is None
        assert d.pos == (50, 50)

    def test_vertex_required(self):
        with pytest.raises(ValueError, match='vertex'):
            AngularDimension(from_=self._vp(), to_=self._vp(), pos=(0, 0))

    def test_from_required(self):
        with pytest.raises(ValueError, match='from_'):
            AngularDimension(vertex=self._vp(), to_=self._vp(), pos=(0, 0))

    def test_to_required(self):
        with pytest.raises(ValueError, match='to_'):
            AngularDimension(vertex=self._vp(), from_=self._vp(), pos=(0, 0))

    def test_negative_precision_rejected(self):
        with pytest.raises(ValueError, match='precision must be >= 0'):
            AngularDimension(
                vertex=self._vp(), from_=self._vp(), to_=self._vp(),
                pos=(0, 0), precision=-1,
            )

    def test_uses_default_tolerance(self):
        d = AngularDimension(
            vertex=self._vp(), from_=self._vp(), to_=self._vp(),
            pos=(0, 0),
        )
        assert d.uses_default_tolerance() is False

    def test_explicit_tolerance(self):
        d = AngularDimension(
            vertex=self._vp(), from_=self._vp(), to_=self._vp(),
            pos=(0, 0), tolerance=BilateralTol(0.5),
        )
        assert d.uses_default_tolerance() is False


# ── AngularDimension SVG render ───────────────────────────────────────────────

class TestAngularRender:

    def _setup(self, monkeypatch, vertex=(100, 100), from_pt=(120, 100),
               to_pt=(100, 120), pos=(130, 130), **kw):
        v = _StubView(part=_FakePart(), projection='front')
        vertex_vp = ViewPoint(view=v, geom_ref=object(), at='centroid')
        from_vp   = ViewPoint(view=v, geom_ref=object(), at='centroid')
        to_vp     = ViewPoint(view=v, geom_ref=object(), at='centroid')
        mapping = {
            id(vertex_vp): vertex,
            id(from_vp):   from_pt,
            id(to_vp):     to_pt,
        }
        _patch_view_point_to_sheet(monkeypatch, mapping)
        return AngularDimension(
            vertex=vertex_vp, from_=from_vp, to_=to_vp, pos=pos, **kw,
        )

    def test_emits_angular_dimension_group(self, monkeypatch):
        dim = self._setup(monkeypatch)
        out = _render(dim)
        assert 'class="angular-dimension' in out

    def test_emits_arc_path(self, monkeypatch):
        dim = self._setup(monkeypatch)
        out = _render(dim)
        # SVG arc path uses the 'A' command.
        assert '<path d="M ' in out and ' A ' in out

    def test_emits_arrowheads(self, monkeypatch):
        dim = self._setup(monkeypatch)
        out = _render(dim)
        # Two arrowheads, each a <polygon>.
        assert out.count('<polygon ') == 2

    def test_right_angle_renders_90(self, monkeypatch):
        # vertex (100, 100), from_ along +X (120, 100), to_ along +Y
        # (100, 120). Angle = 90°.
        dim = self._setup(monkeypatch,
                          vertex=(100, 100),
                          from_pt=(120, 100),
                          to_pt=(100, 120),
                          pos=(130, 130),
                          precision=1)
        out = _render(dim)
        assert '90.0°' in out or '90.0&#176;' in out

    def test_45_deg_renders_correctly(self, monkeypatch):
        # vertex (100, 100), from_ along +X, to_ at (120, 120) — 45°.
        dim = self._setup(monkeypatch,
                          vertex=(100, 100),
                          from_pt=(120, 100),
                          to_pt=(120, 120),
                          pos=(130, 110),
                          precision=1)
        out = _render(dim)
        assert '45.0°' in out or '45.0&#176;' in out

    def test_precision_0_no_decimal(self, monkeypatch):
        dim = self._setup(monkeypatch,
                          vertex=(100, 100), from_pt=(120, 100),
                          to_pt=(100, 120), pos=(130, 130),
                          precision=0)
        out = _render(dim)
        # Should be "90°" with no decimal.
        assert '>90°' in out or '>90&#176;' in out

    def test_extension_lines_present(self, monkeypatch):
        dim = self._setup(monkeypatch)
        out = _render(dim)
        # Two extension lines, each a <line>.
        assert out.count('<line ') >= 2

    def test_tolerance_renders(self, monkeypatch):
        dim = self._setup(monkeypatch,
                          tolerance=BilateralTol(0.5))
        out = _render(dim)
        assert '±0.5' in out or '&#177;0.5' in out

    def test_zero_radius_pos_bails(self, monkeypatch):
        # pos coincident with vertex → no defined arc radius.
        dim = self._setup(monkeypatch,
                          vertex=(100, 100), pos=(100, 100))
        out = _render(dim)
        # Render skipped — no group output.
        assert 'class="angular-dimension"' not in out

    def test_degenerate_ray_bails(self, monkeypatch):
        # from_ coincident with vertex.
        dim = self._setup(monkeypatch,
                          vertex=(100, 100), from_pt=(100, 100),
                          to_pt=(100, 120))
        out = _render(dim)
        assert 'class="angular-dimension"' not in out


# ── OrdinateDimension construction + validation ───────────────────────────────

class TestOrdinateConstruction:

    def _vp(self):
        v = _StubView(part=_FakePart(), projection='front')
        return ViewPoint(view=v, geom_ref=object(), at='centroid')

    def test_minimal_construction(self):
        d = OrdinateDimension(
            origin=self._vp(), feature=self._vp(), axis='x',
        )
        assert d.axis == 'x'
        assert d.pos is None
        assert d.precision == 3

    def test_origin_required(self):
        with pytest.raises(ValueError, match='origin'):
            OrdinateDimension(feature=self._vp())

    def test_feature_required(self):
        with pytest.raises(ValueError, match='feature'):
            OrdinateDimension(origin=self._vp())

    def test_axis_validation(self):
        with pytest.raises(ValueError, match='axis must be'):
            OrdinateDimension(
                origin=self._vp(), feature=self._vp(), axis='z',
            )

    def test_axis_y_accepted(self):
        d = OrdinateDimension(
            origin=self._vp(), feature=self._vp(), axis='y',
        )
        assert d.axis == 'y'

    def test_uses_default_tolerance(self):
        d = OrdinateDimension(
            origin=self._vp(), feature=self._vp(),
        )
        assert d.uses_default_tolerance() is True


class TestOrdinateRender:

    def _setup(self, monkeypatch, origin=(100, 100),
               feature=(150, 100), axis='x', **kw):
        v = _StubView(part=_FakePart(), projection='front')
        origin_vp  = ViewPoint(view=v, geom_ref=object(), at='centroid')
        feature_vp = ViewPoint(view=v, geom_ref=object(), at='centroid')
        mapping = {
            id(origin_vp):  origin,
            id(feature_vp): feature,
        }
        _patch_view_point_to_sheet(monkeypatch, mapping)
        return OrdinateDimension(
            origin=origin_vp, feature=feature_vp, axis=axis, **kw,
        )

    def test_emits_ordinate_dimension_group(self, monkeypatch):
        dim = self._setup(monkeypatch)
        out = _render(dim)
        assert 'class="ordinate-dimension' in out

    def test_emits_leader_line(self, monkeypatch):
        dim = self._setup(monkeypatch)
        out = _render(dim)
        assert '<line ' in out

    def test_no_arrowheads(self, monkeypatch):
        # Ordinate dimensions don't have arrowheads.
        dim = self._setup(monkeypatch)
        out = _render(dim)
        assert '<polygon ' not in out

    def test_value_is_absolute_distance(self, monkeypatch):
        # Origin (100, 100), feature (150, 100), axis x → 50.
        dim = self._setup(monkeypatch,
                          origin=(100, 100),
                          feature=(150, 100),
                          axis='x',
                          precision=3,
                          tolerance=BilateralTol(0.025))
        out = _render(dim)
        assert '50.000' in out

    def test_value_is_absolute_even_for_negative_offset(self, monkeypatch):
        # Per Y14.5 §1.8.16.2 ordinate values are always positive.
        # Origin (150, 100), feature (100, 100), axis x → |feature - origin| = 50.
        dim = self._setup(monkeypatch,
                          origin=(150, 100),
                          feature=(100, 100),
                          axis='x',
                          precision=3,
                          tolerance=BilateralTol(0.025))
        out = _render(dim)
        assert '50.000' in out
        assert '-50' not in out

    def test_y_axis_measurement(self, monkeypatch):
        # Origin (100, 100), feature (100, 175), axis y → 75.
        dim = self._setup(monkeypatch,
                          origin=(100, 100),
                          feature=(100, 175),
                          axis='y',
                          precision=2,
                          tolerance=BilateralTol(0.025))
        out = _render(dim)
        assert '75.00' in out


# ── BaselineDimension construction + validation ───────────────────────────────

class TestBaselineConstruction:

    def _vp(self):
        v = _StubView(part=_FakePart(), projection='front')
        return ViewPoint(view=v, geom_ref=object(), at='centroid')

    def test_minimal_construction(self):
        d = BaselineDimension(
            origin=self._vp(), feature=self._vp(), axis='x',
        )
        assert d.level == 0
        assert d.base_offset == 15.0

    def test_explicit_level_and_offset(self):
        d = BaselineDimension(
            origin=self._vp(), feature=self._vp(), axis='x',
            level=2, base_offset=20.0,
        )
        assert d.level == 2
        assert d.base_offset == 20.0

    def test_negative_level_rejected(self):
        with pytest.raises(ValueError, match='level must be >= 0'):
            BaselineDimension(
                origin=self._vp(), feature=self._vp(), axis='x',
                level=-1,
            )

    def test_axis_validation(self):
        with pytest.raises(ValueError, match='axis must be'):
            BaselineDimension(
                origin=self._vp(), feature=self._vp(), axis='z',
            )


class TestBaselineRender:

    def _setup(self, monkeypatch, origin=(100, 100),
               feature=(150, 100), axis='x', **kw):
        v = _StubView(part=_FakePart(), projection='front')
        origin_vp  = ViewPoint(view=v, geom_ref=object(), at='centroid')
        feature_vp = ViewPoint(view=v, geom_ref=object(), at='centroid')
        mapping = {
            id(origin_vp):  origin,
            id(feature_vp): feature,
        }
        _patch_view_point_to_sheet(monkeypatch, mapping)
        return BaselineDimension(
            origin=origin_vp, feature=feature_vp, axis=axis, **kw,
        )

    def test_emits_baseline_dimension_group(self, monkeypatch):
        dim = self._setup(monkeypatch)
        out = _render(dim)
        assert 'class="baseline-dimension' in out

    def test_emits_two_extension_lines(self, monkeypatch):
        dim = self._setup(monkeypatch)
        out = _render(dim)
        # Two extension lines + one dimension line = 3 <line> total.
        assert out.count('<line ') >= 3

    def test_emits_two_arrowheads(self, monkeypatch):
        dim = self._setup(monkeypatch)
        out = _render(dim)
        assert out.count('<polygon ') == 2

    def test_level_changes_dimension_line_offset(self, monkeypatch):
        # Same origin and feature, different level → different y on
        # the dimension line.
        from kenforma.drawing.backend._styles import BASELINE_LEVEL_STEP_MM
        dim0 = self._setup(monkeypatch,
                           origin=(100, 100), feature=(150, 100),
                           axis='x', level=0)
        out0 = _render(dim0)
        # Re-setup for level 2 (monkeypatch is fresh per test invocation,
        # so we need to redo it).
        dim2 = self._setup(monkeypatch,
                           origin=(100, 100), feature=(150, 100),
                           axis='x', level=2)
        out2 = _render(dim2)
        # The dimension lines are at different y values; the outputs
        # should differ.
        assert out0 != out2

    def test_value_is_absolute_distance(self, monkeypatch):
        dim = self._setup(monkeypatch,
                          origin=(100, 100), feature=(150, 100),
                          axis='x', precision=3,
                          tolerance=BilateralTol(0.025))
        out = _render(dim)
        assert '50.000' in out


# ── Exports ───────────────────────────────────────────────────────────────────

class TestExports:

    def test_angular_in_package(self):
        from kenforma.drawing.annotation import AngularDimension as A
        assert A is AngularDimension

    def test_ordinate_in_package(self):
        from kenforma.drawing.annotation import OrdinateDimension as O
        assert O is OrdinateDimension

    def test_baseline_in_package(self):
        from kenforma.drawing.annotation import BaselineDimension as B
        assert B is BaselineDimension
