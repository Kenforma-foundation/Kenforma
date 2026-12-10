"""Tests for 5-axis swarf/flank milling kinematics, rotary IK & gouge analysis."""

from __future__ import annotations

import json

import pytest

from kenforma.cam.five_axis_swarf import (
    FIVE_AXIS_SWARF_PRESETS,
    ImpellerBladeSpec,
    SwarfToolSpec,
    plan_five_axis_swarf,
)
from kenforma.units import mm


def test_five_axis_swarf_presets_valid_and_json_roundtrip() -> None:
    for name, (blade, tool) in FIVE_AXIS_SWARF_PRESETS.items():
        res = plan_five_axis_swarf(blade, tool)
        assert res.station_count == blade.n_stations, name
        assert res.blade_height_mm > 20.0, name
        assert res.flute_length_adequate is True, name
        assert res.gouge_free is True, name
        assert res.max_scallop_height_um > 0.0, name
        assert res.max_rotary_step_deg < 45.0, name
        payload = json.dumps(res.to_dict())
        assert '"gouge_free": true' in payload


def test_more_stepover_passes_reduces_scallop() -> None:
    blade, tool_1 = FIVE_AXIS_SWARF_PRESETS["titanium_impeller_flank"]
    tool_4 = SwarfToolSpec(
        cutter_diameter=tool_1.cutter_diameter,
        flute_length=tool_1.flute_length,
        taper_half_angle_deg=tool_1.taper_half_angle_deg,
        lead_angle_deg=tool_1.lead_angle_deg,
        stepover_passes=4,
        kinematic_config=tool_1.kinematic_config,
    )
    r1 = plan_five_axis_swarf(blade, tool_1)
    r4 = plan_five_axis_swarf(blade, tool_4)
    assert r4.max_scallop_height_um < r1.max_scallop_height_um


def test_oversized_cutter_triggers_gouge_flag() -> None:
    blade, _ = FIVE_AXIS_SWARF_PRESETS["inconel_shrouded_blade"]
    huge_tool = SwarfToolSpec(cutter_diameter=16.0 * mm, flute_length=35.0 * mm)
    res = plan_five_axis_swarf(blade, huge_tool)
    assert res.gouge_free is False
    assert res.min_gouge_clearance_mm < 0.0


def test_validation_rejects_bare_numbers_and_bad_config() -> None:
    with pytest.raises(TypeError):
        SwarfToolSpec(cutter_diameter=10.0).validate()  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        SwarfToolSpec(kinematic_config="XY_invalid").validate()
    with pytest.raises(ValueError):
        ImpellerBladeSpec(hub_radius=60.0 * mm, shroud_radius=50.0 * mm).validate()
