"""Tests for kenforma.toolbox.occ_bevel_gear (pure-Python + @pytest.mark.occ)."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.toolbox.occ_bevel_gear import (
    BevelGearPairSpec,
    analyze_bevel_gear_pair,
    build_bevel_gear_solid_occ,
)
from kenforma.units import inch, mm


def test_straight_bevel_right_angle_geometry_forces_and_agma() -> None:
    spec = BevelGearPairSpec(
        outer_module=3.0 * mm,
        z_pinion=18,
        z_gear=36,
        face_width=18.0 * mm,
        pressure_angle_deg=20.0,
        spiral_angle_deg=0.0,
        shaft_angle_deg=90.0,
        pinion_torque_nm=60.0,
        pinion_rpm=1200.0,
        mounting_distance_pinion=60.0 * mm,
        mounting_distance_gear=40.0 * mm,
    )
    res = analyze_bevel_gear_pair(spec)
    assert res.pinion_pitch_diameter_mm == pytest.approx(54.0, abs=1e-12)
    assert res.gear_pitch_diameter_mm == pytest.approx(108.0, abs=1e-12)
    assert res.pinion_pitch_cone_deg + res.gear_pitch_cone_deg == pytest.approx(90.0, abs=1e-12)
    assert res.outer_cone_distance_mm == pytest.approx(0.5 * math.hypot(54.0, 108.0), rel=1e-12)
    assert res.face_width_ok is True
    assert res.mounting_ok is True

    # Right-angle mesh action-reaction symmetry: gear radial == pinion axial & vice versa
    assert res.gear_radial_force_n == pytest.approx(res.pinion_axial_force_n, rel=1e-12)
    assert res.gear_axial_force_n == pytest.approx(res.pinion_radial_force_n, rel=1e-12)
    assert res.agma_bending_stress_mpa > 0.0
    assert res.agma_contact_stress_mpa > 0.0
    assert json.loads(json.dumps(res.to_dict()))['gear_ratio'] == pytest.approx(2.0, rel=1e-12)


def test_spiral_bevel_thrust_sign_and_mounting_flag() -> None:
    s_ccw = BevelGearPairSpec(
        3.0 * mm, 16, 32, 16.0 * mm, spiral_angle_deg=35.0, hand='right', driving_direction='ccw',
        mounting_distance_pinion=10.0 * mm,
    )
    s_cw = BevelGearPairSpec(
        3.0 * mm, 16, 32, 16.0 * mm, spiral_angle_deg=35.0, hand='right', driving_direction='cw',
    )
    r_ccw, r_cw = analyze_bevel_gear_pair(s_ccw), analyze_bevel_gear_pair(s_cw)
    assert r_ccw.pinion_axial_force_n > r_cw.pinion_axial_force_n
    assert r_ccw.mounting_ok is False
    assert r_cw.mounting_ok is True


def test_inch_mm_parity_refusals_and_zero_occ_import_hygiene() -> None:
    s_mm = BevelGearPairSpec(2.54 * mm, 16, 32, 12.7 * mm)
    s_in = BevelGearPairSpec(0.1 * inch, 16, 32, 0.5 * inch)
    r_mm, r_in = analyze_bevel_gear_pair(s_mm), analyze_bevel_gear_pair(s_in)
    assert r_in.outer_cone_distance_mm == pytest.approx(r_mm.outer_cone_distance_mm, rel=1e-12)
    assert r_in.tangential_force_n == pytest.approx(r_mm.tangential_force_n, rel=1e-12)

    with pytest.raises(TypeError):
        analyze_bevel_gear_pair(BevelGearPairSpec(3.0, 18, 36, 18.0 * mm))
    with pytest.raises(ValueError, match='>= 10'):
        analyze_bevel_gear_pair(BevelGearPairSpec(3.0 * mm, 6, 36, 18.0 * mm))
    with pytest.raises(ValueError, match='outer_cone_distance'):
        analyze_bevel_gear_pair(BevelGearPairSpec(3.0 * mm, 18, 36, 60.0 * mm))

    code = (
        'import sys; '
        'import kenforma.toolbox.occ_bevel_gear as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "build_bevel_gear_solid_occ")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout


@pytest.mark.occ
def test_occ_straight_and_spiral_bevel_gear_solids() -> None:
    spec = BevelGearPairSpec(
        outer_module=3.0 * mm,
        z_pinion=16,
        z_gear=28,
        face_width=14.0 * mm,
        bore_diameter=10.0 * mm,
        hub_length=6.0 * mm,
    )
    pinion = build_bevel_gear_solid_occ(spec, is_gear=False)
    gear = build_bevel_gear_solid_occ(spec, is_gear=True)

    assert pinion.is_valid is True
    assert gear.is_valid is True
    assert pinion.volume_mm3 > 0.0
    assert gear.volume_mm3 > pinion.volume_mm3
    assert pinion.bbox_min_mm[2] == pytest.approx(-6.0, abs=0.05)
    assert json.loads(json.dumps(pinion.to_dict()))['is_valid'] is True

    spiral = build_bevel_gear_solid_occ(
        BevelGearPairSpec(3.0 * mm, 16, 28, 12.0 * mm, spiral_angle_deg=25.0, bore_diameter=10.0 * mm),
        is_gear=False,
    )
    assert spiral.is_valid is True
    assert spiral.volume_mm3 > 0.0
