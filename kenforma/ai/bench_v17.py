"""AI-Native Closed-Loop Autonomous Engineering Benchmark v17 (85 Multi-Discipline Tasks).

Executes 85 deterministic pure-Python closed-loop tasks over ``KenformaMCPServer``
stdio JSON-RPC 2.0 and all shipped Kenforma CAD/CAE/CAM/Routing/Sheet-Metal/Sketch/
Kernel/Performance/PLM/Export engines (Sprints 1–108) with zero OCC, PyQt6, OpenGL,
or LLM imports and zero wall-clock timing checks.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from kenforma.ai.bench_v16 import run_autonomous_bench_v16

__all__ = [
    'BenchV17SuiteResult',
    'BenchV17TaskResult',
    'run_autonomous_bench_v17',
]


@dataclass(frozen=True)
class BenchV17TaskResult:
    """Result of one deterministic autonomous engineering benchmark v17 task."""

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
class BenchV17SuiteResult:
    """Aggregated 85-task autonomous engineering benchmark v17 scorecard."""

    tasks: tuple[BenchV17TaskResult, ...]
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


def _task_81_mcp_v24_jsonrpc_suite(server: Any) -> BenchV17TaskResult:
    list_resp = server.handle_request({'jsonrpc': '2.0', 'id': 0, 'method': 'tools/list', 'params': {}})
    n_tools = len(list_resp['result']['tools'])
    ps = _mcp_call(
        server,
        'kenforma_parasolid_xt_bridge',
        {
            'bodies': [
                {'name': 'Base', 'primitive': 'BOX', 'params_mm': [50.0, 40.0, 10.0]},
                {'name': 'Boss', 'primitive': 'CYLINDER', 'params_mm': [10.0, 20.0]},
            ],
        },
    )
    route = _mcp_call(
        server,
        'kenforma_route_assembly_bom',
        {
            'assembly_name': 'CoolantLoopV17',
            'branches': [
                {
                    'branch_id': 'Main',
                    'waypoints_mm': [[0.0, 0.0, 0.0], [1000.0, 0.0, 0.0], [1000.0, 800.0, 0.0]],
                },
            ],
        },
    )
    cav = _mcp_call(
        server,
        'kenforma_intersect_cavity_spec',
        {'enclosure_kind': 'box', 'outer_dims_mm': [100.0, 80.0, 60.0], 'wall_thickness_mm': 5.0},
    )
    cull = _mcp_call(
        server,
        'kenforma_gpu_hiz_mdi_cull',
        {
            'centers': [[0.0, 0.0, 0.0], [0.2, 0.1, 0.0], [50.0, 50.0, 0.0]],
            'radii': [0.1, 0.1, 0.1],
            'mesh_ids': [0, 0, 1],
        },
    )
    ok = bool(
        n_tools >= 146
        and ps.get('n_bodies') == 2
        and route.get('clash_free') is True
        and float(cav.get('cavity_volume_mm3', 0.0)) > 300_000.0
        and cull.get('frustum_survivors') == 2
    )
    return BenchV17TaskResult(
        '81_mcp_v24_jsonrpc_suite',
        'MCP v24',
        ok,
        'Verified >=146 MCP tools and closed-loop Parasolid, route BOM, cavity & GPU Hi-Z/MDI RPCs',
        {
            'n_tools': int(n_tools),
            'ps_bodies': int(ps.get('n_bodies', 0)),
            'route_len_mm': round(float(route.get('total_pipe_length_mm', 0.0)), 1),
            'cull_survivors': int(cull.get('frustum_survivors', 0)),
        },
    )


def _task_82_parity_boundary_wrap_pattern_surface() -> BenchV17TaskResult:
    from kenforma.features.boundary_cut_surface import (
        BoundarySurfaceSpec,
        evaluate_coons_boundary_surface,
    )
    from kenforma.features.featureworks_meshbrep import (
        HeightmapTextureSpec,
        generate_heightmap_texture,
    )
    from kenforma.features.pattern_vary_sketch import (
        LinearPatternVarySpec,
        evaluate_linear_vary_pattern,
    )
    from kenforma.features.surface_controls_suite import flatten_developable_surface
    from kenforma.features.wrap_scribe import WrapFeatureSpec, project_wrap_contour

    coons = evaluate_coons_boundary_surface(BoundarySurfaceSpec())
    wrap = project_wrap_contour(WrapFeatureSpec())
    pat = evaluate_linear_vary_pattern(LinearPatternVarySpec())
    flat = flatten_developable_surface('cylinder')
    hmap = generate_heightmap_texture(HeightmapTextureSpec())

    ok = bool(
        coons.surface_area_mm2 > 5000.0
        and wrap.projected_area_mm2 > 100.0
        and pat.active_count == 8
        and flat.area_flat_mm2 > 1000.0
        and hmap.peak_to_valley_mm > 0.0
    )
    return BenchV17TaskResult(
        '82_parity_boundary_wrap_pattern_surface',
        'Line 1 Parity (Surfaces/Patterns)',
        ok,
        'Chained Coons boundary surface, wrap scribe projection, vary-sketch pattern, UV flatten & 3D heightmap',
        {
            'coons_area_mm2': round(float(coons.surface_area_mm2), 1),
            'wrap_span_deg': round(float(wrap.angular_span_deg), 2),
            'pat_active': int(pat.active_count),
            'flat_area_mm2': round(float(flat.area_flat_mm2), 1),
        },
    )


def _task_83_parity_display_freeze_sketch3d() -> BenchV17TaskResult:
    from kenforma.part.display_state_engine import DisplayStateEngine, VisualOverride
    from kenforma.part.freeze_ghosting import FreezeGhostingManager
    from kenforma.sketch3d.sketch_workflow_parity import evaluate_3d_relation, insert_jog_line

    dse = DisplayStateEngine()
    dse.create_state('Inspection')
    dse.set_body_override('Housing', VisualOverride(rgba=(0.2, 0.6, 0.9, 0.5), display_mode='shaded'), state_name='Inspection')
    dse.activate('Inspection')
    reloaded_dse = DisplayStateEngine.from_json(dse.to_json())
    gltf_mats = reloaded_dse.export_gltf_materials()

    fgm = FreezeGhostingManager()
    feats = ['Sketch1', 'Pad1', 'Hole1', 'Fillet1']
    params = {f: {'v': 1} for f in feats}
    fgm.freeze(feats, 'Pad1', params, ())
    plan = fgm.plan_rebuild(feats, params)

    jog_pts = insert_jog_line((0.0, 0.0), (100.0, 0.0), jog_offset_mm=10.0)
    rel3d = evaluate_3d_relation('on_plane', [(0.0, 0.0, 0.0), (10.0, 5.0, 0.0)])

    ok = bool(
        reloaded_dse.active_name == 'Inspection'
        and len(gltf_mats) >= 1
        and list(plan.frozen_skipped) == ['Sketch1', 'Pad1']
        and list(plan.active_to_rebuild) == ['Hole1', 'Fillet1']
        and len(jog_pts) == 6
        and rel3d.satisfied
    )
    return BenchV17TaskResult(
        '83_parity_display_freeze_sketch3d',
        'Line 1 Parity (Display/Freeze/3D Sketch)',
        ok,
        'Chained DisplayStateEngine glTF export, FreezeGhostingManager rebuild plan, jog_line & 3D sketch relations',
        {
            'active_state': reloaded_dse.active_name,
            'frozen_skipped': len(plan.frozen_skipped),
            'jog_points': len(jog_pts),
            'rel3d_ok': bool(rel3d.satisfied),
        },
    )


def _task_84_kernel_eval_specs_tnp_invariants() -> BenchV17TaskResult:
    from kenforma.export._step.eval_booleans import BooleanEvalConfig, normalize_boolean_op
    from kenforma.geometry.brep_invariants_v2 import (
        compute_euler_characteristic,
        estimate_genus_from_euler,
    )
    from kenforma.geometry.step_import_healer import StepHealConfig
    from kenforma.geometry.tnp_unified_graph import FaceGeomSignature, UnifiedTNPGraph

    BooleanEvalConfig().validate()
    StepHealConfig().validate()
    op_canon = normalize_boolean_op('union')

    g = UnifiedTNPGraph()
    g.register_face('Pad', 'top', signature=FaceGeomSignature(1000.0, (10.0, 10.0, 5.0), (0.0, 0.0, 1.0), 'plane'))
    g.bind_drawing_ref('Pad.top', 'D1', 'A1')
    g.record_history_step(
        'Cut',
        modified_map={
            'Pad.top': [
                ('top_a', FaceGeomSignature(450.0, (5.0, 10.0, 5.0), (0.0, 0.0, 1.0), 'plane')),
                ('top_b', FaceGeomSignature(450.0, (15.0, 10.0, 5.0), (0.0, 0.0, 1.0), 'plane')),
            ]
        },
    )
    res_list = g.resolve_drawing_bindings('D1')
    chi = compute_euler_characteristic(8, 12, 6)
    genus = estimate_genus_from_euler(chi, 1)

    ok = bool(
        op_canon == 'fuse'
        and len(res_list) == 1
        and res_list[0].resolution_layer == 'history_descendant'
        and len(res_list[0].active_face_ids) == 2
        and chi == 2
        and genus == 0
    )
    return BenchV17TaskResult(
        '84_kernel_eval_specs_tnp_invariants',
        'Line 2 Kernel (TNP/Healer/Invariants)',
        ok,
        'Verified eval_booleans config, Two-Layer UnifiedTNPGraph drawing resolution, StepHealConfig & Euler-Poincare',
        {
            'canon_op': op_canon,
            'tnp_active': len(res_list[0].active_face_ids),
            'euler_chi': int(chi),
            'genus': int(genus),
        },
    )


def _task_85_kernel_feature_dag_and_aidl_ir() -> BenchV17TaskResult:
    from kenforma.part.feature_dag import FeatureDAG
    from kenforma.solver.aidl_ir import (
        AidlConstraint,
        AidlEntity,
        AidlGraph,
        AidlParameter,
        deserialize_aidl_json,
        normalize_aidl_graph,
        serialize_aidl_json,
    )

    dag = FeatureDAG()
    dag.add_feature('Sk1', 'sketch', params={'w': 50.0})
    dag.add_feature('Pad1', 'extrude', parents=('Sk1',), params={'d': 12.0})
    dag.add_feature('Hole1', 'hole', parents=('Pad1',), params={'r': 4.0})
    for f in ('Sk1', 'Pad1', 'Hole1'):
        dag.mark_clean(f)
    dirty = dag.update_params('Pad1', {'d': 16.0})
    dag.rollback_to('Pad1')
    active_rb = dag.topological_rebuild_plan(dirty_only=True)

    g = AidlGraph(
        graph_id='bench_v17_ir',
        parameters=(AidlParameter('w', 50.0, 'mm', 5.0, 200.0),),
        entities=(
            AidlEntity('P0', 'point', (0.0, 0.0)),
            AidlEntity('P1', 'point', (50.0, 0.0)),
        ),
        constraints=(
            AidlConstraint('C1', 'distance', ('P0', 'P1'), target_param='w'),
            AidlConstraint('C2', 'distance', ('P1', 'P0'), target_param='w'),
        ),
    )
    norm = normalize_aidl_graph(g)
    rt = normalize_aidl_graph(deserialize_aidl_json(serialize_aidl_json(norm.graph)))

    ok = bool(
        dirty == ['Pad1', 'Hole1']
        and active_rb == ['Pad1']
        and norm.duplicates_removed == 1
        and rt.canonical_sha256 == norm.canonical_sha256
    )
    return BenchV17TaskResult(
        '85_kernel_feature_dag_and_aidl_ir',
        'Line 2 Kernel (FeatureDAG / AIDL IR)',
        ok,
        'Verified FeatureDAG dirty-subtree invalidation + rollback and AIDL IR symmetric dedup + SHA-256 round-trip',
        {
            'dirty_count': len(dirty),
            'aidl_deduped': int(norm.duplicates_removed),
            'aidl_sha_prefix': norm.canonical_sha256[:12],
        },
    )


def run_autonomous_bench_v17(workspace_dir: str | Path) -> BenchV17SuiteResult:
    """Execute all 85 deterministic closed-loop multi-discipline engineering tasks."""
    from kenforma.mcp import KenformaMCPServer

    ws = Path(workspace_dir)
    ws.mkdir(parents=True, exist_ok=True)
    server = KenformaMCPServer(ws, allow_occ=False)

    v16 = run_autonomous_bench_v16(ws / 'v16_core')
    prior = tuple(
        BenchV17TaskResult(t.task_id, t.discipline, t.passed, t.summary, t.outputs) for t in v16.tasks
    )
    added = (
        _task_81_mcp_v24_jsonrpc_suite(server),
        _task_82_parity_boundary_wrap_pattern_surface(),
        _task_83_parity_display_freeze_sketch3d(),
        _task_84_kernel_eval_specs_tnp_invariants(),
        _task_85_kernel_feature_dag_and_aidl_ir(),
    )
    all_tasks = prior + added
    passed = sum(1 for t in all_tasks if t.passed)
    total = len(all_tasks)
    return BenchV17SuiteResult(
        tasks=all_tasks,
        passed_count=passed,
        total_count=total,
        pass_rate_pct=100.0 * passed / total,
    )
