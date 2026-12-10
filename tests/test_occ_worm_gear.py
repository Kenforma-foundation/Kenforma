"""Tests for kenforma.toolbox.occ_worm_gear (AGMA worm gear & lazy OCC B-Rep reducer)."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.toolbox.occ_worm_gear import (
    WormGearSpec,
    analyze_worm_gear_pair,
    build_worm_gear_pair_occ,
)
from kenforma.units import mm


def test_worm_gear_kinematics_efficiency_and_forces() -> None:
    spec = WormGearSpec(
        axial_module=4.0 * mm,
        worm_starts=2,
        gear_teeth=40,
        worm_pitch_diameter=44.0 * mm,
        gear_face_width=28.0 * mm,
        normal_pressure_angle_deg=20.0,
        worm_rpm=1500.0,
        input_power_kw=2.5,
    )
    res = analyze_worm_gear_pair(spec)
    assert res.velocity_ratio == pytest.approx(20.0, rel=1e-9)
    assert res.gear_pitch_diameter_mm == pytest.approx(160.0, rel=1e-9)
    assert res.center_distance_mm == pytest.approx(102.0, rel=1e-9)
    expected_lead_deg = math.degrees(math.atan((2 * 4.0) / 44.0))
    assert res.lead_angle_deg == pytest.approx(expected_lead_deg, rel=1e-9)
    assert 0.5 < res.meshing_efficiency < 0.95
    assert res.output_power_kw == pytest.approx(res.input_power_kw * res.meshing_efficiency, rel=1e-9)
    assert res.power_loss_kw == pytest.approx(res.input_power_kw - res.output_power_kw, rel=1e-9)
    assert res.worm_axial_force_n == pytest.approx(res.gear_tangential_force_n, rel=1e-9)
    assert res.gear_axial_force_n == pytest.approx(res.worm_tangential_force_n, rel=1e-9)
    assert res.worm_radial_force_n > 0.0
    assert res.agma_wear_load_capacity_n > 0.0
    assert res.wear_safety_factor > 1.0
    payload = json.loads(json.dumps(res.to_dict()))
    assert payload['center_distance_mm'] == pytest.approx(102.0, rel=1e-9)


def test_self_locking_vs_backdrivable_and_friction_sensitivity() -> None:
    low_lead = analyze_worm_gear_pair(WormGearSpec(
        axial_module=3.0 * mm, worm_starts=1, gear_teeth=40,
        worm_pitch_diameter=45.0 * mm, gear_face_width=24.0 * mm,
        friction_coeff=0.12,
    ))
    high_lead = analyze_worm_gear_pair(WormGearSpec(
        axial_module=3.0 * mm, worm_starts=4, gear_teeth=40,
        worm_pitch_diameter=45.0 * mm, gear_face_width=24.0 * mm,
        friction_coeff=0.12,
    ))
    assert low_lead.is_self_locking is True
    assert high_lead.is_self_locking is False
    assert high_lead.meshing_efficiency > low_lead.meshing_efficiency


def test_thermal_fan_cooling_reduces_oil_temperature() -> None:
    base = analyze_worm_gear_pair(WormGearSpec(
        axial_module=4.0 * mm, worm_starts=1, gear_teeth=30,
        worm_pitch_diameter=44.0 * mm, gear_face_width=26.0 * mm,
        input_power_kw=3.0, housing_area_m2=0.35, fan_cooled=False,
    ))
    cooled = analyze_worm_gear_pair(WormGearSpec(
        axial_module=4.0 * mm, worm_starts=1, gear_teeth=30,
        worm_pitch_diameter=44.0 * mm, gear_face_width=26.0 * mm,
        input_power_kw=3.0, housing_area_m2=0.35, fan_cooled=True,
    ))
    assert cooled.thermal_capacity_kw > base.thermal_capacity_kw
    assert cooled.estimated_oil_temp_c < base.estimated_oil_temp_c


def test_validation_rejects_bare_numbers_and_invalid_geometry() -> None:
    with pytest.raises(TypeError, match='length Quantity'):
        analyze_worm_gear_pair(WormGearSpec(4.0, 1, 30, 40.0 * mm, 24.0 * mm))
    with pytest.raises(ValueError, match='>= 12'):
        analyze_worm_gear_pair(WormGearSpec(4.0 * mm, 1, 8, 40.0 * mm, 24.0 * mm))
    with pytest.raises(ValueError, match='too small'):
        analyze_worm_gear_pair(WormGearSpec(10.0 * mm, 1, 20, 20.0 * mm, 20.0 * mm))


def test_zero_occ_qt_opengl_import_hygiene() -> None:
    code = (
        'import sys; '
        'import kenforma.toolbox.occ_worm_gear as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "build_worm_gear_pair_occ")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout


@pytest.mark.occ
def test_build_worm_gear_pair_occ_valid_brep_and_center_distance() -> None:
    spec = WormGearSpec(
        axial_module=4.0 * mm,
        worm_starts=1,
        gear_teeth=24,
        worm_pitch_diameter=40.0 * mm,
        gear_face_width=24.0 * mm,
        worm_bore_diameter=12.0 * mm,
        gear_bore_diameter=20.0 * mm,
    )
    built = build_worm_gear_pair_occ(spec)
    assert built.is_valid is True
    assert built.worm_volume_mm3 > 0.0
    assert built.gear_volume_mm3 > 0.0
    assert built.total_volume_mm3 == pytest.approx(built.worm_volume_mm3 + built.gear_volume_mm3, rel=1e-9)
    assert built.center_distance_mm == pytest.approx(68.0, rel=1e-9)

    # Bounding box spans worm outer radius in -Y to gear throat radius at +Y = C + r_gt.
    r_wo = 0.5 * built.analysis.worm_outer_diameter_mm
    r_gt = 0.5 * built.analysis.gear_throat_diameter_mm
    assert built.bbox_min_mm[1] == pytest.approx(-r_wo, abs=0.5)
    assert built.bbox_max_mm[1] == pytest.approx(built.center_distance_mm + r_gt, abs=0.5)

    payload = json.loads(json.dumps(built.to_dict()))
    assert payload['is_valid'] is True
    assert payload['total_volume_mm3'] > 0.0
