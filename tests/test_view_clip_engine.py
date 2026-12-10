"""Tests for kenforma.drawing.binding.view_clip_engine."""

from __future__ import annotations

import pytest

from kenforma.drawing.binding.view_clip_engine import (
    ProjectedSegment2D,
    apply_broken_view_fold_x,
    clip_view_to_detail_circle,
    clip_view_to_rect,
)


def test_rect_crop_detail_circle_and_broken_view_preserve_tnp_ids() -> None:
    segs = [
        ProjectedSegment2D("Shaft.top", (0.0, 10.0), (200.0, 10.0)),
        ProjectedSegment2D("Shaft.bot", (0.0, -10.0), (200.0, -10.0)),
        ProjectedSegment2D("FarFeature", (300.0, 0.0), (350.0, 0.0)),
    ]

    crop = clip_view_to_rect(segs, xmin_mm=20.0, ymin_mm=-20.0, xmax_mm=120.0, ymax_mm=20.0)
    assert crop.output_count == 2
    assert crop.preserved_entity_ids == ("Shaft.bot", "Shaft.top")
    assert crop.segments[0].length_mm == pytest.approx(100.0)

    detail = clip_view_to_detail_circle(segs, center_mm=(100.0, 10.0), radius_mm=15.0)
    assert detail.output_count == 1
    assert detail.preserved_entity_ids == ("Shaft.top",)
    assert detail.segments[0].length_mm == pytest.approx(30.0)

    broken = apply_broken_view_fold_x(segs[:1], cut_xmin_mm=50.0, cut_xmax_mm=150.0, residual_gap_mm=10.0)
    assert broken.output_count == 2
    assert broken.preserved_entity_ids == ("Shaft.top",)
    # Right half [150, 200] shifts left by (100 - 10) = 90 -> [60, 110]
    assert broken.segments[0].end_mm[0] == pytest.approx(50.0)
    assert broken.segments[1].start_mm[0] == pytest.approx(60.0)
    assert broken.segments[1].end_mm[0] == pytest.approx(110.0)
