"""End-to-End Live CAD-Loop Agent Harness (Sprint 110 Track 1).

Deterministic multi-turn CAD agent evaluation loop (zero LLM calls) chaining:
  Turn 1: MCP JSON-RPC 2.0 (`initialize`, `tools/list`, `tools/call`)
  Turn 2: Feature DAG incremental rebuild plan + Unified TNP Graph binding survival
  Turn 3: Coupled DFM / Tolerance / PLM Release Gate evaluation
  Turn 4: Release artifact export (SVG / STEP) & canonical SHA-256 loop seal

Zero OCC, PyQt6, or OpenGL imports at module load (OCC path is lazy & opt-in).
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from kenforma.drawing.gdt_frame_svg import DatumRef, FeatureControlFrame, render_fcf_svg
from kenforma.geometry.tnp_unified_graph import FaceGeomSignature, UnifiedTNPGraph
from kenforma.mcp.server import KenformaMCPServer
from kenforma.part.feature_dag import FeatureDAG
from kenforma.units import mm


@dataclass(frozen=True)
class CadLoopSpec:
    part_name: str = "FlightBracket"
    width_mm: float = 60.0
    depth_mm: float = 40.0
    height_mm: float = 12.0
    hole_radius_mm: float = 6.0
    updated_height_mm: float = 15.0
    material: str = "aluminum_6061"
    min_mcp_tools: int = 140


@dataclass(frozen=True)
class CadLoopTurnRecord:
    turn_index: int
    turn_name: str
    passed: bool
    summary: str
    metrics: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class LiveCadLoopReport:
    part_name: str
    occ_enabled: bool
    turns: Tuple[CadLoopTurnRecord, ...]
    all_passed: bool
    artifacts: Dict[str, str]
    canonical_sha256: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema": "kenforma.live_cad_loop.v1",
            "part_name": self.part_name,
            "occ_enabled": self.occ_enabled,
            "all_passed": self.all_passed,
            "artifacts": dict(self.artifacts),
            "turns": [
                {
                    "turn_index": t.turn_index,
                    "turn_name": t.turn_name,
                    "passed": t.passed,
                    "summary": t.summary,
                    "metrics": t.metrics,
                }
                for t in self.turns
            ],
            "canonical_sha256": self.canonical_sha256,
        }


def _generate_part_source(spec: CadLoopSpec) -> str:
    return (
        "# Classification: UNCONTROLLED\n"
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, mm\n\n"
        f"part = Part(name={spec.part_name!r}, units=UnitSystem('mm', 'degree'), "
        "material=Material.aluminum(), registry=ColorRegistry())\n"
        f"w = {spec.width_mm} * mm\n"
        f"d = {spec.depth_mm} * mm\n"
        "z = 0.0 * mm\n\n"
        "@part.sketch(part.XY_plane)\n"
        "def base_profile(sk):\n"
        "    sk.polyline([(z, z), (w, z), (w, d), (z, d)], name='outline')\n"
        "    return sk\n\n"
        f"part.extrude(base_profile, depth={spec.height_mm} * mm, name='BasePad')\n"
    )


def _compute_seal(payload: Dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _turn1_mcp_jsonrpc(spec: CadLoopSpec, ws: Path, allow_occ: bool) -> Tuple[CadLoopTurnRecord, Path]:
    part_file = ws / f"{spec.part_name.lower()}.kenforma"
    part_file.write_text(_generate_part_source(spec), encoding="utf-8")

    server = KenformaMCPServer(ws, allow_occ=allow_occ)
    init_resp = server.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    list_resp = server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    tools = (list_resp or {}).get("result", {}).get("tools", [])
    tool_names = [t["name"] for t in tools if isinstance(t, dict) and "name" in t]

    check_resp = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "kenforma_check", "arguments": {"path": part_file.name}},
        }
    )
    ok_init = bool(init_resp and "result" in init_resp)
    ok_list = len(tool_names) >= spec.min_mcp_tools
    ok_check = bool(check_resp and "result" in check_resp and not check_resp["result"].get("isError", False))

    return (
        CadLoopTurnRecord(
            turn_index=1,
            turn_name="mcp_jsonrpc",
            passed=(ok_init and ok_list and ok_check),
            summary=f"MCP JSON-RPC initialized ({len(tool_names)} tools) and checked {part_file.name}",
            metrics={"tool_count": len(tool_names), "init_ok": ok_init, "check_ok": ok_check},
        ),
        part_file,
    )


def _turn2_feature_dag_and_tnp(spec: CadLoopSpec) -> CadLoopTurnRecord:
    dag = FeatureDAG()
    dag.add_feature("BaseSketch", "sketch", params={"w": spec.width_mm, "d": spec.depth_mm})
    dag.add_feature("BasePad", "extrude", parents=("BaseSketch",), params={"h": spec.height_mm})
    dag.add_feature("CenterHole", "cut_extrude", parents=("BasePad",), params={"r": spec.hole_radius_mm})
    dag.add_feature("EdgeFillet", "fillet", parents=("CenterHole",), params={"r": 1.5})
    for nid in ("BaseSketch", "BasePad", "CenterHole", "EdgeFillet"):
        dag.mark_clean(nid)

    # Parametric edit on BasePad invalidates only BasePad + descendants (BaseSketch stays clean)
    dag.update_params("BasePad", {"h": spec.updated_height_mm})
    plan = dag.topological_rebuild_plan()
    plan_ok = list(plan) == ["BasePad", "CenterHole", "EdgeFillet"]

    tnp = UnifiedTNPGraph()
    top_sig = FaceGeomSignature(spec.width_mm * spec.depth_mm, (spec.width_mm * 0.5, spec.depth_mm * 0.5, spec.height_mm), (0.0, 0.0, 1.0))
    top_node = tnp.register_face("BasePad", "top", signature=top_sig)
    tnp.bind_drawing_ref(top_node.stable_id, "SHEET-1", "DIM-HEIGHT")

    new_sig = FaceGeomSignature(spec.width_mm * spec.depth_mm, (spec.width_mm * 0.5, spec.depth_mm * 0.5, spec.updated_height_mm), (0.0, 0.0, 1.0))
    tnp.record_history_step("EdgeFillet", modified_map={top_node.stable_id: [("top_trimmed", new_sig)]})
    resolved = tnp.resolve_drawing_bindings("SHEET-1")
    tnp_ok = len(resolved) == 1 and len(resolved[0].active_face_ids) >= 1
    layer = resolved[0].resolution_layer if resolved else "NONE"

    return CadLoopTurnRecord(
        turn_index=2,
        turn_name="feature_dag_and_tnp",
        passed=(plan_ok and tnp_ok),
        summary=f"Incremental DAG plan={list(plan)}; TNP drawing binding layer={layer}",
        metrics={"rebuild_count": len(plan), "tnp_layer": layer, "active_bindings": len(resolved[0].active_face_ids) if resolved else 0},
    )


def _turn3_and_4_coupled_gate_and_export(
    spec: CadLoopSpec,
    ws: Path,
    run_occ: bool,
) -> Tuple[CadLoopTurnRecord, CadLoopTurnRecord, Dict[str, str]]:
    artifacts: Dict[str, str] = {}

    if run_occ:
        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
        from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
        from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

        from kenforma.analysis.coupled_dfm_advisor import inspect_brep_dfm
        from kenforma.drawing.coupled_auto_sheet import compose_auto_drawing_sheet
        from kenforma.plm.coupled_release_gate import run_live_brep_release_gate
        from kenforma.tolerance.coupled_brep_stackup import analyze_two_body_axial_clearance

        box = BRepPrimAPI_MakeBox(spec.width_mm, spec.depth_mm, spec.updated_height_mm).Shape()
        cyl = BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(spec.width_mm * 0.5, spec.depth_mm * 0.5, -2.0), gp_Dir(0.0, 0.0, 1.0)),
            spec.hole_radius_mm,
            spec.updated_height_mm + 4.0,
        ).Shape()
        solid = BRepAlgoAPI_Cut(box, cyl).Shape()

        dfm = inspect_brep_dfm(solid, part_name=spec.part_name)
        insert = BRepPrimAPI_MakeBox(20.0, 20.0, spec.updated_height_mm - 1.0).Shape()
        stack = analyze_two_body_axial_clearance(box, insert)
        gate = run_live_brep_release_gate(solid, part_name=spec.part_name, material=spec.material)

        t3 = CadLoopTurnRecord(
            turn_index=3,
            turn_name="coupled_dfm_tol_plm_gate",
            passed=(len(gate.checks) >= 4 and stack.nominal_gap_mm > 0.0),
            summary=f"Live OCC DFM ({len(dfm.findings)} findings), Stackup gap={stack.nominal_gap_mm:.2f} mm, PLM Gate={gate.verdict}",
            metrics={"dfm_findings": len(dfm.findings), "nominal_gap_mm": round(stack.nominal_gap_mm, 3), "verdict": gate.verdict},
        )

        step_path = ws / f"{spec.part_name.lower()}.step"
        writer = STEPControl_Writer()
        writer.Transfer(solid, STEPControl_AsIs)
        writer.Write(str(step_path))
        artifacts["step"] = str(step_path)

        svg_path = ws / f"{spec.part_name.lower()}_sheet.svg"
        compose_auto_drawing_sheet(solid, out_svg_path=svg_path)
        artifacts["svg"] = str(svg_path)
        t4_ok = step_path.exists() and step_path.stat().st_size > 200 and svg_path.exists()
        t4 = CadLoopTurnRecord(
            turn_index=4,
            turn_name="artifact_export",
            passed=t4_ok,
            summary=f"Exported STEP ({step_path.stat().st_size} B) & SVG drawing sheet",
            metrics={"step_bytes": step_path.stat().st_size if step_path.exists() else 0, "svg_exists": svg_path.exists()},
        )
        return t3, t4, artifacts

    # Pure-Python no-OCC coupled path
    from kenforma.export.as9102_fair_export import (
        As9102FairPackage,
        As9102Form1,
        As9102Form3Char,
        evaluate_fair_package,
    )
    from kenforma.export.design_review_pack import DesignReviewMetadata, build_design_review_pack
    from kenforma.plm.lifecycle_lca import BomLcaItem, evaluate_lifecycle_lca

    vol_cm3 = (spec.width_mm * spec.depth_mm * spec.updated_height_mm) / 1000.0
    mass_kg = vol_cm3 * 2.7e-3
    lca = evaluate_lifecycle_lca(spec.part_name, [BomLcaItem("P1", spec.part_name, spec.material, mass_kg=mass_kg, recycled_content_frac=0.5)])
    fair = evaluate_fair_package(
        As9102FairPackage(
            form1=As9102Form1("KF-110", spec.part_name, "A", "SN-1", "FAIR-110", "Kenforma"),
            form3=(As9102Form3Char(1, "A1", f"Height {spec.updated_height_mm} ±0.1", "KEY", spec.updated_height_mm, -0.1, 0.1, "mm", spec.updated_height_mm),),
        )
    )
    pack = build_design_review_pack(
        DesignReviewMetadata("CDR-110", spec.part_name, "CDR", "KF-110", "A", "Agent", "QA", "2026-12-08"),
        fair=fair,
        lca=lca,
    )
    t3 = CadLoopTurnRecord(
        turn_index=3,
        turn_name="coupled_dfm_tol_plm_gate",
        passed=(pack.signoff_status == "APPROVED" and lca.cradle_to_gate_kgco2e > 0.0),
        summary=f"Pure-Python LCA={lca.cradle_to_gate_kgco2e:.2f} kgCO2e, FAIR={fair.overall_status}, CDR={pack.signoff_status}",
        metrics={"co2e_kg": round(lca.cradle_to_gate_kgco2e, 3), "fair_status": fair.overall_status, "cdr_status": pack.signoff_status},
    )

    fcf = render_fcf_svg(FeatureControlFrame("flatness", tolerance=0.05 * mm, datums=(DatumRef("A"),)))
    svg_path = ws / f"{spec.part_name.lower()}_gdt.svg"
    svg_path.write_text(fcf.svg, encoding="utf-8")
    artifacts["svg"] = str(svg_path)
    t4 = CadLoopTurnRecord(
        turn_index=4,
        turn_name="artifact_export",
        passed=svg_path.exists() and len(fcf.svg) > 50,
        summary=f"Exported GD&T SVG ({len(fcf.svg)} chars)",
        metrics={"svg_bytes": len(fcf.svg)},
    )
    return t3, t4, artifacts


def run_live_cad_loop(
    workspace: str | Path,
    spec: Optional[CadLoopSpec] = None,
    *,
    run_occ: bool = False,
) -> LiveCadLoopReport:
    """Execute the deterministic 4-turn live CAD-loop agent evaluation harness."""
    cfg = spec or CadLoopSpec()
    ws = Path(workspace)
    ws.mkdir(parents=True, exist_ok=True)

    t1, part_file = _turn1_mcp_jsonrpc(cfg, ws, allow_occ=run_occ)
    t2 = _turn2_feature_dag_and_tnp(cfg)
    t3, t4, artifacts = _turn3_and_4_coupled_gate_and_export(cfg, ws, run_occ=run_occ)
    artifacts["kenforma"] = str(part_file)

    turns = (t1, t2, t3, t4)
    all_ok = all(t.passed for t in turns)
    seal_payload = {
        "part_name": cfg.part_name,
        "occ_enabled": run_occ,
        "all_passed": all_ok,
        "turns": [(t.turn_index, t.turn_name, t.passed, t.metrics) for t in turns],
    }
    sha = _compute_seal(seal_payload)
    return LiveCadLoopReport(
        part_name=cfg.part_name,
        occ_enabled=run_occ,
        turns=turns,
        all_passed=all_ok,
        artifacts=artifacts,
        canonical_sha256=sha,
    )
