"""
tests/test_drawing_disk_containment.py
=====================================
Item 16 — ``_ring_contains_disk`` must prove the closed disk sits in
the ring, not sample a 64-gon on a shrunken radius.

A narrow concave notch between neighboring sample angles used to
return True (crop-in-hole, hatch dropped) while the disk still
covered surviving material. Centre-in plus min distance to every
ring edge ≥ radius is the proof. Closed tangency is containment; a
representable poke is not.

No OCC. Geometry is pinned independently of the new helper: the
notch is built from the 64-gon angles main sampled, not from
``_circle_polygon``. ``tests/test_section_hatch_missing_hlr.py`` is
not edited (#3766).
"""

from __future__ import annotations

import inspect
import math

import pytest

from kenforma.drawing import __all__ as drawing_all
from kenforma.drawing.view import __all__ as drawing_view_all
from kenforma.drawing.view._hatching import polygon_area
from kenforma.drawing.view.break_crop import (
    _ring_contains,
    _ring_contains_disk,
    _point_on_or_in_ring,
    transform_regions,
    validate_crop,
)


# Main sampled a 64-gon (``_CIRCLE_SAMPLES``). Neighboring sample
# angles 0 and 2π/64; the notch sits on the bisector π/64, narrower
# than that gap, with the floor inside the unit disk.
_OLD_N = 64
_OLD_SHRINK = 1e-6
_NOTCH_THETA = math.pi / 64.0
_NOTCH_HALF_W = 0.01
_NOTCH_FLOOR = 0.8
_SQUARE_HALF = 2.0
_DISK_R = 1.0

# Relative poke used as a just-outside / just-inside offset. 64 ulps
# of the coordinate/radius unit is the helper's rounding budget;
# 1e-12 · radius is ~70× that budget at 1e-9, 1 and 1e9 when the
# fixture is origin-centered or translated by a few radii. A poke
# smaller than ~64 ulps of the coordinates is not a representable
# clearance test (float64 cannot tell it from tangency).
_POKE_REL = 1e-12
_SCALES = (1e-9, 1.0, 1e9)


def _rotate(point, theta):
    c, s = math.cos(theta), math.sin(theta)
    x, y = point
    return (c * x - s * y, s * x + c * y)


def _map_pt(point, dx, dy, scale):
    return (dx + scale * point[0], dy + scale * point[1])


def _map_ring(ring, dx=0.0, dy=0.0, scale=1.0):
    return [_map_pt(p, dx, dy, scale) for p in ring]


def _close_ring(ring, mode):
    opened = list(ring)
    if mode == 'open':
        return opened
    closed = opened + [opened[0]]
    if mode == 'closed_twice':
        return closed + [opened[0]]
    return closed


def _oriented(ring, reverse):
    return list(reversed(ring)) if reverse else list(ring)


def _notched_square_local():
    """Unit notched square, notch along +X, floor inside the unit disk."""
    h, w, f = _SQUARE_HALF, _NOTCH_HALF_W, _NOTCH_FLOOR
    return [
        (-h, -h),
        (h, -h),
        (h, -w),
        (f, -w),
        (f, w),
        (h, w),
        (h, h),
        (-h, h),
    ]


def _notched_square(*, reverse=False, mode='open', dx=0.0, dy=0.0, scale=1.0):
    local = [_rotate(p, _NOTCH_THETA) for p in _notched_square_local()]
    return _map_ring(_oriented(_close_ring(local, mode), reverse), dx, dy, scale)


def _square(half=_SQUARE_HALF, *, reverse=False, mode='open',
            dx=0.0, dy=0.0, scale=1.0):
    local = [(-half, -half), (half, -half), (half, half), (-half, half)]
    return _map_ring(_oriented(_close_ring(local, mode), reverse), dx, dy, scale)


def _vertex_tangent_local():
    """Square whose V-notch tip sits on the unit circle at (1, 0)."""
    return [
        (-2.0, -2.0),
        (2.0, -2.0),
        (2.0, -0.5),
        (1.0, 0.0),
        (2.0, 0.5),
        (2.0, 2.0),
        (-2.0, 2.0),
    ]


def _vertex_tangent(*, reverse=False, mode='open', dx=0.0, dy=0.0,
                    scale=1.0, tip_x=1.0):
    local = list(_vertex_tangent_local())
    local[3] = (tip_x, 0.0)
    return _map_ring(_oriented(_close_ring(local, mode), reverse), dx, dy, scale)


def _sampled_ring_contains_disk(ring, center, radius, n=_OLD_N,
                                shrink=_OLD_SHRINK) -> bool:
    """Main's pre-item-16 helper: centre-in plus 64 perimeter samples."""
    if radius <= 0 or not _ring_contains(ring, center):
        return False
    cx, cy = float(center[0]), float(center[1])
    rr = radius * (1.0 - shrink)
    for i in range(n):
        ang = 2.0 * math.pi * i / n
        pt = (cx + rr * math.cos(ang), cy + rr * math.sin(ang))
        if not _ring_contains(ring, pt):
            return False
    return True


def _offsets(scale):
    """Translations that stay in the fixture's binade (a few radii)."""
    return ((0.0, 0.0), (3.0 * scale, -2.0 * scale))


def _poke(scale):
    return _POKE_REL * scale * _DISK_R


def _center(dx, dy):
    return (dx, dy)


def _crop_circle(center, radius):
    return validate_crop(circle=(center, radius))


def _cropped(outer, holes, center, radius):
    return transform_regions(
        [(outer, holes)], (), _crop_circle(center, radius),
        scale=1.0, cut_marks=(),
    )


def _net_area(regions) -> float:
    total = 0.0
    for outer, holes in regions:
        total += abs(polygon_area(outer))
        for hole in holes:
            total -= abs(polygon_area(hole))
    return total


def _in_material(regions, point) -> bool:
    for outer, holes in regions:
        if not _point_on_or_in_ring(outer, point):
            continue
        if any(_point_on_or_in_ring(hole, point) for hole in holes):
            continue
        return True
    return False


def _peninsula_point(dx=0.0, dy=0.0, scale=1.0, radius=0.9):
    local = _rotate((radius, 0.0), _NOTCH_THETA)
    return _map_pt(local, dx, dy, scale)


# ── Contract ──────────────────────────────────────────────────────────────────

class TestNoPublicApiChange:
    """The helper stays private; its signature is unchanged."""

    def test_signature_is_ring_center_radius(self):
        assert tuple(inspect.signature(_ring_contains_disk).parameters) == (
            'ring', 'center', 'radius',
        )

    def test_not_exported_from_drawing_packages(self):
        assert '_ring_contains_disk' not in drawing_all
        assert '_ring_contains_disk' not in drawing_view_all

    def test_helper_does_not_sample_or_shrink_the_circle(self):
        src = inspect.getsource(_ring_contains_disk)
        assert '_circle_polygon' not in src
        assert '1e-6' not in src


# ── Adversarial notch between 64-gon samples ──────────────────────────────────

class TestNarrowNotchBetweenSampleAngles:
    """A peninsula strictly between sample 0 and sample 1 of the 64-gon."""

    def test_fixture_sits_between_neighboring_sample_angles(self):
        gap = 2.0 * math.pi / _OLD_N
        assert _NOTCH_THETA == pytest.approx(0.5 * gap)
        # Rectangular half-width 0.01 at r=1 is ~0.01 rad, < half the gap.
        assert math.atan(_NOTCH_HALF_W / _DISK_R) < 0.5 * gap
        assert _NOTCH_FLOOR < _DISK_R < _SQUARE_HALF

    def test_old_sampler_returns_the_false_positive(self):
        ring = _notched_square()
        center, radius = (0.0, 0.0), _DISK_R
        assert _ring_contains(ring, center) is True
        # Neighboring 64-gon samples (and the shrunken copies) miss the
        # notch; the old helper therefore claims containment.
        assert _sampled_ring_contains_disk(ring, center, radius) is True
        # A sample placed on the bisector would have caught it.
        mid = (
            radius * (1.0 - _OLD_SHRINK) * math.cos(_NOTCH_THETA),
            radius * (1.0 - _OLD_SHRINK) * math.sin(_NOTCH_THETA),
        )
        assert _ring_contains(ring, mid) is False

    def test_proof_rejects_the_notch(self):
        assert _ring_contains_disk(_notched_square(), (0.0, 0.0), _DISK_R) is False

    @pytest.mark.parametrize('scale', _SCALES)
    @pytest.mark.parametrize('offset', [0, 1])
    @pytest.mark.parametrize('mode', ['open', 'closed', 'closed_twice'])
    @pytest.mark.parametrize('reverse', [False, True])
    def test_scaled_translated_winding(self, scale, offset, mode, reverse):
        dx, dy = _offsets(scale)[offset]
        ring = _notched_square(
            reverse=reverse, mode=mode, dx=dx, dy=dy, scale=scale)
        assert _ring_contains_disk(
            ring, _center(dx, dy), scale * _DISK_R) is False


# ── Tangency budget ───────────────────────────────────────────────────────────

class TestTangentDiskBudget:
    """Closed tangency is in; a representable poke is out."""

    @pytest.mark.parametrize('scale', _SCALES)
    @pytest.mark.parametrize('dx_dy', [0, 1])
    def test_square_edge_tangency(self, scale, dx_dy):
        dx, dy = _offsets(scale)[dx_dy]
        ring = _square(1.0, dx=dx, dy=dy, scale=scale)
        center = _center(dx, dy)
        r = scale * _DISK_R
        poke = _poke(scale)
        assert _ring_contains_disk(ring, center, r) is True
        assert _ring_contains_disk(ring, center, r - poke) is True
        assert _ring_contains_disk(ring, center, r + poke) is False

    @pytest.mark.parametrize('scale', _SCALES)
    def test_vertex_and_concave_notch_tangency(self, scale):
        dx, dy = 0.0, 0.0
        center = _center(dx, dy)
        r = scale * _DISK_R
        poke = _poke(scale)
        tangent = _vertex_tangent(dx=dx, dy=dy, scale=scale, tip_x=1.0)
        poked = _vertex_tangent(
            dx=dx, dy=dy, scale=scale, tip_x=1.0 - _POKE_REL)
        cleared = _vertex_tangent(
            dx=dx, dy=dy, scale=scale, tip_x=1.0 + _POKE_REL)
        assert _ring_contains_disk(tangent, center, r) is True
        assert _ring_contains_disk(poked, center, r) is False
        assert _ring_contains_disk(cleared, center, r) is True
        # Just-larger disk on the tangent notch is also a poke.
        assert _ring_contains_disk(tangent, center, r + poke) is False
        assert _ring_contains_disk(tangent, center, r - poke) is True

    def test_ordinary_sheet_offset_at_unit_scale(self):
        dx, dy = 100.0, -40.0
        ring = _square(1.0, dx=dx, dy=dy, scale=1.0)
        center = _center(dx, dy)
        poke = _poke(1.0)
        assert _ring_contains_disk(ring, center, 1.0) is True
        assert _ring_contains_disk(ring, center, 1.0 + poke) is False

    def test_radius_shrink_false_positive_of_the_old_sampler(self):
        # Square [-1,1]; disk slightly larger than 1. The old helper
        # sampled radius*(1-1e-6), which pulls a 1+5e-7 disk back inside.
        ring = _square(1.0)
        radius = 1.0 + 5.0e-7
        assert _sampled_ring_contains_disk(ring, (0.0, 0.0), radius) is True
        assert _ring_contains_disk(ring, (0.0, 0.0), radius) is False


# ── Holes, enclosure, winding ─────────────────────────────────────────────────

class TestHoleAndEnclosure:
    """A hole inside the disk does not contain it; a real enclosure does."""

    @pytest.mark.parametrize('scale', _SCALES)
    @pytest.mark.parametrize('dx_dy', [0, 1])
    @pytest.mark.parametrize('reverse', [False, True])
    def test_centered_small_square_hole_is_not_containment(
            self, scale, dx_dy, reverse):
        dx, dy = _offsets(scale)[dx_dy]
        hole = _square(0.2, reverse=reverse, dx=dx, dy=dy, scale=scale)
        assert _ring_contains_disk(
            hole, _center(dx, dy), scale * _DISK_R) is False

    @pytest.mark.parametrize('scale', _SCALES)
    def test_offset_hole_wholly_inside_the_disk(self, scale):
        hole = _square(0.1, dx=0.4 * scale, dy=0.0, scale=scale)
        assert _ring_contains_disk(hole, (0.0, 0.0), scale * _DISK_R) is False

    @pytest.mark.parametrize('scale', _SCALES)
    @pytest.mark.parametrize('dx_dy', [0, 1])
    @pytest.mark.parametrize('mode', ['open', 'closed', 'closed_twice'])
    @pytest.mark.parametrize('reverse', [False, True])
    def test_enclosing_square_contains_the_disk(
            self, scale, dx_dy, mode, reverse):
        dx, dy = _offsets(scale)[dx_dy]
        ring = _square(
            _SQUARE_HALF, reverse=reverse, mode=mode,
            dx=dx, dy=dy, scale=scale)
        assert _ring_contains_disk(
            ring, _center(dx, dy), scale * _DISK_R) is True


# ── Degenerate / nonfinite / zero-length ──────────────────────────────────────

class TestDegenerateAndNonfinite:
    """Unproved input is False. Zero-length extras on a valid ring are not."""

    def test_nonpositive_radius_is_false(self):
        ring = _square(2.0)
        assert _ring_contains_disk(ring, (0.0, 0.0), 0.0) is False
        assert _ring_contains_disk(ring, (0.0, 0.0), -1.0) is False
        assert _ring_contains_disk(ring, (0.0, 0.0), -0.0) is False

    def test_nonfinite_inputs_are_false(self):
        ring = _square(2.0)
        nan, inf = float('nan'), float('inf')
        assert _ring_contains_disk(ring, (nan, 0.0), 1.0) is False
        assert _ring_contains_disk(ring, (0.0, inf), 1.0) is False
        assert _ring_contains_disk(ring, (0.0, 0.0), nan) is False
        assert _ring_contains_disk(ring, (0.0, 0.0), inf) is False
        broken = [(0.0, 0.0), (1.0, 0.0), (inf, 1.0)]
        assert _ring_contains_disk(broken, (0.2, 0.2), 0.05) is False

    def test_too_few_vertices_are_false(self):
        assert _ring_contains_disk([], (0.0, 0.0), 1.0) is False
        assert _ring_contains_disk([(0.0, 0.0)], (0.0, 0.0), 1.0) is False
        assert _ring_contains_disk(
            [(0.0, 0.0), (1.0, 0.0)], (0.0, 0.0), 1.0) is False

    @pytest.mark.parametrize('scale', _SCALES)
    def test_repeated_vertices_on_a_valid_square(self, scale):
        h = scale
        ring = [
            (-h, -h), (-h, -h),
            (h, -h), (h, -h),
            (h, h),
            (-h, h), (-h, h),
            (-h, -h), (-h, -h),
        ]
        assert _ring_contains_disk(ring, (0.0, 0.0), 0.5 * scale) is True
        assert _ring_contains_disk(ring, (0.0, 0.0), 1.0 * scale) is True
        assert _ring_contains_disk(
            ring, (0.0, 0.0), scale + _poke(scale)) is False

    @pytest.mark.parametrize('scale', _SCALES)
    def test_almost_collinear_extra_vertex_does_not_fake_clearance(self, scale):
        # Tiny inward dent on x = +scale, still far outside the unit disk.
        dent = scale - _poke(scale)
        ring = [
            (-scale, -scale), (scale, -scale),
            (dent, 0.0),
            (scale, scale), (-scale, scale),
        ]
        assert _ring_contains_disk(ring, (0.0, 0.0), 0.5 * scale) is True
        # A dent that actually enters the disk is a poke.
        poked = [
            (-2.0 * scale, -2.0 * scale), (2.0 * scale, -2.0 * scale),
            (0.5 * scale, 0.0),
            (2.0 * scale, 2.0 * scale), (-2.0 * scale, 2.0 * scale),
        ]
        assert _ring_contains_disk(poked, (0.0, 0.0), scale) is False

    def test_collinear_degenerate_ring_is_false(self):
        ring = [(0.0, 0.0), (1.0, 0.0), (2.0, 0.0), (3.0, 0.0)]
        assert _ring_contains_disk(ring, (1.5, 0.0), 0.1) is False
        assert _ring_contains_disk(ring, (0.0, 0.0), 1.0) is False


# ── transform_regions / circular crop ─────────────────────────────────────────

class TestCircularCropKeepsPeninsulaHatch:
    """A crop that overlaps a narrow hole-notch must not go empty.

    Geometry is a sheet-sized copy of the unit notch (radius 40) so
    the freehand amplitude (2 mm at scale 1) trims the cut, it does
    not swallow the disk. The angular notch is the same 64-gon gap.
    """

    _SHEET = 40.0

    def _sheet_outer(self, **kwargs):
        return _square(4.0, mode='closed', scale=self._SHEET, **kwargs)

    def _sheet_hole(self, **kwargs):
        return _notched_square(mode='closed', scale=self._SHEET, **kwargs)

    def test_adversarial_hole_keeps_the_peninsula(self):
        s = self._SHEET
        outer, hole = self._sheet_outer(), self._sheet_hole()
        center, radius = (0.0, 0.0), s * _DISK_R
        assert _ring_contains_disk(hole, center, radius) is False
        assert _sampled_ring_contains_disk(hole, center, radius) is True
        regions = _cropped(outer, [hole], center, radius)
        assert regions != []
        assert _net_area(regions) > 0.0
        assert _in_material(regions, _peninsula_point(scale=s)) is True
        assert _in_material(regions, (0.0, 0.0)) is False

    def test_reversed_hole_winding_agrees(self):
        s = self._SHEET
        outer = self._sheet_outer(reverse=True)
        hole = self._sheet_hole(reverse=True)
        regions = _cropped(outer, [hole], (0.0, 0.0), s * _DISK_R)
        assert regions != []
        assert _in_material(regions, _peninsula_point(scale=s)) is True

    def test_disk_wholly_inside_a_convex_hole_is_empty(self):
        s = self._SHEET
        outer = self._sheet_outer()
        hole = _square(_SQUARE_HALF, mode='closed', scale=s)
        center, radius = (0.0, 0.0), s * _DISK_R
        assert _ring_contains_disk(hole, center, radius) is True
        assert _cropped(outer, [hole], center, radius) == []

    def test_disk_tangent_inside_a_hole_is_empty(self):
        s = self._SHEET
        outer = self._sheet_outer()
        hole = _square(1.0, mode='closed', scale=s)
        assert _ring_contains_disk(hole, (0.0, 0.0), s) is True
        assert _cropped(outer, [hole], (0.0, 0.0), s) == []

    def test_translated_adversarial_hole_keeps_material(self):
        s = self._SHEET
        dx, dy = 80.0, -30.0
        outer = self._sheet_outer(dx=dx, dy=dy)
        hole = self._sheet_hole(dx=dx, dy=dy)
        regions = _cropped(outer, [hole], (dx, dy), s * _DISK_R)
        assert regions != []
        assert _in_material(regions, _peninsula_point(dx, dy, scale=s)) is True
        assert _in_material(regions, (dx, dy)) is False
