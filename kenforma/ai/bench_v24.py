"""AI-Native Closed-Loop Autonomous Engineering Benchmark v24 (120 Tasks).

Chains the 115-task ``run_autonomous_bench_v23`` suite with Tasks 116–120
exercising MCP v31 (>= 188 tools), Line 3 deep coupled multiphysics & Hero
Assembly v11 Cryogenic Rocket Turbopump specs, Line 4 Performance Suite v6
(all 7 Track C v6 engines), and the AI Requirement-to-CAD Synthesizer
(``req_to_cad_synthesizer``) in pure Python with zero OCC, PyQt6, OpenGL,
or LLM imports.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from kenforma.ai.bench_v23 import run_autonomous_bench_v23

__all__ = [
    "BenchV24SuiteResult",
    "BenchV24TaskResult",
    "run_autonomous_bench_v24",
]


@dataclass(frozen=True)
class BenchV24TaskResult:
    """Result of one deterministic autonomous engineering benchmark v24 task."""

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
class BenchV24SuiteResult:
    """Aggregated 120-task autonomous engineering benchmark v24 scorecard."""

    tasks: tuple[BenchV24TaskResult, ...]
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


def _task_116_mcp_v31_jsonrpc_suite(server: Any) -> BenchV24TaskResult:
    list_resp = server.handle_request(
        {"jsonrpc": "2.0", "id": 0, "method": "tools/list", "params": {}}
    )
    tool_names = [t["name"] for t in list_resp["result"]["tools"]]
    n_tools = len(tool_names)

    blend = _mcp_call(server, "kenforma_nurbs_blend_fillet", {})
    octree = _mcp_call(server, "kenforma_sparse_octree_sdf", {})
    rfq = _mcp_call(
        server,
        "kenforma_supplier_rfq_package",
        {
            "part_number": "KF-V24-100",
            "volume_mm3": 45000.0,
            "surface_area_mm2": 18000.0,
            "bbox_dims_mm": [80.0, 60.0, 20.0],
        },
    )

    ok = bool(
        n_tools >= 188
        and "kenforma_exploded_step_plan" in tool_names
        and "kenforma_usd_scene_export" in tool_names
        and blend.get("ok") is True
        and octree.get("ok") is True
        and rfq.get("ok") is True
    )
    return BenchV24TaskResult(
        "116_mcp_v31_jsonrpc_suite",
        "mcp_v31",
        ok,
        f"MCP tools={n_tools}, NURBS blend + octree SDF + Supplier RFQ JSON-RPC verified",
        {"n_tools": n_tools, "blend_ok": blend.get("ok"), "rfq_ok": rfq.get("ok")},
    )


def _task_117_coupled_contact_fracture_conjugate_ht() -> BenchV24TaskResult:
    from kenforma.fem.coupled_contact_brep import solve_hertz_line_contact
    from kenforma.fem.coupled_fracture_brep import evaluate_paris_crack_growth
    from kenforma.physics.coupled_conjugate_ht_brep import compute_conjugate_coldplate_ht

    contact = solve_hertz_line_contact(
        normal_force_n=2500.0,
        contact_length_mm=20.0,
        radius_a_mm=15.0,
        radius_b_mm=None,
    )
    frac = evaluate_paris_crack_growth(
        section_thickness_mm=10.0,
        sigma_max_mpa=140.0,
        sigma_min_mpa=10.0,
        initial_crack_mm=0.5,
    )
    cht = compute_conjugate_coldplate_ht(
        heat_load_w=250.0,
        total_flow_lpm=4.0,
        channel_count=6,
        channel_diameter_mm=6.0,
        channel_length_mm=180.0,
        conduction_thickness_mm=5.0,
        footprint_area_mm2=12000.0,
    )

    ok = bool(
        contact.max_pressure_mpa > 0.0
        and contact.contact_safety_factor > 0.0
        and frac.critical_crack_mm > frac.initial_crack_mm
        and frac.cycles_to_failure > 0.0
        and cht.reynolds_number > 0.0
        and cht.max_surface_temp_c > 25.0
    )
    return BenchV24TaskResult(
        "117_coupled_contact_fracture_conjugate_ht",
        "coupled_multiphysics_v4",
        ok,
        f"Hertz p_max={contact.max_pressure_mpa:.0f} MPa, Paris N={frac.cycles_to_failure:.2e}, CHT T_max={cht.max_surface_temp_c:.1f} C",
        {
            "hertz_p_max_mpa": round(float(contact.max_pressure_mpa), 1),
            "paris_cycles": float(frac.cycles_to_failure),
            "cht_t_max_c": round(float(cht.max_surface_temp_c), 2),
        },
    )


def _task_118_coupled_5axis_weld_emc_rfq_hero_v11() -> BenchV24TaskResult:
    from kenforma.cam.coupled_five_axis_collision import (
        FiveAxisToolSpec,
        ToolPosePoint,
        check_analytic_holder_clearance,
        tilt_tool_axis,
    )
    from kenforma.features.occ_hero_cryo_turbopump import (
        CryoTurbopumpSpec,
        compute_turbopump_hydraulics,
    )
    from kenforma.fem.coupled_weld_distortion_brep import predict_weld_distortion
    from kenforma.plm.coupled_rfq_package_brep import build_rfq_package_from_metrics
    from kenforma.routing.coupled_enclosure_emc_brep import evaluate_enclosure_emc

    tilted = tilt_tool_axis((0.0, 0.0, 1.0), lead_deg=15.0, tilt_deg=0.0)
    clr = check_analytic_holder_clearance(
        ToolPosePoint("P0", (0.0, 0.0, 0.0), tilted),
        ((-50.0, -50.0, -20.0), (50.0, 50.0, -5.0)),
        FiveAxisToolSpec(),
    )
    weld = predict_weld_distortion(
        plate_thickness_mm=8.0,
        weld_length_mm=200.0,
        cross_section_area_mm2=640.0,
    )
    emc = evaluate_enclosure_emc(
        wall_thickness_mm=2.0,
        aperture_lengths_mm=[15.0, 10.0],
        frequency_mhz=1000.0,
        target_se_db=20.0,
    )
    rfq = build_rfq_package_from_metrics(
        "KF-PUMP-138",
        volume_mm3=120000.0,
        surface_area_mm2=32000.0,
        bbox_dims_mm=(120.0, 100.0, 45.0),
    )
    pump = compute_turbopump_hydraulics(CryoTurbopumpSpec())

    ok = bool(
        clr >= 0.0
        and weld.angular_distortion_deg >= 0.0
        and emc.effective_se_db > 0.0
        and rfq.buy_to_fly_ratio >= 1.0
        and len(rfq.package_sha256) == 64
        and pump.head_rise_m > 0.0
        and pump.shaft_power_kw > 0.0
    )
    return BenchV24TaskResult(
        "118_coupled_5axis_weld_emc_rfq_hero_v11",
        "mfg_emc_rfq_hero_v11",
        ok,
        f"5-axis clr={clr:.1f} mm, EMC SE={emc.effective_se_db:.1f} dB, RFQ BTF={rfq.buy_to_fly_ratio:.2f}, Pump P={pump.shaft_power_kw:.1f} kW",
        {
            "holder_clr_mm": round(float(clr), 2),
            "emc_se_db": round(float(emc.effective_se_db), 2),
            "rfq_btf": round(float(rfq.buy_to_fly_ratio), 2),
            "pump_power_kw": round(float(pump.shaft_power_kw), 2),
        },
    )


def _task_119_perf_suite_v6_all_seven_pillars() -> BenchV24TaskResult:
    from kenforma.analysis.perf_suite_v6 import (
        format_perf_suite_v6_json,
        run_perf_suite_v6,
    )

    report = run_perf_suite_v6(profile="ci_fast")
    payload = json.loads(format_perf_suite_v6_json(report))
    n_entries = len(report.entries)
    ok = bool(
        n_entries == 7
        and report.all_passed is True
        and len(payload.get("entries", [])) == 7
    )
    return BenchV24TaskResult(
        "119_perf_suite_v6_all_seven_pillars",
        "perf_v6",
        ok,
        f"PerfSuite v6 entries={n_entries}/7 all_passed={report.all_passed}",
        {"n_entries": n_entries, "all_passed": bool(report.all_passed)},
    )


def _task_120_ai_req_to_cad_synthesizer_closed_loop(ws: Path) -> BenchV24TaskResult:
    from kenforma.ai.req_to_cad_synthesizer import synthesize_requirement_to_cad

    res = synthesize_requirement_to_cad(
        {
            "part_name": "synth_bracket_v24",
            "load_n": 1800.0,
            "span_mm": 120.0,
            "max_width_mm": 80.0,
            "max_height_mm": 50.0,
            "material": "aluminum_6061",
            "min_safety_factor": 2.0,
            "process": "cnc_3axis",
        },
        output_dir=ws / "synth_out",
    )
    ok = bool(
        res.runner_success is True
        and res.feature_count >= 2
        and res.runner_errors == ()
        and len(res.source_sha256) == 64
        and res.rfq_package is not None
        and res.all_gates_passed is True
    )
    return BenchV24TaskResult(
        "120_ai_req_to_cad_synthesizer_closed_loop",
        "ai_req_to_cad",
        ok,
        f"Synthesized {res.feature_count} features, runner_success={res.runner_success}, all_gates={res.all_gates_passed}",
        {
            "feature_count": int(res.feature_count),
            "runner_success": bool(res.runner_success),
            "all_gates_passed": bool(res.all_gates_passed),
            "source_sha256": res.source_sha256[:16],
        },
    )


def run_autonomous_bench_v24(workspace_dir: str | Path) -> BenchV24SuiteResult:
    """Run all 120 deterministic autonomous engineering benchmark v24 tasks."""
    from kenforma.mcp.server import KenformaMCPServer

    ws = Path(workspace_dir)
    ws.mkdir(parents=True, exist_ok=True)
    v23 = run_autonomous_bench_v23(ws)
    carried = [
        BenchV24TaskResult(
            task_id=t.task_id,
            discipline=t.discipline,
            passed=t.passed,
            summary=t.summary,
            outputs=t.outputs,
        )
        for t in v23.tasks
    ]

    server = KenformaMCPServer(workspace=ws, allow_occ=False)
    new_tasks = [
        _task_116_mcp_v31_jsonrpc_suite(server),
        _task_117_coupled_contact_fracture_conjugate_ht(),
        _task_118_coupled_5axis_weld_emc_rfq_hero_v11(),
        _task_119_perf_suite_v6_all_seven_pillars(),
        _task_120_ai_req_to_cad_synthesizer_closed_loop(ws),
    ]

    all_tasks = tuple(carried + new_tasks)
    passed_count = sum(1 for t in all_tasks if t.passed)
    total_count = len(all_tasks)
    pass_rate = 100.0 * passed_count / max(total_count, 1)
    return BenchV24SuiteResult(
        tasks=all_tasks,
        passed_count=passed_count,
        total_count=total_count,
        pass_rate_pct=pass_rate,
    )
