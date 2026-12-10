"""AI-Native Closed-Loop Autonomous Engineering Benchmark v23 (115 Tasks).

Chains the 110-task ``run_autonomous_bench_v22`` suite with Tasks 111–115
exercising MCP v30 (>= 182 tools), Line 1 Sprints 131–138 (NURBS blend fillet,
lofted sheet-metal transition, flexible hose catenary, OpenUSD .usda export,
CAM DXF layers), and Line 2 Sprints 131–138 (body ops, datum refs, TNP split/
merge lineage DAG, Owen/Hoffmann constraint decomposition, recursive assembly
config resolver, watertight stitcher audit, associative dim re-attachment, and
permutation-invariant canonical B-Rep hash) in pure Python with zero OCC,
PyQt6, OpenGL, or LLM imports.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from kenforma.ai.bench_v22 import run_autonomous_bench_v22

__all__ = [
    "BenchV23SuiteResult",
    "BenchV23TaskResult",
    "run_autonomous_bench_v23",
]


@dataclass(frozen=True)
class BenchV23TaskResult:
    """Result of one deterministic autonomous engineering benchmark v23 task."""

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
class BenchV23SuiteResult:
    """Aggregated 115-task autonomous engineering benchmark v23 scorecard."""

    tasks: tuple[BenchV23TaskResult, ...]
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


def _task_111_mcp_v30_jsonrpc_suite(server: Any) -> BenchV23TaskResult:
    list_resp = server.handle_request(
        {"jsonrpc": "2.0", "id": 0, "method": "tools/list", "params": {}}
    )
    tool_names = [t["name"] for t in list_resp["result"]["tools"]]
    n_tools = len(tool_names)

    opt = _mcp_call(server, "kenforma_design_optimize_loop", {"method": "coordinate_search"})
    ir_rt = _mcp_call(
        server,
        "kenforma_part_ir_roundtrip",
        {
            "part_name": "BenchV23Bracket",
            "material_name": "Al-6061-T6",
            "features": [{"name": "Pad", "kind": "extrude", "params": {"depth_mm": 12.0}}],
        },
    )

    ok = bool(
        n_tools >= 182
        and "kenforma_gltf_pbr_export" in tool_names
        and "kenforma_threemf_am_export" in tool_names
        and "kenforma_part_ir_roundtrip" in tool_names
        and opt.get("ok") is True
        and ir_rt.get("ok") is True
    )
    return BenchV23TaskResult(
        "111_mcp_v30_jsonrpc_suite",
        "mcp_v30",
        ok,
        f"MCP tools={n_tools}, part_ir_roundtrip + design_optimize_loop JSON-RPC verified",
        {"n_tools": n_tools, "opt_ok": opt.get("ok"), "ir_ok": ir_rt.get("ok")},
    )


def _task_112_nurbs_blend_transition_and_hose_catenary() -> BenchV23TaskResult:
    from kenforma.features.nurbs_blend_fillet import (
        TrimmedPatchPairSpec,
        build_nurbs_blend_fillet,
    )
    from kenforma.routing.flexible_hose_catenary import (
        FlexibleHoseSpec,
        solve_flexible_hose,
    )
    from kenforma.sheet_metal.lofted_transition_dev import (
        LoftedTransitionSpec,
        develop_lofted_transition,
    )

    blend = build_nurbs_blend_fillet(TrimmedPatchPairSpec(), build_occ=False)
    trans = develop_lofted_transition(LoftedTransitionSpec())
    hose = solve_flexible_hose(
        FlexibleHoseSpec(
            hose_id="HYD-1",
            start_mm=(0.0, 0.0, 0.0),
            end_mm=(200.0, 0.0, 0.0),
            start_tangent=(1.0, 0.0, 0.0),
            end_tangent=(1.0, 0.0, 0.0),
            hose_length_mm=230.0,
        )
    )

    ok = bool(
        len(blend.sha256) == 64
        and trans.flat_area_mm2 > 0.0
        and len(trans.bend_lines) > 0
        and hose.achieved_length_mm > 200.0
        and hose.min_bend_radius_mm > 0.0
    )
    return BenchV23TaskResult(
        "112_nurbs_blend_transition_and_hose_catenary",
        "surfacing_sm_routing",
        ok,
        f"NURBS blend ok, transition flat={trans.flat_area_mm2:.0f} mm2, hose L={hose.achieved_length_mm:.1f} mm",
        {
            "blend_sha256": blend.sha256[:16],
            "transition_flat_mm2": round(float(trans.flat_area_mm2), 1),
            "hose_len_mm": round(float(hose.achieved_length_mm), 2),
        },
    )


def _task_113_openusd_scene_and_cam_dxf_layers() -> BenchV23TaskResult:
    from kenforma.export.dxf_cam_layers import (
        CamBendLine,
        CamPolylineLoop,
        audit_dxf_cam_layers,
        export_dxf_cam_flat_pattern,
    )
    from kenforma.export.usd_scene_export import (
        UsdMeshPrototype,
        UsdPreviewMaterial,
        UsdXformNode,
        export_usda_scene,
        parse_usda_scene,
    )

    mat = UsdPreviewMaterial("Al6061")
    proto = UsdMeshPrototype(
        "PlateProto",
        points_mm=((0.0, 0.0, 0.0), (40.0, 0.0, 0.0), (0.0, 30.0, 0.0)),
        face_vertex_counts=(3,),
        face_vertex_indices=(0, 1, 2),
        material_name="Al6061",
    )
    root_node = UsdXformNode("PlateInst", prototype_id="PlateProto")
    usd_res = export_usda_scene([root_node], [proto], [mat])
    usd_parsed = parse_usda_scene(usd_res.usda_text)

    outer = CamPolylineLoop(((0.0, 0.0), (100.0, 0.0), (100.0, 60.0), (0.0, 60.0)), closed=True)
    bend = CamBendLine((50.0, 0.0), (50.0, 60.0), direction="UP")
    dxf_res = export_dxf_cam_flat_pattern(outer, bend_lines=[bend])
    dxf_audit = audit_dxf_cam_layers(dxf_res.dxf_text)

    ok = bool(
        usd_res.prototype_count == 1
        and len(usd_parsed.xform_names) >= 1
        and "CUT_OUTER" in dxf_audit.defined_layers
        and "BEND_UP" in dxf_audit.defined_layers
    )
    return BenchV23TaskResult(
        "113_openusd_scene_and_cam_dxf_layers",
        "export_usd_dxf",
        ok,
        f"USD xforms={len(usd_parsed.xform_names)}, DXF layers={sorted(dxf_audit.defined_layers)}",
        {
            "usd_xforms": len(usd_parsed.xform_names),
            "dxf_layers": sorted(dxf_audit.defined_layers),
        },
    )


def _task_114_kernel_body_ops_datums_lineage_decomp() -> BenchV23TaskResult:
    from kenforma.export._step.eval_body_ops import (
        BodyFilterSpec,
        RigidPoseSpec,
        apply_body_filter,
        validate_rigid_matrix_4x4,
    )
    from kenforma.export._step.eval_datum_refs import (
        offset_datum_plane,
        plane_from_three_points,
        project_points_onto_plane,
    )
    from kenforma.geometry.tnp_split_merge_lineage import TnpLineageDag
    from kenforma.sketch.constraint_graph_decomp import (
        SketchConstraintEdge,
        SketchEntityNode,
        decompose_constraint_graph,
    )

    mat = validate_rigid_matrix_4x4(RigidPoseSpec(tx_mm=10.0, rz_deg=90.0).to_matrix_4x4())
    kept, removed = apply_body_filter({"A": 1, "B": 2}, BodyFilterSpec("keep", ("A",)))

    p0 = plane_from_three_points("XY", (0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (0.0, 10.0, 0.0))
    p1 = offset_datum_plane(p0, "Z20", 20.0)
    proj = project_points_onto_plane([(5.0, 5.0, 50.0)], p1)

    dag = TnpLineageDag()
    dag.record_create("Pad", ("Pad.top", "Boss.top"))
    dag.record_split("Slot", "Pad.top", ("Pad.top#1", "Pad.top#2"))
    dag.record_merge("Unify", ("Pad.top#2", "Boss.top"), "Unified.top")

    decomp = decompose_constraint_graph(
        [SketchEntityNode("P0", grounded=True), SketchEntityNode("P1"), SketchEntityNode("P2")],
        [
            SketchConstraintEdge("d01", "P0", "P1", 1),
            SketchConstraintEdge("d12", "P1", "P2", 1),
            SketchConstraintEdge("d20", "P2", "P0", 1),
        ],
    )

    ok = bool(
        len(mat) == 4
        and list(kept.keys()) == ["A"]
        and removed == ("B",)
        and abs(proj[0][2] - 20.0) < 1e-6
        and dag.active_descendants("Pad.top") == ("Pad.top#1", "Unified.top")
        and decomp.fully_decomposed is True
    )
    return BenchV23TaskResult(
        "114_kernel_body_ops_datums_lineage_decomp",
        "kernel_v4_part1",
        ok,
        f"SE3+filter ok, datum Z={proj[0][2]:.1f}, TNP active={len(dag.active_descendants('Pad.top'))}, decomp={decomp.fully_decomposed}",
        {
            "datum_z_mm": proj[0][2],
            "tnp_active": list(dag.active_descendants("Pad.top")),
            "fully_decomposed": decomp.fully_decomposed,
        },
    )


def _task_115_kernel_config_watertight_dim_assoc_hash() -> BenchV23TaskResult:
    from kenforma.assembly.config_variant_resolver import (
        AssemblyNodeDef,
        ComponentRef,
        ConfigVariantSpec,
        resolve_assembly_variant,
    )
    from kenforma.drawing.binding.dim_associativity_engine import (
        AssociativeDimension,
        DrawingEntitySnapshot,
        reattach_dimensions,
    )
    from kenforma.geometry.canonical_brep_hash import (
        EdgeInvariant,
        FaceInvariant,
        compute_canonical_brep_fingerprint,
    )
    from kenforma.geometry.watertight_stitcher import (
        FaceLoop3D,
        analyze_shell_watertightness,
    )

    reg = {
        "Root": AssemblyNodeDef(
            "Root",
            (ComponentRef("Frame", "P1"), ComponentRef("Cover", "P2")),
            {
                "Default": ConfigVariantSpec("Default"),
                "Lite": ConfigVariantSpec("Lite", parent_config="Default", suppressed_instances=("Cover",)),
            },
        )
    }
    var = resolve_assembly_variant(reg, "Root", "Lite")

    s = 10.0
    cube_faces = [
        FaceLoop3D("b", ((0, 0, 0), (s, 0, 0), (s, s, 0), (0, s, 0))),
        FaceLoop3D("t", ((0, 0, s), (s, 0, s), (s, s, s), (0, s, s))),
        FaceLoop3D("f", ((0, 0, 0), (s, 0, 0), (s, 0, s), (0, 0, s))),
        FaceLoop3D("k", ((0, s, 0), (s, s, 0), (s, s, s), (0, s, s))),
        FaceLoop3D("l", ((0, 0, 0), (0, s, 0), (0, s, s), (0, 0, s))),
        FaceLoop3D("r", ((s, 0, 0), (s, s, 0), (s, s, s), (s, 0, s))),
    ]
    wt = analyze_shell_watertightness(cube_faces)

    dim_rep = reattach_dimensions(
        [AssociativeDimension("D1", "linear", ("Bot", "Top"), 10.0)],
        [
            DrawingEntitySnapshot("Bot", "plane", (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
            DrawingEntitySnapshot("Top", "plane", (0.0, 0.0, 10.0), (0.0, 0.0, 1.0)),
        ],
        [
            DrawingEntitySnapshot("Bot", "plane", (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
            DrawingEntitySnapshot("Top#a", "plane", (0.0, 0.0, 14.0), (0.0, 0.0, 1.0)),
        ],
        lineage_map={"Top": ("Top#a",)},
    )

    f_invs = [
        FaceInvariant("plane", 100.0, (5.0, 5.0, 0.0), (0.0, 0.0, -1.0), 4),
        FaceInvariant("plane", 100.0, (5.0, 5.0, 10.0), (0.0, 0.0, 1.0), 4),
    ]
    e_invs = [EdgeInvariant("line", 10.0, (0.0, 5.0, 0.0))]
    h1 = compute_canonical_brep_fingerprint(f_invs, e_invs, n_vertices=8, volume_mm3=1000.0, surface_area_mm2=600.0)
    h2 = compute_canonical_brep_fingerprint(list(reversed(f_invs)), e_invs, n_vertices=8, volume_mm3=1000.0, surface_area_mm2=600.0)

    ok = bool(
        len(var.active_instances) == 1
        and wt.is_watertight is True
        and dim_rep.all_survived is True
        and dim_rep.outcomes[0].new_value == 14.0
        and h1.canonical_sha256 == h2.canonical_sha256
    )
    return BenchV23TaskResult(
        "115_kernel_config_watertight_dim_assoc_hash",
        "kernel_v4_part2",
        ok,
        f"Config active={len(var.active_instances)}, watertight={wt.is_watertight}, dims={dim_rep.survival_rate_pct}%, hash invariant",
        {
            "active_instances": len(var.active_instances),
            "watertight": wt.is_watertight,
            "dim_survival_pct": dim_rep.survival_rate_pct,
            "canonical_sha256": h1.canonical_sha256[:16],
        },
    )


def run_autonomous_bench_v23(workspace_dir: str | Path) -> BenchV23SuiteResult:
    """Run all 115 deterministic autonomous engineering benchmark v23 tasks."""
    from kenforma.mcp.server import KenformaMCPServer

    ws = Path(workspace_dir)
    ws.mkdir(parents=True, exist_ok=True)
    v22 = run_autonomous_bench_v22(ws)
    carried = [
        BenchV23TaskResult(
            task_id=t.task_id,
            discipline=t.discipline,
            passed=t.passed,
            summary=t.summary,
            outputs=t.outputs,
        )
        for t in v22.tasks
    ]

    server = KenformaMCPServer(workspace=ws, allow_occ=False)
    new_tasks = [
        _task_111_mcp_v30_jsonrpc_suite(server),
        _task_112_nurbs_blend_transition_and_hose_catenary(),
        _task_113_openusd_scene_and_cam_dxf_layers(),
        _task_114_kernel_body_ops_datums_lineage_decomp(),
        _task_115_kernel_config_watertight_dim_assoc_hash(),
    ]

    all_tasks = tuple(carried + new_tasks)
    passed_count = sum(1 for t in all_tasks if t.passed)
    total_count = len(all_tasks)
    pass_rate = 100.0 * passed_count / max(total_count, 1)
    return BenchV23SuiteResult(
        tasks=all_tasks,
        passed_count=passed_count,
        total_count=total_count,
        pass_rate_pct=pass_rate,
    )
