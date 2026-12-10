"""Cross-Discipline Regression Gate v11 (Sprints 76-79, 16 modules).

Pure-Python + NumPy golden invariants & fresh-subprocess zero-OCC/PyQt6/OpenGL
import hygiene across all 16 Sprint 76-79 engineering engines.
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import numpy as np

from kenforma.units import meter, mm

SPRINT_76_79_MODULES = (
    'kenforma.assembly.occ_flexure_stage',
    'kenforma.fem.copv_netting',
    'kenforma.toolbox.wire_rope_hoist',
    'kenforma.mold.die_casting_pq2',
    'kenforma.physics.occ_parabolic_dish',
    'kenforma.physics.subsea_hydrodynamics',
    'kenforma.cam.grinding_thermal',
    'kenforma.fem.piezo_actuator',
    'kenforma.plm.six_sigma_warranty',
    'kenforma.tolerance.gage_rr_gum',
    'kenforma.additive.waam_ded_process',
    'kenforma.routing.pneumatic_conveying',
    'kenforma.assembly.hero_cubesat_6u',
    'kenforma.physics.fuel_cell_stack',
    'kenforma.export.cad_preflight_gate',
    'kenforma.export.calc_dossier',
)


def test_sprint_76_79_zero_occ_qt_gl_import_hygiene() -> None:
    """All 16 Sprint 76-79 modules import cleanly without OCC, PyQt6, or OpenGL."""
    imports = '; '.join(f'import {m}' for m in SPRINT_76_79_MODULES)
    code = (
        f'import sys; {imports}; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden heavy imports loaded: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_sprint_76_golden_invariants() -> None:
    """Sprint 76: flexure stage, COPV netting, wire-rope hoist & HPDC P-Q^2 window."""
    from kenforma.assembly.occ_flexure_stage import FlexureStageSpec, analyze_flexure_stage
    from kenforma.fem.copv_netting import COPVSpec, analyze_copv_vessel
    from kenforma.mold.die_casting_pq2 import DieCastingPQ2Spec, analyze_die_casting_pq2
    from kenforma.toolbox.wire_rope_hoist import WireRopeHoistSpec, analyze_wire_rope_hoist

    flex = analyze_flexure_stage(FlexureStageSpec())
    assert flex.passes_design is True
    assert flex.first_resonant_freq_hz > 100.0

    copv = analyze_copv_vessel(
        COPVSpec(
            fiber_preset='t1000g_carbon',
            inner_radius=150.0 * mm,
            cyl_length=500.0 * mm,
            polar_boss_radius=30.0 * mm,
            meop_mpa=35.0,
        )
    )
    assert copv.helical_thickness_mm > 0.0 and copv.hoop_thickness_mm > 0.0
    assert 5.0 < copv.geodesic_wind_angle_deg < 30.0

    hoist = analyze_wire_rope_hoist(
        WireRopeHoistSpec(construction='6x19_iwrc_eips', rope_diameter_mm=16.0, hook_load_kn=80.0)
    )
    assert hoist.min_breaking_strength_kn > hoist.fast_line_tension_kn
    assert hoist.d_over_d_ok is True

    hpdc = analyze_die_casting_pq2(
        DieCastingPQ2Spec(
            wall_thickness=2.5 * mm,
            cavity_volume_cm3=180.0,
            projected_area_cm2=240.0,
            plunger_diameter=65.0 * mm,
            shot_sleeve_length=420.0 * mm,
        )
    )
    assert hpdc.target_fill_time_ms > 0.0
    assert hpdc.total_shot_volume_cm3 > hpdc.cavity_volume_cm3


def test_sprint_77_golden_invariants() -> None:
    """Sprint 77: parabolic dish, subsea hydrodynamics, grinding thermal & piezo actuator."""
    from kenforma.cam.grinding_thermal import GrindingThermalSpec, analyze_grinding_thermal
    from kenforma.fem.piezo_actuator import PiezoStackSpec, analyze_piezo_stack
    from kenforma.physics.occ_parabolic_dish import ParabolicDishSpec, analyze_parabolic_dish
    from kenforma.physics.subsea_hydrodynamics import (
        BuoyancyStabilitySpec,
        PressureHullSpec,
        analyze_pressure_hull_implosion,
        analyze_subsea_buoyancy,
    )

    dish = analyze_parabolic_dish(ParabolicDishSpec())
    assert dish.net_gain_dbi > 35.0
    assert dish.wind_overturning_moment_nm > 0.0

    buoy = analyze_subsea_buoyancy(BuoyancyStabilitySpec(displaced_volume_m3=1.2, dry_mass_kg=1150.0, kb_m=0.5, kg_m=0.35))
    assert buoy.is_positively_buoyant is True and buoy.is_stable is True
    hull = analyze_pressure_hull_implosion(
        PressureHullSpec(geometry='sphere', outer_diameter=600.0 * mm, wall_thickness=22.0 * mm, material='ti_6al_4v', operating_depth_m=2000.0)
    )
    assert hull.governing_collapse_mpa > hull.operating_pressure_mpa

    grind = analyze_grinding_thermal(
        GrindingThermalSpec(
            material='bearing_steel_52100',
            wheel='cbn_vitrified',
            wheel_diameter_mm=250.0,
            wheel_speed_m_s=35.0,
            work_speed_m_min=15.0,
            depth_of_cut_mm=0.015,
            grinding_width_mm=20.0,
        )
    )
    assert grind.grinding_power_kw > 0.0
    assert grind.specific_energy_j_mm3 > 0.0

    piezo = analyze_piezo_stack(
        PiezoStackSpec(layer_thickness=0.1 * mm, cross_section_width=10.0 * mm, cross_section_depth=10.0 * mm)
    )
    assert piezo.free_stroke_um > 0.0 and piezo.blocked_force_n > 0.0


def test_sprint_78_golden_invariants() -> None:
    """Sprint 78: Six-Sigma COQ, Gage R&R / GUM, WAAM DED & pneumatic conveying/cyclone."""
    from kenforma.additive.waam_ded_process import WAAMProcessSpec, analyze_waam_ded_process
    from kenforma.plm.six_sigma_warranty import (
        ProcessStepSpec,
        SixSigmaWarrantySpec,
        analyze_six_sigma_warranty,
    )
    from kenforma.routing.pneumatic_conveying import (
        CycloneSeparatorSpec,
        PneumaticConveyingSpec,
        analyze_cyclone_separator,
        analyze_pneumatic_conveying,
    )
    from kenforma.tolerance.gage_rr_gum import (
        GUMComponentSpec,
        analyze_gage_rr_anova,
        analyze_gum_uncertainty,
    )

    coq = analyze_six_sigma_warranty(
        SixSigmaWarrantySpec(product_name='Actuator'),
        [ProcessStepSpec(name='CNC', first_pass_yield=0.98), ProcessStepSpec(name='Asm', first_pass_yield=0.99)],
    )
    assert coq.rolled_throughput_yield > 0.96 and coq.total_coq_per_unit_usd > 0.0

    rng = np.random.default_rng(78)
    parts_true = np.linspace(10.0, 10.9, 10)
    meas = np.zeros((3, 10, 2), dtype=np.float64)
    for op in range(3):
        for p in range(10):
            meas[op, p, :] = parts_true[p] + rng.normal(0.0, 0.005, size=2)
    grr = analyze_gage_rr_anova(meas, tolerance_width=1.0)
    assert grr.sigma_grr > 0.0
    gum = analyze_gum_uncertainty(
        [GUMComponentSpec(name='Cal', value=0.005), GUMComponentSpec(name='Res', value=0.002)]
    )
    assert gum.expanded_uncertainty_u > gum.combined_standard_uncertainty_uc > 0.0

    waam = analyze_waam_ded_process(WAAMProcessSpec(alloy='er70s6_steel'))
    assert waam.deposition_rate_kg_hr > 0.0 and waam.optimal_stepover_mm > 0.0

    conv = analyze_pneumatic_conveying(
        PneumaticConveyingSpec(
            pipe_diameter=100.0 * mm,
            horizontal_length=30.0 * meter,
            vertical_lift=6.0 * meter,
            solids_mass_flow_kg_s=0.4,
        )
    )
    assert conv.air_velocity_m_s > 0.0 and conv.rizk_saltation_velocity_m_s > 0.0
    cyc = analyze_cyclone_separator(CycloneSeparatorSpec(body_diameter=400.0 * mm, airflow_m3_s=conv.airflow_m3_s))
    assert cyc.cut_size_d50_um > 0.0 and cyc.pressure_drop_pa > 0.0


def test_sprint_79_golden_invariants(tmp_path: Path) -> None:
    """Sprint 79: Hero 6U CubeSat, PEM fuel cell, CAD preflight gate & calc dossier."""
    from kenforma.assembly.hero_cubesat_6u import CubeSat6USpec, analyze_cubesat_6u
    from kenforma.export.cad_preflight_gate import preflight_step_file
    from kenforma.export.calc_dossier import (
        CalcDossierSpec,
        CalcEquationCheck,
        CalcInput,
        CalcSection,
        compile_calc_dossier,
        verify_calc_dossier_signature,
    )
    from kenforma.physics.fuel_cell_stack import PEMFuelCellSpec, analyze_pem_fuel_cell_stack

    sat = analyze_cubesat_6u(CubeSat6USpec())
    assert sat.passes_design is True and len(sat.bom) == 8

    fc = analyze_pem_fuel_cell_stack(PEMFuelCellSpec(n_cells=80, active_area_cm2=200.0))
    assert fc.stack_voltage_v > 40.0 and fc.cell_voltage_v < fc.nernst_ocv_v

    step_path = tmp_path / 'sample.step'
    step_path.write_text(
        'ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\n#1=CARTESIAN_POINT(\'\',(0.,0.,0.));\nENDSEC;\nEND-ISO-10303-21;\n',
        encoding='utf-8',
    )
    pf = preflight_step_file(step_path)
    assert pf.passed is True

    dossier = compile_calc_dossier(
        CalcDossierSpec(
            document_id='CALC-79',
            title='6U CubeSat Structural Check',
            part_number='KF-6U-100',
            revision='A',
            author='Kenforma Swarm',
            sections=(
                CalcSection(
                    section_id='S1',
                    title='Launch Loads',
                    discipline='Structural',
                    inputs=(CalcInput(name='Mass', symbol='m', value=sat.total_mass_kg, units='kg'),),
                    checks=(
                        CalcEquationCheck(
                            check_id='C1',
                            description='Chassis Launch Axial Stress',
                            equation='sigma = m*g*G/A',
                            actual_value=sat.launch_axial_stress_mpa,
                            allowable_value=275.0,
                            units='MPa',
                        ),
                    ),
                ),
            ),
        )
    )
    assert dossier.overall_status == 'PASS'
    assert verify_calc_dossier_signature(json.dumps(dossier.to_dict())) is True
