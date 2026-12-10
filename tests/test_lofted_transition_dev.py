"""Tests for sheet-metal lofted transition flat-pattern development."""

from __future__ import annotations

import pytest

from kenforma.sheet_metal.lofted_transition_dev import (
    LoftedTransitionSpec,
    develop_lofted_transition,
)


def test_square_to_round_conserves_surface_area() -> None:
    spec = LoftedTransitionSpec(
        base_width_mm=120.0,
        base_depth_mm=120.0,
        top_diameter_mm=60.0,
        height_mm=90.0,
        segments_per_quadrant=4,
    )
    dev = develop_lofted_transition(spec)
    assert dev.total_bend_count == 19
    assert dev.flat_area_mm2 > 20000.0
    assert dev.area_conservation_err_pct < 1e-4
    assert dev.blank_bbox_mm[0] > 100.0 and dev.blank_bbox_mm[1] > 100.0
    assert all(b.length_mm > 50.0 for b in dev.bend_lines)


def test_eccentric_oblong_transition_and_determinism() -> None:
    spec = LoftedTransitionSpec(
        base_width_mm=140.0,
        base_depth_mm=90.0,
        top_diameter_mm=50.0,
        top_oblong_straight_mm=30.0,
        height_mm=80.0,
        eccentricity_xy_mm=(15.0, -10.0),
        segments_per_quadrant=3,
    )
    d1 = develop_lofted_transition(spec)
    d2 = develop_lofted_transition(spec)
    assert d1.sha256 == d2.sha256
    assert d1.area_conservation_err_pct < 1e-4
    assert d1.total_bend_count == 15


def test_invalid_transition_spec_raises() -> None:
    with pytest.raises(ValueError):
        LoftedTransitionSpec(base_width_mm=-10.0)
    with pytest.raises(ValueError):
        LoftedTransitionSpec(segments_per_quadrant=1)
