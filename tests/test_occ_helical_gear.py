"""Tests for OCC Helical Involute Gear & Parallel-Shaft Mesh Builder."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.toolbox.occ_helical_gear import (
    HelicalGearSpec,
    analyze_helical_gear_mesh,
    build_helical_gear_pair_mesh,
    build_helical_gear_solid,
)
from kenforma.units import degree, inch, mm


# ---------------------------------------------------------------------------
# Plain-tier tests (zero OCC / PyQt6 / OpenGL required)
# ---------------------------------------------------------------------------


def test_import_has_zero_occ_pyqt_opengl_footprint() -> None:
    """Importing occ_helical_gear in a fresh interpreter must load zero OCC/Qt/GL."""
    code = (
        'import sys\n'
        'import kenforma.toolbox.occ_helical_gear\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_helical_gear_spec_geometry_and_twist_signs() -> None:
    """Verify transverse module, pressure angle, diameters, lead, twist, and overlap."""
    pinion = HelicalGearSpec(
        normal_module=2.0 * mm,
        z_teeth=12,
        face_width=16.0 * mm,
        helix_angle_deg=20.0,
        pressure_angle_deg=20.0,
        hand='right',
        bore_diameter=8.0 * mm,
    )
    beta = math.radians(20.0)
    alpha_n = math.radians(20.0)
    expected_mt = 2.0 / math.cos(beta)
    expected_at_deg = math.degrees(math.atan(math.tan(alpha_n) / math.cos(beta)))
    expected_dp = expected_mt * 12
    expected_lead = math.pi * expected_dp / math.tan(beta)
    expected_twist = 2.0 * math.pi * 16.0 / expected_lead
    expected_overlap = (16.0 * math.sin(beta)) / (math.pi * 2.0)

    assert pinion.transverse_module_mm == pytest.approx(expected_mt, rel=1e-9)
    assert pinion.transverse_pressure_angle_deg == pytest.approx(expected_at_deg, rel=1e-9)
    assert pinion.pitch_diameter_mm == pytest.approx(expected_dp, rel=1e-9)
    assert pinion.outer_diameter_mm == pytest.approx(expected_dp + 4.0, rel=1e-9)
    assert pinion.root_diameter_mm == pytest.approx(expected_dp - 5.0, rel=1e-9)
    assert pinion.base_diameter_mm == pytest.approx(
        expected_dp * math.cos(math.radians(expected_at_deg)), rel=1e-9
    )
    assert pinion.helical_lead_mm == pytest.approx(expected_lead, rel=1e-9)
    assert pinion.total_twist_rad == pytest.approx(expected_twist, rel=1e-9)
    assert pinion.total_twist_rad > 0.0
    assert pinion.overlap_ratio == pytest.approx(expected_overlap, rel=1e-9)

    left_gear = HelicalGearSpec(
        normal_module=2.0 * mm,
        z_teeth=12,
        face_width=16.0 * mm,
        helix_angle_deg=20.0,
        pressure_angle_deg=20.0,
        hand='left',
    )
    assert left_gear.total_twist_rad == pytest.approx(-expected_twist, rel=1e-9)


def test_spur_degenerate_zero_helix_angle() -> None:
    """Zero helix angle produces infinite lead, zero twist, and allows equal hand."""
    g1 = HelicalGearSpec(2.0 * mm, 12, 16.0 * mm, helix_angle_deg=0.0, hand='right')
    g2 = HelicalGearSpec(2.0 * mm, 18, 16.0 * mm, helix_angle_deg=0.0, hand='right')
    assert math.isinf(g1.helical_lead_mm)
    assert g1.total_twist_rad == 0.0
    assert g1.overlap_ratio == 0.0
    assert g1.to_dict()['helical_lead_mm'] is None

    res = analyze_helical_gear_mesh(g1, g2, input_torque_nm=15.0)
    assert res.axial_thrust_force_n == pytest.approx(0.0, abs=1e-12)
    assert res.center_distance_mm == pytest.approx(30.0, rel=1e-9)


def test_helical_mesh_analysis_forces_contact_and_agma() -> None:
    """Verify exact center distance, F_t/F_r/F_a, contact ratios, and AGMA stresses."""
    pinion = HelicalGearSpec(2.0 * mm, 12, 16.0 * mm, helix_angle_deg=20.0, hand='right')
    gear = HelicalGearSpec(2.0 * mm, 18, 16.0 * mm, helix_angle_deg=20.0, hand='left')
    res = analyze_helical_gear_mesh(pinion, gear, input_torque_nm=25.0)

    beta = math.radians(20.0)
    alpha_t = math.radians(pinion.transverse_pressure_angle_deg)
    expected_cd = 0.5 * pinion.transverse_module_mm * (12 + 18)
    expected_ft = (2000.0 * 25.0) / pinion.pitch_diameter_mm

    assert res.center_distance_mm == pytest.approx(expected_cd, rel=1e-9)
    assert res.gear_ratio == pytest.approx(1.5, rel=1e-9)
    assert res.tangential_force_n == pytest.approx(expected_ft, rel=1e-9)
    assert res.radial_force_n == pytest.approx(expected_ft * math.tan(alpha_t), rel=1e-9)
    assert res.axial_thrust_force_n == pytest.approx(expected_ft * math.tan(beta), rel=1e-9)
    assert res.transverse_contact_ratio > 1.0
    assert res.overlap_ratio > 0.0
    assert res.total_contact_ratio == pytest.approx(
        res.transverse_contact_ratio + res.overlap_ratio, rel=1e-9
    )
    assert res.lewis_bending_stress_mpa > 0.0
    assert res.hertz_contact_stress_mpa > 0.0

    payload = json.loads(json.dumps(res.to_dict()))
    assert payload['pinion_z'] == 12
    assert payload['gear_z'] == 18


def test_inch_and_mm_unit_parity() -> None:
    """Equivalent specs in inches and millimeters must yield identical results."""
    p_mm = HelicalGearSpec(2.54 * mm, 14, 25.4 * mm, helix_angle_deg=15.0, hand='right', bore_diameter=12.7 * mm)
    g_mm = HelicalGearSpec(2.54 * mm, 21, 25.4 * mm, helix_angle_deg=15.0, hand='left', bore_diameter=12.7 * mm)
    p_in = HelicalGearSpec(0.1 * inch, 14, 1.0 * inch, helix_angle_deg=15.0, hand='right', bore_diameter=0.5 * inch)
    g_in = HelicalGearSpec(0.1 * inch, 21, 1.0 * inch, helix_angle_deg=15.0, hand='left', bore_diameter=0.5 * inch)

    r_mm = analyze_helical_gear_mesh(p_mm, g_mm, input_torque_nm=40.0)
    r_in = analyze_helical_gear_mesh(p_in, g_in, input_torque_nm=40.0)

    assert r_in.center_distance_mm == pytest.approx(r_mm.center_distance_mm, rel=1e-9)
    assert r_in.axial_thrust_force_n == pytest.approx(r_mm.axial_thrust_force_n, rel=1e-9)
    assert r_in.total_contact_ratio == pytest.approx(r_mm.total_contact_ratio, rel=1e-9)
    assert r_in.hertz_contact_stress_mpa == pytest.approx(r_mm.hertz_contact_stress_mpa, rel=1e-9)


def test_refusals_pint_types_and_same_hand_mesh() -> None:
    """Verify strict Pint TypeError and ValueError refusals."""
    with pytest.raises(TypeError):
        HelicalGearSpec(2.0, 12, 16.0 * mm)  # bare float normal_module
    with pytest.raises(TypeError):
        HelicalGearSpec(2.0 * mm, 12, 16.0)  # bare float face_width
    with pytest.raises(TypeError):
        HelicalGearSpec(2.0 * degree, 12, 16.0 * mm)  # wrong dimensionality
    with pytest.raises(TypeError):
        HelicalGearSpec(2.0 * mm, 12, 16.0 * mm, bore_diameter=8.0)  # bare float bore
    with pytest.raises(TypeError):
        HelicalGearSpec(2.0 * mm, True, 16.0 * mm)  # bool tooth count

    with pytest.raises(ValueError, match='hand'):
        HelicalGearSpec(2.0 * mm, 12, 16.0 * mm, hand='ambidextrous')
    with pytest.raises(ValueError, match='helix_angle_deg'):
        HelicalGearSpec(2.0 * mm, 12, 16.0 * mm, helix_angle_deg=60.0)
    with pytest.raises(ValueError, match='bore_diameter'):
        HelicalGearSpec(2.0 * mm, 12, 16.0 * mm, bore_diameter=25.0 * mm)

    p1 = HelicalGearSpec(2.0 * mm, 12, 16.0 * mm, helix_angle_deg=20.0, hand='right')
    p2_same = HelicalGearSpec(2.0 * mm, 18, 16.0 * mm, helix_angle_deg=20.0, hand='right')
    with pytest.raises(ValueError, match='opposite hands'):
        analyze_helical_gear_mesh(p1, p2_same, input_torque_nm=20.0)

    p2_bad_mod = HelicalGearSpec(2.5 * mm, 18, 16.0 * mm, helix_angle_deg=20.0, hand='left')
    with pytest.raises(ValueError, match='Normal modules must match'):
        analyze_helical_gear_mesh(p1, p2_bad_mod, input_torque_nm=20.0)

    p2_bad_beta = HelicalGearSpec(2.0 * mm, 18, 16.0 * mm, helix_angle_deg=15.0, hand='left')
    with pytest.raises(ValueError, match='Helix angles must match'):
        analyze_helical_gear_mesh(p1, p2_bad_beta, input_torque_nm=20.0)

    p2_ok = HelicalGearSpec(2.0 * mm, 18, 16.0 * mm, helix_angle_deg=20.0, hand='left')
    with pytest.raises(ValueError, match='input_torque_nm'):
        analyze_helical_gear_mesh(p1, p2_ok, input_torque_nm=-5.0)


# ---------------------------------------------------------------------------
# OCC B-Rep geometry tests
# ---------------------------------------------------------------------------


@pytest.mark.occ
def test_build_helical_gear_solid_valid_bbox_and_volume() -> None:
    """Build right-hand pinion & left-hand gear solids and verify BRepCheck, bbox, volume."""
    pinion_spec = HelicalGearSpec(
        normal_module=2.0 * mm,
        z_teeth=12,
        face_width=16.0 * mm,
        helix_angle_deg=20.0,
        pressure_angle_deg=20.0,
        hand='right',
        bore_diameter=8.0 * mm,
    )
    gear_spec = HelicalGearSpec(
        normal_module=2.0 * mm,
        z_teeth=18,
        face_width=16.0 * mm,
        helix_angle_deg=20.0,
        pressure_angle_deg=20.0,
        hand='left',
        bore_diameter=10.0 * mm,
    )

    for spec in (pinion_spec, gear_spec):
        res = build_helical_gear_solid(spec, twist_sections=5)
        assert res.is_valid is True
        xmin, ymin, zmin, xmax, ymax, zmax = res.bbox_mm
        assert (zmax - zmin) == pytest.approx(spec.face_width_mm, abs=1e-3)
        assert zmin == pytest.approx(0.0, abs=1e-3)
        assert (xmax - xmin) == pytest.approx(spec.outer_diameter_mm, rel=0.03)
        assert (ymax - ymin) == pytest.approx(spec.outer_diameter_mm, rel=0.03)
        assert res.volume_mm3 == pytest.approx(res.analytical_volume_mm3, rel=0.03)

        # JSON roundtrip without OCC handles
        roundtrip = json.loads(json.dumps(res.to_dict()))
        assert roundtrip['is_valid'] is True
        assert roundtrip['twist_sections'] == 5


@pytest.mark.occ
def test_build_helical_gear_pair_mesh_and_json_roundtrip() -> None:
    """Build full mated parallel-shaft helical pair, verify BRepCheck & placement."""
    pinion_spec = HelicalGearSpec(
        normal_module=2.0 * mm,
        z_teeth=12,
        face_width=16.0 * mm,
        helix_angle_deg=20.0,
        pressure_angle_deg=20.0,
        hand='right',
        bore_diameter=8.0 * mm,
    )
    gear_spec = HelicalGearSpec(
        normal_module=2.0 * mm,
        z_teeth=18,
        face_width=16.0 * mm,
        helix_angle_deg=20.0,
        pressure_angle_deg=20.0,
        hand='left',
        bore_diameter=10.0 * mm,
    )

    mesh = build_helical_gear_pair_mesh(
        pinion_spec,
        gear_spec,
        input_torque_nm=25.0,
        twist_sections=5,
    )
    assert mesh.both_valid is True
    assert mesh.pinion.is_valid is True
    assert mesh.gear.is_valid is True

    g_xmin, _, g_zmin, g_xmax, _, g_zmax = mesh.gear.bbox_mm
    gear_center_x = 0.5 * (g_xmin + g_xmax)
    assert gear_center_x == pytest.approx(mesh.center_distance_mm, abs=0.5)
    assert (g_zmax - g_zmin) == pytest.approx(16.0, abs=1e-3)
    assert mesh.gear.volume_mm3 == pytest.approx(mesh.gear.analytical_volume_mm3, rel=0.03)

    payload = json.loads(json.dumps(mesh.to_dict()))
    assert payload['both_valid'] is True
    assert payload['center_distance_mm'] == pytest.approx(mesh.center_distance_mm, rel=1e-5)
    assert payload['analysis']['axial_thrust_force_n'] > 0.0
