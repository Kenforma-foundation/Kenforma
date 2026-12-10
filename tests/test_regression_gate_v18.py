"""Cross-Discipline Regression Gate v18 (Sprints 111-118 Line 1 Deep Parity + Line 2 Kernel v2).

Verifies fresh-subprocess zero-OCC/PyQt6/OpenGL import hygiene, end-to-end
plain-tier chains, and OCC B-Rep + boolean torture + semantic diff pipelines
across all 16 Line 1 & Line 2 modules:
  1. kenforma.features.nurbs_class_a
  2. kenforma.mold.core_cavity_splitter
  3. kenforma.features.weldment_structural_3d
  4. kenforma.routing.harness_3d_router
  5. kenforma.routing.pid_autorouter
  6. kenforma.assembly.rigid_body_dynamics
  7. kenforma.drawing.section_detail_composer
  8. kenforma.export.step_ap242_assembly
  9. kenforma.export._step.eval_patterns_mirrors
 10. kenforma.export._step.eval_holes_threads
 11. kenforma.export._step.eval_surfaces_sheet
 12. kenforma.drawing.binding.tnp_binding_v2
 13. kenforma.part.param_equations_engine
 14. kenforma.solver.conflict_explainer
 15. kenforma.geometry.boolean_torture_suite
 16. kenforma.geometry.brep_semantic_diff
"""

from __future__ import annotations

import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest

LINE_1_2_V18_MODULES = (
    'kenforma.features.nurbs_class_a',
    'kenforma.mold.core_cavity_splitter',
    'kenforma.features.weldment_structural_3d',
    'kenforma.routing.harness_3d_router',
    'kenforma.routing.pid_autorouter',
    'kenforma.assembly.rigid_body_dynamics',
    'kenforma.drawing.section_detail_composer',
    'kenforma.export.step_ap242_assembly',
    'kenforma.export._step.eval_patterns_mirrors',
    'kenforma.export._step.eval_holes_threads',
    'kenforma.export._step.eval_surfaces_sheet',
    'kenforma.drawing.binding.tnp_binding_v2',
    'kenforma.part.param_equations_engine',
    'kenforma.solver.conflict_explainer',
    'kenforma.geometry.boolean_torture_suite',
    'kenforma.geometry.brep_semantic_diff',
)


def test_all_16_s111_s118_modules_zero_occ_qt_opengl_import_hygiene():
    imports = ', '.join(LINE_1_2_V18_MODULES)
    code = (
        f'import sys, {imports}; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def _sample_class_a_grid() -> np.ndarray:
    u = np.linspace(0.0, 60.0, 6)
    v = np.linspace(0.0, 40.0, 6)
    uu, vv = np.meshgrid(u, v, indexing='ij')
    zz = 3.0 * np.sin(np.pi * uu / 60.0) * np.sin(np.pi * vv / 40.0)
    return np.stack([uu, vv, zz], axis=-1)


def test_chain_line1_deep_parity_plain_tier():
    from kenforma.assembly.rigid_body_dynamics import (
        DistanceJoint2D,
        RigidBody2D,
        simulate_multibody_dynamics,
    )
    from kenforma.drawing.section_detail_composer import (
        DetailBubbleSpec,
        SectionCutSpec,
        compose_section_detail_svg,
    )
    from kenforma.export.step_ap242_assembly import (
        Ap242AssemblyNode,
        Ap242PmiCallout,
        format_step_ap242_assembly,
        read_step_ap242_assembly,
    )
    from kenforma.features.nurbs_class_a import (
        analyze_class_a_surface,
        elevate_bezier_degree,
    )
    from kenforma.features.weldment_structural_3d import (
        WeldmentFrameSpec,
        analyze_weldment_frame,
    )
    from kenforma.mold.core_cavity_splitter import (
        CoreCavitySplitSpec,
        analyze_parting_and_shutoffs,
    )
    from kenforma.routing.harness_3d_router import (
        HarnessSegment3D,
        HarnessWireSpec,
        route_3d_harness,
    )
    from kenforma.routing.pid_autorouter import (
        KeepoutBox3D,
        PidPipeRunSpec,
        autoroute_pid_netlist,
    )

    # 1. Class-A NURBS + Core/Cavity mold split + 3D Structural Weldment
    elev = elevate_bezier_degree(np.array([[0.0, 0.0, 0.0], [10.0, 15.0, 0.0], [20.0, 0.0, 0.0]]))
    assert elev.shape[0] == 4
    ca_rep = analyze_class_a_surface(_sample_class_a_grid())
    assert ca_rep.surface_area_mm2 > 2000.0

    mold = analyze_parting_and_shutoffs(CoreCavitySplitSpec())
    assert mold.parting_line_perimeter_mm > 0.0

    weld = analyze_weldment_frame(WeldmentFrameSpec())
    assert weld.n_structural_members >= 4 and weld.total_steel_length_m > 0.0

    # 2. 3D Wire Harness + P&ID Autorouter
    harness = route_3d_harness(
        'AvionicsHarness',
        (HarnessSegment3D('SEG-1', ((0.0, 0.0, 0.0), (100.0, 0.0, 0.0), (100.0, 80.0, 0.0)), clip_count=2),),
        (HarnessWireSpec('W1', 18, 'J1-1', 'J2-1', ('SEG-1',)),),
    )
    assert harness.total_bundle_length_mm > 150.0

    pid = autoroute_pid_netlist(
        (PidPipeRunSpec('L-101', (0.0, 0.0, 0.0), (200.0, 120.0, 0.0), pipe_od_mm=25.0, min_bend_radius_mm=37.5),),
        (KeepoutBox3D('OBS-1', (80.0, -20.0, -20.0), (120.0, 40.0, 40.0)),),
    )
    assert pid.n_lines == 1 and pid.total_pipe_length_mm > 200.0

    # 3. Rigid-Body Dynamics pendulum simulation
    dyn = simulate_multibody_dynamics(
        (RigidBody2D('bob', 1.0, (0.5, 0.0), (0.0, 0.0), fixed=False),),
        joints=(DistanceJoint2D('rod', 0, -1, 0.5, anchor_xy_m=(0.0, 0.0)),),
        n_steps=20,
        dt_s=0.005,
    )
    assert dyn.n_steps == 20 and dyn.max_constraint_error_m < 1e-2

    # 4. Section & Detail SVG composer + STEP AP242 Assembly round-trip
    sec = compose_section_detail_svg(
        SectionCutSpec(),
        details=(DetailBubbleSpec('B', (30.0, 20.0), 8.0, 2.0, (120.0, 30.0)),),
    )
    assert ET.fromstring(sec.svg_text).tag.endswith('svg')

    root_node = Ap242AssemblyNode(
        part_number='ASM-100',
        name='TopAssembly',
        material='AL6061',
        pmi_callouts=(Ap242PmiCallout('P1', 'flatness', 0.05, ('A',), 'Base.top'),),
        children=(Ap242AssemblyNode(part_number='PRT-101', name='Bracket', material='AL6061'),),
    )
    step_txt = format_step_ap242_assembly(root_node)
    parsed_doc = read_step_ap242_assembly(step_txt)
    assert parsed_doc.total_nodes == 2 and parsed_doc.total_pmi_callouts == 1


def test_chain_line2_kernel_v2_plain_tier():
    from kenforma.drawing.binding.tnp_binding_v2 import (
        ProjectedEntity2D,
        TNPDrawingBinderV2,
        make_deterministic_entity_id,
    )
    from kenforma.export._step.eval_patterns_mirrors import (
        plan_circular_pattern_angles,
        plan_fill_pattern_points,
        plan_linear_pattern_offsets,
    )
    from kenforma.export._step.eval_surfaces_sheet import compute_bend_allowance_mm
    from kenforma.geometry.brep_semantic_diff import diff_face_signature_sets
    from kenforma.geometry.tnp_unified_graph import FaceGeomSignature, UnifiedTNPGraph
    from kenforma.part.param_equations_engine import (
        ParamEquation,
        evaluate_design_table,
        solve_param_equations,
    )
    from kenforma.solver.conflict_explainer import diagnose_constraint_conflicts

    lin_pts, _lin_skip = plan_linear_pattern_offsets(3, 15.0)
    circ_angs, _circ_skip = plan_circular_pattern_angles(6)
    assert len(lin_pts) == 3 and len(circ_angs) == 6
    assert len(plan_fill_pattern_points(60.0, 40.0, 20.0, 20.0)) >= 2
    assert compute_bend_allowance_mm(2.0, 2.0, 90.0, 0.42) > 0.0

    # Drawing binder v2
    eid = make_deterministic_entity_id('front', 'Pad.top', 'line', 0)
    binder = TNPDrawingBinderV2('DWG-1')
    e_old = ProjectedEntity2D(eid, 'front', 'Pad.top', 'line', (0.0, 10.0), (40.0, 10.0))
    binder.register_projected_entities((e_old,))
    binder.bind_dimension('DIM-1', 'front', (eid,), 40.0)
    rebind = binder.rebind_after_rebuild(UnifiedTNPGraph(), (e_old,))
    assert rebind.bound_direct == 1 and rebind.dangling == 0

    # Parametric equations + design table
    eqs = (
        ParamEquation('width', '40.0', 'mm'),
        ParamEquation('height', 'width * 0.5 + 5.0', 'mm'),
    )
    eq_res = solve_param_equations(eqs)
    assert eq_res.values['height'] == pytest.approx(25.0) and eq_res.evaluation_order == ('width', 'height')
    dt_map = {r.config_name: r for r in evaluate_design_table(eqs, {'Small': {'width': 20.0}, 'Large': {'width': 80.0}})}
    assert dt_map['Small'].values['height'] == pytest.approx(15.0)
    assert dt_map['Large'].values['height'] == pytest.approx(45.0)

    # Conflict explainer SVD
    jac = np.array([[1.0, 0.0], [1.0, 0.0]], dtype=np.float64)
    res_vec = np.array([0.0, 1.0], dtype=np.float64)
    conf = diagnose_constraint_conflicts(jac, res_vec, ('C1', 'C2'))
    assert conf.n_redundant_constraints >= 1

    # B-Rep semantic diff
    sig_a = {'F1': FaceGeomSignature(400.0, (10.0, 10.0, 0.0), (0.0, 0.0, 1.0), 'plane')}
    sig_b = {
        'F1': FaceGeomSignature(400.0, (10.0, 10.0, 0.0), (0.0, 0.0, 1.0), 'plane'),
        'F2': FaceGeomSignature(100.0, (20.0, 10.0, 5.0), (1.0, 0.0, 0.0), 'plane'),
    }
    diff = diff_face_signature_sets(sig_a, sig_b)
    assert diff.unchanged_count == 1 and diff.added_count == 1


@pytest.mark.occ
def test_occ_line1_and_line2_brep_and_boolean_torture_suite(tmp_path: Path):
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    from kenforma.export._step.eval_holes_threads import HoleWizardSpec, eval_hole_wizard_cut_occ
    from kenforma.export._step.eval_patterns_mirrors import (
        eval_linear_pattern_occ,
        eval_mirror_body_occ,
    )
    from kenforma.export._step.eval_surfaces_sheet import eval_sheet_flange_bend_occ
    from kenforma.features.nurbs_class_a import build_class_a_occ_surface
    from kenforma.features.weldment_structural_3d import (
        WeldmentFrameSpec,
        build_weldment_frame_brep,
        export_weldment_step,
    )
    from kenforma.geometry.boolean_torture_suite import run_boolean_torture_suite
    from kenforma.geometry.brep_semantic_diff import diff_occ_shapes
    from kenforma.mold.core_cavity_splitter import (
        CoreCavitySplitSpec,
        build_core_cavity_split_brep,
        export_core_cavity_step,
    )

    ca = build_class_a_occ_surface(_sample_class_a_grid())
    assert ca.is_valid is True and ca.surface_area_mm2 > 0.0

    mold = build_core_cavity_split_brep(CoreCavitySplitSpec())
    assert mold.is_valid is True and mold.n_solids >= 2
    m_step = export_core_cavity_step(mold, tmp_path / 'mold_split.step')
    assert 'ISO-10303-21' in m_step.read_text(encoding='utf-8', errors='ignore')

    wf = build_weldment_frame_brep(WeldmentFrameSpec(include_gussets=False, include_end_caps=False))
    assert wf.is_valid is True and wf.n_solids >= 4
    w_step = export_weldment_step(wf, tmp_path / 'weldment.step')
    assert 'ISO-10303-21' in w_step.read_text(encoding='utf-8', errors='ignore')

    seed = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 10.0, 10.0, 10.0).Shape()
    lin = eval_linear_pattern_occ(seed, count_x=3, pitch_x_mm=15.0)
    assert lin.is_valid is True and lin.instance_count == 3
    mir = eval_mirror_body_occ(seed)
    assert mir.is_valid is True

    plate = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 40.0, 40.0, 12.0).Shape()
    drilled = eval_hole_wizard_cut_occ(plate, HoleWizardSpec(kind='counterbore', diameter_mm=6.0, depth_mm=12.0))
    assert drilled.is_valid is True and drilled.removed_volume_mm3 > 0.0

    flange = eval_sheet_flange_bend_occ(40.0, 30.0, 20.0, 2.0, 2.0)
    assert flange.is_valid is True and flange.volume_mm3 > 0.0

    torture = run_boolean_torture_suite()
    assert torture.all_passed is True and torture.passed_cases >= 5

    sem_diff = diff_occ_shapes(plate, drilled.shape)
    assert sem_diff.added_count >= 1
