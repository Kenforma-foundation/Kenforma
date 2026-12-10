"""Cross-Discipline Regression Gate v15 (Sprints 91-98 Track B + Track C).

Chains all 16 Track B (Kernel Hardening, Solid/Surface Parity, Geometry-Coupled
Binding, MBD/PMI) and Track C (GPU Hi-Z/MDI, Incremental Tessellation, Sparse
Sketch LM, Sparse SE(3) Mates, Parallel HLR, Sub-DAG Eval, OCC kernel_ops,
Perf Suite v2) modules end-to-end.
"""

from __future__ import annotations

from pathlib import Path
import numpy as np
import pytest

from kenforma.analysis.perf_suite_v2 import run_perf_suite_v2
from kenforma.assembly.sparse_se3_solver import MateConstraintSE3, SE3Pose, solve_sparse_se3_mates
from kenforma.drawing.parallel_hlr import ProjectionViewSpec, project_mesh_draft_view, project_views_parallel
from kenforma.export._step.dag_parallel_eval import DagMemoCache, DagNode, evaluate_dag_parallel
from kenforma.export._step.kernel_ops import has_occ, validate_boolean_op
from kenforma.export.mbd_pmi_roundtrip import (
    MBDAnnotationSet,
    PMIAnnotation3D,
    inject_pmi_into_step_text,
    verify_pmi_roundtrip,
)
from kenforma.features.multiguide_loft_sweep import evaluate_twist_deg
from kenforma.geometry.incremental_tess_cache import FaceMeshBuffer, FaceTessSpec, IncrementalTessCache
from kenforma.geometry.tnp_fuzz_harness import TNPFuzzConfig, generate_tnp_mutations
from kenforma.gpu.hiz_mdi_culler import MeshDrawTemplate, build_hiz_pyramid, cull_and_compact_instances
from kenforma.solver.sparse_lm_solver import SketchConstraint2D, solve_sparse_sketch_lm


def test_gate_v15_perf_suite_v2_uses_all_live_track_c_engines() -> None:
    """Verify Perf Suite v2 runs all 5 Track C pillars using live merged modules."""
    report = run_perf_suite_v2(profile="ci_fast")
    assert report.all_passed is True
    assert len(report.entries) == 5
    for entry in report.entries:
        assert entry.passed is True
        assert entry.used_live_module is True


def test_gate_v15_track_c_pipeline_dag_tess_hiz_and_hlr() -> None:
    """Chain Sub-DAG parallel eval -> Incremental Tess Cache -> GPU Hi-Z/MDI -> Parallel HLR."""
    cache = DagMemoCache()

    def _make_sketch(_deps):
        pts = np.array([[0.0, 0.0], [10.2, 0.3], [10.1, 6.2], [-0.2, 5.9]], dtype=np.float64)
        cons = [
            SketchConstraint2D("fix_x", 0, value=0.0),
            SketchConstraint2D("fix_y", 0, value=0.0),
            SketchConstraint2D("horizontal", 0, 1),
            SketchConstraint2D("distance", 0, 1, value=10.0),
            SketchConstraint2D("vertical", 1, 2),
            SketchConstraint2D("distance", 1, 2, value=6.0),
            SketchConstraint2D("horizontal", 3, 2),
            SketchConstraint2D("vertical", 0, 3),
        ]
        res = solve_sparse_sketch_lm(pts, cons)
        assert res.converged is True
        return res.positions

    def _make_mates(_deps):
        poses = [SE3Pose.identity(), SE3Pose(np.eye(3), np.array([12.0, 0.5, 0.0]))]
        mates = [
            MateConstraintSE3("ground", 0, p1=(0.0, 0.0, 0.0)),
            MateConstraintSE3("coincident_point", 0, 1, p1=(10.0, 0.0, 0.0), p2=(0.0, 0.0, 0.0)),
        ]
        res = solve_sparse_se3_mates(poses, mates)
        assert res.converged is True
        return res.poses

    def _combine(deps):
        return float(deps["Sketch2D"][1, 0]) + float(deps["Mates3D"][1].translation[0])

    nodes = [
        DagNode("Sketch2D", "sketch", (), {"w": 10.0}, _make_sketch),
        DagNode("Mates3D", "assembly", (), {"dx": 10.0}, _make_mates),
        DagNode("AssemblySum", "combine", ("Sketch2D", "Mates3D"), {}, _combine),
    ]
    dag_rep = evaluate_dag_parallel(nodes, cache=cache, max_workers=2)
    assert dag_rep.max_parallel_width == 2
    assert dag_rep.results["AssemblySum"].value == pytest.approx(20.0, abs=1e-5)

    # Incremental tessellation cache rebuild
    tess_cache = IncrementalTessCache(max_entries=64)

    def _tess_cube_face(spec: FaceTessSpec, chash: str) -> FaceMeshBuffer:
        z = float(spec.geometry_signature["z"])
        v = np.array([[0, 0, z], [1, 0, z], [1, 1, z], [0, 1, z]], dtype=np.float32)
        idx = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.uint32)
        n = np.tile(np.array([[0, 0, 1]], dtype=np.float32), (4, 1))
        return FaceMeshBuffer(spec.face_id, chash, v, idx, n)

    specs = [FaceTessSpec(f"F{i}", "plane", {"z": float(i)}) for i in range(6)]
    m1 = tess_cache.rebuild_mesh(specs, _tess_cube_face)
    assert m1.cache_misses == 6
    m2 = tess_cache.rebuild_mesh(specs, _tess_cube_face)
    assert m2.hit_rate == pytest.approx(1.0)

    # GPU Hi-Z + MDI cull on generated vertices
    vp = np.eye(4, dtype=np.float32)
    vp[0, 0] = 0.2
    vp[1, 1] = 0.2
    vp[2, 2] = 0.1
    pyr = build_hiz_pyramid(np.full((16, 16), 0.9, dtype=np.float32))
    cull = cull_and_compact_instances(
        m2.vertices,
        np.full((m2.vertices.shape[0],), 0.2, dtype=np.float32),
        np.zeros((m2.vertices.shape[0],), dtype=np.int32),
        {0: MeshDrawTemplate(0, int(m2.indices.size))},
        vp,
        hiz_pyramid=pyr,
    )
    assert cull.hiz_survivors > 0
    assert cull.mdi_commands.size == 1

    # Parallel multi-view HLR draft projection
    verts = np.array(
        [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]],
        dtype=np.float64,
    )
    tris = np.array(
        [[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4], [2, 3, 7], [2, 7, 6], [0, 4, 7], [0, 7, 3], [1, 2, 6], [1, 6, 5]],
        dtype=np.int32,
    )

    def _proj(vs: ProjectionViewSpec):
        return project_mesh_draft_view(verts, tris, vs)

    hlr = project_views_parallel(
        [ProjectionViewSpec("Front", (0.0, 0.0, 1.0)), ProjectionViewSpec("Iso", (1.0, 1.0, 1.0))],
        _proj,
        max_workers=2,
    )
    assert hlr.total_edges == 4 + 9


def test_gate_v15_track_b_pure_python_helpers_and_pmi_roundtrip() -> None:
    """Verify Track B pure-Python utilities (TNP generator, twist law, PMI roundtrip, kernel_ops)."""
    assert validate_boolean_op("fuse") == "fuse"
    assert evaluate_twist_deg(0.5, 90.0, "linear") == pytest.approx(45.0)
    mutations = generate_tnp_mutations(TNPFuzzConfig(seed=42, n_mutations=3))
    assert len(mutations) == 3

    pmi_set = MBDAnnotationSet(
        part_name="BracketV15",
        revision="A",
        annotations=(
            PMIAnnotation3D("PMI-1", "gdt", "Pad.top", "flatness", 0.05, "mm"),
            PMIAnnotation3D("PMI-2", "dimension", "Hole.wall", "diameter", 10.0, "mm", ("A",), "MMC"),
        ),
    )
    stub_step = "ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n"
    injected_text, _sha = inject_pmi_into_step_text(stub_step, pmi_set)
    rt = verify_pmi_roundtrip(pmi_set, injected_text)
    assert rt.passed is True
    assert rt.parsed_count == 2


@pytest.mark.occ
def test_gate_v15_occ_track_b_and_kernel_ops_chain(tmp_path: Path) -> None:
    """Exercise Track B OCC builders, healing, TNP fuzzer, geom bridge, PMI STEP & kernel_ops."""
    assert has_occ() is True
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    from kenforma.analysis.geom_engine_bridge import extract_live_brep_features, run_geometry_coupled_analysis
    from kenforma.export._step.kernel_ops import occ_boolean_op, occ_shape_metrics, occ_tessellate_shape
    from kenforma.export.mbd_pmi_roundtrip import export_occ_shape_with_ap242_pmi
    from kenforma.features.advanced_fillet_surface import VariableFilletStation, build_variable_setback_fillet
    from kenforma.features.intersect_cavity import partition_intersect_regions
    from kenforma.features.multibody_ops import MultiBodyContainer
    from kenforma.features.multiguide_loft_sweep import TwistedSweepSpec, build_twisted_guide_sweep
    from kenforma.geometry.boolean_healing import execute_healed_boolean
    from kenforma.geometry.tnp_fuzz_harness import run_tnp_fuzz_harness

    box = BRepPrimAPI_MakeBox(50.0, 50.0, 15.0).Shape()
    cyl = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(25.0, 25.0, -2.0), gp_Dir(0.0, 0.0, 1.0)), 8.0, 20.0).Shape()

    # 1. Boolean healing + kernel_ops
    healed = execute_healed_boolean("cut", box, cyl)
    assert healed.is_valid is True and healed.volume_mm3 > 0.0
    kop = occ_boolean_op(box, cyl, op="cut")
    assert kop.is_valid is True
    tess = occ_tessellate_shape(kop.shape, linear_deflection=0.5)
    assert tess.n_faces_meshed >= 6
    metrics = occ_shape_metrics(kop.shape)
    assert metrics.is_valid is True and metrics.volume_mm3 == pytest.approx(healed.volume_mm3, rel=1e-2)

    # 2. Multi-body container + Intersect partition
    mb = MultiBodyContainer()
    mb.add_body("Base", box)
    mb.add_body("Tool", cyl)
    mb.combine("subtract", "Base", ["Tool"], new_name="CutBody")
    assert len(mb.names) >= 1

    part_res = partition_intersect_regions([box, cyl])
    assert len(part_res.regions) >= 2

    # 3. Multiguide twisted sweep + Variable setback fillet
    loft_res = build_twisted_guide_sweep(TwistedSweepSpec())
    assert loft_res.is_valid is True and loft_res.volume_mm3 > 0.0

    edge_exp = TopExp_Explorer(box, TopAbs_EDGE)
    first_edge = topods.Edge(edge_exp.Current())
    vfil = build_variable_setback_fillet(
        box,
        first_edge,
        [VariableFilletStation(0.0, 1.5), VariableFilletStation(0.5, 2.5), VariableFilletStation(1.0, 1.5)],
    )
    assert vfil.is_valid is True

    # 4. TNP parametric fuzz harness (small 2-sample deterministic run)
    tnp_rep = run_tnp_fuzz_harness(TNPFuzzConfig(seed=7, n_mutations=2))
    assert tnp_rep.passed_mutations == 2

    # 5. Geometry-coupled bridge + STEP AP242 PMI roundtrip
    feats = extract_live_brep_features(healed.shape, part_name="GateV15Plate", material="aluminum_6061")
    bundle = run_geometry_coupled_analysis(feats)
    assert bundle.erp_bom.total_mass_kg > 0.0
    assert bundle.lca.cradle_to_gate_kgco2e > 0.0

    pmi_set = MBDAnnotationSet(
        part_name="GateV15Plate",
        revision="A",
        annotations=(PMIAnnotation3D("PMI-01", "gdt", "Top", "flatness", 0.05, "mm"),),
    )
    pmi_rt = export_occ_shape_with_ap242_pmi(healed.shape, pmi_set, tmp_path / "gate_v15_pmi.step")
    assert pmi_rt.passed is True
