"""AI-Native Closed-Loop Autonomous Engineering Benchmark v21 (105 Tasks).

Chains the 100-task ``run_autonomous_bench_v20`` milestone with Tasks 101–105
exercising MCP v28 (>= 170 tools), Line 1 Sprints 121–128 (SubD-to-NURBS,
gear-train synthesizer, 3-2-1 DRF validator, glTF 2.0 PBR, 3MF beam-lattice),
and Line 2 Sprints 121–128 (EvaluationContext, nested sketch wires, two-layer
TNP edge/vertex tracker, Part IR v2, mate graph analyzer, solver convergence
telemetry, progressive fillet recovery, and IGES healer) in pure Python with
zero OCC, PyQt6, OpenGL, or LLM imports.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from kenforma.ai.bench_v20 import run_autonomous_bench_v20

__all__ = [
    "BenchV21SuiteResult",
    "BenchV21TaskResult",
    "run_autonomous_bench_v21",
]


@dataclass(frozen=True)
class BenchV21TaskResult:
    """Result of one deterministic autonomous engineering benchmark v21 task."""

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
class BenchV21SuiteResult:
    """Aggregated 105-task autonomous engineering benchmark v21 scorecard."""

    tasks: tuple[BenchV21TaskResult, ...]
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


def _task_101_mcp_v28_jsonrpc_suite(server: Any) -> BenchV21TaskResult:
    list_resp = server.handle_request(
        {"jsonrpc": "2.0", "id": 0, "method": "tools/list", "params": {}}
    )
    tool_names = [t["name"] for t in list_resp["result"]["tools"]]
    n_tools = len(tool_names)

    clash = _mcp_call(
        server,
        "kenforma_spatial_hash_clash",
        {
            "aabb_min": [[0.0, 0.0, 0.0], [10.0, 0.0, 0.0]],
            "aabb_max": [[20.0, 20.0, 20.0], [30.0, 20.0, 20.0]],
            "cell_size_mm": 15.0,
        },
    )
    ap242 = _mcp_call(
        server,
        "kenforma_step_ap242_assembly",
        {
            "root_name": "BenchV21Asm",
            "children": [{"name": "Bracket", "part_number": "KF-101"}],
        },
    )

    ok = bool(
        n_tools >= 170
        and "kenforma_step_ap242_assembly" in tool_names
        and "kenforma_spatial_hash_clash" in tool_names
        and clash.get("ok") is True
        and ap242.get("ok") is True
        and int(ap242.get("total_nodes", 0)) == 2
        and len(str(ap242.get("canonical_sha256", ""))) == 64
    )
    return BenchV21TaskResult(
        "101_mcp_v28_jsonrpc_suite",
        "mcp_v28",
        ok,
        f"MCP tools={n_tools}, clash+AP242 JSON-RPC verified",
        {"n_tools": n_tools, "has_ap242": bool(ap242)},
    )


def _task_102_subd_gear_train_and_drf_validation() -> BenchV21TaskResult:
    from kenforma.assembly.gear_train_synthesizer import GearStageKind, synthesize_gear_train
    from kenforma.drawing.datum_scheme_validator import (
        DatumFeatureKind,
        DatumFeatureSpec,
        DatumReferenceFrame,
        validate_datum_scheme,
    )
    from kenforma.features.subd_to_nurbs import make_box_subd, subd_to_nurbs

    subd = subd_to_nurbs(make_box_subd(20.0, 20.0, 20.0), levels=2, build_occ=False)
    gear = synthesize_gear_train(
        target_ratio=12.0,
        input_torque_nm=35.0,
        kind=GearStageKind.SPUR,
        max_stages=2,
    )
    drf = DatumReferenceFrame(
        primary=DatumFeatureSpec("A", DatumFeatureKind.PLANE, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
        secondary=DatumFeatureSpec("B", DatumFeatureKind.PLANE, (0.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
        tertiary=DatumFeatureSpec("C", DatumFeatureKind.PLANE, (0.0, 0.0, 0.0), (1.0, 0.0, 0.0)),
    )
    drf_res = validate_datum_scheme(drf)

    ok = bool(
        subd.quad_count == 96
        and len(subd.sha256) == 64
        and gear.achieved_ratio > 10.0
        and gear.ratio_error_pct < 15.0
        and drf_res.is_fully_constrained is True
        and drf_res.is_overconstrained is False
        and drf_res.total_dof_locked == 6
    )
    return BenchV21TaskResult(
        "102_subd_gear_train_and_drf_validation",
        "surfacing_gear_drf",
        ok,
        f"SubD quads={subd.quad_count}, gear ratio={gear.achieved_ratio:.2f}, DRF={drf_res.total_dof_locked}/6",
        {
            "subd_quads": subd.quad_count,
            "gear_ratio": round(gear.achieved_ratio, 3),
            "drf_dof_locked": drf_res.total_dof_locked,
        },
    )


def _task_103_gltf_pbr_and_3mf_beam_lattice_export() -> BenchV21TaskResult:
    from kenforma.export.gltf_pbr_assembly import (
        AssemblyNodeSpec,
        MeshPrimitiveSpec,
        PBRMaterialSpec,
        export_gltf_pbr_assembly,
        parse_glb_container,
    )
    from kenforma.export.threemf_am_export import (
        BeamLatticeObject,
        ThreeMFBuildItem,
        ThreeMFMaterial,
        ThreeMFMeshObject,
        export_3mf_archive,
        parse_3mf_archive,
    )

    mat = PBRMaterialSpec("AnodizedAl", (0.75, 0.78, 0.82, 1.0), 0.9, 0.25)
    mesh = MeshPrimitiveSpec(
        "tri_plate",
        vertices=((0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (0.0, 10.0, 0.0)),
        indices=(0, 1, 2),
        material_name="AnodizedAl",
    )
    node = AssemblyNodeSpec("plate_0", mesh_id="tri_plate", explode_vector=(0.0, 0.0, 15.0))
    gltf_res = export_gltf_pbr_assembly([node], [mesh], [mat])
    glb_doc, _ = parse_glb_container(gltf_res.glb_bytes)

    tmf_mesh = ThreeMFMeshObject(
        object_id=1,
        name="BaseTri",
        vertices=((0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (0.0, 10.0, 0.0), (0.0, 0.0, 10.0)),
        triangles=((0, 2, 1), (0, 1, 3), (1, 2, 3), (2, 0, 3)),
    )
    lattice = BeamLatticeObject(
        object_id=2,
        name="StrutLattice",
        nodes=((0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (5.0, 5.0, 10.0)),
        beams=((0, 1, 0.6, 0.6), (1, 2, 0.6, 0.5), (2, 0, 0.5, 0.6)),
    )
    tmf_res = export_3mf_archive(
        [tmf_mesh],
        [ThreeMFBuildItem(1, "PN-1"), ThreeMFBuildItem(2, "PN-2")],
        materials=[ThreeMFMaterial("Ti64")],
        beam_lattices=[lattice],
    )
    parsed_3mf = parse_3mf_archive(tmf_res.archive_bytes)

    ok = bool(
        gltf_res.node_count == 1
        and gltf_res.animation_count >= 1
        and glb_doc.get("asset", {}).get("version") == "2.0"
        and parsed_3mf.total_triangles == 4
        and parsed_3mf.total_beams == 3
        and parsed_3mf.has_beam_lattice is True
    )
    return BenchV21TaskResult(
        "103_gltf_pbr_and_3mf_beam_lattice_export",
        "export_gltf_3mf",
        ok,
        f"GLB nodes={gltf_res.node_count}, 3MF tris={parsed_3mf.total_triangles}, beams={parsed_3mf.total_beams}",
        {
            "glb_bytes": len(gltf_res.glb_bytes),
            "tmf_beams": parsed_3mf.total_beams,
            "tmf_triangles": parsed_3mf.total_triangles,
        },
    )


def _task_104_kernel_eval_ctx_wires_tnp_part_ir() -> BenchV21TaskResult:
    from kenforma.color import ColorRegistry
    from kenforma.export._step.eval_context import EvaluationContext
    from kenforma.export._step.eval_sketch_wires import SketchLoop2D, classify_nested_loops
    from kenforma.geometry.tnp_edge_vertex_tracker import (
        EdgeAdjacencyKey,
        HistoryDelta,
        TnpEdgeVertexTracker,
        TrackedEdge,
    )
    from kenforma.part import Material, Part
    from kenforma.part.part_ir_serializer import (
        diff_part_ir,
        dumps_part_ir,
        loads_part_ir,
        serialize_part_to_ir,
    )
    from kenforma.units import UnitSystem, mm

    ctx = EvaluationContext()
    ctx.register_body("Main", "solid_stub", feature_name="Pad", volume_mm3=24000.0)
    ctx.record_tnp_history("Cut1", modified={"Pad.top": ("Pad.top#a", "Pad.top#b")})
    tnp_ctx = ctx.resolve_entity_id("Pad.top")

    outer = SketchLoop2D("outer", ((0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0)))
    hole = SketchLoop2D("hole", ((20.0, 20.0), (80.0, 20.0), (80.0, 80.0), (20.0, 80.0)))
    hiers, _ = classify_nested_loops([hole, outer])

    tracker = TnpEdgeVertexTracker()
    tracker.register_edges(
        [TrackedEdge("E1", EdgeAdjacencyKey("Pad.top", "Pad.front"), (50.0, 0.0, 10.0), 100.0)]
    )
    tracker.apply_history_delta(HistoryDelta("Cut1", modified_faces={"Pad.top": ("Pad.top#a",)}))
    edge_res = tracker.resolve_edge(
        "E1",
        [TrackedEdge("E1_new", EdgeAdjacencyKey("Pad.front", "Pad.top#a"), (50.0, 0.0, 10.0), 100.0)],
    )

    part = Part(
        name="bench_v21_part",
        units=UnitSystem("mm", "degree"),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def base_sk(sk):
        sk.polyline([(0.0 * mm, 0.0 * mm), (50.0 * mm, 0.0 * mm), (50.0 * mm, 30.0 * mm), (0.0 * mm, 30.0 * mm)])
        return sk

    part.extrude(base_sk, depth=10.0 * mm, name="Base")
    ir = serialize_part_to_ir(part)
    ir_rt = loads_part_ir(dumps_part_ir(ir), verify_hash=True)
    ir_diff = diff_part_ir(ir, ir_rt)

    ok = bool(
        tnp_ctx.status == "MODIFIED"
        and len(ctx.snapshot_digest()) == 64
        and len(hiers) == 1
        and abs(hiers[0].net_area_mm2 - 6400.0) < 1e-6
        and edge_res.tier == "HISTORY_KEY"
        and ir_diff["identical"] is True
    )
    return BenchV21TaskResult(
        "104_kernel_eval_ctx_wires_tnp_part_ir",
        "kernel_decomposition",
        ok,
        f"EvalCtx digest ok, nested area={hiers[0].net_area_mm2:.0f}, TNP={edge_res.tier}, IR round-trip identical",
        {
            "net_area_mm2": hiers[0].net_area_mm2,
            "tnp_tier": edge_res.tier,
            "ir_sha256": ir.sha256[:16],
        },
    )


def _task_105_kernel_mate_graph_solver_fillet_iges() -> BenchV21TaskResult:
    from kenforma.assembly.mate_graph_analyzer import (
        AssemblyBodyNode,
        AssemblyMateEdge,
        analyze_mate_graph,
    )
    from kenforma.geometry.fillet_recovery import run_progressive_recovery
    from kenforma.geometry.iges_import_healer import (
        classify_semantic_face_name,
        inspect_iges_text,
    )
    from kenforma.solver.solver_convergence_trace import SolverConvergenceTrace

    mg = analyze_mate_graph(
        [AssemblyBodyNode("Frame", grounded=True), AssemblyBodyNode("A"), AssemblyBodyNode("B")],
        [
            AssemblyMateEdge("M1", "Frame", "A", "rigid"),
            AssemblyMateEdge("M2", "A", "B", "rigid"),
            AssemblyMateEdge("M3", "Frame", "B", "rigid"),
        ],
    )

    trace = SolverConvergenceTrace("bench_sk")
    for r in (0.5, 0.2, 0.45, 0.18, 0.41):
        trace.record(residual_norm=r, step_norm=0.1, lambda_damping=1e-2, rho_gain=0.2, pcg_iters=4, accepted=True)
    tsum = trace.summary()

    def _try_fillet(edges: Any, radius_mm: float) -> tuple[bool, Any]:
        return (True, ("ok", radius_mm)) if radius_mm <= 2.0 else (False, None)

    frec = run_progressive_recovery([1, 2], _try_fillet, target_radius_mm=5.0, min_radius_mm=0.1)

    iges_line = f"{'     144       1':<72}D{1:7d}\n{'     144       0':<72}D{2:7d}"
    iges_sum = inspect_iges_text(iges_line)
    sem_name = classify_semantic_face_name("Imp", "plane", (0.0, 0.0, 1.0), 1)

    ok = bool(
        mg.is_overconstrained is True
        and len(mg.rigid_clusters) == 1
        and tsum.stall.kind == "OSCILLATION"
        and tsum.recommended_action.strategy == "INCREASE_DAMPING"
        and frec.status == "REDUCED_RADIUS"
        and frec.achieved_radius_mm <= 2.0
        and iges_sum.trimmed_surface_count == 1
        and sem_name == "Imp.top"
    )
    return BenchV21TaskResult(
        "105_kernel_mate_graph_solver_fillet_iges",
        "kernel_hardening_v3",
        ok,
        f"MateGraph clusters={len(mg.rigid_clusters)}, stall={tsum.stall.kind}, fillet={frec.status}, IGES={sem_name}",
        {
            "rigid_clusters": len(mg.rigid_clusters),
            "stall_kind": tsum.stall.kind,
            "fillet_status": frec.status,
            "semantic_face": sem_name,
        },
    )


def run_autonomous_bench_v21(workspace_dir: str | Path) -> BenchV21SuiteResult:
    """Run all 105 deterministic autonomous engineering benchmark v21 tasks."""
    from kenforma.mcp.server import KenformaMCPServer

    ws = Path(workspace_dir)
    ws.mkdir(parents=True, exist_ok=True)
    v20 = run_autonomous_bench_v20(ws)
    carried = [
        BenchV21TaskResult(
            task_id=t.task_id,
            discipline=t.discipline,
            passed=t.passed,
            summary=t.summary,
            outputs=t.outputs,
        )
        for t in v20.tasks
    ]

    server = KenformaMCPServer(workspace=ws, allow_occ=False)
    new_tasks = [
        _task_101_mcp_v28_jsonrpc_suite(server),
        _task_102_subd_gear_train_and_drf_validation(),
        _task_103_gltf_pbr_and_3mf_beam_lattice_export(),
        _task_104_kernel_eval_ctx_wires_tnp_part_ir(),
        _task_105_kernel_mate_graph_solver_fillet_iges(),
    ]

    all_tasks = tuple(carried + new_tasks)
    passed_count = sum(1 for t in all_tasks if t.passed)
    total_count = len(all_tasks)
    pass_rate = 100.0 * passed_count / max(total_count, 1)
    return BenchV21SuiteResult(
        tasks=all_tasks,
        passed_count=passed_count,
        total_count=total_count,
        pass_rate_pct=pass_rate,
    )
