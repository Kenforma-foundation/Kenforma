"""AI-Native Closed-Loop Autonomous Engineering Benchmark v3 (16 Multi-Discipline Tasks).

Executes 16 deterministic pure-Python closed-loop tasks over ``KenformaMCPServer``
stdio JSON-RPC 2.0 and all major Kenforma CAD/CAE/CAM/Routing/AM/PLM engines
with zero OCC, PyQt6, OpenGL, or LLM imports and zero wall-clock timing checks.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

import numpy as np

from kenforma.mcp.bench_v2 import (
    _task_01_cad_graph_and_autodraw,
    _task_02_sketch3d_piping,
    _task_03_motion_kinematics,
    _task_04_mold_draft_and_split,
    _task_05_cam_pocket_gcode,
    _task_06_tolerance_stackup,
    _task_07_assembly_mass_props,
    _task_08_fatigue_and_bolts,
    _task_09_power_transmission,
    _task_10_plm_eco_and_should_cost,
)
from kenforma.units import mm

__all__ = [
    'BenchV3SuiteResult',
    'BenchV3TaskResult',
    'run_autonomous_bench_v3',
]


@dataclass(frozen=True)
class BenchV3TaskResult:
    """Result of one deterministic autonomous engineering benchmark v3 task."""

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
class BenchV3SuiteResult:
    """Aggregated 16-task autonomous engineering benchmark v3 scorecard."""

    tasks: tuple[BenchV3TaskResult, ...]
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


def _wrap_v2(res: Any) -> BenchV3TaskResult:
    return BenchV3TaskResult(res.task_id, res.discipline, res.passed, res.summary, res.outputs)


def _task_04_mold_and_cooling(server: Any) -> BenchV3TaskResult:
    from kenforma.mold.injection_sizing import compute_cooling_time_s

    base = _task_04_mold_draft_and_split(server)
    t_cool = compute_cooling_time_s(wall_thickness=2.5 * mm, polymer='abs')
    ok = base.passed and t_cool.cooling_time_s > 0.0
    return BenchV3TaskResult(
        '04_mold_draft_split_cooling', 'Mold/Tooling', ok,
        'Classified draft, parting line, split blocks & 1D Fourier cooling time',
        {**base.outputs, 'cooling_time_s': round(t_cool.cooling_time_s, 3)},
    )


def _task_05_cam_25d_5axis_lathe(server: Any) -> BenchV3TaskResult:
    from kenforma.cam.indexed_5axis import RotaryHeadConfig, generate_3plus2_facing_gcode
    from kenforma.cam.toolpath import CuttingParams, EndMillTool
    from kenforma.cam.turning_lathe import generate_lathe_threading_gcode

    base = _task_05_cam_pocket_gcode(server)
    tool = EndMillTool(tool_type='flat', diameter=10.0 * mm, flute_length=25.0 * mm)
    params = CuttingParams(8000.0, 800.0, 200.0, 2.0 * mm, 0.5, 20.0 * mm)
    ax5 = generate_3plus2_facing_gcode(
        (0.0, 1.0, 1.0), 40.0 * mm, 30.0 * mm, 2.0 * mm, 0.0 * mm,
        tool, params, config=RotaryHeadConfig('trunnion_AC'),
    )
    lathe = generate_lathe_threading_gcode(20.0 * mm, 2.5 * mm, 25.0 * mm)
    ok = base.passed and 'G68.2' in ax5.gcode and 'G69' in ax5.gcode and 'G76' in lathe.gcode
    return BenchV3TaskResult(
        '05_cam_25d_5axis_lathe', 'CAM', ok,
        'Generated 2.5D pocket, 5-axis G68.2 indexed, and CNC lathe G76 G-code',
        {'pocket_ok': base.passed, 'g68_2': 'G68.2' in ax5.gcode, 'g76': 'G76' in lathe.gcode},
    )


def _task_06_gdt_and_iso286(server: Any) -> BenchV3TaskResult:
    from kenforma.tolerance.iso286_fits import compute_iso286_fit, compute_press_fit_torque

    base = _task_06_tolerance_stackup(server)
    fit = compute_iso286_fit(25.0 * mm, 'H7', 'p6')
    press = compute_press_fit_torque(25.0 * mm, 45.0 * mm, 30.0 * mm, 0.015 * mm)
    ok = base.passed and fit.fit_type == 'interference' and press.max_torque_nm > 0.0
    return BenchV3TaskResult(
        '06_gdt_iso286_pressfit', 'GD&T/Tolerance', ok,
        'Verified GD&T stackup + ISO 286 H7/p6 interference press-fit torque',
        {'fit_type': fit.fit_type, 'max_torque_nm': round(press.max_torque_nm, 3)},
    )


def _task_07_mass_beam_thermal(server: Any) -> BenchV3TaskResult:
    from kenforma.physics.beam_mechanics import analyze_beam, rect_section
    from kenforma.physics.thermal_transfer import ThermalLayer, analyze_composite_wall

    base = _task_07_assembly_mass_props(server)
    sec = rect_section(20.0 * mm, 40.0 * mm)
    beam = analyze_beam(500.0 * mm, sec, elastic_modulus_gpa=200.0, load_n=1000.0)
    wall = analyze_composite_wall(
        [ThermalLayer('steel', 10.0 * mm, 50.0), ThermalLayer('insul', 25.0 * mm, 0.04)],
        area_mm2=10000.0, t_hot_c=120.0, t_cold_c=20.0,
    )
    ok = base.passed and beam.max_deflection_mm > 0.0 and wall.heat_transfer_w > 0.0
    return BenchV3TaskResult(
        '07_mass_beam_thermal', 'Physics/Thermal', ok,
        'Rolled up SE(3) mass props, beam deflection & composite wall heat flux',
        {'beam_deflection_mm': round(beam.max_deflection_mm, 4), 'heat_w': round(wall.heat_transfer_w, 4)},
    )


def _task_08_fatigue_clt_lame_lefm(server: Any) -> BenchV3TaskResult:
    from kenforma.fem.composites import LaminatePly, analyze_laminate
    from kenforma.fem.fracture_mechanics import integrate_paris_crack_growth
    from kenforma.fem.pressure_vessels import analyze_thick_wall_lame

    base = _task_08_fatigue_and_bolts(server)
    plies = [LaminatePly(ang, 0.2 * mm) for ang in (0.0, 90.0, 90.0, 0.0)]
    clt = analyze_laminate(plies)
    lame = analyze_thick_wall_lame(50.0 * mm, 70.0 * mm, 25.0)
    paris = integrate_paris_crack_growth(1.0 * mm, 8.0 * mm, 150.0, 100.0 * mm)
    ok = (
        base.passed
        and float(np.linalg.norm(clt.b_matrix)) < 1e-9
        and lame.inner.hoop_stress_mpa > 25.0
        and paris.cycles_to_failure > 100.0
    )
    return BenchV3TaskResult(
        '08_fatigue_clt_lame_lefm', 'FEM/Fracture', ok,
        'Verified Goodman fatigue, symmetric CLT, Lamé vessel & Paris crack life',
        {'clt_b_norm': round(float(np.linalg.norm(clt.b_matrix)), 9), 'lame_hoop_mpa': round(lame.inner.hoop_stress_mpa, 2), 'paris_n': round(paris.cycles_to_failure, 1)},
    )


def _task_09_simp_topology_opt() -> BenchV3TaskResult:
    from kenforma.fem.topology_opt import TopologyOptSpec, run_simp_topology_opt

    res = run_simp_topology_opt(TopologyOptSpec(nx=16, ny=6, volfrac=0.45, max_iter=15, support='cantilever'))
    ok = (
        res.final_compliance < res.initial_compliance
        and abs(res.final_volfrac - 0.45) < 0.02
    )
    return BenchV3TaskResult(
        '09_simp_topology_opt', 'Generative/TopOpt', ok,
        'Minimized 2D SIMP compliance under exact volume fraction constraint',
        {'compliance_drop_pct': round(res.compliance_reduction_pct, 2), 'final_volfrac': round(res.final_volfrac, 4)},
    )


def _task_10_toolbox_gears_welds_cam(server: Any) -> BenchV3TaskResult:
    from kenforma.toolbox.cam_profiles import CamSegment, synthesize_cam_profile
    from kenforma.toolbox.weld_sizing import analyze_fillet_weld

    base = _task_09_power_transmission(server)
    weld = analyze_fillet_weld(6.0 * mm, 100.0 * mm, shear_load_n=12000.0, electrode='E70XX')
    segs = (
        CamSegment('cycloidal', 90.0, 0.0, 15.0),
        CamSegment('dwell', 90.0, 15.0, 15.0),
        CamSegment('cycloidal', 90.0, 15.0, 0.0),
        CamSegment('dwell', 90.0, 0.0, 0.0),
    )
    cam = synthesize_cam_profile(40.0 * mm, 8.0 * mm, segs, n_samples=180)
    ok = base.passed and weld.safety_factor > 1.0 and cam.undercut_free is True
    return BenchV3TaskResult(
        '10_toolbox_gears_welds_cam', 'Mechanical Toolbox', ok,
        'Verified gears/springs/bearings + AWS D1.1 fillet weld + cycloidal cam',
        {'weld_sf': round(weld.safety_factor, 3), 'cam_undercut_free': cam.undercut_free},
    )


def _task_11_electrical_nailboard() -> BenchV3TaskResult:
    from kenforma.routing.harness import AWG_PRESETS, HarnessSegment, HarnessWire
    from kenforma.routing.nailboard import flatten_harness_to_nailboard

    segs = [
        HarnessSegment('trunk', [(0.0 * mm, 0.0 * mm, 0.0 * mm), (100.0 * mm, 0.0 * mm, 0.0 * mm), (100.0 * mm, 50.0 * mm, 20.0 * mm)], 20.0 * mm),
        HarnessSegment('leg_a', [(100.0 * mm, 50.0 * mm, 20.0 * mm), (140.0 * mm, 80.0 * mm, 20.0 * mm)], 15.0 * mm),
        HarnessSegment('leg_b', [(100.0 * mm, 50.0 * mm, 20.0 * mm), (140.0 * mm, 20.0 * mm, 40.0 * mm)], 15.0 * mm),
    ]
    wires = [
        HarnessWire('W1', AWG_PRESETS[14], ('trunk', 'leg_a'), 'red', 'PWR', current_a=5.0),
        HarnessWire('W2', AWG_PRESETS[16], ('trunk', 'leg_b'), 'black', 'GND', current_a=5.0),
    ]
    layout = flatten_harness_to_nailboard(segs, wires)
    root = ET.fromstring(layout.to_svg())
    ok = root.tag.endswith('svg') and layout.total_harness_length_mm > 150.0 and len(layout.branches) == 3
    return BenchV3TaskResult(
        '11_electrical_nailboard', 'Electrical Routing', ok,
        'Audited 3D harness and flattened to true-length 2D nailboard SVG',
        {'total_harness_length_mm': round(layout.total_harness_length_mm, 3), 'n_branches': len(layout.branches)},
    )


def _task_12_hydraulics_and_hvac() -> BenchV3TaskResult:
    from kenforma.routing.hvac_ducts import DuctSegment, analyze_hvac_duct_run, equivalent_circular_diameter
    from kenforma.routing.hydraulics import PipeSegment, analyze_pipe_run

    pipe = analyze_pipe_run([PipeSegment('P1', 10000.0 * mm, 25.0 * mm)], flow_rate_lpm=60.0, fluid='water_20c')
    de = equivalent_circular_diameter(400.0 * mm, 200.0 * mm)
    duct = analyze_hvac_duct_run(
        [DuctSegment('D1', 15000.0 * mm, 'rectangular', 400.0 * mm, height=200.0 * mm)],
        airflow_cfm=800.0,
    )
    ok = pipe.total_pressure_drop_kpa > 0.0 and float(de.to('mm').magnitude) > 250.0 and duct.total_static_pressure_pa > 0.0
    return BenchV3TaskResult(
        '12_hydraulics_hvac', 'Piping/HVAC', ok,
        'Computed Darcy-Weisbach pipe head loss and ASHRAE Huebscher duct sizing',
        {'pipe_dp_kpa': round(pipe.total_pressure_drop_kpa, 3), 'duct_dp_pa': round(duct.total_static_pressure_pa, 3)},
    )


def _task_13_exploded_and_interference() -> BenchV3TaskResult:
    from kenforma.assembly.exploded_view import evaluate_exploded_poses, generate_auto_explosion
    from kenforma.assembly.interference_audit import audit_assembly_clearances

    bboxes = {
        'base': ((0.0, 0.0, 0.0), (20.0, 20.0, 10.0)),
        'cover': ((0.0, 0.0, 10.0), (20.0, 20.0, 20.0)),
    }
    steps = generate_auto_explosion(bboxes, primary_axis=(0.0, 0.0, 1.0), gap_mm=20.0)
    base_t = {k: np.eye(4) for k in bboxes}
    exp = evaluate_exploded_poses(base_t, steps, progress=1.0, instance_bboxes_mm=bboxes)
    audit = audit_assembly_clearances(bboxes, min_required_clearance_mm=0.0)
    ok = exp.separated_all_pairs is True and exp.min_gap_mm >= 19.9 and audit.n_contacts == 1
    return BenchV3TaskResult(
        '13_exploded_interference', 'Assemblies', ok,
        'Generated collision-free auto-explosion and pairwise contact/clearance audit',
        {'min_gap_mm': round(exp.min_gap_mm, 3), 'n_contacts': audit.n_contacts},
    )


def _task_14_sheet_metal_and_nesting() -> BenchV3TaskResult:
    from kenforma.sheet_metal.manufacturing import compute_bend_allowance
    from kenforma.sheet_metal.nesting_2d import NestPart, SheetStock, nest_flat_patterns

    ba = compute_bend_allowance(2.0 * mm, 3.0 * mm, 90.0, material='steel_mild_1018')
    parts = [NestPart('P1', 80.0 * mm, 40.0 * mm, quantity=4), NestPart('P2', 60.0 * mm, 30.0 * mm, quantity=3)]
    stock = SheetStock(300.0 * mm, 200.0 * mm, kerf=0.5 * mm, margin=5.0 * mm)
    nest = nest_flat_patterns(parts, stock)
    root = ET.fromstring(nest.to_svg(0))
    ok = ba.bend_allowance_mm > 0.0 and nest.total_parts_placed == 7 and root.tag.endswith('svg')
    return BenchV3TaskResult(
        '14_sheet_metal_nesting', 'Sheet Metal', ok,
        'Computed DIN 6935 bend allowance and 2D BFDH flat-pattern cut sheet SVG',
        {'ba_mm': round(ba.bend_allowance_mm, 4), 'placed': nest.total_parts_placed},
    )


def _task_15_additive_tpms_and_exports(ws: Path) -> BenchV3TaskResult:
    from kenforma.additive.build_prep import estimate_am_build
    from kenforma.additive.export_3mf_stl import export_3mf, export_binary_stl
    from kenforma.additive.lattice_tpms import compute_gibson_ashby_properties, evaluate_tpms_field
    from kenforma.export.gltf import GltfMeshInstance, export_glb
    from kenforma.export.obj_ply import export_obj

    tpms = evaluate_tpms_field('gyroid', 10.0 * mm, (20.0 * mm, 20.0 * mm, 20.0 * mm), grid_n=12, wall_threshold=0.0, mode='solid_network')
    ga = compute_gibson_ashby_properties(0.25, 110.0, 900.0, 4.43, behavior='stretch_dominated')
    verts = np.array([[0, 0, 0], [10, 0, 0], [0, 10, 0], [0, 0, 10]], dtype=np.float32)
    tris = np.array([[0, 2, 1], [0, 1, 3], [1, 2, 3], [2, 0, 3]], dtype=np.uint32)
    am = estimate_am_build(verts, tris, process='fdm_pla')
    stl = export_binary_stl(verts, tris, ws / 'bench.stl')
    mf = export_3mf(verts, tris, ws / 'bench.3mf')
    mesh_inst = [GltfMeshInstance('tetra', verts, tris)]
    glb = export_glb(mesh_inst, ws / 'bench.glb')
    obj = export_obj(mesh_inst, ws / 'bench.obj')
    ok = (
        tpms.relative_density > 0.0
        and ga.effective_modulus_gpa > 0.0
        and am.build_time_hr > 0.0
        and Path(stl.path).is_file()
        and Path(mf.path).is_file()
        and Path(glb.path).is_file()
        and Path(obj.obj_path).is_file()
    )
    return BenchV3TaskResult(
        '15_additive_tpms_exports', 'Additive/Export', ok,
        'Computed Gyroid TPMS Gibson-Ashby, AM build & STL/3MF/GLB/OBJ exports',
        {'ga_e_gpa': round(ga.effective_modulus_gpa, 2), 'build_hr': round(am.build_time_hr, 4)},
    )


def _task_16_plm_vault_eco_cost(ws: Path) -> BenchV3TaskResult:
    from kenforma.plm.vault import LifecycleState, LocalRevisionVault

    base = _task_10_plm_eco_and_should_cost()
    vault = LocalRevisionVault(ws / 'vault')
    sample = ws / 'part_v1.txt'
    sample.write_text('rev A geometry', encoding='utf-8')
    vault.create_or_checkin('HSG-01', sample, user='alice', message='Initial')
    vault.transition_state('HSG-01', LifecycleState.IN_REVIEW, user='alice')
    item = vault.transition_state('HSG-01', LifecycleState.RELEASED, user='qa')
    ok = base.passed and item.latest.state == LifecycleState.RELEASED and vault.verify_integrity().ok
    return BenchV3TaskResult(
        '16_plm_vault_eco_cost', 'PLM/Vault/Cost', ok,
        'Checked in/released part in LocalRevisionVault + BOM ECO & should-cost',
        {**base.outputs, 'vault_state': item.latest.state.value},
    )


def run_autonomous_bench_v3(workspace_dir: str | Path) -> BenchV3SuiteResult:
    """Execute all 16 deterministic closed-loop multi-discipline engineering tasks."""
    from kenforma.mcp import KenformaMCPServer

    ws = Path(workspace_dir)
    ws.mkdir(parents=True, exist_ok=True)
    server = KenformaMCPServer(ws, allow_occ=False)

    tasks = (
        _wrap_v2(_task_01_cad_graph_and_autodraw(server, ws)),
        _wrap_v2(_task_02_sketch3d_piping(server)),
        _wrap_v2(_task_03_motion_kinematics(server)),
        _task_04_mold_and_cooling(server),
        _task_05_cam_25d_5axis_lathe(server),
        _task_06_gdt_and_iso286(server),
        _task_07_mass_beam_thermal(server),
        _task_08_fatigue_clt_lame_lefm(server),
        _task_09_simp_topology_opt(),
        _task_10_toolbox_gears_welds_cam(server),
        _task_11_electrical_nailboard(),
        _task_12_hydraulics_and_hvac(),
        _task_13_exploded_and_interference(),
        _task_14_sheet_metal_and_nesting(),
        _task_15_additive_tpms_and_exports(ws),
        _task_16_plm_vault_eco_cost(ws),
    )
    passed = sum(1 for t in tasks if t.passed)
    total = len(tasks)
    return BenchV3SuiteResult(
        tasks=tasks,
        passed_count=passed,
        total_count=total,
        pass_rate_pct=100.0 * passed / total,
    )
