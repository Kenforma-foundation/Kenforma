"""Tests for multi-station progressive-die strip layout and CoP balance planner."""

from __future__ import annotations

import pytest

from kenforma.sheet_metal.progressive_strip_planner import (
    DieStationOp,
    StationOpKind,
    StripCoilSpec,
    plan_progressive_strip,
)


def test_balanced_progressive_strip_plan() -> None:
    coil = StripCoilSpec(
        material_name="CRS-1008",
        thickness_mm=1.2,
        strip_width_mm=80.0,
        pitch_mm=45.0,
        part_flat_area_mm2=2500.0,
    )
    ops = [
        DieStationOp("PILOT-1", 1, StationOpKind.PILOT, (0.0, 0.0), cut_perimeter_mm=30.0),
        DieStationOp("PIERCE-2", 2, StationOpKind.PIERCE, (0.0, 0.0), cut_perimeter_mm=65.0),
        DieStationOp("BEND-3", 3, StationOpKind.BEND, (0.0, 0.0), bend_length_mm=50.0),
        DieStationOp("FORM-4", 4, StationOpKind.FORM, (0.0, 0.0), bend_length_mm=40.0),
        DieStationOp("CUTOFF-5", 5, StationOpKind.CUTOFF, (0.0, 0.0), cut_perimeter_mm=85.0),
    ]
    plan = plan_progressive_strip(coil, ops, max_cop_offset_pct=15.0)
    assert plan.n_stations == 5
    assert plan.has_pilot_station is True
    assert plan.cop_balanced is True
    assert plan.total_tonnage_kn > 50.0
    assert plan.recommended_press_tonnage_kn > plan.total_tonnage_kn
    assert 60.0 < plan.material_utilization_pct < 75.0


def test_unbalanced_strip_warns_and_determinism() -> None:
    coil = StripCoilSpec()
    ops = [
        DieStationOp("P1", 1, StationOpKind.PIERCE, (0.0, 25.0), cut_perimeter_mm=180.0),
        DieStationOp("P4", 4, StationOpKind.BEND, (0.0, 0.0), bend_length_mm=15.0),
    ]
    p1 = plan_progressive_strip(coil, ops)
    p2 = plan_progressive_strip(coil, ops)
    assert p1.sha256 == p2.sha256
    assert p1.has_pilot_station is False
    assert p1.cop_balanced is False
    assert len(p1.warnings) == 2

    with pytest.raises(ValueError):
        plan_progressive_strip(coil, [])
