"""Cross-Discipline Regression Gate v7 (Sprints 56-59).

Pure-Python + NumPy end-to-end invariant suite (zero OCC, PyQt6, or OpenGL
required) exercising all 15 engineering modules shipped across Sprints 56-59.
"""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.units import mm

SPRINT_56_59_MODULES = (
    'kenforma.physics.occ_finned_heatsink',
    'kenforma.fem.hyperelastic_seal',
    'kenforma.toolbox.planetary_cycloidal',
    'kenforma.sheet_metal.strip_layout',
    'kenforma.fem.occ_pressure_vessel',
    'kenforma.physics.space_cryo_thermal',
    'kenforma.cam.tool_reach_collision',
    'kenforma.fem.clevis_lug',
    'kenforma.plm.reliability_weibull',
    'kenforma.tolerance.kinematic_mount',
    'kenforma.additive.conformal_cooling',
    'kenforma.routing.water_hammer_surge',
    'kenforma.assembly.hero_linear_stage',
    'kenforma.physics.motor_drive_cycle',
    'kenforma.export.assembly_manifest',
)


def test_all_sprint_56_59_modules_have_zero_occ_qt_gl_import_footprint() -> None:
    """Importing all 15 Sprint 56-59 modules in a fresh process pulls zero OCC/Qt/GL."""
    imports = '\n'.join(f'import {m}' for m in SPRINT_56_59_MODULES)
    code = (
        'import sys\n'
        f'{imports}\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_sprint56_heatsink_hyperelastic_planetary_and_strip_layout() -> None:
    """Golden invariants for occ_finned_heatsink, hyperelastic_seal, planetary_cycloidal, strip_layout."""
    from kenforma.fem.hyperelastic_seal import (
        ORingGlandSpec,
        analyze_oring_gland,
        evaluate_mooney_rivlin_stress,
        shore_a_to_modulus_mpa,
    )
    from kenforma.physics.occ_finned_heatsink import analyze_finned_heatsink, optimize_fin_count
    from kenforma.sheet_metal.strip_layout import (
        ProgressiveStationSpec,
        analyze_progressive_die_tonnage,
        optimize_progressive_strip_layout,
    )
    from kenforma.toolbox.planetary_cycloidal import (
        CycloidalDriveSpec,
        PlanetaryGearsetSpec,
        analyze_cycloidal_drive,
        analyze_planetary_gearset,
    )

    hs = analyze_finned_heatsink(80.0 * mm, 60.0 * mm, 6.0 * mm, 25.0 * mm, 2.0 * mm, 8, 35.0, mode='forced')
    opt_hs = optimize_fin_count(80.0 * mm, 60.0 * mm, 6.0 * mm, 25.0 * mm, 2.0 * mm, 35.0, mode='forced')
    assert hs.r_th_total_c_w > 0.0 and opt_hs.r_th_total_c_w <= hs.r_th_total_c_w + 1e-6

    mod = shore_a_to_modulus_mpa(70.0)
    mr = evaluate_mooney_rivlin_stress([1.0, 1.2, 1.5], mod.mooney_rivlin_c10_mpa, mod.mooney_rivlin_c01_mpa)
    seal = analyze_oring_gland(ORingGlandSpec(
        cord_diameter=3.53 * mm, gland_depth=2.82 * mm, gland_width=4.8 * mm,
        oring_mean_diameter=50.0 * mm, extrusion_gap=0.05 * mm, shore_a=70.0,
        sealed_pressure_mpa=5.0,
    ))
    assert mr.engineering_stress_mpa[-1] > 0.0 and seal.passes_design is True

    pl = analyze_planetary_gearset(PlanetaryGearsetSpec(2.0 * mm, 18, 15, 3, 30.0))
    cy = analyze_cycloidal_drive(CycloidalDriveSpec(12, 11, 50.0 * mm, 5.0 * mm, 2.5 * mm, 12.0 * mm, 120.0))
    assert pl.assembly_feasible is True and pl.planetary_efficiency > pl.basic_mesh_efficiency
    assert cy.pin_ratio == pytest.approx(12.0, rel=1e-9) and cy.undercut_risk is False

    poly = [(0.0, 0.0), (40.0, 0.0), (40.0, 20.0), (0.0, 20.0)]
    strip = optimize_progressive_strip_layout(poly, 1.5 * mm)
    die = analyze_progressive_die_tonnage(
        [
            ProgressiveStationSpec(1, 'Pierce', 'pierce', -25.0, 0.0, cut_perimeter=40.0 * mm),
            ProgressiveStationSpec(2, 'Blank', 'blank', 25.0, 0.0, cut_perimeter=120.0 * mm),
        ],
        thickness=1.5 * mm, press_capacity_tonnes=50.0,
    )
    assert 0.0 < strip.utilization_pct < 100.0 and die.press_capacity_ok is True


def test_sprint57_pressure_vessel_space_cryo_tool_reach_and_clevis_lug() -> None:
    """Golden invariants for occ_pressure_vessel, space_cryo_thermal, tool_reach_collision, clevis_lug."""
    from kenforma.cam.tool_reach_collision import (
        ToolAssemblySpec,
        WallObstacleSpec,
        check_tool_reach_clearance,
    )
    from kenforma.fem.clevis_lug import ClevisLugGeometry, analyze_clevis_lug
    from kenforma.fem.occ_pressure_vessel import size_asme_pressure_vessel
    from kenforma.physics.space_cryo_thermal import (
        CryoTankSpec,
        SpacecraftThermalSpec,
        analyze_cryo_tank_boiloff,
        analyze_orbital_thermal_balance,
    )

    pv = size_asme_pressure_vessel(
        300.0 * mm, 12.0 * mm, 12.0 * mm, 60.0 * mm, 10.0 * mm, 90.0 * mm, design_pressure_mpa=3.5
    )
    assert pv.passes_asme is True and pv.mawp_vessel_mpa >= 3.5

    orb = analyze_orbital_thermal_balance(SpacecraftThermalSpec(
        radiating_area_m2=2.0, solar_projected_area_m2=0.8, earth_projected_area_m2=0.8,
        coating='white_paint_z93', internal_power_hot_w=120.0, internal_power_cold_w=30.0,
    ))
    cryo = analyze_cryo_tank_boiloff(CryoTankSpec(
        tank_diameter=1200.0 * mm, tank_cyl_length=1500.0 * mm, cryogen='LN2',
        hot_boundary_temp_k=293.0, mli_layers=30,
    ))
    assert orb.hot_case_temp_k > orb.cold_case_temp_k > 0.0 and cryo.daily_boiloff_pct > 0.0

    tr = check_tool_reach_clearance(
        ToolAssemblySpec(10.0 * mm, 15.0 * mm, 38.0 * mm, neck_diameter=9.2 * mm, neck_length=20.0 * mm),
        [WallObstacleSpec('PocketWall', 6.0 * mm, 0.0 * mm, 32.0 * mm)],
    )
    assert tr.passes_check is True and tr.min_tilt_relief_deg == 0.0

    lug = analyze_clevis_lug(
        ClevisLugGeometry(20.0 * mm, 60.0 * mm, 30.0 * mm, 15.0 * mm, 19.8 * mm, 2.0 * mm, 10.0 * mm),
        applied_load_n=15000.0, load_angle_deg=30.0,
    )
    assert lug.is_acceptable is True and lug.margin_of_safety > 0.0


def test_sprint58_weibull_kinematic_mount_conformal_cooling_and_water_hammer() -> None:
    """Golden invariants for reliability_weibull, kinematic_mount, conformal_cooling, water_hammer_surge."""
    from kenforma.additive.conformal_cooling import (
        MoldCoolingSpec,
        compare_conformal_vs_straight_cooling,
    )
    from kenforma.plm.reliability_weibull import (
        ComponentReliabilitySpec,
        analyze_weibull_life,
        compute_arrhenius_acceleration,
        evaluate_system_reliability,
    )
    from kenforma.routing.water_hammer_surge import (
        PipeLineSpec,
        analyze_water_hammer,
        size_bladder_accumulator,
    )
    from kenforma.tolerance.kinematic_mount import KinematicMountSpec, analyze_kinematic_mount

    wb = analyze_weibull_life(2.5, 50000.0, 10000.0)
    af = compute_arrhenius_acceleration(0.7, 25.0, 85.0, test_hours=1000.0)
    sys_r = evaluate_system_reliability(
        [ComponentReliabilitySpec('MCU', 1, failure_rate_fit=25.0), ComponentReliabilitySpec('Sensor', 2, failure_rate_fit=15.0)],
        mission_hours=8760.0, topology='series',
    )
    assert 0.0 < wb.reliability < 1.0 and af.acceleration_factor > 1.0 and 0.0 < sys_r.system_reliability < 1.0

    km = analyze_kinematic_mount(KinematicMountSpec(
        ball_diameter=12.0 * mm, coupling_radius=60.0 * mm, mount_type='maxwell', preload_n=150.0,
    ))
    assert km.no_liftoff is True and km.thermal_center_invariant is True

    cc = compare_conformal_vs_straight_cooling(MoldCoolingSpec(
        'ABS', 2.5 * mm, 'maraging_18ni300', 6.0 * mm, 500.0 * mm,
        12.0 * mm, 10.0 * mm, 15.0 * mm, 24.0 * mm, 20.0 * mm, 6.0,
    ))
    assert cc.cooling_time_reduction_pct > 0.0 and cc.uniformity_improvement_pct > 0.0

    pipe = PipeLineSpec(120000.0 * mm, 50.0 * mm, 4.0 * mm)
    wh = analyze_water_hammer(pipe, 'water', 'carbon_steel', initial_velocity_m_s=2.0, valve_closure_time_s=0.05)
    acc = size_bladder_accumulator(pipe, 'water', velocity_change_m_s=2.0, operating_pressure_bar=5.0, target_max_pressure_bar=10.0)
    assert wh.joukowsky_surge_bar > 0.0 and acc.recommended_standard_volume_l > 0.0


def test_sprint59_hero_linear_stage_motor_drive_cycle_and_assembly_manifest() -> None:
    """Golden invariants for hero_linear_stage, motor_drive_cycle, assembly_manifest."""
    from kenforma.assembly.hero_linear_stage import LinearStageSpec, analyze_linear_stage
    from kenforma.export.assembly_manifest import AssemblyNode, PMICallout, build_assembly_manifest
    from kenforma.physics.motor_drive_cycle import (
        DriveCycleSegment,
        PMSMMotorSpec,
        analyze_steady_state_point,
        simulate_motor_drive_cycle,
    )

    stage = analyze_linear_stage(LinearStageSpec(
        stroke=300.0 * mm, screw_diameter=20.0 * mm, screw_lead=10.0 * mm,
        carriage_length=90.0 * mm, base_width=110.0 * mm, base_thickness=18.0 * mm,
        rail_width=15.0 * mm, rail_height=15.0 * mm, end_block_length=25.0 * mm,
        carriage_height=22.0 * mm, payload_mass_kg=15.0, carriage_mass_kg=2.5,
        max_velocity_m_s=0.5, max_accel_m_s2=4.0,
    ))
    assert stage.drive_torque_nm > 0.0 and stage.buckling_safety_factor > 1.0 and len(stage.bom) >= 5

    motor = PMSMMotorSpec(
        torque_constant_kt_nm_per_a=0.45, phase_resistance_20c_ohm=0.25, pole_pairs=4,
        kh_hysteresis_w_per_hz=0.04, ke_eddy_w_per_hz2=1.2e-4,
        r_th_winding_to_housing_k_w=0.6, r_th_housing_to_ambient_k_w=1.2,
        c_th_winding_j_k=450.0, c_th_housing_j_k=1800.0,
    )
    ss = analyze_steady_state_point(motor, torque_nm=2.0, rpm=2000.0)
    dc = simulate_motor_drive_cycle(motor, [
        DriveCycleSegment('burst', 6.0, 2000.0, 10.0),
        DriveCycleSegment('cruise', 2.0, 2000.0, 60.0),
    ])
    assert ss.passes_thermal is True and dc.peak_winding_temp_c > 25.0

    root = AssemblyNode('ASM-59', 'Linear Actuator', 'A', children=(
        AssemblyNode('P1', 'Base', unit_mass_kg=1.5, cg_mm=(-30.0, 0.0, 0.0), pmi_callouts=(PMICallout('C1', 'flatness', '0.05'),)),
        AssemblyNode('P2', 'Carriage', unit_mass_kg=0.5, cg_mm=(30.0, 0.0, 0.0)),
    ))
    man = build_assembly_manifest(root)
    assert man.mass_properties.total_mass_kg == pytest.approx(2.0, rel=1e-9)
    assert json.loads(man.to_json())['pmi_summary']['total_callouts'] == 1
