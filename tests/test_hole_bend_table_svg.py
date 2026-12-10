"""Tests for datum-origin X/Y hole table and sheet-metal bend table SVG renderer."""

from __future__ import annotations

import pytest

from kenforma.drawing.hole_bend_table_svg import (
    BendFeatureInput,
    HoleFeatureInput,
    build_hole_and_bend_tables,
)


def test_hole_and_bend_tables_auto_tag_and_render_svg() -> None:
    holes = [
        HoleFeatureInput(30.0, 20.0, 6.5, "THRU"),
        HoleFeatureInput(10.0, 20.0, 6.5, "THRU"),
        HoleFeatureInput(20.0, 40.0, 10.0, "CBORE 16x5"),
    ]
    bends = [
        BendFeatureInput("UP", 90.0, 2.0, 80.0),
        BendFeatureInput("DOWN", 45.0, 2.5, 60.0),
    ]
    bundle = build_hole_and_bend_tables(holes, bends, datum_origin_xy_mm=(10.0, 10.0))
    assert [r.tag for r in bundle.hole_rows] == ["A1", "A2", "B1"]
    assert bundle.hole_rows[0].x_rel_mm == 0.0
    assert bundle.hole_rows[0].y_rel_mm == 10.0
    assert [b.tag for b in bundle.bend_rows] == ["B1", "B2"]
    assert "<svg" in bundle.svg_text and "</svg>" in bundle.svg_text
    assert "HOLE TABLE (MM)" in bundle.svg_text
    assert "BEND TABLE (MM / DEG)" in bundle.svg_text
    assert "Ø6.50" in bundle.svg_text


def test_determinism_and_validation() -> None:
    holes = [HoleFeatureInput(5.0, 5.0, 4.0)]
    b1 = build_hole_and_bend_tables(holes)
    b2 = build_hole_and_bend_tables(holes)
    assert b1.sha256 == b2.sha256
    assert "BEND TABLE" not in b1.svg_text

    with pytest.raises(ValueError):
        HoleFeatureInput(0.0, 0.0, -2.0)
    with pytest.raises(ValueError):
        BendFeatureInput("LEFT", 90.0, 2.0, 50.0)
