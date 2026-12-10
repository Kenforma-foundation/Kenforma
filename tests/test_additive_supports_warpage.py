"""Tests for Additive Manufacturing v5: Supports, Overhangs & Thermal Warpage Risk."""

from __future__ import annotations

import json
import subprocess
import sys

import numpy as np
import pytest

from kenforma.additive.supports_warpage import (
    ThermalWarpageSpec,
    assess_thermal_warpage_risk,
    classify_overhangs,
    estimate_support_plan,
    warpage_material_preset,
)
from kenforma.units import degree, inch, mm


def _make_box_mesh(x0: float, y0: float, z0: float, dx: float, dy: float, dz: float):
    """Build a closed, outward-oriented triangle mesh for an axis-aligned box."""
    x1, y1, z1 = x0 + dx, y0 + dy, z0 + dz
    verts = np.array([
        [x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
        [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1],
    ], dtype=float)
    faces = np.array([
        [0, 2, 1], [0, 3, 2],  # bottom (-Z)
        [4, 5, 6], [4, 6, 7],  # top (+Z)
        [0, 1, 5], [0, 5, 4],  # front (-Y)
        [2, 3, 7], [2, 7, 6],  # back (+Y)
        [0, 4, 7], [0, 7, 3],  # left (-X)
        [1, 2, 6], [1, 6, 5],  # right (+X)
    ], dtype=int)
    return verts, faces


def test_import_has_zero_occ_pyqt_opengl_footprint() -> None:
    """Importing supports_warpage in a fresh interpreter must pull zero OCC/Qt/GL."""
    code = (
        'import sys\n'
        'import kenforma.additive.supports_warpage\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_overhang_classifier_grounded_vs_floating_box() -> None:
    """Grounded box has 0 overhangs; floating box bottom face is 100% overhang."""
    v_bed, f_bed = _make_box_mesh(0.0, 0.0, 0.0, 20.0, 10.0, 15.0)
    res_bed = classify_overhangs(v_bed, f_bed, critical_angle_deg=45.0, build_plate_z=0.0 * mm)
    assert res_bed.overhang_face_count == 0
    assert res_bed.overhang_area_mm2 == 0.0
    assert res_bed.min_overhang_angle_deg is None

    # Floating box at z=10 mm: bottom face area = 200 mm2, height = 10 mm -> raw vol = 2000 mm3
    v_flt, f_flt = _make_box_mesh(0.0, 0.0, 10.0, 20.0, 10.0, 15.0)
    res_flt = classify_overhangs(v_flt, f_flt, critical_angle_deg=45.0, build_plate_z=0.0 * mm)
    assert res_flt.overhang_face_count == 2
    assert res_flt.overhang_area_mm2 == pytest.approx(200.0, rel=1e-9)
    assert res_flt.projected_xy_area_mm2 == pytest.approx(200.0, rel=1e-9)
    assert res_flt.mean_support_height_mm == pytest.approx(10.0, rel=1e-9)
    assert res_flt.max_support_height_mm == pytest.approx(10.0, rel=1e-9)
    assert res_flt.min_overhang_angle_deg == pytest.approx(0.0, abs=1e-9)
    assert res_flt.raw_column_volume_mm3 == pytest.approx(2000.0, rel=1e-9)


def test_overhang_classifier_sloped_downskin_threshold() -> None:
    """A 30-deg downskin triggers at 45-deg threshold but not at 25-deg threshold."""
    # Downward-facing triangle tilted 30 deg from horizontal: dz/dx = tan(30 deg)
    dz = 10.0 * np.tan(np.radians(30.0))
    verts = np.array([
        [0.0, 0.0, 5.0],
        [10.0, 0.0, 5.0 + dz],
        [0.0, 10.0, 5.0],
    ], dtype=float)
    # Cross (v1-v0) x (v2-v0) = (10, 0, dz) x (0, 10, 0) = (-10*dz, 0, 100) -> +Z; flip winding for downskin (-Z)
    faces = np.array([[0, 2, 1]], dtype=int)

    res45 = classify_overhangs(verts, faces, critical_angle_deg=45.0)
    assert res45.overhang_face_count == 1
    assert res45.min_overhang_angle_deg == pytest.approx(30.0, abs=1e-6)

    res25 = classify_overhangs(verts, faces, critical_angle_deg=25.0)
    assert res25.overhang_face_count == 0


def test_support_plan_pin_vs_tree_and_zero_overhang() -> None:
    """Tree supports use less volume & removal cost than pin supports; zero overhang costs $0."""
    v_flt, f_flt = _make_box_mesh(0.0, 0.0, 12.0, 30.0, 20.0, 10.0)
    oh = classify_overhangs(v_flt, f_flt, critical_angle_deg=45.0)

    pin = estimate_support_plan(oh, style='pin', tip_spacing=3.0 * mm)
    tree = estimate_support_plan(oh, style='tree', tip_spacing=3.0 * mm)

    assert pin.contact_tip_count == tree.contact_tip_count
    assert pin.contact_tip_count == int(np.ceil(600.0 / 9.0))
    assert tree.support_volume_mm3 < pin.support_volume_mm3
    assert tree.print_time_penalty_hr < pin.print_time_penalty_hr
    assert tree.removal_cost_usd < pin.removal_cost_usd
    assert tree.total_support_cost_usd < pin.total_support_cost_usd

    # Grounded box -> zero support plan
    v_bed, f_bed = _make_box_mesh(0.0, 0.0, 0.0, 20.0, 10.0, 10.0)
    zero_plan = estimate_support_plan(classify_overhangs(v_bed, f_bed), style='tree')
    assert zero_plan.contact_tip_count == 0
    assert zero_plan.total_support_cost_usd == 0.0

    payload = json.loads(json.dumps(tree.to_dict()))
    assert payload['style'] == 'tree'
    assert payload['contact_tip_count'] == tree.contact_tip_count


def test_thermal_warpage_risk_grades_monotonicity_and_inch_parity() -> None:
    """Longer scan / lower preheat raises warpage risk; inch & mm specs match exactly."""
    low_spec = warpage_material_preset(
        'AlSi10Mg', preheat_temp_c=200.0, max_scan_length=12.0 * mm,
        layer_thickness=0.03 * mm, wall_thickness=5.0 * mm,
    )
    high_spec = warpage_material_preset(
        'Ti6Al4V', preheat_temp_c=80.0, max_scan_length=45.0 * mm,
        layer_thickness=0.06 * mm, wall_thickness=1.5 * mm,
    )
    low_res = assess_thermal_warpage_risk(low_spec)
    high_res = assess_thermal_warpage_risk(high_spec)

    assert low_res.risk_grade == 'LOW'
    assert high_res.risk_grade == 'HIGH'
    assert high_res.warpage_risk_index > low_res.warpage_risk_index

    # Higher preheat on same material strictly lowers risk
    warm_spec = warpage_material_preset(
        'Ti6Al4V', preheat_temp_c=400.0, max_scan_length=45.0 * mm,
        layer_thickness=0.06 * mm, wall_thickness=1.5 * mm,
    )
    warm_res = assess_thermal_warpage_risk(warm_spec)
    assert warm_res.delta_t_k < high_res.delta_t_k

    # Inch / mm Pint parity
    spec_mm = warpage_material_preset(
        '316L', preheat_temp_c=150.0, max_scan_length=25.4 * mm,
        layer_thickness=0.0508 * mm, wall_thickness=2.54 * mm,
    )
    spec_in = warpage_material_preset(
        '316L', preheat_temp_c=150.0, max_scan_length=1.0 * inch,
        layer_thickness=0.002 * inch, wall_thickness=0.1 * inch,
    )
    assert assess_thermal_warpage_risk(spec_in).warpage_risk_index == pytest.approx(
        assess_thermal_warpage_risk(spec_mm).warpage_risk_index, rel=1e-9
    )

    payload = json.loads(json.dumps(high_res.to_dict()))
    assert payload['risk_grade'] == 'HIGH'
    assert len(payload['recommendations']) >= 1


def test_refusals_pint_types_and_invalid_inputs() -> None:
    """Verify strict Pint TypeError and ValueError refusals."""
    v, f = _make_box_mesh(0.0, 0.0, 5.0, 10.0, 10.0, 10.0)
    with pytest.raises(TypeError):
        classify_overhangs(v, f, build_plate_z=0.0)  # bare float
    with pytest.raises(TypeError):
        classify_overhangs(v, f, build_plate_z=5.0 * degree)
    with pytest.raises(ValueError, match='critical_angle_deg'):
        classify_overhangs(v, f, critical_angle_deg=95.0)

    oh = classify_overhangs(v, f)
    with pytest.raises(TypeError):
        estimate_support_plan(oh, tip_spacing=3.0)  # bare float
    with pytest.raises(ValueError, match='style'):
        estimate_support_plan(oh, style='organic_magic')

    with pytest.raises(ValueError, match='Unknown preset'):
        warpage_material_preset('Unobtainium', preheat_temp_c=100.0, max_scan_length=20.0 * mm)
    with pytest.raises(ValueError, match='preheat_temp_c'):
        ThermalWarpageSpec('Test', 10.0, 500.0, 100.0, 600.0, 650.0, 20.0 * mm, 0.04 * mm, 2.0 * mm)
    with pytest.raises(TypeError):
        ThermalWarpageSpec('Test', 10.0, 500.0, 100.0, 600.0, 100.0, 20.0, 0.04 * mm, 2.0 * mm)
