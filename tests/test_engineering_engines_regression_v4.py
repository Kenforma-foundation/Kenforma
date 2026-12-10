"""Cross-Discipline Regression Gate v4 (Sprints 37-44).

Pure-Python + NumPy end-to-end invariant suite (zero OCC, PyQt6, or OpenGL
required) exercising all 20 engineering modules shipped across Sprints 37-44.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from kenforma.units import mm

SPRINT_37_44_MODULES = (
    'kenforma.fem.plasticity_neuber',
    'kenforma.toolbox.torsion_leaf_springs',
    'kenforma.sheet_metal.forming_dies',
    'kenforma.cam.setup_sheet',
    'kenforma.physics.pump_system_curve',
    'kenforma.additive.lpbf_process_window',
    'kenforma.tolerance.mechanism_stackup',
    'kenforma.sheet_metal.occ_flange_builder',
    'kenforma.toolbox.occ_helical_gear',
    'kenforma.mold.occ_ejector_slider',
    'kenforma.fem.rotordynamics',
    'kenforma.toolbox.splines_couplings',
    'kenforma.cam.swarf_5axis',
    'kenforma.drawing.auto_balloon_fcf',
    'kenforma.physics.compressible_valve',
    'kenforma.additive.supports_warpage',
    'kenforma.plm.requirements_trace',
    'kenforma.fem.random_vibration',
    'kenforma.tolerance.statistical_cpk',
    'kenforma.routing.pcb_thermal_emi',
)


def test_all_sprint_37_44_modules_have_zero_occ_qt_gl_import_footprint() -> None:
    """Importing all 20 Sprint 37-44 modules in a fresh process pulls zero OCC/Qt/GL."""
    imports = '\n'.join(f'import {m}' for m in SPRINT_37_44_MODULES)
    code = (
        'import sys\n'
        f'{imports}\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_sprint37_40_fem_toolbox_sheet_metal_and_cam() -> None:
    """Golden invariants for plasticity_neuber, torsion_leaf_springs, forming_dies, setup_sheet."""
    from kenforma.cam.setup_sheet import SetupOperationEntry, SetupSheetSpec, compile_setup_sheet
    from kenforma.fem.plasticity_neuber import evaluate_ramberg_osgood, solve_neuber_notch
    from kenforma.sheet_metal.forming_dies import (
        analyze_cylindrical_deep_draw,
        analyze_punching_operation,
    )
    from kenforma.toolbox.torsion_leaf_springs import (
        design_multi_leaf_spring,
        design_torsion_spring,
    )

    ro = evaluate_ramberg_osgood(450.0, material='steel_4140')
    assert ro.total_strain > ro.elastic_strain > 0.0
    neuber = solve_neuber_notch(300.0, kt=2.5, material='steel_4140', method='neuber')
    glinka = solve_neuber_notch(300.0, kt=2.5, material='steel_4140', method='glinka')
    assert neuber.local_stress_mpa > 300.0
    assert glinka.local_stress_mpa > 300.0

    tors = design_torsion_spring(3.0 * mm, 24.0 * mm, active_coils=6.0, torque_nm=2.5)
    assert tors.max_bending_stress_mpa > 0.0 and tors.angular_deflection_deg > 0.0
    leaf = design_multi_leaf_spring(600.0 * mm, 50.0 * mm, 6.0 * mm, 2, 4, central_load_n=2000.0)
    assert leaf.spring_rate_n_per_mm > 0.0 and leaf.max_bending_stress_mpa > 0.0

    punch = analyze_punching_operation(120.0 * mm, 2.0 * mm, material='steel_mild_1018')
    assert punch.cutting_force_kn > 0.0 and punch.total_press_tonnes > 0.0
    draw = analyze_cylindrical_deep_draw(60.0 * mm, 40.0 * mm, 1.2 * mm, material='steel_mild_1018')
    assert draw.blank_diameter_mm > 60.0 and draw.limiting_drawing_ratio > 1.0

    spec = SetupSheetSpec('PN-4501', 'B', (120.0, 80.0, 40.0), 'Al 6061-T6')
    ops = [
        SetupOperationEntry(10, 'Face', 1, '50mm Face Mill', 6000.0, 1200.0, 45.0),
        SetupOperationEntry(20, 'Pocket', 2, '10mm End Mill', 9000.0, 900.0, 110.0),
    ]
    sheet = compile_setup_sheet(spec, ops, batch_qty=50)
    assert sheet.total_cycle_time_s > 155.0
    assert json.loads(json.dumps(sheet.to_dict()))['spec']['part_number'] == 'PN-4501'


def test_sprint37_40_pump_lpbf_and_mechanism_stackup() -> None:
    """Golden invariants for pump_system_curve, lpbf_process_window, mechanism_stackup."""
    from kenforma.additive.lpbf_process_window import evaluate_lpbf_parameters, recommend_lpbf_speed
    from kenforma.physics.pump_system_curve import (
        CentrifugalPumpCurve,
        SystemCurveSpec,
        scale_pump_affinity_laws,
        solve_pump_operating_point,
    )
    from kenforma.tolerance.mechanism_stackup import (
        analyze_four_bar_transmission,
        analyze_slider_crank_tolerance,
    )

    pump = CentrifugalPumpCurve(shutoff_head_m=38.0, head_coeff_k=0.0004, bep_flow_lpm=180.0)
    sys_curve = SystemCurveSpec(static_head_m=10.0, friction_coeff_k=0.0003)
    op = solve_pump_operating_point(pump, sys_curve)
    assert op.operating_flow_lpm > 0.0 and op.operating_head_m > 10.0 and op.npsh_margin_m > 0.0
    scaled = scale_pump_affinity_laws(pump, rpm_ratio=1.2)
    assert scaled.shutoff_head_m == pytest.approx(38.0 * 1.44, rel=1e-9)

    v_rec = recommend_lpbf_speed(280.0, 0.12 * mm, 0.04 * mm, alloy='ti6al4v')
    lpbf = evaluate_lpbf_parameters(280.0, v_rec, 0.12 * mm, 0.04 * mm, alloy='ti6al4v')
    assert lpbf.ved_j_mm3 > 0.0 and lpbf.regime == 'optimal_conduction'

    fb = analyze_four_bar_transmission(
        100.0 * mm, 30.0 * mm, 90.0 * mm, 70.0 * mm, 45.0, [0.05, 0.05, 0.05, 0.05], samples=500, seed=7
    )
    assert 0.0 < fb.nominal_transmission_angle_deg < 180.0
    sc = analyze_slider_crank_tolerance(30.0 * mm, 0.05 * mm, 100.0 * mm, 0.05 * mm, 60.0, samples=500, seed=7)
    assert sc.nominal_position_mm > 0.0 and sc.mc_std_mm > 0.0


def test_sprint41_42_pure_python_occ_builders_sizing_and_dxf(tmp_path: Path) -> None:
    """Golden pure-Python checks for occ_flange_builder, occ_helical_gear, occ_ejector_slider."""
    from kenforma.mold.occ_ejector_slider import (
        size_angled_lifter,
        size_ejector_pin_system,
        size_mold_slider,
    )
    from kenforma.sheet_metal.occ_flange_builder import (
        SheetMetalEnclosureSpec,
        compute_enclosure_flat_pattern,
        export_flat_pattern_dxf,
    )
    from kenforma.toolbox.occ_helical_gear import HelicalGearSpec, analyze_helical_gear_mesh

    enc = SheetMetalEnclosureSpec(
        base_width=100.0 * mm, base_length=80.0 * mm, flange_height=25.0 * mm,
        thickness=2.0 * mm, bend_radius=2.0 * mm, flange_sides=('left', 'right'),
    )
    flat = compute_enclosure_flat_pattern(enc)
    assert flat.flat_width_mm > 100.0 and len(flat.bend_lines_mm) == 2
    dxf_path = tmp_path / 'enclosure.dxf'
    dxf_res = export_flat_pattern_dxf(flat, dxf_path)
    assert dxf_path.exists() and 'AC1009' in dxf_path.read_text(encoding='utf-8')
    assert dxf_res.entity_count > 0

    pinion = HelicalGearSpec(2.0 * mm, 12, 16.0 * mm, helix_angle_deg=20.0, hand='right')
    gear = HelicalGearSpec(2.0 * mm, 18, 16.0 * mm, helix_angle_deg=20.0, hand='left')
    mesh = analyze_helical_gear_mesh(pinion, gear, input_torque_nm=25.0)
    assert mesh.axial_thrust_force_n == pytest.approx(
        mesh.tangential_force_n * math.tan(math.radians(20.0)), rel=1e-9
    )

    slider = size_mold_slider(8.0 * mm)
    lifter = size_angled_lifter(6.0 * mm)
    eject = size_ejector_pin_system(240.0 * mm, 35.0 * mm, 2.5 * mm)
    assert slider.required_stroke_mm > 8.0 and lifter.tip_deflection_mm > 0.0 and eject.total_ejection_force_n > 0.0


def test_sprint42_rotordynamics_splines_and_swarf_5axis() -> None:
    """Golden invariants for rotordynamics, splines_couplings, swarf_5axis."""
    from kenforma.cam.swarf_5axis import generate_5axis_swarf_toolpath
    from kenforma.fem.rotordynamics import RotorSpec, analyze_rotordynamics
    from kenforma.toolbox.splines_couplings import (
        FlangedCouplingSpec,
        FlexibleCouplingSpec,
        InvoluteSplineSpec,
        analyze_flanged_coupling,
        analyze_flexible_coupling,
        analyze_involute_spline,
    )

    rotor = RotorSpec(400.0 * mm, 30.0 * mm, 160.0 * mm, 25.0 * mm, operating_rpm=3600.0)
    rd = analyze_rotordynamics(rotor)
    assert rd.campbell.forward_critical_rpms[0] >= rd.campbell.backward_critical_rpms[0] > 0.0
    assert rd.campbell.zero_speed_natural_hz[0] > 0.0

    sp = analyze_involute_spline(InvoluteSplineSpec(2.0 * mm, 18, 30.0 * mm), torque_nm=250.0)
    assert sp.passed is True and sp.wear_safety_factor > 1.0
    fl = analyze_flanged_coupling(
        FlangedCouplingSpec(40.0 * mm, 110.0 * mm, 10.0 * mm, 6, 14.0 * mm, 50.0 * mm, 12.0 * mm, 8.0 * mm),
        torque_nm=400.0,
    )
    assert fl.passed is True
    fx = analyze_flexible_coupling(FlexibleCouplingSpec(300.0, 600.0, 1.0, 0.4 * mm), 150.0)
    assert fx.passed is True

    theta = np.linspace(0.0, 0.5 * math.pi, 10)
    lower = np.column_stack([40.0 * np.cos(theta), 40.0 * np.sin(theta), np.zeros_like(theta)])
    upper = np.column_stack([35.0 * np.cos(theta), 35.0 * np.sin(theta), np.full_like(theta, 20.0)])
    swarf = generate_5axis_swarf_toolpath(lower, upper, 10.0 * mm, 25.0 * mm)
    assert 'G43.4' in swarf.gcode and len(swarf.points) == 10


def test_sprint43_drawing_compressible_valve_and_am_supports() -> None:
    """Golden invariants for auto_balloon_fcf, compressible_valve, supports_warpage."""
    from kenforma.additive.supports_warpage import (
        assess_thermal_warpage_risk,
        classify_overhangs,
        estimate_support_plan,
        warpage_material_preset,
    )
    from kenforma.drawing.auto_balloon_fcf import (
        BalloonAnchor,
        RevisionRow,
        TitleBlockMeta,
        layout_bom_balloons,
        parse_and_validate_fcf,
        validate_title_block_rev_sync,
    )
    from kenforma.physics.compressible_valve import (
        analyze_fanno_flow,
        analyze_isentropic_nozzle,
        analyze_normal_shock,
        size_gas_control_valve,
        size_liquid_control_valve,
    )

    anchors = [BalloonAnchor(1, 20.0, 30.0), BalloonAnchor(2, 80.0, 30.0), BalloonAnchor(3, 50.0, 70.0)]
    bl = layout_bom_balloons(anchors, (0.0, 0.0, 100.0, 80.0))
    assert '<g' in bl.svg_group and bl.crossing_count == 0
    sync = validate_title_block_rev_sync(
        TitleBlockMeta('PN-1', 'B', 'ECO-2', 'J. Doe', '2026-12-01'),
        [RevisionRow('A', '2026-11-01', 'ECO-1', 'J. Doe'), RevisionRow('B', '2026-12-01', 'ECO-2', 'J. Doe')],
    )
    assert sync.valid is True
    assert parse_and_validate_fcf('position | 0.05 MMC | A | B | C').valid is True

    noz = analyze_isentropic_nozzle(10.0 * mm, p0_kpa=500.0, t0_k=300.0, p_back_kpa=100.0)
    assert noz.is_choked is True and noz.mass_flow_kg_s > 0.0
    shk = analyze_normal_shock(2.0)
    assert shk.m2 < 1.0 and shk.p02_over_p01 < 1.0
    assert analyze_fanno_flow(0.5, 50.0 * mm, 0.02).choking_length_m > 0.0
    assert size_liquid_control_valve(10.0, 400.0, 250.0, 2.34).cv_gpm > 0.0
    assert size_gas_control_valve(500.0, 600.0, 300.0, 300.0).cv_gpm > 0.0

    verts = np.array([[0, 0, 10], [20, 0, 10], [20, 10, 10], [0, 10, 10]], dtype=float)
    faces = np.array([[0, 2, 1], [0, 3, 2]], dtype=int)
    oh = classify_overhangs(verts, faces, critical_angle_deg=45.0)
    assert oh.overhang_area_mm2 == pytest.approx(200.0, rel=1e-9)
    assert estimate_support_plan(oh, style='tree').support_volume_mm3 > 0.0
    warp = assess_thermal_warpage_risk(warpage_material_preset('Ti6Al4V', preheat_temp_c=150.0, max_scan_length=25.0 * mm))
    assert warp.risk_grade in ('LOW', 'MODERATE', 'HIGH')


def test_sprint44_plm_random_vibration_statistical_cpk_and_pcb_emi() -> None:
    """Golden invariants for requirements_trace, random_vibration, statistical_cpk, pcb_thermal_emi."""
    from kenforma.fem.random_vibration import (
        analyze_miles_sdof,
        analyze_steinberg_3band_fatigue,
        compute_steinberg_pcb_allowable_deflection,
        integrate_psd_grms,
    )
    from kenforma.plm.requirements_trace import Requirement, TraceLink, evaluate_digital_thread
    from kenforma.routing.pcb_thermal_emi import (
        analyze_emi_shielding,
        analyze_pcb_trace,
        analyze_thermal_via_array,
    )
    from kenforma.tolerance.statistical_cpk import (
        ToleranceContributor,
        analyze_statistical_stackup,
        optimize_tolerance_allocation,
    )

    reqs = [Requirement('REQ-1', 'Max stress'), Requirement('REQ-2', 'Max mass')]
    links = [TraceLink('REQ-1', ('Boss1',), 'FEM-1', 'pass', 25.0), TraceLink('REQ-2', ('Pad',), 'MASS-1', 'pass', 10.0)]
    mat = evaluate_digital_thread('Demo', 'A', reqs, links)
    assert mat.coverage_pct == pytest.approx(100.0) and mat.compliant is True

    psd = integrate_psd_grms('nasa_gevs_14_1grms')
    assert psd.g_rms == pytest.approx(14.1, abs=0.2)
    miles = analyze_miles_sdof(200.0, 10.0, 'nasa_gevs_14_1grms')
    assert miles.g_rms_response > 0.0
    assert analyze_steinberg_3band_fatigue(200.0, 25.0, 2.0, 150.0).cumulative_damage >= 0.0
    assert compute_steinberg_pcb_allowable_deflection(150.0 * mm, 1.6 * mm, 20.0 * mm).z_allow_3sigma_mm > 0.0

    chain = [
        ToleranceContributor('a', 50.0 * mm, 0.10 * mm, cost_b=1.0),
        ToleranceContributor('b', 49.0 * mm, 0.08 * mm, sensitivity=-1.0, cost_b=8.0),
    ]
    st = analyze_statistical_stackup(chain, 0.6 * mm, 1.4 * mm, n_samples=5000, seed=11)
    assert st.cp > 1.0 and st.mc_yield_pct > 99.0
    opt = optimize_tolerance_allocation(chain, 0.12 * mm)
    assert opt.feasible is True and opt.optimized_cost <= opt.baseline_cost

    tr = analyze_pcb_trace(1.5 * mm, 0.035 * mm, 80.0 * mm, current_a=2.5)
    vias = analyze_thermal_via_array(9, 0.3 * mm, 0.025 * mm, 1.6 * mm, power_w=3.0)
    emi = analyze_emi_shielding(1.0 * mm, 1e8, material='aluminum')
    assert tr.temp_rise_c > 0.0 and vias.total_r_th_c_per_w > 0.0 and emi.effective_se_db > 40.0
