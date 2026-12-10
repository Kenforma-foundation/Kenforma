"""AI-Native Closed-Loop Autonomous Engineering Benchmark v22 (110 Tasks).

Chains the 105-task ``run_autonomous_bench_v21`` suite with Tasks 106–110
exercising MCP v29 (>= 176 tools), Line 3 deep coupled multiphysics &
Hero Assembly v10 eVTOL Rotor Hub specs, Line 4 Performance Suite v5
(all 7 Track C v5 pillars), and the closed-loop AI Design Optimizer Agent
with zero OCC, PyQt6, OpenGL, or LLM imports.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from kenforma.ai.bench_v21 import run_autonomous_bench_v21

__all__ = [
    "BenchV22SuiteResult",
    "BenchV22TaskResult",
    "run_autonomous_bench_v22",
]


@dataclass(frozen=True)
class BenchV22TaskResult:
    """Result of one deterministic autonomous engineering benchmark v22 task."""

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
class BenchV22SuiteResult:
    """Aggregated 110-task autonomous engineering benchmark v22 scorecard."""

    tasks: tuple[BenchV22TaskResult, ...]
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


def _task_106_mcp_v29_jsonrpc_suite(server: Any) -> BenchV22TaskResult:
    list_resp = server.handle_request(
        {"jsonrpc": "2.0", "id": 0, "method": "tools/list", "params": {}}
    )
    tool_names = [t["name"] for t in list_resp["result"]["tools"]]
    n_tools = len(tool_names)

    subd = _mcp_call(server, "kenforma_subd_to_nurbs", {"levels": 2})
    gear = _mcp_call(
        server,
        "kenforma_gear_train_synthesize",
        {"target_ratio": 10.0, "input_torque_nm": 30.0},
    )
    drf = _mcp_call(
        server,
        "kenforma_datum_scheme_validate",
        {
            "primary": {"label": "A", "kind": "plane", "normal_or_axis": [0, 0, 1]},
            "secondary": {"label": "B", "kind": "plane", "normal_or_axis": [0, 1, 0]},
            "tertiary": {"label": "C", "kind": "plane", "normal_or_axis": [1, 0, 0]},
        },
    )
    mate = _mcp_call(
        server,
        "kenforma_mate_graph_analyze",
        {
            "bodies": [
                {"body_id": "Base", "grounded": True},
                {"body_id": "Arm", "grounded": False},
            ],
            "mates": [
                {"mate_id": "M1", "body_a": "Base", "body_b": "Arm", "mate_type": "revolute"}
            ],
        },
    )

    ok = bool(
        n_tools >= 176
        and "kenforma_digital_thread_ledger" in tool_names
        and "kenforma_pipeline_profile" in tool_names
        and subd.get("ok") is True
        and gear.get("ok") is True
        and drf.get("ok") is True
        and mate.get("ok") is True
    )
    return BenchV22TaskResult(
        "106_mcp_v29_jsonrpc_suite",
        "mcp_v29",
        ok,
        f"MCP tools={n_tools}, SubD+Gear+DRF+MateGraph JSON-RPC verified",
        {"n_tools": n_tools, "subd_ok": subd.get("ok"), "mate_ok": mate.get("ok")},
    )


def _task_107_coupled_fatigue_buckling_thermoelastic() -> BenchV22TaskResult:
    from kenforma.fem.coupled_buckling_brep import (
        ExtractedBucklingGeometry,
        solve_coupled_buckling,
    )
    from kenforma.fem.coupled_fatigue_brep import (
        StressSpectrumBlock,
        solve_coupled_fatigue,
    )
    from kenforma.fem.coupled_thermoelastic_brep import (
        ExtractedThermoelasticSpan,
        solve_coupled_thermoelastic,
    )

    fat = solve_coupled_fatigue(
        [
            StressSpectrumBlock("cruise", nominal_alt_mpa=45.0, nominal_mean_mpa=30.0, applied_cycles=5e5),
            StressSpectrumBlock("gust", nominal_alt_mpa=85.0, nominal_mean_mpa=40.0, applied_cycles=2e4),
        ],
        fillet_radius_mm=3.0,
        section_height_mm=24.0,
    )
    buck_geom = ExtractedBucklingGeometry(
        geometry_kind="cylindrical_shell",
        length_mm=300.0,
        outer_radius_mm=60.0,
        wall_thickness_mm=3.0,
        section_area_mm2=1102.7,
        i_min_mm4=1.89e6,
        radius_of_gyration_mm=41.4,
    )
    buck = solve_coupled_buckling(buck_geom)
    span = ExtractedThermoelasticSpan(
        length_mm=180.0,
        outer_dia_mm=120.0,
        thickness_mm=10.0,
        volume_mm3=420000.0,
    )
    thermo = solve_coupled_thermoelastic(span)

    ok = bool(
        fat.goodman_sf > 0.0
        and fat.miner_damage_sum >= 0.0
        and buck.governing_critical_load_n > 0.0
        and buck.buckling_sf > 0.0
        and thermo.free_axial_growth_mm > 0.0
        and thermo.peak_combined_stress_mpa >= 0.0
    )
    return BenchV22TaskResult(
        "107_coupled_fatigue_buckling_thermoelastic",
        "coupled_multiphysics",
        ok,
        f"Fatigue SF={fat.goodman_sf:.2f}, Buckling SF={buck.buckling_sf:.2f}, Thermo dL={thermo.free_axial_growth_mm:.3f} mm",
        {
            "goodman_sf": round(float(fat.goodman_sf), 3),
            "buckling_sf": round(float(buck.buckling_sf), 3),
            "free_axial_growth_mm": round(float(thermo.free_axial_growth_mm), 4),
        },
    )


def _task_108_coupled_cmm_fixture_vibro_digital_thread_hero_v10() -> BenchV22TaskResult:
    from kenforma.cam.coupled_fixture_planner import plan_321_fixture_from_bbox
    from kenforma.features.occ_hero_rotor_hub import (
        RotorHubSpec,
        compute_rotor_hub_centrifugal_loads,
    )
    from kenforma.physics.coupled_vibroacoustics_brep import (
        ExtractedRadiatingPanel,
        solve_coupled_vibroacoustics,
    )
    from kenforma.plm.coupled_digital_thread import (
        build_merkle_proof,
        compute_merkle_root,
        hash_canonical_json,
    )
    from kenforma.tolerance.coupled_cmm_planner import (
        CMMFeatureInspection,
        format_dmis_program,
    )

    dmis = format_dmis_program(
        "RotorHubYoke",
        (CMMFeatureInspection("BORE_1", "cylinder", 36.0, True, ()),),
        stylus_dia_mm=3.0,
    )
    fixture = plan_321_fixture_from_bbox(
        (0.0, 0.0, 0.0), (140.0, 100.0, 40.0), part_name="RotorHubYoke"
    )
    panel = ExtractedRadiatingPanel(
        panel_length_mm=320.0,
        panel_width_mm=240.0,
        thickness_mm=3.0,
        radiating_area_m2=0.0768,
        perimeter_m=1.12,
    )
    vibro = solve_coupled_vibroacoustics(panel)

    leaves = [
        hash_canonical_json({"stage": "source", "part": "rotor_hub"}),
        hash_canonical_json({"stage": "fea", "status": "PASS"}),
        hash_canonical_json({"stage": "fair", "status": "PASS"}),
    ]
    root = compute_merkle_root(leaves)
    proof = build_merkle_proof(leaves, 1)

    hub_loads = compute_rotor_hub_centrifugal_loads(RotorHubSpec())

    ok = bool(
        "DMISMN" in dmis
        and len(fixture.locators) == 6
        and fixture.required_total_clamp_force_n > 0.0
        and vibro.coincidence_freq_hz > 0.0
        and len(root) == 64
        and len(proof) >= 1
        and hub_loads.centrifugal_force_per_blade_n > 0.0
    )
    return BenchV22TaskResult(
        "108_coupled_cmm_fixture_vibro_digital_thread_hero_v10",
        "mfg_plm_hero_v10",
        ok,
        f"DMIS ok, 3-2-1 clamp={fixture.required_total_clamp_force_n:.1f} N, Hub CF={hub_loads.centrifugal_force_per_blade_n:.0f} N",
        {
            "clamp_force_n": round(float(fixture.required_total_clamp_force_n), 2),
            "coincidence_hz": round(float(vibro.coincidence_freq_hz), 1),
            "merkle_root": root[:16],
            "blade_cf_n": round(float(hub_loads.centrifugal_force_per_blade_n), 1),
        },
    )


def _task_109_perf_suite_v5_all_seven_pillars() -> BenchV22TaskResult:
    from kenforma.analysis.perf_suite_v5 import (
        format_perf_suite_v5_json,
        run_perf_suite_v5,
    )

    report = run_perf_suite_v5(profile="ci_fast")
    payload = json.loads(format_perf_suite_v5_json(report))
    n_entries = len(report.entries)
    ok = bool(
        n_entries == 7
        and report.all_passed is True
        and len(payload.get("entries", [])) == 7
    )
    return BenchV22TaskResult(
        "109_perf_suite_v5_all_seven_pillars",
        "perf_v5",
        ok,
        f"PerfSuite v5 entries={n_entries}/7 all_passed={report.all_passed}",
        {"n_entries": n_entries, "all_passed": bool(report.all_passed)},
    )


def _task_110_ai_design_optimizer_closed_loop() -> BenchV22TaskResult:
    from kenforma.ai.design_optimizer_loop import run_design_optimization_loop

    opt = run_design_optimization_loop(method="coordinate_search")
    ok = bool(
        opt.optimal.feasible is True
        and opt.optimal.mass_kg < opt.initial.mass_kg
        and opt.mass_reduction_pct > 0.0
        and len(opt.trace) >= 2
        and opt.merkle_proof_verified is True
        and len(opt.digital_thread.merkle_root_hex) == 64
    )
    return BenchV22TaskResult(
        "110_ai_design_optimizer_closed_loop",
        "ai_optimizer",
        ok,
        f"Mass {opt.initial.mass_kg:.3f}->{opt.optimal.mass_kg:.3f} kg (-{opt.mass_reduction_pct:.1f}%), feasible={opt.optimal.feasible}",
        {
            "initial_mass_kg": round(float(opt.initial.mass_kg), 4),
            "optimal_mass_kg": round(float(opt.optimal.mass_kg), 4),
            "mass_reduction_pct": round(float(opt.mass_reduction_pct), 2),
            "merkle_root": opt.digital_thread.merkle_root_hex[:16],
        },
    )


def run_autonomous_bench_v22(workspace_dir: str | Path) -> BenchV22SuiteResult:
    """Run all 110 deterministic autonomous engineering benchmark v22 tasks."""
    from kenforma.mcp.server import KenformaMCPServer

    ws = Path(workspace_dir)
    ws.mkdir(parents=True, exist_ok=True)
    v21 = run_autonomous_bench_v21(ws)
    carried = [
        BenchV22TaskResult(
            task_id=t.task_id,
            discipline=t.discipline,
            passed=t.passed,
            summary=t.summary,
            outputs=t.outputs,
        )
        for t in v21.tasks
    ]

    server = KenformaMCPServer(workspace=ws, allow_occ=False)
    new_tasks = [
        _task_106_mcp_v29_jsonrpc_suite(server),
        _task_107_coupled_fatigue_buckling_thermoelastic(),
        _task_108_coupled_cmm_fixture_vibro_digital_thread_hero_v10(),
        _task_109_perf_suite_v5_all_seven_pillars(),
        _task_110_ai_design_optimizer_closed_loop(),
    ]

    all_tasks = tuple(carried + new_tasks)
    passed_count = sum(1 for t in all_tasks if t.passed)
    total_count = len(all_tasks)
    pass_rate = 100.0 * passed_count / max(total_count, 1)
    return BenchV22SuiteResult(
        tasks=all_tasks,
        passed_count=passed_count,
        total_count=total_count,
        pass_rate_pct=pass_rate,
    )
