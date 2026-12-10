"""AI-Native Closed-Loop Autonomous Engineering Benchmark v13 (65 Multi-Discipline Tasks).

Executes 65 deterministic pure-Python closed-loop tasks over ``KenformaMCPServer``
stdio JSON-RPC 2.0 and all shipped Kenforma CAD/CAE/CAM/Routing/AM/Drawing/PLM/Export
engines (Sprints 1–84) with zero OCC, PyQt6, OpenGL, or LLM imports and zero
wall-clock timing checks.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from kenforma.mcp.bench_v12 import run_autonomous_bench_v12
from kenforma.units import mm

__all__ = [
    'BenchV13SuiteResult',
    'BenchV13TaskResult',
    'run_autonomous_bench_v13',
]


@dataclass(frozen=True)
class BenchV13TaskResult:
    """Result of one deterministic autonomous engineering benchmark v13 task."""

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
class BenchV13SuiteResult:
    """Aggregated 65-task autonomous engineering benchmark v13 scorecard."""

    tasks: tuple[BenchV13TaskResult, ...]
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


def _task_61_mcp_v20_jsonrpc_suite(server: Any) -> BenchV13TaskResult:
    list_resp = server.handle_request({'jsonrpc': '2.0', 'id': 0, 'method': 'tools/list', 'params': {}})
    n_tools = len(list_resp['result']['tools'])
    fad = _mcp_call(
        server,
        'kenforma_api579_lbb_assessment',
        {
            'mode': 'fad',
            'spec': {
                'crack_type': 'through_wall',
                'wall_thickness_mm': 12.0,
                'crack_half_length_mm': 8.0,
                'primary_membrane_mpa': 120.0,
                'yield_strength_mpa': 350.0,
                'uts_mpa': 520.0,
                'fracture_toughness_mpa_sqrt_m': 90.0,
            },
        },
    )
    copv = _mcp_call(
        server,
        'kenforma_copv_autofrettage_opt',
        {
            'inner_radius_mm': 160.0,
            'cyl_length_mm': 500.0,
            'polar_boss_radius_mm': 35.0,
            'meop_mpa': 35.0,
            'burst_factor': 2.0,
        },
    )
    fc = _mcp_call(
        server,
        'kenforma_pem_fuel_cell_stack',
        {
            'n_cells': 120,
            'active_area_cm2': 250.0,
            'current_density_a_cm2': 0.8,
            'include_polarization': True,
        },
    )
    ok = bool(
        n_tools >= 122
        and fad.get('is_acceptable') is True
        and copv.get('passes_burst') is True
        and float(fc.get('net_power_kw', 0.0)) > 10.0
    )
    return BenchV13TaskResult(
        '61_mcp_v20_jsonrpc_suite',
        'MCP v20',
        ok,
        'Verified >=122 MCP tools and closed-loop API-579 FAD, COPV autofrettage & PEM fuel cell RPCs',
        {
            'n_tools': int(n_tools),
            'fad_rf': round(float(fad.get('reserve_factor', 0.0)), 2),
            'copv_pv_w_km': round(float(copv.get('pv_over_w_km', 0.0)), 1),
            'fc_kw': round(float(fc.get('net_power_kw', 0.0)), 1),
        },
    )


def _task_62_flange_rotor_datum_hydraulics() -> BenchV13TaskResult:
    from kenforma.fem.bolted_flange_gasket import BoltedFlangeGasketSpec, analyze_bolted_flange_gasket
    from kenforma.physics.rotordynamics_campbell import RotorCampbellSpec, analyze_rotordynamics_campbell
    from kenforma.tolerance.datum_shift_mmc import (
        DatumFeatureSpec,
        FeatureOfSizeSpec,
        analyze_datum_shift_mmc,
    )
    from kenforma.toolbox.hydraulic_manifold import HydraulicManifoldSpec, analyze_hydraulic_manifold

    flange = analyze_bolted_flange_gasket(
        BoltedFlangeGasketSpec(
            gasket='spiral_wound_ss_graphite',
            gasket_od_mm=180.0,
            gasket_id_mm=140.0,
            bolt_circle_dia_mm=215.0,
            flange_od_mm=260.0,
            flange_thickness_mm=34.0,
            num_bolts=12,
            bolt_nominal_dia_mm=20.0,
            bolt_root_area_mm2=245.0,
            design_pressure_mpa=4.5,
        )
    )
    rotor = analyze_rotordynamics_campbell(
        RotorCampbellSpec(
            rotor_mass_kg=18.0,
            shaft_stiffness_n_per_m=4.5e6,
            polar_inertia_ip_kg_m2=0.14,
            transverse_inertia_id_kg_m2=0.09,
            angular_stiffness_n_m_per_rad=2.2e5,
            operating_rpm=3600.0,
        )
    )
    datum = analyze_datum_shift_mmc(
        FeatureOfSizeSpec(
            feature_kind='internal',
            nominal_size_mm=12.0,
            plus_tol_mm=0.15,
            minus_tol_mm=0.05,
            position_tol_mm=0.20,
            material_condition='MMC',
            actual_mating_size_mm=12.05,
        ),
        datum=DatumFeatureSpec(
            datum_letter='B',
            feature_kind='internal',
            nominal_size_mm=25.0,
            plus_tol_mm=0.10,
            minus_tol_mm=0.0,
            boundary_modifier='MMB',
            actual_mating_size_mm=25.06,
        ),
        measured_position_error_mm=0.18,
    )
    hyd = analyze_hydraulic_manifold(
        HydraulicManifoldSpec(
            inlet_pressure_mpa=21.0,
            outlet_pressure_mpa=14.0,
            orifice_diameter_mm=4.5,
            gallery_diameter_mm=12.0,
            min_cross_drill_wall_mm=6.5,
        )
    )
    ok = bool(
        flange.tightening_torque_nm > 0.0
        and rotor.jeffcott_critical_rpm > 0.0
        and datum.bonus_tolerance_mm > 0.0
        and datum.datum_shift_mm > 0.0
        and hyd.orifice_flow_lpm > 0.0
        and hyd.wall_burst_sf > 1.5
    )
    return BenchV13TaskResult(
        '62_flange_rotor_datum_hydraulics',
        'FEM / Physics / Tolerance / Toolbox',
        ok,
        'Chained ASME bolted flange gasket, Campbell rotordynamics, Y14.5 MMC datum shift & hydraulic manifold',
        {
            'flange_torque_nm': round(float(flange.tightening_torque_nm), 1),
            'rotor_crit1_rpm': round(float(rotor.jeffcott_critical_rpm), 1),
            'datum_shift_mm': round(float(datum.datum_shift_mm), 3),
            'hyd_flow_lpm': round(float(hyd.orifice_flow_lpm), 2),
        },
    )


def _task_63_swarf_hydroform_hot_runner() -> BenchV13TaskResult:
    from kenforma.cam.five_axis_swarf import FIVE_AXIS_SWARF_PRESETS, plan_five_axis_swarf
    from kenforma.mold.hot_runner_manifold import HOT_RUNNER_PRESETS, analyze_hot_runner_manifold
    from kenforma.sheet_metal.tube_hydroforming import (
        TUBE_HYDROFORM_PRESETS,
        analyze_tube_hydroforming,
    )

    blade, tool = FIVE_AXIS_SWARF_PRESETS['titanium_impeller_flank']
    swarf = plan_five_axis_swarf(blade, tool)
    hydro = analyze_tube_hydroforming(TUBE_HYDROFORM_PRESETS['automotive_subframe_hsla'])
    hot = analyze_hot_runner_manifold(HOT_RUNNER_PRESETS['medical_pp_8cav'])

    ok = bool(
        swarf.gouge_free
        and swarf.flute_length_adequate
        and hydro.in_safe_process_window
        and hot.design_acceptable
    )
    return BenchV13TaskResult(
        '63_swarf_hydroform_hot_runner',
        'CAM / Sheet Metal / Mold',
        ok,
        'Chained 5-axis impeller swarf IK, HSLA tube hydroforming FLD & 8-cavity hot-runner H-manifold',
        {
            'swarf_scallop_um': round(float(swarf.max_scallop_height_um), 3),
            'hydro_clamp_kn': round(float(hydro.clamp_tonnage_kn), 1),
            'hot_dp_mpa': round(float(hot.total_pressure_drop_mpa), 2),
        },
    )


def _task_64_busbar_weld_fmea_muffler() -> BenchV13TaskResult:
    from kenforma.drawing.weld_symbol_svg import WeldCalloutSpec, build_weld_map_svg
    from kenforma.physics.acoustics_muffler import (
        ExhaustGasState,
        ExpansionChamberSpec,
        HelmholtzResonatorSpec,
        analyze_muffler_system,
    )
    from kenforma.plm.fmea_fta import FMEARowInput, FTANode, analyze_design_fmea, analyze_fault_tree
    from kenforma.routing.hv_busbar import HVBusbarSpec, analyze_hv_busbar

    bus = analyze_hv_busbar(
        HVBusbarSpec(
            bar_width=40.0 * mm,
            bar_thickness=5.0 * mm,
            support_span=280.0 * mm,
            phase_center_spacing=45.0 * mm,
            rms_current_a=420.0,
            frequency_hz=400.0,
            system_voltage_v=800.0,
        )
    )
    weld = build_weld_map_svg(
        [
            WeldCalloutSpec(weld_id='W1', weld_type='fillet', leg_size=6.0 * mm, weld_length=120.0 * mm),
            WeldCalloutSpec(weld_id='W2', weld_type='v_groove', leg_size=8.0 * mm, weld_length=95.0 * mm, all_around=True),
        ]
    )
    fmea = analyze_design_fmea(
        [
            FMEARowInput('F1', 'HV Busbar', 'Insulation breakdown', 'Arc fault', 'Insufficient creepage', 9, 3, 4),
            FMEARowInput('F2', 'Exhaust', 'Weld fatigue crack', 'Gas leak', 'High thermal cycle', 7, 4, 3),
        ]
    )
    fta = analyze_fault_tree(
        FTANode(
            'TOP',
            'OR',
            children=(
                FTANode('G1', 'AND', children=(FTANode('BE1', 'BASIC', 0.01), FTANode('BE2', 'BASIC', 0.02))),
                FTANode('BE3', 'BASIC', 0.005),
            ),
        )
    )
    muf = analyze_muffler_system(
        [
            ExpansionChamberSpec(inlet_diameter=55.0 * mm, chamber_diameter=140.0 * mm, chamber_length=320.0 * mm),
            HelmholtzResonatorSpec(main_duct_diameter=55.0 * mm, neck_diameter=26.0 * mm, neck_length=45.0 * mm, cavity_volume_l=1.2),
        ],
        inlet_diameter=55.0 * mm,
        gas=ExhaustGasState(temperature_c=380.0, density_kg_m3=0.54, speed_of_sound_m_s=512.0),
    )
    ok = bool(
        bus.steady_temp_c < 105.0
        and '<svg' in weld.map_svg
        and weld.total_weld_length_mm > 200.0
        and fmea.max_rpn > 0
        and 0.0 < fta.top_event_probability < 0.02
        and muf.peak_tl_db > 5.0
    )
    return BenchV13TaskResult(
        '64_busbar_weld_fmea_muffler',
        'Routing / Drawing / PLM / Acoustics',
        ok,
        'Chained 800V HV busbar ampacity, AWS A2.4 weld-map SVG, AIAG-VDA FMEA/FTA & 4-pole muffler TL',
        {
            'bus_temp_c': round(float(bus.steady_temp_c), 1),
            'weld_len_mm': round(float(weld.total_weld_length_mm), 1),
            'fmea_max_rpn': int(fmea.max_rpn),
            'fta_top_prob': round(float(fta.top_event_probability), 6),
            'muffler_peak_db': round(float(muf.peak_tl_db), 2),
        },
    )


def _task_65_s81_s84_occ_specs_zero_occ_hygiene() -> BenchV13TaskResult:
    from kenforma.features.occ_axial_compressor import AxialCompressorSpec, analyze_axial_compressor
    from kenforma.features.occ_cryo_valve import CryoValveSpec, analyze_cryo_valve
    from kenforma.features.occ_harmonic_flexspline import (
        HarmonicFlexsplineSpec,
        analyze_harmonic_flexspline,
    )
    from kenforma.features.occ_vapor_chamber import VAPOR_CHAMBER_PRESETS

    vc_dims = VAPOR_CHAMBER_PRESETS['gpu_cold_plate'].validate()
    comp = analyze_axial_compressor(AxialCompressorSpec())
    valve = analyze_cryo_valve(CryoValveSpec())
    harm = analyze_harmonic_flexspline(HarmonicFlexsplineSpec())

    ok = bool(
        vc_dims['lx'] == 120.0
        and comp.stage_pressure_ratio > 1.0
        and valve.bonnet_heat_leak_w > 0.0
        and harm.reduction_ratio > 20.0
    )
    return BenchV13TaskResult(
        '65_s81_s84_occ_specs_zero_occ_hygiene',
        'Features / Parametric Sizing',
        ok,
        'Validated S81-S84 vapor chamber, axial compressor, cryo valve & harmonic flexspline sizing with zero OCC import',
        {
            'vc_lx_mm': float(vc_dims['lx']),
            'comp_pr': round(float(comp.stage_pressure_ratio), 3),
            'valve_leak_w': round(float(valve.bonnet_heat_leak_w), 3),
            'harm_ratio': round(float(harm.reduction_ratio), 1),
        },
    )


def run_autonomous_bench_v13(workspace_dir: str | Path) -> BenchV13SuiteResult:
    """Run all 65 deterministic autonomous engineering benchmark v13 tasks."""
    from kenforma.mcp import KenformaMCPServer

    ws = Path(workspace_dir)
    ws.mkdir(parents=True, exist_ok=True)
    v12 = run_autonomous_bench_v12(ws / 'v12_core')
    server = KenformaMCPServer(ws, allow_occ=False)

    prior = [
        BenchV13TaskResult(
            task_id=t.task_id,
            discipline=t.discipline,
            passed=t.passed,
            summary=t.summary,
            outputs=t.outputs,
        )
        for t in v12.tasks
    ]
    added = [
        _task_61_mcp_v20_jsonrpc_suite(server),
        _task_62_flange_rotor_datum_hydraulics(),
        _task_63_swarf_hydroform_hot_runner(),
        _task_64_busbar_weld_fmea_muffler(),
        _task_65_s81_s84_occ_specs_zero_occ_hygiene(),
    ]
    all_tasks = tuple(prior + added)
    passed_count = sum(1 for t in all_tasks if t.passed)
    total_count = len(all_tasks)
    pass_rate = 100.0 * passed_count / total_count if total_count else 0.0
    return BenchV13SuiteResult(
        tasks=all_tasks,
        passed_count=passed_count,
        total_count=total_count,
        pass_rate_pct=pass_rate,
    )
