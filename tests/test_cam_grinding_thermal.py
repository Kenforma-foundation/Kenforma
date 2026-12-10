"""Tests for CAM v15: Grinding Wheel Specific-Energy, Thermal Burn & Dressing Planner."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.cam.grinding_thermal import (
    GRINDING_MATERIALS,
    GRINDING_WHEELS,
    GrindingThermalSpec,
    analyze_grinding_thermal,
    get_grinding_material,
    get_grinding_wheel,
)


def test_cbn_vs_alumina_thermal_burn_and_gratio_wear():
    assert len(GRINDING_MATERIALS) == 5
    assert len(GRINDING_WHEELS) == 4

    alox = analyze_grinding_thermal(
        GrindingThermalSpec(
            material='bearing_steel_52100', wheel='alumina_a60',
            wheel_diameter_mm=250.0, wheel_speed_m_s=30.0, work_speed_m_min=12.0,
            depth_of_cut_mm=0.08, grinding_width_mm=20.0, coolant='flood_emulsion',
        )
    )
    cbn = analyze_grinding_thermal(
        GrindingThermalSpec(
            material='bearing_steel_52100', wheel='cbn_vitrified',
            wheel_diameter_mm=250.0, wheel_speed_m_s=30.0, work_speed_m_min=12.0,
            depth_of_cut_mm=0.08, grinding_width_mm=20.0, coolant='flood_emulsion',
        )
    )

    assert alox.contact_length_mm == pytest.approx(math.sqrt(0.08 * 250.0), rel=1e-9)
    assert alox.equiv_chip_thickness_um == pytest.approx((0.08 * 200.0 / 30_000.0) * 1000.0, rel=1e-9)
    assert alox.thermal_burn_risk is True
    assert cbn.thermal_burn_risk is False
    assert cbn.peak_surface_temp_c < alox.peak_surface_temp_c
    assert cbn.wheel_radial_wear_um_per_pass < alox.wheel_radial_wear_um_per_pass / 40.0

    blob = json.dumps(cbn.to_dict())
    assert '"thermal_burn_risk": false' in blob


def test_cylindrical_modes_and_dresser_overlap_regimes():
    ext = analyze_grinding_thermal(
        GrindingThermalSpec(
            'tool_steel_m2', 'sg_ceramic', 300.0, 35.0, 15.0, 0.01, 15.0,
            mode='cylindrical_external', workpiece_diameter_mm=100.0,
            dressing_feed_mm_min=350.0,
        )
    )
    internal = analyze_grinding_thermal(
        GrindingThermalSpec(
            'tool_steel_m2', 'sg_ceramic', 60.0, 35.0, 15.0, 0.01, 15.0,
            mode='cylindrical_internal', workpiece_diameter_mm=100.0,
            dressing_feed_mm_min=100.0,
        )
    )
    assert ext.equiv_diameter_mm == pytest.approx((300.0 * 100.0) / 400.0, rel=1e-9)
    assert internal.equiv_diameter_mm == pytest.approx((60.0 * 100.0) / 40.0, rel=1e-9)
    assert ext.dresser_overlap_ratio_ud < internal.dresser_overlap_ratio_ud
    assert internal.dressing_regime == 'glazing_risk'
    assert any('glazing_risk' in w for w in internal.warnings)


def test_validation_guards():
    with pytest.raises(KeyError, match='Unknown material'):
        get_grinding_material('diamond_wood')
    with pytest.raises(KeyError, match='Unknown wheel'):
        get_grinding_wheel('sandstone')
    with pytest.raises(ValueError, match='dressing_depth_mm'):
        analyze_grinding_thermal(
            GrindingThermalSpec('bearing_steel_52100', 'alumina_a60', 250.0, 30.0, 10.0, 0.02, 15.0, dresser_tip_radius_mm=0.2, dressing_depth_mm=0.25)
        )
    with pytest.raises(ValueError, match='workpiece_diameter_mm must exceed'):
        analyze_grinding_thermal(
            GrindingThermalSpec('bearing_steel_52100', 'alumina_a60', 100.0, 30.0, 10.0, 0.01, 15.0, mode='cylindrical_internal', workpiece_diameter_mm=80.0)
        )


def test_lazy_import_hygiene_no_occ_qt_opengl():
    code = (
        'import sys, kenforma.cam.grinding_thermal; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
