"""Cross-discipline numerical stability & engineering invariant regression gate.

Pure-Python + NumPy (zero OCC/Qt, zero wall-clock assertions) end-to-end physics
and engineering invariant checks across all Sprints 15-24 modules.
"""

from __future__ import annotations

import math
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from kenforma.units import UnitSystem, degree, mm, second


def _unit_cube_mesh(size_mm: float = 20.0) -> tuple[np.ndarray, np.ndarray]:
    s = float(size_mm)
    verts = np.array(
        [[0, 0, 0], [s, 0, 0], [s, s, 0], [0, s, 0],
         [0, 0, s], [s, 0, s], [s, s, s], [0, s, s]],
        dtype=np.float64,
    )
    tris = np.array(
        [[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7],
         [0, 1, 5], [0, 5, 4], [2, 3, 7], [2, 7, 6],
         [0, 4, 7], [0, 7, 3], [1, 2, 6], [1, 6, 5]],
        dtype=np.int64,
    )
    return verts, tris


def test_01_sketch3d_variational_solver_zero_residual():
    from kenforma.sketch3d import Sketch3D
    from kenforma.solver.solver3d import solve_sketch3d

    sk = Sketch3D('frame3d')
    p0 = sk.point((0.0 * mm, 0.0 * mm, 0.0 * mm))
    p1 = sk.point((42.0 * mm, 1.5 * mm, -0.5 * mm))
    p2 = sk.point((42.0 * mm, 31.0 * mm, 0.2 * mm))
    l1, l2 = sk.line(p0, p1), sk.line(p1, p2)
    sk.constrain(
        sk.fixed_point(p0),
        sk.parallel_to_axis(l1, 'x'),
        sk.length(l1) == 40.0 * mm,
        sk.parallel_to_axis(l2, 'y'),
        sk.length(l2) == 30.0 * mm,
    )
    res = solve_sketch3d(sk)
    assert res.converged is True
    assert res.residual < 1e-6


def test_02_motion_study_gear_train_ratio_and_envelope():
    from kenforma.assembly import Assembly, KinematicCoupling, MotionStudyEngine, MotorDriver, PartInstance

    units = UnitSystem('mm', 'degree')

    class _Box:
        def bbox_si(self):
            return (-0.01, -0.01, 0.0), (0.01, 0.01, 0.005)

    asm = Assembly('gears', units, base_path=Path('/tmp'))
    g1 = PartInstance(name='pinion', source_path=Path('p.kenforma'), part=_Box(), units=units)
    g2 = PartInstance(name='gear', source_path=Path('g.kenforma'), part=_Box(), units=units)
    g2.translate(30.0 * mm, 0.0 * mm, 0.0 * mm)
    asm._instances.extend((g1, g2))

    eng = MotionStudyEngine(asm)
    eng.add_driver(MotorDriver.rotary_rpm('pinion', 60.0, axis=(0, 0, 1)))
    eng.add_coupling(KinematicCoupling.gear('pinion', 'gear', driver_teeth=12, driven_teeth=24))
    res = eng.run(duration=1.0 * second, n_steps=11)
    assert abs(res.displacements['gear'][-1] / res.displacements['pinion'][-1]) == pytest.approx(0.5, rel=1e-6)
    assert res.swept_envelopes['pinion'].volume_m3 > 0.0


def test_03_mold_draft_split_and_quadratic_cooling():
    from kenforma.mold.injection_sizing import compute_cooling_time_s
    from kenforma.mold.tooling import MoldEdge, MoldFace, analyze_draft, compute_tooling_split, extract_parting_line

    faces = [
        MoldFace('top', (0.0, 0.0, 1.0), area_mm2=100.0),
        MoldFace('bot', (0.0, 0.0, -1.0), area_mm2=100.0),
        MoldFace('side', (math.cos(math.radians(3.0)), 0.0, math.sin(math.radians(3.0))), area_mm2=50.0),
    ]
    draft = analyze_draft(faces, min_draft_angle=1.0 * degree)
    assert draft.positive_face_ids == ('top', 'side') and draft.negative_face_ids == ('bot',)
    pl = extract_parting_line(faces, [MoldEdge('e0', 'top', 'bot', (0.0 * mm, 0.0 * mm, 5.0 * mm), (10.0 * mm, 0.0 * mm, 5.0 * mm))])
    assert len(pl.parting_edge_ids) == 1
    split = compute_tooling_split((0.0 * mm, 0.0 * mm, 0.0 * mm), (20.0 * mm, 20.0 * mm, 10.0 * mm), 5.0 * mm, 15.0 * mm, 15.0 * mm)
    assert split.core_block.volume_mm3 > 0.0 and split.cavity_block.volume_mm3 > 0.0
    t_thin = compute_cooling_time_s(2.0 * mm, 'abs').cooling_time_s
    t_thick = compute_cooling_time_s(4.0 * mm, 'abs').cooling_time_s
    assert t_thick / t_thin == pytest.approx(4.0, rel=1e-6)


def test_04_cam_pocket_surface_raster_and_grbl_drilling():
    from kenforma.cam.drilling_and_post import DrillTool, HoleOpSpec, emit_post_gcode, generate_drilling_toolpath
    from kenforma.cam.surface_finishing import generate_3axis_raster_finishing
    from kenforma.cam.toolpath import CuttingParams, EndMillTool, generate_pocket_toolpath

    params = CuttingParams(8000.0, 800.0, 200.0, 2.0 * mm, 0.5, 5.0 * mm)
    pocket = generate_pocket_toolpath((0.0 * mm, 0.0 * mm), (20.0 * mm, 20.0 * mm), 0.0 * mm, -4.0 * mm, EndMillTool('flat', 6.0 * mm, 20.0 * mm), params)
    assert len(pocket.moves) > 0

    xs, ys = np.linspace(0.0, 20.0, 11), np.linspace(0.0, 20.0, 11)
    z_grid = np.full((11, 11), 0.0, dtype=np.float64)
    surf = generate_3axis_raster_finishing(z_grid, xs, ys, EndMillTool('ball', 6.0 * mm, 20.0 * mm), params, 0.05 * mm)
    assert min(m.z_mm for m in surf.operation.moves) >= 0.0 - 1e-6

    holes = [HoleOpSpec('peck', (10.0 * mm, 10.0 * mm), 0.0 * mm, -8.0 * mm, 2.0 * mm, peck_depth=4.0 * mm)]
    drill_op = generate_drilling_toolpath(holes, DrillTool(5.0 * mm, 40.0 * mm), 3000.0, 200.0, 5.0 * mm)
    grbl = emit_post_gcode(drill_op, profile='grbl')
    assert 'G83' not in grbl and 'G01' in grbl


def test_05_gdt_stackup_and_iso286_press_fit():
    from kenforma.tolerance.iso286_fits import compute_iso286_fit, compute_press_fit_torque
    from kenforma.tolerance.stackup import ToleranceDimension, analyze_stackup

    dims = [
        ToleranceDimension('housing', 50.0 * mm, 0.2 * mm, 0.2 * mm, sign=1),
        ToleranceDimension('shaft', 49.0 * mm, 0.1 * mm, 0.1 * mm, sign=-1),
    ]
    st = analyze_stackup(dims, 0.5 * mm, 1.5 * mm)
    assert (st.wc_max_mm - st.wc_min_mm) >= (st.rss_max_mm - st.rss_min_mm) > 0.0

    fit = compute_iso286_fit(25.0 * mm, 'H7', 'p6')
    assert fit.fit_type == 'interference'
    pf = compute_press_fit_torque(25.0 * mm, 50.0 * mm, 20.0 * mm, 0.01 * mm)
    assert pf.max_torque_nm > 0.0 and pf.interface_pressure_mpa > 0.0


def test_06_mass_inertia_beam_buckling_and_thermal_wall():
    from kenforma.physics.beam_mechanics import analyze_beam, analyze_column_buckling, rect_section
    from kenforma.physics.mass_properties import compute_mesh_mass_properties
    from kenforma.physics.thermal_transfer import ThermalLayer, analyze_composite_wall

    verts, tris = _unit_cube_mesh(20.0)
    mp = compute_mesh_mass_properties(verts, tris, density_kg_m3=2700.0)
    assert mp.volume_mm3 == pytest.approx(8000.0, rel=1e-6)
    assert np.all(np.linalg.eigvalsh(np.asarray(mp.inertia_cog_kg_mm2)) > 0.0)

    sec = rect_section(20.0 * mm, 40.0 * mm)
    beam = analyze_beam(500.0 * mm, sec, elastic_modulus_gpa=200.0, load_n=1000.0)
    assert beam.max_deflection_mm > 0.0 and beam.max_bending_stress_mpa > 0.0
    col = analyze_column_buckling(1000.0 * mm, sec, 200.0, 250.0, 5000.0)
    assert col.critical_load_n > 0.0

    wall = analyze_composite_wall([ThermalLayer('steel', 10.0 * mm, 50.0), ThermalLayer('insul', 20.0 * mm, 0.5)], area_mm2=1e4, t_hot_c=200.0, t_cold_c=20.0)
    assert wall.heat_transfer_w > 0.0
    assert wall.interface_temps_c[0] > wall.interface_temps_c[1] > wall.interface_temps_c[2]


def test_07_fem_fatigue_clt_lame_and_sdof_resonance():
    from kenforma.fem.composites import LaminatePly, analyze_laminate
    from kenforma.fem.fatigue_and_bolts import SN_MATERIALS, StressCycleBlock, analyze_fatigue
    from kenforma.fem.pressure_vessels import analyze_thick_wall_lame, analyze_thin_wall_vessel
    from kenforma.fem.vibration_dynamics import analyze_sdof_vibration

    mat = SN_MATERIALS['steel_4140']
    f1 = analyze_fatigue([StressCycleBlock('b1', 300.0, -200.0, 50000)], mat)
    f2 = analyze_fatigue([StressCycleBlock('b2', 300.0, -200.0, 100000)], mat)
    assert f2.total_damage == pytest.approx(2.0 * f1.total_damage, rel=1e-6)

    lam = analyze_laminate([LaminatePly(0.0, 0.2 * mm), LaminatePly(90.0, 0.2 * mm), LaminatePly(90.0, 0.2 * mm), LaminatePly(0.0, 0.2 * mm)])
    assert np.linalg.norm(lam.b_matrix) < 1e-9

    thin = analyze_thin_wall_vessel(500.0 * mm, 10.0 * mm, 2.0)
    thick = analyze_thick_wall_lame(500.0 * mm, 510.0 * mm, 2.0)
    assert thick.inner.hoop_stress_mpa == pytest.approx(thin.hoop_stress_mpa, rel=0.02)

    zeta = 0.05
    fn = (1.0 / (2.0 * math.pi)) * math.sqrt(4000.0 / 2.0)
    vib = analyze_sdof_vibration(2.0, 4000.0, zeta, fn)
    assert vib.dynamic_magnification_factor == pytest.approx(1.0 / (2.0 * zeta), rel=1e-6)


def test_08_toolbox_gears_bolts_keys_and_belt_capstan():
    from kenforma.toolbox.belt_chain_drives import design_belt_drive
    from kenforma.toolbox.fasteners_and_keys import compute_bolt_torque_and_preload, design_parallel_key
    from kenforma.toolbox.mechanical import design_spur_gear_pair

    gear = design_spur_gear_pair(2.0 * mm, 20, 40, 15.0 * mm, 25.0)
    assert gear.gear_ratio == pytest.approx(2.0, rel=1e-9) and gear.lewis_bending_stress_mpa > 0.0
    bolt = compute_bolt_torque_and_preload('M10', '8.8')
    assert bolt.target_preload_kn > 0.0 and bolt.tightening_torque_nm > 0.0
    key = design_parallel_key(30.0 * mm, 120.0, 100.0, 200.0)
    assert key.required_length_mm > 0.0
    belt = design_belt_drive(100.0 * mm, 200.0 * mm, 400.0 * mm, 1200.0, 5.0)
    assert belt.tight_tension_n > belt.slack_tension_n > 0.0


def test_09_routing_harness_hydraulics_and_hvac():
    from kenforma.routing.harness import AWG_PRESETS, HarnessSegment, HarnessWire, analyze_harness
    from kenforma.routing.hvac_ducts import equivalent_circular_diameter
    from kenforma.routing.hydraulics import PipeSegment, analyze_pipe_run

    seg = HarnessSegment('S1', [(0.0 * mm, 0.0 * mm, 0.0 * mm), (2000.0 * mm, 0.0 * mm, 0.0 * mm)], 20.0 * mm)
    har = analyze_harness([seg], [HarnessWire('W1', AWG_PRESETS[14], ('S1',), 'red', 'PWR', current_a=5.0)])
    assert har.segments[0].conduit_fill_ratio > 0.0
    hyd = analyze_pipe_run([PipeSegment('P1', 5000.0 * mm, 25.0 * mm)], flow_rate_lpm=30.0, fluid='water_20c')
    assert hyd.total_pressure_drop_kpa > 0.0
    de = equivalent_circular_diameter(300.0 * mm, 300.0 * mm)
    assert float(de.to('mm').magnitude) == pytest.approx(1.30 * (300.0 ** 1.25) / (600.0 ** 0.25), rel=1e-6)


def test_10_am_tpms_plm_bom_diff_and_should_cost():
    from kenforma.additive.build_prep import estimate_am_build
    from kenforma.additive.lattice_tpms import compute_gibson_ashby_properties, evaluate_tpms_field
    from kenforma.plm.bom_diff import BOMNode, diff_boms
    from kenforma.plm.cost_estimator import estimate_manufacturing_cost

    verts, tris = _unit_cube_mesh(20.0)
    am = estimate_am_build(verts, tris, process='fdm_pla')
    assert am.build_time_hr > 0.0

    tpms = evaluate_tpms_field('gyroid', 10.0 * mm, (20.0 * mm, 20.0 * mm, 20.0 * mm), grid_n=16, wall_threshold=0.0, mode='solid_network')
    assert tpms.relative_density == pytest.approx(0.5, abs=1e-6)
    ga_stretch = compute_gibson_ashby_properties(0.25, 200.0, 400.0, 7.85, behavior='stretch_dominated')
    ga_bend = compute_gibson_ashby_properties(0.25, 200.0, 400.0, 7.85, behavior='bending_dominated')
    assert ga_stretch.effective_modulus_gpa > ga_bend.effective_modulus_gpa

    old_bom = BOMNode('ASM', 'A', 'Asm', 1, children=(BOMNode('P1', 'A', 'Bracket', 2, 5.0, 0.1),))
    new_bom = BOMNode('ASM', 'B', 'Asm', 1, children=(BOMNode('P1', 'B', 'Bracket', 4, 5.0, 0.1),))
    diff = diff_boms(old_bom, new_bom)
    assert len(diff.entries) > 0

    c_low = estimate_manufacturing_cost('cnc_3axis', 50.0, 120.0, 'aluminum_6061', quantity=10).unit_cost_usd
    c_high = estimate_manufacturing_cost('cnc_3axis', 50.0, 120.0, 'aluminum_6061', quantity=1000).unit_cost_usd
    assert c_high < c_low


def test_zero_occ_qt_opengl_across_all_regression_imports():
    code = (
        'import sys, kenforma.solver.solver3d, kenforma.assembly.motion_kinematics, '
        'kenforma.mold.tooling, kenforma.mold.injection_sizing, kenforma.cam.toolpath, '
        'kenforma.cam.surface_finishing, kenforma.cam.drilling_and_post, kenforma.tolerance.stackup, '
        'kenforma.tolerance.iso286_fits, kenforma.physics.mass_properties, kenforma.physics.beam_mechanics, '
        'kenforma.physics.thermal_transfer, kenforma.fem.fatigue_and_bolts, kenforma.fem.composites, '
        'kenforma.fem.pressure_vessels, kenforma.fem.vibration_dynamics, kenforma.toolbox.mechanical, '
        'kenforma.toolbox.fasteners_and_keys, kenforma.toolbox.belt_chain_drives, kenforma.routing.harness, '
        'kenforma.routing.hydraulics, kenforma.routing.hvac_ducts, kenforma.additive.build_prep, '
        'kenforma.additive.lattice_tpms, kenforma.plm.bom_diff, kenforma.plm.cost_estimator; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
