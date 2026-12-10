"""Tests for multi-stage spur, helical, and planetary gear-train synthesis."""

from __future__ import annotations

import pytest

from kenforma.assembly.gear_train_synthesizer import (
    GearMaterial,
    GearStageKind,
    solve_profile_shifted_center_distance,
    synthesize_gear_train,
)


def test_two_stage_spur_synthesis_meets_ratio_and_agma() -> None:
    res = synthesize_gear_train(
        target_ratio=12.0,
        input_torque_nm=35.0,
        input_rpm=1800.0,
        kind=GearStageKind.SPUR,
        min_sf=1.8,
        min_sh=1.25,
    )
    assert len(res.stages) == 2
    assert res.ratio_error_pct < 2.5
    assert res.min_safety_bending >= 1.8
    assert res.min_safety_contact >= 1.25
    assert 0.94 < res.overall_efficiency < 0.99
    assert res.estimated_mass_kg > 0.1


def test_helical_gear_train_synthesis() -> None:
    res = synthesize_gear_train(
        target_ratio=4.0,
        input_torque_nm=50.0,
        input_rpm=1200.0,
        kind=GearStageKind.HELICAL,
        helix_angle_deg=18.0,
    )
    assert len(res.stages) == 1
    st = res.stages[0]
    assert st.helix_angle_deg == 18.0
    assert st.z_pinion >= 14
    assert res.ratio_error_pct < 3.0


def test_planetary_stage_assembly_and_clearance_rules() -> None:
    res = synthesize_gear_train(
        target_ratio=5.0,
        input_torque_nm=60.0,
        input_rpm=2000.0,
        kind=GearStageKind.PLANETARY,
    )
    assert len(res.stages) == 1
    st = res.stages[0]
    assert st.z_ring is not None
    assert st.n_planets == 3
    assert (st.z_pinion + st.z_ring) % st.n_planets == 0
    assert st.z_ring == st.z_pinion + 2 * st.z_gear
    assert abs(st.stage_ratio - (1.0 + st.z_ring / st.z_pinion)) < 1e-9


def test_profile_shifted_center_distance_increases_for_positive_shift() -> None:
    cd0, aw0 = solve_profile_shifted_center_distance(2.0, 20, 40, x1=0.0, x2=0.0)
    cd_pos, aw_pos = solve_profile_shifted_center_distance(2.0, 20, 40, x1=0.3, x2=0.2)
    assert abs(cd0 - 60.0) < 1e-9
    assert abs(aw0 - 20.0) < 1e-9
    assert cd_pos > cd0
    assert aw_pos > aw0


def test_determinism_and_validation() -> None:
    mat = GearMaterial(name="CaseHard-8620", allowable_bending_mpa=400.0, allowable_contact_mpa=1300.0)
    r1 = synthesize_gear_train(18.0, input_torque_nm=25.0, material=mat)
    r2 = synthesize_gear_train(18.0, input_torque_nm=25.0, material=mat)
    assert r1.sha256 == r2.sha256
    with pytest.raises(ValueError):
        synthesize_gear_train(0.8)
    with pytest.raises(ValueError):
        synthesize_gear_train(4.0, input_torque_nm=-10.0)
