"""Tests for collision-free radial/magnetic BOM balloon auto-placer."""

from __future__ import annotations

import pytest

from kenforma.drawing.bom_balloon_sync import (
    BomPartAnchor,
    place_bom_balloons,
)


def test_radial_and_magnetic_balloons_are_overlap_free() -> None:
    anchors = [
        BomPartAnchor(1, "KF-BODY-01", "Main Housing", 1, (50.0, 50.0)),
        BomPartAnchor(2, "KF-CAP-02", "End Cover", 1, (52.0, 51.0)),
        BomPartAnchor(3, "KF-BOLT-M6", "Socket Cap Screw", 6, (53.0, 50.5)),
        BomPartAnchor(4, "KF-ORING-12", "Viton O-Ring", 2, (48.0, 52.0)),
        BomPartAnchor(5, "KF-SHAFT-01", "Drive Shaft", 1, (51.0, 48.0)),
    ]
    rad = place_bom_balloons(anchors, mode="radial", balloon_radius_mm=7.0)
    assert rad.overlap_free is True
    assert rad.min_balloon_clearance_mm >= 0.0
    assert rad.total_bom_items == 5
    assert rad.total_part_qty == 11
    assert "<svg" in rad.svg_text and "BOM_SYNC_COUNT=5" in rad.svg_text

    mag = place_bom_balloons(anchors, mode="magnetic_top", balloon_radius_mm=7.0)
    assert mag.overlap_free is True
    assert len({round(b.center_xy_mm[1], 3) for b in mag.balloons}) == 1


def test_determinism_and_validation() -> None:
    anchors = [BomPartAnchor(1, "P1", "Part", 2, (10.0, 10.0))]
    r1 = place_bom_balloons(anchors)
    r2 = place_bom_balloons(anchors)
    assert r1.sha256 == r2.sha256

    with pytest.raises(ValueError):
        place_bom_balloons([])
    with pytest.raises(ValueError):
        place_bom_balloons(anchors, mode="invalid")
