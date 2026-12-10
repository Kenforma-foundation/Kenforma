"""AI-Native Closed-Loop Autonomous Engineering Benchmark v15 (75 Multi-Discipline Tasks).

Executes 75 deterministic pure-Python closed-loop tasks over ``KenformaMCPServer``
stdio JSON-RPC 2.0 and all shipped Kenforma CAD/CAE/CAM/Routing/Sheet-Metal/Sketch/
Drawing/PLM/Export engines (Sprints 1–98) with zero OCC, PyQt6, OpenGL, or LLM imports
and zero wall-clock timing checks.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
from typing import Any

import numpy as np

from kenforma.ai.bench_v14 import run_autonomous_bench_v14
from kenforma.units import mm

__all__ = [
    'BenchV15SuiteResult',
    'BenchV15TaskResult',
    'run_autonomous_bench_v15',
]


@dataclass(frozen=True)
class BenchV15TaskResult:
    """Result of one deterministic autonomous engineering benchmark v15 task."""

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
class BenchV15SuiteResult:
    """Aggregated 75-task autonomous engineering benchmark v15 scorecard."""

    tasks: tuple[BenchV15TaskResult, ...]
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


def _task_71_mcp_v22_jsonrpc_suite(server: Any) -> BenchV15TaskResult:
    list_resp = server.handle_request({'jsonrpc': '2.0', 'id': 0, 'method': 'tools/list', 'params': {}})
    n_tools = len(list_resp['result']['tools'])
    nozzle = _mcp_call(server, 'kenforma_rocket_nozzle_cooling', {'chamber_pressure_mpa': 6.5})
    hexapod = _mcp_call(server, 'kenforma_hexapod_ik_statics', {'tx_mm': 5.0, 'tz_mm': 8.0})
    flutter = _mcp_call(server, 'kenforma_aeroelastic_flutter', {'semi_span_m': 6.0, 'mean_chord_m': 1.2})
    ok = bool(
        n_tools >= 134
        and float(nozzle.get('isp_vac_s', 0.0)) > 200.0
        and hexapod.get('is_feasible') is True
        and float(flutter.get('flutter_speed_m_s', 0.0)) > 10.0
    )
    return BenchV15TaskResult(
        '71_mcp_v22_jsonrpc_suite',
        'MCP v22',
        ok,
        'Verified >=134 MCP tools and closed-loop rocket nozzle, hexapod IK & aeroelastic flutter RPCs',
        {
            'n_tools': int(n_tools),
            'isp_vac_s': round(float(nozzle.get('isp_vac_s', 0.0)), 1),
            'hex_feasible': bool(hexapod.get('is_feasible', False)),
            'flutter_m_s': round(float(flutter.get('flutter_speed_m_s', 0.0)), 1),
        },
    )


def _task_72_sm_swept_cross_rip_vents() -> BenchV15TaskResult:
    from kenforma.sheet_metal.cross_break import CrossBreakSpec, analyze_cross_break
    from kenforma.sheet_metal.insert_bends_rip import InsertBendsRipSpec, convert_shell_to_sheet_metal
    from kenforma.sheet_metal.sm_vents import SheetMetalVentSpec, analyze_sheet_metal_vent
    from kenforma.sheet_metal.swept_flange import SweptFlangeSpec, compute_swept_flange_flat_pattern

    swept = compute_swept_flange_flat_pattern(SweptFlangeSpec())
    cross = analyze_cross_break(CrossBreakSpec())
    rip = convert_shell_to_sheet_metal(InsertBendsRipSpec())
    vent = analyze_sheet_metal_vent(SheetMetalVentSpec())

    ok = bool(
        swept.flat_blank_area_mm2 > 5000.0
        and cross.stiffness_gain_factor > 5.0
        and rip.n_bends == 4
        and rip.n_corner_rips == 4
        and vent.open_area_pct > 50.0
        and vent.pressure_drop_pa > 0.0
    )
    return BenchV15TaskResult(
        '72_sm_swept_cross_rip_vents',
        'Sheet Metal Parity',
        ok,
        'Chained swept flange flat pattern, cross-break stiffness, insert-bends corner rip & sheet-metal vents',
        {
            'swept_area_mm2': round(float(swept.flat_blank_area_mm2), 1),
            'cross_gain': round(float(cross.stiffness_gain_factor), 2),
            'rip_util_pct': round(float(rip.blank_utilization_pct), 1),
            'vent_open_pct': round(float(vent.open_area_pct), 1),
        },
    )


def _task_73_sm_multibody_band_unfold_parasolid() -> BenchV15TaskResult:
    from kenforma.export.parasolid_bridge import ParasolidBody, format_parasolid_xt, parse_parasolid_xt
    from kenforma.sheet_metal.band_parameters import resolve_bend_parameters
    from kenforma.sheet_metal.multibody_sheet_metal import (
        SheetMetalBodySpec,
        build_multibody_sheet_metal_report,
    )
    from kenforma.sheet_metal.unfold_fold_roundtrip import (
        UnfoldFoldSpec,
        run_unfold_cut_fold_roundtrip,
    )

    mb = build_multibody_sheet_metal_report(
        'Chassis_SM',
        [
            SheetMetalBodySpec('Bracket_L', thickness=2.0 * mm, quantity=2),
            SheetMetalBodySpec('Cover_Top', material='AL_5052', thickness=1.5 * mm, density_kg_m3=2680.0),
        ],
    )
    band = resolve_bend_parameters('B1', 2.0 * mm, 3.0 * mm, 90.0)
    uf = run_unfold_cut_fold_roundtrip(UnfoldFoldSpec())

    bodies = [
        ParasolidBody('Block1', 'BOX', (80.0, 50.0, 20.0)),
        ParasolidBody('Pin1', 'CYLINDER', (10.0, 40.0), origin_mm=(40.0, 25.0, 0.0)),
    ]
    xt_text = format_parasolid_xt(bodies)
    parsed = parse_parasolid_xt(xt_text)

    ok = bool(
        mb.n_bodies == 2
        and len(mb.distinct_gauges_mm) == 2
        and band.bend_allowance_mm > 0.0
        and uf.area_conservation_error_mm2 < 1e-6
        and len(parsed.bodies) == 2
    )
    return BenchV15TaskResult(
        '73_sm_multibody_band_unfold_parasolid',
        'Sheet Metal / Parasolid Interop',
        ok,
        'Chained multi-body sheet metal cut-list, per-bend K-factor/BA, unfold-fold round-trip & Parasolid .x_t bridge',
        {
            'mb_mass_kg': round(float(mb.total_mass_kg), 3),
            'band_ba_mm': round(float(band.bend_allowance_mm), 3),
            'uf_area_err': float(uf.area_conservation_error_mm2),
            'xt_bodies': len(parsed.bodies),
        },
    )


def _task_74_routing_wizard_cpoints_assembly(work_dir: Path) -> BenchV15TaskResult:
    from kenforma.routing.connection_points import ConnectionPoint, auto_pair_cpoints
    from kenforma.routing.library_wizard import RoutingLibraryWizard, create_default_routing_library
    from kenforma.routing.route_assembly import RouteBranchSpec, build_route_assembly

    wiz = create_default_routing_library()
    cat_path = work_dir / 'routing_v15_catalog.json'
    wiz.save_json(cat_path)
    reloaded = RoutingLibraryWizard.load_json(cat_path)

    cp_a = ConnectionPoint('P_OUT', 'PUMP', 'pipe', (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), 60.3)
    cp_b = ConnectionPoint('H_IN', 'HEADER', 'pipe', (20.0, 0.0, 0.0), (-1.0, 0.0, 0.0), 60.3)
    pairs = auto_pair_cpoints([cp_a], [cp_b], max_distance_mm=100.0)

    asm = build_route_assembly(
        'Process_Skid_v15',
        [
            RouteBranchSpec('MAIN', ((0.0, 0.0, 0.0), (1800.0, 0.0, 0.0), (1800.0, 1500.0, 0.0))),
            RouteBranchSpec('TAP', ((900.0, 0.0, 0.0), (900.0, 0.0, 600.0))),
        ],
        max_spool_length_mm=2200.0,
    )
    ok = bool(
        len(reloaded.query()) == 17
        and len(pairs) == 1
        and pairs[0].compatible
        and asm.clash_free
        and asm.total_mass_kg > 10.0
    )
    return BenchV15TaskResult(
        '74_routing_wizard_cpoints_assembly',
        'Routing Parity',
        ok,
        'Chained Routing Library Wizard JSON round-trip, C-Point auto-snap pairing & clash-free multi-branch route assembly',
        {
            'catalog_items': len(reloaded.query()),
            'paired_ports': len(pairs),
            'fittings': len(asm.fittings),
            'spools': len(asm.spools),
        },
    )


def _task_75_sketch_segments_dcel_nosolve_g3_conic() -> BenchV15TaskResult:
    from kenforma.sketch import Sketch
    from kenforma.sketch.conic_solver import FocusVertexParabolaSpec, analyze_rho_conic, point_on_parabola_residual
    from kenforma.sketch.continuity_relations import g2_curvature_continuity_residual, pierce_residual_and_jacobian
    from kenforma.sketch.nosolve_move import NoSolveMoveSession
    from kenforma.sketch.segments import sketch_segment
    from kenforma.sketch.shaded_contours import find_sketch_contours, pick_contour_at

    sk = Sketch('bench_v15_sk')
    a = sk.point(0.0 * mm, 0.0 * mm)
    b = sk.point(80.0 * mm, 0.0 * mm)
    c = sk.point(80.0 * mm, 60.0 * mm)
    d = sk.point(0.0 * mm, 60.0 * mm)
    l1 = sk.line(a, b)
    sk.line(b, c)
    sk.line(c, d)
    sk.line(d, a)
    sk.circle(sk.point(40.0 * mm, 30.0 * mm), 12.0 * mm)

    seg_res = sketch_segment(sk, l1, count=4, mode='points')
    contours = find_sketch_contours(sk, circle_segments=24)
    picked = pick_contour_at(contours, 40.0, 30.0)

    sess = NoSolveMoveSession(sk)
    sess.move_entity(l1, dx_mm=5.0, dy_mm=0.0)
    rb = sess.rollback()

    pierce = pierce_residual_and_jacobian((10.0, 20.0), ((10.0, 20.0, -5.0), (10.0, 20.0, 5.0)))
    left = np.array([[0.0, 0.0], [10.0, 0.0], [20.0, 0.0], [30.0, 0.0]])
    right = np.array([[30.0, 0.0], [40.0, 0.0], [50.0, 0.0], [60.0, 0.0]])
    g2 = g2_curvature_continuity_residual(left, right)

    parab = FocusVertexParabolaSpec((0.0, 0.0), (0.0, 10.0), -20.0, 20.0)
    conic = parab.to_rho_conic()
    c_res = analyze_rho_conic(conic)
    p_err = abs(point_on_parabola_residual(parab, c_res.shoulder_point_mm))

    ok = bool(
        len(seg_res.points) == 3
        and len(contours) == 2
        and picked is not None
        and rb.action == 'rolled_back'
        and pierce.satisfied
        and g2.satisfied
        and c_res.conic_type == 'parabola'
        and p_err < 1e-6
        and math.isfinite(c_res.arc_length_mm)
    )
    return BenchV15TaskResult(
        '75_sketch_segments_dcel_nosolve_g3_conic',
        'Sketching Parity',
        ok,
        'Chained Sketch Segments, DCEL shaded contours, No-Solve Move rollback, pierce/G2 continuity & parabola conic solver',
        {
            'div_points': len(seg_res.points),
            'contours': len(contours),
            'conic_len_mm': round(float(c_res.arc_length_mm), 2),
        },
    )


def run_autonomous_bench_v15(workspace_dir: str | Path) -> BenchV15SuiteResult:
    """Execute all 75 deterministic closed-loop multi-discipline engineering tasks."""
    from kenforma.mcp import KenformaMCPServer

    ws = Path(workspace_dir)
    ws.mkdir(parents=True, exist_ok=True)
    server = KenformaMCPServer(ws, allow_occ=False)

    v14 = run_autonomous_bench_v14(ws / 'v14_core')
    prior = tuple(
        BenchV15TaskResult(t.task_id, t.discipline, t.passed, t.summary, t.outputs) for t in v14.tasks
    )
    added = (
        _task_71_mcp_v22_jsonrpc_suite(server),
        _task_72_sm_swept_cross_rip_vents(),
        _task_73_sm_multibody_band_unfold_parasolid(),
        _task_74_routing_wizard_cpoints_assembly(ws),
        _task_75_sketch_segments_dcel_nosolve_g3_conic(),
    )
    all_tasks = prior + added
    passed = sum(1 for t in all_tasks if t.passed)
    total = len(all_tasks)
    return BenchV15SuiteResult(
        tasks=all_tasks,
        passed_count=passed,
        total_count=total,
        pass_rate_pct=100.0 * passed / total,
    )
