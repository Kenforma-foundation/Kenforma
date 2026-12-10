"""Cross-Discipline Regression Gate v23 (Sprints 131-138 Line 3 + Line 4).

Chains all 16 Line 3 (Coupled Multiphysics + Hero Assembly v11 Cryo Turbopump)
and Line 4 (Performance Engineering v6) modules end-to-end.
"""

from __future__ import annotations

from pathlib import Path
import numpy as np
import pytest

from kenforma.analysis.perf_suite_v6 import run_perf_suite_v6
from kenforma.export.parallel_step_writer import StepSolidBlock, stitch_parallel_step_blocks
from kenforma.features.occ_hero_cryo_turbopump import CryoTurbopumpSpec, compute_turbopump_hydraulics
from kenforma.fem.coupled_contact_brep import solve_hertz_line_contact
from kenforma.fem.coupled_fracture_brep import evaluate_paris_crack_growth
from kenforma.fem.coupled_weld_distortion_brep import predict_weld_distortion
from kenforma.fem.sparse_coo_assembler import assemble_global_fem_system
from kenforma.geometry.shape_object_pool import ShapeObjectPool
from kenforma.gpu.incremental_bvh_refit import IncrementalBvh
from kenforma.gpu.sparse_octree_sdf import build_sparse_octree_sdf
from kenforma.gpu.tiled_frustum_binner import bin_aabbs_to_screen_tiles
from kenforma.part.delta_state_patcher import IrUndoRedoStack
from kenforma.physics.coupled_conjugate_ht_brep import compute_conjugate_coldplate_ht
from kenforma.plm.coupled_rfq_package_brep import build_rfq_package_from_metrics
from kenforma.routing.coupled_enclosure_emc_brep import evaluate_enclosure_emc


def test_gate_v23_perf_suite_v6_exercises_all_7_live_engines() -> None:
    """Verify Perf Suite v6 passes all 7 Track C v6 benchmarks using live merged modules."""
    report = run_perf_suite_v6(profile="ci_fast")
    assert report.all_passed is True
    assert len(report.entries) == 7
    for entry in report.entries:
        assert entry.passed is True
        assert entry.used_live_module is True


def test_gate_v23_line4_v6_and_line3_pure_python_chain() -> None:
    """Chain all 7 Line 4 v6 modules + Line 3 pure-Python multiphysics solvers."""
    # 1. Incremental BVH refit + Tiled frustum binner
    rng = np.random.default_rng(139)
    centers = rng.uniform(-10.0, 10.0, size=(128, 3)).astype(np.float32)
    bmin = centers - 0.5
    bmax = centers + 0.5
    bvh = IncrementalBvh(bmin, bmax, leaf_size=8)
    st = bvh.refit_instances([0, 1], bmin[:2] + 2.0, bmax[:2] + 2.0)
    assert st.moved_instances == 2 and bvh.verify_bounds_invariant()[0] is True

    vp = np.eye(4, dtype=np.float32)
    vp[0, 0] = 0.08
    vp[1, 1] = 0.08
    vp[2, 2] = 0.05
    bins = bin_aabbs_to_screen_tiles(bmin, bmax, vp, tile_cols=16, tile_rows=16)
    assert bins.visible_instances > 0

    # 2. Sparse octree SDF + Shape object pool + Delta state patcher
    def _sphere(pts: np.ndarray) -> np.ndarray:
        return np.linalg.norm(pts, axis=1) - 10.0

    octree = build_sparse_octree_sdf(_sphere, (-16.0, -16.0, -16.0), (16.0, 16.0, 16.0), max_depth=6, band_voxels=0.75)
    assert octree.memory_reduction_ratio > 5.0

    pool = ShapeObjectPool(high_watermark_bytes=1024, low_watermark_bytes=512)

    def _mk_oct():
        return octree

    with pool.acquire("oct_sphere", _mk_oct, 256) as h:
        assert h.value.leaf_count == octree.leaf_count
    assert pool.stats().live_handles == 0

    stack = IrUndoRedoStack({"part": "Pump", "depth": 10.0})
    stack.commit({"part": "Pump", "depth": 14.0})
    stack.undo()
    assert stack.current_state["depth"] == 10.0

    # 3. Sparse COO FEM assembler + Parallel STEP stitcher
    edofs = np.column_stack((np.arange(100, dtype=np.int32), np.arange(1, 101, dtype=np.int32)))
    fem = assemble_global_fem_system(101, edofs, np.array([[1.0, -1.0], [-1.0, 1.0]]), np.zeros(101), dirichlet_dofs=np.array([0, 100], dtype=np.int32), dirichlet_values=np.array([0.0, 1.0]))
    assert fem.constrained_dofs == 2

    def _ser(i: int) -> StepSolidBlock:
        return StepSolidBlock(f"S{i}", (f"#1 = MANIFOLD_SOLID_BREP('S{i}',#2);", "#2 = CLOSED_SHELL('',());"), 2)

    stitched = stitch_parallel_step_blocks([0, 1], _ser, max_workers=2)
    assert stitched.total_entities == 4

    # 4. Line 3 pure-Python multiphysics checks
    assert solve_hertz_line_contact(2000.0, 20.0, 25.0, None).max_pressure_mpa > 0.0
    assert evaluate_paris_crack_growth(12.0, 120.0).cycles_to_failure > 0.0
    assert compute_conjugate_coldplate_ht(500.0, 4.0, 6, 4.0, 120.0, 3.0, 12000.0).max_surface_temp_c > 25.0
    assert predict_weld_distortion(8.0, 150.0, 400.0).angular_distortion_deg >= 0.0
    assert evaluate_enclosure_emc(2.0, [25.0]).effective_se_db > 0.0
    assert build_rfq_package_from_metrics("RFQ-139", 40000.0, 12000.0, (80.0, 40.0, 20.0)).buy_to_fly_ratio >= 1.0
    assert compute_turbopump_hydraulics(CryoTurbopumpSpec()).shaft_power_kw > 0.0


@pytest.mark.occ
def test_gate_v23_occ_line3_multiphysics_and_hero_v11_turbopump(tmp_path: Path) -> None:
    """Exercise all 8 Line 3 OCC workflows + Hero Assembly v11 Cryo Turbopump + parallel STEP."""
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    from kenforma.cam.coupled_five_axis_collision import ToolPosePoint, check_brep_five_axis_collisions
    from kenforma.export.parallel_step_writer import export_occ_solids_parallel_step
    from kenforma.features.occ_hero_cryo_turbopump import (
        CryoTurbopumpSpec,
        build_hero_cryo_turbopump_assembly,
        export_hero_cryo_turbopump_step,
    )
    from kenforma.fem.coupled_contact_brep import analyze_brep_hertz_contact
    from kenforma.fem.coupled_fracture_brep import analyze_brep_fracture_lbb
    from kenforma.fem.coupled_weld_distortion_brep import analyze_brep_weld_distortion
    from kenforma.physics.coupled_conjugate_ht_brep import analyze_brep_conjugate_ht
    from kenforma.plm.coupled_rfq_package_brep import generate_brep_supplier_rfq
    from kenforma.routing.coupled_enclosure_emc_brep import analyze_brep_enclosure_emc

    plate = BRepPrimAPI_MakeBox(100.0, 60.0, 10.0).Shape()
    roller = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(50.0, 30.0, 25.0), gp_Dir(1.0, 0.0, 0.0)), 15.0, 30.0).Shape()

    assert analyze_brep_hertz_contact(roller, plate, normal_force_n=1500.0).max_pressure_mpa > 0.0
    assert analyze_brep_fracture_lbb(plate, sigma_max_mpa=110.0).cycles_to_failure > 0.0
    assert analyze_brep_conjugate_ht(plate, heat_load_w=250.0, total_flow_lpm=3.0).max_surface_temp_c > 25.0
    assert check_brep_five_axis_collisions(plate, [ToolPosePoint("P1", (50.0, 30.0, 15.0))]).pose_count == 1
    assert analyze_brep_weld_distortion(plate).heat_input_j_mm > 0.0
    assert analyze_brep_enclosure_emc(plate, frequency_mhz=1000.0).effective_se_db > 0.0
    rfq = generate_brep_supplier_rfq(plate, "PLATE-139")
    assert len(rfq.package_sha256) == 64

    # Hero Assembly v11 (7-solid Cryo Turbopump) + STEP + parallel STEP writer
    hero = build_hero_cryo_turbopump_assembly(CryoTurbopumpSpec())
    assert hero.all_valid is True and hero.n_solids == 7
    step_out = export_hero_cryo_turbopump_step(hero, tmp_path / "hero_turbopump_v11.step")
    assert Path(step_out).exists() and Path(step_out).stat().st_size > 1000

    par_res = export_occ_solids_parallel_step([plate, roller], tmp_path / "parallel_v23.step", max_workers=2)
    assert par_res.solid_count == 2 and par_res.total_entities > 100
