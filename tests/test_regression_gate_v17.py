"""Cross-Discipline Regression Gate v17 (Sprints 101-108 Line 3 + Line 4).

Chains all 16 Line 3 (Live Geometry-Coupled Workflows + Hero Assembly v8) and
Line 4 (Performance Engineering v3) modules end-to-end.
"""

from __future__ import annotations

from pathlib import Path
import numpy as np
import pytest

from kenforma.analysis.perf_suite_v3 import run_perf_suite_v3
from kenforma.assembly.coupled_clash_kinematics import generate_linear_rotary_trajectory
from kenforma.drawing.coupled_auto_sheet import choose_optimal_scale
from kenforma.features.occ_hero_robot_actuator import RobotActuatorSpec, analyze_robot_actuator
from kenforma.geometry.parallel_tessellator import weld_mesh_vertices
from kenforma.geometry.persistent_brep_cache import PersistentBRepDiskCache, compute_cache_key
from kenforma.gpu.gpu_pick_bvh import box_select_bvh, build_flat_bvh, ray_pick_bvh
from kenforma.gpu.lod_streaming_manager import (
    GpuResidencyManager,
    StreamingUploadChunk,
    select_lod_levels_sse,
)
from kenforma.gpu.mesh_memory_arena import MeshMemoryArena
from kenforma.gpu.sdf_live_preview import SdfBox, SdfSphere, SdfSubtract, extract_sdf_preview_mesh
from kenforma.solver.block_preconditioner import SparseSymmetricMatrix, solve_pcg


def test_gate_v17_perf_suite_v3_exercises_all_7_live_engines() -> None:
    """Verify Perf Suite v3 passes all 7 Track C benchmarks using live merged modules."""
    report = run_perf_suite_v3(profile="ci_fast")
    assert report.all_passed is True
    assert len(report.entries) == 7
    for entry in report.entries:
        assert entry.passed is True
        assert entry.used_live_module is True


def test_gate_v17_line4_sdf_weld_arena_diskcache_lod_bvh_and_pcg_chain(tmp_path: Path) -> None:
    """Chain SDF preview -> weld -> SoA arena -> disk cache -> LOD/residency -> BVH -> PCG."""
    # 1. SDF preview -> vertex welding -> SoA memory arena
    node = SdfSubtract(SdfBox((0.0, 0.0, 0.0), (8.0, 8.0, 8.0)), SdfSphere((0.0, 0.0, 0.0), 5.0))
    sdf_mesh = extract_sdf_preview_mesh(node, (-12.0, -12.0, -12.0), (12.0, 12.0, 12.0), resolution=(16, 16, 16))
    assert sdf_mesh.indices.shape[0] > 0

    welded = weld_mesh_vertices(sdf_mesh.vertices, sdf_mesh.indices, weld_tol_mm=1e-4)
    assert welded.welded_vertex_count > 0

    arena = MeshMemoryArena(
        vertex_capacity=max(256, welded.welded_vertex_count * 2),
        index_capacity=max(512, welded.indices.size * 2),
    )
    alloc = arena.allocate(welded.vertices, welded.normals, welded.indices)
    views = arena.get_views(alloc.alloc_id)
    assert np.shares_memory(views.positions, arena._positions)

    # 2. Persistent zlib disk cache round-trip
    disk = PersistentBRepDiskCache(tmp_path / "gate17_cache", max_bytes=4 * 1024 * 1024)
    key = compute_cache_key("gate17_sdf", {"verts": welded.welded_vertex_count})
    disk.put_mesh(key, views.positions, welded.indices, views.normals)
    loaded = disk.get_mesh(key)
    assert loaded is not None and loaded.vertices.shape == welded.vertices.shape

    # 3. LOD streaming + Two-Level BVH ray pick & box select
    centers = np.array([[0.0, 0.0, 15.0], [0.0, 0.0, 200.0], [0.0, 0.0, 4000.0]], dtype=np.float32)
    radii = np.array([2.0, 2.0, 2.0], dtype=np.float32)
    lod = select_lod_levels_sse(centers, radii, camera_pos=(0.0, 0.0, 0.0))
    assert int(lod.lod_levels[0]) <= int(lod.lod_levels[2])

    mgr = GpuResidencyManager(vram_budget_bytes=4096, max_upload_bytes_per_frame=2048)
    plan = mgr.plan_frame_uploads([StreamingUploadChunk("sdf_part", int(lod.lod_levels[0]), 1024, priority=10.0)])
    assert len(plan.uploaded) == 1

    bvh = build_flat_bvh(centers - radii[:, None], centers + radii[:, None], leaf_size=2)
    hit = ray_pick_bvh(bvh, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
    assert hit is not None and hit.instance_id == 0
    planes = np.array(
        [[1, 0, 0, 5], [-1, 0, 0, 5], [0, 1, 0, 5], [0, -1, 0, 5], [0, 0, 1, -10], [0, 0, -1, 25]],
        dtype=np.float32,
    )
    assert box_select_bvh(bvh, planes).tolist() == [0]

    # 4. Block-Jacobi PCG solver + pure-Python Line 3 helpers
    rows = [0, 0, 1, 1, 2, 2, 3, 3, 1, 2]
    cols = [0, 1, 0, 1, 2, 3, 2, 3, 2, 1]
    vals = [10.0, 2.0, 2.0, 10.0, 10.0, 2.0, 2.0, 10.0, -1.0, -1.0]
    mat = SparseSymmetricMatrix(4, rows, cols, vals)
    pcg = solve_pcg(mat, np.ones(4), preconditioner="block_jacobi", block_size=2, tol=1e-8)
    assert pcg.converged is True

    _scale_lbl, scale_fac = choose_optimal_scale(100.0, 80.0, 40.0)
    assert scale_fac > 0.0
    assert len(generate_linear_rotary_trajectory(n_steps=5)) == 5
    act_an = analyze_robot_actuator(RobotActuatorSpec())
    assert act_an.output_peak_torque_nm > 0.0


@pytest.mark.occ
def test_gate_v17_occ_line3_coupled_workflows_and_hero_v8(tmp_path: Path) -> None:
    """Exercise all 8 Line 3 OCC coupled workflows + Hero Assembly v8 + parallel tessellator."""
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    from kenforma.analysis.coupled_dfm_advisor import inspect_brep_dfm
    from kenforma.assembly.coupled_clash_kinematics import sweep_assembly_clash_kinematics
    from kenforma.cam.coupled_cam_recognizer import recognize_brep_cam_features
    from kenforma.drawing.coupled_auto_sheet import compose_auto_drawing_sheet
    from kenforma.features.occ_hero_robot_actuator import (
        build_hero_robot_actuator_brep,
        export_hero_robot_actuator_step,
    )
    from kenforma.fem.coupled_thermal_brep import analyze_brep_thermal
    from kenforma.geometry.parallel_tessellator import tessellate_shapes_parallel
    from kenforma.plm.coupled_release_gate import run_live_brep_release_gate
    from kenforma.tolerance.coupled_brep_stackup import analyze_two_body_axial_clearance

    # Base holed bracket solid
    box = BRepPrimAPI_MakeBox(60.0, 40.0, 12.0).Shape()
    hole = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(30.0, 20.0, -2.0), gp_Dir(0.0, 0.0, 1.0)), 6.0, 16.0).Shape()
    bracket = BRepAlgoAPI_Cut(box, hole).Shape()

    # 1. Coupled DFM + Thermal + CAM
    dfm = inspect_brep_dfm(bracket, part_name="Gate17Bracket")
    assert dfm.part_name == "Gate17Bracket"
    therm = analyze_brep_thermal(bracket)
    assert therm.steady_peak_temp_c > 25.0
    cam = recognize_brep_cam_features(bracket, part_name="Gate17Bracket")
    assert len(cam.features) >= 1

    # 2. Coupled Tolerance Stackup + Clash Kinematics
    insert = BRepPrimAPI_MakeBox(20.0, 20.0, 11.0).Shape()
    stack = analyze_two_body_axial_clearance(box, insert)
    assert stack.nominal_gap_mm == pytest.approx(1.0, abs=0.1)

    moving = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape()
    static = BRepPrimAPI_MakeBox(gp_Pnt(60.0, 0.0, 0.0), 10.0, 10.0, 10.0).Shape()
    traj = generate_linear_rotary_trajectory(n_steps=5, start_xyz_mm=(0.0, 0.0, 0.0), end_xyz_mm=(30.0, 0.0, 0.0))
    clash = sweep_assembly_clash_kinematics(moving, static, traj)
    assert clash.clash_detected is False

    # 3. Auto Drawing Sheet SVG + Live PLM Release Gate
    sheet_svg = tmp_path / "gate17_sheet.svg"
    sheet = compose_auto_drawing_sheet(bracket, out_svg_path=sheet_svg)
    assert sheet_svg.exists() and len(sheet.svg_content) > 100

    gate = run_live_brep_release_gate(bracket, part_name="Gate17Bracket")
    assert gate.verdict in ("GO", "NO_GO")
    assert len(gate.checks) >= 4

    # 4. Hero Assembly v8 (6-solid humanoid robot actuator) + STEP + Parallel Tessellator
    hero = build_hero_robot_actuator_brep(RobotActuatorSpec())
    assert hero.is_valid is True
    assert hero.n_solids == 6
    step_path = export_hero_robot_actuator_step(hero, tmp_path / "hero_actuator_v8.step")
    assert Path(step_path).exists() and Path(step_path).stat().st_size > 1000

    ptess = tessellate_shapes_parallel([bracket, moving], linear_deflection=0.5, max_workers=2)
    assert ptess.mesh.indices.shape[0] > 0
