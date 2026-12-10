"""Cross-Discipline Regression Gate v21 (Sprints 121-128 Line 3 + Line 4).

Chains all 16 Line 3 (Coupled Multiphysics + Hero Assembly v10 eVTOL Rotor Hub)
and Line 4 (Performance Engineering v5) modules end-to-end.
"""

from __future__ import annotations

from pathlib import Path
import numpy as np
import pytest

from kenforma.analysis.perf_suite_v5 import run_perf_suite_v5
from kenforma.analysis.pipeline_profiler import PipelineProfiler
from kenforma.cam.coupled_fixture_planner import plan_321_fixture_from_bbox
from kenforma.export.step_fast_tokenizer import build_step_entity_graph
from kenforma.features.occ_hero_rotor_hub import RotorHubSpec, compute_rotor_hub_centrifugal_loads
from kenforma.fem.coupled_buckling_brep import nasa_sp8007_knockdown
from kenforma.fem.coupled_fatigue_brep import StressSpectrumBlock
from kenforma.geometry.adaptive_tess_budget import FaceCurvatureSpec, allocate_tessellation_budget
from kenforma.geometry.parallel_csg_tree import reduce_balanced_tree
from kenforma.gpu.ray_triangle_simd import intersect_ray_triangles, triangles_from_indexed_mesh
from kenforma.gpu.two_phase_occlusion import TwoPhaseOcclusionCuller
from kenforma.plm.coupled_digital_thread import DigitalThreadLedger, verify_merkle_proof
from kenforma.solver.cluster_memo_cache import ClusterConstraintDesc, SketchClusterMemoCache


def test_gate_v21_perf_suite_v5_exercises_all_7_live_engines() -> None:
    """Verify Perf Suite v5 passes all 7 Track C v5 benchmarks using live merged modules."""
    report = run_perf_suite_v5(profile="ci_fast")
    assert report.all_passed is True
    assert len(report.entries) == 7
    for entry in report.entries:
        assert entry.passed is True
        assert entry.used_live_module is True


def test_gate_v21_line4_v5_pipeline_chain() -> None:
    """Chain profiler -> cluster memo -> CSG tree -> tess budget -> two-phase cull -> ray-tri -> STEP tokenizer."""
    prof = PipelineProfiler()
    with prof.span("gate_v21_pipeline", cat="regression"):
        # 1. Cluster memo cache
        cache = SketchClusterMemoCache(max_entries=64)
        cons = [
            ClusterConstraintDesc("fix", (0,), (0.0, 0.0)),
            ClusterConstraintDesc("dist", (0, 1), (10.0,)),
        ]

        def _sol(_cl, _loc):
            return np.array([[0.0, 0.0], [10.0, 0.0]], dtype=np.float64)

        with prof.span("cluster_memo", cat="solver"):
            cache.solve_with_memo(np.zeros((2, 2)), cons, _sol)
            r2 = cache.solve_with_memo(np.zeros((2, 2)), cons, _sol)
            assert r2.hit_rate == pytest.approx(1.0)

        # 2. Balanced CSG tree + Adaptive tess budget
        def _sum(a: int, b: int) -> int:
            return a + b

        with prof.span("csg_tree", cat="geom"):
            tree_res = reduce_balanced_tree([1, 2, 3, 4, 5, 6, 7, 8], _sum, max_workers=2)
            assert tree_res.value == 36 and tree_res.depth == 3

        plan = allocate_tessellation_budget(
            [
                FaceCurvatureSpec("Top", "plane", 400.0, 0.0),
                FaceCurvatureSpec("Fillet", "torus", 80.0, 0.5),
            ],
            triangle_budget=500,
        )
        assert plan.within_budget is True

        # 3. Two-phase occlusion + Ray-triangle SIMD
        vp = np.eye(4, dtype=np.float32)
        vp[0, 0] = 0.1
        vp[1, 1] = 0.1
        vp[2, 2] = 0.02
        vp[2, 3] = -1.0
        culler = TwoPhaseOcclusionCuller(2)
        centers = np.array([[0.0, 0.0, 10.0], [0.0, 0.0, 60.0]], dtype=np.float32)
        radii = np.array([0.5, 0.5], dtype=np.float32)
        depth = np.full((16, 16), 0.30, dtype=np.float32)
        culler.cull_frame(centers, radii, vp, depth)
        f2 = culler.cull_frame(centers, radii, vp, depth)
        assert f2.temporal_hit_rate == pytest.approx(1.0)

        v0, v1, v2 = triangles_from_indexed_mesh(
            np.array([[-1, -1, 5], [2, -1, 5], [-1, 2, 5]], dtype=np.float32),
            np.array([[0, 1, 2]], dtype=np.int32),
        )
        hit = intersect_ray_triangles((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), v0, v1, v2)
        assert hit.hit is True and hit.t == pytest.approx(5.0)

        # 4. Zero-copy STEP tokenizer + Pure-Python Line 3 helpers
        g = build_step_entity_graph(b"ISO-10303-21;\nDATA;\n#1 = PRODUCT('P1','Hub','',(#2));\n#2 = APPLICATION_CONTEXT('');\nENDSEC;\n")
        assert len(g.extract_reachable_subgraph(1)) == 2

    assert len(prof.spans) == 3
    assert 0.0 < nasa_sp8007_knockdown(50.0) <= 1.0
    fix = plan_321_fixture_from_bbox((0.0, 0.0, 0.0), (100.0, 60.0, 30.0), part_name="Gate21")
    assert fix.applied_total_clamp_force_n > 0.0
    hub_loads = compute_rotor_hub_centrifugal_loads(RotorHubSpec())
    assert hub_loads.centrifugal_force_per_blade_n > 0.0


@pytest.mark.occ
def test_gate_v21_occ_line3_multiphysics_and_hero_v10_rotor_hub(tmp_path: Path) -> None:
    """Exercise all 8 Line 3 OCC workflows + Hero Assembly v10 Rotor Hub -> zero-copy STEP tokenizer."""
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    from kenforma.cam.coupled_fixture_planner import plan_brep_321_fixture
    from kenforma.features.occ_hero_rotor_hub import build_hero_rotor_hub_assembly, export_hero_rotor_hub_step
    from kenforma.fem.coupled_buckling_brep import analyze_brep_buckling
    from kenforma.fem.coupled_fatigue_brep import analyze_brep_fatigue
    from kenforma.fem.coupled_thermoelastic_brep import analyze_brep_thermoelastic
    from kenforma.geometry.parallel_csg_tree import occ_balanced_union
    from kenforma.physics.coupled_vibroacoustics_brep import analyze_brep_vibroacoustics
    from kenforma.tolerance.coupled_cmm_planner import plan_brep_cmm_inspection

    bar = BRepPrimAPI_MakeBox(120.0, 30.0, 15.0).Shape()
    panel = BRepPrimAPI_MakeBox(200.0, 150.0, 3.0).Shape()

    # 1. Coupled Fatigue, Buckling, Thermoelastic, Vibroacoustics
    spec_blocks = [StressSpectrumBlock("Cruise", nominal_alt_mpa=45.0, nominal_mean_mpa=30.0, applied_cycles=1e5)]
    fat = analyze_brep_fatigue(bar, spec_blocks)
    assert fat.goodman_sf > 0.0
    buck = analyze_brep_buckling(bar)
    assert buck.buckling_sf > 0.0
    thermo = analyze_brep_thermoelastic(bar)
    assert thermo.yield_sf > 0.0
    vib = analyze_brep_vibroacoustics(panel)
    assert vib.coincidence_freq_hz > 0.0

    # 2. CMM Inspection & 3-2-1 Fixture Planner
    cmm = plan_brep_cmm_inspection(bar, part_name="Gate21Bar")
    assert cmm.total_touch_points > 0 and "DMISMN" in cmm.dmis_program
    fix = plan_brep_321_fixture(bar, part_name="Gate21Bar")
    assert fix.governing_stability_sf > 0.0

    # 3. Balanced OCC Union + Hero Assembly v10 (7-solid eVTOL Rotor Hub) -> STEP -> Zero-copy tokenizer
    b1 = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 12.0, 10.0, 10.0).Shape()
    b2 = BRepPrimAPI_MakeBox(gp_Pnt(10.0, 0.0, 0.0), 12.0, 10.0, 10.0).Shape()
    fused = occ_balanced_union([b1, b2], max_workers=2)
    assert fused.total_ops == 1

    hero = build_hero_rotor_hub_assembly(RotorHubSpec())
    assert hero.all_valid is True and hero.n_solids == 7
    step_path = export_hero_rotor_hub_step(hero, tmp_path / "hero_rotor_hub_v10.step")
    step_bytes = Path(step_path).read_bytes()
    graph = build_step_entity_graph(step_bytes)
    assert graph.type_counts.get("MANIFOLD_SOLID_BREP", 0) == 7

    # 4. Merkle-hashed Digital Thread linking B-Rep + verdicts + STEP
    ledger = DigitalThreadLedger("HERO-V10-HUB", revision="A")
    ledger.record_occ_shape("hub_brep", hero.compound)
    ledger.record_json("fea_dfm_verdict", "multiphysics", {"goodman_sf": fat.goodman_sf, "buckling_sf": buck.buckling_sf})
    ledger.record_bytes("export_step", "hub_step", step_bytes)
    proof = ledger.inclusion_proof("hub_step")
    assert verify_merkle_proof(proof) is True
