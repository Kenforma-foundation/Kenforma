"""AI-Native Closed-Loop Autonomous Engineering Benchmark v14 (70 Multi-Discipline Tasks).

Executes 70 deterministic pure-Python closed-loop tasks over ``KenformaMCPServer``
stdio JSON-RPC 2.0 and all shipped Kenforma CAD/CAE/CAM/Routing/AM/Drawing/PLM/Export
engines (Sprints 1–89) with zero OCC, PyQt6, OpenGL, or LLM imports and zero
wall-clock timing checks.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from kenforma.ai.bench_v13 import run_autonomous_bench_v13
from kenforma.units import meter, mm

__all__ = [
    'BenchV14SuiteResult',
    'BenchV14TaskResult',
    'run_autonomous_bench_v14',
]


@dataclass(frozen=True)
class BenchV14TaskResult:
    """Result of one deterministic autonomous engineering benchmark v14 task."""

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
class BenchV14SuiteResult:
    """Aggregated 70-task autonomous engineering benchmark v14 scorecard."""

    tasks: tuple[BenchV14TaskResult, ...]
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


def _task_66_mcp_v21_jsonrpc_suite(server: Any) -> BenchV14TaskResult:
    list_resp = server.handle_request({'jsonrpc': '2.0', 'id': 0, 'method': 'tools/list', 'params': {}})
    n_tools = len(list_resp['result']['tools'])
    flange = _mcp_call(server, 'kenforma_bolted_flange_pcc1', {'design_pressure_mpa': 4.0})
    rotor = _mcp_call(server, 'kenforma_rotor_campbell_iso1940', {'operating_rpm': 12000.0})
    busbar = _mcp_call(
        server,
        'kenforma_hv_busbar_ampacity',
        {'bar_width_mm': 40.0, 'bar_thickness_mm': 5.0, 'rms_current_a': 400.0},
    )
    ok = bool(
        n_tools >= 128
        and float(flange.get('tightening_torque_nm', 0.0)) > 50.0
        and float(rotor.get('jeffcott_critical_rpm', 0.0)) > 1000.0
        and float(busbar.get('steady_temp_c', 0.0)) > 40.0
    )
    return BenchV14TaskResult(
        '66_mcp_v21_jsonrpc_suite',
        'MCP v21',
        ok,
        'Verified >=128 MCP tools and closed-loop ASME PCC-1 flange, Campbell rotor & HV busbar RPCs',
        {
            'n_tools': int(n_tools),
            'flange_nm': round(float(flange.get('tightening_torque_nm', 0.0)), 1),
            'rotor_crit_rpm': round(float(rotor.get('jeffcott_critical_rpm', 0.0)), 1),
            'busbar_temp_c': round(float(busbar.get('steady_temp_c', 0.0)), 1),
        },
    )


def _task_67_propulsion_ebm_edm_gdt_hero_v7() -> BenchV14TaskResult:
    from kenforma.additive.ebm_thermal import EbmProcessSpec, analyze_ebm_thermal
    from kenforma.cam.wire_edm_process import WireEdmSpec, plan_wire_edm_process
    from kenforma.drawing.gdt_frame_svg import FeatureControlFrame, render_fcf_svg
    from kenforma.features.occ_hero_rocket_engine import (
        RocketEngineSpec,
        analyze_hero_rocket_engine,
    )
    from kenforma.physics.rocket_nozzle_cooling import (
        RocketNozzleCoolingSpec,
        analyze_rocket_nozzle_cooling,
    )

    nozzle = analyze_rocket_nozzle_cooling(RocketNozzleCoolingSpec())
    hero = analyze_hero_rocket_engine(RocketEngineSpec())
    ebm = analyze_ebm_thermal(EbmProcessSpec())
    edm = plan_wire_edm_process(WireEdmSpec())
    fcf = render_fcf_svg(
        FeatureControlFrame(
            characteristic='cylindricity',
            tolerance=0.025 * mm,
            datums=(),
            upper_text='THROAT BORE',
        )
    )
    ok = bool(
        nozzle.isp_vac_s > 200.0
        and hero.thrust_vac_kn > 20.0
        and hero.chamber_wall_sf > 2.0
        and ebm.process_window_ok
        and edm.wire_break_safe
        and '<svg' in fcf.svg
    )
    return BenchV14TaskResult(
        '67_propulsion_ebm_edm_gdt_hero_v7',
        'Propulsion / AM / CAM / GD&T',
        ok,
        'Chained Bartz rocket nozzle cooling, Hero Rocket v7 sizing, EBM thermal, Wire-EDM & ASME Y14.5 FCF SVG',
        {
            'nozzle_isp_s': round(float(nozzle.isp_vac_s), 1),
            'hero_thrust_kn': round(float(hero.thrust_vac_kn), 2),
            'ebm_depth_um': round(float(ebm.melt_pool_depth_um), 1),
            'edm_ra_um': round(float(edm.final_ra_um), 3),
        },
    )


def _task_68_composite_flutter_smc_hexapod_cam() -> BenchV14TaskResult:
    from kenforma.assembly.hexapod_kinematics import (
        HexapodPose,
        HexapodSpec,
        evaluate_hexapod_workspace,
        solve_hexapod_ik,
    )
    from kenforma.fem.composite_delamination import (
        CompositeDelamSpec,
        analyze_composite_delamination,
    )
    from kenforma.mold.compression_molding import (
        CompressionMoldingSpec,
        analyze_compression_molding,
    )
    from kenforma.physics.aeroelastic_flutter import (
        AeroelasticWingSpec,
        analyze_aeroelastic_flutter,
    )
    from kenforma.toolbox.cam_follower import CamFollowerSpec, analyze_cam_follower

    delam = analyze_composite_delamination(
        CompositeDelamSpec(
            material='im7_8552_epoxy',
            laminate_thickness_mm=4.0,
            applied_g_i_j_m2=60.0,
            applied_g_ii_j_m2=120.0,
        )
    )
    flutter = analyze_aeroelastic_flutter(
        AeroelasticWingSpec(
            semi_span_m=4.5,
            mean_chord_m=1.2,
            torsional_stiffness_gj_nm2=1.8e5,
            bending_freq_hz=4.5,
            torsion_freq_hz=14.0,
        )
    )
    smc = analyze_compression_molding(CompressionMoldingSpec())
    hex_spec = HexapodSpec()
    ik = solve_hexapod_ik(hex_spec, HexapodPose(tx_mm=5.0, ty_mm=-3.0, tz_mm=10.0, rx_deg=1.5))
    ws = evaluate_hexapod_workspace(hex_spec)
    cam = analyze_cam_follower(CamFollowerSpec())

    ok = bool(
        delam.delam_growth_sf > 1.0
        and flutter.flutter_speed_m_s > 0.0
        and smc.process_acceptable
        and ik.is_feasible
        and ws.nominal_condition_number > 0.0
        and cam.hertz_contact_stress_mpa > 0.0
    )
    return BenchV14TaskResult(
        '68_composite_flutter_smc_hexapod_cam',
        'FEM / Aero / Mold / Kinematics / Toolbox',
        ok,
        'Chained B-K composite delamination, aeroelastic flutter, SMC compression cure, 6-DOF hexapod IK & cam-follower',
        {
            'delam_sf': round(float(delam.delam_growth_sf), 2),
            'flutter_m_s': round(float(flutter.flutter_speed_m_s), 1),
            'smc_cure': round(float(smc.demold_cure_degree), 3),
            'hex_cond': round(float(ws.nominal_condition_number), 2),
            'cam_hertz_mpa': round(float(cam.hertz_contact_stress_mpa), 1),
        },
    )


def _task_69_cleanroom_erp_bom_lca_fair(work_dir: Path) -> BenchV14TaskResult:
    from kenforma.export.as9102_fair_export import (
        As9102FairPackage,
        As9102Form1,
        As9102Form3Char,
        evaluate_fair_package,
        export_fair_json,
        verify_fair_seal,
    )
    from kenforma.export.erp_bom_exporter import BOMNode, export_erp_bom_package, rollup_erp_bom
    from kenforma.plm.lifecycle_lca import BomLcaItem, evaluate_lifecycle_lca
    from kenforma.routing.cleanroom_hvac import (
        CleanroomSpec,
        DuctSegment,
        HepaFilterBank,
        PressureDoor,
        evaluate_cleanroom_hvac,
    )

    hvac = evaluate_cleanroom_hvac(
        rooms=[CleanroomSpec('Bay1', iso_class=6, length=8.0 * meter, width=6.0 * meter, height=3.0 * meter)],
        ducts=[DuctSegment('Supply', length=18.0 * meter, diameter=650.0 * mm, flow_m3_s=4.4, k_fittings=1.5)],
        doors=[PressureDoor('Bay1', 'Airlock', door_width=1.0 * meter, undercut_height=8.0 * mm, delta_p_pa=15.0)],
        hepa_bank=HepaFilterBank(grade='HEPA H14', loading_fraction=0.4),
    )
    root = BOMNode(
        'ASM-8500',
        'Gimbal Stage',
        make_or_buy='MAKE',
        unit_cost_usd=200.0,
        lead_time_days=4.0,
        children=(
            BOMNode('P-8501', 'Chamber', make_or_buy='MAKE', unit_cost_usd=900.0, lead_time_days=10.0, unit_mass_kg=6.0, material='stainless_304'),
            BOMNode('P-8502', 'Yoke', make_or_buy='MAKE', unit_cost_usd=350.0, lead_time_days=6.0, unit_mass_kg=4.0, material='aluminum_6061'),
        ),
    )
    bom = rollup_erp_bom(root)
    erp_dir = work_dir / 'erp_v14'
    erp_pkg = export_erp_bom_package(root, erp_dir)
    lca = evaluate_lifecycle_lca(
        'Gimbal Stage',
        [
            BomLcaItem('P-8501', 'Chamber', 'stainless_304', mass_kg=6.0, recycled_content_frac=0.5),
            BomLcaItem('P-8502', 'Yoke', 'aluminum_6061', mass_kg=4.0, recycled_content_frac=0.6),
        ],
    )
    fair_pkg = As9102FairPackage(
        form1=As9102Form1('ASM-8500', 'Gimbal Stage', 'A', 'SN-01', 'FAIR-14', 'Kenforma'),
        form3=(As9102Form3Char(1, 'A1', 'Bore 20.0 +/-0.05', 'CRITICAL', 20.0, -0.05, 0.05, 'mm', 20.01),),
    )
    fair_ev = evaluate_fair_package(fair_pkg)
    seal_ok = verify_fair_seal(export_fair_json(fair_pkg))

    ok = bool(
        hvac.all_cascades_compliant
        and Path(erp_pkg.csv_path).exists()
        and lca.cradle_to_gate_kgco2e > 0.0
        and fair_ev.overall_status == 'PASS'
        and seal_ok
    )
    return BenchV14TaskResult(
        '69_cleanroom_erp_bom_lca_fair',
        'Routing / Export v11-v12 / PLM',
        ok,
        'Chained ISO 14644 cleanroom HVAC, ERP BOM rollup, ISO 14040 LCA & SHA-256 sealed AS9102 FAIR',
        {
            'hvac_sfp': round(float(hvac.fan.sfp_w_per_m3_s), 1),
            'bom_usd': round(float(bom.total_bom_cost_usd), 2),
            'lca_kgco2e': round(float(lca.cradle_to_gate_kgco2e), 2),
            'fair_status': fair_ev.overall_status,
        },
    )


def _task_70_export_v13_design_review_signoff_pack(work_dir: Path) -> BenchV14TaskResult:
    from kenforma.export.as9102_fair_export import (
        As9102FairPackage,
        As9102Form1,
        As9102Form3Char,
        evaluate_fair_package,
    )
    from kenforma.export.design_review_pack import (
        DesignReviewMetadata,
        DesignReviewThresholds,
        build_design_review_pack,
        export_design_review_json,
        verify_design_review_seal,
        write_design_review_dossier,
    )
    from kenforma.export.erp_bom_exporter import BOMNode, rollup_erp_bom
    from kenforma.plm.fmea_fta import FMEARowInput, analyze_design_fmea
    from kenforma.plm.lifecycle_lca import BomLcaItem, evaluate_lifecycle_lca

    bom = rollup_erp_bom(
        BOMNode(
            'ASM-900',
            'Orion Actuator',
            make_or_buy='MAKE',
            unit_cost_usd=100.0,
            lead_time_days=4.0,
            children=(
                BOMNode('P-1', 'Housing', make_or_buy='MAKE', unit_cost_usd=420.0, lead_time_days=8.0, unit_mass_kg=4.5, material='aluminum_6061'),
                BOMNode('P-2', 'Shaft', make_or_buy='BUY', unit_cost_usd=110.0, lead_time_days=5.0, unit_mass_kg=2.0, material='steel_carbon'),
            ),
        )
    )
    fair = evaluate_fair_package(
        As9102FairPackage(
            form1=As9102Form1('ASM-900', 'Orion Actuator', 'B', 'SN-1', 'FAIR-900', 'Kenforma'),
            form3=(As9102Form3Char(1, 'B2', 'Bore 20.0 +/-0.05', 'CRITICAL', 20.0, -0.05, 0.05, 'mm', 20.01),),
        )
    )
    fmea = analyze_design_fmea(
        [FMEARowInput('FM-1', 'Housing', 'Seal wear', 'Minor seep', 'Abrasion', 5, 2, 3)],
        title='Orion DFMEA',
    )
    lca = evaluate_lifecycle_lca(
        'Orion Actuator',
        [
            BomLcaItem('P-1', 'Housing', 'aluminum_6061', mass_kg=4.5, recycled_content_frac=0.6),
            BomLcaItem('P-2', 'Shaft', 'steel_carbon', mass_kg=2.0, recycled_content_frac=0.4),
        ],
    )
    meta = DesignReviewMetadata('CDR-2026-90', 'Orion Actuator', 'CDR', 'ASM-900', 'B', 'A. Eng', 'Q. Lead', '2026-12-07')
    th = DesignReviewThresholds(
        max_bom_cost_usd=1000.0,
        max_critical_path_days=20.0,
        max_fmea_high_ap=0,
        max_fmea_rpn=100,
        require_fair_pass=True,
        max_cradle_to_gate_kgco2e=100.0,
        min_recyclability_rate=0.70,
    )
    pack = build_design_review_pack(meta, bom=bom, fair=fair, fmea=fmea, lca=lca, thresholds=th)
    seal_ok = verify_design_review_seal(export_design_review_json(pack))
    paths = write_design_review_dossier(pack, work_dir / 'cdr_v14', stem='cdr_90')
    ok = bool(
        pack.signoff_status == 'APPROVED'
        and pack.blocking_count == 0
        and seal_ok
        and Path(paths['json']).exists()
        and Path(paths['markdown']).exists()
        and Path(paths['html']).exists()
    )
    return BenchV14TaskResult(
        '70_export_v13_design_review_signoff_pack',
        'Export v13 Design Review',
        ok,
        'Built APPROVED CDR sign-off dossier aggregating ERP BOM, AS9102 FAIR, FMEA & LCA with SHA-256 seal',
        {
            'signoff_status': pack.signoff_status,
            'blocking_count': int(pack.blocking_count),
            'sha256_prefix': pack.canonical_sha256[:12],
        },
    )


def run_autonomous_bench_v14(workspace_dir: str | Path) -> BenchV14SuiteResult:
    """Execute all 70 deterministic closed-loop multi-discipline engineering tasks."""
    from kenforma.mcp import KenformaMCPServer

    ws = Path(workspace_dir)
    ws.mkdir(parents=True, exist_ok=True)
    server = KenformaMCPServer(ws, allow_occ=False)

    v13 = run_autonomous_bench_v13(ws / 'v13_core')
    prior = tuple(
        BenchV14TaskResult(t.task_id, t.discipline, t.passed, t.summary, t.outputs) for t in v13.tasks
    )
    added = (
        _task_66_mcp_v21_jsonrpc_suite(server),
        _task_67_propulsion_ebm_edm_gdt_hero_v7(),
        _task_68_composite_flutter_smc_hexapod_cam(),
        _task_69_cleanroom_erp_bom_lca_fair(ws),
        _task_70_export_v13_design_review_signoff_pack(ws),
    )
    all_tasks = prior + added
    passed = sum(1 for t in all_tasks if t.passed)
    total = len(all_tasks)
    return BenchV14SuiteResult(
        tasks=all_tasks,
        passed_count=passed,
        total_count=total,
        pass_rate_pct=100.0 * passed / total,
    )
