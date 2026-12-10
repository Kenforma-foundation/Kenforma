"""AI-Native Closed-Loop Autonomous Engineering Benchmark v12 (60 Multi-Discipline Tasks).

Executes 60 deterministic pure-Python closed-loop tasks over ``KenformaMCPServer``
stdio JSON-RPC 2.0 and all shipped Kenforma CAD/CAE/CAM/Routing/AM/Drawing/PLM/Export
engines (Sprints 1–79) with zero OCC, PyQt6, OpenGL, or LLM imports and zero
wall-clock timing checks.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

import numpy as np

from kenforma.mcp.bench_v11 import run_autonomous_bench_v11
from kenforma.units import meter, mm

__all__ = [
    'BenchV12SuiteResult',
    'BenchV12TaskResult',
    'run_autonomous_bench_v12',
]


@dataclass(frozen=True)
class BenchV12TaskResult:
    """Result of one deterministic autonomous engineering benchmark v12 task."""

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
class BenchV12SuiteResult:
    """Aggregated 60-task autonomous engineering benchmark v12 scorecard."""

    tasks: tuple[BenchV12TaskResult, ...]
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


def _task_56_mcp_v18_jsonrpc_suite(server: Any) -> BenchV12TaskResult:
    list_resp = server.handle_request({'jsonrpc': '2.0', 'id': 0, 'method': 'tools/list', 'params': {}})
    n_tools = len(list_resp['result']['tools'])
    imp = _mcp_call(
        server, 'kenforma_pump_impeller_sizing',
        {
            'inlet_diameter_mm': 80.0, 'outlet_diameter_mm': 200.0,
            'inlet_blade_width_mm': 24.0, 'outlet_blade_width_mm': 12.0,
            'hub_diameter_mm': 42.0, 'bore_diameter_mm': 24.0,
        },
    )
    bel = _mcp_call(server, 'kenforma_belleville_stack_sizing', {'preset': 'din2093_a50_series4'})
    tm = _mcp_call(
        server, 'kenforma_turn_mill_caxis',
        {
            'mode': 'polar',
            'spec': {'stock_diameter_mm': 50.0, 'across_flats_mm': 40.0, 'flat_length_mm': 20.0, 'cutter_diameter_mm': 12.0, 'n_sides': 6},
        },
    )
    ok = bool(
        n_tools >= 110
        and imp['actual_head_m'] > 10.0 and bel['n_total_discs'] == 4
        and any('G12.1' in line for line in tm['gcode_lines'])
    )
    return BenchV12TaskResult(
        '56_mcp_v18_jsonrpc_suite', 'MCP v18', ok,
        'Verified >=110 MCP tools and closed-loop impeller, Belleville & G12.1 turn-mill RPCs',
        {'n_tools': n_tools, 'imp_head_m': round(float(imp['actual_head_m']), 1), 'bel_n': round(float(bel['stack_nominal_force_n']), 1)},
    )


def _task_57_flexure_copv_hoist_hpdc() -> BenchV12TaskResult:
    from kenforma.assembly.occ_flexure_stage import FlexureStageSpec, analyze_flexure_stage
    from kenforma.fem.copv_netting import COPVSpec, analyze_copv_vessel
    from kenforma.mold.die_casting_pq2 import DieCastingPQ2Spec, analyze_die_casting_pq2
    from kenforma.toolbox.wire_rope_hoist import WireRopeHoistSpec, analyze_wire_rope_hoist

    flex = analyze_flexure_stage(FlexureStageSpec())
    copv = analyze_copv_vessel(COPVSpec('t1000g_carbon', 150.0 * mm, 500.0 * mm, 30.0 * mm, 35.0))
    hoist = analyze_wire_rope_hoist(WireRopeHoistSpec(construction='6x19_iwrc_eips', rope_diameter_mm=16.0, hook_load_kn=80.0))
    hpdc = analyze_die_casting_pq2(DieCastingPQ2Spec(
        wall_thickness=2.5 * mm, cavity_volume_cm3=180.0, projected_area_cm2=240.0,
        plunger_diameter=65.0 * mm, shot_sleeve_length=420.0 * mm,
    ))
    ok = bool(
        flex.passes_design is True and flex.first_resonant_freq_hz > 100.0
        and copv.passes_burst is True and copv.helical_thickness_mm > 0.0
        and hoist.d_over_d_ok is True and hpdc.target_fill_time_ms > 0.0
    )
    return BenchV12TaskResult(
        '57_flexure_copv_hoist_hpdc', 'Flexure/COPV/Hoist/Mold', ok,
        'Verified nanopositioning flexure, COPV netting, ASME B30 hoist & NADCA P-Q^2 HPDC',
        {'flex_fn_hz': round(float(flex.first_resonant_freq_hz), 1), 'copv_pvw_km': round(float(copv.pv_over_w_km), 1), 'hpdc_ms': round(float(hpdc.target_fill_time_ms), 1)},
    )


def _task_58_dish_subsea_grinding_piezo() -> BenchV12TaskResult:
    from kenforma.cam.grinding_thermal import GrindingThermalSpec, analyze_grinding_thermal
    from kenforma.fem.piezo_actuator import PiezoStackSpec, analyze_piezo_stack
    from kenforma.physics.occ_parabolic_dish import ParabolicDishSpec, analyze_parabolic_dish
    from kenforma.physics.subsea_hydrodynamics import BuoyancyStabilitySpec, PressureHullSpec, analyze_pressure_hull_implosion, analyze_subsea_buoyancy

    dish = analyze_parabolic_dish(ParabolicDishSpec())
    buoy = analyze_subsea_buoyancy(BuoyancyStabilitySpec(1.2, 1150.0, 0.5, 0.35))
    hull = analyze_pressure_hull_implosion(PressureHullSpec('sphere', 600.0 * mm, 22.0 * mm, 'ti_6al_4v', 2000.0))
    grind = analyze_grinding_thermal(GrindingThermalSpec(
        material='bearing_steel_52100', wheel='cbn_vitrified', wheel_diameter_mm=250.0,
        wheel_speed_m_s=35.0, work_speed_m_min=15.0, depth_of_cut_mm=0.015, grinding_width_mm=20.0,
    ))
    piezo = analyze_piezo_stack(PiezoStackSpec(0.1 * mm, 10.0 * mm, 10.0 * mm))
    ok = bool(
        dish.net_gain_dbi > 35.0 and buoy.is_stable is True
        and hull.governing_collapse_mpa > hull.operating_pressure_mpa
        and grind.grinding_power_kw > 0.0 and piezo.free_stroke_um > 0.0 and piezo.blocked_force_n > 0.0
    )
    return BenchV12TaskResult(
        '58_dish_subsea_grinding_piezo', 'RF/Marine/CAM/Piezo', ok,
        'Audited parabolic dish RF, subsea hull implosion, grinding burn limit & piezo stack',
        {'dish_dbi': round(float(dish.net_gain_dbi), 1), 'hull_depth_m': round(float(hull.crush_depth_m), 0), 'piezo_um': round(float(piezo.free_stroke_um), 1)},
    )


def _task_59_sixsigma_gagerr_waam_conveying() -> BenchV12TaskResult:
    from kenforma.additive.waam_ded_process import WAAMProcessSpec, analyze_waam_ded_process
    from kenforma.plm.six_sigma_warranty import ProcessStepSpec, SixSigmaWarrantySpec, analyze_six_sigma_warranty
    from kenforma.routing.pneumatic_conveying import CycloneSeparatorSpec, PneumaticConveyingSpec, analyze_cyclone_separator, analyze_pneumatic_conveying
    from kenforma.tolerance.gage_rr_gum import GUMComponentSpec, analyze_gage_rr_anova, analyze_gum_uncertainty

    coq = analyze_six_sigma_warranty(
        SixSigmaWarrantySpec(product_name='Actuator'),
        [ProcessStepSpec(name='CNC', first_pass_yield=0.98), ProcessStepSpec(name='Asm', first_pass_yield=0.99)],
    )
    rng = np.random.default_rng(80)
    parts_true = np.linspace(10.0, 10.9, 10)
    meas = parts_true[None, :, None] + rng.normal(0.0, 0.005, size=(3, 10, 2))
    grr = analyze_gage_rr_anova(meas, tolerance_width=1.0)
    gum = analyze_gum_uncertainty([GUMComponentSpec('Cal', value=0.005), GUMComponentSpec('Res', value=0.002)])
    waam = analyze_waam_ded_process(WAAMProcessSpec(alloy='er70s6_steel'))
    conv = analyze_pneumatic_conveying(PneumaticConveyingSpec(100.0 * mm, 30.0 * meter, 6.0 * meter, 0.4))
    cyc = analyze_cyclone_separator(CycloneSeparatorSpec(400.0 * mm, conv.airflow_m3_s))
    ok = bool(
        coq.rolled_throughput_yield > 0.96 and grr.sigma_grr > 0.0
        and gum.expanded_uncertainty_u > gum.combined_standard_uncertainty_uc > 0.0
        and waam.deposition_rate_kg_hr > 0.0 and cyc.cut_size_d50_um > 0.0
    )
    return BenchV12TaskResult(
        '59_sixsigma_gagerr_waam_conveying', 'PLM/MSA/WAAM/Convey', ok,
        'Audited Six-Sigma COQ, ANOVA Gage R&R/GUM, WAAM DED t8/5 & pneumatic conveying/cyclone',
        {'rty': round(float(coq.rolled_throughput_yield), 4), 'grr_pct': round(float(grr.pct_grr_study_var), 2), 'cyc_d50_um': round(float(cyc.cut_size_d50_um), 2)},
    )


def _task_60_cubesat_fuelcell_preflight_dossier_dashboard(workspace_dir: Path) -> BenchV12TaskResult:
    from kenforma.assembly.hero_cubesat_6u import CubeSat6USpec, analyze_cubesat_6u
    from kenforma.export.cad_preflight_gate import preflight_step_file
    from kenforma.export.calc_dossier import CalcDossierSpec, CalcEquationCheck, CalcInput, CalcSection, compile_calc_dossier, verify_calc_dossier_signature
    from kenforma.export.html_dashboard import CostBreakdownItem, DashboardKPI, DashboardTableRow, EngineeringDashboardSpec, MarginBarItem, compile_html_dashboard
    from kenforma.physics.fuel_cell_stack import PEMFuelCellSpec, analyze_pem_fuel_cell_stack

    sat = analyze_cubesat_6u(CubeSat6USpec())
    fc = analyze_pem_fuel_cell_stack(PEMFuelCellSpec(n_cells=80, active_area_cm2=200.0))

    step_path = workspace_dir / 'cubesat.step'
    step_path.write_text("ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\n#1=CARTESIAN_POINT('',(0.,0.,0.));\nENDSEC;\nEND-ISO-10303-21;\n", encoding='utf-8')
    pf = preflight_step_file(step_path)

    dossier = compile_calc_dossier(CalcDossierSpec(
        document_id='CALC-80', title='6U CubeSat Audit', part_number='KF-6U-100', revision='A', author='Kenforma',
        sections=(CalcSection(
            'S1', 'Launch', 'Structural',
            inputs=(CalcInput('Mass', 'm', sat.total_mass_kg, 'kg'),),
            checks=(CalcEquationCheck('C1', 'Axial Stress', 'sigma = m*g*G/A', sat.launch_axial_stress_mpa, 275.0, 'MPa'),),
        ),),
    ))
    dash = compile_html_dashboard(EngineeringDashboardSpec(
        '6U CubeSat Bus', 'KF-6U-100', 'A',
        kpis=(DashboardKPI('K1', 'Mass', sat.total_mass_kg, 'kg', '<= 12.0 kg', 'PASS'),),
        margins=(MarginBarItem('Chassis', 'STRUCTURAL', 2.4, 1.5),),
        cost_items=(CostBreakdownItem('Structure', 12000.0, 3.2, 85.0),),
        rows=(DashboardTableRow('R1', '6U Envelope', 'MECH', '100x226.3x366 mm', 'PASS', 'CDS'),),
    ))
    ok = bool(
        sat.passes_design is True and len(sat.bom) == 8
        and fc.stack_voltage_v > 40.0 and pf.passed is True
        and dossier.overall_status == 'PASS' and verify_calc_dossier_signature(json.dumps(dossier.to_dict())) is True
        and dash.html5.startswith('<!DOCTYPE html>') and dash.overall_status == 'PASS'
    )
    return BenchV12TaskResult(
        '60_cubesat_fuelcell_preflight_dossier_dashboard', 'Hero/FC/Export', ok,
        'Sized 6U CubeSat, PEM fuel cell, STEP preflight gate, SHA-256 calc dossier & HTML5 dashboard',
        {'sat_mass_kg': round(float(sat.total_mass_kg), 2), 'fc_kw': round(float(fc.net_power_kw), 2), 'dash_status': dash.overall_status},
    )


def run_autonomous_bench_v12(workspace_dir: str | Path) -> BenchV12SuiteResult:
    """Execute all 60 deterministic closed-loop multi-discipline engineering tasks."""
    from kenforma.mcp import KenformaMCPServer

    ws = Path(workspace_dir)
    ws.mkdir(parents=True, exist_ok=True)
    server = KenformaMCPServer(ws, allow_occ=False)

    v11 = run_autonomous_bench_v11(ws / 'v11_core')
    tasks_v11 = tuple(
        BenchV12TaskResult(t.task_id, t.discipline, t.passed, t.summary, t.outputs) for t in v11.tasks
    )
    tasks_new = (
        _task_56_mcp_v18_jsonrpc_suite(server),
        _task_57_flexure_copv_hoist_hpdc(),
        _task_58_dish_subsea_grinding_piezo(),
        _task_59_sixsigma_gagerr_waam_conveying(),
        _task_60_cubesat_fuelcell_preflight_dossier_dashboard(ws),
    )
    tasks = tasks_v11 + tasks_new
    passed = sum(1 for t in tasks if t.passed)
    total = len(tasks)
    return BenchV12SuiteResult(
        tasks=tasks,
        passed_count=passed,
        total_count=total,
        pass_rate_pct=100.0 * passed / total,
    )
