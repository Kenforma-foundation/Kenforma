"""AI-Native Closed-Loop Autonomous Engineering Benchmark v8 (40 Multi-Discipline Tasks).

Executes 40 deterministic pure-Python closed-loop tasks over ``KenformaMCPServer``
stdio JSON-RPC 2.0 and all shipped Kenforma CAD/CAE/CAM/Routing/AM/Drawing/PLM
engines (Sprints 1–59) with zero OCC, PyQt6, OpenGL, or LLM imports and zero
wall-clock timing checks.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from kenforma.mcp.bench_v7 import run_autonomous_bench_v7
from kenforma.units import mm

__all__ = [
    'BenchV8SuiteResult',
    'BenchV8TaskResult',
    'run_autonomous_bench_v8',
]


@dataclass(frozen=True)
class BenchV8TaskResult:
    """Result of one deterministic autonomous engineering benchmark v8 task."""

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
class BenchV8SuiteResult:
    """Aggregated 40-task autonomous engineering benchmark v8 scorecard."""

    tasks: tuple[BenchV8TaskResult, ...]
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


def _task_36_mcp_v12_jsonrpc_suite(server: Any) -> BenchV8TaskResult:
    list_resp = server.handle_request({'jsonrpc': '2.0', 'id': 0, 'method': 'tools/list', 'params': {}})
    n_tools = len(list_resp['result']['tools'])
    bevel = _mcp_call(
        server, 'kenforma_bevel_gear_pair',
        {
            'outer_module_mm': 3.0, 'z_pinion': 18, 'z_gear': 36,
            'face_width_mm': 18.0, 'spiral_angle_deg': 35.0,
            'pinion_torque_nm': 60.0, 'pinion_rpm': 1500.0,
        },
    )
    manifold = _mcp_call(
        server, 'kenforma_hydraulic_manifold',
        {
            'length_x_mm': 120.0, 'width_y_mm': 90.0, 'height_z_mm': 70.0,
            'working_pressure_mpa': 21.0, 'flow_rate_lpm': 30.0,
            'bores': [
                {'name': 'P_main', 'start_mm': [0.0, 25.0, 35.0], 'end_mm': [100.0, 25.0, 35.0], 'diameter_mm': 12.0, 'gallery_group': 'P'},
                {'name': 'T_return', 'start_mm': [0.0, 65.0, 35.0], 'end_mm': [100.0, 65.0, 35.0], 'diameter_mm': 12.0, 'gallery_group': 'T'},
            ],
        },
    )
    robot = _mcp_call(
        server, 'kenforma_robot_arm_fk_torque',
        {
            'joint_angles_deg': [0.0, 30.0, -40.0, 0.0, 25.0, 0.0],
            'payload_wrench_n_nm': [0.0, 0.0, -40.0, 0.0, 0.0, 0.0],
        },
    )
    ok = (
        n_tools >= 74
        and bevel['gear_ratio'] == 2.0 and bevel['face_width_ok'] is True
        and manifold['passes_design'] is True and manifold['lame_safety_factor'] > 1.0
        and robot['fk']['manipulability'] > 0.0 and robot['torques']['max_abs_torque_nm'] > 0.0
    )
    return BenchV8TaskResult(
        '36_mcp_v12_jsonrpc_suite', 'MCP v12', ok,
        'Verified >=74 MCP tools and closed-loop bevel/manifold/robot RPCs',
        {
            'n_tools': n_tools,
            'bevel_ratio': bevel['gear_ratio'],
            'manifold_sf': round(float(manifold['lame_safety_factor']), 2),
        },
    )


def _task_37_heatsink_oring_planetary_strip() -> BenchV8TaskResult:
    from kenforma.fem.hyperelastic_seal import (
        ORingGlandSpec,
        analyze_oring_gland,
        evaluate_mooney_rivlin_stress,
        shore_a_to_modulus_mpa,
    )
    from kenforma.physics.occ_finned_heatsink import analyze_finned_heatsink, optimize_fin_count
    from kenforma.sheet_metal.strip_layout import (
        ProgressiveStationSpec,
        analyze_progressive_die_tonnage,
        optimize_progressive_strip_layout,
    )
    from kenforma.toolbox.planetary_cycloidal import (
        CycloidalDriveSpec,
        PlanetaryGearsetSpec,
        analyze_cycloidal_drive,
        analyze_planetary_gearset,
    )

    hs = analyze_finned_heatsink(80.0 * mm, 60.0 * mm, 6.0 * mm, 25.0 * mm, 2.0 * mm, 8, 35.0, mode='forced')
    opt_hs = optimize_fin_count(80.0 * mm, 60.0 * mm, 6.0 * mm, 25.0 * mm, 2.0 * mm, 35.0, mode='forced')
    mod = shore_a_to_modulus_mpa(70.0)
    mr = evaluate_mooney_rivlin_stress([1.0, 1.2, 1.5], mod.mooney_rivlin_c10_mpa, mod.mooney_rivlin_c01_mpa)
    seal = analyze_oring_gland(ORingGlandSpec(
        cord_diameter=3.53 * mm, gland_depth=2.82 * mm, gland_width=4.8 * mm,
        oring_mean_diameter=50.0 * mm, extrusion_gap=0.05 * mm, shore_a=70.0,
        sealed_pressure_mpa=5.0,
    ))
    pl = analyze_planetary_gearset(PlanetaryGearsetSpec(2.0 * mm, 18, 15, 3, 30.0))
    cy = analyze_cycloidal_drive(CycloidalDriveSpec(12, 11, 50.0 * mm, 5.0 * mm, 2.5 * mm, 12.0 * mm, 120.0))
    poly = [(0.0, 0.0), (40.0, 0.0), (40.0, 20.0), (0.0, 20.0)]
    strip = optimize_progressive_strip_layout(poly, 1.5 * mm)
    die = analyze_progressive_die_tonnage(
        [
            ProgressiveStationSpec(1, 'Pierce', 'pierce', -25.0, 0.0, cut_perimeter=40.0 * mm),
            ProgressiveStationSpec(2, 'Blank', 'blank', 25.0, 0.0, cut_perimeter=120.0 * mm),
        ],
        thickness=1.5 * mm, press_capacity_tonnes=50.0,
    )
    ok = (
        hs.r_th_total_c_w > 0.0 and opt_hs.r_th_total_c_w <= hs.r_th_total_c_w + 1e-6
        and mr.engineering_stress_mpa[-1] > 0.0 and seal.passes_design is True
        and pl.assembly_feasible is True and cy.undercut_risk is False
        and 0.0 < strip.utilization_pct < 100.0 and die.press_capacity_ok is True
    )
    return BenchV8TaskResult(
        '37_heatsink_oring_planetary_strip', 'Thermal/FEM/Gear/Sheet', ok,
        'Optimized finned heatsink, Mooney-Rivlin O-ring gland, planetary/cycloidal gear & progressive strip',
        {
            'opt_r_th_c_w': round(float(opt_hs.r_th_total_c_w), 3),
            'seal_squeeze_pct': round(float(seal.squeeze_pct), 1),
            'strip_util_pct': round(float(strip.utilization_pct), 1),
        },
    )


def _task_38_vessel_cryo_toolreach_clevis() -> BenchV8TaskResult:
    from kenforma.cam.tool_reach_collision import (
        ToolAssemblySpec,
        WallObstacleSpec,
        check_tool_reach_clearance,
    )
    from kenforma.fem.clevis_lug import ClevisLugGeometry, analyze_clevis_lug
    from kenforma.fem.occ_pressure_vessel import size_asme_pressure_vessel
    from kenforma.physics.space_cryo_thermal import (
        CryoTankSpec,
        SpacecraftThermalSpec,
        analyze_cryo_tank_boiloff,
        analyze_orbital_thermal_balance,
    )

    pv = size_asme_pressure_vessel(
        300.0 * mm, 12.0 * mm, 12.0 * mm, 60.0 * mm, 10.0 * mm, 90.0 * mm, design_pressure_mpa=3.5,
    )
    orb = analyze_orbital_thermal_balance(SpacecraftThermalSpec(
        radiating_area_m2=2.0, solar_projected_area_m2=0.8, earth_projected_area_m2=0.8,
        coating='white_paint_z93', internal_power_hot_w=120.0, internal_power_cold_w=30.0,
    ))
    cryo = analyze_cryo_tank_boiloff(CryoTankSpec(
        tank_diameter=1200.0 * mm, tank_cyl_length=1500.0 * mm, cryogen='LN2',
        hot_boundary_temp_k=293.0, mli_layers=30,
    ))
    tr = check_tool_reach_clearance(
        ToolAssemblySpec(10.0 * mm, 15.0 * mm, 38.0 * mm, neck_diameter=9.2 * mm, neck_length=20.0 * mm),
        [WallObstacleSpec('PocketWall', 6.0 * mm, 0.0 * mm, 32.0 * mm)],
    )
    lug = analyze_clevis_lug(
        ClevisLugGeometry(20.0 * mm, 60.0 * mm, 30.0 * mm, 15.0 * mm, 19.8 * mm, 2.0 * mm, 10.0 * mm),
        applied_load_n=15000.0, load_angle_deg=30.0,
    )
    ok = (
        pv.passes_asme is True and pv.mawp_vessel_mpa >= 3.5
        and orb.hot_case_temp_k > orb.cold_case_temp_k > 0.0 and cryo.daily_boiloff_pct > 0.0
        and tr.passes_check is True and tr.min_tilt_relief_deg == 0.0
        and lug.is_acceptable is True and lug.margin_of_safety > 0.0
    )
    return BenchV8TaskResult(
        '38_vessel_cryo_toolreach_clevis', 'ASME/Space/CAM/FEM', ok,
        'Verified ASME VIII pressure vessel, orbital/cryo MLI boil-off, 5-axis tool reach & Bruhn clevis lug',
        {
            'mawp_mpa': round(float(pv.mawp_vessel_mpa), 2),
            'cryo_boiloff_pct_day': round(float(cryo.daily_boiloff_pct), 4),
            'lug_ms': round(float(lug.margin_of_safety), 2),
        },
    )


def _task_39_weibull_kinematic_conformal_hammer() -> BenchV8TaskResult:
    from kenforma.additive.conformal_cooling import MoldCoolingSpec, compare_conformal_vs_straight_cooling
    from kenforma.plm.reliability_weibull import (
        ComponentReliabilitySpec,
        analyze_weibull_life,
        compute_arrhenius_acceleration,
        evaluate_system_reliability,
    )
    from kenforma.routing.water_hammer_surge import (
        PipeLineSpec,
        analyze_water_hammer,
        size_bladder_accumulator,
    )
    from kenforma.tolerance.kinematic_mount import KinematicMountSpec, analyze_kinematic_mount

    wb = analyze_weibull_life(2.5, 50000.0, 10000.0)
    af = compute_arrhenius_acceleration(0.7, 25.0, 85.0, test_hours=1000.0)
    sys_r = evaluate_system_reliability(
        [ComponentReliabilitySpec('MCU', 1, failure_rate_fit=25.0), ComponentReliabilitySpec('Sensor', 2, failure_rate_fit=15.0)],
        mission_hours=8760.0, topology='series',
    )
    km = analyze_kinematic_mount(KinematicMountSpec(
        ball_diameter=12.0 * mm, coupling_radius=60.0 * mm, mount_type='maxwell', preload_n=150.0,
    ))
    cc = compare_conformal_vs_straight_cooling(MoldCoolingSpec(
        'ABS', 2.5 * mm, 'maraging_18ni300', 6.0 * mm, 500.0 * mm,
        12.0 * mm, 10.0 * mm, 15.0 * mm, 24.0 * mm, 20.0 * mm, 6.0,
    ))
    pipe = PipeLineSpec(120000.0 * mm, 50.0 * mm, 4.0 * mm)
    wh = analyze_water_hammer(pipe, 'water', 'carbon_steel', initial_velocity_m_s=2.0, valve_closure_time_s=0.05)
    acc = size_bladder_accumulator(pipe, 'water', velocity_change_m_s=2.0, operating_pressure_bar=5.0, target_max_pressure_bar=10.0)
    ok = (
        0.0 < wb.reliability < 1.0 and af.acceleration_factor > 1.0 and 0.0 < sys_r.system_reliability < 1.0
        and km.no_liftoff is True and km.thermal_center_invariant is True
        and cc.cooling_time_reduction_pct > 0.0 and cc.uniformity_improvement_pct > 0.0
        and wh.joukowsky_surge_bar > 0.0 and acc.recommended_standard_volume_l > 0.0
    )
    return BenchV8TaskResult(
        '39_weibull_kinematic_conformal_hammer', 'PLM/Tol/AM/Fluid', ok,
        'Audited Weibull/Arrhenius reliability, Maxwell kinematic mount, conformal cooling & Joukowsky surge',
        {
            'sys_rel': round(float(sys_r.system_reliability), 4),
            'cooling_saved_pct': round(float(cc.cooling_time_reduction_pct), 1),
            'surge_bar': round(float(wh.joukowsky_surge_bar), 1),
        },
    )


def _task_40_stage_motor_manifest() -> BenchV8TaskResult:
    from kenforma.assembly.hero_linear_stage import LinearStageSpec, analyze_linear_stage
    from kenforma.export.assembly_manifest import AssemblyNode, PMICallout, build_assembly_manifest
    from kenforma.physics.motor_drive_cycle import (
        DriveCycleSegment,
        PMSMMotorSpec,
        analyze_steady_state_point,
        simulate_motor_drive_cycle,
    )

    stage = analyze_linear_stage(LinearStageSpec(
        stroke=300.0 * mm, screw_diameter=20.0 * mm, screw_lead=10.0 * mm,
        carriage_length=90.0 * mm, base_width=110.0 * mm, base_thickness=18.0 * mm,
        rail_width=15.0 * mm, rail_height=15.0 * mm, end_block_length=25.0 * mm,
        carriage_height=22.0 * mm, payload_mass_kg=15.0, carriage_mass_kg=2.5,
        max_velocity_m_s=0.5, max_accel_m_s2=4.0,
    ))
    motor = PMSMMotorSpec(
        torque_constant_kt_nm_per_a=0.45, phase_resistance_20c_ohm=0.25, pole_pairs=4,
        kh_hysteresis_w_per_hz=0.04, ke_eddy_w_per_hz2=1.2e-4,
        r_th_winding_to_housing_k_w=0.6, r_th_housing_to_ambient_k_w=1.2,
        c_th_winding_j_k=450.0, c_th_housing_j_k=1800.0,
    )
    ss = analyze_steady_state_point(motor, torque_nm=2.0, rpm=2000.0)
    dc = simulate_motor_drive_cycle(motor, [
        DriveCycleSegment('burst', 6.0, 2000.0, 10.0),
        DriveCycleSegment('cruise', 2.0, 2000.0, 60.0),
    ])
    root = AssemblyNode('ASM-59', 'Linear Actuator', 'A', children=(
        AssemblyNode('P1', 'Base', unit_mass_kg=1.5, cg_mm=(-30.0, 0.0, 0.0), pmi_callouts=(PMICallout('C1', 'flatness', '0.05'),)),
        AssemblyNode('P2', 'Carriage', unit_mass_kg=0.5, cg_mm=(30.0, 0.0, 0.0)),
    ))
    man = build_assembly_manifest(root)
    man_json = json.loads(man.to_json())
    ok = (
        stage.drive_torque_nm > 0.0 and stage.buckling_safety_factor > 1.0 and len(stage.bom) >= 5
        and ss.passes_thermal is True and dc.peak_winding_temp_c > 25.0
        and abs(man.mass_properties.total_mass_kg - 2.0) < 1e-9
        and man_json['pmi_summary']['total_callouts'] == 1
    )
    return BenchV8TaskResult(
        '40_stage_motor_manifest', 'Assembly/Motor/Export', ok,
        'Sized hero linear stage, PMSM electro-thermal drive cycle & BOM/PMI assembly manifest',
        {
            'stage_torque_nm': round(float(stage.drive_torque_nm), 3),
            'motor_peak_c': round(float(dc.peak_winding_temp_c), 1),
            'manifest_mass_kg': round(float(man.mass_properties.total_mass_kg), 2),
        },
    )


def run_autonomous_bench_v8(workspace_dir: str | Path) -> BenchV8SuiteResult:
    """Execute all 40 deterministic closed-loop multi-discipline engineering tasks."""
    from kenforma.mcp import KenformaMCPServer

    ws = Path(workspace_dir)
    ws.mkdir(parents=True, exist_ok=True)
    server = KenformaMCPServer(ws, allow_occ=False)

    v7 = run_autonomous_bench_v7(ws / 'v7_core')
    tasks_v7 = tuple(
        BenchV8TaskResult(t.task_id, t.discipline, t.passed, t.summary, t.outputs) for t in v7.tasks
    )
    tasks_new = (
        _task_36_mcp_v12_jsonrpc_suite(server),
        _task_37_heatsink_oring_planetary_strip(),
        _task_38_vessel_cryo_toolreach_clevis(),
        _task_39_weibull_kinematic_conformal_hammer(),
        _task_40_stage_motor_manifest(),
    )
    tasks = tasks_v7 + tasks_new
    passed = sum(1 for t in tasks if t.passed)
    total = len(tasks)
    return BenchV8SuiteResult(
        tasks=tasks,
        passed_count=passed,
        total_count=total,
        pass_rate_pct=100.0 * passed / total,
    )
