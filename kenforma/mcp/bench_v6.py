"""AI-Native Closed-Loop Autonomous Engineering Benchmark v6 (30 Multi-Discipline Tasks).

Executes 30 deterministic pure-Python closed-loop tasks over ``KenformaMCPServer``
stdio JSON-RPC 2.0 and all shipped Kenforma CAD/CAE/CAM/Routing/AM/Drawing/PLM
engines (Sprints 1–49) with zero OCC, PyQt6, OpenGL, or LLM imports and zero
wall-clock timing checks.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
from typing import Any

import numpy as np

from kenforma.mcp.bench_v5 import run_autonomous_bench_v5
from kenforma.units import mm

__all__ = [
    'BenchV6SuiteResult',
    'BenchV6TaskResult',
    'run_autonomous_bench_v6',
]


@dataclass(frozen=True)
class BenchV6TaskResult:
    """Result of one deterministic autonomous engineering benchmark v6 task."""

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
class BenchV6SuiteResult:
    """Aggregated 30-task autonomous engineering benchmark v6 scorecard."""

    tasks: tuple[BenchV6TaskResult, ...]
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


def _task_26_mcp_v9_jsonrpc_suite(server: Any) -> BenchV6TaskResult:
    list_resp = server.handle_request({'jsonrpc': '2.0', 'id': 0, 'method': 'tools/list', 'params': {}})
    n_tools = len(list_resp['result']['tools'])
    rotor = _mcp_call(
        server, 'kenforma_rotordynamics_campbell',
        {
            'spec': {
                'shaft_length_mm': 500.0, 'shaft_diameter_mm': 30.0,
                'disk_outer_diameter_mm': 180.0, 'disk_thickness_mm': 20.0,
                'operating_rpm': 3000.0,
            },
            'n_points': 21,
        },
    )
    valve = _mcp_call(
        server, 'kenforma_control_valve_cv',
        {'mode': 'gas', 'spec': {'mass_flow_kg_hr': 500.0, 'p1_kpa': 800.0, 'p2_kpa': 500.0, 't1_k': 300.0}},
    )
    swarf = _mcp_call(
        server, 'kenforma_swarf_5axis_cam',
        {
            'lower_curve_mm': [[0.0, 0.0, 0.0], [25.0, 0.0, 0.0], [50.0, 0.0, 0.0]],
            'upper_curve_mm': [[0.0, 2.0, 20.0], [25.0, 3.0, 20.0], [50.0, 2.0, 20.0]],
            'tool_diameter_mm': 10.0, 'flute_length_mm': 30.0,
        },
    )
    ok = (
        n_tools >= 56
        and rotor.get('ok') is True
        and rotor['result']['jeffcott_1st_rpm'] > 0.0
        and valve.get('ok') is True
        and valve['result']['cv_gpm'] > 0.0
        and swarf.get('ok') is True
        and swarf['result']['total_path_length_mm'] > 0.0
    )
    return BenchV6TaskResult(
        '26_mcp_v9_jsonrpc_suite', 'MCP v9', ok,
        'Verified >=56 MCP tools and closed-loop rotordynamics, valve Cv & 5-axis swarf RPCs',
        {'n_tools': n_tools, 'rotor_1st_rpm': round(rotor['result']['jeffcott_1st_rpm'], 1), 'valve_cv': round(valve['result']['cv_gpm'], 3)},
    )


def _task_27_hx_creep_brakes_roll_hydro() -> BenchV6TaskResult:
    from kenforma.fem.creep_relaxation import CreepDutyStage, analyze_norton_creep, analyze_robinson_creep_duty, analyze_stress_relaxation
    from kenforma.physics.occ_heat_exchanger import size_shell_and_tube_hx
    from kenforma.sheet_metal.roll_hydroforming import analyze_tube_hydroforming, design_roll_forming_flower
    from kenforma.toolbox.brakes_clutches import (
        DiscBrakeSpec,
        DrumShoeBrakeSpec,
        PlateClutchSpec,
        analyze_disc_brake,
        analyze_drum_shoe_brake,
        analyze_plate_clutch,
    )

    hx = size_shell_and_tube_hx(
        120.0 * mm, 16.0 * mm, 2.0 * mm, 24.0 * mm, 800.0 * mm, 120.0 * mm,
        hot_mass_flow_kg_s=0.8, hot_t_in_c=85.0, hot_t_out_c=55.0,
        cold_mass_flow_kg_s=1.0, cold_t_in_c=20.0, cold_t_out_c=44.0,
    )
    nc = analyze_norton_creep(350.0, 620.0, 'Inconel_718')
    rob = analyze_robinson_creep_duty([CreepDutyStage(350.0, 620.0, 100.0)], 'Inconel_718')
    rel = analyze_stress_relaxation(350.0, 620.0, 500.0, 'Inconel_718')
    clutch = analyze_plate_clutch(PlateClutchSpec(120.0 * mm, 70.0 * mm, 0.30, 0.40))
    disc = analyze_disc_brake(DiscBrakeSpec(150.0 * mm, 100.0 * mm, 45.0, 0.35, 1.2), inertia_kg_m2=2.0, initial_rpm=1000.0)
    drum = analyze_drum_shoe_brake(DrumShoeBrakeSpec(150.0 * mm, 110.0 * mm, 40.0 * mm, 200.0 * mm, 10.0, 120.0, 0.32, 1.0))
    flower = design_roll_forming_flower(40.0 * mm, 1.5 * mm, 3.0 * mm, 90.0, 250.0 * mm)
    hydro = analyze_tube_hydroforming(60.0 * mm, 2.0 * mm, 400.0 * mm, 8.0 * mm)
    ok = (
        hx.overall_u_w_m2k > 0.0 and nc.creep_strain_rate_per_hr > 0.0
        and rob.passes_robinson is True and rel.final_stress_mpa < 350.0
        and clutch.torque_capacity_nm > 0.0 and disc.stopping_time_s > 0.0
        and drum.self_locking is False and flower.n_stations >= 2
        and hydro.burst_pressure_mpa > hydro.yield_pressure_mpa
    )
    return BenchV6TaskResult(
        '27_hx_creep_brakes_roll_hydro', 'Thermal/Creep/Forming', ok,
        'Sized shell-and-tube HX, Inconel 718 creep/relaxation, brakes/clutches & roll/hydroforming',
        {'hx_u': round(hx.overall_u_w_m2k, 1), 'clutch_nm': round(clutch.torque_capacity_nm, 2), 'hydro_burst_mpa': round(hydro.burst_pressure_mpa, 2)},
    )


def _task_28_pillow_block_silencer_probing() -> BenchV6TaskResult:
    from kenforma.cam.probing_wcs import ProbeConfig, emit_bore_boss_probe, emit_single_surface_probe, solve_wcs_alignment
    from kenforma.physics.acoustic_silencer import (
        analyze_combined_silencer,
        analyze_expansion_chamber,
        analyze_helmholtz_resonator,
        size_helmholtz_cavity_volume,
    )
    from kenforma.toolbox.occ_pillow_block import size_pillow_block

    pb = size_pillow_block(52.0 * mm, 22.0 * mm, 50.0 * mm, radial_load_n=3000.0, axial_load_n=500.0, shaft_rpm=900.0)
    freqs = [100.0, 250.0, 500.0, 1000.0]
    ec = analyze_expansion_chamber(50.0 * mm, 150.0 * mm, 300.0 * mm, freqs_hz=freqs)
    vol = size_helmholtz_cavity_volume(250.0, 20.0 * mm, 40.0 * mm)
    hh = analyze_helmholtz_resonator(50.0 * mm, 20.0 * mm, 40.0 * mm, vol, freqs_hz=freqs)
    comb = analyze_combined_silencer([ec, hh])

    cfg = ProbeConfig(6.0 * mm, 2500.0, 4.0 * mm, 1)
    p1 = emit_single_surface_probe('X', 20.0 * mm, 1, cfg)
    p2 = emit_bore_boss_probe(25.0 * mm, -10.0 * mm, cfg)
    nom = np.array([[0.0, 0.0, 0.0], [100.0, 0.0, 0.0], [0.0, 80.0, 0.0]])
    ang = math.radians(10.0)
    rz = np.array([[math.cos(ang), -math.sin(ang), 0.0], [math.sin(ang), math.cos(ang), 0.0], [0.0, 0.0, 1.0]])
    wcs = solve_wcs_alignment(nom, (nom @ rz.T) + np.array([5.0, -3.0, 2.0]))
    ok = (
        pb.passes_design is True and comb.peak_tl_db > 0.0
        and 'G65 P9811' in p1.gcode and 'G65 P9814' in p2.gcode
        and wcs.rms_residual_mm < 1e-10
    )
    return BenchV6TaskResult(
        '28_pillow_block_silencer_probing', 'Toolbox/Acoustics/CAM', ok,
        'Sized pillow block, combined expansion/Helmholtz silencer & Renishaw Kabsch WCS',
        {'pb_sf': round(pb.housing_safety_factor, 2), 'silencer_peak_db': round(comb.peak_tl_db, 2), 'wcs_g68_deg': round(wcs.g68_angle_deg, 3)},
    )


def _task_29_rfq_acoustic_panel_thermal_lattice() -> BenchV6TaskResult:
    from kenforma.additive.graded_lattice_cost import PowderBedCostSpec, analyze_graded_lattice, estimate_powder_bed_cost
    from kenforma.fem.acoustic_panel import analyze_double_wall_tl, analyze_single_panel_tl
    from kenforma.plm.supplier_rfq import PriceBreakTier, SupplierQuote, evaluate_rfq_quotes
    from kenforma.tolerance.thermal_stackup import ThermalContributor, analyze_thermal_stackup

    q1 = SupplierQuote('V1', 'Alpha', 'PN-1', (PriceBreakTier(1, 50.0), PriceBreakTier(100, 32.0)), 1000.0, 10.0, 0.04, 150.0, 'approved')
    q2 = SupplierQuote('V2', 'Beta', 'PN-1', (PriceBreakTier(1, 45.0), PriceBreakTier(100, 38.0)), 500.0, 18.0, 0.05, 500.0, 'approved')
    rfq = evaluate_rfq_quotes([q1, q2], order_qty=200, should_cost_usd=35.0, require_avl_approved=True)
    sp = analyze_single_panel_tl(6.0 * mm, 'aluminum_6061')
    dw = analyze_double_wall_tl(12.5 * mm, 12.5 * mm, 50.0 * mm, 'gypsum_board', 'gypsum_board')
    ts = analyze_thermal_stackup([
        ThermalContributor('al', 100.0 * mm, 0.05 * mm, 23.6, sensitivity=1.0),
        ThermalContributor('st', 99.8 * mm, 0.03 * mm, 12.2, sensitivity=-1.0),
    ])
    lat = analyze_graded_lattice([(10.0 * mm, 0.45), (20.0 * mm, 0.25), (10.0 * mm, 0.45)], topology='gyroid')
    cost = estimate_powder_bed_cost(
        PowderBedCostSpec(45.0, 5.0, 60.0 * mm, 625.0, 8, 4.43, 0.55, 220.0, 110.0, 0.7, 5.0, 18.0, 1.5, 95.0, 6.0, 4.0, 350.0)
    )
    ok = (
        rfq.winner_vendor_id == 'V1' and sp.coincidence_freq_hz > 0.0 and dw.stc_rating > 0
        and ts.min_clearance_corner == 'cold_soak' and lat.mass_savings_pct > 50.0 and cost.unit_part_cost_usd > 0.0
    )
    return BenchV6TaskResult(
        '29_rfq_acoustic_panel_thermal_lattice', 'PLM/FEM/Tol/AM', ok,
        'Evaluated AVL RFQ, double-wall STC, differential thermal stack-up & graded lattice cost',
        {'rfq_winner': rfq.winner_vendor_id, 'dw_stc': dw.stc_rating, 'lpbf_unit_usd': round(cost.unit_part_cost_usd, 2)},
    )


def _task_30_turbocharger_heatpipe_battery() -> BenchV6TaskResult:
    from kenforma.assembly.hero_turbocharger import size_turbocharger
    from kenforma.physics.heatpipe_coldplate import analyze_heat_pipe, analyze_liquid_cold_plate
    from kenforma.routing.battery_busbar_thermal import (
        BusbarSpec,
        ThermalBarrierSpec,
        analyze_busbar_short_circuit,
        analyze_busbar_steady_state,
        analyze_thermal_runaway_barrier,
    )

    turbo = size_turbocharger(rpm=95000.0, mass_flow_kg_s=0.22)
    hp = analyze_heat_pipe(8.0 * mm, 0.5 * mm, 0.6 * mm, 50.0 * mm, 100.0 * mm, 50.0 * mm, 0.05 * mm, heat_load_w=40.0)
    cp = analyze_liquid_cold_plate(20, 1.0 * mm, 4.0 * mm, 120.0 * mm, 3.0 * mm, flow_rate_lpm=2.5, heat_load_w=350.0)
    bus = BusbarSpec('copper_c110', 30.0 * mm, 3.0 * mm, 250.0 * mm)
    ss = analyze_busbar_steady_state(bus, current_a=250.0)
    sc = analyze_busbar_short_circuit(bus, 8000.0, 0.05, 20.0 * mm)
    bar = analyze_thermal_runaway_barrier(ThermalBarrierSpec('aerogel', 2.0 * mm, 8000.0, 0.9), target_delay_s=300.0)
    ok = (
        turbo.pressure_ratio > 1.0 and turbo.compressor_power_kw > 0.0
        and hp.q_max_w > 0.0 and cp.junction_temp_c > cp.outlet_temp_c > 25.0
        and ss.rated_ampacity_a > 0.0 and sc.survived_without_melting is True
        and bar.time_to_trigger_s > 0.0
    )
    return BenchV6TaskResult(
        '30_turbocharger_heatpipe_battery', 'Hero/Thermal/EV', ok,
        'Sized hero turbocharger, heat pipe/cold plate & EV busbar/thermal-runaway barrier',
        {'turbo_pr': round(turbo.pressure_ratio, 3), 'hp_qmax_w': round(hp.q_max_w, 2), 'bar_delay_s': round(bar.time_to_trigger_s, 1)},
    )


def run_autonomous_bench_v6(workspace_dir: str | Path) -> BenchV6SuiteResult:
    """Execute all 30 deterministic closed-loop multi-discipline engineering tasks."""
    from kenforma.mcp import KenformaMCPServer

    ws = Path(workspace_dir)
    ws.mkdir(parents=True, exist_ok=True)
    server = KenformaMCPServer(ws, allow_occ=False)

    v5 = run_autonomous_bench_v5(ws / 'v5_core')
    tasks_v5 = tuple(
        BenchV6TaskResult(t.task_id, t.discipline, t.passed, t.summary, t.outputs) for t in v5.tasks
    )
    tasks_new = (
        _task_26_mcp_v9_jsonrpc_suite(server),
        _task_27_hx_creep_brakes_roll_hydro(),
        _task_28_pillow_block_silencer_probing(),
        _task_29_rfq_acoustic_panel_thermal_lattice(),
        _task_30_turbocharger_heatpipe_battery(),
    )
    tasks = tasks_v5 + tasks_new
    passed = sum(1 for t in tasks if t.passed)
    total = len(tasks)
    return BenchV6SuiteResult(
        tasks=tasks,
        passed_count=passed,
        total_count=total,
        pass_rate_pct=100.0 * passed / total,
    )
