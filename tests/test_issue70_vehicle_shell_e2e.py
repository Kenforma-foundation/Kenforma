"""End-to-end Issue #70 regression test: CyberCar multi-panel vehicle shell workflow.

Covers:
1. Native watertight creased Catmull-Clark Sub-D hull (`part.subd_hull(..., symmetry_plane="XZ", to_brep=True)`)
   with sharp press-brake flanks (`crease=1.0`), smooth slip-rolled roof (`crease=0.0`), and recessed nose.
2. `MasterHull` -> `align_to_frame` -> `split_panels` -> `fit_manufacturable` -> STEP & CNC DXF pack.
3. Headless multi-view silhouette render & overlay diff via `part.compare_silhouette` and `kenforma render`.
4. Headless `kenforma reverse-engineer <hull.stl> --split <cuts.json> --out <dir> --json`.
5. All 3 MCP v35 tools (`kenforma_reverse_engineer_hull`, `kenforma_compare_silhouette_overlay`,
   `kenforma_build_subd_crease_hull`) in `KenformaMcpServer` (`209` tools).
"""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import struct
import sys

import numpy as np
import pytest

from kenforma.color import ColorRegistry
from kenforma.gpu.silhouette_diff import render_part_views
from kenforma.mcp.server import TOOL_NAMES, KenformaMCPServer
from kenforma.part import Material, Part
from kenforma.runner import main as cli_main
from kenforma.sheet_metal.from_hull import MasterHull
from kenforma.units import UnitSystem, mm


def _cybercar_half_cage() -> tuple[np.ndarray, list[list[int]], dict[tuple[int, int], float]]:
    """Closed right-half (y >= 0) faceted CyberCar-style control cage mirrored across XZ."""
    # Right-half prism with angled hood, smooth roof apex, faceted flank, and recessed nose
    verts = np.array(
        [
            # Centerline (y = 0)
            [0.0, 0.0, 220.0],     # 0 nose lower
            [180.0, 0.0, 620.0],   # 1 hood tip (recessed grille lip)
            [1400.0, 0.0, 1150.0], # 2 windshield base
            [2400.0, 0.0, 1620.0], # 3 roof peak (smooth crease=0.0)
            [4200.0, 0.0, 1380.0], # 4 rear deck
            [4600.0, 0.0, 320.0],  # 5 rear lower
            # Right flank (y = 950)
            [80.0, 880.0, 220.0],    # 6 nose lower right
            [240.0, 920.0, 600.0],   # 7 hood corner right
            [1400.0, 960.0, 1080.0], # 8 beltline front right
            [2400.0, 940.0, 1480.0], # 9 roof rail right
            [4200.0, 950.0, 1300.0], # 10 rear deck corner right
            [4550.0, 900.0, 320.0],  # 11 rear lower right
        ],
        dtype=np.float64,
    )
    faces = [
        # Top deck / hood / windshield / roof / rear deck
        [0, 1, 7, 6],
        [1, 2, 8, 7],
        [2, 3, 9, 8],
        [3, 4, 10, 9],
        [4, 5, 11, 10],
        # Bottom floor closing half-hull
        [5, 0, 6, 11],
        # Outer flank (faceted side panel)
        [6, 7, 8, 11],
        [8, 9, 10, 11],
    ]
    # Sharp press-brake creases along beltline & flank perimeter; smooth roof (0.0)
    creases = {
        (6, 7): 1.0,
        (7, 8): 1.0,
        (8, 11): 1.0,
        (6, 11): 1.0,
        (10, 11): 1.0,
        (0, 1): 1.0,
        (2, 3): 0.0,
        (3, 4): 0.0,
    }
    return verts, faces, creases


def _box_mesh_stl(path: Path, lx: float = 4400.0, ly: float = 1900.0, lz: float = 1400.0) -> tuple[np.ndarray, np.ndarray]:
    """Write a clean watertight binary STL box hull for deterministic reverse-engineering."""
    verts = np.array(
        [
            [0.0, -ly / 2.0, 0.0],
            [lx, -ly / 2.0, 0.0],
            [lx, ly / 2.0, 0.0],
            [0.0, ly / 2.0, 0.0],
            [0.0, -ly / 2.0, lz],
            [lx, -ly / 2.0, lz],
            [lx, ly / 2.0, lz],
            [0.0, ly / 2.0, lz],
        ],
        dtype=np.float64,
    )
    tris = np.array(
        [
            [0, 2, 1], [0, 3, 2],
            [4, 5, 6], [4, 6, 7],
            [0, 1, 5], [0, 5, 4],
            [2, 3, 7], [2, 7, 6],
            [1, 2, 6], [1, 6, 5],
            [3, 0, 4], [3, 4, 7],
        ],
        dtype=np.int32,
    )
    buf = bytearray(80 + 4)
    buf[0:12] = b"KENFORMA_STL"
    struct.pack_into("<I", buf, 80, len(tris))
    for i0, i1, i2 in tris:
        v0, v1, v2 = verts[i0], verts[i1], verts[i2]
        n = np.cross(v1 - v0, v2 - v0)
        norm = float(np.linalg.norm(n))
        if norm > 1e-12:
            n = n / norm
        buf.extend(struct.pack("<3f3f3f3fH", *n, *v0, *v1, *v2, 0))
    path.write_bytes(bytes(buf))
    return verts, tris


def _run_cli(argv: list[str]) -> tuple[int, str]:
    buf_out = io.StringIO()
    buf_err = io.StringIO()
    old_argv = sys.argv
    sys.argv = ["kenforma", *argv]
    try:
        with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
            rc = cli_main()
    except SystemExit as exc:
        rc = exc.code if isinstance(exc.code, int) else 0
    finally:
        sys.argv = old_argv
    return int(rc), buf_out.getvalue()


def test_cybercar_e2e_cli_reverse_engineer_and_render_overlay(tmp_path: Path) -> None:
    """Plain-tier E2E: Sub-D hull, MasterHull panel split/fit/DXF, CLI reverse-engineer & render."""
    # 1. Build Sub-D CyberCar part + verify compare_silhouette
    verts, faces, creases = _cybercar_half_cage()
    part = Part(
        name="cybercar_shell",
        units=UnitSystem("mm", "degree"),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    feat = part.subd_hull(
        verts,
        faces,
        edge_creases=creases,
        subdivisions=1,
        symmetry_plane="XZ",
        to_brep=True,
        name="CyberCarHull",
    )
    assert feat.name == "CyberCarHull"

    # Write a standalone .kenforma file for `kenforma render` CLI
    kf_file = tmp_path / "cybercar.kenforma"
    kf_file.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, mm\n"
        "part = Part(name='cybercar', units=UnitSystem('mm', 'degree'), material=Material.aluminum(), registry=ColorRegistry())\n"
        "@part.sketch(part.XY_plane)\n"
        "def body(sk):\n"
        "    sk.polyline([(0*mm,0*mm),(4400*mm,0*mm),(4400*mm,1900*mm),(0*mm,1900*mm)], name='b')\n"
        "    return sk\n"
        "part.extrude(body, depth=1400*mm, name='Body')\n",
        encoding="utf-8",
    )

    # Render reference PNG via `kenforma render`, then run `--overlay` diff
    ref_png = tmp_path / "ref_front34.png"
    rc_ref, out_ref = _run_cli(["render", str(kf_file), "--views", "front_34", "--out", str(ref_png)])
    assert rc_ref == 0, out_ref
    assert ref_png.is_file() and ref_png.read_bytes().startswith(b"\x89PNG")

    diff_png = tmp_path / "diff_overlay.png"
    metrics_json = tmp_path / "diff_metrics.json"
    rc_ov, out_ov = _run_cli([
        "render",
        str(kf_file),
        "--views",
        "front_34,side,rear_34",
        "--overlay",
        str(ref_png),
        "--out",
        str(diff_png),
        "--metrics-json",
        str(metrics_json),
    ])
    assert rc_ov == 0, out_ov
    ov_data = json.loads(out_ov)
    assert ov_data["ok"] is True
    assert 0.0 <= ov_data["iou"] <= 1.0
    assert ov_data["chamfer_edge_px"] >= 0.0
    assert diff_png.is_file() and diff_png.read_bytes().startswith(b"\x89PNG")
    assert metrics_json.is_file()

    # Also verify Part.compare_silhouette directly on CyberCar part
    ref_views = render_part_views(part, views=("front_34",), use_occ=False)
    part_diff = part.compare_silhouette(ref_views["front_34"].rgb, camera="front_34", use_occ=False)
    assert part_diff.iou >= 0.99

    # 2. MasterHull -> align_to_frame -> split_panels -> fit_manufacturable -> DXF pack
    stl_path = tmp_path / "hull.stl"
    _box_mesh_stl(stl_path)
    hull = MasterHull.from_mesh(stl_path).align_to_frame(wheelbase_x=(700.0, 3600.0), track_y=1900.0, floor_z=0.0)
    panels = hull.split_panels(shutline_gap=3.0 * mm, hem_return=8.0 * mm)
    fit = panels.fit_manufacturable(thickness=1.2 * mm, max_deviation_mm=1.5, build_occ=False)
    assert len(panels.panels) >= 1
    assert fit.max_deviation_mm <= 1.5
    dxf_map = panels.export_dxf_pack(tmp_path / "direct_dxf")
    assert len(dxf_map) >= 1

    # 3. CLI `kenforma reverse-engineer`
    cuts_json = tmp_path / "cuts.json"
    cuts_json.write_text(json.dumps({"wheelbase_x": [700.0, 3600.0], "track_y": 1900.0, "floor_z": 0.0}), encoding="utf-8")
    re_out = tmp_path / "re_out"
    rc_re, out_re = _run_cli([
        "reverse-engineer",
        str(stl_path),
        "--split",
        str(cuts_json),
        "--out",
        str(re_out),
        "--thickness",
        "1.2",
        "--shutline-gap",
        "3.0",
        "--hem-return",
        "8.0",
        "--max-dev",
        "1.5",
        "--json",
    ])
    assert rc_re == 0, out_re
    re_data = json.loads(out_re)
    assert re_data["ok"] is True
    assert re_data["panel_count"] >= 1
    assert re_data["max_rms_deviation_mm"] <= 1.5
    assert Path(re_data["report_json"]).is_file()
    assert len(re_data["dxf_files"]) >= 1


def test_mcp_v35_issue70_tools_registered_and_executable(tmp_path: Path) -> None:
    """Verify all 3 Issue #70 MCP v35 tools (209 total) dispatch cleanly in zero-OCC mode."""
    assert len(TOOL_NAMES) == 209
    srv = KenformaMCPServer(workspace=tmp_path, allow_occ=False)
    listed = srv.handle_request({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    names = [t["name"] for t in listed["result"]["tools"]]
    assert len(names) == 209
    for tname in (
        "kenforma_reverse_engineer_hull",
        "kenforma_compare_silhouette_overlay",
        "kenforma_build_subd_crease_hull",
    ):
        assert tname in names

    verts, tris = _box_mesh_stl(tmp_path / "mcp_hull.stl")
    r1 = srv.handle_request({
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {
            "name": "kenforma_reverse_engineer_hull",
            "arguments": {"vertices": verts.tolist(), "faces": tris.tolist(), "thickness_mm": 1.2},
        },
    })
    d1 = json.loads(r1["result"]["content"][0]["text"])
    assert d1["ok"] is True and d1["panel_count"] >= 1

    r2 = srv.handle_request({
        "jsonrpc": "2.0",
        "id": 3,
        "method": "tools/call",
        "params": {
            "name": "kenforma_compare_silhouette_overlay",
            "arguments": {"length_mm": 4400.0, "width_mm": 1900.0, "height_mm": 1400.0, "view": "front_34"},
        },
    })
    d2 = json.loads(r2["result"]["content"][0]["text"])
    assert d2["ok"] is True and d2["iou"] >= 0.99

    c_verts, c_faces, c_creases = _cybercar_half_cage()
    r3 = srv.handle_request({
        "jsonrpc": "2.0",
        "id": 4,
        "method": "tools/call",
        "params": {
            "name": "kenforma_build_subd_crease_hull",
            "arguments": {
                "vertices": c_verts.tolist(),
                "faces": c_faces,
                "edge_creases": [[u, v, w] for (u, v), w in c_creases.items()],
                "subdivisions": 1,
                "symmetry_plane": "XZ",
            },
        },
    })
    d3 = json.loads(r3["result"]["content"][0]["text"])
    assert d3["ok"] is True and d3["n_faces"] > 0 and d3["watertight"] is True


@pytest.mark.occ
def test_cybercar_e2e_occ_subd_brep_and_panel_step(tmp_path: Path) -> None:
    """OCC-tier E2E: watertight creased Sub-D B-Rep + STEP export + MasterHull OCC panel STEP."""
    pytest.importorskip("OCC.Core.BRepPrimAPI", reason="pythonocc-core required")
    from kenforma.export import export_step

    verts, faces, creases = _cybercar_half_cage()
    part = Part(
        name="cybercar_occ",
        units=UnitSystem("mm", "degree"),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    part.subd_hull(
        verts,
        faces,
        edge_creases=creases,
        subdivisions=1,
        symmetry_plane="XZ",
        to_brep=True,
        name="CyberCarHull",
    )
    subd_step = tmp_path / "cybercar_subd.step"
    exp = export_step(part, str(subd_step))
    assert exp.success is True
    assert subd_step.is_file() and subd_step.stat().st_size > 500

    stl_path = tmp_path / "hull_occ.stl"
    _box_mesh_stl(stl_path)
    hull = MasterHull.from_mesh(stl_path).align_to_frame(wheelbase_x=(700.0, 3600.0), track_y=1900.0, floor_z=0.0)
    panels = hull.split_panels(shutline_gap=3.0 * mm, hem_return=8.0 * mm)
    fit = panels.fit_manufacturable(thickness=1.2 * mm, max_deviation_mm=1.5, build_occ=True)
    assert fit.max_deviation_mm <= 1.5
    panel_step = panels.export_step(tmp_path / "cybercar_panels.step")
    assert panel_step.is_file() and panel_step.stat().st_size > 500
