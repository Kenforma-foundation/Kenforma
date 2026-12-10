"""Cross-Discipline Regression Gate v20 (Sprints 121-128, Line 1 + Line 2).

Chains all 16 Line 1 (design, manufacturing, export) and Line 2 (kernel,
topology, serialization, assembly, solver, IGES healing) modules end-to-end.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.assembly.gear_train_synthesizer import (
    GearStageKind,
    synthesize_gear_train,
)
from kenforma.assembly.mate_graph_analyzer import (
    AssemblyBodyNode,
    AssemblyMateEdge,
    analyze_mate_graph,
)
from kenforma.color import ColorRegistry
from kenforma.drawing.datum_scheme_validator import (
    DatumFeatureKind,
    DatumFeatureSpec,
    DatumReferenceFrame,
    MaterialCondition,
    validate_datum_scheme,
)
from kenforma.export._step.eval_context import (
    CancellationToken,
    EvaluationContext,
)
from kenforma.export._step.eval_sketch_wires import (
    SketchLoop2D,
    SketchPlaneFrame,
    build_occ_faces_from_loops,
    classify_nested_loops,
)
from kenforma.export.gltf_pbr_assembly import (
    AssemblyNodeSpec,
    MeshPrimitiveSpec,
    PBRMaterialSpec,
    export_gltf_pbr_assembly,
    parse_glb_container,
)
from kenforma.export.threemf_am_export import (
    ThreeMFBuildItem,
    ThreeMFMaterial,
    ThreeMFMeshObject,
    export_3mf_archive,
    parse_3mf_archive,
)
from kenforma.features.implicit_tpms_hybrid import (
    TPMSFieldSpec,
    TPMSType,
    generate_tpms_hybrid,
)
from kenforma.features.subd_to_nurbs import (
    make_box_subd,
    subd_to_nurbs,
)
from kenforma.geometry.fillet_recovery import (
    partition_tangent_chains,
    recover_occ_fillet,
    run_progressive_recovery,
)
from kenforma.geometry.iges_import_healer import (
    IgesHealOptions,
    classify_semantic_face_name,
    import_and_heal_iges,
    inspect_iges_text,
    write_occ_shape_to_iges,
)
from kenforma.geometry.tnp_edge_vertex_tracker import (
    EdgeAdjacencyKey,
    HistoryDelta,
    TnpEdgeVertexTracker,
    TrackedEdge,
    extract_occ_edge_vertex_snapshot,
)
from kenforma.part import Material, Part
from kenforma.part.part_ir_serializer import (
    diff_part_ir,
    dumps_part_ir,
    loads_part_ir,
    serialize_part_to_ir,
)
from kenforma.routing.harness_emc_shielding import (
    BackshellSpec,
    HarnessWireRoute,
    ShieldType,
    SignalClass,
    analyze_harness_emc,
)
from kenforma.sheet_metal.forming_die_tools import (
    FormingToolKind,
    FormingToolSpec,
    SheetMaterialSpec,
    evaluate_forming_die_plan,
)
from kenforma.solver.solver_convergence_trace import (
    SolverConvergenceTrace,
    detect_stall_condition,
    recommend_stall_recovery,
)
from kenforma.units import UnitSystem, mm


def test_gate_v20_line1_design_mfg_export_chain() -> None:
    """Chain all 8 Line 1 modules (SubD, TPMS, Forming, Gears, EMC, DRF, glTF, 3MF)."""
    # 1. SubD -> limit surface
    subd_mesh = make_box_subd(40.0, 30.0, 20.0)
    subd_res = subd_to_nurbs(subd_mesh, levels=1, build_occ=False)
    assert subd_res.quad_count == 24
    assert len(subd_res.limit_points) == subd_res.vertex_count

    # 2. Implicit TPMS hybrid lattice
    tpms_res = generate_tpms_hybrid(
        TPMSFieldSpec(tpms_type=TPMSType.GYROID, cell_size_mm=10.0),
        bounds_min=(0.0, 0.0, 0.0),
        bounds_max=(10.0, 10.0, 10.0),
        resolution=8,
    )
    assert tpms_res.triangle_count > 0
    assert tpms_res.surface_area_mm2 > 0.0

    # 3. Sheet-metal forming die plan
    sheet_mat = SheetMaterialSpec(
        name="Al-5052-H32",
        thickness_mm=1.5,
        yield_strength_mpa=193.0,
        ultimate_shear_mpa=138.0,
        youngs_modulus_gpa=70.3,
        elongation_pct=12.0,
    )
    die_plan = evaluate_forming_die_plan(
        tools=[
            FormingToolSpec(
                tool_id="LVR-1",
                kind=FormingToolKind.LOUVER,
                center_xy_mm=(40.0, 30.0),
                length_mm=24.0,
                width_mm=6.0,
                height_mm=3.5,
            )
        ],
        material=sheet_mat,
        blank_size_mm=(120.0, 80.0),
    )
    assert die_plan.total_tonnage_kn > 0.0
    assert "LVR-1" in die_plan.to_csv()

    # 4. Multi-stage gear-train synthesizer
    gear_res = synthesize_gear_train(
        target_ratio=12.0,
        input_torque_nm=25.0,
        input_rpm=1800.0,
        kind=GearStageKind.HELICAL,
    )
    assert len(gear_res.stages) >= 1
    assert gear_res.achieved_ratio > 8.0
    assert gear_res.overall_efficiency > 0.85

    # 5. Harness EMC shielding & crosstalk analysis
    emc_report = analyze_harness_emc(
        routes=[
            HarnessWireRoute(
                wire_id="HV-1",
                signal_class=SignalClass.POWER_HV,
                points_mm=((0.0, 0.0, 0.0), (120.0, 0.0, 0.0)),
                outer_diam_mm=6.0,
                shield_type=ShieldType.BRAID_85,
                voltage_v=400.0,
                current_a=30.0,
            ),
            HarnessWireRoute(
                wire_id="SNS-1",
                signal_class=SignalClass.ANALOG_SENSITIVE,
                points_mm=((0.0, 35.0, 0.0), (120.0, 35.0, 0.0)),
                outer_diam_mm=3.0,
                shield_type=ShieldType.FOIL,
                voltage_v=5.0,
                current_a=0.05,
            ),
        ],
        backshells=[
            BackshellSpec(
                connector_id="J1",
                wire_id="HV-1",
                position_mm=(0.0, 0.0, 0.0),
                exit_axis=(1.0, 0.0, 0.0),
                backshell_od_mm=18.0,
            )
        ],
    )
    assert emc_report.wire_count == 2
    assert len(emc_report.crosstalk_pairs) == 1

    # 6. ASME Y14.5 datum reference frame validator (3-2-1)
    drf_res = validate_datum_scheme(
        DatumReferenceFrame(
            primary=DatumFeatureSpec("A", DatumFeatureKind.PLANE, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
            secondary=DatumFeatureSpec("B", DatumFeatureKind.PLANE, (0.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
            tertiary=DatumFeatureSpec(
                "C",
                DatumFeatureKind.PLANE,
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                MaterialCondition.RFS,
            ),
        )
    )
    assert drf_res.is_fully_constrained is True
    assert drf_res.total_dof_locked == 6

    # 7. glTF 2.0 / GLB PBR assembly export + parse
    tri_verts = ((0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (0.0, 10.0, 0.0))
    tri_idx = (0, 1, 2)
    glb_res = export_gltf_pbr_assembly(
        nodes=[AssemblyNodeSpec("housing", "m0", explode_vector=(0.0, 0.0, 25.0))],
        meshes=[MeshPrimitiveSpec("m0", tri_verts, tri_idx, "ti64")],
        materials=[PBRMaterialSpec("ti64", (0.7, 0.72, 0.75, 1.0), 0.9, 0.3)],
    )
    parsed_glb, _bin_chunk = parse_glb_container(glb_res.glb_bytes)
    assert glb_res.node_count == 1
    assert parsed_glb["asset"]["version"] == "2.0"

    # 8. 3MF AM archive export + parse
    tmf_res = export_3mf_archive(
        mesh_objects=[ThreeMFMeshObject(1, "housing", tri_verts, ((0, 1, 2),), material_index=0)],
        build_items=[ThreeMFBuildItem(1, "KF-V20-001")],
        materials=[ThreeMFMaterial("Ti-6Al-4V", "#B0B8C0")],
    )
    parsed_tmf = parse_3mf_archive(tmf_res.archive_bytes)
    assert parsed_tmf.total_triangles == 1
    assert parsed_tmf.build_item_count == 1


def test_gate_v20_line2_kernel_ir_assembly_solver_chain() -> None:
    """Chain all 8 Line 2 modules (EvalCtx, Wires, TNP, IR, Mates, Trace, Fillet, IGES)."""
    # 9. EvaluationContext + CancellationToken
    token = CancellationToken()
    ctx = EvaluationContext(cancellation=token)
    ctx.register_body("body_0", shape=None, feature_name="BasePad", volume_mm3=24000.0)
    assert abs(ctx.to_mm(0.025) - 25.0) < 1e-9
    ctx.check_cancelled()

    # 10. Nested sketch loop classification (outer + hole)
    outer = SketchLoop2D("outer", ((0.0, 0.0), (40.0, 0.0), (40.0, 40.0), (0.0, 40.0)))
    hole = SketchLoop2D("hole", ((10.0, 10.0), (20.0, 10.0), (20.0, 20.0), (10.0, 20.0)))
    hierarchies, _warnings = classify_nested_loops([outer, hole])
    assert len(hierarchies) == 1
    assert len(hierarchies[0].holes) == 1
    assert abs(hierarchies[0].net_area_mm2 - 1500.0) < 1e-6

    # 11. TNP edge/vertex tracker
    tracker = TnpEdgeVertexTracker()
    edge_key = EdgeAdjacencyKey("Pad.top", "Pad.side_0")
    edge = TrackedEdge("e0", edge_key, (20.0, 0.0, 10.0), 40.0)
    tracker.register_edges([edge])
    tracker.apply_history_delta(HistoryDelta("Fillet1", modified_faces={"Pad.top": ("Pad.top",)}))
    resolved = tracker.resolve_edge("e0", [edge])
    assert resolved.matched_ids == ("e0",)

    # 12. Part IR serializer round-trip + diff
    part = Part(
        name="gate_v20_part",
        units=UnitSystem("mm", "degree"),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def base_sk(sk):
        sk.polyline(
            [(0.0 * mm, 0.0 * mm), (30.0 * mm, 0.0 * mm), (30.0 * mm, 20.0 * mm), (0.0 * mm, 20.0 * mm)],
            name="rect",
        )
        return sk

    part.extrude(base_sk, depth=10.0 * mm, name="Pad")
    ir_doc = serialize_part_to_ir(part)
    ir_roundtrip = loads_part_ir(dumps_part_ir(ir_doc), verify_hash=True)
    assert ir_roundtrip.part_name == "gate_v20_part"
    ir_diff = diff_part_ir(ir_doc, ir_roundtrip)
    assert ir_diff["identical"] is True

    # 13. Assembly mate-graph analyzer
    mate_rep = analyze_mate_graph(
        bodies=[AssemblyBodyNode("base", grounded=True), AssemblyBodyNode("arm", grounded=False)],
        mates=[AssemblyMateEdge("m1", "base", "arm", "revolute", dof_removed=5)],
    )
    assert mate_rep.grubler_mobility == 1
    assert mate_rep.is_overconstrained is False

    # 14. Solver convergence trace + stall recovery
    trace = SolverConvergenceTrace("gate_v20_sketch")
    for _ in range(5):
        trace.record(
            residual_norm=1e-2,
            step_norm=1e-6,
            lambda_damping=1e4,
            rho_gain=-0.1,
            pcg_iters=4,
            accepted=False,
            elapsed_ms=0.5,
        )
    stall = detect_stall_condition(trace.records)
    recovery = recommend_stall_recovery(trace.records)
    assert stall.stalled is True
    assert recovery.strategy != ""

    # 15. Progressive fillet recovery (pure-Python chain & backoff)
    chains = partition_tangent_chains([0, 1, 2], {0: [1], 1: [0], 2: []})
    assert len(chains) == 2

    def _try_apply(edges: list[int], radius: float) -> tuple[bool, object]:
        ok = radius <= 2.5 and 2 not in edges
        return ok, ("solid" if ok else None)

    rec_rep = run_progressive_recovery(
        [0, 1, 2],
        _try_apply,
        target_radius_mm=4.0,
        min_radius_mm=0.5,
    )
    assert rec_rep.achieved_radius_mm <= 2.5 + 1e-6
    assert 2 in rec_rep.blamed_edge_indices

    # 16. IGES text inspector + semantic face classifier
    iges_sample = "S0000001\n"
    summary = inspect_iges_text(iges_sample)
    assert summary.start_lines >= 0
    face_name = classify_semantic_face_name("IGES", "plane", (0.0, 0.0, 1.0), 0, used_names=set())
    assert face_name.startswith("IGES")


@pytest.mark.occ
def test_gate_v20_occ_brep_end_to_end_chain(tmp_path: Path) -> None:
    """Exercise live OCC B-Rep paths across Line 1 + Line 2 modules."""
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox

    # SubD -> OCC NURBS patches
    subd_occ = subd_to_nurbs(make_box_subd(20.0, 20.0, 20.0), levels=1, build_occ=True)
    assert subd_occ.occ_valid is True
    assert subd_occ.occ_patch_count == 24

    # Sketch wires -> OCC face with hole
    outer = SketchLoop2D("o", ((0.0, 0.0), (30.0, 0.0), (30.0, 30.0), (0.0, 30.0)))
    inner = SketchLoop2D("h", ((10.0, 10.0), (20.0, 10.0), (20.0, 20.0), (10.0, 20.0)))
    wire_res = build_occ_faces_from_loops([outer, inner], SketchPlaneFrame.xy())
    assert wire_res.valid is True
    assert wire_res.n_holes == 1

    # OCC box -> TNP snapshot -> progressive fillet recovery -> IGES write/heal round-trip
    box = BRepPrimAPI_MakeBox(30.0, 25.0, 15.0).Shape()
    edges, verts = extract_occ_edge_vertex_snapshot(box, {i: f"Box.f{i}" for i in range(6)})
    assert len(edges) == 12
    assert len(verts) == 8

    fillet_rep = recover_occ_fillet(box, [0, 1], target_radius_mm=2.0)
    assert fillet_rep.achieved_radius_mm > 0.0

    iges_file = tmp_path / "gate_v20_healed.igs"
    write_occ_shape_to_iges(box, iges_file)
    heal_res = import_and_heal_iges(iges_file, IgesHealOptions(solidify=True))
    assert heal_res.success is True
    assert heal_res.is_valid_brep is True
    assert heal_res.volume_mm3 > 10000.0
