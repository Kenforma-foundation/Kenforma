"""Dogfood 4 end-to-end regression test: zero-human-intervention autonomous MCP loop.

Exercises a real autonomous agent workflow talking ONLY to the live `kenforma mcp`
JSON-RPC 2.0 server (`kenforma/mcp/server.py` + `kenforma/mcp/tool_catalog.py`):
  Spec: 6061-T6 aerospace mounting bracket holding 2 kN load with FOS >= 2.5,
  mass < 150 g, M6 4-bolt mounting pattern, STEP + SVG/PDF drawing + DFM +
  structural/bolted-joint + trade-study/release-gate analysis.

Also verifies error-recovery diagnostics for intentional bad inputs (bare float,
overconstrained sketch, nonexistent face name) and pins the 4 root-cause bugs
fixed in Dogfood 4:
  1. `semantic_graph.py` broken `kenforma.solver.dof` import (fixed -> `kenforma.solver.solver`).
  2. `kenforma_check` duplicate sketch error/warning reporting.
  3. `kenforma_auto_drawing` rendering real `.svg` and `.pdf` outputs (not raw `.kendraw`).
  4. `kenforma-mcp` server version synced to `kenforma.__version__` + actionable error hints.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest

import kenforma
from kenforma.mcp.server import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.tool_catalog import format_tool_catalog, get_tools_by_category


_BRACKET_SOURCE = """# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='aero_bracket_2kn',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

# 80 x 45 x 8 mm 6061-T6 base plate (~77.8 g) + 30 x 21 x 14 mm load lug (~23.8 g)
# Total mass ~101 g (< 150 g budget)
@part.sketch(part.XY_plane)
def base_profile(sk):
    sk.polyline(
        [(0.0 * mm, 0.0 * mm), (80.0 * mm, 0.0 * mm), (80.0 * mm, 45.0 * mm), (0.0 * mm, 45.0 * mm)],
        name='base_outline',
    )
    return sk

part.extrude(base_profile, depth=8.0 * mm, name='BasePlate')

@part.sketch(part.plane_from_face('BasePlate.top'))
def lug_profile(sk):
    sk.polyline(
        [(25.0 * mm, 12.0 * mm), (55.0 * mm, 12.0 * mm), (55.0 * mm, 33.0 * mm), (25.0 * mm, 33.0 * mm)],
        name='lug_outline',
    )
    return sk

part.extrude(lug_profile, depth=14.0 * mm, name='LoadLug')

# M6 4-bolt mounting clearance pattern (6.6 mm diameter through base plate)
for idx, (hx, hy) in enumerate([(10.0, 10.0), (70.0, 10.0), (10.0, 35.0), (70.0, 35.0)]):
    @part.sketch(part.plane_from_face('BasePlate.top'), name=f'm6_hole_sk_{idx}')
    def hole_sk(sk, _hx=hx, _hy=hy):
        c = sk.point(_hx * mm, _hy * mm)
        circ = sk.circle(c, 3.3 * mm)
        sk.constrain(sk.fixed_point(c), sk.radius(circ) == 3.3 * mm)
        return sk
    part.cut_extrude(hole_sk, depth=8.0 * mm, name=f'M6Mount_{idx}')
"""


def _mcp_call(srv: KenformaMCPServer, name: str, arguments: dict[str, Any], req_id: int = 10) -> dict[str, Any]:
    resp = srv.handle_request({
        "jsonrpc": "2.0",
        "id": req_id,
        "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    })
    assert "error" not in resp, resp
    return json.loads(resp["result"]["content"][0]["text"])


def test_dogfood4_mcp_catalog_and_autonomous_bracket_plain_tier(tmp_path: Path) -> None:
    """Plain-tier autonomous MCP workflow: discovery, check, semantic graph, DFM, drawing SVG/PDF, bolts, trade study."""
    # 1. Tool catalog discovery (209 tools across 8 domains)
    grouped = get_tools_by_category()
    assert sum(len(v) for v in grouped.values()) == 209
    assert len(TOOL_NAMES) == 209
    cat_json = json.loads(format_tool_catalog(category="cad_core", as_json=True))
    assert "kenforma_check" in cat_json["categories"]["cad_core"]["tools"]

    # 2. JSON-RPC initialize -> tools/list
    srv = KenformaMCPServer(workspace=tmp_path, allow_occ=False)
    init = srv.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert init["result"]["serverInfo"]["name"] == "kenforma-mcp"
    assert init["result"]["serverInfo"]["version"] == kenforma.__version__

    tlist = srv.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert len(tlist["result"]["tools"]) == 209

    # 3. Author 6061-T6 aerospace mounting bracket and run check + semantic graph + query faces
    bf = tmp_path / "aero_bracket.kenforma"
    bf.write_text(_BRACKET_SOURCE, encoding="utf-8")

    chk = _mcp_call(srv, "kenforma_check", {"path": "aero_bracket.kenforma"})
    assert chk["ok"] is True
    assert chk["exit_code"] == 0
    assert chk["errors"] == []
    assert chk["warnings"] == []
    assert chk["n_features"] == 12

    sg = _mcp_call(srv, "kenforma_semantic_graph", {"path": "aero_bracket.kenforma", "with_occ": False})
    assert sg["ok"] is True
    # Regression pin: semantic_graph must never fail with ModuleNotFoundError('kenforma.solver.dof')
    for sk_entry in sg["graph"].get("sketches", ()):
        assert not any("kenforma.solver.dof" in e for e in sk_entry.get("errors", ()))

    faces = _mcp_call(srv, "kenforma_query_faces", {"path": "aero_bracket.kenforma", "status": "active"})
    assert faces["ok"] is True
    face_ids = {f["identifier"] for f in faces["faces"]}
    assert "BasePlate.top" in face_ids and "LoadLug.top" in face_ids

    # 4. DFM audit (must pass with 0 sketch_error crashes!)
    dfm = _mcp_call(srv, "kenforma_dfm_audit", {"path": "aero_bracket.kenforma"})
    assert dfm["ok"] is True
    assert dfm["n_errors"] == 0
    assert dfm["passed"] is True

    # 5. Bolted joint structural verification (4x M6 holding 2 kN load) + trade study
    bolt = _mcp_call(srv, "kenforma_vdi2230_bolted_joint", {
        "clamp_thickness_mm": 8.0,
        "bolt_count": 4,
        "external_axial_load_n": 2000.0,
        "external_shear_load_n": 500.0,
        "bolt_nominal_dia_mm": 6.0,
    })
    assert bolt["ok"] is True
    assert bolt["passed"] is True
    assert bolt["bearing_sf"] >= 2.5

    ts = _mcp_call(srv, "kenforma_trade_study_run", {
        "study_name": "Aero Bracket 2kN",
        "applied_load_n": 2000.0,
        "span_mm": 45.0,
        "width_mm": 45.0,
        "thickness_mm": 8.0,
        "min_safety_factor": 2.5,
    })
    assert ts["ok"] is True

    # 6. Auto drawing export to real SVG, real PDF, and .kendraw
    svg_res = _mcp_call(srv, "kenforma_auto_drawing", {
        "path": "aero_bracket.kenforma",
        "out_path": "out/aero_bracket.svg",
        "title": "AERO BRACKET 2KN",
    })
    assert svg_res["ok"] is True
    svg_text = (tmp_path / "out/aero_bracket.svg").read_text(encoding="utf-8")
    assert "<svg" in svg_text

    pdf_res = _mcp_call(srv, "kenforma_auto_drawing", {
        "path": "aero_bracket.kenforma",
        "out_path": "out/aero_bracket.pdf",
        "title": "AERO BRACKET 2KN",
    })
    if importlib.util.find_spec("reportlab") is not None:
        assert pdf_res["ok"] is True
        assert (tmp_path / "out/aero_bracket.pdf").read_bytes().startswith(b"%PDF")
    else:
        assert pdf_res["ok"] is False
        assert "reportlab" in pdf_res["error"]

    kd_res = _mcp_call(srv, "kenforma_auto_drawing", {
        "path": "aero_bracket.kenforma",
        "out_path": "out/aero_bracket.kendraw",
        "title": "AERO BRACKET 2KN",
    })
    assert kd_res["ok"] is True
    assert "from kenforma.drawing import" in (tmp_path / "out/aero_bracket.kendraw").read_text(encoding="utf-8")

    # 7. Autonomous source patch & re-check via kenforma_patch_source
    patch = _mcp_call(srv, "kenforma_patch_source", {
        "path": "aero_bracket.kenforma",
        "target": "depth=14.0 * mm, name='LoadLug'",
        "replacement": "depth=16.0 * mm, name='LoadLug'",
        "check": True,
    })
    assert patch["ok"] is True


def test_dogfood4_mcp_error_recovery_diagnostics(tmp_path: Path) -> None:
    """Verify actionable, deduplicated error diagnostics for bare floats, overconstrained sketches, and bad faces."""
    srv = KenformaMCPServer(workspace=tmp_path, allow_occ=False)

    # A. Bare float without Pint units
    (tmp_path / "bad_float.kenforma").write_text(
        "from kenforma.part import Part\nfrom kenforma.units import UnitSystem, mm\n"
        "part = Part(name='bad', units=UnitSystem('mm', 'degree'))\n"
        "@part.sketch(part.XY_plane)\ndef s(sk):\n    sk.point(10.0, 20.0)\n    return sk\n"
        "part.extrude(s, depth=5.0 * mm, name='P')\n",
        encoding="utf-8",
    )
    r_float = _mcp_call(srv, "kenforma_check", {"path": "bad_float.kenforma"})
    assert r_float["ok"] is False and r_float["exit_code"] == 2
    assert any("requires length Quantities" in e for e in r_float["errors"])
    assert any("Pint units" in h for h in r_float["hints"])

    # B. Overconstrained sketch (verify deduplicated errors + actionable hint)
    (tmp_path / "overconstrained.kenforma").write_text(
        "from kenforma.part import Part\nfrom kenforma.units import UnitSystem, mm\n"
        "part = Part(name='ov', units=UnitSystem('mm', 'degree'))\n"
        "@part.sketch(part.XY_plane)\ndef s(sk):\n"
        "    a = sk.point(0*mm, 0*mm); b = sk.point(10*mm, 0*mm); l = sk.line(a, b)\n"
        "    sk.constrain(sk.coincident(a, sk.origin), sk.horizontal(l), sk.length(l) == 10*mm, sk.length(l) == 20*mm)\n"
        "    return sk\n"
        "part.extrude(s, depth=5.0 * mm, name='P')\n",
        encoding="utf-8",
    )
    r_ov = _mcp_call(srv, "kenforma_check", {"path": "overconstrained.kenforma"})
    assert r_ov["ok"] is False and r_ov["exit_code"] == 2
    assert len(r_ov["errors"]) == len(set(r_ov["errors"]))
    assert any("overconstrained" in e.lower() for e in r_ov["errors"])
    assert any("redundant or conflicting" in h.lower() for h in r_ov["hints"])

    # C. Nonexistent face name (verify actionable kenforma_query_faces hint)
    (tmp_path / "bad_face.kenforma").write_text(
        "from kenforma.part import Part\nfrom kenforma.units import UnitSystem, mm\n"
        "part = Part(name='bf', units=UnitSystem('mm', 'degree'))\n"
        "@part.sketch(part.XY_plane)\ndef s(sk):\n"
        "    sk.polyline([(0*mm,0*mm),(10*mm,0*mm),(10*mm,10*mm),(0*mm,10*mm)], name='o')\n    return sk\n"
        "part.extrude(s, depth=5.0 * mm, name='Pad')\n"
        "part.fillet(part.named_face('Pad.nonexistent_face'), radius=1.0 * mm, name='F1')\n",
        encoding="utf-8",
    )
    r_face = _mcp_call(srv, "kenforma_check", {"path": "bad_face.kenforma"})
    assert r_face["ok"] is False and r_face["exit_code"] == 2
    assert any("Pad.nonexistent_face" in e for e in r_face["errors"])
    assert any("kenforma_query_faces" in h for h in r_face["hints"])


@pytest.mark.occ
def test_dogfood4_mcp_occ_verify_brep_mass_and_step_export(tmp_path: Path) -> None:
    """OCC-tier MCP verification: watertight solid, 6061-T6 mass < 150 g, and STEP export."""
    pytest.importorskip("OCC.Core.BRepPrimAPI", reason="pythonocc-core required")
    srv = KenformaMCPServer(workspace=tmp_path, allow_occ=True)
    (tmp_path / "aero_bracket.kenforma").write_text(_BRACKET_SOURCE, encoding="utf-8")

    brep = _mcp_call(srv, "kenforma_verify_brep", {"path": "aero_bracket.kenforma"})
    assert brep["ok"] is True
    assert brep["valid"] is True
    assert brep["watertight"] is True
    assert brep["free_edges"] == 0
    # 6061-T6 aluminum density = 2.70e-3 g/mm^3 -> verify mass < 150 g
    mass_g = float(brep["volume_mm3"]) * 2.70e-3
    assert 50.0 < mass_g < 150.0

    exp = _mcp_call(srv, "kenforma_export", {
        "path": "aero_bracket.kenforma",
        "format": "step",
        "out_path": "out/aero_bracket.step",
    })
    assert exp["ok"] is True
    step_file = tmp_path / "out/aero_bracket.step"
    assert step_file.is_file() and step_file.stat().st_size > 1000
