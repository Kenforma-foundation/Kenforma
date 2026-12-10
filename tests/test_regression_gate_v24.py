"""Cross-Discipline Regression Gate v24 (Sprints 141-148, Line 1 + Line 2).

Chains all 16 Line 1 (G2 NURBS patch network, progressive strip planner,
4-bar linkage, pipe spool isometric, BOM balloons, mesh repair, PLMXML, family
table) and Line 2 (pipeline driver, persistent TNP store, tangent chain solver,
sliver cleaner, kinematic tolerance chain, view clip engine, unit auditor,
B-Rep property fuzzer) modules end-to-end.
"""
from __future__ import annotations

import pytest

from kenforma.assembly.fourbar_linkage_synth import (
    FourBarSpec,
    analyze_fourbar_kinematics,
    analyze_slider_crank,
    classify_grashof,
)
from kenforma.assembly.kinematic_tolerance_chain import (
    MateChainLink,
    SmallDisplacementTorsor,
    propagate_kinematic_tolerance_chain,
)
from kenforma.drawing.binding.view_clip_engine import (
    ProjectedSegment2D,
    apply_broken_view_fold_x,
    clip_view_to_detail_circle,
    clip_view_to_rect,
)
from kenforma.drawing.bom_balloon_sync import (
    BomPartAnchor,
    place_bom_balloons,
)
from kenforma.export._step.eval_pipeline_driver import (
    FeatureEvalPipelineDriver,
    PipelineFeatureSpec,
)
from kenforma.export.lightweight_plmxml import (
    PlmXmlInstanceSpec,
    PlmXmlPartSpec,
    export_lightweight_plmxml,
    parse_lightweight_plmxml,
)
from kenforma.export.mesh_repair_pipeline import repair_triangle_mesh
from kenforma.features.nurbs_g2_patch_network import (
    PatchNetworkSpec,
    build_nurbs_g2_patch_network,
)
from kenforma.geometry.brep_property_fuzzer import (
    check_euler_poincare,
    generate_fuzz_sequence,
    run_occ_brep_property_fuzz,
)
from kenforma.geometry.sliver_face_cleaner import (
    EdgeMetricSample,
    FaceMetricSample,
    audit_and_clean_occ_slivers,
    detect_sliver_anomalies,
)
from kenforma.geometry.tnp_persistent_store import (
    TnpEdgeRecord,
    TnpFaceRecord,
    build_tnp_store,
    diff_tnp_stores,
    dumps_tnp_store,
    loads_tnp_store,
)
from kenforma.part.family_table_generator import (
    FamilyTemplateSpec,
    generate_family_catalog,
)
from kenforma.part.unit_dimensional_auditor import audit_kenforma_source_units
from kenforma.routing.pipe_spool_isometric import (
    PipeSpoolSegment,
    SpoolDesignSpec,
    generate_pipe_spool_isometric,
)
from kenforma.sheet_metal.progressive_strip_planner import (
    DieStationOp,
    StationOpKind,
    StripCoilSpec,
    plan_progressive_strip,
)
from kenforma.sketch.tangent_chain_solver import (
    solve_biarc_tangent_chain,
    solve_line_arc_line_fillet,
)


def test_gate_v24_line1_design_mfg_export_chain() -> None:
    """Chain all 8 Line 1 modules in plain tier (zero OCC)."""
    # 1. Multi-patch G2 NURBS surface network
    net = build_nurbs_g2_patch_network(
        PatchNetworkSpec(n_patches_u=2, n_patches_v=2, total_width_mm=80.0, total_depth_mm=60.0),
        build_occ=False,
    )
    assert net.patch_count == 4
    assert net.is_g2_compatible is True

    # 2. Progressive-die strip planner
    strip = plan_progressive_strip(
        coil=StripCoilSpec(
            material_name="CRS-1018",
            thickness_mm=1.2,
            strip_width_mm=60.0,
            pitch_mm=40.0,
            part_flat_area_mm2=1600.0,
            shear_strength_mpa=310.0,
            yield_strength_mpa=250.0,
        ),
        ops=[
            DieStationOp("OP1", 1, StationOpKind.PILOT, (10.0, 10.0), cut_perimeter_mm=20.0),
            DieStationOp("OP2", 2, StationOpKind.PIERCE, (20.0, 20.0), cut_perimeter_mm=60.0),
            DieStationOp("OP3", 3, StationOpKind.BEND, (20.0, 20.0), bend_length_mm=30.0, die_opening_mm=10.0),
            DieStationOp("OP4", 4, StationOpKind.CUTOFF, (20.0, 20.0), cut_perimeter_mm=120.0),
        ],
    )
    assert strip.n_stations == 4
    assert strip.total_tonnage_kn > 0.0

    # 3. 4-bar linkage & slider-crank synthesis
    fb_spec = FourBarSpec(a_crank_mm=25.0, b_coupler_mm=80.0, c_rocker_mm=60.0, d_ground_mm=90.0)
    assert classify_grashof(fb_spec) is not None
    fb_res = analyze_fourbar_kinematics(fb_spec, n_steps=36)
    assert fb_res.is_grashof is True
    sc_res = analyze_slider_crank(r_crank_mm=20.0, l_rod_mm=80.0)
    assert sc_res.is_valid_crank_rotation is True

    # 4. ASME B31.3 pipe-spool isometric SVG
    iso = generate_pipe_spool_isometric(
        spec=SpoolDesignSpec("SP-01", "L-100", 25.0, 150.0, 1.5, "Process"),
        segments=[
            PipeSpoolSegment("S1", (0.0, 0.0, 0.0), (500.0, 0.0, 0.0), "2", "40", "A312-316L", "BW"),
            PipeSpoolSegment("S2", (500.0, 0.0, 0.0), (500.0, 400.0, 0.0), "2", "40", "A312-316L", "BW"),
        ],
    )
    assert iso.total_pipe_length_mm > 800.0
    assert "<svg" in iso.svg_text

    # 5. BOM balloon auto-sync & collision-free placement
    balloons = place_bom_balloons(
        anchors=[
            BomPartAnchor(1, "KF-100", "Housing", 1, (40.0, 40.0)),
            BomPartAnchor(2, "KF-101", "Cover", 1, (80.0, 40.0)),
            BomPartAnchor(3, "KF-102", "Bolt M6", 4, (60.0, 70.0)),
        ]
    )
    assert balloons.total_bom_items == 3
    assert balloons.overlap_free is True

    # 6. Triangle mesh repair pipeline (closed tetrahedron with duplicate vertex)
    verts = (
        (0.0, 0.0, 0.0),
        (10.0, 0.0, 0.0),
        (0.0, 10.0, 0.0),
        (0.0, 0.0, 10.0),
        (0.0, 0.0, 0.0),
    )
    tris = ((0, 2, 1), (0, 1, 3), (1, 2, 3), (2, 4, 3))
    repaired = repair_triangle_mesh(verts, tris)
    assert repaired.welded_vertex_count >= 1
    assert len(repaired.triangles) == 4

    # 7. Lightweight PLMXML export + parse
    plm = export_lightweight_plmxml(
        parts=[PlmXmlPartSpec("P1", "Frame", "A", "Ti-6Al-4V", 1.2, (0, 0, 0), (100, 80, 40))],
        instances=[PlmXmlInstanceSpec("I1", "P1", "Frame_1")],
        root_instance_id="I1",
    )
    parsed_plm = parse_lightweight_plmxml(plm.xml_text)
    assert "P1" in parsed_plm.part_ids
    assert abs(parsed_plm.total_mass_kg - 1.2) < 1e-6

    # 8. Parametric family table catalog generator
    cat = generate_family_catalog(
        template=FamilyTemplateSpec("KF-BUSH", "{base}-{code}", "hollow_tube", "Steel-4340", 7850.0),
        rows=[
            {"code": "10", "outer_dia_mm": 20.0, "inner_dia_mm": 10.0, "length_mm": 15.0},
            {"code": "12", "outer_dia_mm": 24.0, "inner_dia_mm": 12.0, "length_mm": 20.0},
        ],
    )
    assert len(cat.members) == 2
    assert cat.max_mass_kg > cat.min_mass_kg > 0.0


def test_gate_v24_line2_kernel_tnp_tolerance_audit_chain() -> None:
    """Chain all 8 Line 2 modules in plain tier (zero OCC)."""
    # 9. Unified FeatureEvalPipelineDriver
    driver = FeatureEvalPipelineDriver()

    def _handle_extrude(spec: PipelineFeatureSpec, ctx: object) -> None:
        ctx.register_body(f"body_{spec.name}", shape=None, feature_name=spec.name, volume_mm3=1000.0)

    driver.register_handler("extrude", _handle_extrude)
    run_res = driver.run([PipelineFeatureSpec("Pad", "extrude", (), {"depth": 10.0})])
    assert run_res.success is True
    assert run_res.execution_order == ("Pad",)

    # 10. Persistent cross-session TNP store round-trip + diff
    store = build_tnp_store(
        "gate_v24",
        faces=[TnpFaceRecord("Pad.top", "Pad", "ACTIVE", "plane", (0.0, 0.0, 10.0))],
        edges=[TnpEdgeRecord("e0", "Pad.top", "Pad.side_0", 0, (5.0, 0.0, 10.0), 10.0, "ACTIVE")],
    )
    store_rt = loads_tnp_store(dumps_tnp_store(store), verify_hash=True)
    assert store_rt.part_name == "gate_v24"
    assert diff_tnp_stores(store, store_rt)["identical"] is True

    # 11. Analytic line-arc-line fillet & biarc tangent chain
    fil = solve_line_arc_line_fillet((0.0, 0.0), (20.0, 0.0), (20.0, 20.0), radius_mm=5.0)
    assert abs(fil.trim_dist_mm - 5.0) < 1e-6
    biarc = solve_biarc_tangent_chain((0.0, 0.0), (1.0, 0.0), (20.0, 10.0), (1.0, 0.0))
    assert biarc.total_length_mm > 20.0

    # 12. Sliver face & micro-edge anomaly detector
    audit = detect_sliver_anomalies(
        faces=[FaceMetricSample(0, 100.0, 40.0), FaceMetricSample(1, 0.0001, 10.0)],
        edges=[EdgeMetricSample(0, 10.0), EdgeMetricSample(1, 0.001)],
    )
    assert audit.is_clean is False
    assert 1 in audit.micro_edge_indices
    assert 1 in audit.sliver_face_indices

    # 13. 3D kinematic tolerance chain (SDT torsor)
    tol_res = propagate_kinematic_tolerance_chain(
        links=[
            MateChainLink("J1", (0.0, 0.0, 0.0), SmallDisplacementTorsor(0.05, 0.05, 0.05, 0.0003, 0.0003, 0.0003)),
            MateChainLink("J2", (50.0, 0.0, 0.0), SmallDisplacementTorsor(0.03, 0.03, 0.03, 0.0002, 0.0002, 0.0002)),
        ],
        target_point_mm=(100.0, 0.0, 0.0),
        max_allowed_mm=1.0,
    )
    assert tol_res.worst_case_magnitude_mm >= tol_res.rss_magnitude_mm > 0.0

    # 14. Drawing view clip & broken-view fold engine
    segs = [ProjectedSegment2D("s1", (0.0, 5.0), (100.0, 5.0), "visible")]
    rect_clip = clip_view_to_rect(segs, xmin_mm=10.0, ymin_mm=0.0, xmax_mm=60.0, ymax_mm=20.0)
    circ_clip = clip_view_to_detail_circle(segs, center_mm=(50.0, 5.0), radius_mm=15.0)
    broken = apply_broken_view_fold_x(segs, cut_xmin_mm=30.0, cut_xmax_mm=70.0, residual_gap_mm=4.0)
    assert rect_clip.output_count == 1
    assert circ_clip.output_count == 1
    assert broken.output_count == 2

    # 15. Static AST dimensional-consistency auditor
    bad_src = "part.extrude(sk, depth=10.0, name='Bad')\n"
    unit_rep = audit_kenforma_source_units(bad_src)
    assert unit_rep.is_clean is False
    assert len(unit_rep.findings) >= 1

    # 16. Euler-Poincare & deterministic B-Rep fuzz sequence
    euler = check_euler_poincare(vertices=8, edges=12, faces=6, shells=1)
    assert euler.valid_closed_manifold is True
    seq = generate_fuzz_sequence(seed=42, n_steps=4)
    assert len(seq) == 4


@pytest.mark.occ
def test_gate_v24_occ_brep_end_to_end_chain() -> None:
    """Exercise live OCC B-Rep paths across Line 1 + Line 2 modules."""
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox

    # OCC G2 NURBS patch network
    net_occ = build_nurbs_g2_patch_network(
        PatchNetworkSpec(n_patches_u=2, n_patches_v=2, total_width_mm=60.0, total_depth_mm=40.0),
        build_occ=True,
    )
    assert net_occ.occ_valid is True

    # OCC sliver cleaner on valid box
    box = BRepPrimAPI_MakeBox(30.0, 20.0, 15.0).Shape()
    clean_res = audit_and_clean_occ_slivers(box)
    assert clean_res.is_valid_brep is True
    assert clean_res.volume_preserved is True

    # OCC B-Rep property fuzzer (2 deterministic seeds)
    fuzz_rep = run_occ_brep_property_fuzz(seeds=(1, 2), n_steps=2)
    assert fuzz_rep.all_passed is True
