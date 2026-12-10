"""AI-Native Closed-Loop Autonomous Engineering Benchmark v9 (45 Multi-Discipline Tasks).

Executes 45 deterministic pure-Python closed-loop tasks over ``KenformaMCPServer``
stdio JSON-RPC 2.0 and all shipped Kenforma CAD/CAE/CAM/Routing/AM/Drawing/PLM
engines (Sprints 1–64) with zero OCC, PyQt6, OpenGL, or LLM imports and zero
wall-clock timing checks.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
from typing import Any

from kenforma.mcp.bench_v8 import run_autonomous_bench_v8
from kenforma.units import mm

__all__ = [
    'BenchV9SuiteResult',
    'BenchV9TaskResult',
    'run_autonomous_bench_v9',
]


@dataclass(frozen=True)
class BenchV9TaskResult:
    """Result of one deterministic autonomous engineering benchmark v9 task."""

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
class BenchV9SuiteResult:
    """Aggregated 45-task autonomous engineering benchmark v9 scorecard."""

    tasks: tuple[BenchV9TaskResult, ...]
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


def _task_41_mcp_v14_jsonrpc_suite(server: Any) -> BenchV9TaskResult:
    list_resp = server.handle_request({'jsonrpc': '2.0', 'id': 0, 'method': 'tools/list', 'params': {}})
    n_tools = len(list_resp['result']['tools'])
    wing = _mcp_call(
        server, 'kenforma_airfoil_wing_planform',
        {
            'semi_span_mm': 600.0, 'root_chord_mm': 220.0, 'tip_chord_mm': 120.0,
            'naca_code': '2412', 'airspeed_m_s': 45.0, 'alpha_deg': 4.0,
        },
    )
    cyl = _mcp_call(
        server, 'kenforma_pneumatic_cylinder_iso',
        {
            'mode': 'cylinder',
            'spec': {'bore_diameter_mm': 50.0, 'rod_diameter_mm': 20.0, 'stroke_mm': 200.0, 'supply_gauge_kpa': 600.0},
        },
    )
    valve = _mcp_call(
        server, 'kenforma_pneumatic_cylinder_iso',
        {
            'mode': 'valve',
            'spec': {'sonic_conductance_c_dm3_s_bar': 2.5, 'critical_pressure_ratio_b': 0.3, 'p1_abs_kpa': 700.0, 'p2_abs_kpa': 101.325},
        },
    )
    ok = (
        n_tools >= 86
        and wing['lift_n'] > 0.0 and wing['l_over_d'] > 5.0
        and cyl['extend_force_effective_n'] > cyl['retract_force_effective_n'] > 0.0
        and valve['is_choked'] is True and valve['flow_nl_s'] > 0.0
    )
    return BenchV9TaskResult(
        '41_mcp_v14_jsonrpc_suite', 'MCP v14', ok,
        'Verified >=86 MCP tools and closed-loop airfoil & ISO 6358 pneumatic RPCs',
        {'n_tools': n_tools, 'wing_lift_n': round(float(wing['lift_n']), 1), 'valve_flow_nl_s': round(float(valve['flow_nl_s']), 1)},
    )


def _task_42_worm_truss_propeller() -> BenchV9TaskResult:
    from kenforma.fem.occ_truss_gusset import TRUSS_GUSSET_PRESETS, analyze_ibeam_gusset_joint
    from kenforma.physics.occ_propeller_blade import PropellerBladeSpec, analyze_propeller_bem
    from kenforma.toolbox.occ_worm_gear import WormGearSpec, analyze_worm_gear_pair

    worm = analyze_worm_gear_pair(WormGearSpec(
        axial_module=4.0 * mm, worm_starts=2, gear_teeth=40,
        worm_pitch_diameter=44.0 * mm, gear_face_width=28.0 * mm,
        worm_rpm=1500.0, input_power_kw=2.5,
    ))
    beam_spec, gusset_spec, axial_kn = TRUSS_GUSSET_PRESETS['w200x46_standard']
    truss = analyze_ibeam_gusset_joint(beam_spec, gusset_spec, axial_load_kn=axial_kn, shear_load_kn=30.0)
    prop = analyze_propeller_bem(PropellerBladeSpec())
    ok = bool(
        worm.velocity_ratio == 20.0 and worm.wear_safety_factor > 1.0
        and truss.passes_aisc is True and truss.governing_safety_factor > 1.0
        and prop.thrust_n > 0.0 and prop.propulsive_efficiency > 0.0
    )
    return BenchV9TaskResult(
        '42_worm_truss_propeller', 'Gear/AISC/Aero', ok,
        'Sized AGMA worm reducer, AISC I-beam/gusset joint & BEM twisted propeller blade',
        {
            'worm_eta': round(float(worm.meshing_efficiency), 3),
            'truss_sf': round(float(truss.governing_safety_factor), 2),
            'prop_thrust_n': round(float(prop.thrust_n), 1),
        },
    )


def _task_43_shell_buckling_bearing_threadmill() -> BenchV9TaskResult:
    from kenforma.cam.thread_milling import RigidTapSpec, ThreadMillSpec, plan_rigid_tapping, plan_thread_milling
    from kenforma.fem.shell_buckling import CylinderShellSpec, StiffenedPanelSpec, analyze_cylindrical_shell_buckling, analyze_stiffened_skin_panel
    from kenforma.toolbox.bearing_preload_thermal import BEARING_PRELOAD_PRESETS, analyze_bearing_system

    cyl = analyze_cylindrical_shell_buckling(CylinderShellSpec(
        radius=500.0 * mm, thickness=4.0 * mm, length=1200.0 * mm,
        axial_load_n=250_000.0, bending_moment_nm=40_000.0, torque_nm=30_000.0, external_pressure_mpa=0.05,
    ))
    panel = analyze_stiffened_skin_panel(StiffenedPanelSpec(
        panel_length=500.0 * mm, stringer_spacing=150.0 * mm, skin_thickness=1.8 * mm,
        stringer_flange_width=25.0 * mm, stringer_thickness=2.2 * mm,
        stringer_area_mm2=240.0, stringer_radius_gyration=12.0 * mm, running_load_nx_n_per_mm=220.0,
    ))
    brg = analyze_bearing_system(
        BEARING_PRELOAD_PRESETS['spindle_7014_db_highspeed'],
        speed_rpm=6000.0, radial_load_kn=1.5, axial_load_kn=0.8,
    )
    tm = plan_thread_milling(ThreadMillSpec(12.0 * mm, 1.75 * mm, 20.0 * mm, 8.0 * mm))
    tap = plan_rigid_tapping(RigidTapSpec(10.0 * mm, 1.5 * mm, 18.0 * mm))
    ok = (
        cyl.passes_buckling is True and panel.passes_design is True
        and brg.life.l10mh_hours > 0.0 and brg.preload.axial_stiffness_n_per_um > 0.0
        and tm.gcode_arc in ('G02', 'G03') and tap.gcode_cycle == 'G84' and tap.torque_safety_factor > 1.0
    )
    return BenchV9TaskResult(
        '43_shell_buckling_bearing_threadmill', 'FEM/Bearing/CAM', ok,
        'Verified NASA SP-8007 buckling, ISO 281 duplex bearing preload & helical thread-milling/G84',
        {
            'shell_rf': round(float(cyl.reserve_factor), 2),
            'brg_l10mh': round(float(brg.life.l10mh_hours), 1),
            'tap_sf': round(float(tap.torque_safety_factor), 2),
        },
    )


def _task_44_optics_hydservo_cfrp3dp_holedatum() -> BenchV9TaskResult:
    from kenforma.additive.continuous_fiber_3dp import CONTINUOUS_FIBER_PRESETS, ContinuousFiberLayupSpec, analyze_continuous_fiber_layup
    from kenforma.drawing.hole_datum_table import DatumTargetInput, HoleFeatureInput, build_datum_target_map, build_hole_chart_table
    from kenforma.physics.hydraulic_servo import HydraulicServoSpec, analyze_hydraulic_servo_actuator
    from kenforma.physics.occ_optical_lens import OpticalLensSpec, analyze_optical_lens

    lens = analyze_optical_lens(OpticalLensSpec())
    servo = analyze_hydraulic_servo_actuator(HydraulicServoSpec(
        bore_diameter=63.0 * mm, rod_diameter=36.0 * mm, stroke=200.0 * mm, moving_mass_kg=80.0,
    ))
    cfrp = analyze_continuous_fiber_layup(ContinuousFiberLayupSpec(
        material=CONTINUOUS_FIBER_PRESETS['carbon_onyx'], part_length_mm=120.0, part_width_mm=30.0,
    ))
    hchart = build_hole_chart_table([
        HoleFeatureInput(10.0 * mm, 20.0 * mm, 6.5 * mm, callout='THRU'),
        HoleFeatureInput(40.0 * mm, 20.0 * mm, 6.5 * mm, callout='THRU'),
    ])
    dmap = build_datum_target_map([
        DatumTargetInput('A', 1, 'point', 0.0 * mm, 0.0 * mm),
        DatumTargetInput('A', 2, 'point', 100.0 * mm, 0.0 * mm),
        DatumTargetInput('A', 3, 'point', 50.0 * mm, 80.0 * mm),
        DatumTargetInput('B', 1, 'point', 0.0 * mm, 20.0 * mm),
        DatumTargetInput('B', 2, 'point', 0.0 * mm, 60.0 * mm),
        DatumTargetInput('C', 1, 'point', 20.0 * mm, 0.0 * mm),
    ])
    ok = bool(
        lens.efl_mm > 0.0 and servo.passes_design is True
        and cfrp.ex_axial_gpa > 5.0 and cfrp.turn_radius_feasible is True
        and '<g' in hchart.svg and dmap.is_321_complete is True
    )
    return BenchV9TaskResult(
        '44_optics_hydservo_cfrp3dp_holedatum', 'Optics/Hyd/AM/Draw', ok,
        'Audited ABCD optical lens, hydraulic servo bandwidth, CFRP 3DP layup & XY hole/datum SVG',
        {
            'lens_efl_mm': round(float(lens.efl_mm), 1),
            'servo_fh_hz': round(float(servo.natural_freq_hz), 1),
            'cfrp_e_gpa': round(float(cfrp.ex_axial_gpa), 1),
        },
    )


def _task_45_fmea_adhesive_cmm_pipeloop() -> BenchV9TaskResult:
    from kenforma.fem.adhesive_lap_joint import AdhesiveLapJointSpec, ScarfJointSpec, analyze_adhesive_lap_joint, analyze_scarf_joint
    from kenforma.plm.fmea_fault_tree import FMEAItemSpec, FaultTreeNode, analyze_dfmea, analyze_fault_tree
    from kenforma.routing.pipe_expansion_loop import PipeExpansionLoopSpec, analyze_pipe_expansion_loop
    from kenforma.tolerance.cmm_form_error import check_cmm_sampling_adequacy, fit_circle_roundness, fit_plane_flatness

    dfmea = analyze_dfmea('Actuator', [
        FMEAItemSpec('F1', 'Seal', 'Extrusion', 'Leak', 8, 4, 5, 'Add backup ring', 8, 2, 3),
    ])
    ft = analyze_fault_tree(FaultTreeNode('TOP', 'OR', children=(
        FaultTreeNode('A', 'BASIC', 1e-3),
        FaultTreeNode('B', 'AND', children=(FaultTreeNode('B1', 'BASIC', 1e-2), FaultTreeNode('B2', 'BASIC', 1e-2))),
    )))
    lap = analyze_adhesive_lap_joint(AdhesiveLapJointSpec(25.0 * mm, 25.0 * mm, 2.0 * mm, 0.2 * mm, 1800.0))
    scarf = analyze_scarf_joint(ScarfJointSpec(2.0 * mm, 25.0 * mm, 5.0, 2500.0))
    pts_c = [(20.0 * math.cos(2.0 * math.pi * i / 16), 20.0 * math.sin(2.0 * math.pi * i / 16)) for i in range(16)]
    cmm_c = fit_circle_roundness(pts_c)
    cmm_p = fit_plane_flatness([(0.0, 0.0, 0.0), (10.0, 0.0, 0.002), (10.0, 10.0, 0.0), (0.0, 10.0, -0.002)])
    nyq = check_cmm_sampling_adequacy(16, max_lobe_harmonic=7)
    pipe = analyze_pipe_expansion_loop(PipeExpansionLoopSpec(30_000.0 * mm, 114.3 * mm, 6.02 * mm, leg_length=4000.0 * mm))
    ok = bool(
        dfmea.overall_rpn_reduction_pct > 0.0 and 0.0 < ft.top_probability_exact < 1.0
        and lap.volkersen_scf > 1.0 and scarf.passes_design is True
        and cmm_c.passes_tolerance is True and cmm_p.passes_tolerance is True and nyq.nyquist_adequate is True
        and pipe.is_acceptable is True
    )
    return BenchV9TaskResult(
        '45_fmea_adhesive_cmm_pipeloop', 'PLM/FEM/Tol/Pipe', ok,
        'Audited DFMEA/FTA cut-sets, Volkersen/Goland-Reissner lap/scarf, CMM form & ASME B31.3 pipe loop',
        {
            'fta_top_p': round(float(ft.top_probability_exact), 6),
            'lap_scf': round(float(lap.volkersen_scf), 2),
            'pipe_se_mpa': round(float(pipe.expansion_stress_mpa), 1),
        },
    )


def run_autonomous_bench_v9(workspace_dir: str | Path) -> BenchV9SuiteResult:
    """Execute all 45 deterministic closed-loop multi-discipline engineering tasks."""
    from kenforma.mcp import KenformaMCPServer

    ws = Path(workspace_dir)
    ws.mkdir(parents=True, exist_ok=True)
    server = KenformaMCPServer(ws, allow_occ=False)

    v8 = run_autonomous_bench_v8(ws / 'v8_core')
    tasks_v8 = tuple(
        BenchV9TaskResult(t.task_id, t.discipline, t.passed, t.summary, t.outputs) for t in v8.tasks
    )
    tasks_new = (
        _task_41_mcp_v14_jsonrpc_suite(server),
        _task_42_worm_truss_propeller(),
        _task_43_shell_buckling_bearing_threadmill(),
        _task_44_optics_hydservo_cfrp3dp_holedatum(),
        _task_45_fmea_adhesive_cmm_pipeloop(),
    )
    tasks = tasks_v8 + tasks_new
    passed = sum(1 for t in tasks if t.passed)
    total = len(tasks)
    return BenchV9SuiteResult(
        tasks=tasks,
        passed_count=passed,
        total_count=total,
        pass_rate_pct=100.0 * passed / total,
    )
