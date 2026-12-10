"""AI-Native Closed-Loop Autonomous Engineering Benchmark v19 (95 Multi-Discipline Tasks).

Executes 95 deterministic pure-Python closed-loop tasks over ``KenformaMCPServer``
stdio JSON-RPC 2.0 and all shipped Kenforma CAD/CAE/CAM/Routing/Sheet-Metal/Sketch/
Kernel/Coupled-Workflow/Performance-v4/Live-CAD-Loop engines (Sprints 1–118) with
zero OCC, PyQt6, OpenGL, or LLM imports and zero wall-clock timing checks.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

import numpy as np

from kenforma.ai.bench_v18 import run_autonomous_bench_v18

__all__ = [
    'BenchV19SuiteResult',
    'BenchV19TaskResult',
    'run_autonomous_bench_v19',
]


@dataclass(frozen=True)
class BenchV19TaskResult:
    """Result of one deterministic autonomous engineering benchmark v19 task."""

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
class BenchV19SuiteResult:
    """Aggregated 95-task autonomous engineering benchmark v19 scorecard."""

    tasks: tuple[BenchV19TaskResult, ...]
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


def _task_91_mcp_v26_jsonrpc_suite(server: Any) -> BenchV19TaskResult:
    list_resp = server.handle_request({'jsonrpc': '2.0', 'id': 0, 'method': 'tools/list', 'params': {}})
    n_tools = len(list_resp['result']['tools'])
    coons = _mcp_call(
        server,
        'kenforma_boundary_surface_coons',
        {'span_u_mm': 100.0, 'span_v_mm': 80.0, 'crown_height_mm': 16.0, 'd2_continuity': 'G2'},
    )
    bvh = _mcp_call(
        server,
        'kenforma_gpu_bvh_ray_pick',
        {
            'aabb_min': [[-1.0, -1.0, 4.0], [-1.0, -1.0, 14.0]],
            'aabb_max': [[1.0, 1.0, 6.0], [1.0, 1.0, 16.0]],
            'ray_origin': [0.0, 0.0, 0.0],
            'ray_dir': [0.0, 0.0, 1.0],
        },
    )
    pcg = _mcp_call(
        server,
        'kenforma_block_pcg_solve',
        {
            'n': 3,
            'rows': [0, 1, 2, 0, 1],
            'cols': [0, 1, 2, 1, 0],
            'vals': [4.0, 4.0, 4.0, -1.0, -1.0],
            'rhs': [3.0, 3.0, 4.0],
            'preconditioner': 'block_jacobi',
            'block_size': 3,
        },
    )
    loop = _mcp_call(server, 'kenforma_live_cad_loop_eval', {'part_name': 'BenchV19Gimbal'})

    ok = bool(
        n_tools >= 158
        and float(coons.get('surface_area_mm2', 0.0)) > 8000.0
        and bvh.get('hit') is True
        and pcg.get('converged') is True
        and loop.get('all_passed') is True
    )
    return BenchV19TaskResult(
        '91_mcp_v26_jsonrpc_suite',
        'MCP v26',
        ok,
        'Verified >=158 MCP tools and closed-loop Coons surface, GPU BVH pick, block-PCG & live CAD-loop RPCs',
        {
            'n_tools': int(n_tools),
            'coons_area': round(float(coons.get('surface_area_mm2', 0.0)), 1),
            'bvh_hit': bool(bvh.get('hit', False)),
            'loop_ok': bool(loop.get('all_passed', False)),
        },
    )


def _task_92_line1_nurbs_mold_weldment_section() -> BenchV19TaskResult:
    from kenforma.drawing.section_detail_composer import SectionCutSpec, compose_section_detail_svg
    from kenforma.features.nurbs_class_a import analyze_class_a_surface
    from kenforma.features.weldment_structural_3d import WeldmentFrameSpec, analyze_weldment_frame
    from kenforma.mold.core_cavity_splitter import CoreCavitySplitSpec, analyze_parting_and_shutoffs

    u = np.linspace(0.0, 100.0, 9)
    v = np.linspace(0.0, 80.0, 9)
    uu, vv = np.meshgrid(u, v, indexing='ij')
    zz = 8.0 * np.sin(np.pi * uu / 100.0) * np.sin(np.pi * vv / 80.0)
    grid = np.stack([uu, vv, zz], axis=-1)

    class_a = analyze_class_a_surface(grid)
    cc = analyze_parting_and_shutoffs(CoreCavitySplitSpec())
    weld = analyze_weldment_frame(WeldmentFrameSpec())
    sec = compose_section_detail_svg(SectionCutSpec())

    ok = bool(
        class_a.surface_area_mm2 > 5000.0
        and cc.required_clamp_force_kn > 50.0
        and weld.n_structural_members == 10
        and '<svg' in sec.svg_text
    )
    return BenchV19TaskResult(
        '92_line1_nurbs_mold_weldment_section',
        'Line 1 Parity (NURBS/Mold/Weldment/Drawing)',
        ok,
        'Chained Class-A NURBS curvature/zebra, core/cavity parting split, 3D weldment cut-list & stepped section SVG',
        {
            'clamp_kn': round(float(cc.required_clamp_force_kn), 1),
            'weld_mass_kg': round(float(weld.total_mass_kg), 2),
            'hatch_segs': int(sec.n_hatch_lines),
        },
    )


def _task_93_line1_harness_pid_dynamics_ap242() -> BenchV19TaskResult:
    from kenforma.assembly.rigid_body_dynamics import RigidBody2D, simulate_multibody_dynamics
    from kenforma.export.step_ap242_assembly import (
        Ap242AssemblyNode,
        format_step_ap242_assembly,
        read_step_ap242_assembly,
    )
    from kenforma.routing.harness_3d_router import (
        HarnessSegment3D,
        HarnessWireSpec,
        route_3d_harness,
    )
    from kenforma.routing.pid_autorouter import PidPipeRunSpec, autoroute_pid_netlist

    har = route_3d_harness(
        'AvionicsHarness',
        [HarnessSegment3D('S1', ((0.0, 0.0, 0.0), (200.0, 0.0, 0.0), (200.0, 150.0, 0.0)))],
        [HarnessWireSpec('W1', 18, 'J1:1', 'P1:1', ('S1',)), HarnessWireSpec('W2', 20, 'J1:2', 'P1:2', ('S1',))],
    )
    pid = autoroute_pid_netlist([PidPipeRunSpec('L1', (0.0, 0.0, 0.0), (300.0, 200.0, 0.0))])
    dyn = simulate_multibody_dynamics(
        [RigidBody2D('Anchor', 1.0, (0.0, 0.0), fixed=True), RigidBody2D('Bob', 2.0, (0.5, 0.0))],
        n_steps=40,
    )
    root = Ap242AssemblyNode(
        'ASM-119',
        'TopAssembly',
        children=(Ap242AssemblyNode('PRT-1', 'Frame', translation_mm=(10.0, 0.0, 0.0)),),
    )
    step_txt = format_step_ap242_assembly(root)
    doc = read_step_ap242_assembly(step_txt)

    ok = bool(
        len(har.wire_cut_list) == 2
        and len(pid.runs) == 1
        and dyn.n_steps == 40
        and doc.total_nodes == 2
        and len(doc.canonical_sha256) == 64
    )
    return BenchV19TaskResult(
        '93_line1_harness_pid_dynamics_ap242',
        'Line 1 Parity (Harness/P&ID/Dynamics/AP242)',
        ok,
        'Chained 3D harness routing, A* P&ID pipe autorouter, rigid-body dynamics & STEP AP242 assembly round-trip',
        {
            'wires': len(har.wire_cut_list),
            'pid_runs': len(pid.runs),
            'dyn_steps': int(dyn.n_steps),
            'ap242_nodes': int(doc.total_nodes),
        },
    )


def _task_94_line2_eval_planners_and_tnp_binding_v2() -> BenchV19TaskResult:
    from kenforma.drawing.binding.tnp_binding_v2 import (
        ProjectedEntity2D,
        TNPDrawingBinderV2,
        make_deterministic_entity_id,
    )
    from kenforma.export._step.eval_holes_threads import IsoMetricThreadSpec
    from kenforma.export._step.eval_patterns_mirrors import (
        plan_fill_pattern_points,
        plan_linear_pattern_offsets,
    )
    from kenforma.export._step.eval_surfaces_sheet import compute_bend_allowance_mm
    from kenforma.geometry.boolean_torture_suite import TORTURE_CASE_IDS
    from kenforma.geometry.tnp_unified_graph import FaceGeomSignature, UnifiedTNPGraph

    offs, skipped = plan_linear_pattern_offsets(3, 20.0, count_y=2, pitch_y_mm=15.0, skip_indices=(2,))
    fill = plan_fill_pattern_points(100.0, 60.0, 25.0, 20.0, margin_mm=10.0)
    thr = IsoMetricThreadSpec(10.0, 1.5, 20.0)
    ba = compute_bend_allowance_mm(2.0, 3.0, 90.0, 0.44)

    g = UnifiedTNPGraph()
    g.register_face('Pad', 'top', signature=FaceGeomSignature(1000.0, (20.0, 20.0, 10.0), (0.0, 0.0, 1.0)))
    eid = make_deterministic_entity_id('Front', 'Pad.top', 'edge', 0)
    binder = TNPDrawingBinderV2('DRW-119')
    binder.register_projected_entities([ProjectedEntity2D(eid, 'Front', 'Pad.top', 'edge', (0.0, 10.0), (40.0, 10.0))])
    binder.bind_dimension('D1', 'Front', [eid], 40.0)
    g.record_history_step('Cut', modified_map={'Pad.top': [('top_L', None)]})
    reb = binder.rebind_after_rebuild(
        g,
        [ProjectedEntity2D(make_deterministic_entity_id('Front', 'Cut.top_L', 'edge', 0), 'Front', 'Cut.top_L', 'edge', (0.0, 10.0), (18.0, 10.0))],
    )

    ok = bool(
        len(offs) == 5
        and skipped == 1
        and len(fill) >= 6
        and thr.minor_diameter_mm < thr.pitch_diameter_mm < thr.major_diameter_mm
        and ba > 5.0
        and len(TORTURE_CASE_IDS) == 5
        and reb.all_attached
        and reb.rebound_history == 1
    )
    return BenchV19TaskResult(
        '94_line2_eval_planners_and_tnp_binding_v2',
        'Line 2 Kernel (Evaluators / TNP Binding v2)',
        ok,
        'Verified pattern planners, ISO thread geometry, bend allowance, torture registry & TNP drawing rebinding v2',
        {
            'lin_instances': len(offs),
            'bend_ba_mm': round(float(ba), 3),
            'rebound_history': int(reb.rebound_history),
        },
    )


def _task_95_line2_param_equations_conflict_and_diff() -> BenchV19TaskResult:
    from kenforma.geometry.brep_semantic_diff import diff_face_signature_sets
    from kenforma.geometry.tnp_unified_graph import FaceGeomSignature
    from kenforma.part.param_equations_engine import ParamEquation, evaluate_design_table
    from kenforma.solver.conflict_explainer import diagnose_constraint_conflicts

    rows = evaluate_design_table(
        [
            ParamEquation('outer_d', 'bore_d + 2.0 * wall', 'mm'),
            ParamEquation('bore_d', '50.0', 'mm'),
            ParamEquation('wall', '10.0', 'mm'),
        ],
        {'CfgA': {'bore_d': 40.0}, 'CfgB': {'bore_d': 80.0}},
    )
    j_mat = np.array([[1.0, 0.0], [-1.0, 1.0], [0.0, 1.0]], dtype=float)
    diag = diagnose_constraint_conflicts(j_mat, np.array([0.0, 0.0, -4.0]), ['C1', 'C2', 'C3_bad'], priorities=[10, 5, 1])

    diff = diff_face_signature_sets(
        {'Pad.top': FaceGeomSignature(1000.0, (20.0, 20.0, 10.0), (0.0, 0.0, 1.0), 'plane')},
        {
            'Pad.top': FaceGeomSignature(920.0, (20.0, 20.0, 10.0), (0.0, 0.0, 1.0), 'plane'),
            'Hole.wall': FaceGeomSignature(314.0, (20.0, 20.0, 5.0), (1.0, 0.0, 0.0), 'cylinder'),
        },
        volume_a_mm3=10_000.0,
        volume_b_mm3=9_200.0,
        pmi_bound_face_ids=('Pad.top',),
    )

    ok = bool(
        len(rows) == 2
        and rows[0].values['outer_d'] == 60.0
        and rows[1].values['outer_d'] == 100.0
        and diag.health == 'RED_CONFLICTING'
        and diag.recommended_removals == ('C3_bad',)
        and diff.modified_count == 1
        and diff.added_count == 1
        and diff.impacted_pmi_face_ids == ('Pad.top',)
    )
    return BenchV19TaskResult(
        '95_line2_param_equations_conflict_and_diff',
        'Line 2 Kernel (Equations / Conflict / Diff)',
        ok,
        'Chained AST-sandboxed design-table equations, SVD conflict MUS explainer & B-Rep semantic diff PMI impact',
        {
            'configs': len(rows),
            'conflict_health': diag.health,
            'diff_added': int(diff.added_count),
            'pmi_impacted': len(diff.impacted_pmi_face_ids),
        },
    )


def run_autonomous_bench_v19(workspace_dir: str | Path) -> BenchV19SuiteResult:
    """Execute all 95 deterministic closed-loop multi-discipline engineering tasks."""
    from kenforma.mcp import KenformaMCPServer

    ws = Path(workspace_dir)
    ws.mkdir(parents=True, exist_ok=True)
    server = KenformaMCPServer(ws, allow_occ=False)

    v18 = run_autonomous_bench_v18(ws / 'v18_core')
    prior = tuple(
        BenchV19TaskResult(t.task_id, t.discipline, t.passed, t.summary, t.outputs) for t in v18.tasks
    )
    added = (
        _task_91_mcp_v26_jsonrpc_suite(server),
        _task_92_line1_nurbs_mold_weldment_section(),
        _task_93_line1_harness_pid_dynamics_ap242(),
        _task_94_line2_eval_planners_and_tnp_binding_v2(),
        _task_95_line2_param_equations_conflict_and_diff(),
    )
    all_tasks = prior + added
    passed = sum(1 for t in all_tasks if t.passed)
    total = len(all_tasks)
    return BenchV19SuiteResult(
        tasks=all_tasks,
        passed_count=passed,
        total_count=total,
        pass_rate_pct=100.0 * passed / total,
    )
