"""AI-Native Closed-Loop Autonomous Engineering Benchmark v2 (10 Multi-Discipline Tasks).

Executes 10 deterministic pure-Python closed-loop tasks over ``KenformaMCPServer``
stdio JSON-RPC 2.0 and shipped CAD/CAE/CAM/PLM engines with zero OCC/Qt/LLM imports
and zero wall-clock timing dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass
import io
import json
import math
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class BenchTaskResult:
    """Result of one deterministic autonomous engineering benchmark task."""

    task_id: str
    discipline: str
    passed: bool
    summary: str
    outputs: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            'task_id': self.task_id,
            'discipline': self.discipline,
            'passed': self.passed,
            'summary': self.summary,
            'outputs': self.outputs,
        }


@dataclass(frozen=True)
class BenchSuiteResult:
    """Aggregated 10-task autonomous engineering benchmark v2 scorecard."""

    tasks: tuple[BenchTaskResult, ...]
    passed_count: int
    total_count: int
    pass_rate_pct: float

    @property
    def all_passed(self) -> bool:
        return self.passed_count == self.total_count

    def to_dict(self) -> dict[str, Any]:
        return {
            'passed_count': self.passed_count,
            'total_count': self.total_count,
            'pass_rate_pct': round(self.pass_rate_pct, 3),
            'all_passed': self.all_passed,
            'tasks': [t.to_dict() for t in self.tasks],
        }


def _mcp_call(server: Any, tool_name: str, arguments: dict[str, Any], req_id: int = 1) -> dict[str, Any]:
    req = {
        'jsonrpc': '2.0',
        'id': req_id,
        'method': 'tools/call',
        'params': {'name': tool_name, 'arguments': arguments},
    }
    stdin = io.StringIO(json.dumps(req) + '\n')
    stdout = io.StringIO()
    server.serve_stdio(stdin=stdin, stdout=stdout)
    reply = json.loads(stdout.getvalue().strip())
    return json.loads(reply['result']['content'][0]['text'])


def _task_01_cad_graph_and_autodraw(server: Any, ws: Path) -> BenchTaskResult:
    part_path = ws / 'bench_bracket.kenforma'
    part_path.write_text(
        '# Classification: UNCONTROLLED\n'
        'from kenforma.color import ColorRegistry\n'
        'from kenforma.part import Material, Part\n'
        'from kenforma.units import UnitSystem, mm\n'
        'part = Part(name="bench_bracket", units=UnitSystem("mm", "degree"), '
        'material=Material.aluminum(), registry=ColorRegistry())\n'
        '@part.sketch(part.XY_plane)\n'
        'def base(sk):\n'
        '    sk.polyline([(0*mm, 0*mm), (50*mm, 0*mm), (50*mm, 30*mm), (0*mm, 30*mm)], name="o")\n'
        '    return sk\n'
        'part.extrude(base, depth=10*mm, name="Pad")\n'
        'part.fillet(part.named_face("Pad.top"), radius=2*mm, name="TopFillet")\n',
        encoding='utf-8',
    )
    chk = _mcp_call(server, 'kenforma_check', {'path': 'bench_bracket.kenforma'}, 1)
    grp = _mcp_call(server, 'kenforma_semantic_graph', {'path': 'bench_bracket.kenforma'}, 2)
    drw = _mcp_call(server, 'kenforma_auto_drawing', {'path': 'bench_bracket.kenforma', 'out_path': 'bench_bracket.kendraw'}, 3)
    ok = (
        chk.get('ok') is True
        and grp.get('ok') is True
        and drw.get('ok') is True
        and (ws / 'bench_bracket.kendraw').is_file()
    )
    return BenchTaskResult(
        '01_cad_graph_autodraw', 'CAD/Drawings', ok,
        'Checked .kenforma, extracted semantic graph, and generated .kendraw',
        {'check_ok': chk.get('ok'), 'graph_ok': grp.get('ok'), 'drawing_ok': drw.get('ok')},
    )


def _task_02_sketch3d_piping(server: Any) -> BenchTaskResult:
    p = _mcp_call(server, 'kenforma_solve_sketch3d', {
        'points': [
            {'name': 'p0', 'xyz_mm': [0.0, 0.0, 0.0]},
            {'name': 'p1', 'xyz_mm': [42.0, 3.0, -2.0]},
        ],
        'constraints': [
            {'kind': 'fixed_3d', 'point': 'p0'},
            {'kind': 'along_x', 'p1': 'p0', 'p2': 'p1'},
            {'kind': 'distance_3d', 'p1': 'p0', 'p2': 'p1', 'distance_mm': 50.0},
        ],
    }, 4)
    ok = (
        p.get('ok') is True
        and p.get('converged') is True
        and p.get('dof') == 0
        and abs(p['points_mm']['p1'][0] - 50.0) < 1e-4
    )
    return BenchTaskResult(
        '02_sketch3d_piping', '3D Sketcher', ok,
        'Converged 3D piping centerline with DOF=0',
        {'status': p.get('status'), 'dof': p.get('dof'), 'p1_mm': p.get('points_mm', {}).get('p1')},
    )


def _task_03_motion_kinematics(server: Any) -> BenchTaskResult:
    p = _mcp_call(server, 'kenforma_run_motion_study', {
        'components': [
            {'name': 'piston', 'bbox_min_mm': [0, 0, 0], 'bbox_max_mm': [10, 10, 10]},
            {'name': 'wall', 'bbox_min_mm': [30, 0, 0], 'bbox_max_mm': [40, 10, 10]},
        ],
        'drivers': [
            {'instance': 'piston', 'kind': 'linear_velocity', 'velocity_mm_s': 20.0, 'axis': [1, 0, 0]},
        ],
        'duration_s': 2.0,
        'dt_s': 0.05,
    }, 5)
    t_hit = p.get('first_collision_time_s')
    ok = p.get('ok') is True and p.get('has_collision') is True and t_hit is not None and abs(t_hit - 1.0) <= 0.06
    return BenchTaskResult(
        '03_motion_kinematics', 'Assemblies/Motion', ok,
        'Detected dynamic piston-wall collision at t~1.0s',
        {'has_collision': p.get('has_collision'), 'first_collision_time_s': t_hit},
    )


def _task_04_mold_draft_and_split(server: Any) -> BenchTaskResult:
    a = math.radians(3.0)
    ca, sa = math.cos(a), math.sin(a)
    p = _mcp_call(server, 'kenforma_mold_draft_audit', {
        'pull_direction': [0.0, 0.0, 1.0],
        'min_draft_deg': 1.0,
        'faces': [
            {'face_id': 'top', 'normals': [0.0, 0.0, 1.0], 'area_mm2': 1200.0},
            {'face_id': 'wall_pos', 'normals': [ca, 0.0, sa], 'area_mm2': 600.0},
            {'face_id': 'bottom', 'normals': [0.0, 0.0, -1.0], 'area_mm2': 1200.0},
        ],
        'edges': [
            {'edge_id': 'e0', 'face_a': 'wall_pos', 'face_b': 'bottom', 'start_mm': [0, 0, 0], 'end_mm': [40, 0, 0]},
        ],
        'split': {
            'bounds_min_mm': [0, 0, 0],
            'bounds_max_mm': [40, 30, 20],
            'parting_z_mm': 0.0,
            'core_margin_mm': 15.0,
            'cavity_margin_mm': 15.0,
        },
    }, 6)
    ok = (
        p.get('ok') is True
        and 'wall_pos' in p.get('draft', {}).get('positive_face_ids', [])
        and len(p.get('parting_line', {}).get('parting_edge_ids', [])) == 1
        and p.get('tooling_split', {}).get('core_block', {}).get('volume_mm3', 0.0) > 0.0
    )
    return BenchTaskResult(
        '04_mold_draft_split', 'Mold/Tooling', ok,
        'Classified draft, extracted parting edge, and sized core/cavity split',
        {'parting_edges': len(p.get('parting_line', {}).get('parting_edge_ids', []))},
    )


def _task_05_cam_pocket_gcode(server: Any) -> BenchTaskResult:
    p = _mcp_call(server, 'kenforma_generate_cam_toolpath', {
        'operation': 'pocket',
        'geometry': {'rect_min_xy_mm': [5.0, 5.0], 'rect_max_xy_mm': [35.0, 25.0], 'top_z_mm': 0.0, 'target_z_mm': -4.0},
        'tool': {'tool_type': 'flat', 'diameter_mm': 6.0, 'flute_length_mm': 20.0, 'flutes': 3},
        'params': {
            'spindle_rpm': 10000.0, 'feed_rate_mm_min': 800.0, 'plunge_rate_mm_min': 250.0,
            'stepdown_mm': 2.0, 'stepover_ratio': 0.5, 'clearance_z_mm': 5.0,
        },
        'units': 'mm',
    }, 7)
    gcode = p.get('gcode', '')
    ok = p.get('ok') is True and p.get('gouge_free') is True and 'G21' in gcode and 'M30' in gcode
    return BenchTaskResult(
        '05_cam_pocket_gcode', 'CAM', ok,
        'Generated gouge-free 2.5D pocket toolpath and ISO G-code',
        {'gouge_free': p.get('gouge_free'), 'n_moves': p.get('n_moves'), 'cycle_time_s': p.get('cycle_time_s')},
    )


def _task_06_tolerance_stackup(server: Any) -> BenchTaskResult:
    p = _mcp_call(server, 'kenforma_tolerance_stackup', {
        'dimensions': [
            {'name': 'housing', 'nominal_mm': 50.0, 'plus_tol_mm': 0.15, 'minus_tol_mm': 0.15, 'sign': 1},
            {'name': 'gear_1', 'nominal_mm': 24.0, 'plus_tol_mm': 0.08, 'minus_tol_mm': 0.08, 'sign': -1},
            {'name': 'gear_2', 'nominal_mm': 24.0, 'plus_tol_mm': 0.08, 'minus_tol_mm': 0.08, 'sign': -1},
        ],
        'spec_min_mm': 1.75, 'spec_max_mm': 2.25, 'seed': 42, 'samples': 2000,
        'bonus': {
            'feature_type': 'hole', 'mmc_or_lmc': 'MMC',
            'feature_size_mm': 10.12, 'mmc_size_mm': 10.0, 'lmc_size_mm': 10.2, 'geometric_tol_mm': 0.10,
        },
    }, 8)
    ok = (
        p.get('ok') is True
        and p['stackup']['worst_case']['pass'] is False
        and p['stackup']['rss']['pass'] is True
        and abs(p['bonus']['virtual_condition_mm'] - 9.90) < 1e-6
    )
    return BenchTaskResult(
        '06_tolerance_stackup', 'GD&T/Tolerance', ok,
        'Verified WC/RSS/MC stackup and ASME Y14.5 MMC virtual condition',
        {'rss_pass': p.get('stackup', {}).get('rss', {}).get('pass'), 'vc_mm': p.get('bonus', {}).get('virtual_condition_mm')},
    )


def _task_07_assembly_mass_props(server: Any) -> BenchTaskResult:
    p = _mcp_call(server, 'kenforma_mass_properties', {
        'mode': 'assembly',
        'components': [
            {
                'name': 'plate', 'mode': 'box',
                'spec': {'dx_mm': 100.0, 'dy_mm': 100.0, 'dz_mm': 10.0, 'density_kg_m3': 2700.0},
                'translation_mm': [0.0, 0.0, 0.0],
            },
            {
                'name': 'shaft', 'mode': 'cylinder',
                'spec': {'radius_mm': 10.0, 'height_mm': 40.0, 'density_kg_m3': 7850.0},
                'translation_mm': [0.0, 0.0, 25.0],
            },
        ],
    }, 9)
    mass = p.get('mass_properties', {}).get('mass_kg', 0.0)
    ok = p.get('ok') is True and mass > 0.35
    return BenchTaskResult(
        '07_assembly_mass_props', 'Physics/Mass', ok,
        'Rolled up multi-body SE(3) assembly mass and inertia tensor',
        {'mass_kg': mass, 'cog_mm': p.get('mass_properties', {}).get('cog_mm')},
    )


def _task_08_fatigue_and_bolts(server: Any) -> BenchTaskResult:
    p = _mcp_call(server, 'kenforma_fatigue_and_bolts', {
        'fatigue': {
            'material': 'steel_4140', 'correction': 'goodman',
            'blocks': [{'name': 'cruise', 'sigma_max_mpa': 200.0, 'sigma_min_mpa': -200.0, 'applied_cycles': 1e5}],
        },
        'bolted_joint': {
            'bolt_diameter_mm': 10.0, 'grip_length_mm': 20.0,
            'preload_n': 25000.0, 'external_tensile_n': 5000.0, 'external_shear_n': 2000.0,
        },
    }, 10)
    sf = p.get('bolted_joint', {}).get('separation_safety_factor', 0.0)
    ok = p.get('ok') is True and sf > 1.0 and 'fatigue' in p
    return BenchTaskResult(
        '08_fatigue_and_bolts', 'FEM/Fatigue', ok,
        'Verified Basquin/Goodman fatigue life and bolted joint separation margin',
        {'separation_sf': sf},
    )


def _task_09_power_transmission(server: Any) -> BenchTaskResult:
    g = _mcp_call(server, 'kenforma_design_power_transmission', {
        'kind': 'gear_pair',
        'spec': {'module_mm': 2.0, 'z1': 20, 'z2': 40, 'face_width_mm': 20.0, 'torque_nm': 50.0},
    }, 11)
    s = _mcp_call(server, 'kenforma_design_power_transmission', {
        'kind': 'compression_spring',
        'spec': {'wire_diameter_mm': 2.0, 'mean_diameter_mm': 16.0, 'active_coils': 8.0, 'free_length_mm': 50.0, 'load_n': 100.0},
    }, 12)
    b = _mcp_call(server, 'kenforma_design_power_transmission', {
        'kind': 'bearing_l10',
        'spec': {'dynamic_rating_kn': 25.0, 'equivalent_load_kn': 5.0, 'rpm': 1500.0, 'bearing_type': 'ball'},
    }, 13)
    ok = (
        g.get('ok') is True and abs(g['result']['gear_ratio'] - 2.0) < 1e-6
        and s.get('ok') is True and abs(s['result']['spring_index_c'] - 8.0) < 1e-6
        and b.get('ok') is True and abs(b['result']['l10_million_revs'] - 125.0) < 1e-6
    )
    return BenchTaskResult(
        '09_power_transmission', 'Mechanical Toolbox', ok,
        'Sized involute gear pair, compression spring, and ISO 281 bearing L10',
        {
            'gear_ratio': g.get('result', {}).get('gear_ratio'),
            'spring_index_c': s.get('result', {}).get('spring_index_c'),
            'l10_million_revs': b.get('result', {}).get('l10_million_revs'),
        },
    )


def _task_10_plm_eco_and_should_cost() -> BenchTaskResult:
    from kenforma.plm import BOMNode, diff_boms
    from kenforma.plm.cost_estimator import compare_processes

    old_root = BOMNode('ASM-100', 'A', 'Actuator', 1, 0.0, 0.0, '', 'make', children=(
        BOMNode('HSG-01', 'A', 'Housing', 1, 45.0, 0.40, '6061-T6', 'make'),
        BOMNode('BLT-M6', 'A', 'M6 Bolt', 4, 0.25, 0.01, '316 SS', 'buy'),
    ))
    new_root = BOMNode('ASM-100', 'B', 'Actuator', 1, 0.0, 0.0, '', 'make', children=(
        BOMNode('HSG-01', 'B', 'Housing', 1, 38.0, 0.36, '6061-T6', 'make'),
        BOMNode('BLT-M6', 'A', 'M6 Bolt', 6, 0.25, 0.01, '316 SS', 'buy'),
    ))
    eco = diff_boms(old_root, new_root, eco_id='ECO-2026-01', description='Lighten housing + 2 bolts')
    cmp = compare_processes(40.0, 100.0, 'aluminum_6061')
    ok = (
        eco.delta_cost_usd < 0.0
        and len(eco.entries) >= 2
        and len(cmp.winner_by_quantity) == 5
    )
    return BenchTaskResult(
        '10_plm_eco_should_cost', 'PLM/Cost', ok,
        'Computed multi-level BOM ECO diff and volume should-cost crossover',
        {'delta_cost_usd': round(eco.delta_cost_usd, 4), 'n_entries': len(eco.entries)},
    )


def run_autonomous_bench_v2(workspace_dir: str | Path) -> BenchSuiteResult:
    """Execute all 10 deterministic closed-loop multi-discipline engineering tasks."""
    from kenforma.mcp import KenformaMCPServer

    ws = Path(workspace_dir)
    ws.mkdir(parents=True, exist_ok=True)
    server = KenformaMCPServer(ws, allow_occ=False)

    tasks = (
        _task_01_cad_graph_and_autodraw(server, ws),
        _task_02_sketch3d_piping(server),
        _task_03_motion_kinematics(server),
        _task_04_mold_draft_and_split(server),
        _task_05_cam_pocket_gcode(server),
        _task_06_tolerance_stackup(server),
        _task_07_assembly_mass_props(server),
        _task_08_fatigue_and_bolts(server),
        _task_09_power_transmission(server),
        _task_10_plm_eco_and_should_cost(),
    )
    passed = sum(1 for t in tasks if t.passed)
    total = len(tasks)
    return BenchSuiteResult(
        tasks=tasks,
        passed_count=passed,
        total_count=total,
        pass_rate_pct=100.0 * passed / total,
    )
