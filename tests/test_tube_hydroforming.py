"""Tests for tube hydroforming process window, FLD thinning & press tonnage."""

from __future__ import annotations

import json

import pytest

from kenforma.sheet_metal.tube_hydroforming import (
    TUBE_HYDROFORM_PRESETS,
    TubeHydroformSpec,
    analyze_tube_hydroforming,
)
from kenforma.units import mm


def test_tube_hydroform_presets_and_json_roundtrip() -> None:
    for name, spec in TUBE_HYDROFORM_PRESETS.items():
        res = analyze_tube_hydroforming(spec)
        assert res.yield_pressure_mpa > 0.0, name
        assert res.burst_max_pressure_mpa > res.wrinkling_min_pressure_mpa, name
        assert res.final_wall_thickness_mm > 0.0, name
        assert res.clamp_tonnage_kn > 0.0, name
        assert res.axial_punch_force_kn > 0.0, name
        assert res.in_safe_process_window is True, name
        payload = json.dumps(res.to_dict())
        assert '"in_safe_process_window": true' in payload


def test_axial_feed_reduces_wall_thinning() -> None:
    base = TUBE_HYDROFORM_PRESETS["automotive_subframe_hsla"]
    no_feed = TubeHydroformSpec(
        outer_diameter=base.outer_diameter,
        wall_thickness=base.wall_thickness,
        tube_length=base.tube_length,
        expansion_zone_length=base.expansion_zone_length,
        target_expansion_ratio=base.target_expansion_ratio,
        die_corner_radius=base.die_corner_radius,
        axial_feed_stroke=0.0 * mm,
        applied_pressure_mpa=base.applied_pressure_mpa,
        material=base.material,
    )
    r_feed = analyze_tube_hydroforming(base)
    r_zero = analyze_tube_hydroforming(no_feed)
    assert r_feed.thinning_pct < r_zero.thinning_pct
    assert r_feed.final_wall_thickness_mm > r_zero.final_wall_thickness_mm


def test_excessive_pressure_causes_burst_failure() -> None:
    base = TUBE_HYDROFORM_PRESETS["aluminum_6061_frame_rail"]
    over = TubeHydroformSpec(
        outer_diameter=base.outer_diameter,
        wall_thickness=base.wall_thickness,
        tube_length=base.tube_length,
        expansion_zone_length=base.expansion_zone_length,
        target_expansion_ratio=base.target_expansion_ratio,
        die_corner_radius=base.die_corner_radius,
        axial_feed_stroke=base.axial_feed_stroke,
        applied_pressure_mpa=400.0,
        material=base.material,
    )
    res = analyze_tube_hydroforming(over)
    assert res.burst_safety_factor < 1.0
    assert res.in_safe_process_window is False


def test_validation_rejects_bare_numbers() -> None:
    with pytest.raises(TypeError):
        TubeHydroformSpec(outer_diameter=60.0).validate()  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        TubeHydroformSpec(target_expansion_ratio=0.95).validate()
