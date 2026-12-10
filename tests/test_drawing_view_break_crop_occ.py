"""
tests/test_drawing_view_break_crop_occ.py
=========================================
OCC-gated broken / cropped views on a real long bar. Skips when
pythonocc is missing, matching the other view OCC files.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from kenforma.drawing.view._hidden_line import _occ_available

pytestmark = [
    pytest.mark.occ,
    pytest.mark.skipif(
        not _occ_available(),
        reason='pythonocc-core not available; break/crop OCC paths skipped.',
    ),
]

from kenforma.color import ColorRegistry
from kenforma.drawing import (
    EmptyCropWarning,
    OrthographicView,
    SectionView,
    UnknownEndpointError,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


BAR_LENGTH = 200.0
BAR_WIDTH = 20.0
BAR_HEIGHT = 10.0


def _long_bar():
    units = UnitSystem('mm', 'degree')
    part = Part(
        name='long_bar',
        units=units,
        material=Material.steel(),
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
    return part


class TestBrokenProjectedBar:

    def test_a_break_shortens_the_front_view_and_keeps_the_200_mm_value(self):
        part = _long_bar()
        view = OrthographicView(part, projection='front', pos=(160.0, 120.0))
        before = view.hidden_line_data()
        assert before.bbox is not None
        width_before = before.bbox[2] - before.bbox[0]
        assert width_before == pytest.approx(BAR_LENGTH, abs=0.05)

        view.add_break('x', 60.0, 140.0, gap=4.0)
        after = view.hidden_line_data()
        width_after = after.bbox[2] - after.bbox[0]
        assert width_after == pytest.approx(BAR_LENGTH - 80.0 + 4.0, abs=0.05)
        assert after.break_marks

        # LinearDimension measures through to_source_local. Face-corner
        # indices are the wrong pin here: HLR samples one vertical edge
        # as 32 "corners" before the long edges appear, so a 32-wide
        # walk sees one X. The display-bbox ends are the two kept sides.
        left = view.to_source_local((after.bbox[0], after.bbox[1]))
        right = view.to_source_local((after.bbox[2], after.bbox[1]))
        length = math.hypot(right[0] - left[0], right[1] - left[1])
        assert length == pytest.approx(BAR_LENGTH, abs=0.05)
        assert length != pytest.approx(width_after, abs=0.05)

        with pytest.raises(UnknownEndpointError) as caught:
            view.endpoint(part.named_face('Bar.top'), at='centroid').resolve()
        assert '60.000' in str(caught.value)
        assert '140.000' in str(caught.value)


class TestCroppedProjectedBar:

    def test_a_rectangle_crop_clips_every_visible_point(self):
        part = _long_bar()
        view = OrthographicView(part, projection='front', pos=(160.0, 120.0))
        view.hidden_line_data()
        view.crop(rectangle=(50.0, -1.0, 150.0, BAR_HEIGHT + 1.0))
        data = view.hidden_line_data()
        assert data.crop_outline
        for poly in data.all_visible():
            for x, y in poly:
                assert 50.0 - 1e-6 <= x <= 150.0 + 1e-6
        assert data.bbox[2] - data.bbox[0] <= 100.0 + 0.05


def _holed_block():
    """40×20×10 mm block with a Ø10 through-hole along Z."""
    units = UnitSystem('mm', 'degree')
    part = Part(
        name='holed_block',
        units=units,
        material=Material.steel(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (40 * mm, 0 * mm),
            (40 * mm, 20 * mm),
            (0 * mm, 20 * mm),
        ], name='outline')
        return sk

    part.extrude(profile, depth=10 * mm, name='Block')
    part.hole(
        plane=part.offset_plane(part.XY_plane, offset=10 * mm),
        center=(20 * mm, 10 * mm),
        kind='simple',
        size=10 * mm,
        through=True,
        name='Hole',
    )
    return part


def _section_through_hole(part):
    return SectionView(
        part=part,
        projection='top',
        cutting_plane_point=(20.0, 10.0, 5.0),
        cutting_plane_normal=(0.0, 0.0, 1.0),
        pos=(160.0, 120.0),
    )


class TestCropInsideAHoleOcc:
    def test_crop_before_hlr_warns_at_the_crop_call(self):
        part = _holed_block()
        probe = _section_through_hole(part)
        regions = probe.cut_face_regions_2d()
        assert regions
        _outer, holes = regions[0]
        assert holes
        hole = holes[0]
        cx = sum(pt[0] for pt in hole) / len(hole)
        cy = sum(pt[1] for pt in hole) / len(hole)
        r_hole = min(math.hypot(pt[0] - cx, pt[1] - cy) for pt in hole)
        view = _section_through_hole(part)
        assert view._hidden_line_data is None
        with pytest.warns(EmptyCropWarning, match='inside a hole') as caught:
            view.crop(circle=((cx, cy), max(0.4 * r_hole, 0.5)))
        assert Path(caught[0].filename).resolve() == Path(__file__).resolve()
