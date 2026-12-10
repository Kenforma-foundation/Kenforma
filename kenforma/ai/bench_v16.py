"""AI-Native Closed-Loop Autonomous Engineering Benchmark v16 (80 Multi-Discipline Tasks).

Executes 80 deterministic pure-Python closed-loop tasks over ``KenformaMCPServer``
stdio JSON-RPC 2.0 and all shipped Kenforma CAD/CAE/CAM/Routing/Sheet-Metal/Sketch/
Kernel/Performance/PLM/Export engines (Sprints 1–99) with zero OCC, PyQt6, OpenGL,
or LLM imports and zero wall-clock timing checks.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

import numpy as np

from kenforma.ai.bench_v15 import run_autonomous_bench_v15

__all__ = [
    'BenchV16SuiteResult',
    'BenchV16TaskResult',
    'run_autonomous_bench_v16',
]


@dataclass(frozen=True)
class BenchV16TaskResult:
    """Result of one deterministic autonomous engineering benchmark v16 task."""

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
class BenchV16SuiteResult:
    """Aggregated 80-task autonomous engineering benchmark v16 scorecard."""

    tasks: tuple[BenchV16TaskResult, ...]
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


def _task_76_mcp_v23_jsonrpc_suite(server: Any) -> BenchV16TaskResult:
    list_resp = server.handle_request({'jsonrpc': '2.0', 'id': 0, 'method': 'tools/list', 'params': {}})
    n_tools = len(list_resp['result']['tools'])
    uf = _mcp_call(
        server,
        'kenforma_sm_unfold_fold_roundtrip',
        {'flat_cuts': [{'cut_id': 'C1', 'u_min_mm': 60.0, 'u_max_mm': 76.0, 'v_min_mm': 25.0, 'v_max_mm': 55.0}]},
    )
    heal = _mcp_call(server, 'kenforma_boolean_healing_plan', {'unify_same_domain': True})
    bridge = _mcp_call(
        server,
        'kenforma_geom_engine_bridge',
        {'volume_mm3': 200_000.0, 'surface_area_mm2': 28_000.0, 'mass_kg': 0.54},
    )
    lm = _mcp_call(
        server,
        'kenforma_sparse_lm_sketch_solve',
        {
            'initial_positions': [[0.1, -0.1], [9.5, 0.3]],
            'constraints': [
                {'kind': 'fix_x', 'p1': 0, 'value': 0.0},
                {'kind': 'fix_y', 'p1': 0, 'value': 0.0},
                {'kind': 'horizontal', 'p1': 0, 'p2': 1},
                {'kind': 'distance', 'p1': 0, 'p2': 1, 'value': 10.0},
            ],
        },
    )
    ok = bool(
        n_tools >= 140
        and uf.get('n_cuts_crossing_bend') == 1
        and heal.get('n_fuzzy_steps', 0) >= 4
        and float(bridge.get('lca_cradle_to_gate_kgco2e', 0.0)) > 0.0
        and lm.get('converged') is True
    )
    return BenchV16TaskResult(
        '76_mcp_v23_jsonrpc_suite',
        'MCP v23',
        ok,
        'Verified >=140 MCP tools and closed-loop unfold-fold, boolean healing, geom bridge & sparse LM RPCs',
        {
            'n_tools': int(n_tools),
            'heal_steps': int(heal.get('n_fuzzy_steps', 0)),
            'bridge_lca': round(float(bridge.get('lca_cradle_to_gate_kgco2e', 0.0)), 2),
            'lm_converged': bool(lm.get('converged', False)),
        },
    )


def _task_77_track_b_kernel_tnp_multibody_pmi() -> BenchV16TaskResult:
    from kenforma.export._step.kernel_ops import validate_boolean_op
    from kenforma.export.mbd_pmi_roundtrip import (
        MBDAnnotationSet,
        PMIAnnotation3D,
        inject_pmi_into_step_text,
        verify_pmi_roundtrip,
    )
    from kenforma.features.multiguide_loft_sweep import evaluate_twist_deg
    from kenforma.geometry.tnp_fuzz_harness import TNPFuzzConfig, generate_tnp_mutations

    op_ok = validate_boolean_op('fuse') == 'fuse'
    twist_mid = evaluate_twist_deg(0.5, 90.0, 'linear')
    mutations = generate_tnp_mutations(TNPFuzzConfig(seed=42, n_mutations=4))

    pmi_set = MBDAnnotationSet(
        part_name='BenchV16Bracket',
        revision='B',
        annotations=(
            PMIAnnotation3D('PMI-1', 'gdt', 'Pad.top', 'flatness', 0.05, 'mm'),
            PMIAnnotation3D('PMI-2', 'dimension', 'Bore.wall', 'diameter', 12.0, 'mm', ('A',), 'MMC'),
        ),
    )
    stub_step = 'ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n'
    injected, n_injected = inject_pmi_into_step_text(stub_step, pmi_set)
    rt = verify_pmi_roundtrip(pmi_set, injected)

    ok = bool(
        op_ok
        and abs(twist_mid - 45.0) < 1e-9
        and len(mutations) == 4
        and int(n_injected) >= 2
        and rt.passed
        and rt.parsed_count == 2
    )
    return BenchV16TaskResult(
        '77_track_b_kernel_tnp_multibody_pmi',
        'Kernel Hardening / MBD-PMI',
        ok,
        'Verified kernel_ops, multiguide twist law, TNP fuzzer mutations & STEP AP242 MBD/PMI round-trip (zero OCC)',
        {
            'twist_mid_deg': float(twist_mid),
            'tnp_mutations': len(mutations),
            'pmi_parsed': int(rt.parsed_count),
        },
    )


def _task_78_track_c_perf_suite_v2_all_pillars() -> BenchV16TaskResult:
    from kenforma.analysis.perf_suite_v2 import run_perf_suite_v2

    rep = run_perf_suite_v2(profile='ci_fast')
    all_live = all(e.used_live_module for e in rep.entries)
    ok = bool(rep.all_passed and len(rep.entries) == 5 and all_live)
    return BenchV16TaskResult(
        '78_track_c_perf_suite_v2_all_pillars',
        'Performance Suite v2',
        ok,
        'Executed all 5 Track C performance pillars (Hi-Z/MDI, tess cache, sparse LM, sparse SE3, parallel HLR) live',
        {
            'pillars': len(rep.entries),
            'all_live': bool(all_live),
            'all_passed': bool(rep.all_passed),
        },
    )


def _task_79_track_c_subdag_tess_hiz_hlr_chain() -> BenchV16TaskResult:
    from kenforma.assembly.sparse_se3_solver import MateConstraintSE3, SE3Pose, solve_sparse_se3_mates
    from kenforma.drawing.parallel_hlr import (
        ProjectionViewSpec,
        project_mesh_draft_view,
        project_views_parallel,
    )
    from kenforma.export._step.dag_parallel_eval import DagMemoCache, DagNode, evaluate_dag_parallel
    from kenforma.geometry.incremental_tess_cache import (
        FaceMeshBuffer,
        FaceTessSpec,
        IncrementalTessCache,
    )
    from kenforma.gpu.hiz_mdi_culler import (
        MeshDrawTemplate,
        build_hiz_pyramid,
        cull_and_compact_instances,
    )
    from kenforma.solver.sparse_lm_solver import SketchConstraint2D, solve_sparse_sketch_lm

    def _run_sketch(_deps: dict[str, Any]) -> np.ndarray:
        pts = np.array([[0.0, 0.0], [10.2, 0.2]], dtype=np.float64)
        cons = [
            SketchConstraint2D('fix_x', 0, value=0.0),
            SketchConstraint2D('fix_y', 0, value=0.0),
            SketchConstraint2D('horizontal', 0, 1),
            SketchConstraint2D('distance', 0, 1, value=10.0),
        ]
        res = solve_sparse_sketch_lm(pts, cons)
        assert res.converged
        return res.positions

    def _run_mates(_deps: dict[str, Any]) -> list[SE3Pose]:
        poses = [SE3Pose.identity(), SE3Pose(np.eye(3), np.array([11.5, 0.3, 0.0]))]
        mates = [
            MateConstraintSE3('ground', 0, p1=(0.0, 0.0, 0.0)),
            MateConstraintSE3('coincident_point', 0, 1, p1=(10.0, 0.0, 0.0), p2=(0.0, 0.0, 0.0)),
        ]
        res = solve_sparse_se3_mates(poses, mates)
        assert res.converged
        return res.poses

    def _join(deps: dict[str, Any]) -> float:
        return float(deps['Sk'][1, 0]) + float(deps['Mt'][1].translation[0])

    dag = evaluate_dag_parallel(
        [
            DagNode('Sk', 'sketch', (), {'w': 10.0}, _run_sketch),
            DagNode('Mt', 'assembly', (), {'dx': 10.0}, _run_mates),
            DagNode('Join', 'combine', ('Sk', 'Mt'), {}, _join),
        ],
        cache=DagMemoCache(),
        max_workers=2,
    )

    tess_cache = IncrementalTessCache(max_entries=32)

    def _tess_face(spec: FaceTessSpec, chash: str) -> FaceMeshBuffer:
        z = float(spec.geometry_signature['z'])
        v = np.array([[0, 0, z], [1, 0, z], [1, 1, z], [0, 1, z]], dtype=np.float32)
        idx = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.uint32)
        n = np.tile(np.array([[0, 0, 1]], dtype=np.float32), (4, 1))
        return FaceMeshBuffer(spec.face_id, chash, v, idx, n)

    specs = [FaceTessSpec(f'F{i}', 'plane', {'z': float(i)}) for i in range(4)]
    tess_cache.rebuild_mesh(specs, _tess_face)
    m2 = tess_cache.rebuild_mesh(specs, _tess_face)

    vp = np.eye(4, dtype=np.float32)
    vp[0, 0] = 0.2
    vp[1, 1] = 0.2
    vp[2, 2] = 0.1
    cull = cull_and_compact_instances(
        m2.vertices,
        np.full((m2.vertices.shape[0],), 0.2, dtype=np.float32),
        np.zeros((m2.vertices.shape[0],), dtype=np.int32),
        {0: MeshDrawTemplate(0, int(m2.indices.size))},
        vp,
        hiz_pyramid=build_hiz_pyramid(np.full((16, 16), 0.9, dtype=np.float32)),
    )

    verts = np.array(
        [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]],
        dtype=np.float64,
    )
    tris = np.array(
        [[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4], [2, 3, 7], [2, 7, 6], [0, 4, 7], [0, 7, 3], [1, 2, 6], [1, 6, 5]],
        dtype=np.int32,
    )

    def _proj(vs: ProjectionViewSpec) -> Any:
        return project_mesh_draft_view(verts, tris, vs)

    hlr = project_views_parallel(
        [ProjectionViewSpec('Front', (0.0, 0.0, 1.0)), ProjectionViewSpec('Iso', (1.0, 1.0, 1.0))],
        _proj,
        max_workers=2,
    )

    ok = bool(
        abs(float(dag.results['Join'].value) - 20.0) < 1e-4
        and m2.hit_rate == 1.0
        and cull.hiz_survivors > 0
        and hlr.total_edges == 13
    )
    return BenchV16TaskResult(
        '79_track_c_subdag_tess_hiz_hlr_chain',
        'Track C Pipeline',
        ok,
        'Chained Sub-DAG parallel eval, incremental tessellation cache (100% hit), GPU Hi-Z/MDI & parallel HLR',
        {
            'dag_join': round(float(dag.results['Join'].value), 4),
            'tess_hit_rate': float(m2.hit_rate),
            'hiz_survivors': int(cull.hiz_survivors),
            'hlr_edges': int(hlr.total_edges),
        },
    )


def _task_80_canonical_engine_registry_audit() -> BenchV16TaskResult:
    from kenforma.analysis.canonical_registry import (
        CANONICAL_REGISTRY,
        load_engine_callable,
        resolve_engine,
    )

    audit = CANONICAL_REGISTRY.audit_registry()
    lca_alias = resolve_engine('lca').canonical_name
    legacy_lca = resolve_engine('kenforma.plm.embodied_carbon_lca').canonical_name
    rotor_fn = load_engine_callable('rotordynamics')
    catalog = CANONICAL_REGISTRY.to_catalog_dict()

    ok = bool(
        audit['ok'] is True
        and audit['total_engines'] >= 28
        and lca_alias == 'lifecycle_lca'
        and legacy_lca == 'lifecycle_lca'
        and callable(rotor_fn)
        and catalog['total_engines'] == audit['total_engines']
    )
    return BenchV16TaskResult(
        '80_canonical_engine_registry_audit',
        'Canonical Registry',
        ok,
        'Audited Canonical Engineering Engine Registry (>=28 engines), alias/legacy dedup & callable loading',
        {
            'total_engines': int(audit['total_engines']),
            'resolved': int(audit['resolved']),
            'rotor_callable': rotor_fn.__name__,
        },
    )


def run_autonomous_bench_v16(workspace_dir: str | Path) -> BenchV16SuiteResult:
    """Execute all 80 deterministic closed-loop multi-discipline engineering tasks."""
    from kenforma.mcp import KenformaMCPServer

    ws = Path(workspace_dir)
    ws.mkdir(parents=True, exist_ok=True)
    server = KenformaMCPServer(ws, allow_occ=False)

    v15 = run_autonomous_bench_v15(ws / 'v15_core')
    prior = tuple(
        BenchV16TaskResult(t.task_id, t.discipline, t.passed, t.summary, t.outputs) for t in v15.tasks
    )
    added = (
        _task_76_mcp_v23_jsonrpc_suite(server),
        _task_77_track_b_kernel_tnp_multibody_pmi(),
        _task_78_track_c_perf_suite_v2_all_pillars(),
        _task_79_track_c_subdag_tess_hiz_hlr_chain(),
        _task_80_canonical_engine_registry_audit(),
    )
    all_tasks = prior + added
    passed = sum(1 for t in all_tasks if t.passed)
    total = len(all_tasks)
    return BenchV16SuiteResult(
        tasks=all_tasks,
        passed_count=passed,
        total_count=total,
        pass_rate_pct=100.0 * passed / total,
    )
