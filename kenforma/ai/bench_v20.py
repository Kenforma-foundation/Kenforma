"""AI-Native Closed-Loop Autonomous Engineering Benchmark v20 (100-Task Milestone!).

Executes 100 deterministic pure-Python closed-loop tasks over ``KenformaMCPServer``
stdio JSON-RPC 2.0 and all shipped Kenforma CAD/CAE/CAM/Routing/Sheet-Metal/Sketch/
Kernel/Coupled-Workflow/Performance-v4/Multi-Agent-Replay engines (Sprints 1–120)
with zero OCC, PyQt6, OpenGL, or LLM imports and zero wall-clock timing checks.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

import numpy as np

from kenforma.ai.bench_v19 import run_autonomous_bench_v19

__all__ = [
    'BenchV20SuiteResult',
    'BenchV20TaskResult',
    'run_autonomous_bench_v20',
]


@dataclass(frozen=True)
class BenchV20TaskResult:
    """Result of one deterministic autonomous engineering benchmark v20 task."""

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
class BenchV20SuiteResult:
    """Aggregated 100-task autonomous engineering benchmark v20 milestone scorecard."""

    tasks: tuple[BenchV20TaskResult, ...]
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


def _task_96_mcp_v27_jsonrpc_suite(server: Any) -> BenchV20TaskResult:
    list_resp = server.handle_request({'jsonrpc': '2.0', 'id': 0, 'method': 'tools/list', 'params': {}})
    n_tools = len(list_resp['result']['tools'])
    nurbs = _mcp_call(server, 'kenforma_nurbs_class_a_eval', {'mode': 'surface', 'crown_mm': 12.0})
    pid = _mcp_call(
        server,
        'kenforma_pid_pipe_autoroute',
        {
            'runs': [{'line_id': 'L1', 'start_xyz_mm': [0, 0, 0], 'end_xyz_mm': [400, 0, 0]}],
            'obstacles': [{'obstacle_id': 'O1', 'min_xyz_mm': [150, -50, -50], 'max_xyz_mm': [250, 50, 50]}],
        },
    )
    eqs = _mcp_call(
        server,
        'kenforma_param_equations_eval',
        {
            'equations': [{'name': 'W', 'expression': '100'}, {'name': 'H', 'expression': 'W * 0.5 + 10'}],
            'overrides': {'W': 120.0},
        },
    )
    conf = _mcp_call(
        server,
        'kenforma_sketch_conflict_explain',
        {
            'jacobian': [[1.0, 0.0], [1.0, 0.0]],
            'residuals': [0.0, 2.0],
            'constraint_ids': ['C_len_10', 'C_len_12'],
        },
    )

    ok = bool(
        n_tools >= 164
        and float(nurbs.get('surface_area_mm2', 0.0)) > 2000.0
        and pid.get('all_clear') is True
        and float(eqs.get('values', {}).get('H', 0.0)) == 70.0
        and conf.get('n_conflicting_clusters') == 1
    )
    return BenchV20TaskResult(
        '96_mcp_v27_jsonrpc_suite',
        'MCP v27',
        ok,
        'Verified >=164 MCP tools and closed-loop NURBS Class-A, P&ID autoroute, param equations & conflict RPCs',
        {
            'n_tools': int(n_tools),
            'pid_elbows': int(pid.get('total_elbows', 0)),
            'eq_H': float(eqs.get('values', {}).get('H', 0.0)),
            'conflicts': int(conf.get('n_conflicting_clusters', 0)),
        },
    )


def _task_97_line3_coupled_helpers_and_hero_v9_turbofan(work_dir: Path) -> BenchV20TaskResult:
    from kenforma.export.step_stream_index import index_step_stream
    from kenforma.features.occ_hero_turbofan import analyze_hero_turbofan
    from kenforma.fem.coupled_structural_brep import compute_fillet_kt

    kt = compute_fillet_kt(2.0, 20.0)
    tf = analyze_hero_turbofan()
    stub = work_dir / 'hero_v9_stub.step'
    stub.write_text(
        "ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('AP242'));\nENDSEC;\nDATA;\n"
        "#1 = PRODUCT('P1','TurbofanV9','GearedCore',(#2));\nENDSEC;\nEND-ISO-10303-21;\n",
        encoding='utf-8',
    )
    sidx = index_step_stream(stub)

    ok = bool(
        kt >= 1.0
        and tf.bypass_ratio > 1.0
        and sidx.total_entities == 1
        and sidx.products[0].name == 'TurbofanV9'
    )
    return BenchV20TaskResult(
        '97_line3_coupled_helpers_and_hero_v9_turbofan',
        'Line 3 Coupled CAE / Hero v9 Turbofan',
        ok,
        'Verified Hero Assembly v9 Geared Turbofan bypass-ratio analysis, fillet Kt & streaming STEP indexer',
        {
            'fillet_kt': round(float(kt), 3),
            'bypass_ratio': round(float(tf.bypass_ratio), 2),
            'step_products': len(sidx.products),
        },
    )


def _task_98_line4_perf_suite_v4_all_7_pillars() -> BenchV20TaskResult:
    from kenforma.analysis.perf_suite_v4 import run_perf_suite_v4

    rep = run_perf_suite_v4(profile='ci_fast')
    all_live = all(e.used_live_module for e in rep.entries)
    ok = bool(rep.all_passed and len(rep.entries) == 7 and all_live)
    return BenchV20TaskResult(
        '98_line4_perf_suite_v4_all_7_pillars',
        'Performance Suite v4',
        ok,
        'Executed all 7 Track C v4 performance pillars (meshlets, SIMD sketch, async queue, quantizer, broadphase, HLR, STEP) live',
        {
            'pillars': len(rep.entries),
            'all_live': bool(all_live),
            'all_passed': bool(rep.all_passed),
        },
    )


def _task_99_line4_async_simd_meshlet_quant_broadphase_hlr() -> BenchV20TaskResult:
    from kenforma.assembly.spatial_hash_broadphase import (
        spatial_hash_broadphase,
        sweep_and_prune_broadphase,
    )
    from kenforma.drawing.hlr_visibility_cache import (
        BodyHlrSpec,
        HlrVisibilityCache,
        hash_body_descriptor,
    )
    from kenforma.gpu.mesh_quantizer import quantize_mesh
    from kenforma.gpu.meshlet_cluster_culler import cull_meshlet_clusters, decompose_meshlets
    from kenforma.part.async_rebuild_scheduler import AsyncRebuildScheduler, JobCancelToken
    from kenforma.solver.vectorized_sketch_batch import VectorizedSketchBatch, evaluate_sketch_batch

    sched = AsyncRebuildScheduler(max_workers=2)

    def _run_batch(tok: JobCancelToken) -> float:
        tok.check()
        p1 = np.arange(49, dtype=np.int32)
        p2 = np.arange(1, 50, dtype=np.int32)
        batch = VectorizedSketchBatch(
            n_points=50,
            fix_x_p=np.array([0], dtype=np.int32),
            fix_x_val=np.array([0.0]),
            fix_y_p=np.array([0], dtype=np.int32),
            fix_y_val=np.array([0.0]),
            horiz_p1=p1,
            horiz_p2=p2,
            dist_p1=p1,
            dist_p2=p2,
            dist_val=np.full(49, 5.0),
        )
        pts = np.column_stack((np.arange(50, dtype=np.float64) * 5.0, np.zeros(50)))
        return evaluate_sketch_batch(batch, pts).max_error

    sched.submit('doc_v20', 1, _run_batch)
    sched.submit('doc_v20', 2, _run_batch)
    jobs = sched.drain_all()

    xs = np.linspace(-10.0, 10.0, 9, dtype=np.float32)
    gx, gy = np.meshgrid(xs, xs, indexing='ij')
    verts = np.stack((gx, gy, np.zeros_like(gx)), axis=-1).reshape(-1, 3)
    tris = []
    for i in range(8):
        for j in range(8):
            a = i * 9 + j
            tris.append([a, a + 9, a + 10])
            tris.append([a, a + 10, a + 1])
    idx = np.asarray(tris, dtype=np.int32)
    clusters = decompose_meshlets(verts, idx, max_tris_per_meshlet=64)
    cull = cull_meshlet_clusters(clusters, (0.0, 0.0, -100.0), max_sse_px=5.0)

    normals = np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float32), (verts.shape[0], 1))
    qm = quantize_mesh(verts, normals, idx.astype(np.uint32), normal_bits=16)

    bmin = np.array([[0, 0, 0], [1, 0, 0], [20, 0, 0]], dtype=np.float32)
    bmax = bmin + 2.0
    bp_hash = spatial_hash_broadphase(bmin, bmax).pairs.tolist()
    bp_sap = sweep_and_prune_broadphase(bmin, bmax).pairs.tolist()

    hlr_cache = HlrVisibilityCache(max_entries=32)

    def _proj(_spec: BodyHlrSpec, _dir: tuple[float, float, float]) -> tuple[tuple[float, float, float, float], ...]:
        return ((0.0, 0.0, 1.0, 1.0),)

    specs = [BodyHlrSpec(f'B{i}', hash_body_descriptor(f'B{i}', {'r': i})) for i in range(4)]
    hlr_cache.project_assembly_view(specs, (0.0, 0.0, 1.0), _proj)
    r2 = hlr_cache.project_assembly_view(specs, (0.0, 0.0, 1.0), _proj)

    ok = bool(
        len(jobs) == 1
        and abs(float(jobs[0].value)) < 1e-12
        and cull.culled_normal_cone == clusters.meshlet_count
        and qm.vertex_compression_ratio > 3.0
        and qm.max_position_error_mm < 0.01
        and bp_hash == [[0, 1]]
        and bp_sap == [[0, 1]]
        and r2.hit_rate == 1.0
    )
    return BenchV20TaskResult(
        '99_line4_async_simd_meshlet_quant_broadphase_hlr',
        'Line 4 Performance v4 Pipeline',
        ok,
        'Chained async rebuild coalescing, SIMD sketch batch, meshlet cull, 16-bit quantizer, broadphase & HLR cache',
        {
            'meshlets': int(clusters.meshlet_count),
            'quant_ratio': round(float(qm.vertex_compression_ratio), 2),
            'hlr_hit_rate': float(r2.hit_rate),
        },
    )


def _task_100_multi_agent_cad_session_replay_determinism() -> BenchV20TaskResult:
    from kenforma.ai.cad_session_replay import (
        AgentSessionBranch,
        merge_session_logs,
        parse_events_jsonl,
        replay_session,
        serialize_events_jsonl,
        verify_replay_determinism,
    )

    a1 = AgentSessionBranch('cad-architect')
    a2 = AgentSessionBranch('bugfix-4217')
    e1 = a1.record('add_feature', 'BasePad', {'kind': 'extrude', 'params': {'depth_mm': 10.0}})
    a1.record('add_tag', 'BasePad', {'tag': 'primary'})
    a2.sync_clock(e1.lamport_ts)
    a2.record('set_param', 'BasePad', {'name': 'depth_mm', 'value': 12.0})
    a2.record('add_feature', 'EdgeFillet', {'kind': 'fillet', 'params': {'radius_mm': 2.0}})

    merged = merge_session_logs(a1.events, a2.events)
    rep = replay_session(merged)
    det = verify_replay_determinism(merged, n_shuffles=8, seed=120)
    rt = replay_session(parse_events_jsonl(serialize_events_jsonl(merged)))

    ok = bool(
        rep.event_count == len(merged)
        and rep.features['BasePad'].params['depth_mm'] == 12.0
        and det.deterministic
        and det.runs_verified == 9
        and rt.state_sha256 == rep.state_sha256
    )
    return BenchV20TaskResult(
        '100_multi_agent_cad_session_replay_determinism',
        'Multi-Agent Session Replay (100-Task Milestone)',
        ok,
        'Verified Lamport-clock multi-agent CAD session merge, 8-shuffle replay determinism & JSONL SHA-256 identity',
        {
            'events': int(rep.event_count),
            'runs_verified': int(det.runs_verified),
            'sha256_prefix': rep.state_sha256[:12],
        },
    )


def run_autonomous_bench_v20(workspace_dir: str | Path) -> BenchV20SuiteResult:
    """Execute all 100 deterministic closed-loop multi-discipline engineering tasks."""
    from kenforma.mcp import KenformaMCPServer

    ws = Path(workspace_dir)
    ws.mkdir(parents=True, exist_ok=True)
    server = KenformaMCPServer(ws, allow_occ=False)

    v19 = run_autonomous_bench_v19(ws / 'v19_core')
    prior = tuple(
        BenchV20TaskResult(t.task_id, t.discipline, t.passed, t.summary, t.outputs) for t in v19.tasks
    )
    added = (
        _task_96_mcp_v27_jsonrpc_suite(server),
        _task_97_line3_coupled_helpers_and_hero_v9_turbofan(ws),
        _task_98_line4_perf_suite_v4_all_7_pillars(),
        _task_99_line4_async_simd_meshlet_quant_broadphase_hlr(),
        _task_100_multi_agent_cad_session_replay_determinism(),
    )
    all_tasks = prior + added
    passed = sum(1 for t in all_tasks if t.passed)
    total = len(all_tasks)
    return BenchV20SuiteResult(
        tasks=all_tasks,
        passed_count=passed,
        total_count=total,
        pass_rate_pct=100.0 * passed / total,
    )
