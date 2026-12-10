"""AI-Native Closed-Loop Autonomous Engineering Benchmark v25 (125 Tasks).

Chains the 120-task ``run_autonomous_bench_v24`` suite with Tasks 121–125
exercising MCP v32 (>= 194 tools), Line 1 Sprints 141–148 (G2 NURBS patch
network, 4-bar linkage synthesis, triangle mesh repair, lightweight PLMXML),
and Line 2 Sprints 141–148 (pipeline driver, cross-session TNP store, tangent
chain solver, sliver cleaner audit, SE(3) SDT tolerance chain, drawing view
clipper, static AST unit auditor, and B-Rep property fuzzer) in pure Python
with zero OCC, PyQt6, OpenGL, or LLM imports.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from kenforma.ai.bench_v24 import run_autonomous_bench_v24

__all__ = [
    "BenchV25SuiteResult",
    "BenchV25TaskResult",
    "run_autonomous_bench_v25",
]


@dataclass(frozen=True)
class BenchV25TaskResult:
    """Result of one deterministic autonomous engineering benchmark v25 task."""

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
class BenchV25SuiteResult:
    """Aggregated 125-task autonomous engineering benchmark v25 scorecard."""

    tasks: tuple[BenchV25TaskResult, ...]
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


def _task_121_mcp_v32_jsonrpc_suite(server: Any) -> BenchV25TaskResult:
    list_resp = server.handle_request(
        {"jsonrpc": "2.0", "id": 0, "method": "tools/list", "params": {}}
    )
    tool_names = [t["name"] for t in list_resp["result"]["tools"]]
    n_tools = len(tool_names)

    trans = _mcp_call(server, "kenforma_lofted_transition_dev", {})
    synth = _mcp_call(server, "kenforma_req_to_cad_synthesize", {})

    ok = bool(
        n_tools >= 194
        and "kenforma_dxf_cam_export" in tool_names
        and "kenforma_delta_state_patch" in tool_names
        and trans.get("ok") is True
        and synth.get("ok") is True
    )
    return BenchV25TaskResult(
        "121_mcp_v32_jsonrpc_suite",
        "mcp_v32",
        ok,
        f"MCP tools={n_tools}, lofted_transition + req_to_cad_synthesize JSON-RPC verified",
        {"n_tools": n_tools, "trans_ok": trans.get("ok"), "synth_ok": synth.get("ok")},
    )


def _task_122_nurbs_g2_patches_and_fourbar_linkage() -> BenchV25TaskResult:
    from kenforma.assembly.fourbar_linkage_synth import (
        FourBarSpec,
        analyze_fourbar_kinematics,
        analyze_slider_crank,
    )
    from kenforma.features.nurbs_g2_patch_network import (
        PatchNetworkSpec,
        build_nurbs_g2_patch_network,
    )

    net = build_nurbs_g2_patch_network(PatchNetworkSpec(), build_occ=False)
    fb = analyze_fourbar_kinematics(
        FourBarSpec(a_crank_mm=30.0, b_coupler_mm=80.0, c_rocker_mm=70.0, d_ground_mm=100.0)
    )
    sc = analyze_slider_crank(25.0, 90.0)

    ok = bool(
        net.patch_count >= 4
        and net.is_g2_compatible is True
        and len(net.sha256) == 64
        and fb.is_grashof is True
        and fb.valid_samples > 30
        and sc.stroke_mm > 45.0
    )
    return BenchV25TaskResult(
        "122_nurbs_g2_patches_and_fourbar_linkage",
        "surfacing_mechanisms",
        ok,
        f"G2 patches={net.patch_count}, 4-bar Grashof={fb.is_grashof}, slider stroke={sc.stroke_mm:.1f} mm",
        {
            "patch_count": net.patch_count,
            "is_grashof": fb.is_grashof,
            "slider_stroke_mm": round(float(sc.stroke_mm), 2),
        },
    )


def _task_123_mesh_repair_and_lightweight_plmxml() -> BenchV25TaskResult:
    from kenforma.export.lightweight_plmxml import (
        PlmXmlInstanceSpec,
        PlmXmlPartSpec,
        export_lightweight_plmxml,
        parse_lightweight_plmxml,
    )
    from kenforma.export.mesh_repair_pipeline import repair_triangle_mesh

    # Open tetrahedron missing 1 face + duplicate vertex
    verts = [
        (0.0, 0.0, 0.0),
        (10.0, 0.0, 0.0),
        (0.0, 10.0, 0.0),
        (0.0, 0.0, 10.0),
        (0.0, 0.0, 0.0),  # duplicate of vertex 0
    ]
    tris = [(4, 2, 1), (0, 1, 3), (1, 2, 3)]
    rep = repair_triangle_mesh(verts, tris, fill_holes=True)

    part = PlmXmlPartSpec(
        part_id="P1",
        name="Housing",
        revision="A",
        material="Al-6061-T6",
        mass_kg=0.75,
        bbox_min_mm=(0.0, 0.0, 0.0),
        bbox_max_mm=(80.0, 60.0, 30.0),
        representation_uri="housing.step",
        pmi_refs=("GD_T_A",),
    )
    inst = PlmXmlInstanceSpec(instance_id="I1", part_id="P1", name="Housing_1")
    xml_res = export_lightweight_plmxml([part], [inst], root_instance_id="I1")
    parsed = parse_lightweight_plmxml(xml_res.xml_text)

    ok = bool(
        rep.is_watertight is True
        and rep.holes_filled >= 1
        and len(rep.vertices) == 4
        and "P1" in parsed.part_ids
        and abs(parsed.total_mass_kg - 0.75) < 1e-6
    )
    return BenchV25TaskResult(
        "123_mesh_repair_and_lightweight_plmxml",
        "mesh_plmxml",
        ok,
        f"Mesh watertight={rep.is_watertight} (holes_filled={rep.holes_filled}), PLMXML mass={parsed.total_mass_kg:.2f} kg",
        {
            "mesh_watertight": rep.is_watertight,
            "holes_filled": rep.holes_filled,
            "plmxml_mass_kg": parsed.total_mass_kg,
        },
    )


def _task_124_kernel_driver_tnp_store_tangent_sliver() -> BenchV25TaskResult:
    from kenforma.export._step.eval_pipeline_driver import (
        FeatureEvalPipelineDriver,
        PipelineFeatureSpec,
    )
    from kenforma.geometry.sliver_face_cleaner import (
        EdgeMetricSample,
        FaceMetricSample,
        detect_sliver_anomalies,
    )
    from kenforma.geometry.tnp_persistent_store import (
        TnpFaceRecord,
        build_tnp_store,
        dumps_tnp_store,
        loads_tnp_store,
    )
    from kenforma.sketch.tangent_chain_solver import (
        solve_biarc_tangent_chain,
        solve_line_arc_line_fillet,
    )

    drv = FeatureEvalPipelineDriver().run(
        [
            PipelineFeatureSpec("Base", "extrude", params={"body_id": "Base", "volume_mm3": 8000.0}),
            PipelineFeatureSpec("F1", "dressup", depends_on=("Base",), params={"target_body": "Base", "radius_mm": 2.0}),
        ]
    )
    store = build_tnp_store("Bracket", faces=[TnpFaceRecord("Base.top", "Base")])
    store_rt = loads_tnp_store(dumps_tnp_store(store), verify_hash=True)
    fil = solve_line_arc_line_fillet((0.0, 20.0), (0.0, 0.0), (20.0, 0.0), radius_mm=5.0)
    biarc = solve_biarc_tangent_chain((0.0, 0.0), (1.0, 0.0), (20.0, 10.0), (0.0, 1.0))
    sliv = detect_sliver_anomalies(
        [FaceMetricSample(1, 400.0, 80.0), FaceMetricSample(2, 0.01, 2.0)],
        [EdgeMetricSample(1, 20.0), EdgeMetricSample(2, 0.01)],
    )

    ok = bool(
        drv.success is True
        and store_rt == store
        and abs(fil.sweep_angle_deg - 90.0) < 1e-6
        and biarc.total_length_mm > 22.0
        and sliv.micro_edge_indices == (2,)
        and sliv.sliver_face_indices == (2,)
    )
    return BenchV25TaskResult(
        "124_kernel_driver_tnp_store_tangent_sliver",
        "kernel_v5_part1",
        ok,
        f"Driver ok, TNP store round-trip ok, fillet=90 deg, sliver audit caught micro-edge+sliver",
        {
            "driver_order": list(drv.execution_order),
            "tnp_sha256": store.sha256[:16],
            "sliver_faces": list(sliv.sliver_face_indices),
        },
    )


def _task_125_kernel_tol_chain_view_clip_unit_audit_fuzzer() -> BenchV25TaskResult:
    from kenforma.assembly.kinematic_tolerance_chain import (
        MateChainLink,
        SmallDisplacementTorsor,
        propagate_kinematic_tolerance_chain,
    )
    from kenforma.drawing.binding.view_clip_engine import (
        ProjectedSegment2D,
        apply_broken_view_fold_x,
        clip_view_to_rect,
    )
    from kenforma.geometry.brep_property_fuzzer import (
        check_euler_poincare,
        generate_fuzz_sequence,
    )
    from kenforma.part.unit_dimensional_auditor import audit_kenforma_source_units

    tol = propagate_kinematic_tolerance_chain(
        [
            MateChainLink("Base", (0.0, 0.0, 0.0), SmallDisplacementTorsor.from_degrees(w_mm=0.05, beta_deg=0.1)),
            MateChainLink("Tip", (100.0, 0.0, 0.0), SmallDisplacementTorsor(w_mm=0.02)),
        ],
        (100.0, 0.0, 0.0),
        max_allowed_mm=0.5,
    )
    segs = [ProjectedSegment2D("Shaft.top", (0.0, 10.0), (200.0, 10.0))]
    cropped = clip_view_to_rect(segs, xmin_mm=20.0, ymin_mm=-20.0, xmax_mm=120.0, ymax_mm=20.0)
    folded = apply_broken_view_fold_x(segs, cut_xmin_mm=50.0, cut_xmax_mm=150.0, residual_gap_mm=10.0)
    bad_audit = audit_kenforma_source_units("part.extrude(sk, depth=12.0)")
    good_audit = audit_kenforma_source_units("part.extrude(sk, depth=12.0 * mm)")
    euler = check_euler_poincare(8, 12, 6, shells=1)
    seq = generate_fuzz_sequence(42, n_steps=4)

    ok = bool(
        tol.within_spec is True
        and cropped.preserved_entity_ids == ("Shaft.top",)
        and folded.output_count == 2
        and bad_audit.is_clean is False
        and good_audit.is_clean is True
        and euler.valid_closed_manifold is True
        and len(seq) == 4
    )
    return BenchV25TaskResult(
        "125_kernel_tol_chain_view_clip_unit_audit_fuzzer",
        "kernel_v5_part2",
        ok,
        f"SDT rss={tol.rss_magnitude_mm:.3f} mm, view clip+fold ok, unit audit caught bare dim, Euler chi={euler.euler_value}",
        {
            "sdt_rss_mm": tol.rss_magnitude_mm,
            "broken_segs": folded.output_count,
            "euler_chi": euler.euler_value,
        },
    )


def run_autonomous_bench_v25(workspace_dir: str | Path) -> BenchV25SuiteResult:
    """Run all 125 deterministic autonomous engineering benchmark v25 tasks."""
    from kenforma.mcp.server import KenformaMCPServer

    ws = Path(workspace_dir)
    ws.mkdir(parents=True, exist_ok=True)
    v24 = run_autonomous_bench_v24(ws)
    carried = [
        BenchV25TaskResult(
            task_id=t.task_id,
            discipline=t.discipline,
            passed=t.passed,
            summary=t.summary,
            outputs=t.outputs,
        )
        for t in v24.tasks
    ]

    server = KenformaMCPServer(workspace=ws, allow_occ=False)
    new_tasks = [
        _task_121_mcp_v32_jsonrpc_suite(server),
        _task_122_nurbs_g2_patches_and_fourbar_linkage(),
        _task_123_mesh_repair_and_lightweight_plmxml(),
        _task_124_kernel_driver_tnp_store_tangent_sliver(),
        _task_125_kernel_tol_chain_view_clip_unit_audit_fuzzer(),
    ]

    all_tasks = tuple(carried + new_tasks)
    passed_count = sum(1 for t in all_tasks if t.passed)
    total_count = len(all_tasks)
    pass_rate = 100.0 * passed_count / max(total_count, 1)
    return BenchV25SuiteResult(
        tasks=all_tasks,
        passed_count=passed_count,
        total_count=total_count,
        pass_rate_pct=pass_rate,
    )
