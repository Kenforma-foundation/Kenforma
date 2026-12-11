"""AI-Native Closed-Loop Autonomous Engineering Benchmark v26 (130 Tasks).

Chains the 125-task ``run_autonomous_bench_v25`` suite with Tasks 126–130
exercising MCP v33 (>= 200-tool milestone), Line 3 deep coupled multiphysics &
Hero Assembly v12 Subsea ROV Thruster specs, Line 4 Performance Suite v7 (all
7 Track C v7 engines), and the AI Automated Engineering Trade-Study Matrix
Runner (``trade_study_runner``) in pure Python with zero OCC, PyQt6, OpenGL,
or LLM imports.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from kenforma.ai.bench_v25 import run_autonomous_bench_v25

__all__ = [
    "BenchV26SuiteResult",
    "BenchV26TaskResult",
    "run_autonomous_bench_v26",
]


@dataclass(frozen=True)
class BenchV26TaskResult:
    """Result of one deterministic autonomous engineering benchmark v26 task."""

    task_id: str
    discipline: str
    passed: bool
    summary: str
    outputs: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "discipline": self.discipline,
            "passed": bool(self.passed),
            "summary": self.summary,
            "outputs": self.outputs,
        }


@dataclass(frozen=True)
class BenchV26SuiteResult:
    """Aggregated 130-task autonomous engineering benchmark v26 scorecard."""

    tasks: tuple[BenchV26TaskResult, ...]
    passed_count: int
    total_count: int
    pass_rate_pct: float

    @property
    def all_passed(self) -> bool:
        return self.passed_count == self.total_count

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed_count": int(self.passed_count),
            "total_count": int(self.total_count),
            "pass_rate_pct": round(float(self.pass_rate_pct), 3),
            "all_passed": bool(self.all_passed),
            "tasks": [t.to_dict() for t in self.tasks],
        }


def _mcp_call(server: Any, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    req = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": tool_name, "arguments": arguments},
    }
    resp = server.handle_request(req)
    assert "error" not in resp, resp
    return json.loads(resp["result"]["content"][0]["text"])


def _task_126_mcp_v33_jsonrpc_200_tool_milestone(server: Any) -> BenchV26TaskResult:
    list_resp = server.handle_request(
        {"jsonrpc": "2.0", "id": 0, "method": "tools/list", "params": {}}
    )
    tool_names = [t["name"] for t in list_resp["result"]["tools"]]
    n_tools = len(tool_names)

    g2 = _mcp_call(server, "kenforma_nurbs_g2_patch_network", {})
    bolt = _mcp_call(server, "kenforma_vdi2230_bolted_joint", {})
    audit = _mcp_call(
        server,
        "kenforma_unit_dimensional_audit",
        {"source": "part.extrude(sk, depth=12.0 * mm)\n"},
    )

    ok = bool(
        n_tools >= 200
        and "kenforma_fourbar_linkage_synth" in tool_names
        and "kenforma_morton_radix_sort" in tool_names
        and g2.get("ok") is True
        and bolt.get("ok") is True
        and audit.get("ok") is True
    )
    return BenchV26TaskResult(
        "126_mcp_v33_jsonrpc_200_tool_milestone",
        "mcp_v33",
        ok,
        f"MCP tools={n_tools} (>=200 milestone), G2+VDI2230+UnitAudit JSON-RPC verified",
        {"n_tools": n_tools, "g2_ok": g2.get("ok"), "bolt_ok": bolt.get("ok")},
    )


def _task_127_coupled_creep_bolted_gear_composite() -> BenchV26TaskResult:
    from kenforma.fem.coupled_bolted_joint_brep import evaluate_vdi2230_bolted_joint
    from kenforma.fem.coupled_composite_shell_brep import evaluate_composite_layup
    from kenforma.fem.coupled_creep_brep import evaluate_larson_miller_creep
    from kenforma.toolbox.coupled_gear_stress_brep import evaluate_agma_gear_stress

    creep = evaluate_larson_miller_creep(
        section_area_mm2=250.0,
        axial_force_n=25000.0,
        temperature_c=600.0,
        design_life_hours=5000.0,
    )
    bolt = evaluate_vdi2230_bolted_joint(
        clamp_thickness_mm=20.0,
        bolt_count=6,
        external_axial_load_n=12000.0,
        external_shear_load_n=3000.0,
    )
    gear = evaluate_agma_gear_stress(
        torque_nm=180.0,
        module_mm=3.0,
        teeth=24,
        face_width_mm=28.0,
        bore_diameter_mm=30.0,
    )
    comp = evaluate_composite_layup(
        ply_angles_deg=[0.0, 45.0, -45.0, 90.0, 90.0, -45.0, 45.0, 0.0],
        nx_n_per_mm=120.0,
        shear_v_n_per_mm=15.0,
        shell_area_mm2=25000.0,
    )

    ok = bool(
        creep.rupture_life_hours > 0.0
        and bolt.bolt_yield_sf > 0.0
        and gear.bending_sf > 0.0
        and gear.pitting_sf > 0.0
        and comp.fpf_reserve_factor > 0.0
        and comp.laminate_mass_kg > 0.0
    )
    return BenchV26TaskResult(
        "127_coupled_creep_bolted_gear_composite",
        "coupled_multiphysics_v5",
        ok,
        f"Creep t_r={creep.rupture_life_hours:.1e} h, Bolt SF={bolt.bolt_yield_sf:.2f}, Gear SF={gear.bending_sf:.2f}, CFRP RF={comp.fpf_reserve_factor:.2f}",
        {
            "creep_life_h": float(creep.rupture_life_hours),
            "bolt_sf": round(float(bolt.bolt_yield_sf), 3),
            "gear_sf": round(float(gear.bending_sf), 3),
            "cfrp_rf": round(float(comp.fpf_reserve_factor), 3),
        },
    )


def _task_128_coupled_cnc_radiation_reliability_hero_v12() -> BenchV26TaskResult:
    from kenforma.cam.coupled_cnc_cycle_brep import estimate_cnc_cycle_cost
    from kenforma.features.occ_hero_rov_thruster import (
        ROVThrusterSpec,
        compute_rov_thruster_performance,
    )
    from kenforma.physics.coupled_radiation_brep import solve_spacecraft_radiation_balance
    from kenforma.plm.coupled_reliability_brep import (
        SubsystemReliabilityInput,
        evaluate_rbd_and_fmea,
    )

    cnc = estimate_cnc_cycle_cost(
        part_volume_mm3=65000.0,
        billet_volume_mm3=180000.0,
        surface_area_mm2=24000.0,
        hole_count=8,
        batch_size=25,
    )
    rad = solve_spacecraft_radiation_balance(
        radiator_area_m2=0.65,
        mli_area_m2=1.2,
        internal_dissipation_w=140.0,
    )
    rel = evaluate_rbd_and_fmea(
        [
            SubsystemReliabilityInput("Housing", "Fatigue", 80000.0, 1.5, 45.0, 25.0, 0.7, 2.2, 7, 3),
            SubsystemReliabilityInput("Seal", "Wear", 60000.0, 1.3, 45.0, 25.0, 0.7, 1.9, 6, 4),
        ],
        mission_hours=5000.0,
        assembly_solid_count=7,
    )
    rov = compute_rov_thruster_performance(ROVThrusterSpec())

    ok = bool(
        cnc.total_unit_cost_usd > 0.0
        and rad.equilibrium_temp_k > 100.0
        and 0.0 < rel.system_reliability <= 1.0
        and rov.bollard_thrust_n > 0.0
        and rov.implosion_yield_sf > 1.0
    )
    return BenchV26TaskResult(
        "128_coupled_cnc_radiation_reliability_hero_v12",
        "mfg_space_plm_hero_v12",
        ok,
        f"CNC=${cnc.total_unit_cost_usd:.2f}, Rad T={rad.equilibrium_temp_c:.1f} C, R_sys={rel.system_reliability:.3f}, ROV T={rov.bollard_thrust_n:.0f} N",
        {
            "cnc_unit_cost_usd": round(float(cnc.total_unit_cost_usd), 2),
            "rad_temp_c": round(float(rad.equilibrium_temp_c), 2),
            "sys_reliability": round(float(rel.system_reliability), 4),
            "rov_thrust_n": round(float(rov.bollard_thrust_n), 1),
        },
    )


def _task_129_perf_suite_v7_all_seven_pillars() -> BenchV26TaskResult:
    from kenforma.analysis.perf_suite_v7 import run_perf_suite_v7

    report = run_perf_suite_v7(profile="ci_fast")
    n_entries = len(report.entries)
    ok = bool(n_entries == 7 and report.all_passed is True)
    return BenchV26TaskResult(
        "129_perf_suite_v7_all_seven_pillars",
        "perf_v7",
        ok,
        f"PerfSuite v7 entries={n_entries}/7 all_passed={report.all_passed}",
        {"n_entries": n_entries, "all_passed": bool(report.all_passed)},
    )


def _task_130_ai_trade_study_matrix_runner() -> BenchV26TaskResult:
    from kenforma.ai.trade_study_runner import TradeStudyRequirements, run_trade_study

    report = run_trade_study(
        TradeStudyRequirements(
            study_name="BenchV26-Bracket",
            applied_load_n=2500.0,
            span_mm=140.0,
            width_mm=45.0,
            thickness_mm=12.0,
        )
    )
    ok = bool(
        len(report.options) == 16
        and len(report.pareto_front) >= 1
        and report.recommended is not None
    )
    rec_name = (
        f"{report.recommended.material}/{report.recommended.topology}"
        if report.recommended is not None
        else "none"
    )
    return BenchV26TaskResult(
        "130_ai_trade_study_matrix_runner",
        "ai_trade_study",
        ok,
        f"Trade study options={len(report.options)}, Pareto={len(report.pareto_front)}, recommended={rec_name}",
        {
            "n_options": len(report.options),
            "n_pareto": len(report.pareto_front),
            "recommended": rec_name,
        },
    )


def run_autonomous_bench_v26(workspace_dir: str | Path) -> BenchV26SuiteResult:
    """Run all 130 deterministic autonomous engineering benchmark v26 tasks."""
    from kenforma.mcp.server import KenformaMCPServer

    ws = Path(workspace_dir)
    ws.mkdir(parents=True, exist_ok=True)
    v25 = run_autonomous_bench_v25(ws)
    carried = [
        BenchV26TaskResult(
            task_id=t.task_id,
            discipline=t.discipline,
            passed=t.passed,
            summary=t.summary,
            outputs=t.outputs,
        )
        for t in v25.tasks
    ]

    server = KenformaMCPServer(workspace=ws, allow_occ=False)
    new_tasks = [
        _task_126_mcp_v33_jsonrpc_200_tool_milestone(server),
        _task_127_coupled_creep_bolted_gear_composite(),
        _task_128_coupled_cnc_radiation_reliability_hero_v12(),
        _task_129_perf_suite_v7_all_seven_pillars(),
        _task_130_ai_trade_study_matrix_runner(),
    ]

    all_tasks = tuple(carried + new_tasks)
    passed_count = sum(1 for t in all_tasks if t.passed)
    total_count = len(all_tasks)
    pass_rate = 100.0 * passed_count / max(total_count, 1)
    return BenchV26SuiteResult(
        tasks=all_tasks,
        passed_count=passed_count,
        total_count=total_count,
        pass_rate_pct=pass_rate,
    )
