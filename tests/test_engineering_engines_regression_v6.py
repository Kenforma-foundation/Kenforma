"""Cross-Discipline Regression Gate v6 (Sprints 51-54).

Pure-Python + NumPy end-to-end invariant suite (zero OCC, PyQt6, or OpenGL
required) exercising all 14 engineering modules shipped across Sprints 51-54.
"""

from __future__ import annotations

import json
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

from kenforma.units import mm

SPRINT_51_54_MODULES = (
    'kenforma.toolbox.occ_bevel_gear',
    'kenforma.physics.occ_hydraulic_manifold',
    'kenforma.assembly.occ_robot_arm',
    'kenforma.fem.sandwich_panel',
    'kenforma.toolbox.ballscrew_linear',
    'kenforma.cam.trochoidal_hsc',
    'kenforma.physics.occ_airfoil_wing',
    'kenforma.physics.pneumatic_actuator',
    'kenforma.additive.process_breakeven',
    'kenforma.drawing.weld_bend_table',
    'kenforma.plm.embodied_carbon_lca',
    'kenforma.fem.shock_isolation',
    'kenforma.tolerance.fixture_locator_321',
    'kenforma.routing.hv_creepage_crosstalk',
)


def test_all_sprint_51_54_modules_have_zero_occ_qt_gl_import_footprint() -> None:
    """Importing all 14 Sprint 51-54 modules in a fresh process pulls zero OCC/Qt/GL."""
    imports = '\n'.join(f'import {m}' for m in SPRINT_51_54_MODULES)
    code = (
        'import sys\n'
        f'{imports}\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_sprint51_bevel_gear_and_hydraulic_manifold() -> None:
    """Golden pure-Python invariants for occ_bevel_gear and occ_hydraulic_manifold."""
    from kenforma.physics.occ_hydraulic_manifold import (
        ManifoldBlockSpec,
        ManifoldBoreSpec,
        analyze_hydraulic_manifold,
    )
    from kenforma.toolbox.occ_bevel_gear import BevelGearPairSpec, analyze_bevel_gear_pair

    bevel = analyze_bevel_gear_pair(BevelGearPairSpec(
        outer_module=3.0 * mm, z_pinion=18, z_gear=36, face_width=18.0 * mm,
        pinion_torque_nm=60.0, pinion_rpm=1200.0,
    ))
    assert bevel.gear_ratio == pytest.approx(2.0, rel=1e-9)
    assert bevel.pinion_pitch_cone_deg + bevel.gear_pitch_cone_deg == pytest.approx(90.0, abs=1e-6)
    assert bevel.agma_bending_stress_mpa > 0.0 and bevel.agma_contact_stress_mpa > 0.0

    bores = (
        ManifoldBoreSpec('P_main', (0.0, 25.0, 30.0), (100.0, 25.0, 30.0), 12.0 * mm, 'P'),
        ManifoldBoreSpec('T_main', (0.0, 58.0, 30.0), (100.0, 58.0, 30.0), 12.0 * mm, 'T'),
    )
    mf = analyze_hydraulic_manifold(ManifoldBlockSpec(120.0 * mm, 80.0 * mm, 60.0 * mm, bores))
    assert mf.min_inter_gallery_wall_mm == pytest.approx(21.0, rel=1e-9)
    assert mf.passes_design is True


def test_sprint52_robot_arm_sandwich_panel_ballscrew_and_trochoidal() -> None:
    """Golden invariants for occ_robot_arm, sandwich_panel, ballscrew_linear, trochoidal_hsc."""
    from kenforma.assembly.occ_robot_arm import (
        compute_static_joint_torques,
        default_6dof_industrial_arm,
        forward_kinematics,
    )
    from kenforma.cam.trochoidal_hsc import (
        generate_trochoidal_slot_toolpath,
        optimize_radial_chip_thinning,
    )
    from kenforma.fem.sandwich_panel import SandwichPanelSpec, analyze_sandwich_panel
    from kenforma.toolbox.ballscrew_linear import (
        BallScrewSpec,
        LinearGuideSpec,
        analyze_ball_screw,
        analyze_linear_guide,
    )

    arm = default_6dof_industrial_arm()
    fk = forward_kinematics(arm, (0.0, 35.0, -45.0, 0.0, 30.0, 0.0))
    tq = compute_static_joint_torques(arm, (0.0, 35.0, -45.0, 0.0, 30.0, 0.0))
    assert fk.manipulability > 0.0 and tq.max_abs_torque_nm > 0.0

    sw = analyze_sandwich_panel(SandwichPanelSpec(
        span_length=500.0 * mm, panel_width=100.0 * mm,
        face_thickness=1.2 * mm, core_thickness=15.0 * mm,
        total_load_n=1200.0, core='nomex_honeycomb',
    ))
    assert sw.total_deflection_mm == pytest.approx(sw.bending_deflection_mm + sw.shear_deflection_mm, rel=1e-9)
    assert sw.wrinkling_critical_mpa > 0.0

    bs = analyze_ball_screw(
        BallScrewSpec(25.0 * mm, 21.5 * mm, 10.0 * mm, 800.0 * mm, 18000.0),
        axial_load_n=3000.0, operating_rpm=1200.0,
    )
    lg = analyze_linear_guide(LinearGuideSpec(24000.0, 42000.0), 4000.0)
    assert bs.passes_design is True and lg.l10_km > 0.0

    rctf = optimize_radial_chip_thinning(10.0 * mm, 1.0 * mm, 15.0 * mm, 35.0 * mm, flutes=5)
    tr = generate_trochoidal_slot_toolpath(80.0 * mm, 16.0 * mm, 10.0 * mm, 10.0 * mm, 1.0 * mm, 10.0 * mm)
    assert rctf.chip_thinning_factor > 1.0 and 'G03' in tr.gcode


def test_sprint53_airfoil_pneumatic_breakeven_and_weld_bend_table() -> None:
    """Golden invariants for occ_airfoil_wing, pneumatic_actuator, process_breakeven, weld_bend_table."""
    from kenforma.additive.process_breakeven import (
        PartManufacturingSpec,
        evaluate_manufacturing_processes,
    )
    from kenforma.drawing.weld_bend_table import (
        BendTableRow,
        SurfaceFinishSpec,
        WeldMapRow,
        compile_bend_table,
        compile_weld_map,
        evaluate_surface_finish,
    )
    from kenforma.physics.occ_airfoil_wing import generate_naca4_coordinates, size_wing_planform
    from kenforma.physics.pneumatic_actuator import (
        PneumaticCylinderSpec,
        analyze_iso6358_valve_flow,
        analyze_pneumatic_cylinder,
    )

    coords = generate_naca4_coordinates('2412', n_points_per_surface=20)
    wing = size_wing_planform(600.0 * mm, 220.0 * mm, 120.0 * mm, naca_code='2412')
    assert len(coords) > 20 and wing.lift_n > 0.0 and wing.l_over_d > 0.0

    vf = analyze_iso6358_valve_flow(2.5, 0.35, 700.0, 100.0)
    cyl = analyze_pneumatic_cylinder(PneumaticCylinderSpec(
        bore_diameter=50.0 * mm, rod_diameter=20.0 * mm, stroke=200.0 * mm,
        supply_gauge_kpa=600.0, moving_mass_kg=10.0, target_velocity_m_s=0.4,
        cushion_length=20.0 * mm,
    ))
    assert vf.is_choked is True and cyl.extend_force_effective_n > cyl.retract_force_effective_n > 0.0

    brk = evaluate_manufacturing_processes(
        PartManufacturingSpec(35.0, 120.0 * mm, 1.5 * mm, 'polymer'), target_qty=50000
    )
    assert brk.recommended_process == 'Injection_Molding'

    sf = evaluate_surface_finish(SurfaceFinishSpec(ra_um=1.6, lay='='))
    bt = compile_bend_table([BendTableRow('B1', 'UP', 90.0, 2.0 * mm, 3.4 * mm, 0.4)])
    wm = compile_weld_map([WeldMapRow('W1', 'fillet', 5.0 * mm, 100.0 * mm, 'GMAW', 2)])
    assert sf.iso_grade == 'N7' and ET.fromstring(bt.svg_group).tag == 'g' and ET.fromstring(wm.svg_group).tag == 'g'


def test_sprint54_lca_shock_fixture321_and_hv_creepage() -> None:
    """Golden invariants for embodied_carbon_lca, shock_isolation, fixture_locator_321, hv_creepage_crosstalk."""
    from kenforma.fem.shock_isolation import (
        ShockIsolatorSpec,
        compute_classical_shock_srs,
        size_shock_isolator_mount,
    )
    from kenforma.plm.embodied_carbon_lca import LCAPartSpec, evaluate_bom_carbon_lca
    from kenforma.routing.hv_creepage_crosstalk import (
        analyze_harness_crosstalk,
        analyze_iec60664_insulation,
    )
    from kenforma.tolerance.fixture_locator_321 import (
        FeatureTargetSpec,
        build_round_diamond_pin_fixture,
    )

    lca = evaluate_bom_carbon_lca('Chassis', 'A', [
        LCAPartSpec('P1', 'Frame', 'al_6061_virgin', 'cnc_3axis', 2.0, qty=1),
        LCAPartSpec('P2', 'Cover', 'al_6061_recycled', 'sheet_metal', 1.0, qty=2),
    ])
    assert lca.total_co2e_kg > 0.0 and 0.0 <= lca.weighted_mci <= 1.0

    srs = compute_classical_shock_srs('half_sine', 50.0, 11.0)
    iso = size_shock_isolator_mount(ShockIsolatorSpec(
        payload_mass_kg=10.0, n_isolators=4, isolator_stiffness_n_mm=20.0,
        damping_ratio=0.10, shock_peak_g=50.0, shock_duration_ms=11.0,
        max_allowable_g=35.0, available_sway_space=25.0 * mm,
    ))
    assert srs.max_amplification > 1.0 and iso.transmitted_peak_g > 0.0

    fix = build_round_diamond_pin_fixture(
        [(0.0, 0.0), (100.0, 0.0), (0.0, 100.0)], 0.01 * mm,
        (0.0, 0.0), 0.04 * mm, (100.0, 0.0), 0.06 * mm,
        targets=[FeatureTargetSpec('H1', (200.0, 0.0, 20.0))],
    )
    assert fix.pose_wc_rotation_mrad[2] == pytest.approx(0.5, rel=1e-9)

    hv = analyze_iec60664_insulation(400.0, 4.0, pollution_degree=2, material_group='II', altitude_m=3000.0)
    xt = analyze_harness_crosstalk(1.0 * mm, 4.0 * mm, 10.0 * mm, 500.0 * mm, 12.0, 50.0)
    assert hv.min_creepage_mm >= hv.min_clearance_mm > 0.0 and xt.next_peak_v > 0.0
    assert json.loads(json.dumps(hv.to_dict()))['altitude_factor'] > 1.0
