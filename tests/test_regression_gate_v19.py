"""Cross-Discipline Regression Gate v19 (Sprints 111-118 Line 3 + Line 4).

Chains all 16 Line 3 (Coupled CAE/CAM/PLM + Hero Assembly v9 Turbofan) and
Line 4 (Performance Engineering v4) modules end-to-end.
"""

from __future__ import annotations

from pathlib import Path
import numpy as np
import pytest

from kenforma.analysis.perf_suite_v4 import run_perf_suite_v4
from kenforma.assembly.spatial_hash_broadphase import spatial_hash_broadphase, sweep_and_prune_broadphase
from kenforma.drawing.hlr_visibility_cache import BodyHlrSpec, HlrVisibilityCache, hash_body_descriptor
from kenforma.export.step_stream_index import index_step_stream
from kenforma.features.occ_hero_turbofan import analyze_hero_turbofan
from kenforma.fem.coupled_structural_brep import compute_fillet_kt
from kenforma.gpu.mesh_quantizer import quantize_mesh
from kenforma.gpu.meshlet_cluster_culler import cull_meshlet_clusters, decompose_meshlets
from kenforma.part.async_rebuild_scheduler import AsyncRebuildScheduler, JobCancelToken
from kenforma.solver.vectorized_sketch_batch import VectorizedSketchBatch, evaluate_sketch_batch


def test_gate_v19_perf_suite_v4_exercises_all_7_live_engines() -> None:
    """Verify Perf Suite v4 passes all 7 Track C v4 benchmarks using live merged modules."""
    report = run_perf_suite_v4(profile="ci_fast")
    assert report.all_passed is True
    assert len(report.entries) == 7
    for entry in report.entries:
        assert entry.passed is True
        assert entry.used_live_module is True


def test_gate_v19_line4_v4_pipeline_chain(tmp_path: Path) -> None:
    """Chain async rebuild -> SIMD sketch -> meshlets -> quantizer -> broadphase -> HLR cache -> STEP index."""
    # 1. Async rebuild scheduler coalescing + SIMD sketch batch
    sched = AsyncRebuildScheduler(max_workers=2)

    def _run_sketch(tok: JobCancelToken) -> float:
        tok.check()
        p1 = np.arange(99, dtype=np.int32)
        p2 = np.arange(1, 100, dtype=np.int32)
        batch = VectorizedSketchBatch(
            n_points=100,
            fix_x_p=np.array([0], dtype=np.int32),
            fix_x_val=np.array([0.0]),
            fix_y_p=np.array([0], dtype=np.int32),
            fix_y_val=np.array([0.0]),
            horiz_p1=p1,
            horiz_p2=p2,
            dist_p1=p1,
            dist_p2=p2,
            dist_val=np.full(99, 5.0),
        )
        pts = np.column_stack((np.arange(100, dtype=np.float64) * 5.0, np.zeros(100)))
        return evaluate_sketch_batch(batch, pts).max_error

    sched.submit("sketch_doc", 1, _run_sketch)
    sched.submit("sketch_doc", 2, _run_sketch)
    res_jobs = sched.drain_all()
    assert len(res_jobs) == 1 and res_jobs[0].value == pytest.approx(0.0, abs=1e-12)

    # 2. Meshlet decomposition + normal-cone cull + octahedral mesh quantizer
    xs = np.linspace(-10.0, 10.0, 9, dtype=np.float32)
    gx, gy = np.meshgrid(xs, xs, indexing="ij")
    verts = np.stack((gx, gy, np.zeros_like(gx)), axis=-1).reshape(-1, 3)
    tris = []
    for i in range(8):
        for j in range(8):
            a = i * 9 + j
            tris.append([a, a + 9, a + 10])
            tris.append([a, a + 10, a + 1])
    idx = np.asarray(tris, dtype=np.int32)
    clusters = decompose_meshlets(verts, idx, max_tris_per_meshlet=64)
    assert cull_meshlet_clusters(clusters, (0.0, 0.0, -100.0), max_sse_px=5.0).culled_normal_cone == clusters.meshlet_count

    normals = np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float32), (verts.shape[0], 1))
    qm = quantize_mesh(verts, normals, idx.astype(np.uint32), normal_bits=16)
    assert qm.vertex_compression_ratio > 3.0 and qm.max_position_error_mm < 0.01

    # 3. Spatial-hash vs SAP broadphase agreement + HLR visibility cache
    bmin = np.array([[0, 0, 0], [1, 0, 0], [20, 0, 0]], dtype=np.float32)
    bmax = bmin + 2.0
    assert spatial_hash_broadphase(bmin, bmax).pairs.tolist() == [[0, 1]]
    assert sweep_and_prune_broadphase(bmin, bmax).pairs.tolist() == [[0, 1]]

    hlr_cache = HlrVisibilityCache(max_entries=32)

    def _proj(_spec: BodyHlrSpec, _dir):
        return ((0.0, 0.0, 1.0, 1.0),)

    b_specs = [BodyHlrSpec(f"B{i}", hash_body_descriptor(f"B{i}", {"r": i})) for i in range(5)]
    hlr_cache.project_assembly_view(b_specs, (0.0, 0.0, 1.0), _proj)
    r2 = hlr_cache.project_assembly_view(b_specs, (0.0, 0.0, 1.0), _proj)
    assert r2.hit_rate == pytest.approx(1.0)

    # 4. Pure-Python Line 3 checks + STEP stream index
    assert compute_fillet_kt(2.0, 20.0) >= 1.0
    tf_an = analyze_hero_turbofan()
    assert tf_an.bypass_ratio > 1.0

    stub = tmp_path / "stub.step"
    stub.write_text("ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('AP242'));\nENDSEC;\nDATA;\n#1 = PRODUCT('P1','Turbofan','Core',(#2));\nENDSEC;\nEND-ISO-10303-21;\n", encoding="utf-8")
    sidx = index_step_stream(stub)
    assert sidx.total_entities == 1 and sidx.products[0].name == "Turbofan"


@pytest.mark.occ
def test_gate_v19_occ_line3_coupled_cae_and_hero_v9_turbofan(tmp_path: Path) -> None:
    """Exercise all 8 Line 3 OCC workflows + Hero Assembly v9 Turbofan -> STEP stream index."""
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    from kenforma.additive.coupled_am_orient_brep import optimize_brep_am_orientation
    from kenforma.features.occ_hero_turbofan import build_hero_turbofan_brep, export_hero_turbofan_step
    from kenforma.fem.coupled_modal_brep import analyze_brep_modal
    from kenforma.fem.coupled_structural_brep import analyze_brep_structural
    from kenforma.mold.coupled_casting_dfm_brep import analyze_brep_casting_dfm
    from kenforma.physics.coupled_internal_flow_brep import analyze_brep_internal_flow
    from kenforma.plm.coupled_eco_impact import compare_brep_revisions_eco
    from kenforma.sheet_metal.coupled_nest_cost_brep import (
        extract_blank_from_occ_sheet_body,
        nest_and_cost_blanks,
    )

    beam = BRepPrimAPI_MakeBox(120.0, 20.0, 16.0).Shape()
    beam_rev_b = BRepPrimAPI_MakeBox(120.0, 22.0, 18.0).Shape()
    pipe = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)), 10.0, 80.0).Shape()
    sheet = BRepPrimAPI_MakeBox(150.0, 80.0, 2.0).Shape()

    # 1. Structural + Modal + Internal Flow + Casting + AM Orientation
    st = analyze_brep_structural(beam)
    assert st.von_mises_mpa > 0.0 and st.yield_sf > 0.0
    md = analyze_brep_modal(beam)
    assert md.fundamental_hz > 0.0 and len(md.modes_hz) >= 6
    fl = analyze_brep_internal_flow(pipe)
    assert fl.total_dp_kpa > 0.0
    cst = analyze_brep_casting_dfm(beam)
    assert cst.solidification_time_s > 0.0
    amo = optimize_brep_am_orientation(beam)
    assert amo.best_build_height_mm > 0.0

    # 2. Sheet-metal nesting + ECO Revision Impact
    blank = extract_blank_from_occ_sheet_body(sheet, part_id="SM-119", quantity=4)
    nest = nest_and_cost_blanks([blank])
    assert nest.total_parts == 4 and nest.utilization_pct > 0.0

    eco = compare_brep_revisions_eco(beam, beam_rev_b, eco_id="ECO-119", part_number="BEAM-119")
    assert eco.eco_id == "ECO-119"

    # 3. Hero Assembly v9 (7-solid Geared Turbofan) -> STEP -> S117 Stream Indexer!
    hero = build_hero_turbofan_brep()
    assert hero.is_valid is True and hero.n_solids == 7
    step_out = export_hero_turbofan_step(hero, tmp_path / "hero_turbofan_v9.step")
    stream_idx = index_step_stream(step_out)
    assert stream_idx.total_entities > 500
    assert stream_idx.type_counts.get("MANIFOLD_SOLID_BREP", 0) == 7
