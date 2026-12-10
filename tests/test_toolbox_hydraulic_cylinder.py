"""Tests for NFPA / ISO 6020 Hydraulic Cylinder Sizing, Rod Buckling & Tie-Rod Preload."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.toolbox.hydraulic_cylinder import (
    HydraulicCylinderSpec,
    analyze_hydraulic_cylinder,
    get_hydraulic_cylinder_preset,
)


def test_nfpa_2h_closed_form_lame_tie_rod_and_flow():
    spec = get_hydraulic_cylinder_preset('nfpa_2h_100mm_heavy')
    res = analyze_hydraulic_cylinder(spec)

    # Barrel Lamé check
    ri, ro = 50.0, 62.0
    k_lame = (ro ** 2 + ri ** 2) / (ro ** 2 - ri ** 2)
    assert res.barrel_hoop_stress_mpa == pytest.approx(21.0 * k_lame, rel=1e-9)
    assert res.barrel_burst_pressure_mpa == pytest.approx(520.0 / k_lame, rel=1e-9)
    assert res.barrel_yield_sf > 1.5
    assert res.barrel_burst_sf > 4.0

    # Tie-rod preload & stretch
    f_ext = 21.0 * (0.25 * math.pi * 100.0 ** 2) * 1e-3
    assert res.gross_extend_force_kn == pytest.approx(f_ext, rel=1e-9)
    assert res.tie_rod_operating_load_kn == pytest.approx(f_ext / 4.0, rel=1e-9)
    assert res.tie_rod_preload_kn == pytest.approx(1.25 * f_ext / 4.0, rel=1e-9)
    assert res.tie_rod_stretch_mm > 0.0

    # Extend/retract velocity & power
    assert res.retract_velocity_mm_s > res.extend_velocity_mm_s
    assert res.extend_time_s > res.retract_time_s
    assert res.hydraulic_power_kw == pytest.approx(21.0 * 60.0 / 60.0, rel=1e-9)
    assert res.stop_tube_recommended_mm == 0.0
    assert res.passes_nfpa is True

    blob = json.dumps(res.to_dict())
    assert '"passes_nfpa": true' in blob


def test_long_stroke_buckling_and_stop_tube_recommendation():
    long_spec = HydraulicCylinderSpec(
        bore_mm=100.0, rod_diameter_mm=40.0, wall_thickness_mm=12.0, stroke_mm=900.0,
        operating_pressure_mpa=21.0, mounting='fixed_free', rod_extension_dead_mm=150.0,
    )
    res = analyze_hydraulic_cylinder(long_spec)
    # L_eff = 2.0 * (900 + 150) = 2100 mm > 1016 mm -> stop tube recommended
    assert res.effective_buckling_length_mm == pytest.approx(2100.0, rel=1e-9)
    assert res.stop_tube_recommended_mm >= 100.0
    assert res.rankine_critical_load_kn < res.euler_critical_load_kn
    assert res.governing_mode == 'rod_buckling'
    assert res.passes_nfpa is False


def test_ptfe_vs_nitrile_seal_friction_and_efficiency():
    base = get_hydraulic_cylinder_preset('iso_6020_63mm_medium')
    ptfe = HydraulicCylinderSpec(
        bore_mm=base.bore_mm, rod_diameter_mm=base.rod_diameter_mm,
        wall_thickness_mm=base.wall_thickness_mm, stroke_mm=base.stroke_mm,
        operating_pressure_mpa=base.operating_pressure_mpa, flow_rate_lpm=base.flow_rate_lpm,
        mounting=base.mounting, tie_rod_diameter_mm=base.tie_rod_diameter_mm,
        seal_material='ptfe_bronze',
    )
    res_nbr = analyze_hydraulic_cylinder(base)
    res_ptfe = analyze_hydraulic_cylinder(ptfe)
    assert res_ptfe.seal_breakaway_friction_kn < res_nbr.seal_breakaway_friction_kn
    assert res_ptfe.seal_dynamic_friction_kn < res_nbr.seal_dynamic_friction_kn
    assert res_ptfe.mechanical_efficiency > res_nbr.mechanical_efficiency
    assert res_nbr.seal_breakaway_friction_kn > res_nbr.seal_dynamic_friction_kn


def test_validation_guards():
    with pytest.raises(KeyError, match='Unknown preset'):
        get_hydraulic_cylinder_preset('nfpa_unknown')
    with pytest.raises(ValueError, match='rod_diameter_mm'):
        analyze_hydraulic_cylinder(HydraulicCylinderSpec(50.0, 50.0, 8.0, 200.0, 16.0))
    with pytest.raises(ValueError, match='Unknown mounting'):
        analyze_hydraulic_cylinder(HydraulicCylinderSpec(80.0, 45.0, 10.0, 300.0, 16.0, mounting='magnetic'))
    with pytest.raises(ValueError, match='Unknown seal_material'):
        analyze_hydraulic_cylinder(HydraulicCylinderSpec(80.0, 45.0, 10.0, 300.0, 16.0, seal_material='wood'))
    with pytest.raises(ValueError, match='tie_rod_preload_factor'):
        analyze_hydraulic_cylinder(HydraulicCylinderSpec(80.0, 45.0, 10.0, 300.0, 16.0, tie_rod_preload_factor=0.8))


def test_lazy_import_hygiene_no_occ_qt_opengl():
    code = (
        'import sys, kenforma.toolbox.hydraulic_cylinder; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
