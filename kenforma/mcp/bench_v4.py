"""AI-Native Closed-Loop Autonomous Engineering Benchmark v4 (20 Multi-Discipline Tasks).

Executes 20 deterministic pure-Python closed-loop tasks over ``KenformaMCPServer``
stdio JSON-RPC 2.0 and all shipped Kenforma CAD/CAE/CAM/Routing/AM/PLM engines
with zero OCC, PyQt6, OpenGL, or LLM imports and zero wall-clock timing checks.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from kenforma.mcp.bench_v2 import (
    _task_01_cad_graph_and_autodraw,
    _task_02_sketch3d_piping,
    _task_03_motion_kinematics,
    _task_10_plm_eco_and_should_cost,
)
from kenforma.mcp.bench_v3 import (
    _task_04_mold_and_cooling,
    _task_05_cam_25d_5axis_lathe,
    _task_06_gdt_and_iso286,
    _task_07_mass_beam_thermal,
    _task_08_fatigue_clt_lame_lefm,
    _task_10_toolbox_gears_welds_cam,
    _task_11_electrical_nailboard,
    _task_12_hydraulics_and_hvac,
    _task_14_sheet_metal_and_nesting,
    _task_15_additive_tpms_and_exports,
)
from kenforma.units import mm

__all__ = [
    'BenchV4SuiteResult',
    'BenchV4TaskResult',
    'run_autonomous_bench_v4',
]


@dataclass(frozen=True)
class BenchV4TaskResult:
    """Result of one deterministic autonomous engineering benchmark v4 task."""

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
class BenchV4SuiteResult:
    """Aggregated 20-task autonomous engineering benchmark v4 scorecard."""

    tasks: tuple[BenchV4TaskResult, ...]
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


def _wrap(res: Any) -> BenchV4TaskResult:
    return BenchV4TaskResult(res.task_id, res.discipline, res.passed, res.summary, res.outputs)


def _task_07_mass_beam_thermal_aero(server: Any) -> BenchV4TaskResult:
    from kenforma.physics.aero_acoustics import analyze_acoustic_attenuation, analyze_airfoil_polar

    base = _task_07_mass_beam_thermal(server)
    polar = analyze_airfoil_polar('2412', angle_of_attack_deg=5.0, airspeed_m_s=35.0, chord=200.0 * mm, span=1200.0 * mm)
    ac = analyze_acoustic_attenuation(95.0, distance_m=5.0, wall_mass_kg_m2=15.0, freq_hz=500.0)
    ok = base.passed and polar.lift_n > 0.0 and polar.lift_to_drag > 5.0 and ac.receiver_spl_db < 95.0
    return BenchV4TaskResult(
        '07_mass_beam_thermal_aero', 'Physics/Thermal/Aero', ok,
        'Rolled up SE(3) mass, beam, composite wall thermal, NACA 2412 polar & acoustics',
        {**base.outputs, 'lift_n': round(polar.lift_n, 2), 'receiver_spl_db': round(ac.receiver_spl_db, 2)},
    )


def _task_09_simp_topopt_watertight_am(ws: Path) -> BenchV4TaskResult:
    from kenforma.fem.topology_opt import TopologyOptSpec, run_simp_topology_opt
    from kenforma.fem.topopt_export import export_topopt_for_am

    opt = run_simp_topology_opt(TopologyOptSpec(nx=16, ny=6, volfrac=0.45, max_iter=15, support='cantilever'))
    exp = export_topopt_for_am(opt, ws / 'topopt', stem='cantilever', cell_size_mm=2.0, extrusion_depth_mm=10.0)
    ok = (
        opt.final_compliance < opt.initial_compliance
        and exp.solid_cell_count > 0
        and exp.volume_mm3 > 0.0
        and Path(exp.stl_path).is_file()
        and Path(exp.threemf_path).is_file()
    )
    return BenchV4TaskResult(
        '09_simp_topopt_watertight_am', 'Generative/TopOpt', ok,
        'Optimized 2D SIMP cantilever and exported watertight 3D STL + 3MF for AM',
        {'compliance_drop_pct': round(opt.compliance_reduction_pct, 2), 'volume_mm3': round(exp.volume_mm3, 2)},
    )


def _task_13_exploded_glb_interference(ws: Path) -> BenchV4TaskResult:
    from kenforma.assembly.interference_audit import audit_assembly_clearances
    from kenforma.export.exploded_export import export_exploded_assembly
    from kenforma.export.gltf import GltfMeshInstance

    def _box(z0: float, z1: float) -> tuple[np.ndarray, np.ndarray]:
        v = np.array(
            [
                [0, 0, z0], [20, 0, z0], [20, 20, z0], [0, 20, z0],
                [0, 0, z1], [20, 0, z1], [20, 20, z1], [0, 20, z1],
            ],
            dtype=np.float32,
        )
        t = np.array(
            [
                [0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7],
                [0, 1, 5], [0, 5, 4], [2, 3, 7], [2, 7, 6],
                [1, 2, 6], [1, 6, 5], [3, 0, 4], [3, 4, 7],
            ],
            dtype=np.uint32,
        )
        return v, t

    v0, t0 = _box(0.0, 10.0)
    v1, t1 = _box(10.0, 20.0)
    instances = [GltfMeshInstance('base', v0, t0), GltfMeshInstance('cover', v1, t1)]
    glb = export_exploded_assembly(instances, ws / 'exploded.glb', fmt='glb', gap_mm=20.0)
    bboxes = {'base': ((0.0, 0.0, 0.0), (20.0, 20.0, 10.0)), 'cover': ((0.0, 0.0, 10.0), (20.0, 20.0, 20.0))}
    audit = audit_assembly_clearances(bboxes, min_required_clearance_mm=0.0)
    ok = (
        glb.separated_all_pairs is True
        and glb.min_gap_mm >= 19.9
        and Path(glb.out_path).is_file()
        and glb.byte_length > 0
        and audit.n_contacts == 1
    )
    return BenchV4TaskResult(
        '13_exploded_glb_interference', 'Assemblies/Export', ok,
        'Exported collision-free exploded assembly .glb and audited pairwise clearances',
        {'min_gap_mm': round(glb.min_gap_mm, 3), 'glb_bytes': glb.byte_length, 'n_contacts': audit.n_contacts},
    )


def _task_15_additive_tpms_build_plate(ws: Path) -> BenchV4TaskResult:
    from kenforma.additive.build_plate import BuildPlatePart, PrinterBuildVolume, pack_build_plate

    base = _task_15_additive_tpms_and_exports(ws)
    parts = [
        BuildPlatePart('bracket', 50.0 * mm, 40.0 * mm, 25.0 * mm, volume_cm3=18.0, quantity=3),
        BuildPlatePart('clip', 30.0 * mm, 20.0 * mm, 15.0 * mm, volume_cm3=5.0, quantity=4),
    ]
    printer = PrinterBuildVolume(250.0 * mm, 210.0 * mm, 210.0 * mm, process='fdm_pla')
    batch = pack_build_plate(parts, printer)
    ok = base.passed and batch.total_parts_placed == 7 and batch.total_plates == 1 and batch.total_build_time_hr > 0.0
    return BenchV4TaskResult(
        '15_additive_tpms_build_plate', 'Additive/Export', ok,
        'Packed multi-part AM build plate + Gyroid TPMS & STL/3MF/GLB/OBJ exports',
        {**base.outputs, 'plate_parts': batch.total_parts_placed, 'plate_util_pct': round(batch.plate_utilization_pct, 2)},
    )


def _task_16_plm_vault_eco_workflow(ws: Path) -> BenchV4TaskResult:
    from kenforma.plm.eco_workflow import ECOStatus, ECOWorkflowManager
    from kenforma.plm.vault import LifecycleState, LocalRevisionVault

    base = _task_10_plm_eco_and_should_cost()
    vault = LocalRevisionVault(ws / 'vault_v4')
    sample = ws / 'housing_v1.txt'
    sample.write_text('rev A geometry', encoding='utf-8')
    vault.create_or_checkin('HSG-01', sample, user='alice', message='Initial release')
    vault.transition_state('HSG-01', LifecycleState.IN_REVIEW, user='alice')
    vault.transition_state('HSG-01', LifecycleState.RELEASED, user='qa')

    mgr = ECOWorkflowManager(vault)
    mgr.create_eco(
        'ECO-4001', 'Reinforce flange wall', author='alice',
        affected_part_numbers=('HSG-01',), required_roles=('mechanical', 'quality'),
    )
    mgr.submit_eco('ECO-4001')
    mgr.record_signoff('ECO-4001', approver='bob', role='mechanical', approved=True)
    mgr.record_signoff('ECO-4001', approver='carol', role='quality', approved=True)
    eco = mgr.implement_eco('ECO-4001', user='alice')
    ok = (
        base.passed
        and eco.status == ECOStatus.IMPLEMENTED
        and ('HSG-01', 'B') in eco.implemented_revisions
        and vault.verify_integrity().ok
    )
    return BenchV4TaskResult(
        '16_plm_vault_eco_workflow', 'PLM/Vault/ECO', ok,
        'Executed full ECO approval workflow (DRAFT->IMPLEMENTED) bumping vault rev A->B',
        {'eco_status': eco.status.value, 'implemented_revs': [list(r) for r in eco.implemented_revisions]},
    )


def _task_17_hertz_contact() -> BenchV4TaskResult:
    from kenforma.fem.hertz_contact import analyze_cylinder_contact, analyze_sphere_contact

    sph = analyze_sphere_contact(10.0 * mm, 10.0 * mm, load_n=500.0, allowable_contact_mpa=2500.0)
    cyl = analyze_cylinder_contact(15.0 * mm, 25.0 * mm, 20.0 * mm, load_n=2000.0)
    ok = (
        sph.max_contact_pressure_mpa > 0.0
        and sph.safety_factor is not None
        and sph.safety_factor > 0.5
        and cyl.max_contact_pressure_mpa > 0.0
        and cyl.max_subsurface_shear_mpa > 0.0
    )
    return BenchV4TaskResult(
        '17_hertz_contact_mechanics', 'FEM/Contact', ok,
        'Computed Hertzian sphere & cylinder contact pressure and subsurface shear',
        {'sphere_pmax_mpa': round(sph.max_contact_pressure_mpa, 2), 'cyl_pmax_mpa': round(cyl.max_contact_pressure_mpa, 2)},
    )


def _task_18_iso5167_orifice_prv() -> BenchV4TaskResult:
    from kenforma.routing.orifice_valves import analyze_orifice_meter, size_pressure_relief_valve

    orf = analyze_orifice_meter(100.0 * mm, 50.0 * mm, pressure_drop_kpa=25.0, fluid='water_20c')
    prv = size_pressure_relief_valve(set_pressure_kpa=600.0, back_pressure_kpa=100.0, required_flow_lpm=250.0)
    ok = (
        orf.volumetric_flow_lpm > 0.0
        and 0.0 < orf.permanent_pressure_loss_kpa < 25.0
        and len(prv.selected_orifice_letter) == 1
        and prv.actual_capacity_lpm >= 250.0
    )
    return BenchV4TaskResult(
        '18_iso5167_orifice_prv', 'Fluid/Process', ok,
        'Sized ISO 5167 orifice flow meter & API 520/526 relief valve orifice letter',
        {'orifice_lpm': round(orf.volumetric_flow_lpm, 2), 'prv_letter': prv.selected_orifice_letter},
    )


def _task_19_cam_2d_laser_edm() -> BenchV4TaskResult:
    from kenforma.cam.profile_2d_cutting import ProfileCutParams, generate_2d_profile_cut

    square = [(0.0, 0.0), (50.0, 0.0), (50.0, 50.0), (0.0, 50.0)]
    laser = generate_2d_profile_cut(square, ProfileCutParams('laser', 0.2 * mm, 1800.0), cut_side='outside')
    edm = generate_2d_profile_cut(square, ProfileCutParams('wire_edm', 0.3 * mm, 120.0), cut_side='inside')
    ok = (
        laser.kerf_offset_mm > 0.0
        and edm.kerf_offset_mm > 0.0
        and laser.cut_length_mm > edm.cut_length_mm
        and 'G01' in laser.gcode
        and 'G01' in edm.gcode
    )
    return BenchV4TaskResult(
        '19_cam_2d_laser_edm_cutting', 'CAM/2D Cutting', ok,
        'Generated kerf-compensated outside laser and inside wire-EDM G-code profiles',
        {'laser_len_mm': round(laser.cut_length_mm, 3), 'edm_len_mm': round(edm.cut_length_mm, 3)},
    )


def _task_20_asme_shaft_sizing() -> BenchV4TaskResult:
    from kenforma.toolbox.shaft_design import ShaftLoadSpec, size_transmission_shaft

    loads = ShaftLoadSpec(bending_moment_amp_nm=180.0, torque_mean_nm=240.0, kf=1.5, kfs=1.3)
    res = size_transmission_shaft(loads, material='steel_4140', design_safety_factor=2.0, shaft_length=400.0 * mm)
    ok = (
        res.min_diameter_mm > 10.0
        and res.passes_design is True
        and abs(res.fatigue_safety_factor - 2.0) < 0.05
        and res.total_twist_deg is not None
        and res.total_twist_deg > 0.0
    )
    return BenchV4TaskResult(
        '20_asme_shaft_sizing', 'Mechanical Toolbox', ok,
        'Sized ASME B106.1M / DE-Goodman transmission shaft and torsional twist',
        {'min_dia_mm': round(res.min_diameter_mm, 3), 'fatigue_sf': round(res.fatigue_safety_factor, 3)},
    )


def run_autonomous_bench_v4(workspace_dir: str | Path) -> BenchV4SuiteResult:
    """Execute all 20 deterministic closed-loop multi-discipline engineering tasks."""
    from kenforma.mcp import KenformaMCPServer

    ws = Path(workspace_dir)
    ws.mkdir(parents=True, exist_ok=True)
    server = KenformaMCPServer(ws, allow_occ=False)

    tasks = (
        _wrap(_task_01_cad_graph_and_autodraw(server, ws)),
        _wrap(_task_02_sketch3d_piping(server)),
        _wrap(_task_03_motion_kinematics(server)),
        _wrap(_task_04_mold_and_cooling(server)),
        _wrap(_task_05_cam_25d_5axis_lathe(server)),
        _wrap(_task_06_gdt_and_iso286(server)),
        _task_07_mass_beam_thermal_aero(server),
        _wrap(_task_08_fatigue_clt_lame_lefm(server)),
        _task_09_simp_topopt_watertight_am(ws),
        _wrap(_task_10_toolbox_gears_welds_cam(server)),
        _wrap(_task_11_electrical_nailboard()),
        _wrap(_task_12_hydraulics_and_hvac()),
        _task_13_exploded_glb_interference(ws),
        _wrap(_task_14_sheet_metal_and_nesting()),
        _task_15_additive_tpms_build_plate(ws),
        _task_16_plm_vault_eco_workflow(ws),
        _task_17_hertz_contact(),
        _task_18_iso5167_orifice_prv(),
        _task_19_cam_2d_laser_edm(),
        _task_20_asme_shaft_sizing(),
    )
    passed = sum(1 for t in tasks if t.passed)
    total = len(tasks)
    return BenchV4SuiteResult(
        tasks=tasks,
        passed_count=passed,
        total_count=total,
        pass_rate_pct=100.0 * passed / total,
    )
