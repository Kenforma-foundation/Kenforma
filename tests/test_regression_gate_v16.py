"""Cross-Discipline Regression Gate v16 (Sprints 101-108 Line 1 Parity + Line 2 Kernel).

Verifies fresh-subprocess zero-OCC/PyQt6/OpenGL import hygiene, end-to-end
plain-tier chains, and OCC B-Rep + STEP healing/invariant pipelines across all
16 Line 1 (Final 10 Partial Parity) + Line 2 (Kernel Monolith Decomposition) modules:
  1. kenforma.features.boundary_cut_surface
  2. kenforma.features.wrap_scribe
  3. kenforma.features.pattern_vary_sketch
  4. kenforma.features.surface_controls_suite
  5. kenforma.part.display_state_engine
  6. kenforma.part.freeze_ghosting
  7. kenforma.features.featureworks_meshbrep
  8. kenforma.sketch3d.sketch_workflow_parity
  9. kenforma.export._step.eval_booleans
 10. kenforma.export._step.eval_sweeps_lofts
 11. kenforma.export._step.eval_dressup
 12. kenforma.geometry.tnp_unified_graph
 13. kenforma.part.feature_dag
 14. kenforma.solver.aidl_ir
 15. kenforma.geometry.step_import_healer
 16. kenforma.geometry.brep_invariants_v2
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from kenforma.units import mm

LINE_1_2_MODULES = (
    'kenforma.features.boundary_cut_surface',
    'kenforma.features.wrap_scribe',
    'kenforma.features.pattern_vary_sketch',
    'kenforma.features.surface_controls_suite',
    'kenforma.part.display_state_engine',
    'kenforma.part.freeze_ghosting',
    'kenforma.features.featureworks_meshbrep',
    'kenforma.sketch3d.sketch_workflow_parity',
    'kenforma.export._step.eval_booleans',
    'kenforma.export._step.eval_sweeps_lofts',
    'kenforma.export._step.eval_dressup',
    'kenforma.geometry.tnp_unified_graph',
    'kenforma.part.feature_dag',
    'kenforma.solver.aidl_ir',
    'kenforma.geometry.step_import_healer',
    'kenforma.geometry.brep_invariants_v2',
)


def test_all_16_line1_line2_modules_zero_occ_qt_opengl_import_hygiene():
    imports = ', '.join(LINE_1_2_MODULES)
    code = (
        f'import sys, {imports}; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_chain_line1_parity_plain_tier():
    from kenforma.features.boundary_cut_surface import (
        BoundarySurfaceSpec,
        evaluate_coons_boundary_surface,
    )
    from kenforma.features.featureworks_meshbrep import (
        HeightmapTextureSpec,
        fit_mesh_patch_to_surface,
        generate_heightmap_texture,
    )
    from kenforma.features.pattern_vary_sketch import (
        CircularPatternVarySpec,
        LinearPatternVarySpec,
        evaluate_circular_vary_pattern,
        evaluate_linear_vary_pattern,
    )
    from kenforma.features.surface_controls_suite import flatten_developable_surface
    from kenforma.features.wrap_scribe import WrapFeatureSpec, project_wrap_contour
    from kenforma.part.display_state_engine import DisplayStateEngine, VisualOverride
    from kenforma.part.freeze_ghosting import FaceDescriptor, FreezeGhostingManager
    from kenforma.sketch3d.sketch_workflow_parity import (
        RapidSketchSession,
        TriadHandle3D,
        build_sketch_path,
        evaluate_3d_relation,
        insert_jog_line,
    )

    # 1. Boundary Coons surface + Wrap contour projection
    bs = evaluate_coons_boundary_surface(BoundarySurfaceSpec())
    assert bs.surface_area_mm2 > 0.0
    wp = project_wrap_contour(WrapFeatureSpec())
    assert wp.projected_area_mm2 > 0.0

    # 2. Bidirectional linear & circular vary-sketch patterns
    lin = evaluate_linear_vary_pattern(LinearPatternVarySpec())
    assert lin.active_count >= 1
    circ = evaluate_circular_vary_pattern(CircularPatternVarySpec())
    assert circ.active_count >= 1

    # 3. Developable surface flatten
    flat = flatten_developable_surface('cylinder', radius=25.0 * mm, height=40.0 * mm, arc_angle_deg=90.0)
    assert flat.area_flat_mm2 > 0.0 and flat.max_strain_pct < 1.0

    # 4. DisplayStateEngine + FreezeGhostingManager
    dse = DisplayStateEngine()
    dse.create_state('Inspection')
    dse.activate('Inspection')
    dse.set_body_override('Housing', VisualOverride(rgba=(0.2, 0.5, 0.8, 0.5)))
    eff = dse.resolve_appearance('Housing')
    assert eff.rgba[3] == pytest.approx(0.5)

    fgm = FreezeGhostingManager()
    f_order = ('Sketch1', 'Pad', 'Fillet1')
    f_params = {'Sketch1': {'w': 20}, 'Pad': {'d': 10}, 'Fillet1': {'r': 2}}
    f_descs = (FaceDescriptor('Pad.top', 'Pad', 'plane', (0.0, 0.0, 10.0), (0.0, 0.0, 1.0), 400.0),)
    fgm.freeze(f_order, 'Pad', f_params, f_descs)
    plan = fgm.plan_rebuild(f_order, f_params)
    assert 'Pad' in plan.frozen_skipped and 'Fillet1' in plan.active_to_rebuild

    # 5. Heightmap 3D texture + Mesh-to-BREP planar fit
    tex = generate_heightmap_texture(HeightmapTextureSpec())
    assert tex.peak_to_valley_mm > 0.0
    xs, ys = np.meshgrid(np.linspace(0.0, 20.0, 5), np.linspace(0.0, 20.0, 5))
    pts = np.column_stack([xs.ravel(), ys.ravel(), np.full(xs.size, 5.0)])
    fit = fit_mesh_patch_to_surface(pts)
    assert fit.classified_surface == 'plane' and fit.rms_error_mm < 1e-4

    # 6. Rapid sketch, Make Path, Jog Line, 3D Triad & 3D Relations
    rs = RapidSketchSession()
    rs.add_line_to((20.0, 0.0))
    rs.add_line_to((20.0, 15.0))
    summary = build_sketch_path(rs.segments)
    assert summary.n_segments == 2 and summary.total_length_mm == pytest.approx(35.0)
    jog_pts = insert_jog_line((0.0, 0.0), (20.0, 0.0), jog_offset_mm=4.0)
    assert len(jog_pts) >= 4
    triad = TriadHandle3D()
    triad.drag_in_plane(10.0, 0.0)
    assert triad.position_mm[0] == pytest.approx(10.0)
    rel = evaluate_3d_relation('along_axis', ((0.0, 0.0, 0.0), (0.0, 0.0, 10.0)), axis_dir=(0.0, 0.0, 1.0))
    assert rel.satisfied is True


def test_chain_line2_kernel_decomposition_plain_tier():
    from kenforma.export._step.eval_booleans import normalize_boolean_op
    from kenforma.geometry.brep_invariants_v2 import (
        compute_euler_characteristic,
        estimate_genus_from_euler,
    )
    from kenforma.geometry.tnp_unified_graph import FaceGeomSignature, UnifiedTNPGraph
    from kenforma.part.feature_dag import FeatureDAG
    from kenforma.solver.aidl_ir import (
        AidlConstraint,
        AidlEntity,
        AidlGraph,
        AidlParameter,
        deserialize_aidl_json,
        normalize_aidl_graph,
        serialize_aidl_json,
    )

    assert normalize_boolean_op('union') == 'fuse'
    assert normalize_boolean_op('difference') == 'cut'

    # Unified TNP graph + geometric signature fallback
    graph = UnifiedTNPGraph()
    sig = FaceGeomSignature(area_mm2=400.0, centroid_mm=(10.0, 10.0, 5.0), normal_dir=(0.0, 0.0, 1.0), surface_type='plane')
    node = graph.register_face('Pad', 'top', signature=sig)
    assert node.status == 'ACTIVE' and node.stable_id in graph.active_face_ids()

    # Feature DAG topological ordering & dirty propagation
    dag = FeatureDAG()
    dag.add_feature('Sketch1', 'sketch', parents=(), params={'w': 40})
    dag.add_feature('Pad', 'extrude', parents=('Sketch1',), params={'d': 10})
    dag.add_feature('Fillet', 'fillet', parents=('Pad',), params={'r': 2})
    assert dag.topological_rebuild_plan() == ['Sketch1', 'Pad', 'Fillet']
    assert 'Fillet' in dag.descendants_of('Pad')

    # AIDL canonical IR normalize + JSON round-trip
    aidl = AidlGraph(
        graph_id='GateV16Sketch',
        parameters=(AidlParameter('width', 40.0, 'mm', 1.0, 500.0),),
        entities=(
            AidlEntity('p0', 'point', (0.0, 0.0)),
            AidlEntity('p1', 'point', (40.0, 0.0)),
            AidlEntity('l0', 'line', (), ('p0', 'p1')),
        ),
        constraints=(AidlConstraint('c0', 'length', ('l0',), 'width', 40.0),),
    )
    norm = normalize_aidl_graph(aidl)
    reloaded = deserialize_aidl_json(serialize_aidl_json(norm.graph))
    assert reloaded.graph_id == 'GateV16Sketch'

    # Euler-Poincaré genus check (cube: V=8, E=12, F=6 -> chi=2 -> genus=0)
    chi = compute_euler_characteristic(8, 12, 6)
    assert chi == 2
    assert estimate_genus_from_euler(chi, n_shells=1) == 0


@pytest.mark.occ
def test_occ_line1_and_line2_brep_pipeline_and_step_healing(tmp_path: Path):
    from kenforma.export._step.eval_booleans import eval_boolean_op
    from kenforma.export._step.eval_dressup import eval_chamfer_edges, eval_fillet_edges
    from kenforma.export._step.eval_sweeps_lofts import eval_extrude_polygon
    from kenforma.features.boundary_cut_surface import (
        BoundarySurfaceSpec,
        build_boundary_surface_brep,
        export_boundary_step,
    )
    from kenforma.features.featureworks_meshbrep import recognize_features_from_brep
    from kenforma.features.pattern_vary_sketch import (
        LinearPatternVarySpec,
        build_vary_pattern_brep,
        evaluate_linear_vary_pattern,
    )
    from kenforma.features.surface_controls_suite import extract_mid_surface_occ
    from kenforma.features.wrap_scribe import WrapFeatureSpec, build_wrap_feature_brep
    from kenforma.geometry.brep_invariants_v2 import audit_brep_invariants_v2
    from kenforma.geometry.step_import_healer import import_and_heal_step

    # Line 1 OCC builders
    bs = build_boundary_surface_brep(BoundarySurfaceSpec())
    assert bs.is_valid is True and bs.surface_area_mm2 > 0.0

    wr = build_wrap_feature_brep(WrapFeatureSpec())
    assert wr.is_valid is True

    pat_eval = evaluate_linear_vary_pattern(LinearPatternVarySpec())
    pat_brep = build_vary_pattern_brep((120.0, 80.0, 12.0), pat_eval.instances)
    assert pat_brep.is_valid is True

    mid = extract_mid_surface_occ(40.0 * mm, 30.0 * mm, 4.0 * mm)
    assert mid.is_valid is True

    # Line 2 OCC pipeline: extrude -> boolean cut -> fillet -> chamfer -> invariants v2 -> STEP -> heal
    base = eval_extrude_polygon([(0.0, 0.0), (50.0, 0.0), (50.0, 40.0), (0.0, 40.0)], depth_mm=16.0)
    tool = eval_extrude_polygon([(15.0, 12.0), (35.0, 12.0), (35.0, 28.0), (15.0, 28.0)], depth_mm=20.0)
    cut = eval_boolean_op('cut', base.shape, tool.shape)
    assert cut.is_valid is True

    fil = eval_fillet_edges(cut.shape, radius_mm=1.5, edge_indices=(0, 1))
    assert fil.is_valid is True
    ch = eval_chamfer_edges(fil.shape, distance_mm=1.0, edge_indices=(2,))
    assert ch.is_valid is True

    fw = recognize_features_from_brep(ch.shape)
    assert fw.n_total_faces >= 6

    inv = audit_brep_invariants_v2(ch.shape)
    assert inv.is_valid_occ is True and inv.is_watertight is True

    step_path = export_boundary_step(ch.shape, tmp_path / 'gate_v16_healed.step')
    healed = import_and_heal_step(step_path)
    assert healed.valid_after is True and healed.n_solids == 1
