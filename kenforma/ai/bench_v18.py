"""AI-Native Closed-Loop Autonomous Engineering Benchmark v18 (90 Multi-Discipline Tasks).

Executes 90 deterministic pure-Python closed-loop tasks over ``KenformaMCPServer``
stdio JSON-RPC 2.0 and all shipped Kenforma CAD/CAE/CAM/Routing/Sheet-Metal/Sketch/
Kernel/Coupled-Workflow/Performance-v3/Live-CAD-Loop engines (Sprints 1–110) with
zero OCC, PyQt6, OpenGL, or LLM imports and zero wall-clock timing checks.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

import numpy as np

from kenforma.ai.bench_v17 import run_autonomous_bench_v17

__all__ = [
    'BenchV18SuiteResult',
    'BenchV18TaskResult',
    'run_autonomous_bench_v18',
]


@dataclass(frozen=True)
class BenchV18TaskResult:
    """Result of one deterministic autonomous engineering benchmark v18 task."""

    task_id: str
    discipline: str
    passed: bool
    summary: str
    outputs: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            'task_id': self.task_id,
            'discipline': self.discipline,
            'passed': bool(self.passed),
            'summary': self.summary,
            'outputs': self.outputs,
        }


@dataclass(frozen=True)
class BenchV18SuiteResult:
    """Aggregated 90-task autonomous engineering benchmark v18 scorecard."""

    tasks: tuple[BenchV18TaskResult, ...]
    passed_count: int
    total_count: int
    pass_rate_pct: float

    @property
    def all_passed(self) -> bool:
        return self.passed_count == self.total_count

    def to_dict(self) -> dict[str, Any]:
        return {
            'passed_count': int(self.passed_count),
            'total_count': int(self.total_count),
            'pass_rate_pct': round(float(self.pass_rate_pct), 3),
            'all_passed': bool(self.all_passed),
            'tasks': [t.to_dict() for t in self.tasks],
        }


def _mcp_call(server: Any, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    req = {
        'jsonrpc': '2.0',
        'id': 1,
        'method': 'tools/call',
        'params': {'name': tool_name, 'arguments': arguments},
    }
    resp = server.handle_request(req)
    assert 'error' not in resp, resp
    return json.loads(resp['result']['content'][0]['text'])


def _task_86_mcp_v25_jsonrpc_suite(server: Any) -> BenchV18TaskResult:
    list_resp = server.handle_request({'jsonrpc': '2.0', 'id': 0, 'method': 'tools/list', 'params': {}})
    n_tools = len(list_resp['result']['tools'])
    ds = _mcp_call(
        server,
        'kenforma_display_state_material',
        {
            'state_name': 'XRay',
            'body_overrides': {'Housing': {'rgba': [0.2, 0.5, 0.9, 0.4], 'display_mode': 'shaded'}},
            'query_body': 'Housing',
        },
    )
    fg = _mcp_call(
        server,
        'kenforma_freeze_ghost_audit',
        {
            'old_faces': [{'face_id': 'Boss.top', 'centroid_mm': [0.0, 0.0, 30.0], 'normal': [0.0, 0.0, 1.0], 'area_mm2': 400.0}],
            'new_faces': [{'face_id': 'BossV2.top', 'centroid_mm': [0.0, 0.0, 31.0], 'normal': [0.0, 0.0, 1.0], 'area_mm2': 405.0}],
            'downstream_refs': {'Hole1': ['Boss.top']},
        },
    )
    dag = _mcp_call(
        server,
        'kenforma_part_feature_dag',
        {
            'features': [
                {'name': 'Base', 'kind': 'extrude'},
                {'name': 'Boss', 'kind': 'extrude', 'parents': ['Base']},
                {'name': 'Fillet', 'kind': 'fillet', 'parents': ['Boss']},
            ],
            'invalidate': 'Boss',
        },
    )
    aidl = _mcp_call(
        server,
        'kenforma_aidl_ir_compile',
        {
            'graph_id': 'bench_v18_ir',
            'parameters': [{'name': 'W', 'value': 80.0}],
            'entities': [
                {'entity_id': 'p0', 'kind': 'point', 'coords': [0.0, 0.0]},
                {'entity_id': 'p1', 'kind': 'point', 'coords': [80.0, 0.0]},
            ],
            'constraints': [
                {'constraint_id': 'c1', 'kind': 'distance', 'entities': ['p0', 'p1'], 'target_param': 'W'},
                {'constraint_id': 'c2', 'kind': 'distance', 'entities': ['p1', 'p0'], 'target_param': 'W'},
            ],
        },
    )
    ok = bool(
        n_tools >= 152
        and ds.get('active_state') == 'XRay'
        and fg.get('n_ghosts') == 1
        and dag.get('rebuild_plan') == ['Boss', 'Fillet']
        and aidl.get('duplicates_removed') == 1
    )
    return BenchV18TaskResult(
        '86_mcp_v25_jsonrpc_suite',
        'MCP v25',
        ok,
        'Verified >=152 MCP tools and closed-loop display state, freeze ghosting, feature DAG & AIDL IR RPCs',
        {
            'n_tools': int(n_tools),
            'ghosts': int(fg.get('n_ghosts', 0)),
            'dag_plan': list(dag.get('rebuild_plan', [])),
            'aidl_dedup': int(aidl.get('duplicates_removed', 0)),
        },
    )


def _task_87_line3_coupled_helpers_and_hero_v8() -> BenchV18TaskResult:
    from kenforma.assembly.coupled_clash_kinematics import generate_linear_rotary_trajectory
    from kenforma.drawing.coupled_auto_sheet import choose_optimal_scale
    from kenforma.features.occ_hero_robot_actuator import (
        RobotActuatorSpec,
        analyze_robot_actuator,
    )

    _lbl, scale = choose_optimal_scale(120.0, 80.0, 50.0)
    traj = generate_linear_rotary_trajectory(n_steps=7)
    act = analyze_robot_actuator(RobotActuatorSpec())

    ok = bool(
        scale > 0.0
        and len(traj) == 7
        and act.output_peak_torque_nm > 0.0
        and act.peak_torque_density_nm_kg > 0.0
    )
    return BenchV18TaskResult(
        '87_line3_coupled_helpers_and_hero_v8',
        'Line 3 Coupled Workflows / Hero v8',
        ok,
        'Verified Hero Assembly v8 humanoid robot actuator torque-density, auto-sheet scale & SE(3) trajectory',
        {
            'sheet_scale': float(scale),
            'traj_steps': len(traj),
            'peak_torque_nm': round(float(act.output_peak_torque_nm), 2),
            'torque_density': round(float(act.peak_torque_density_nm_kg), 2),
        },
    )


def _task_88_line4_perf_suite_v3_all_7_pillars() -> BenchV18TaskResult:
    from kenforma.analysis.perf_suite_v3 import run_perf_suite_v3

    rep = run_perf_suite_v3(profile='ci_fast')
    all_live = all(e.used_live_module for e in rep.entries)
    ok = bool(rep.all_passed and len(rep.entries) == 7 and all_live)
    return BenchV18TaskResult(
        '88_line4_perf_suite_v3_all_7_pillars',
        'Performance Suite v3',
        ok,
        'Executed all 7 Track C v3 performance pillars (LOD, BVH, disk cache, weld, PCG, SDF, arena) live',
        {
            'pillars': len(rep.entries),
            'all_live': bool(all_live),
            'all_passed': bool(rep.all_passed),
        },
    )


def _task_89_line4_sdf_weld_arena_diskcache_lod_bvh_pcg(work_dir: Path) -> BenchV18TaskResult:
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

    node = SdfSubtract(SdfBox((0.0, 0.0, 0.0), (8.0, 8.0, 8.0)), SdfSphere((0.0, 0.0, 0.0), 5.0))
    sdf_mesh = extract_sdf_preview_mesh(node, (-12.0, -12.0, -12.0), (12.0, 12.0, 12.0), resolution=(14, 14, 14))
    welded = weld_mesh_vertices(sdf_mesh.vertices, sdf_mesh.indices, weld_tol_mm=1e-4)

    arena = MeshMemoryArena(
        vertex_capacity=max(256, welded.welded_vertex_count * 2),
        index_capacity=max(512, welded.indices.size * 2),
    )
    alloc = arena.allocate(welded.vertices, welded.normals, welded.indices)
    views = arena.get_views(alloc.alloc_id)

    disk = PersistentBRepDiskCache(work_dir / 'v18_disk_cache', max_bytes=4 * 1024 * 1024)
    key = compute_cache_key('bench_v18_sdf', {'verts': welded.welded_vertex_count})
    disk.put_mesh(key, views.positions, welded.indices, views.normals)
    loaded = disk.get_mesh(key)

    centers = np.array([[0.0, 0.0, 15.0], [0.0, 0.0, 200.0], [0.0, 0.0, 4000.0]], dtype=np.float32)
    radii = np.array([2.0, 2.0, 2.0], dtype=np.float32)
    lod = select_lod_levels_sse(centers, radii, camera_pos=(0.0, 0.0, 0.0))
    mgr = GpuResidencyManager(vram_budget_bytes=4096, max_upload_bytes_per_frame=2048)
    plan = mgr.plan_frame_uploads([StreamingUploadChunk('sdf_part', int(lod.lod_levels[0]), 1024, priority=10.0)])

    bvh = build_flat_bvh(centers - radii[:, None], centers + radii[:, None], leaf_size=2)
    hit = ray_pick_bvh(bvh, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
    planes = np.array(
        [[1, 0, 0, 5], [-1, 0, 0, 5], [0, 1, 0, 5], [0, -1, 0, 5], [0, 0, 1, -10], [0, 0, -1, 25]],
        dtype=np.float32,
    )
    boxed = box_select_bvh(bvh, planes).tolist()

    mat = SparseSymmetricMatrix(
        4,
        [0, 0, 1, 1, 2, 2, 3, 3, 1, 2],
        [0, 1, 0, 1, 2, 3, 2, 3, 2, 1],
        [10.0, 2.0, 2.0, 10.0, 10.0, 2.0, 2.0, 10.0, -1.0, -1.0],
    )
    pcg = solve_pcg(mat, np.ones(4), preconditioner='block_jacobi', block_size=2, tol=1e-8)

    ok = bool(
        loaded is not None
        and loaded.vertices.shape == welded.vertices.shape
        and len(plan.uploaded) == 1
        and hit is not None
        and hit.instance_id == 0
        and boxed == [0]
        and pcg.converged
    )
    return BenchV18TaskResult(
        '89_line4_sdf_weld_arena_diskcache_lod_bvh_pcg',
        'Line 4 Performance Pipeline',
        ok,
        'Chained SDF preview, vertex weld, SoA arena, zlib disk cache, SSE LOD, BVH ray/box pick & block-Jacobi PCG',
        {
            'welded_verts': int(welded.welded_vertex_count),
            'lod0': int(lod.lod_levels[0]),
            'bvh_hit': int(hit.instance_id) if hit is not None else -1,
            'pcg_iters': int(pcg.iterations),
        },
    )


def _task_90_live_cad_loop_4turn_agent_harness(work_dir: Path) -> BenchV18TaskResult:
    from kenforma.ai.live_cad_loop import CadLoopSpec, run_live_cad_loop

    rep = run_live_cad_loop(
        work_dir / 'live_cad_loop_v18',
        CadLoopSpec(part_name='BenchV18Bracket'),
        run_occ=False,
    )
    ok = bool(
        rep.all_passed
        and len(rep.turns) == 4
        and Path(rep.artifacts['kenforma']).exists()
        and Path(rep.artifacts['svg']).exists()
        and len(rep.canonical_sha256) == 64
    )
    return BenchV18TaskResult(
        '90_live_cad_loop_4turn_agent_harness',
        'Live CAD-Loop Harness',
        ok,
        'Executed 4-turn live CAD-loop agent harness (MCP -> DAG/TNP -> DFM/Tol/PLM -> .kenforma/SVG + SHA-256)',
        {
            'turns': len(rep.turns),
            'all_passed': bool(rep.all_passed),
            'sha256_prefix': rep.canonical_sha256[:12],
        },
    )


def run_autonomous_bench_v18(workspace_dir: str | Path) -> BenchV18SuiteResult:
    """Execute all 90 deterministic closed-loop multi-discipline engineering tasks."""
    from kenforma.mcp import KenformaMCPServer

    ws = Path(workspace_dir)
    ws.mkdir(parents=True, exist_ok=True)
    server = KenformaMCPServer(ws, allow_occ=False)

    v17 = run_autonomous_bench_v17(ws / 'v17_core')
    prior = tuple(
        BenchV18TaskResult(t.task_id, t.discipline, t.passed, t.summary, t.outputs) for t in v17.tasks
    )
    added = (
        _task_86_mcp_v25_jsonrpc_suite(server),
        _task_87_line3_coupled_helpers_and_hero_v8(),
        _task_88_line4_perf_suite_v3_all_7_pillars(),
        _task_89_line4_sdf_weld_arena_diskcache_lod_bvh_pcg(ws),
        _task_90_live_cad_loop_4turn_agent_harness(ws),
    )
    all_tasks = prior + added
    passed = sum(1 for t in all_tasks if t.passed)
    total = len(all_tasks)
    return BenchV18SuiteResult(
        tasks=all_tasks,
        passed_count=passed,
        total_count=total,
        pass_rate_pct=100.0 * passed / total,
    )
