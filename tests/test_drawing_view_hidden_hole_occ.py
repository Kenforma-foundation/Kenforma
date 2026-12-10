"""
tests/test_drawing_view_hidden_hole_occ.py
=========================================
QA1 F3 / #3471: both hidden generators of a Ø12 hole stay on a
front view, including after a break or a crop that still covers the
hole.

QA1's part was a 250×20×10 bar with a Ø12 through-hole. In the front
view the hole showed only the x≈231 generator; x=219 was missing
because ``OutLineHCompound`` was never collected.
"""

from __future__ import annotations

import math

import pytest

from kenforma.drawing.view._hidden_line import _occ_available

pytestmark = [
    pytest.mark.occ,
    pytest.mark.skipif(
        not _occ_available(),
        reason='pythonocc-core not available; hidden-hole HLR skipped.',
    ),
]

from kenforma.color import ColorRegistry
from kenforma.drawing import OrthographicView
from kenforma.drawing.annotation import HoleCallout
from kenforma.drawing.view.orthographic import UnboundFaceError
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm
from tests.test_part_hole import _plate, _top


BAR_LENGTH = 250.0
BAR_WIDTH = 20.0
BAR_HEIGHT = 10.0
HOLE_DIA = 12.0
HOLE_X = 225.0
HOLE_Y = 10.0
HOLE_R = HOLE_DIA / 2.0


def _qa1_bar():
    """250×20×10 bar, Ø12 through-hole at x=225 (QA1 F3)."""
    part = Part(
        name='qa1_bar',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (BAR_LENGTH * mm, 0 * mm),
            (BAR_LENGTH * mm, BAR_WIDTH * mm),
            (0 * mm, BAR_WIDTH * mm),
        ], name='outline')
        return sk

    part.extrude(profile, depth=BAR_HEIGHT * mm, name='Bar')
    part.hole(
        plane=part.offset_plane(part.XY_plane, offset=BAR_HEIGHT * mm),
        center=(HOLE_X * mm, HOLE_Y * mm),
        kind='simple',
        size=HOLE_DIA * mm,
        through=True,
        name='Hole',
    )
    return part


def _hidden_verticals_at(data, target_x, *, x_tol=0.6):
    """Near-vertical hidden polylines whose mean x is ``target_x``."""
    found = []
    for poly in data.all_hidden():
        if len(poly) < 2:
            continue
        xs = [p[0] for p in poly]
        ys = [p[1] for p in poly]
        if max(xs) - min(xs) > x_tol:
            continue
        if abs(0.5 * (min(xs) + max(xs)) - target_x) > x_tol:
            continue
        found.append((poly, max(ys) - min(ys)))
    return found


def _assert_one_full_height_edge(data, target_x):
    """The hole generator at ``target_x`` is one polyline, span ≈ bar.

    ``len(found) == 1`` also catches a short partial overlap (span
    under 8.5 mm) sitting on the same generator.
    """
    found = _hidden_verticals_at(data, target_x)
    assert len(found) == 1, (
        f'expected one hidden vertical at x≈{target_x}, got {len(found)} '
        f'(spans={[round(span, 3) for _, span in found]})'
    )
    assert found[0][1] == pytest.approx(BAR_HEIGHT, abs=1.0)


def _polyline_owners(data, poly):
    return [
        getattr(k, 'identifier', None)
        for k, pls in data.face_to_polylines.items()
        if poly in pls
    ]


def _assert_both_hole_edges(data, left_x, right_x):
    _assert_one_full_height_edge(data, left_x)
    _assert_one_full_height_edge(data, right_x)


class TestQa1HiddenHoleEdges:

    def test_front_view_keeps_both_hidden_generators(self):
        part = _qa1_bar()
        view = OrthographicView(
            part, projection='front', pos=(160.0, 120.0),
        )
        data = view.hidden_line_data()
        _assert_both_hole_edges(data, HOLE_X - HOLE_R, HOLE_X + HOLE_R)
        left = _hidden_verticals_at(data, HOLE_X - HOLE_R)[0][0]
        right = _hidden_verticals_at(data, HOLE_X + HOLE_R)[0][0]
        assert 'Hole.bore' in _polyline_owners(data, left)
        assert 'Hole.bore' in _polyline_owners(data, right)

        wall = part.named_face('Hole.wall')
        bore = part.named_face('Hole.bore')
        wall_pt = view.endpoint(wall, at='centroid').resolve()
        bore_pt = view.endpoint(bore, at='centroid').resolve()
        assert wall_pt == pytest.approx(bore_pt, abs=0.05)
        assert wall_pt[0] == pytest.approx(HOLE_X, abs=1.0)
        assert wall_pt[1] == pytest.approx(BAR_HEIGHT / 2.0, abs=1.0)

        callout = HoleCallout.of(view, 'Hole', pos=(80.0, 80.0))
        assert callout.circle.geom_ref is wall
        with pytest.raises(ValueError, match='not parallel|ellipse'):
            callout.circle.resolve()

        # Bar.side_2 on base ff7d35a0 held only the seam (centroid
        # 231, 5). Andrew 2026-10-24 moved both generators to the
        # hole, so the planar face no longer owns that ink.
        side = part.named_face('Bar.side_2')
        with pytest.raises(UnboundFaceError):
            view.endpoint(side, at='centroid').resolve()

    def test_broken_front_view_keeps_both_hidden_generators(self):
        view = OrthographicView(
            _qa1_bar(), projection='front', pos=(160.0, 120.0),
        )
        view.hidden_line_data()
        view.add_break('x', 60.0, 140.0, gap=4.0)
        data = view.hidden_line_data()
        left = view.to_display_local((HOLE_X - HOLE_R, 0.0))[0]
        right = view.to_display_local((HOLE_X + HOLE_R, 0.0))[0]
        _assert_both_hole_edges(data, left, right)
        assert left == pytest.approx((HOLE_X - HOLE_R) - 76.0, abs=0.05)
        assert right == pytest.approx((HOLE_X + HOLE_R) - 76.0, abs=0.05)

    def test_cropped_front_view_keeps_both_hidden_generators(self):
        view = OrthographicView(
            _qa1_bar(), projection='front', pos=(160.0, 120.0),
        )
        view.hidden_line_data()
        view.crop(rectangle=(200.0, -1.0, 250.0, BAR_HEIGHT + 1.0))
        data = view.hidden_line_data()
        _assert_both_hole_edges(data, HOLE_X - HOLE_R, HOLE_X + HOLE_R)
        assert data.crop_outline


class TestCylindricalWallBinding:

    def test_top_view_endpoint_and_hole_callout_stay_on_the_wall(self):
        """Hidden outlines must not steal ``.wall`` or move its centre.

        HoleCallout reads ``face_to_occ_face``; ``endpoint`` reads
        ``face_to_polylines``. Both stay on the bore after
        ``OutLineHCompound`` lands in ``hidden_sharp``.
        """
        part = _plate()
        part.hole(
            plane=_top(part), center=(0 * mm, 0 * mm),
            kind='simple', size=HOLE_DIA * mm, through=True, name='Hole',
        )
        view = OrthographicView(part, projection='top', pos=(160.0, 160.0))
        wall = part.named_face('Hole.wall')
        view.hidden_line_data()

        callout = HoleCallout.of(view, 'Hole', pos=(80.0, 80.0))
        assert callout.circle.geom_ref is wall
        (cx, cy), radius = callout.circle.resolve()
        assert radius == pytest.approx(HOLE_R, abs=1e-3)

        ex, ey = view.endpoint(wall, at='centroid').resolve()
        assert math.hypot(ex - cx, ey - cy) < 0.5

    def test_fillet_without_polylines_still_raises(self):
        """B3: a cylindrical fillet is not an edge-on hole fallback."""
        part = Part(
            name='filleted_block',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
            registry=ColorRegistry(),
        )
        size = 40.0 * mm

        @part.sketch(part.XY_plane)
        def profile(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (size, 0 * mm),
                (size, size), (0 * mm, size),
            ], name='outline')
            return sk

        part.extrude(profile, depth=size, name='Block')
        part.fillet(part.named_face('Block.top'), radius=3.0 * mm, name='TopRound')
        view = OrthographicView(part, projection='front', pos=(80.0, 80.0))
        view.hidden_line_data()
        fillet = part.named_face('Block.top.side_0.fillet')
        with pytest.raises(UnboundFaceError):
            view.endpoint(fillet, at='centroid').resolve()
