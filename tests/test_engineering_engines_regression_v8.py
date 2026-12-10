"""Cross-Discipline Regression Gate v8 (Sprints 61-64).

Verifies fresh-subprocess zero-OCC/PyQt6/OpenGL import hygiene and golden
analytical / physical invariants across all 14 Sprint 61-64 engineering modules:
  1. kenforma.toolbox.occ_worm_gear
  2. kenforma.fem.occ_truss_gusset
  3. kenforma.physics.occ_propeller_blade
  4. kenforma.fem.shell_buckling
  5. kenforma.toolbox.bearing_preload_thermal
  6. kenforma.cam.thread_milling
  7. kenforma.physics.occ_optical_lens
  8. kenforma.physics.hydraulic_servo
  9. kenforma.additive.continuous_fiber_3dp
 10. kenforma.drawing.hole_datum_table
 11. kenforma.plm.fmea_fault_tree
 12. kenforma.fem.adhesive_lap_joint
 13. kenforma.tolerance.cmm_form_error
 14. kenforma.routing.pipe_expansion_loop
"""

from __future__ import annotations

import json
import math
import subprocess
import sys
import xml.etree.ElementTree as ET

import numpy as np
import pytest

from kenforma.units import mm

SPRINT_61_64_MODULES = (
    'kenforma.toolbox.occ_worm_gear',
    'kenforma.fem.occ_truss_gusset',
    'kenforma.physics.occ_propeller_blade',
    'kenforma.fem.shell_buckling',
    'kenforma.toolbox.bearing_preload_thermal',
    'kenforma.cam.thread_milling',
    'kenforma.physics.occ_optical_lens',
    'kenforma.physics.hydraulic_servo',
    'kenforma.additive.continuous_fiber_3dp',
    'kenforma.drawing.hole_datum_table',
    'kenforma.plm.fmea_fault_tree',
    'kenforma.fem.adhesive_lap_joint',
    'kenforma.tolerance.cmm_form_error',
    'kenforma.routing.pipe_expansion_loop',
)


def test_all_14_modules_zero_occ_qt_opengl_import_hygiene():
    imports = ', '.join(SPRINT_61_64_MODULES)
    code = (
        f'import sys, {imports}; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_reg_01_occ_worm_gear_self_locking_and_efficiency():
    from kenforma.toolbox.occ_worm_gear import WormGearSpec, analyze_worm_gear_pair

    spec = WormGearSpec(
        axial_module=4.0 * mm, worm_starts=1, gear_teeth=40,
        worm_pitch_diameter=48.0 * mm, gear_face_width=32.0 * mm,
        worm_rpm=1500.0, input_power_kw=1.5, friction_coeff=0.12,
    )
    res = analyze_worm_gear_pair(spec)
    assert res.velocity_ratio == pytest.approx(40.0, rel=1e-9)
    assert res.center_distance_mm == pytest.approx(0.5 * (48.0 + 160.0), rel=1e-6)
    assert res.is_self_locking is True
    assert 0.2 < res.meshing_efficiency < 0.85
    assert res.output_power_kw == pytest.approx(res.input_power_kw * res.meshing_efficiency, rel=1e-4)
    assert json.dumps(res.to_dict())


def test_reg_02_occ_truss_gusset_aisc_capacities():
    from kenforma.fem.occ_truss_gusset import analyze_ibeam_gusset_joint, get_truss_gusset_preset

    beam, gusset, load_kn = get_truss_gusset_preset('w200x46_standard')
    res = analyze_ibeam_gusset_joint(beam, gusset, axial_load_kn=load_kn, shear_load_kn=40.0, moment_knm=20.0)
    assert res.section.zx_mm3 > res.section.sx_mm3
    assert res.effective_whitmore_width_mm == pytest.approx(160.0, rel=1e-9)
    assert res.n_bolts == 6
    assert res.passes_aisc is True
    assert res.governing_safety_factor > 1.0
    assert json.dumps(res.to_dict())


def test_reg_03_occ_propeller_blade_bem_efficiency_identity():
    from kenforma.physics.occ_propeller_blade import PropellerBladeSpec, analyze_propeller_bem

    res = analyze_propeller_bem(PropellerBladeSpec())
    assert res.thrust_n > 0.0
    assert res.shaft_power_w > 0.0
    assert 0.0 < res.propulsive_efficiency < 1.0
    assert res.propulsive_efficiency == pytest.approx(
        res.advance_ratio_j * res.ct / res.cp, rel=1e-3
    )
    assert res.tip_mach < 0.85
    assert json.dumps(res.to_dict())


def test_reg_04_fem_shell_buckling_sp8007_knockdown():
    from kenforma.fem.shell_buckling import (
        CylinderShellSpec,
        StiffenedPanelSpec,
        analyze_cylindrical_shell_buckling,
        analyze_stiffened_skin_panel,
        nasa_sp8007_axial_knockdown,
    )

    assert nasa_sp8007_axial_knockdown(50.0) > nasa_sp8007_axial_knockdown(500.0)
    cyl = analyze_cylindrical_shell_buckling(
        CylinderShellSpec(radius=250.0 * mm, thickness=2.0 * mm, length=600.0 * mm, axial_load_n=80_000.0)
    )
    assert cyl.reserve_factor > 0.0
    assert 0.1 < cyl.gamma_axial < 1.0

    panel = analyze_stiffened_skin_panel(
        StiffenedPanelSpec(
            panel_length=500.0 * mm, stringer_spacing=120.0 * mm, skin_thickness=2.0 * mm,
            stringer_flange_width=25.0 * mm, stringer_thickness=2.5 * mm,
            stringer_area_mm2=140.0, stringer_radius_gyration=12.0 * mm,
            running_load_nx_n_per_mm=150.0,
        )
    )
    assert panel.crippling_stress_fcc_mpa > 0.0
    assert json.dumps(cyl.to_dict())
    assert json.dumps(panel.to_dict())


def test_reg_05_toolbox_bearing_preload_thermal_and_iso281():
    from kenforma.toolbox.bearing_preload_thermal import analyze_bearing_system, get_bearing_preload_preset

    spec = get_bearing_preload_preset('spindle_7014_db_highspeed')
    res = analyze_bearing_system(
        spec, speed_rpm=6000.0, radial_load_kn=2.5, axial_load_kn=1.2,
        operating_viscosity_cst=22.0, contamination_factor_ec=0.7,
        inner_ring_temp_c=58.0, outer_ring_temp_c=52.0,
    )
    assert res.preload.unloading_threshold_n == pytest.approx(2.0 * math.sqrt(2.0) * spec.preload_force_n, rel=1e-9)
    assert res.preload.is_unloaded is False
    assert res.life.l10mh_hours == pytest.approx(res.life.a_iso * res.life.l10h_hours, rel=1e-9)
    assert res.thermal.preload_surge_ratio >= 1.0
    assert json.dumps(res.to_dict())


def test_reg_06_cam_thread_milling_and_rigid_tapping():
    from kenforma.cam.thread_milling import RigidTapSpec, ThreadMillSpec, plan_rigid_tapping, plan_thread_milling

    tm = plan_thread_milling(
        ThreadMillSpec(
            major_diameter=12.0 * mm, pitch=1.75 * mm, thread_depth=18.0 * mm,
            cutter_diameter=8.0 * mm, flutes=3, radial_passes=2,
        )
    )
    assert len(tm.passes) == 2
    assert tm.passes[-1].centerline_feed_mm_min > 0.0
    assert tm.gcode_arc in ('G02', 'G03')

    tap = plan_rigid_tapping(RigidTapSpec(nominal_diameter=10.0 * mm, pitch=1.5 * mm, thread_depth=20.0 * mm))
    assert tap.sync_feed_mm_min == pytest.approx(tap.spindle_rpm * 1.5, rel=1e-6)
    assert tap.torque_safety_factor > 0.0
    assert json.dumps(tm.to_dict())
    assert json.dumps(tap.to_dict())


def test_reg_07_occ_optical_lens_abcd_paraxial():
    from kenforma.physics.occ_optical_lens import OpticalLensSpec, analyze_optical_lens, trace_paraxial_ray

    res = analyze_optical_lens(OpticalLensSpec(material='BK7'))
    assert res.efl_mm > 0.0
    assert res.bfl_mm > 0.0
    a, b = res.abcd_matrix[0]
    c, d = res.abcd_matrix[1]
    assert (a * d - b * c) == pytest.approx(1.0, abs=1e-6)
    y_focus, _ = trace_paraxial_ray(res.abcd_matrix, 10.0, 0.0, z_after_mm=res.bfl_mm)
    assert y_focus == pytest.approx(0.0, abs=1e-4)
    assert json.dumps(res.to_dict())


def test_reg_08_physics_hydraulic_servo_natural_freq():
    from kenforma.physics.hydraulic_servo import (
        AccumulatorAssistSpec,
        HydraulicServoSpec,
        analyze_hydraulic_servo_actuator,
        compute_effective_bulk_modulus,
        size_servo_accumulator_assist,
    )

    bm = compute_effective_bulk_modulus(21.0, air_fraction_atm=0.01, hose_volume_ratio=0.1)
    assert 0.0 < bm.effective_bulk_modulus_mpa < bm.neat_bulk_modulus_mpa
    act = analyze_hydraulic_servo_actuator(
        HydraulicServoSpec(bore_diameter=63.0 * mm, rod_diameter=36.0 * mm, stroke=250.0 * mm, moving_mass_kg=120.0)
    )
    assert act.natural_freq_hz > 0.0
    assert act.damping_ratio_zeta > 0.0
    acc = size_servo_accumulator_assist(
        AccumulatorAssistSpec(peak_flow_lpm=90.0, pump_flow_lpm=30.0, burst_duration_s=2.0, max_pressure_mpa=21.0, min_pressure_mpa=16.0)
    )
    assert acc.min_gas_volume_l > 0.0
    assert json.dumps(act.to_dict())


def test_reg_09_additive_continuous_fiber_3dp_layup():
    from kenforma.additive.continuous_fiber_3dp import (
        ContinuousFiberLayupSpec,
        analyze_continuous_fiber_layup,
        get_continuous_fiber_preset,
    )

    cf = get_continuous_fiber_preset('carbon_onyx')
    res = analyze_continuous_fiber_layup(
        ContinuousFiberLayupSpec(material=cf, part_length_mm=120.0, part_width_mm=30.0, fill_pattern='isotropic')
    )
    assert res.ex_flexural_gpa > res.ex_axial_gpa
    assert res.turn_radius_feasible is True
    assert res.total_cost_usd == pytest.approx(res.fiber_cost_usd + res.matrix_cost_usd, rel=1e-9)
    assert json.dumps(res.to_dict())


def test_reg_10_drawing_hole_datum_table_svg():
    from kenforma.drawing.hole_datum_table import (
        DatumTargetInput,
        HoleFeatureInput,
        build_datum_target_map,
        build_hole_chart_table,
    )

    holes = [
        HoleFeatureInput(x=10.0 * mm, y=20.0 * mm, diameter=6.6 * mm, callout='THRU'),
        HoleFeatureInput(x=50.0 * mm, y=20.0 * mm, diameter=6.6 * mm, callout='THRU'),
    ]
    hc = build_hole_chart_table(holes)
    assert len(hc.entries) == 2
    assert ET.fromstring(hc.svg) is not None

    targets = [
        DatumTargetInput('A', 1, 'point', 0.0 * mm, 0.0 * mm),
        DatumTargetInput('A', 2, 'point', 100.0 * mm, 0.0 * mm),
        DatumTargetInput('A', 3, 'point', 50.0 * mm, 80.0 * mm),
        DatumTargetInput('B', 1, 'point', 0.0 * mm, 10.0 * mm),
        DatumTargetInput('B', 2, 'point', 0.0 * mm, 70.0 * mm),
        DatumTargetInput('C', 1, 'point', 10.0 * mm, 0.0 * mm),
    ]
    dt = build_datum_target_map(targets)
    assert dt.is_321_complete is True
    assert ET.fromstring(dt.svg) is not None
    assert json.dumps(hc.to_dict())
    assert json.dumps(dt.to_dict())


def test_reg_11_plm_fmea_and_fault_tree():
    from kenforma.plm.fmea_fault_tree import (
        FMEAItemSpec,
        FaultTreeNode,
        analyze_dfmea,
        analyze_fault_tree,
    )

    fmea = analyze_dfmea(
        'Actuator',
        [FMEAItemSpec('F1', 'Seal', 'Extrusion', 'Leak', 8, 5, 4, 'Add backup ring', 8, 2, 2)],
    )
    assert fmea.items[0].rpn == 160
    assert fmea.items[0].mitigated_rpn == 32

    root = FaultTreeNode(
        'TOP', 'OR',
        children=(
            FaultTreeNode('A', 'BASIC', 0.01),
            FaultTreeNode('G1', 'AND', children=(FaultTreeNode('B', 'BASIC', 0.1), FaultTreeNode('C', 'BASIC', 0.1))),
        ),
    )
    ft = analyze_fault_tree(root)
    assert ft.top_probability_exact == pytest.approx(1.0 - (1.0 - 0.01) * (1.0 - 0.01), rel=1e-6)
    assert len(ft.minimal_cut_sets) == 2
    assert json.dumps(fmea.to_dict())
    assert json.dumps(ft.to_dict())


def test_reg_12_fem_adhesive_lap_joint_volkersen_and_scarf():
    from kenforma.fem.adhesive_lap_joint import (
        AdhesiveLapJointSpec,
        ScarfJointSpec,
        analyze_adhesive_lap_joint,
        analyze_scarf_joint,
    )

    lap = analyze_adhesive_lap_joint(
        AdhesiveLapJointSpec(
            overlap_length=25.0 * mm, bond_width=25.0 * mm,
            adherend1_thickness=2.0 * mm, adhesive_thickness=0.2 * mm,
            applied_load_n=4000.0, adhesive_preset='epoxy_structural',
        )
    )
    assert lap.volkersen_scf >= 1.0
    assert lap.goland_reissner_peak_peel_mpa > 0.0

    scarf = analyze_scarf_joint(
        ScarfJointSpec(adherend_thickness=2.0 * mm, bond_width=25.0 * mm, scarf_angle_deg=10.0, applied_load_n=4000.0)
    )
    assert scarf.uniform_shear_stress_mpa < lap.volkersen_peak_shear_mpa
    assert json.dumps(lap.to_dict())
    assert json.dumps(scarf.to_dict())


def test_reg_13_tolerance_cmm_form_error_and_audit():
    from kenforma.tolerance.cmm_form_error import (
        audit_cmm_form_inspection,
        fit_circle_roundness,
        fit_plane_flatness,
    )

    th = np.linspace(0.0, 2.0 * math.pi, 24, endpoint=False)
    r = 20.0 + 0.005 * np.cos(3.0 * th)
    circ = fit_circle_roundness(np.column_stack([r * np.cos(th), r * np.sin(th)]), tolerance_mm=0.02)
    assert circ.roundness_error_mm == pytest.approx(0.010, abs=1e-4)
    assert circ.passes_tolerance is True
    assert circ.sampling.nyquist_adequate is True

    plane = fit_plane_flatness([[0, 0, 0], [10, 0, 0], [0, 10, 0], [10, 10, 0.004]], tolerance_mm=0.02)
    audit = audit_cmm_form_inspection([circ, plane])
    assert audit.all_passed is True
    assert json.dumps(audit.to_dict())


def test_reg_14_routing_pipe_expansion_loop_b313():
    from kenforma.routing.pipe_expansion_loop import (
        PipeExpansionLoopSpec,
        analyze_pipe_expansion_loop,
        compare_loop_configurations,
    )

    res = analyze_pipe_expansion_loop(
        PipeExpansionLoopSpec(
            run_length=30_000.0 * mm, outer_diameter=114.3 * mm, wall_thickness=6.02 * mm,
            install_temp_c=20.0, operating_temp_c=200.0, loop_type='U', material='a106_b',
        )
    )
    assert res.thermal_growth_mm > 0.0
    assert res.allowable_stress_range_mpa > 0.0
    assert res.min_required_leg_length_m > 0.0
    cmp = compare_loop_configurations(30_000.0 * mm, 114.3 * mm, 6.02 * mm)
    assert len(cmp) == 3
    assert json.dumps(res.to_dict())
