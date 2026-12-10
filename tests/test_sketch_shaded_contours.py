"""Tests for planar half-edge DCEL shaded-contour & island finder."""

from __future__ import annotations

import json

import pytest

from kenforma.sketch import Sketch
from kenforma.sketch.shaded_contours import (
    find_shaded_contours,
    find_sketch_contours,
    pick_contour_at,
)
from kenforma.units import mm


def _rect_segs(x0: float, y0: float, x1: float, y1: float) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    return [
        ((x0, y0), (x1, y0)),
        ((x1, y0), (x1, y1)),
        ((x1, y1), (x0, y1)),
        ((x0, y1), (x0, y0)),
    ]


def test_overlapping_squares_split_into_three_minimal_contours() -> None:
    # Two 20x20 squares overlapping on [10, 20] x [0, 20] -> 3 regions (200, 200, 200 mm^2)
    segs = _rect_segs(0.0, 0.0, 20.0, 20.0) + _rect_segs(10.0, 0.0, 30.0, 20.0)
    contours = find_shaded_contours(segs)
    assert len(contours) == 3
    total_area = sum(c.area_mm2 for c in contours)
    assert total_area == pytest.approx(600.0, rel=1e-3)

    mid = pick_contour_at(contours, 15.0, 10.0)
    assert mid is not None
    assert mid.area_mm2 == pytest.approx(200.0, rel=1e-3)
    assert '"area_mm2":' in json.dumps(mid.to_dict())


def test_nested_hole_and_island_hierarchy_from_sketch() -> None:
    sk = Sketch("nested")
    # Outer 100x100 square
    a = sk.point(0.0 * mm, 0.0 * mm)
    b = sk.point(100.0 * mm, 0.0 * mm)
    c = sk.point(100.0 * mm, 100.0 * mm)
    d = sk.point(0.0 * mm, 100.0 * mm)
    sk.line(a, b)
    sk.line(b, c)
    sk.line(c, d)
    sk.line(d, a)
    # Inner hole circle R=30 centered at (50, 50)
    ctr = sk.point(50.0 * mm, 50.0 * mm)
    sk.circle(ctr, 30.0 * mm)
    # Center island circle R=10 centered at (50, 50)
    sk.circle(ctr, 10.0 * mm)

    contours = find_sketch_contours(sk, circle_segments=32)
    assert len(contours) == 3
    outer, hole, island = contours[0], contours[1], contours[2]
    assert outer.depth == 0 and outer.parent_id is None
    assert hole.depth == 1 and hole.parent_id == outer.contour_id
    assert island.depth == 2 and island.parent_id == hole.contour_id and island.is_island is True

    picked_island = pick_contour_at(contours, 50.0, 50.0)
    assert picked_island is not None and picked_island.contour_id == island.contour_id
    assert pick_contour_at(contours, 200.0, 200.0) is None
