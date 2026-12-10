"""AI-Native Closed-Loop Autonomous Engineering Benchmark v10 (50 Multi-Discipline Tasks).

Executes 50 deterministic pure-Python closed-loop tasks over ``KenformaMCPServer``
stdio JSON-RPC 2.0 and all shipped Kenforma CAD/CAE/CAM/Routing/AM/Drawing/PLM/Export
engines (Sprints 1–69) with zero OCC, PyQt6, OpenGL, or LLM imports and zero
wall-clock timing checks.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from kenforma.mcp.bench_v9 import run_autonomous_bench_v9
from kenforma.units import meter, mm

__all__ = [
    'BenchV10SuiteResult',
    'BenchV10TaskResult',
    'run_autonomous_bench_v10',
]


@dataclass(frozen=True)
class BenchV10TaskResult:
    """Result of one deterministic autonomous engineering benchmark v10 task."""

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
class BenchV10SuiteResult:
    """Aggregated 50-task autonomous engineering benchmark v10 scorecard."""

    tasks: tuple[BenchV10TaskResult, ...]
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


def _task_46_mcp_v15_jsonrpc_suite(server: Any) -> BenchV10TaskResult:
    list_resp = server.handle_request({'jsonrpc': '2.0', 'id': 0, 'method': 'tools/list', 'params': {}})
    n_tools = len(list_resp['result']['tools'])
    worm = _mcp_call(
        server, 'kenforma_worm_gear_pair',
        {
            'axial_module_mm': 3.0, 'worm_starts': 2, 'gear_teeth': 40,
            'worm_pitch_diameter_mm': 42.0, 'gear_face_width_mm': 24.0,
            'worm_rpm': 1500.0, 'input_power_kw': 2.0,
        },
    )
    gusset = _mcp_call(
        server, 'kenforma_ibeam_gusset_joint',
        {
            'beam': {'depth_mm': 250.0, 'flange_width_mm': 146.0, 'flange_thickness_mm': 12.0, 'web_thickness_mm': 8.0, 'member_length_mm': 1200.0},
            'gusset': {'plate_length_mm': 260.0, 'plate_height_mm': 220.0, 'plate_thickness_mm': 14.0, 'bolt_diameter_mm': 20.0, 'bolt_rows': 2, 'bolt_cols': 3},
            'axial_load_kn': 200.0,
        },
    )
    prop = _mcp_call(server, 'kenforma_propeller_blade_bem', {'rpm': 4200.0, 'freestream_velocity_m_s': 18.0})
    ok = bool(
        n_tools >= 92
        and worm['velocity_ratio'] == 20.0 and 0.3 < worm['meshing_efficiency'] < 1.0
        and gusset['passes_aisc'] is True and gusset['n_bolts'] == 6
        and prop['thrust_n'] > 0.0
    )
    return BenchV10TaskResult(
        '46_mcp_v15_jsonrpc_suite', 'MCP v15', ok,
        'Verified >=92 MCP tools and closed-loop worm-gear, AISC gusset & BEM propeller RPCs',
        {'n_tools': n_tools, 'worm_eta': round(float(worm['meshing_efficiency']), 3), 'prop_thrust_n': round(float(prop['thrust_n']), 1)},
    )


def _task_47_gearbox_shrinkfit_hydcyl_fld() -> BenchV10TaskResult:
    from kenforma.fem.shrink_fit_assembly import ShrinkFitSpec, analyze_shrink_fit_assembly
    from kenforma.sheet_metal.springback_fld import analyze_forming_limit_diagram, analyze_springback_compensation
    from kenforma.toolbox.hydraulic_cylinder import analyze_hydraulic_cylinder, get_hydraulic_cylinder_preset
    from kenforma.toolbox.occ_gearbox_housing import GearboxHousingSpec, analyze_gearbox_housing

    gbx = analyze_gearbox_housing(GearboxHousingSpec(input_power_kw=6.0, gearbox_efficiency=0.95))
    sf = analyze_shrink_fit_assembly(ShrinkFitSpec(
        interface_diameter=50.0 * mm, hub_outer_diameter=95.0 * mm,
        hub_length=60.0 * mm, diametral_interference=0.06 * mm,
        operating_rpm=3000.0, applied_torque_nm=400.0,
    ))
    cyl = analyze_hydraulic_cylinder(get_hydraulic_cylinder_preset('nfpa_2h_100mm_heavy'))
    fld = analyze_forming_limit_diagram(1.2 * mm, [(0.15, 0.0), (0.20, -0.08)], material='dqsk_steel')
    sb = analyze_springback_compensation(1.2 * mm, 6.0 * mm, target_bend_angle_deg=90.0, material='dqsk_steel')
    ok = bool(
        gbx.bolt_shear_sf > 2.0 and gbx.body_torsional_sf > 2.0
        and sf.static_interface_pressure_mpa > sf.operating_interface_pressure_mpa > 0.0
        and cyl.rod_buckling_sf > 1.0 and fld.is_formable is True
        and sb.required_die_overbend_angle_deg > 90.0
    )
    return BenchV10TaskResult(
        '47_gearbox_shrinkfit_hydcyl_fld', 'Gearbox/FEM/Hyd/Sheet', ok,
        'Verified gearbox housing, shrink-fit spin loosening, NFPA cylinder & stamping FLD/springback',
        {'gbx_sf': round(float(gbx.bolt_shear_sf), 2), 'sf_p_op_mpa': round(float(sf.operating_interface_pressure_mpa), 1), 'die_deg': round(float(sb.required_die_overbend_angle_deg), 2)},
    )


def _task_48_gripper_vaporchamber_wedm_compbolt() -> BenchV10TaskResult:
    from kenforma.assembly.occ_parallel_gripper import ParallelGripperSpec, analyze_parallel_gripper
    from kenforma.cam.wire_edm_4axis import WireEDM4AxisSpec, analyze_wire_edm_4axis
    from kenforma.fem.composite_bolted_joint import CompositeBoltedJointSpec, analyze_composite_bolted_joint
    from kenforma.physics.two_phase_vapor_chamber import VaporChamberSpec, analyze_vapor_chamber_spreader

    grip = analyze_parallel_gripper(ParallelGripperSpec())
    vc = analyze_vapor_chamber_spreader(VaporChamberSpec(
        spreader_length=120.0 * mm, spreader_width=100.0 * mm, spreader_thickness=4.0 * mm,
        source_length=25.0 * mm, source_width=25.0 * mm, heat_load_w=150.0,
    ))
    wedm = analyze_wire_edm_4axis(WireEDM4AxisSpec(
        material='d2_tool_steel', workpiece_height_mm=40.0, contour_length_mm=180.0,
        n_skim_passes=2, taper_angle_deg=8.0,
    ))
    cbj = analyze_composite_bolted_joint(CompositeBoltedJointSpec(
        fastener_diameter=6.35 * mm, strip_width=38.0 * mm, row_pitch=26.0 * mm,
        edge_distance=19.0 * mm, plate1_thickness=4.0 * mm, plate2_thickness=4.0 * mm,
        applied_load_n=12000.0,
    ))
    ok = bool(
        grip.passes_design is True and vc.outperforms_copper is True
        and wedm.taper.within_uv_travel is True and wedm.achieved_ra_um < wedm.passes[0].surface_finish_ra_um
        and cbj.margin_of_safety > 0.0 and len(cbj.rows) == 3
    )
    return BenchV10TaskResult(
        '48_gripper_vaporchamber_wedm_compbolt', 'Robot/Thermal/EDM/FEM', ok,
        'Audited parallel gripper, two-phase vapor chamber, 4-axis wire-EDM & composite bolted joint',
        {'grip_sf': round(float(grip.grasp_safety_factor), 2), 'vc_dt_saved_c': round(float(vc.temp_reduction_c), 2), 'cbj_ms': round(float(cbj.margin_of_safety), 2)},
    )


def _task_49_dfa_backlash_multilaser_cleanroom() -> BenchV10TaskResult:
    from kenforma.additive.multilaser_lpbf import MultiLaserLPBFSpec, analyze_multilaser_lpbf
    from kenforma.plm.dfa_boothroyd import DFAPartSpec, analyze_dfa_assembly
    from kenforma.routing.cleanroom_hvac_fan import analyze_fan_affinity_and_acoustics, size_cleanroom_hepa_system
    from kenforma.tolerance.gear_backlash_budget import GearStageBacklashSpec, analyze_gear_train_backlash_budget

    dfa = analyze_dfa_assembly('Actuator', [
        DFAPartSpec(part_id='A', name='Base', fastening_method='none', is_base_part=True),
        DFAPartSpec(part_id='B', name='Cover', fastening_method='snap_fit', required_for_assembly_or_service=True),
        DFAPartSpec(part_id='C', name='Screw', qty=4, fastening_method='screw'),
    ])
    bl = analyze_gear_train_backlash_budget([
        GearStageBacklashSpec(
            name='Stage1', module=2.0 * mm, z_pinion=20, z_gear=60,
            center_distance_tol=0.03 * mm, pinion_tooth_thinning=0.02 * mm,
            gear_tooth_thinning=0.02 * mm, pinion_runout=0.015 * mm,
            gear_runout=0.02 * mm, bearing_radial_clearance=0.01 * mm,
        ),
    ])
    lpbf1 = analyze_multilaser_lpbf(MultiLaserLPBFSpec(alloy='ti_6al_4v', part_volume_cm3=80.0, part_height_mm=60.0, n_lasers=1))
    lpbf4 = analyze_multilaser_lpbf(MultiLaserLPBFSpec(alloy='ti_6al_4v', part_volume_cm3=80.0, part_height_mm=60.0, n_lasers=4))
    hvac = size_cleanroom_hepa_system(10.0 * meter, 8.0 * meter, 3.0 * meter, iso_class=7)
    fan = analyze_fan_affinity_and_acoustics(hvac.airflow_m3_s, hvac.total_system_dp_pa, 1200.0, 900.0)
    ok = bool(
        dfa.theoretical_min_part_count == 2 and dfa.eliminable_part_count == 4
        and bl.total_wc_output_arcmin >= bl.total_rss_output_arcmin > 0.0
        and lpbf4.total_build_time_hr < lpbf1.total_build_time_hr
        and fan.electrical_power_2_w < fan.electrical_power_1_w
    )
    return BenchV10TaskResult(
        '49_dfa_backlash_multilaser_cleanroom', 'PLM/Tol/AM/HVAC', ok,
        'Audited Boothroyd DFA, gear-train backlash Pareto, 4-laser LPBF & ISO 7 cleanroom HVAC fan',
        {'dfa_n_min': dfa.theoretical_min_part_count, 'bl_rss_arcmin': round(float(bl.total_rss_output_arcmin), 2), 'lpbf4_hr': round(float(lpbf4.total_build_time_hr), 2)},
    )


def _task_50_evtol_battery_release_revdiff(workspace_dir: Path) -> BenchV10TaskResult:
    from kenforma.assembly.hero_evtol_pod import EvtolPodSpec, analyze_evtol_pod
    from kenforma.export.release_package import ReleasePackageSpec, build_release_package, verify_release_package
    from kenforma.export.revision_diff import BOMItemSnapshot, FeatureSnapshot, RevisionSnapshot, diff_revisions
    from kenforma.physics.battery_pack_sizing import BatteryPackSpec, analyze_battery_pack

    pod = analyze_evtol_pod(EvtolPodSpec())
    pack = analyze_battery_pack(BatteryPackSpec(cell_preset='cell_21700_nmc', n_series=96, n_parallel=10))

    staging = workspace_dir / 'release_stage'
    staging.mkdir(parents=True, exist_ok=True)
    (staging / 'pod.kenforma').write_text('# Classification: UNCONTROLLED\n', encoding='utf-8')
    (staging / 'pod.step').write_text('ISO-10303-21;\nEND-ISO-10303-21;\n', encoding='utf-8')
    (staging / 'pod.pdf').write_bytes(b'%PDF-1.4\n%%EOF\n')
    (staging / 'pod_bom.csv').write_text('part,qty\nKF-EV-100,1\n', encoding='utf-8')
    zip_path = workspace_dir / 'evtol_rel.zip'
    man = build_release_package(staging, ReleasePackageSpec('REL-70', 'KF-EV-100', 'A', 'eVTOL Pod'), output_zip=zip_path)
    ver = verify_release_package(zip_path)

    rev_a = RevisionSnapshot(
        'KF-EV-100', 'A', 'Al 6061-T6', 1.200, (50.0, 20.0, 10.0),
        (FeatureSnapshot('Pad', 'extrude', {'depth_si': 0.010}, False, ('Pad.top',)),),
        (BOMItemSnapshot('KF-EV-100', 'Pod', 1, 1.20, 42.0, 'Al 6061-T6', 'A'),),
    )
    rev_b = RevisionSnapshot(
        'KF-EV-100', 'B', 'Al 6061-T6', 1.205, (50.2, 20.0, 10.0),
        (FeatureSnapshot('Pad', 'extrude', {'depth_si': 0.0102}, False, ('Pad.top',)),),
        (BOMItemSnapshot('KF-EV-100', 'Pod', 1, 1.205, 44.0, 'Al 6061-T6', 'B'),),
    )
    rdiff = diff_revisions(rev_a, rev_b)
    ok = bool(
        pod.passes_design is True and len(pod.bom) == 7
        and pack.nominal_voltage_v > 300.0 and pack.pack_energy_kwh > 10.0
        and man.is_complete is True and ver.is_valid is True
        and rdiff.severity == 'MINOR' and len(rdiff.feature_deltas) == 1
    )
    return BenchV10TaskResult(
        '50_evtol_battery_release_revdiff', 'Hero/Battery/Export', ok,
        'Sized Hero eVTOL pod, 96S10P Li-ion pack, SHA-256 release package & ECO revision diff',
        {'evtol_bom_items': len(pod.bom), 'pack_kwh': round(float(pack.pack_energy_kwh), 2), 'diff_severity': rdiff.severity},
    )


def run_autonomous_bench_v10(workspace_dir: str | Path) -> BenchV10SuiteResult:
    """Execute all 50 deterministic closed-loop multi-discipline engineering tasks."""
    from kenforma.mcp import KenformaMCPServer

    ws = Path(workspace_dir)
    ws.mkdir(parents=True, exist_ok=True)
    server = KenformaMCPServer(ws, allow_occ=False)

    v9 = run_autonomous_bench_v9(ws / 'v9_core')
    tasks_v9 = tuple(
        BenchV10TaskResult(t.task_id, t.discipline, t.passed, t.summary, t.outputs) for t in v9.tasks
    )
    tasks_new = (
        _task_46_mcp_v15_jsonrpc_suite(server),
        _task_47_gearbox_shrinkfit_hydcyl_fld(),
        _task_48_gripper_vaporchamber_wedm_compbolt(),
        _task_49_dfa_backlash_multilaser_cleanroom(),
        _task_50_evtol_battery_release_revdiff(ws),
    )
    tasks = tasks_v9 + tasks_new
    passed = sum(1 for t in tasks if t.passed)
    total = len(tasks)
    return BenchV10SuiteResult(
        tasks=tasks,
        passed_count=passed,
        total_count=total,
        pass_rate_pct=100.0 * passed / total,
    )
