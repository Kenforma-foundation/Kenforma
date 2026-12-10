"""Cross-Discipline Regression Gate v22 (Sprints 131-138, Line 1 + Line 2).

Chains all 16 Line 1 (NURBS blend, direct edit, lofted transition, exploded
plan, catenary hose, hole/bend SVG, USD, DXF CAM) and Line 2 (body ops, datum
refs, TNP lineage, constraint decomposition, config variants, watertight
stitcher, dim associativity, canonical B-Rep hash) modules end-to-end.
"""
from __future__ import annotations

import pytest

from kenforma.assembly.config_variant_resolver import (
    AssemblyNodeDef,
    ComponentRef,
    ConfigVariantSpec,
    resolve_assembly_variant,
)
from kenforma.assembly.exploded_step_planner import (
    ExplodablePartSpec,
    plan_exploded_disassembly,
)
from kenforma.drawing.binding.dim_associativity_engine import (
    AssociativeDimension,
    DrawingEntitySnapshot,
    reattach_dimensions,
)
from kenforma.drawing.hole_bend_table_svg import (
    BendFeatureInput,
    HoleFeatureInput,
    build_hole_and_bend_tables,
)
from kenforma.export._step.eval_body_ops import (
    BodyFilterSpec,
    RigidPoseSpec,
    apply_body_filter,
    apply_occ_rigid_pose,
    apply_occ_uniform_scale,
    split_occ_body_by_plane,
    validate_rigid_matrix_4x4,
)
from kenforma.export._step.eval_datum_refs import (
    DatumPlaneSpec,
    axis_from_two_points,
    build_coordinate_system,
    build_occ_datum_plane_face,
    intersect_plane_with_axis,
    offset_datum_plane,
)
from kenforma.export.dxf_cam_layers import (
    CamBendLine,
    CamCircleCutout,
    CamEtchNote,
    CamPolylineLoop,
    audit_dxf_cam_layers,
    export_dxf_cam_flat_pattern,
)
from kenforma.export.usd_scene_export import (
    UsdMeshPrototype,
    UsdPreviewMaterial,
    UsdXformNode,
    export_usda_scene,
    parse_usda_scene,
)
from kenforma.features.direct_sync_edit import (
    CoaxialHoleFeature,
    DirectEditKind,
    DirectEditOp,
    DirectSolidState,
    apply_direct_sync_edits,
)
from kenforma.features.nurbs_blend_fillet import (
    BlendContinuity,
    TrimmedPatchPairSpec,
    VariableRadiusLaw,
    build_nurbs_blend_fillet,
)
from kenforma.geometry.canonical_brep_hash import (
    EdgeInvariant,
    FaceInvariant,
    compute_canonical_brep_fingerprint,
    compute_occ_canonical_brep_hash,
)
from kenforma.geometry.tnp_split_merge_lineage import TnpLineageDag
from kenforma.geometry.watertight_stitcher import (
    FaceLoop3D,
    analyze_shell_watertightness,
    stitch_occ_faces_to_solid,
)
from kenforma.routing.flexible_hose_catenary import (
    FlexibleHoseSpec,
    solve_flexible_hose,
)
from kenforma.sheet_metal.lofted_transition_dev import (
    LoftedTransitionSpec,
    develop_lofted_transition,
)
from kenforma.sketch.constraint_graph_decomp import (
    SketchConstraintEdge,
    SketchEntityNode,
    decompose_constraint_graph,
)


def test_gate_v22_line1_design_mfg_export_chain() -> None:
    """Chain all 8 Line 1 modules in plain tier (zero OCC)."""
    # 1. NURBS G2 variable-radius blend fillet
    blend = build_nurbs_blend_fillet(
        TrimmedPatchPairSpec(
            spine_length_mm=60.0,
            dihedral_angle_deg=90.0,
            continuity=BlendContinuity.G2_CURVATURE,
            radius_law=VariableRadiusLaw(r_start_mm=3.0, r_end_mm=6.0),
        ),
        build_occ=False,
    )
    assert blend.surface_area_mm2 > 0.0
    assert blend.rail_left_length_mm > 50.0

    # 2. Direct synchronous edit (face push-pull + coaxial hole resize)
    state0 = DirectSolidState(
        solid_id="housing",
        lx_mm=80.0,
        ly_mm=60.0,
        lz_mm=20.0,
        holes=(CoaxialHoleFeature("h1", (40.0, 30.0), 10.0),),
        bosses=(),
    )
    edit_res = apply_direct_sync_edits(
        state0,
        [
            DirectEditOp(DirectEditKind.FACE_PUSH_PULL, "+Z", delta_mm=4.0),
            DirectEditOp(DirectEditKind.COAXIAL_HOLE_RESIZE, "h1", new_diameter_mm=12.0),
        ],
        build_occ=False,
    )
    assert edit_res.final_state.lz_mm == 24.0
    assert edit_res.volume_after_mm3 != edit_res.volume_before_mm3

    # 3. Sheet-metal lofted rectangle-to-round transition development
    trans = develop_lofted_transition(
        LoftedTransitionSpec(
            base_width_mm=120.0,
            base_depth_mm=100.0,
            top_diameter_mm=60.0,
            height_mm=80.0,
        )
    )
    assert trans.flat_area_mm2 > 0.0
    assert trans.total_bend_count > 0

    # 4. Exploded disassembly sequence planner
    plan = plan_exploded_disassembly(
        [
            ExplodablePartSpec("base", "Base", (0.0, 0.0, 0.0), (50.0, 50.0, 10.0), is_base=True),
            ExplodablePartSpec("cover", "Cover", (0.0, 0.0, 10.0), (50.0, 50.0, 20.0)),
            ExplodablePartSpec("bolt", "M6", (20.0, 20.0, 20.0), (26.0, 26.0, 30.0), is_fastener=True),
        ]
    )
    assert plan.collision_free is True
    assert len(plan.disassembly_steps) >= 2

    # 5. Flexible hose catenary solver
    hose = solve_flexible_hose(
        FlexibleHoseSpec(
            hose_id="HOSE-1",
            start_mm=(0.0, 0.0, 0.0),
            end_mm=(200.0, 0.0, 0.0),
            start_tangent=(1.0, 0.0, 0.0),
            end_tangent=(1.0, 0.0, 0.0),
            hose_length_mm=240.0,
            outer_diam_mm=12.0,
        )
    )
    assert hose.length_error_pct < 2.0
    assert hose.max_sag_mm > 0.0

    # 6. Hole & bend table SVG generator
    tables = build_hole_and_bend_tables(
        holes=[HoleFeatureInput(20.0, 15.0, 6.5, "THRU")],
        bends=[BendFeatureInput("UP", 90.0, 2.0, 80.0, 50.0, 40.0)],
    )
    assert len(tables.hole_rows) == 1
    assert "<svg" in tables.svg_text

    # 7. OpenUSD (.usda) scene export + parse
    tri_pts = ((0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (0.0, 10.0, 0.0))
    usd_res = export_usda_scene(
        root_nodes=[UsdXformNode("Housing", prototype_id="p0")],
        prototypes=[UsdMeshPrototype("p0", tri_pts, (3,), (0, 1, 2), "ti64")],
        materials=[UsdPreviewMaterial("ti64", (0.7, 0.72, 0.75), 0.9, 0.3)],
    )
    usd_parsed = parse_usda_scene(usd_res.usda_text)
    assert usd_res.instance_count == 1
    assert "ti64" in usd_parsed.material_names

    # 8. Production DXF R2013 CAM flat-pattern export + audit
    dxf_res = export_dxf_cam_flat_pattern(
        outer_profile=CamPolylineLoop(((0.0, 0.0), (100.0, 0.0), (100.0, 60.0), (0.0, 60.0)), closed=True),
        inner_loops=[],
        inner_circles=[CamCircleCutout((50.0, 30.0), 12.0)],
        bend_lines=[CamBendLine((0.0, 20.0), (100.0, 20.0), "UP")],
        etch_notes=[CamEtchNote("KF-V22", (10.0, 10.0), 4.0)],
    )
    dxf_audit = audit_dxf_cam_layers(dxf_res.dxf_text)
    assert dxf_audit.has_required_layers is True
    assert dxf_res.total_cut_length_mm > 300.0


def test_gate_v22_line2_kernel_tnp_assembly_drawing_chain() -> None:
    """Chain all 8 Line 2 modules in plain tier (zero OCC)."""
    # 9. Body rigid pose & filter
    pose = RigidPoseSpec(tx_mm=10.0, ty_mm=5.0, tz_mm=0.0, rz_deg=90.0)
    validate_rigid_matrix_4x4(pose.to_matrix_4x4())
    kept, _removed = apply_body_filter({"b1": "s1", "b2": "s2"}, BodyFilterSpec("keep", ("b1",)))
    assert list(kept.keys()) == ["b1"]

    # 10. Datum planes, axes & CSYS
    csys = build_coordinate_system("CS1", (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0))
    assert csys.z_axis[2] > 0.99
    pl0 = DatumPlaneSpec("P0", (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
    pl1 = offset_datum_plane(pl0, "P1", 15.0)
    ax = axis_from_two_points("A1", (2.0, 3.0, 0.0), (2.0, 3.0, 10.0))
    hit = intersect_plane_with_axis(pl1, ax)
    assert hit is not None and abs(hit[2] - 15.0) < 1e-6

    # 11. TNP split/merge lineage DAG
    dag = TnpLineageDag()
    dag.record_create("Pad", ["f0"])
    dag.record_split("Cut", "f0", ["f0_a", "f0_b"])
    assert dag.get_node("f0_a").status == "ACTIVE"

    # 12. 2D sketch constraint graph decomposition
    decomp = decompose_constraint_graph(
        entities=[
            SketchEntityNode("p0", "point", dof=2, grounded=True),
            SketchEntityNode("p1", "point", dof=2),
            SketchEntityNode("p2", "point", dof=2),
        ],
        constraints=[
            SketchConstraintEdge("c1", "p0", "p1", dof_removed=1, kind="distance"),
            SketchConstraintEdge("c2", "p1", "p2", dof_removed=1, kind="distance"),
            SketchConstraintEdge("c3", "p2", "p0", dof_removed=1, kind="distance"),
        ],
    )
    assert decomp.n_entities == 3
    assert decomp.n_constraints == 3

    # 13. Assembly config variant resolver
    asm_def = AssemblyNodeDef(
        assembly_id="top",
        components=(ComponentRef("c1", "part_a", "default"),),
        configs={
            "default": ConfigVariantSpec("default", param_overrides={"L": 100.0}),
            "long": ConfigVariantSpec("long", parent_config="default", param_overrides={"L": 150.0}),
        },
    )
    variant = resolve_assembly_variant({"top": asm_def}, "top", "long")
    assert variant.root_params["L"] == 150.0
    assert len(variant.active_instances) == 1

    # 14. Watertight shell analyzer (closed tetrahedron)
    p0, p1, p2, p3 = (0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (0.0, 10.0, 0.0), (0.0, 0.0, 10.0)
    wt_rep = analyze_shell_watertightness(
        [
            FaceLoop3D("f0", (p0, p2, p1)),
            FaceLoop3D("f1", (p0, p1, p3)),
            FaceLoop3D("f2", (p1, p2, p3)),
            FaceLoop3D("f3", (p2, p0, p3)),
        ]
    )
    assert wt_rep.is_watertight is True
    assert wt_rep.n_naked_edges == 0

    # 15. Drawing dimension associativity reattachment
    rev_a = [DrawingEntitySnapshot("e1", "line", (0.0, 0.0, 0.0)), DrawingEntitySnapshot("e2", "line", (50.0, 0.0, 0.0))]
    rev_b = [DrawingEntitySnapshot("e1_new", "line", (0.0, 0.0, 0.0)), DrawingEntitySnapshot("e2_new", "line", (55.0, 0.0, 0.0))]
    assoc = reattach_dimensions(
        [AssociativeDimension("D1", "linear", ("e1", "e2"), 50.0)],
        rev_a,
        rev_b,
        lineage_map={"e1": ("e1_new",), "e2": ("e2_new",)},
    )
    assert assoc.all_survived is True
    assert assoc.survival_rate_pct == 100.0

    # 16. Permutation-invariant canonical B-Rep fingerprint
    f_a = FaceInvariant("plane", 100.0, (5.0, 5.0, 0.0), (0.0, 0.0, 1.0), 4)
    f_b = FaceInvariant("plane", 100.0, (5.0, 5.0, 10.0), (0.0, 0.0, 1.0), 4)
    e_a = EdgeInvariant("line", 10.0, (5.0, 0.0, 0.0))
    fp1 = compute_canonical_brep_fingerprint([f_a, f_b], [e_a], n_vertices=8, volume_mm3=1000.0, surface_area_mm2=600.0)
    fp2 = compute_canonical_brep_fingerprint([f_b, f_a], [e_a], n_vertices=8, volume_mm3=1000.0, surface_area_mm2=600.0)
    assert fp1.face_bag_sha256 == fp2.face_bag_sha256


@pytest.mark.occ
def test_gate_v22_occ_brep_end_to_end_chain() -> None:
    """Exercise live OCC B-Rep paths across Line 1 + Line 2 modules."""
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    # OCC NURBS blend fillet
    blend_occ = build_nurbs_blend_fillet(
        TrimmedPatchPairSpec(spine_length_mm=40.0, dihedral_angle_deg=90.0),
        build_occ=True,
    )
    assert blend_occ.surface_area_mm2 > 0.0

    # OCC body pose, scale, split, datum face, watertight stitch, canonical hash
    box = BRepPrimAPI_MakeBox(20.0, 20.0, 20.0).Shape()
    moved = apply_occ_rigid_pose(box, RigidPoseSpec(tx_mm=10.0))
    scaled = apply_occ_uniform_scale(moved.shape, 1.5)
    split_res = split_occ_body_by_plane(scaled.shape, origin_mm=(25.0, 15.0, 15.0), normal=(1.0, 0.0, 0.0))
    assert moved.valid and scaled.valid and split_res.valid

    datum_res = build_occ_datum_plane_face(DatumPlaneSpec("D_XY", (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)))
    assert datum_res.valid is True

    faces = []
    exp = TopExp_Explorer(box, TopAbs_FACE)
    while exp.More():
        faces.append(topods.Face(exp.Current()))
        exp.Next()
    stitched = stitch_occ_faces_to_solid(faces)
    assert stitched.success is True
    assert stitched.is_closed_solid is True

    fp_box = compute_occ_canonical_brep_hash(box)
    fp_box2 = compute_occ_canonical_brep_hash(BRepPrimAPI_MakeBox(20.0, 20.0, 20.0).Shape())
    assert fp_box.face_bag_sha256 == fp_box2.face_bag_sha256
