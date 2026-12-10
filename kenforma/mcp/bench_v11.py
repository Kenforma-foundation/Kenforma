"""AI-Native Closed-Loop Autonomous Engineering Benchmark v11 (55 Multi-Discipline Tasks).

Executes 55 deterministic pure-Python closed-loop tasks over ``KenformaMCPServer``
stdio JSON-RPC 2.0 and all shipped Kenforma CAD/CAE/CAM/Routing/AM/Drawing/PLM/Export
engines (Sprints 1–74) with zero OCC, PyQt6, OpenGL, or LLM imports and zero
wall-clock timing checks.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from kenforma.mcp.bench_v10 import run_autonomous_bench_v10
from kenforma.units import meter, mm

__all__ = [
    'BenchV11SuiteResult',
    'BenchV11TaskResult',
    'run_autonomous_bench_v11',
]


@dataclass(frozen=True)
class BenchV11TaskResult:
    """Result of one deterministic autonomous engineering benchmark v11 task."""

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
class BenchV11SuiteResult:
    """Aggregated 55-task autonomous engineering benchmark v11 scorecard."""

    tasks: tuple[BenchV11TaskResult, ...]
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


def _task_51_mcp_v17_jsonrpc_suite(server: Any) -> BenchV11TaskResult:
    list_resp = server.handle_request({'jsonrpc': '2.0', 'id': 0, 'method': 'tools/list', 'params': {}})
    n_tools = len(list_resp['result']['tools'])
    lens = _mcp_call(
        server, 'kenforma_optical_lens_raytrace',
        {'diameter_mm': 50.0, 'center_thickness_mm': 10.0, 'r1_mm': 100.0, 'r2_mm': -100.0},
    )
    servo = _mcp_call(
        server, 'kenforma_hydraulic_servo_bw',
        {'bore_diameter_mm': 50.0, 'rod_diameter_mm': 25.0, 'stroke_mm': 150.0, 'moving_mass_kg': 20.0},
    )
    cfrp = _mcp_call(
        server, 'kenforma_cfrp_3dp_layup',
        {'part_length_mm': 120.0, 'part_width_mm': 30.0, 'material_preset': 'carbon_onyx'},
    )
    ok = bool(
        n_tools >= 104
        and lens['efl_mm'] > 50.0 and abs(lens['abcd_determinant'] - 1.0) < 1e-9
        and servo['natural_freq_hz'] > 10.0 and cfrp['ex_flexural_gpa'] > 5.0
    )
    return BenchV11TaskResult(
        '51_mcp_v17_jsonrpc_suite', 'MCP v17', ok,
        'Verified >=104 MCP tools and closed-loop optics, hydraulic servo & CFRP 3DP RPCs',
        {'n_tools': n_tools, 'lens_efl_mm': round(float(lens['efl_mm']), 1), 'servo_fh_hz': round(float(servo['natural_freq_hz']), 1)},
    )


def _task_52_impeller_belleville_turnmill_baffle() -> BenchV11TaskResult:
    from kenforma.cam.turn_mill_caxis import PolarPolygonSpec, plan_polar_polygon_milling
    from kenforma.physics.occ_optical_baffle import OpticalBaffleSpec, analyze_optical_baffle
    from kenforma.physics.occ_pump_impeller import PumpImpellerSpec, analyze_pump_impeller
    from kenforma.toolbox.occ_belleville_stack import BELLEVILLE_STACK_PRESETS, analyze_belleville_stack

    imp = analyze_pump_impeller(PumpImpellerSpec(
        80.0 * mm, 200.0 * mm, 24.0 * mm, 14.0 * mm, 42.0 * mm, 22.0 * mm, npsha_m=8.0,
    ))
    bel = analyze_belleville_stack(BELLEVILLE_STACK_PRESETS['din2093_a50_series4'])
    tm = plan_polar_polygon_milling(PolarPolygonSpec(30.0 * mm, 24.0 * mm, 12.0 * mm, 10.0 * mm))
    baf = analyze_optical_baffle(OpticalBaffleSpec())
    ok = bool(
        imp.actual_head_m > 15.0 and imp.cavitation_ok is True
        and bel.passes_din2092 is True and bel.stack_nominal_force_n > 0.0
        and tm.is_within_live_tool_limits is True and baf.blocks_direct_sun is True and baf.vane_count >= 2
    )
    return BenchV11TaskResult(
        '52_impeller_belleville_turnmill_baffle', 'Fluid/Spring/CAM/Optics', ok,
        'Verified pump impeller, DIN 2092 Belleville stack, G12.1 turn-mill & star-tracker baffle',
        {'imp_head_m': round(float(imp.actual_head_m), 1), 'bel_n': round(float(bel.stack_nominal_force_n), 1), 'baffle_vanes': baf.vane_count},
    )


def _task_53_fad_belt_deepdraw_uhv() -> BenchV11TaskResult:
    from kenforma.fem.api579_fad import FADAssessmentSpec, LBBSpec, analyze_api579_fad, analyze_leak_before_break
    from kenforma.physics.occ_uhv_chamber import analyze_uhv_chamber, uhv_spec_from_cf_preset
    from kenforma.sheet_metal.deep_draw_multistage import DeepDrawSpec, plan_multistage_deep_draw
    from kenforma.toolbox.timing_belt_harmonic import HarmonicDriveSpec, TimingBeltSpec, analyze_harmonic_drive, analyze_timing_belt_drive

    fad = analyze_api579_fad(FADAssessmentSpec(
        'surface_semi_elliptical', 20.0 * mm, 15.0 * mm, 140.0, 350.0, 520.0, 110.0, crack_depth=4.0 * mm,
    ))
    lbb = analyze_leak_before_break(LBBSpec(250.0 * mm, 15.0 * mm, 6.0, 350.0, 520.0, 150.0))
    belt = analyze_timing_belt_drive(TimingBeltSpec('HTD_5M', 20, 40, 15.0, 1500.0, 4.0, target_center_distance_mm=160.0))
    harm = analyze_harmonic_drive(HarmonicDriveSpec())
    dd = plan_multistage_deep_draw(DeepDrawSpec(50.0 * mm, 80.0 * mm, 1.0 * mm))
    uhv = analyze_uhv_chamber(uhv_spec_from_cf_preset('CF100'))
    ok = bool(
        fad.is_acceptable is True and lbb.passes_lbb is True
        and belt.passes_design is True and harm.gear_ratio == 100.0
        and dd.is_feasible is True and dd.num_stages >= 2
        and uhv.base_pressure_torr < 1e-7
    )
    return BenchV11TaskResult(
        '53_fad_belt_deepdraw_uhv', 'Fracture/Drive/Sheet/UHV', ok,
        'Verified API 579 FAD/LBB, HTD/harmonic drive, multi-stage deep draw & CF100 UHV spool',
        {'fad_rf': round(float(fad.reserve_factor), 2), 'dd_stages': dd.num_stages, 'uhv_torr': float(f'{uhv.base_pressure_torr:.2e}')},
    )


def _task_54_magnetics_binderjet_wirecutlist() -> BenchV11TaskResult:
    from kenforma.additive.binder_jet_sintering import BinderJetSinterSpec, analyze_binder_jet_sintering
    from kenforma.drawing.wire_cutlist_cloud import RevisionCloudSpec, WireConnectionInput, compile_wire_cutlist, render_revision_cloud_svg
    from kenforma.physics.magnetics_actuator import HalbachArraySpec, VoiceCoilSpec, analyze_halbach_array, analyze_voice_coil_motor

    hal = analyze_halbach_array(HalbachArraySpec('linear', 'ndfeb_n52', 8, 40.0 * mm, 10.0 * mm, 2.0 * mm))
    vcm = analyze_voice_coil_motor(VoiceCoilSpec(0.65, 32.0 * mm, 120, 0.5 * mm, 1.5))
    bj = analyze_binder_jet_sintering(BinderJetSinterSpec('ss_316l', (40.0, 30.0, 20.0), 15.0))
    wc = compile_wire_cutlist([
        WireConnectionInput('W1', 'J1-1', 'J2-1', 250.0 * mm, awg=18, color='RED'),
        WireConnectionInput('W2', 'J1-2', 'J2-2', 300.0 * mm, awg=18, color='BLK'),
    ])
    rc = render_revision_cloud_svg(RevisionCloudSpec(10.0 * mm, 10.0 * mm, 60.0 * mm, 30.0 * mm))
    ok = bool(
        hal.peak_gap_flux_t > 0.5 and vcm.thermal_current_ok is True
        and bj.prescale_z > bj.prescale_x > 1.0
        and '<g' in wc.svg and '<g' in rc.svg and wc.total_wires == 2
    )
    return BenchV11TaskResult(
        '54_magnetics_binderjet_wirecutlist', 'Mag/AM/Draw', ok,
        'Audited Halbach/VCM magnetics, binder-jet sintering pre-scale & wire cut-list/rev-cloud SVG',
        {'halbach_t': round(float(hal.peak_gap_flux_t), 3), 'bj_prescale_z': round(float(bj.prescale_z), 3), 'wire_mass_g': round(float(wc.total_mass_g), 2)},
    )


def _task_55_spares_impact_wavefront_hydrogen() -> BenchV11TaskResult:
    from kenforma.fem.impact_energy_absorber import ImpactAbsorberSpec, analyze_impact_absorber
    from kenforma.plm.spares_tco import SparePartSpec, optimize_spare_stock
    from kenforma.routing.hydrogen_piping_vent import analyze_hydrogen_piping, size_hydrogen_relief_vent
    from kenforma.tolerance.optical_wavefront import analyze_optical_wavefront, generate_zernike_surface_map

    sp = optimize_spare_stock(SparePartSpec('SP-1', 'Servo Valve', 2, 20000.0, 30.0, 800.0), fleet_size=50, annual_duty_hours=4000.0)
    imp = analyze_impact_absorber(ImpactAbsorberSpec('al_honeycomb_5052', 25.0, 1.5 * meter, 60.0 * mm, 60.0 * mm, 90.0 * mm))
    zmap = generate_zernike_surface_map(50.0, {'defocus': 20.0, 'primary_spherical': 5.0}, grid_n=15)
    wf = analyze_optical_wavefront(zmap, aperture_radius_mm=50.0, wavelength_nm=632.8)
    h2 = analyze_hydrogen_piping(25.4 * mm, 35.0, wall_thickness=4.0 * mm, material='ss_316l')
    vent = size_hydrogen_relief_vent(35.0, 8.0 * mm)
    ok = bool(
        sp.achieved_fill_rate >= 0.95 and imp.passes_design is True
        and wf.is_diffraction_limited is True and wf.strehl_pttd_removed >= 0.80
        and h2.is_wall_compliant is True and vent.mass_flow_rate_kg_s > 0.0
    )
    return BenchV11TaskResult(
        '55_spares_impact_wavefront_hydrogen', 'PLM/FEM/Optics/H2', ok,
        'Audited Poisson spares, honeycomb drop-test, Zernike wavefront Strehl & ASME B31.12 H2 piping',
        {'spares_opt': sp.optimal_stock, 'impact_g': round(float(imp.peak_deceleration_g), 1), 'strehl': round(float(wf.strehl_pttd_removed), 3)},
    )


def run_autonomous_bench_v11(workspace_dir: str | Path) -> BenchV11SuiteResult:
    """Execute all 55 deterministic closed-loop multi-discipline engineering tasks."""
    from kenforma.mcp import KenformaMCPServer

    ws = Path(workspace_dir)
    ws.mkdir(parents=True, exist_ok=True)
    server = KenformaMCPServer(ws, allow_occ=False)

    v10 = run_autonomous_bench_v10(ws / 'v10_core')
    tasks_v10 = tuple(
        BenchV11TaskResult(t.task_id, t.discipline, t.passed, t.summary, t.outputs) for t in v10.tasks
    )
    tasks_new = (
        _task_51_mcp_v17_jsonrpc_suite(server),
        _task_52_impeller_belleville_turnmill_baffle(),
        _task_53_fad_belt_deepdraw_uhv(),
        _task_54_magnetics_binderjet_wirecutlist(),
        _task_55_spares_impact_wavefront_hydrogen(),
    )
    tasks = tasks_v10 + tasks_new
    passed = sum(1 for t in tasks if t.passed)
    total = len(tasks)
    return BenchV11SuiteResult(
        tasks=tasks,
        passed_count=passed,
        total_count=total,
        pass_rate_pct=100.0 * passed / total,
    )
