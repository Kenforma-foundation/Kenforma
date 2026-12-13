"""End-to-end Issue #75 v0.5 regression test: SubDCage, shaded interior-edge diff, MasterHull GLB.

Exercises all 3 Issue #75 Acceptance Criteria together:
1. SubDCage (`inset_faces` + `extrude_faces` + `tag_faces`) -> `Part.subd_hull(cage=..., symmetry_plane='XZ', to_brep=True)`
   -> multi-material `.glb` + watertight named-face-group OCC STEP.
2. `kenforma render --overlay --mode shaded_edges --include-interior-edges` and
   `Part.compare_silhouette(..., mode='shaded_edges', include_interior_edges=True)`
   penalizing a featureless wedge vs. a recessed-nose hull + `tight_crop_reference=True` on padded RGBA.
3. `MasterHull.from_mesh(..., yup_to_zup=True).split_panels(...)` + `panels.export_glb()`
   + `kenforma reverse-engineer --yup-to-zup --export-glb --json` + MCP v35 v0.5 parameters.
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
from kenforma.geometry.subd_cage import SubDCage
from kenforma.gpu.silhouette_diff import render_part_views
from kenforma.mcp.server import TOOL_NAMES, KenformaMCPServer
from kenforma.part import Material, Part
from kenforma.runner import main as cli_main
from kenforma.sheet_metal.from_hull import MasterHull
from kenforma.units import UnitSystem, mm


def _build_recessed_cage() -> SubDCage:
    """Right-half (y >= 0) SubDCage with inset+extruded recessed nose grille & tagged windshield."""
    cage = SubDCage.from_box(4200.0, 920.0, 1300.0, origin_mm=(0.0, 0.0, 0.0), tag="body_paint")
    # Face 4 is x=0 nose face on from_box; inset & extrude inward to form recessed grille pocket
    cage = cage.inset_faces([4], distance_mm=180.0, tag="grille_bezel")
    grille_faces = cage.faces_with_tag("grille_bezel")
    cage = cage.extrude_faces(grille_faces, offset_vec_mm=[160.0, 0.0, 0.0], crease=1.0, tag="grille_recess")
    cage = cage.tag_faces([1], material_tag="glass_windshield")
    return cage


def _write_yup_stl(path: Path, lx: float = 4200.0, ly_up: float = 1350.0, lz_width: float = 1850.0) -> tuple[np.ndarray, np.ndarray]:
    """Write a Y-up binary STL box (glTF/OBJ convention) to test `--yup-to-zup`."""
    verts = np.array(
        [
            [0.0, 0.0, -lz_width / 2.0],
            [lx, 0.0, -lz_width / 2.0],
            [lx, 0.0, lz_width / 2.0],
            [0.0, 0.0, lz_width / 2.0],
            [0.0, ly_up, -lz_width / 2.0],
            [lx, ly_up, -lz_width / 2.0],
            [lx, ly_up, lz_width / 2.0],
            [0.0, ly_up, lz_width / 2.0],
        ],
        dtype=np.float64,
    )
    tris = np.array(
        [
            [0, 1, 2], [0, 2, 3],
            [4, 6, 5], [4, 7, 6],
            [0, 5, 1], [0, 4, 5],
            [2, 7, 3], [2, 6, 7],
            [1, 6, 2], [1, 5, 6],
            [3, 4, 0], [3, 7, 4],
        ],
        dtype=np.int32,
    )
    buf = bytearray(80 + 4)
    buf[0:12] = b"KENFORMA_YUP"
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


def test_issue75_ac1_ac2_ac3_plain_tier(tmp_path: Path) -> None:
    """Plain-tier E2E covering SubDCage GLB, shaded_edges/tight-crop diff, and MasterHull GLB."""
    # AC1: SubDCage -> Part.subd_hull(cage=...) -> multi-material GLB
    cage = _build_recessed_cage()
    recessed_part = Part(
        name="cybercar_recessed",
        units=UnitSystem("mm", "degree"),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    recessed_part.subd_hull(cage=cage, subdivisions=1, symmetry_plane="XZ", to_brep=False, name="RecessedHull")
    glb_out = tmp_path / "cybercar_recessed.glb"
    recessed_part.export_glb(glb_out)
    assert glb_out.is_file() and glb_out.read_bytes()[:4] == b"glTF"

    # AC2: Shaded interior-edge diff + tight-crop RGBA reference alignment
    wedge_cage = SubDCage.from_box(4200.0, 920.0, 1300.0, origin_mm=(0.0, 0.0, 0.0), tag="body_paint")
    wedge_part = Part(
        name="cybercar_wedge",
        units=UnitSystem("mm", "degree"),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    wedge_part.subd_hull(cage=wedge_cage, subdivisions=1, symmetry_plane="XZ", to_brep=False, name="WedgeHull")

    ref_rgb = render_part_views(recessed_part, views=("front_34",), use_occ=False)["front_34"].rgb
    self_rep = recessed_part.compare_silhouette(
        ref_rgb,
        camera="front_34",
        mode="shaded_edges",
        include_interior_edges=True,
        tight_crop_reference=True,
        use_occ=False,
    )
    wedge_rep = wedge_part.compare_silhouette(
        ref_rgb,
        camera="front_34",
        mode="shaded_edges",
        include_interior_edges=True,
        tight_crop_reference=True,
        use_occ=False,
    )
    assert self_rep.iou >= 0.99
    assert wedge_rep.iou > 0.85
    assert self_rep.composite_score >= wedge_rep.composite_score

    # Asymmetrically padded RGBA reference -> tight_crop_reference recovers alignment
    h, w, _ = ref_rgb.shape
    padded = np.zeros((h + 240, w + 320, 4), dtype=np.uint8)
    padded[10 : 10 + h, 10 : 10 + w, :3] = ref_rgb
    fg_mask = np.any(ref_rgb < 250, axis=-1)
    padded[10 : 10 + h, 10 : 10 + w, 3] = np.where(fg_mask, 255, 0).astype(np.uint8)
    crop_rep = recessed_part.compare_silhouette(
        padded,
        camera="front_34",
        mode="silhouette",
        tight_crop_reference=True,
        use_occ=False,
    )
    nocrop_rep = recessed_part.compare_silhouette(
        padded,
        camera="front_34",
        mode="silhouette",
        tight_crop_reference=False,
        use_occ=False,
    )
    assert crop_rep.iou > nocrop_rep.iou + 0.25

    # CLI `kenforma render --mode shaded_edges --include-interior-edges`
    kf_file = tmp_path / "wedge.kenforma"
    kf_file.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, mm\n"
        "part = Part(name='wedge', units=UnitSystem('mm', 'degree'), material=Material.aluminum(), registry=ColorRegistry())\n"
        "@part.sketch(part.XY_plane)\n"
        "def s(sk):\n"
        "    sk.polyline([(0*mm,0*mm),(4200*mm,0*mm),(4200*mm,1840*mm),(0*mm,1840*mm)], name='b')\n"
        "    return sk\n"
        "part.extrude(s, depth=1300*mm, name='Body')\n",
        encoding="utf-8",
    )
    ref_png = tmp_path / "ref.png"
    rc_r, out_r = _run_cli(["render", str(kf_file), "--views", "front_34", "--out", str(ref_png)])
    assert rc_r == 0, out_r
    diff_png = tmp_path / "shaded_diff.png"
    rc_d, out_d = _run_cli([
        "render",
        str(kf_file),
        "--views",
        "front_34",
        "--overlay",
        str(ref_png),
        "--mode",
        "shaded_edges",
        "--include-interior-edges",
        "--out",
        str(diff_png),
    ])
    assert rc_d == 0, out_d
    d_json = json.loads(out_d)
    assert d_json["mode"] == "shaded_edges"
    assert d_json["include_interior_edges"] is True
    assert diff_png.is_file() and diff_png.read_bytes().startswith(b"\x89PNG")

    # AC3: MasterHull yup_to_zup + split_panels + panels.export_glb + CLI `--yup-to-zup --export-glb`
    stl_path = tmp_path / "yup_hull.stl"
    _write_yup_stl(stl_path)
    hull = MasterHull.from_mesh(stl_path, yup_to_zup=True)
    panels = hull.split_panels(shutline_gap=3.0 * mm, hem_return=8.0 * mm)
    direct_glb = panels.export_glb(tmp_path / "direct_panels.glb")
    assert direct_glb.is_file() and direct_glb.read_bytes()[:4] == b"glTF"

    re_dir = tmp_path / "re_v05"
    rc_re, out_re = _run_cli([
        "reverse-engineer",
        str(stl_path),
        "--out",
        str(re_dir),
        "--yup-to-zup",
        "--export-glb",
        "--json",
    ])
    assert rc_re == 0, out_re
    re_data = json.loads(out_re)
    assert re_data["ok"] is True
    assert re_data["glb_path"] is not None
    glb_cli = Path(re_data["glb_path"])
    assert glb_cli.is_file() and glb_cli.read_bytes()[:4] == b"glTF"


def test_mcp_v35_issue75_v05_parameters(tmp_path: Path) -> None:
    """Verify MCP v35 v0.5 parameters (mode, include_interior_edges, yup_to_zup, export_glb, cage_ops)."""
    assert len(TOOL_NAMES) == 209
    srv = KenformaMCPServer(workspace=tmp_path, allow_occ=False)

    verts, tris = _write_yup_stl(tmp_path / "mcp_yup.stl")
    r1 = srv.handle_request({
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": "kenforma_reverse_engineer_hull",
            "arguments": {
                "vertices": verts.tolist(),
                "faces": tris.tolist(),
                "yup_to_zup": True,
                "export_glb": True,
            },
        },
    })
    d1 = json.loads(r1["result"]["content"][0]["text"])
    assert d1["ok"] is True and d1["yup_to_zup"] is True and d1["glb_bytes"] > 100

    r2 = srv.handle_request({
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {
            "name": "kenforma_compare_silhouette_overlay",
            "arguments": {
                "view": "front_34",
                "mode": "shaded_edges",
                "include_interior_edges": True,
                "tight_crop_reference": True,
            },
        },
    })
    d2 = json.loads(r2["result"]["content"][0]["text"])
    assert d2["ok"] is True and d2["mode"] == "shaded_edges" and d2["composite_score"] > 0.8

    box = SubDCage.from_box(4000.0, 900.0, 1300.0)
    r3 = srv.handle_request({
        "jsonrpc": "2.0",
        "id": 3,
        "method": "tools/call",
        "params": {
            "name": "kenforma_build_subd_crease_hull",
            "arguments": {
                "vertices": (box.vertices_m * 1000.0).tolist(),
                "faces": [list(f) for f in box.faces],
                "cage_ops": [
                    {"op": "inset_faces", "face_ids": [4], "distance_mm": 150.0, "tag": "grille"},
                    {"op": "tag_faces", "face_ids": [1], "material_tag": "glass_windshield"},
                ],
                "subdivisions": 1,
                "symmetry_plane": "XZ",
            },
        },
    })
    d3 = json.loads(r3["result"]["content"][0]["text"])
    assert d3["ok"] is True and d3["watertight"] is True
    assert d3["face_tag_counts"].get("glass_windshield", 0) >= 1


@pytest.mark.occ
def test_issue75_occ_subdcage_step_export(tmp_path: Path) -> None:
    """OCC-tier E2E: SubDCage -> Part.subd_hull(cage=..., to_brep=True) -> watertight STEP export."""
    pytest.importorskip("OCC.Core.BRepPrimAPI", reason="pythonocc-core required")
    from kenforma.export import export_step

    cage = _build_recessed_cage()
    part = Part(
        name="cybercar_v05_occ",
        units=UnitSystem("mm", "degree"),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    part.subd_hull(cage=cage, subdivisions=1, symmetry_plane="XZ", to_brep=True, name="RecessedHull")
    step_path = tmp_path / "cybercar_v05.step"
    exp = export_step(part, str(step_path))
    assert exp.success is True
    assert step_path.is_file() and step_path.stat().st_size > 1000
