"""Tests for the polygon validator (Tier 2.2)."""

from __future__ import annotations

import math

import pytest

from kenforma.polygon_validation import (
    validate_polyline,
    PolylineValidationResult,
    _segments_intersect,
    _signed_area_2x,
    _dist_sq,
)


# ── Result class basics ───────────────────────────────────────────────────────

class TestResultClass:
    def test_empty_is_ok(self):
        r = PolylineValidationResult()
        assert r.ok is True
        assert r.errors == []
        assert r.warnings == []

    def test_error_makes_not_ok(self):
        r = PolylineValidationResult()
        r.errors.append("bad")
        assert r.ok is False

    def test_warning_does_not_break_ok(self):
        r = PolylineValidationResult()
        r.warnings.append("just a note")
        assert r.ok is True


# ── Geometry helpers ──────────────────────────────────────────────────────────

class TestSegmentIntersection:
    def test_crossing_x_segments(self):
        # Standard X-cross
        assert _segments_intersect(
            (0, 0), (1, 1), (0, 1), (1, 0)
        ) is True

    def test_disjoint_segments(self):
        assert _segments_intersect(
            (0, 0), (1, 0), (0, 1), (1, 1)
        ) is False

    def test_collinear_overlap(self):
        # Two collinear segments with shared interior — flagged as intersection
        assert _segments_intersect(
            (0, 0), (2, 0), (1, 0), (3, 0)
        ) is True

    def test_t_intersection_when_shared_endpoint(self):
        # If we tell the helper these share an endpoint, the touch at
        # the shared point is not flagged.
        assert _segments_intersect(
            (0, 0), (1, 0), (1, 0), (1, 1),
            shared_endpoint=True
        ) is False


class TestSignedArea:
    def test_ccw_square_positive(self):
        sq = [(0, 0), (1, 0), (1, 1), (0, 1)]
        assert _signed_area_2x(sq) > 0

    def test_cw_square_negative(self):
        sq = [(0, 0), (0, 1), (1, 1), (1, 0)]
        assert _signed_area_2x(sq) < 0

    def test_collinear_points_zero(self):
        line = [(0, 0), (1, 0), (2, 0)]
        assert _signed_area_2x(line) == 0.0

    def test_fewer_than_3_points_zero(self):
        assert _signed_area_2x([(0, 0)]) == 0.0
        assert _signed_area_2x([(0, 0), (1, 0)]) == 0.0


# ── validate_polyline: error cases ────────────────────────────────────────────

class TestValidateErrors:
    def test_too_few_points(self):
        r = validate_polyline([(0, 0), (1, 0)], name='short')
        assert not r.ok
        assert any('at least 3' in e for e in r.errors)

    def test_empty(self):
        r = validate_polyline([], name='empty')
        assert not r.ok

    def test_zero_area_collinear(self):
        # Three points on the X-axis — zero area
        r = validate_polyline(
            [(0, 0), (1, 0), (2, 0)],
            name='collinear',
        )
        assert not r.ok
        assert any('zero' in e.lower() and 'area' in e.lower()
                   for e in r.errors)


# ── validate_polyline: warning cases ──────────────────────────────────────────

class TestValidateWarnings:
    def test_clean_square_has_no_warnings(self):
        r = validate_polyline(
            [(0, 0), (1, 0), (1, 1), (0, 1)],
            name='square',
        )
        assert r.ok
        assert r.warnings == []

    def test_explicit_closing_point(self):
        # Square that ends where it starts — kenforma auto-closes,
        # so the trailing duplicate is wrong.
        r = validate_polyline(
            [(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)],
            name='closed_square',
        )
        assert r.ok                   # warning, not error
        assert any('starts and ends' in w for w in r.warnings)

    def test_consecutive_duplicate(self):
        # Point 1 is duplicated
        r = validate_polyline(
            [(0, 0), (1, 0), (1, 0), (1, 1), (0, 1)],
            name='dup',
        )
        # Has duplicate but still 4 distinct vertices: valid + warned
        assert any('duplicate' in w for w in r.warnings)

    def test_multiple_duplicates(self):
        r = validate_polyline(
            [(0, 0), (0, 0), (1, 0), (1, 1), (1, 1), (0, 1)],
            name='dups',
        )
        assert any('duplicate' in w for w in r.warnings)

    def test_self_intersection_hourglass(self):
        # Classic hourglass — two triangles meeting at a point
        r = validate_polyline(
            [(0, 0), (1, 0), (0, 1), (1, 1)],
            name='hourglass',
        )
        assert r.ok                   # warning, not error
        assert any('self-intersect' in w for w in r.warnings)

    def test_simple_concave_shape_clean(self):
        # L-shape — concave but well-formed
        r = validate_polyline(
            [(0, 0), (2, 0), (2, 1), (1, 1), (1, 2), (0, 2)],
            name='L_shape',
        )
        assert r.ok
        assert r.warnings == []

    def test_high_resolution_circle_clean(self):
        # 144 points on a circle of radius 1 — typical sketch resolution
        n = 144
        pts = [(math.cos(2 * math.pi * i / n),
                math.sin(2 * math.pi * i / n)) for i in range(n)]
        r = validate_polyline(pts, name='circle')
        assert r.ok
        assert r.warnings == []


# ── Integration via SketchPolyline construction ───────────────────────────────

class TestSketchPolylineIntegration:
    """Verify the validator is wired up on actual SketchPolyline construction."""

    def _make_polyline(self, pts_si: list, name: str = 'pl'):
        from kenforma.sketch._entities_curve import SketchPolyline
        from kenforma.units import UnitSystem
        from kenforma.color import ColorRegistry
        units = UnitSystem('inch', 'degree')
        return SketchPolyline(pts_si, name=name,
                               registry=ColorRegistry(), units=units)

    def test_valid_polyline_constructs_no_warnings(self):
        pl = self._make_polyline([(0, 0), (1, 0), (1, 1), (0, 1)])
        assert pl.validation_warnings == []

    def test_invalid_raises_value_error(self):
        with pytest.raises(ValueError, match='at least 3'):
            self._make_polyline([(0, 0), (1, 1)])

    def test_self_intersecting_warns_not_raises(self):
        pl = self._make_polyline(
            [(0, 0), (1, 0), (0, 1), (1, 1)],
            name='hourglass',
        )
        # Constructed successfully, but with a warning attached
        assert len(pl.validation_warnings) == 1
        assert 'self-intersect' in pl.validation_warnings[0]

    def test_explicit_close_warns(self):
        pl = self._make_polyline(
            [(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)],
            name='explicit_close',
        )
        # The closing duplicate produces 5 points; warning emitted
        assert any('starts and ends' in w for w in pl.validation_warnings)
