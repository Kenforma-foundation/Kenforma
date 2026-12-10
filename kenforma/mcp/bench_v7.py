"""AI-Native Closed-Loop Autonomous Engineering Benchmark v7 (35 Multi-Discipline Tasks).

Executes 35 deterministic pure-Python closed-loop tasks over ``KenformaMCPServer``
stdio JSON-RPC 2.0 and all shipped Kenforma CAD/CAE/CAM/Routing/AM/Drawing/PLM
engines (Sprints 1–54) with zero OCC, PyQt6, OpenGL, or LLM imports and zero
wall-clock timing checks.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from kenforma.mcp.bench_v6 import run_autonomous_bench_v6
from kenforma.units import mm

__all__ = [
    'BenchV7SuiteResult',
    'BenchV7TaskResult',
    'run_autonomous_bench_v7',
]


@dataclass(frozen=True)
class BenchV7TaskResult:
    """Result of one deterministic autonomous engineering benchmark v7 task."""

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
class BenchV7SuiteResult:
    """Aggregated 35-task autonomous engineering benchmark v7 scorecard."""

    tasks: tuple[BenchV7TaskResult, ...]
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
    return json.loads(resp['result']['content'][0]['text'])


def _task_31_mcp_v11_jsonrpc_suite(server: Any) -> BenchV7TaskResult:
    list_resp = server.handle_request({'jsonrpc': '2.0', 'id': 0, 'method': 'tools/list', 'params': {}})
    n_tools = len(list_resp['result']['tools'])
    hx = _mcp_call(
        server, 'kenforma_heat_exchanger_sizing',
        {
            'shell_id_mm': 200.0, 'tube_od_mm': 16.0, 'tube_wall_mm': 1.5,
            'tube_pitch_mm': 22.0, 'tube_length_mm': 1500.0, 'baffle_spacing_mm': 120.0,
            'hot_mass_flow_kg_s': 2.5, 'hot_t_in_c': 85.0, 'hot_t_out_c': 55.0,
            'cold_mass_flow_kg_s': 3.0, 'cold_t_in_c': 20.0, 'cold_t_out_c': 45.0,
        },
    )
    roll = _mcp_call(
        server, 'kenforma_roll_hydroforming',
        {
            'mode': 'roll_forming',
            'spec': {'leg_height_mm': 40.0, 'thickness_mm': 1.5, 'bend_radius_mm': 3.0, 'final_angle_deg': 90.0, 'station_pitch_mm': 250.0},
        },
    )
    hydro = _mcp_call(
        server, 'kenforma_roll_hydroforming',
        {
            'mode': 'hydroforming',
            'spec': {'outer_diameter_mm': 60.0, 'wall_thickness_mm': 2.0, 'tube_length_mm': 400.0, 'target_corner_radius_mm': 8.0},
        },
    )
    ok = (
        n_tools >= 68
        and hx.get('ok') is True and hx['result']['overall_u_w_m2k'] > 0.0
        and roll.get('ok') is True and roll['result']['n_stations'] >= 2
        and hydro.get('ok') is True and hydro['result']['burst_pressure_mpa'] > hydro['result']['yield_pressure_mpa']
    )
    return BenchV7TaskResult(
        '31_mcp_v11_jsonrpc_suite', 'MCP v11', ok,
        'Verified >=68 MCP tools and closed-loop HX & roll/hydroforming RPCs',
        {'n_tools': n_tools, 'hx_u': round(hx['result']['overall_u_w_m2k'], 1), 'roll_stations': roll['result']['n_stations']},
    )


def _task_32_bevel_manifold_robot_arm() -> BenchV7TaskResult:
    from kenforma.assembly.occ_robot_arm import (
        compute_static_joint_torques,
        default_6dof_industrial_arm,
        forward_kinematics,
    )
    from kenforma.physics.occ_hydraulic_manifold import (
        ManifoldBlockSpec,
        ManifoldBoreSpec,
        analyze_hydraulic_manifold,
    )
    from kenforma.toolbox.occ_bevel_gear import BevelGearPairSpec, analyze_bevel_gear_pair

    bev = analyze_bevel_gear_pair(BevelGearPairSpec(3.0 * mm, 18, 36, 18.0 * mm, pinion_torque_nm=60.0))
    man = analyze_hydraulic_manifold(
        ManifoldBlockSpec(
            120.0 * mm, 80.0 * mm, 60.0 * mm,
            (
                ManifoldBoreSpec('P_main', (0.0 * mm, 25.0 * mm, 30.0 * mm), (100.0 * mm, 25.0 * mm, 30.0 * mm), 10.0 * mm, 'P'),
                ManifoldBoreSpec('T_main', (0.0 * mm, 55.0 * mm, 30.0 * mm), (100.0 * mm, 55.0 * mm, 30.0 * mm), 10.0 * mm, 'T'),
            ),
            working_pressure_mpa=21.0, flow_rate_lpm=30.0,
        )
    )
    arm = default_6dof_industrial_arm()
    fk = forward_kinematics(arm, (0.0, 35.0, -45.0, 0.0, 30.0, 0.0))
    tq = compute_static_joint_torques(arm, (0.0, 35.0, -45.0, 0.0, 30.0, 0.0))
    ok = (
        bev.face_width_ok is True and bev.agma_contact_stress_mpa > 0.0
        and man.passes_design is True and man.breakout_risk is False
        and fk.manipulability > 0.0 and tq.max_abs_torque_nm > 0.0
    )
    return BenchV7TaskResult(
        '32_bevel_manifold_robot_arm', 'Toolbox/Fluid/Robotics', ok,
        'Sized bevel gear mesh, hydraulic manifold breakout/Lamé & 6-DOF robot FK/torques',
        {'bevel_wt_n': round(bev.tangential_force_n, 1), 'manifold_sf': round(man.lame_safety_factor, 2), 'arm_max_nm': round(tq.max_abs_torque_nm, 2)},
    )


def _task_33_sandwich_ballscrew_trochoidal() -> BenchV7TaskResult:
    from kenforma.cam.trochoidal_hsc import generate_trochoidal_slot_toolpath, optimize_radial_chip_thinning
    from kenforma.fem.sandwich_panel import SandwichPanelSpec, analyze_sandwich_panel
    from kenforma.toolbox.ballscrew_linear import (
        BallScrewSpec,
        LinearGuideSpec,
        analyze_ball_screw,
        analyze_linear_guide,
    )

    sw = analyze_sandwich_panel(SandwichPanelSpec(500.0 * mm, 100.0 * mm, 1.0 * mm, 20.0 * mm, 1200.0, 'nomex_honeycomb'))
    bs = analyze_ball_screw(BallScrewSpec(25.0 * mm, 21.0 * mm, 10.0 * mm, 600.0 * mm, 22000.0), axial_load_n=2500.0, operating_rpm=1200.0)
    lg = analyze_linear_guide(LinearGuideSpec(30000.0, 50000.0), radial_load_n=3000.0)
    rct = optimize_radial_chip_thinning(10.0 * mm, 1.0 * mm, 15.0 * mm, 35.0 * mm, 4, material='steel_4140')
    tr = generate_trochoidal_slot_toolpath(60.0 * mm, 16.0 * mm, 10.0 * mm, 10.0 * mm, 1.0 * mm, 5.0 * mm)
    ok = (
        sw.passes_design is True and sw.dimpling_critical_mpa is not None
        and bs.buckling_safety_factor > 1.0 and lg.l10_km > 0.0
        and rct.chip_thinning_factor > 1.0 and 'G03' in tr.gcode
    )
    return BenchV7TaskResult(
        '33_sandwich_ballscrew_trochoidal', 'FEM/Motion/CAM', ok,
        'Verified sandwich wrinkling/dimpling, ISO 3408 ball-screw/rail & trochoidal HSC G-code',
        {'sandwich_sf': round(sw.min_safety_factor, 2), 'ballscrew_sf': round(bs.buckling_safety_factor, 2), 'rctf': round(rct.chip_thinning_factor, 3)},
    )


def _task_34_airfoil_pneumatic_breakeven_svg() -> BenchV7TaskResult:
    from kenforma.additive.process_breakeven import PartManufacturingSpec, evaluate_manufacturing_processes
    from kenforma.drawing.weld_bend_table import (
        BendTableRow,
        SurfaceFinishSpec,
        WeldMapRow,
        compile_bend_table,
        compile_weld_map,
        evaluate_surface_finish,
    )
    from kenforma.physics.occ_airfoil_wing import size_wing_planform
    from kenforma.physics.pneumatic_actuator import PneumaticCylinderSpec, analyze_pneumatic_cylinder

    wing = size_wing_planform(600.0 * mm, 220.0 * mm, 120.0 * mm, naca_code='2412', airspeed_m_s=45.0, alpha_deg=4.0)
    pneu = analyze_pneumatic_cylinder(PneumaticCylinderSpec(50.0 * mm, 20.0 * mm, 200.0 * mm))
    mfg = evaluate_manufacturing_processes(PartManufacturingSpec(25.0, 120.0 * mm, 2.0 * mm, 'polymer'), target_qty=5000)
    sf = evaluate_surface_finish(SurfaceFinishSpec(ra_um=1.6, lay='='))
    bt = compile_bend_table([BendTableRow('B1', 'UP', 90.0, 2.0 * mm, 3.4 * mm)])
    wm = compile_weld_map([WeldMapRow('W1', 'fillet', 5.0 * mm, 120.0 * mm)])
    ok = (
        wing.lift_n > 0.0 and pneu.cushioning_ok is True
        and mfg.recommended_process == 'Injection_Molding'
        and sf.iso_grade == 'N7' and '<g' in bt.svg_group and '<g' in wm.svg_group
    )
    return BenchV7TaskResult(
        '34_airfoil_pneumatic_breakeven_svg', 'Aero/Fluid/AM/Draw', ok,
        'Sized NACA 2412 wing, ISO 6358 cylinder, 3DP/IM breakeven & ISO 1302/bend/weld SVG',
        {'wing_lift_n': round(wing.lift_n, 1), 'pneu_scfm': round(pneu.air_consumption_scfm, 3), 'mfg_winner': mfg.recommended_process},
    )


def _task_35_lca_srs_fixture321_hv_creepage() -> BenchV7TaskResult:
    from kenforma.fem.shock_isolation import ShockIsolatorSpec, size_shock_isolator_mount
    from kenforma.plm.embodied_carbon_lca import LCAPartSpec, evaluate_bom_carbon_lca
    from kenforma.routing.hv_creepage_crosstalk import analyze_harness_crosstalk, analyze_iec60664_insulation
    from kenforma.tolerance.fixture_locator_321 import FeatureTargetSpec, build_round_diamond_pin_fixture

    lca = evaluate_bom_carbon_lca(
        'Actuator', 'A',
        [LCAPartSpec('PN-1', 'Housing', 'al_6061_recycled', 'cnc_3axis', 1.2, qty=2, buy_to_fly_ratio=2.0)],
    )
    iso = size_shock_isolator_mount(ShockIsolatorSpec(10.0, 4, 22.0, 0.12, 40.0, 11.0, 25.0, 40.0 * mm))
    fix = build_round_diamond_pin_fixture(
        ((0.0 * mm, 0.0 * mm), (100.0 * mm, 0.0 * mm), (50.0 * mm, 80.0 * mm)), 0.02 * mm,
        (10.0 * mm, 10.0 * mm), 0.03 * mm, (90.0 * mm, 10.0 * mm), 0.03 * mm,
        targets=(FeatureTargetSpec('Bore', (50.0 * mm, 40.0 * mm, 25.0 * mm)),),
    )
    hv = analyze_iec60664_insulation(400.0, 4.0, pollution_degree=2, material_group='II', actual_clearance=5.0 * mm, actual_creepage=8.0 * mm)
    xt = analyze_harness_crosstalk(1.0 * mm, 5.0 * mm, 10.0 * mm, 300.0 * mm, 12.0, 10.0)
    ok = (
        lca.total_co2e_kg > 0.0 and 0.0 < lca.weighted_mci <= 1.0
        and iso.passes_design is True and fix.feature_errors[0].rss_3d_mm > 0.0
        and hv.compliant is True and xt.next_coupling_db < 0.0
    )
    return BenchV7TaskResult(
        '35_lca_srs_fixture321_hv_creepage', 'PLM/FEM/Tol/HV', ok,
        'Audited CO2e LCA, shock SRS isolation, 3-2-1 fixture Jacobian & IEC 60664 HV creepage',
        {'co2e_kg': round(lca.total_co2e_kg, 2), 'iso_g': round(iso.transmitted_peak_g, 2), 'hv_ok': hv.compliant},
    )


def run_autonomous_bench_v7(workspace_dir: str | Path) -> BenchV7SuiteResult:
    """Execute all 35 deterministic closed-loop multi-discipline engineering tasks."""
    from kenforma.mcp import KenformaMCPServer

    ws = Path(workspace_dir)
    ws.mkdir(parents=True, exist_ok=True)
    server = KenformaMCPServer(ws, allow_occ=False)

    v6 = run_autonomous_bench_v6(ws / 'v6_core')
    tasks_v6 = tuple(
        BenchV7TaskResult(t.task_id, t.discipline, t.passed, t.summary, t.outputs) for t in v6.tasks
    )
    tasks_new = (
        _task_31_mcp_v11_jsonrpc_suite(server),
        _task_32_bevel_manifold_robot_arm(),
        _task_33_sandwich_ballscrew_trochoidal(),
        _task_34_airfoil_pneumatic_breakeven_svg(),
        _task_35_lca_srs_fixture321_hv_creepage(),
    )
    tasks = tasks_v6 + tasks_new
    passed = sum(1 for t in tasks if t.passed)
    total = len(tasks)
    return BenchV7SuiteResult(
        tasks=tasks,
        passed_count=passed,
        total_count=total,
        pass_rate_pct=100.0 * passed / total,
    )
