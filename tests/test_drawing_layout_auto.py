"""
tests/test_drawing_layout_auto.py
==================================
Tests for ``kenforma.drawing.layout.auto`` — Phase D3 Thread B, Commit B1.

Covers:

- ``_projected_extent`` for all six orthographic projections + iso
- ``_bbox_overlap`` and the usable-area / title-block keep-out helpers
- ``_compute_auto_scale`` with the binary search + minimum-scale guard
- Each of the four named layouts (``front_only``, ``two_view``,
  ``three_view``, ``iso_with_front``) — return order, registration
  on the drawing, position + scale, Y14.3 alignment for ``three_view``
- Auto-scale fallback when the part is too big for the sheet
- ``LayoutError`` when the part doesn't fit at any reasonable scale,
  when the layout name is unknown, when no part can be resolved
- ``View.move_to(x, y)`` — basic set, return-self, type checking
- ``Drawing.standard_layout`` convenience method dispatching to the
  module function
- ``standard_layout`` resolving the part from a single ``part_ref``
  when no explicit part is given

All tests are pure-Python — no OCC required. ``Part.bbox_si()`` is
analytic and OCC-free by design (work-side confirmed via the
``feature_bbox_si`` walk).
"""

from __future__ import annotations

import math

import pytest

from kenforma.drawing.document import Drawing
from kenforma.drawing.sheet import Sheet
from kenforma.drawing.view.orthographic import OrthographicView
from kenforma.drawing.layout import standard_layout, LayoutError, SUPPORTED_LAYOUTS
from kenforma.drawing.layout.auto import (
    _projected_extent,
    _bbox_overlap,
    _usable_rect,
    _title_block_keep_out,
    _compute_auto_scale,
    MARGIN_MM,
    TITLE_BLOCK_W_MM,
    TITLE_BLOCK_H_MM,
    VIEW_GAP_MM,
    M_TO_MM,
    MIN_AUTO_SCALE,
)

from kenforma.part import Part, Material
from kenforma.units import UnitSystem, mm
from kenforma.color import ColorRegistry


# ── Fixtures ──────────────────────────────────────────────────────────────────

def _make_part(name: str = 't') -> Part:
    """Bare Part — no features. ``bbox_si()`` returns (0,0,0)-(0,0,0)."""
    units = UnitSystem('mm', 'degree')
    return Part(name=name, units=units, material=Material.steel(),
                registry=ColorRegistry())


def _make_small_part(name: str = 'small') -> Part:
    """A 40×40×20 mm block. bbox_si == ((0,0,0), (0.040, 0.040, 0.020))."""
    p = _make_part(name)

    @p.sketch(p.XY_plane)
    def base(sk):
        sk.polyline([(0*mm, 0*mm), (40*mm, 0*mm),
                     (40*mm, 40*mm), (0*mm, 40*mm)], name='outline')
        return sk

    p.extrude(base, depth=20.0*mm, name='Block')
    return p


def _make_oversized_part() -> Part:
    """A 1500×800×200 mm slab — too big for a B sheet at 1:1 (B is
    431.8×279.4 mm) but should fit comfortably after auto-scale."""
    p = _make_part('huge')

    @p.sketch(p.XY_plane)
    def base(sk):
        sk.polyline([(0*mm, 0*mm), (1500*mm, 0*mm),
                     (1500*mm, 800*mm), (0*mm, 800*mm)], name='outline')
        return sk

    p.extrude(base, depth=200.0*mm, name='Slab')
    return p


# ── Projected-extent helpers ──────────────────────────────────────────────────

class TestProjectedExtent:
    """A 3D bbox projects to a 2D rectangle whose dimensions are exactly
    the dx/dy/dz extents of the bbox for an axis-aligned orthographic
    projection. The iso case is the bbox of the 8 corners after the
    canonical isometric transform."""

    BBOX = (0.0, 0.0, 0.0, 100.0, 50.0, 30.0)        # dx=100, dy=50, dz=30

    def test_front_returns_dx_dz(self):
        w, h = _projected_extent(self.BBOX, 'front')
        assert math.isclose(w, 100.0)
        assert math.isclose(h, 30.0)

    def test_back_same_as_front(self):
        assert _projected_extent(self.BBOX, 'back') == \
               _projected_extent(self.BBOX, 'front')

    def test_top_returns_dx_dy(self):
        w, h = _projected_extent(self.BBOX, 'top')
        assert math.isclose(w, 100.0)
        assert math.isclose(h, 50.0)

    def test_bottom_same_as_top(self):
        assert _projected_extent(self.BBOX, 'bottom') == \
               _projected_extent(self.BBOX, 'top')

    def test_right_returns_dy_dz(self):
        w, h = _projected_extent(self.BBOX, 'right')
        assert math.isclose(w, 50.0)
        assert math.isclose(h, 30.0)

    def test_left_same_as_right(self):
        assert _projected_extent(self.BBOX, 'left') == \
               _projected_extent(self.BBOX, 'right')

    def test_iso_returns_larger_than_any_orthographic(self):
        # An iso view shows the part rotated; its bbox is at least
        # max(dx, dy) wide and includes contributions from z.
        w, h = _projected_extent(self.BBOX, 'iso')
        assert w > 0 and h > 0
        # Iso of a 100×50×30 bbox: u = (x-y)·cos30°, v = z - (x+y)·sin30°.
        # u span = (100 - (-50)) · cos30° = 150 · 0.866 = 129.9
        # v span = 30 - (0 - 75) = 105. Match against the implementation.
        assert math.isclose(w, 150 * 0.8660254037844387, rel_tol=1e-6)
        assert math.isclose(h, 105.0, rel_tol=1e-6)

    def test_iso_with_negative_corner(self):
        # Iso projection is well-defined regardless of bbox origin sign.
        bbox = (-50.0, -25.0, -15.0, 50.0, 25.0, 15.0)
        w, h = _projected_extent(bbox, 'iso')
        assert w > 0 and h > 0
        # Same dimensions (100×50×30) just centred at origin — iso is
        # translation-invariant for extent.
        ref_w, ref_h = _projected_extent(self.BBOX, 'iso')
        assert math.isclose(w, ref_w, rel_tol=1e-6)
        assert math.isclose(h, ref_h, rel_tol=1e-6)

    def test_unknown_projection_raises(self):
        with pytest.raises(LayoutError, match='Unknown projection'):
            _projected_extent(self.BBOX, 'oblique')

    def test_zero_bbox(self):
        # Featureless part returns ((0,0,0),(0,0,0)); extents are zero.
        bbox = (0, 0, 0, 0, 0, 0)
        for p in ('front', 'top', 'right', 'iso'):
            w, h = _projected_extent(bbox, p)
            assert w == 0 and h == 0


# ── Bbox overlap + usable area + title-block helpers ──────────────────────────

class TestBboxOverlap:

    def test_clear_overlap(self):
        assert _bbox_overlap((0, 0, 10, 10), (5, 5, 15, 15))

    def test_no_overlap(self):
        assert not _bbox_overlap((0, 0, 10, 10), (20, 20, 30, 30))

    def test_touching_edges_dont_count(self):
        # Strict inequalities: touching is NOT overlap.
        assert not _bbox_overlap((0, 0, 10, 10), (10, 0, 20, 10))
        assert not _bbox_overlap((0, 0, 10, 10), (0, 10, 10, 20))

    def test_contained(self):
        assert _bbox_overlap((0, 0, 100, 100), (10, 10, 20, 20))


class TestUsableArea:

    def test_b_sheet_usable_excludes_margin(self):
        sheet = Sheet.B()       # 432 × 279 mm landscape
        rect = _usable_rect(sheet)
        assert rect == (
            MARGIN_MM, MARGIN_MM,
            sheet.width_mm - MARGIN_MM, sheet.height_mm - MARGIN_MM,
        )

    def test_title_block_anchored_lower_right(self):
        from kenforma.drawing.layout.sheet_format import format_margin_mm

        sheet = Sheet.B()
        margin = format_margin_mm(sheet)
        tb = _title_block_keep_out(sheet)
        # The block sits on the inside of the border, so the keep-out
        # includes that inset on the left and along the top.
        assert tb == (
            sheet.width_mm - TITLE_BLOCK_W_MM - margin, 0.0,
            sheet.width_mm, TITLE_BLOCK_H_MM + margin,
        )

    def test_a4_usable_smaller(self):
        s = Sheet.A4()          # 297 × 210
        rect = _usable_rect(s)
        assert rect[2] - rect[0] == 297 - 2 * MARGIN_MM
        assert rect[3] - rect[1] == 210 - 2 * MARGIN_MM


# ── Auto-scale ────────────────────────────────────────────────────────────────

class TestComputeAutoScale:
    """The auto-scale binary search finds the largest s ≤ 1.0 at which
    every placement fits inside the usable rect and clears the title
    block. Returns 0.0 to signal "won't fit even at MIN_AUTO_SCALE"."""

    def test_returns_one_when_fits_at_full(self):
        sheet = Sheet.B()
        # Tiny placement — well inside usable, far from title block.
        placement = {'cx': 100, 'cy': 200, 'w': 40, 'h': 30}
        s = _compute_auto_scale(sheet, [placement])
        assert s == 1.0

    def test_returns_lt_one_when_too_big(self):
        sheet = Sheet.A4()      # 297 × 210
        # Larger than the usable area, centred above the title-block
        # keep-out (the block plus the format margin). A centre inside
        # that keep-out cannot scale clear of it.
        placement = {'cx': 80, 'cy': 150, 'w': 500, 'h': 400}
        s = _compute_auto_scale(sheet, [placement])
        assert MIN_AUTO_SCALE < s < 1.0

    def test_returns_zero_when_cant_fit_at_minimum_scale(self):
        sheet = Sheet.A4()
        # Width-at-min-scale = 1_000_000 * 0.05 = 50_000 mm. Way bigger
        # than any sheet.
        placement = {'cx': 148.5, 'cy': 105, 'w': 1_000_000, 'h': 1_000_000}
        s = _compute_auto_scale(sheet, [placement])
        assert s == 0.0

    def test_avoids_title_block(self):
        sheet = Sheet.B()
        # Placement that fits inside usable but lands on the title block.
        # Title block is in the lower-right (432-180, 0)-(432, 50).
        # A 100×40 placement centred at (380, 25) would sit smack in it.
        placement = {'cx': 380, 'cy': 25, 'w': 100, 'h': 40}
        s = _compute_auto_scale(sheet, [placement])
        # Either shrunk enough to clear, or zero. Since the placement
        # centre is *inside* the title block, no positive scale can fix
        # it (the centre alone is in the keep-out zone). Returns 0.
        assert s == 0.0

    def test_empty_placements_returns_one(self):
        # Vacuous: no placements means no constraints, full scale.
        assert _compute_auto_scale(Sheet.B(), []) == 1.0


# ── View.move_to ──────────────────────────────────────────────────────────────

class TestViewMoveTo:

    def test_sets_position(self):
        p = _make_small_part()
        v = OrthographicView(part=p, projection='front', pos=(0.0, 0.0))
        v.move_to(150, 200)
        assert v.pos == (150.0, 200.0)

    def test_returns_self_for_chaining(self):
        p = _make_small_part()
        v = OrthographicView(part=p, projection='front', pos=(0.0, 0.0))
        result = v.move_to(50, 60)
        assert result is v

    def test_accepts_floats_and_ints(self):
        p = _make_small_part()
        v = OrthographicView(part=p, projection='front', pos=(0.0, 0.0))
        v.move_to(10, 20.5)
        assert v.pos == (10.0, 20.5)
        assert isinstance(v.pos[0], float) and isinstance(v.pos[1], float)

    def test_rejects_non_numeric(self):
        p = _make_small_part()
        v = OrthographicView(part=p, projection='front', pos=(0.0, 0.0))
        with pytest.raises(TypeError, match='numeric'):
            v.move_to('left', 100)
        with pytest.raises(TypeError, match='numeric'):
            v.move_to(100, None)


# ── standard_layout: front_only ───────────────────────────────────────────────

class TestFrontOnly:

    def test_returns_single_element_tuple(self):
        d = Drawing(sheet=Sheet.B())
        p = _make_small_part()
        result = standard_layout(d, 'front_only', part=p)
        assert isinstance(result, tuple)
        assert len(result) == 1
        (front,) = result
        assert isinstance(front, OrthographicView)
        assert front.projection == 'front'

    def test_view_registered_on_drawing(self):
        d = Drawing(sheet=Sheet.B())
        p = _make_small_part()
        (front,) = standard_layout(d, 'front_only', part=p)
        assert front in d.views
        assert len(d.views) == 1

    def test_view_centred_in_usable_area(self):
        d = Drawing(sheet=Sheet.B())     # 431.8 × 279.4 (17×11 inches)
        p = _make_small_part()
        (front,) = standard_layout(d, 'front_only', part=p)
        # For a part small enough not to threaten the title block, the
        # view sits at the geometric centre of the (cluster-shifted)
        # usable rect. The cluster for front_only is a single 40×20 mm
        # rectangle (front projection of the 40×40×20 block), so the
        # allowable centroid y range is [10 + 10, 269.4 - 10] = [20, 259.4],
        # midpoint 139.7. Centroid x range is [10 + 20, 421.8 - 20] =
        # [30, 401.8], midpoint 215.9.
        usable = _usable_rect(d.sheet)
        # Allowable centroid range at scale 1.0:
        cx_lo = usable[0] + 40 / 2.0    # left margin + half-view-width
        cx_hi = usable[2] - 40 / 2.0
        cy_lo = usable[1] + 20 / 2.0    # bottom margin + half-view-height
        cy_hi = usable[3] - 20 / 2.0
        assert math.isclose(front.pos[0], (cx_lo + cx_hi) / 2.0, rel_tol=1e-3)
        assert math.isclose(front.pos[1], (cy_lo + cy_hi) / 2.0, rel_tol=1e-3)
        # And that centre is above the title-block keep-out (which is
        # the whole reason small parts don't need lifting).
        assert front.pos[1] > TITLE_BLOCK_H_MM

    def test_view_clears_title_block(self):
        d = Drawing(sheet=Sheet.A4())    # smaller sheet
        p = _make_small_part()
        (front,) = standard_layout(d, 'front_only', part=p)
        # The view's projected bbox at its scale shouldn't overlap the
        # title block keep-out.
        s = front.scale
        w_proj = 40 * s          # bbox is 40 mm in x
        h_proj = 20 * s          # bbox is 20 mm in z (extrude depth)
        view_rect = (
            front.pos[0] - w_proj / 2.0, front.pos[1] - h_proj / 2.0,
            front.pos[0] + w_proj / 2.0, front.pos[1] + h_proj / 2.0,
        )
        tb = _title_block_keep_out(d.sheet)
        assert not _bbox_overlap(view_rect, tb)

    def test_scale_is_one_for_tiny_part(self):
        d = Drawing(sheet=Sheet.B())
        p = _make_small_part()
        (front,) = standard_layout(d, 'front_only', part=p)
        assert front.scale == 1.0


# ── standard_layout: two_view ─────────────────────────────────────────────────

class TestTwoView:

    def test_returns_front_right_in_order(self):
        d = Drawing(sheet=Sheet.B())
        p = _make_small_part()
        result = standard_layout(d, 'two_view', part=p)
        assert len(result) == 2
        front, right = result
        assert front.projection == 'front'
        assert right.projection == 'right'

    def test_both_views_registered(self):
        d = Drawing(sheet=Sheet.B())
        p = _make_small_part()
        front, right = standard_layout(d, 'two_view', part=p)
        assert front in d.views and right in d.views
        assert len(d.views) == 2

    def test_y14_3_horizontal_alignment(self):
        # Front and right share the same vertical Y axis (centres on
        # the same horizontal line) so heights align.
        d = Drawing(sheet=Sheet.B())
        p = _make_small_part()
        front, right = standard_layout(d, 'two_view', part=p)
        assert math.isclose(front.pos[1], right.pos[1])

    def test_right_is_to_the_right_of_front(self):
        d = Drawing(sheet=Sheet.B())
        p = _make_small_part()
        front, right = standard_layout(d, 'two_view', part=p)
        assert right.pos[0] > front.pos[0]

    def test_gap_between_views_at_least_min(self):
        d = Drawing(sheet=Sheet.B())
        p = _make_small_part()
        front, right = standard_layout(d, 'two_view', part=p)
        s = front.scale
        # bbox is 40×40×20 mm. Front width = 40 mm, right width = 40 mm.
        # Right edge of front = front.pos[0] + (40*s)/2
        # Left edge of right = right.pos[0] - (40*s)/2
        gap = (right.pos[0] - 40 * s / 2.0) - (front.pos[0] + 40 * s / 2.0)
        assert gap >= VIEW_GAP_MM * s - 1e-6


# ── standard_layout: three_view ───────────────────────────────────────────────

class TestThreeView:

    def test_returns_top_front_right_in_order(self):
        d = Drawing(sheet=Sheet.B())
        p = _make_small_part()
        result = standard_layout(d, 'three_view', part=p)
        assert len(result) == 3
        top, front, right = result
        assert top.projection == 'top'
        assert front.projection == 'front'
        assert right.projection == 'right'

    def test_all_three_views_registered(self):
        d = Drawing(sheet=Sheet.B())
        p = _make_small_part()
        views = standard_layout(d, 'three_view', part=p)
        for v in views:
            assert v in d.views
        assert len(d.views) == 3

    def test_y14_3_top_above_front_same_x(self):
        d = Drawing(sheet=Sheet.B())
        p = _make_small_part()
        top, front, right = standard_layout(d, 'three_view', part=p)
        # Y14.3: top is directly above front — same centre x, top.y > front.y
        assert math.isclose(top.pos[0], front.pos[0])
        assert top.pos[1] > front.pos[1]

    def test_y14_3_right_beside_front_same_y(self):
        d = Drawing(sheet=Sheet.B())
        p = _make_small_part()
        top, front, right = standard_layout(d, 'three_view', part=p)
        # Y14.3: right is directly to the right of front — same centre y, right.x > front.x
        assert math.isclose(right.pos[1], front.pos[1])
        assert right.pos[0] > front.pos[0]

    def test_top_to_front_gap_correct(self):
        d = Drawing(sheet=Sheet.B())
        p = _make_small_part()
        top, front, right = standard_layout(d, 'three_view', part=p)
        s = top.scale
        # bbox 40×40×20: top is 40 wide × 40 tall, front is 40 wide × 20 tall.
        # Front's top edge: front.pos[1] + (20*s)/2 = front.pos[1] + 10*s
        # Top's bottom edge: top.pos[1] - (40*s)/2 = top.pos[1] - 20*s
        gap = (top.pos[1] - 20 * s) - (front.pos[1] + 10 * s)
        assert math.isclose(gap, VIEW_GAP_MM * s, rel_tol=1e-3)


# ── standard_layout: iso_with_front ───────────────────────────────────────────

class TestIsoWithFront:

    def test_returns_iso_front_in_order(self):
        d = Drawing(sheet=Sheet.B())
        p = _make_small_part()
        result = standard_layout(d, 'iso_with_front', part=p)
        assert len(result) == 2
        iso, front = result
        assert iso.projection == 'iso'
        assert front.projection == 'front'

    def test_both_views_registered(self):
        d = Drawing(sheet=Sheet.B())
        p = _make_small_part()
        iso, front = standard_layout(d, 'iso_with_front', part=p)
        assert iso in d.views and front in d.views

    def test_iso_in_upper_right_quadrant(self):
        d = Drawing(sheet=Sheet.B())
        p = _make_small_part()
        iso, front = standard_layout(d, 'iso_with_front', part=p)
        # Iso's centre is in the upper-right quadrant of the usable area.
        u = _usable_rect(d.sheet)
        usable_cx = (u[0] + u[2]) / 2.0
        usable_cy = (u[1] + u[3]) / 2.0
        assert iso.pos[0] > usable_cx
        assert iso.pos[1] > usable_cy

    def test_front_in_lower_left_quadrant(self):
        d = Drawing(sheet=Sheet.B())
        p = _make_small_part()
        iso, front = standard_layout(d, 'iso_with_front', part=p)
        u = _usable_rect(d.sheet)
        usable_cx = (u[0] + u[2]) / 2.0
        assert front.pos[0] < usable_cx


# ── Auto-scale fallback (R-B3) ────────────────────────────────────────────────

class TestAutoScaleFallback:

    def test_oversized_part_scales_down_on_b_sheet(self):
        # Slab 5000×3000×500 won't fit at 1:1 on a B sheet (432×279).
        # standard_layout should auto-scale to make it fit.
        d = Drawing(sheet=Sheet.B())
        p = _make_oversized_part()
        front, right = standard_layout(d, 'two_view', part=p)
        assert front.scale < 1.0
        assert front.scale >= MIN_AUTO_SCALE
        # Both views get the same scale (uniform shrink)
        assert math.isclose(front.scale, right.scale)

    def test_oversized_part_three_view_also_scales(self):
        d = Drawing(sheet=Sheet.B())
        p = _make_oversized_part()
        top, front, right = standard_layout(d, 'three_view', part=p)
        assert top.scale < 1.0
        assert math.isclose(top.scale, front.scale)
        assert math.isclose(front.scale, right.scale)

    def test_part_too_big_for_any_scale_raises(self):
        # Force an unfittable case: tiny sheet vs huge part.
        d = Drawing(sheet=Sheet.custom(width_mm=50, height_mm=50))
        p = _make_oversized_part()
        with pytest.raises(LayoutError, match='does not fit on sheet'):
            standard_layout(d, 'three_view', part=p)


# ── Errors ────────────────────────────────────────────────────────────────────

class TestErrors:

    def test_unknown_layout_name(self):
        d = Drawing(sheet=Sheet.B())
        p = _make_small_part()
        with pytest.raises(LayoutError, match='Unknown layout name'):
            standard_layout(d, 'orthographic_explosion', part=p)

    def test_no_part_no_part_refs(self):
        d = Drawing(sheet=Sheet.B())
        # No part argument, no part_refs registered.
        with pytest.raises(LayoutError, match='no part refs'):
            standard_layout(d, 'front_only')

    def test_multiple_part_refs_without_explicit_part(self):
        d = Drawing(sheet=Sheet.B())

        # Build a couple of fake PartRef-like objects. We need at least
        # two entries in part_refs to trigger the ambiguity branch.
        class _FakeRef:
            def __init__(self, part):
                self.part = part

        d.part_refs.append(_FakeRef(_make_small_part()))
        d.part_refs.append(_FakeRef(_make_small_part('other')))
        with pytest.raises(LayoutError, match='multiple part refs'):
            standard_layout(d, 'front_only')


# ── Part resolution ───────────────────────────────────────────────────────────

class TestPartResolution:

    def test_explicit_part_overrides_part_refs(self):
        d = Drawing(sheet=Sheet.B())

        class _FakeRef:
            def __init__(self, part):
                self.part = part

        p_in_ref = _make_small_part('from_ref')
        p_explicit = _make_small_part('explicit')
        d.part_refs.append(_FakeRef(p_in_ref))

        (front,) = standard_layout(d, 'front_only', part=p_explicit)
        assert front.part is p_explicit

    def test_single_part_ref_used_automatically(self):
        d = Drawing(sheet=Sheet.B())

        class _FakeRef:
            def __init__(self, part):
                self.part = part

        p = _make_small_part()
        d.part_refs.append(_FakeRef(p))
        (front,) = standard_layout(d, 'front_only')
        assert front.part is p

    def test_bare_part_in_part_refs_also_works(self):
        # Older code paths might stash a Part directly (not wrapped in a
        # PartRef). Resolution falls back gracefully.
        d = Drawing(sheet=Sheet.B())
        p = _make_small_part()
        d.part_refs.append(p)            # bare Part, not PartRef
        (front,) = standard_layout(d, 'front_only')
        assert front.part is p


# ── Drawing.standard_layout convenience method ───────────────────────────────

class TestDrawingStandardLayoutMethod:

    def test_method_dispatches_to_module_function(self):
        d = Drawing(sheet=Sheet.B())
        p = _make_small_part()
        result = d.standard_layout('front_only', part=p)
        assert len(result) == 1
        assert result[0] in d.views

    def test_method_three_view_destructure(self):
        # The design-doc-canonical use: `top, front, right = d.standard_layout(...)`.
        d = Drawing(sheet=Sheet.B())
        p = _make_small_part()
        top, front, right = d.standard_layout('three_view', part=p)
        assert top.projection == 'top'
        assert front.projection == 'front'
        assert right.projection == 'right'

    def test_method_with_move_to_chaining(self):
        # The full design-doc example.
        d = Drawing(sheet=Sheet.B())
        p = _make_small_part()
        top, front, right = d.standard_layout('three_view', part=p)
        front.move_to(200, 150)
        assert front.pos == (200.0, 150.0)
        # Other views unchanged
        assert top.pos != (200.0, 150.0)
        assert right.pos != (200.0, 150.0)


# ── Supported-layouts inventory ───────────────────────────────────────────────

class TestSupportedLayouts:

    def test_all_four_are_listed(self):
        assert set(SUPPORTED_LAYOUTS) == {
            'front_only', 'two_view', 'three_view', 'iso_with_front'
        }

    def test_all_supported_succeed_with_tiny_part(self):
        # Smoke test that no supported layout has a typo or unreachable branch.
        p = _make_small_part()
        for name in SUPPORTED_LAYOUTS:
            d = Drawing(sheet=Sheet.B())
            views = standard_layout(d, name, part=p)
            assert len(views) >= 1
            for v in views:
                assert v in d.views


# ── Boundary conversion ───────────────────────────────────────────────────────

class TestUnitsConversion:
    """The auto-layout module converts m→mm at the auto-layout boundary,
    per work-side guidance. Tests verify the conversion is applied
    (not just passed through as metres)."""

    def test_bbox_si_metres_become_mm_for_layout(self):
        # A 40mm part has bbox_si extents ~0.040 m. If the layout
        # mistakenly used metres, view positions would be in the 0–0.04
        # range — well below the 10mm margin. So a non-degenerate
        # position is itself evidence that mm conversion ran.
        d = Drawing(sheet=Sheet.B())
        p = _make_small_part()
        (front,) = standard_layout(d, 'front_only', part=p)
        # Sheet centre is around (216, 140); even with auto-scale, the
        # position should be in the hundreds of mm.
        assert front.pos[0] > 100
        assert front.pos[1] > 50

    def test_m_to_mm_constant(self):
        assert M_TO_MM == 1000.0
