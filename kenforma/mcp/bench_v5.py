"""AI-Native Closed-Loop Autonomous Engineering Benchmark v5 (25 Multi-Discipline Tasks).

Executes 25 deterministic pure-Python closed-loop tasks over ``KenformaMCPServer``
stdio JSON-RPC 2.0 and all shipped Kenforma CAD/CAE/CAM/Routing/AM/Drawing/PLM
engines (Sprints 1–44) with zero OCC, PyQt6, OpenGL, or LLM imports and zero
wall-clock timing checks.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

import numpy as np

from kenforma.mcp.bench_v4 import run_autonomous_bench_v4
from kenforma.units import mm

__all__ = [
    'BenchV5SuiteResult',
    'BenchV5TaskResult',
    'run_autonomous_bench_v5',
]


@dataclass(frozen=True)
class BenchV5TaskResult:
    """Result of one deterministic autonomous engineering benchmark v5 task."""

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
class BenchV5SuiteResult:
    """Aggregated 25-task autonomous engineering benchmark v5 scorecard."""

    tasks: tuple[BenchV5TaskResult, ...]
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


def _mcp_call(server: Any, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    req = {
        'jsonrpc': '2.0',
        'id': 1,
        'method': 'tools/call',
        'params': {'name': tool_name, 'arguments': arguments},
    }
    resp = server.handle_request(req)
    assert 'error' not in resp, resp
    content = resp['result']['content']
    return json.loads(content[0]['text'])


def _task_21_plasticity_rotordynamics_psd() -> BenchV5TaskResult:
    from kenforma.fem.plasticity_neuber import solve_neuber_notch
    from kenforma.fem.random_vibration import (
        analyze_miles_sdof,
        analyze_steinberg_3band_fatigue,
        integrate_psd_grms,
    )
    from kenforma.fem.rotordynamics import RotorSpec, analyze_rotordynamics

    neuber = solve_neuber_notch(300.0, kt=2.5, material='steel_4140', method='neuber')
    rotor = analyze_rotordynamics(
        RotorSpec(600.0 * mm, 30.0 * mm, 200.0 * mm, 25.0 * mm, operating_rpm=1800.0)
    )
    gevs = integrate_psd_grms('nasa_gevs_14_1grms')
    miles = analyze_miles_sdof(200.0, 10.0, 'nasa_gevs_14_1grms')
    fat = analyze_steinberg_3band_fatigue(200.0, 25.0, 2.0, 150.0)
    ok = (
        neuber.local_stress_mpa > 0.0
        and neuber.local_stress_mpa < neuber.elastic_peak_stress_mpa
        and rotor.jeffcott_1st_rpm > 0.0
        and 13.5 < gevs.g_rms < 14.7
        and miles.g_rms_response > 0.0
        and fat.passes_fatigue is True
    )
    return BenchV5TaskResult(
        '21_plasticity_rotordynamics_psd', 'FEM/Dynamics', ok,
        'Solved Neuber notch strain, Campbell rotor whirl, and GEVS/Steinberg random fatigue',
        {
            'neuber_mpa': round(neuber.local_stress_mpa, 2),
            'rotor_1st_rpm': round(rotor.jeffcott_1st_rpm, 1),
            'gevs_grms': round(gevs.g_rms, 2),
        },
    )


def _task_22_cam_setup_swarf_mcp_v8(server: Any) -> BenchV5TaskResult:
    from kenforma.cam.swarf_5axis import generate_5axis_swarf_toolpath

    lpbf = _mcp_call(
        server, 'kenforma_lpbf_process_window',
        {'evaluate': {'laser_power_w': 280.0, 'scan_speed_mm_s': 1200.0, 'hatch_spacing_mm': 0.12, 'layer_thickness_mm': 0.03, 'alloy': 'ti6al4v'}},
    )
    pump = _mcp_call(
        server, 'kenforma_pump_system_npsh',
        {
            'pump': {'shutoff_head_m': 40.0, 'head_coeff_k': 0.0005, 'bep_flow_lpm': 200.0},
            'system': {'static_head_m': 10.0, 'friction_coeff_k': 0.0004},
        },
    )
    lower = [(0.0, 0.0, 0.0), (25.0, 0.0, 0.0), (50.0, 0.0, 0.0), (75.0, 0.0, 0.0)]
    upper = [(0.0, 5.0, 20.0), (25.0, 5.0, 20.0), (50.0, 5.0, 20.0), (75.0, 5.0, 20.0)]
    swarf = generate_5axis_swarf_toolpath(lower, upper, 10.0 * mm, 25.0 * mm, kinematics='trunnion_AC')
    lpbf_eval = lpbf.get('evaluate', {})
    pump_op = pump.get('result', {})
    ok = (
        lpbf.get('ok') is True
        and lpbf_eval.get('ved_j_mm3', 0.0) > 0.0
        and pump.get('ok') is True
        and pump_op.get('operating_flow_lpm', 0.0) > 0.0
        and swarf.gouge_free is True
        and 'G43.4' in swarf.gcode
    )
    return BenchV5TaskResult(
        '22_cam_setup_swarf_mcp_v8', 'CAM/MCP v8', ok,
        'Invoked MCP v8 LPBF & pump JSON-RPC tools and generated 5-axis G43.4 swarf G-code',
        {
            'lpbf_regime': lpbf_eval.get('regime'),
            'pump_flow_lpm': round(float(pump_op.get('operating_flow_lpm', 0.0)), 2),
            'swarf_len_mm': round(swarf.total_path_length_mm, 2),
        },
    )


def _task_23_kinematic_cpk_balloon_fcf() -> BenchV5TaskResult:
    from kenforma.drawing.auto_balloon_fcf import (
        BalloonAnchor,
        layout_bom_balloons,
        parse_and_validate_fcf,
    )
    from kenforma.tolerance.mechanism_stackup import (
        analyze_four_bar_transmission,
        analyze_slider_crank_tolerance,
    )
    from kenforma.tolerance.statistical_cpk import (
        ToleranceContributor,
        analyze_statistical_stackup,
        optimize_tolerance_allocation,
    )

    sc = analyze_slider_crank_tolerance(25.0 * mm, 0.05 * mm, 100.0 * mm, 0.08 * mm, 60.0, samples=1000)
    fb = analyze_four_bar_transmission(100.0 * mm, 40.0 * mm, 90.0 * mm, 70.0 * mm, 60.0, (0.05,) * 4, samples=1000)
    contribs = [
        ToleranceContributor('A', 20.0 * mm, 0.10 * mm, cost_b=1.0, min_tol=0.02 * mm, max_tol=0.25 * mm),
        ToleranceContributor('B', 30.0 * mm, 0.10 * mm, cost_b=2.0, min_tol=0.02 * mm, max_tol=0.25 * mm),
    ]
    st = analyze_statistical_stackup(contribs, 49.7 * mm, 50.3 * mm, n_samples=5000, seed=42)
    opt = optimize_tolerance_allocation(contribs, 0.14 * mm)
    bal = layout_bom_balloons(
        [BalloonAnchor(1, 20.0, 30.0), BalloonAnchor(2, 60.0, 40.0), BalloonAnchor(3, 80.0, 20.0)],
        (0.0, 0.0, 100.0, 60.0),
    )
    fcf = parse_and_validate_fcf({'characteristic': 'position', 'tolerance_mm': 0.1, 'diameter_zone': True, 'material_modifier': 'MMC', 'datums': ['A', 'B']})
    ok = (
        sc.rss_3sigma_mm > 0.0
        and fb.is_grashof is True
        and st.cpk > 1.0
        and opt.feasible is True
        and bal.crossing_count == 0
        and fcf.valid is True
    )
    return BenchV5TaskResult(
        '23_kinematic_cpk_balloon_fcf', 'Tolerance/Drawing', ok,
        'Propagated kinematic stack-up, optimized Cpk tolerances, laid out balloons & FCF',
        {'cpk': round(st.cpk, 3), 'opt_savings_pct': round(opt.cost_savings_pct, 2), 'balloons': len(bal.balloons)},
    )


def _task_24_compressible_valve_pcb_am_supports() -> BenchV5TaskResult:
    from kenforma.additive.supports_warpage import (
        assess_thermal_warpage_risk,
        classify_overhangs,
        estimate_support_plan,
        warpage_material_preset,
    )
    from kenforma.physics.compressible_valve import (
        analyze_isentropic_nozzle,
        analyze_normal_shock,
        size_gas_control_valve,
    )
    from kenforma.routing.pcb_thermal_emi import (
        analyze_emi_shielding,
        analyze_pcb_trace,
        analyze_thermal_via_array,
    )

    noz = analyze_isentropic_nozzle(20.0 * mm, 500.0, 300.0, 100.0)
    shk = analyze_normal_shock(2.0, 1.4)
    vlv = size_gas_control_valve(400.0, 500.0, 350.0, 300.0, gas='air')
    tr = analyze_pcb_trace(1.0 * mm, 0.035 * mm, 50.0 * mm, current_a=2.0)
    via = analyze_thermal_via_array(9, 0.3 * mm, 0.025 * mm, 1.6 * mm, power_w=2.0)
    emi = analyze_emi_shielding(1.5 * mm, 1e8, material='aluminum')

    verts = np.array([[0, 0, 10], [20, 0, 10], [20, 20, 10], [0, 20, 10]], dtype=float)
    faces = np.array([[0, 2, 1], [0, 3, 2]], dtype=int)
    ovh = classify_overhangs(verts, faces, critical_angle_deg=45.0)
    sup = estimate_support_plan(ovh, style='tree')
    warp = assess_thermal_warpage_risk(warpage_material_preset('Ti6Al4V', preheat_temp_c=150.0, max_scan_length=40.0 * mm))
    ok = (
        noz.is_choked is True
        and shk.m2 < 1.0
        and vlv.cv_gpm > 0.0
        and tr.temp_rise_c > 0.0
        and via.delta_t_c > 0.0
        and emi.effective_se_db > 40.0
        and ovh.overhang_face_count == 2
        and sup.support_volume_mm3 > 0.0
        and warp.risk_grade in ('LOW', 'MODERATE', 'HIGH')
    )
    return BenchV5TaskResult(
        '24_compressible_valve_pcb_am_supports', 'Fluid/PCB/AM', ok,
        'Solved choked nozzle/shock/Cv valve, PCB thermal/EMI & AM overhang/warpage',
        {'valve_cv': round(vlv.cv_gpm, 3), 'emi_se_db': round(emi.effective_se_db, 1), 'warp_grade': warp.risk_grade},
    )


def _task_25_splines_sheet_dxf_plm_trace(ws: Path) -> BenchV5TaskResult:
    from kenforma.plm.requirements_trace import Requirement, TraceLink, evaluate_digital_thread
    from kenforma.sheet_metal.occ_flange_builder import (
        SheetMetalEnclosureSpec,
        compute_enclosure_flat_pattern,
        export_flat_pattern_dxf,
    )
    from kenforma.toolbox.splines_couplings import (
        FlangedCouplingSpec,
        InvoluteSplineSpec,
        analyze_flanged_coupling,
        analyze_involute_spline,
    )

    spl = analyze_involute_spline(InvoluteSplineSpec(2.0 * mm, 20, 30.0 * mm), torque_nm=250.0)
    cpl = analyze_flanged_coupling(
        FlangedCouplingSpec(40.0 * mm, 100.0 * mm, 10.0 * mm, 6, 15.0 * mm, 50.0 * mm, 12.0 * mm, 8.0 * mm),
        torque_nm=400.0,
    )
    flat = compute_enclosure_flat_pattern(
        SheetMetalEnclosureSpec(120.0 * mm, 80.0 * mm, 25.0 * mm, 2.0 * mm, 3.0 * mm)
    )
    dxf = export_flat_pattern_dxf(flat, ws / 'enclosure_v5.dxf')
    reqs = [
        Requirement('REQ-01', 'Spline wear safety factor', 'mechanical', 'high'),
        Requirement('REQ-02', 'Enclosure flat DXF generated', 'manufacturing', 'high'),
    ]
    links = [
        TraceLink('REQ-01', ('DriveShaft',), 'TEST-SPLINE', 'pass', margin_pct=25.0),
        TraceLink('REQ-02', ('HousingFlange',), 'TEST-DXF', 'pass', margin_pct=100.0),
    ]
    mat = evaluate_digital_thread('KenformaV5', 'A', reqs, links)
    ok = (
        spl.passed is True
        and cpl.passed is True
        and Path(dxf.path).is_file()
        and mat.compliant is True
        and mat.coverage_pct == 100.0
    )
    return BenchV5TaskResult(
        '25_splines_sheet_dxf_plm_trace', 'Toolbox/Sheet/PLM', ok,
        'Verified ISO 4156 spline/coupling, R12 sheet-metal DXF, and 100% PLM digital thread',
        {'spline_wear_sf': round(spl.wear_safety_factor, 2), 'dxf_entities': dxf.entity_count, 'plm_cov_pct': mat.coverage_pct},
    )


def run_autonomous_bench_v5(workspace_dir: str | Path) -> BenchV5SuiteResult:
    """Execute all 25 deterministic closed-loop multi-discipline engineering tasks."""
    from kenforma.mcp import KenformaMCPServer

    ws = Path(workspace_dir)
    ws.mkdir(parents=True, exist_ok=True)
    server = KenformaMCPServer(ws, allow_occ=False)

    v4 = run_autonomous_bench_v4(ws / 'v4_core')
    tasks_v4 = tuple(
        BenchV5TaskResult(t.task_id, t.discipline, t.passed, t.summary, t.outputs) for t in v4.tasks
    )
    tasks_new = (
        _task_21_plasticity_rotordynamics_psd(),
        _task_22_cam_setup_swarf_mcp_v8(server),
        _task_23_kinematic_cpk_balloon_fcf(),
        _task_24_compressible_valve_pcb_am_supports(),
        _task_25_splines_sheet_dxf_plm_trace(ws),
    )
    tasks = tasks_v4 + tasks_new
    passed = sum(1 for t in tasks if t.passed)
    total = len(tasks)
    return BenchV5SuiteResult(
        tasks=tasks,
        passed_count=passed,
        total_count=total,
        pass_rate_pct=100.0 * passed / total,
    )
