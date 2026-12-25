"""Regression tests for Issue #99: Part.export_glb() tessellates live OCC B-Rep."""
from __future__ import annotations

import json
import math
from pathlib import Path
import struct

import pytest

from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _parse_glb_mesh_stats(glb_bytes: bytes) -> tuple[int, int, list[float], list[float]]:
    """Parse a GLB 2.0 binary and return (total_verts, total_tris, bbox_min, bbox_max)."""
    magic, version, length = struct.unpack_from("<4sII", glb_bytes, 0)
    assert magic == b"glTF"
    assert version == 2
    assert length == len(glb_bytes)

    chunk_len, chunk_type = struct.unpack_from("<I4s", glb_bytes, 12)
    assert chunk_type == b"JSON"
    gltf = json.loads(glb_bytes[20 : 20 + chunk_len].decode("utf-8"))

    accessors = gltf["accessors"]
    total_verts = 0
    total_tris = 0
    lo = [math.inf, math.inf, math.inf]
    hi = [-math.inf, -math.inf, -math.inf]
    for mesh in gltf["meshes"]:
        for prim in mesh["primitives"]:
            pos_acc = accessors[prim["attributes"]["POSITION"]]
            total_verts += int(pos_acc["count"])
            for axis in range(3):
                lo[axis] = min(lo[axis], float(pos_acc["min"][axis]))
                hi[axis] = max(hi[axis], float(pos_acc["max"][axis]))
            idx_acc = accessors[prim["indices"]]
            total_tris += int(idx_acc["count"]) // 3
    return total_verts, total_tris, lo, hi


def _build_machined_upright(*, include_cuts: bool = True) -> Part:
    """Machined billet upright: symmetric [-65..65, -145..145, -38..38] + bore, bolts & pocket."""
    part = Part(
        name="billet_upright",
        units=UnitSystem("mm", "degree"),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def billet_sk(sk):
        sk.polyline(
            [
                (-65.0 * mm, -145.0 * mm),
                (65.0 * mm, -145.0 * mm),
                (65.0 * mm, 145.0 * mm),
                (-65.0 * mm, 145.0 * mm),
            ],
            name="billet",
        )
        return sk

    part.extrude(billet_sk, depth=76.0 * mm, symmetric=True, name="BilletBody")

    if include_cuts:
        @part.sketch(part.XY_plane)
        def hub_bore_sk(sk):
            sk.circle(sk.point(0.0 * mm, 0.0 * mm), 34.0 * mm, name="hub_bore")
            return sk

        part.cut_extrude(hub_bore_sk, depth=90.0 * mm, symmetric=True, name="HubBore")

        for idx, ang_deg in enumerate((45.0, 135.0, 225.0, 315.0)):
            rad = math.radians(ang_deg)
            bx = 57.15 * math.cos(rad)
            by = 57.15 * math.sin(rad)

            @part.sketch(part.XY_plane, name=f"HubBoltSk_{idx}")
            def _bolt_sk(sk, _bx=bx, _by=by):
                sk.circle(sk.point(_bx * mm, _by * mm), 6.5 * mm, name="bolt")
                return sk

            part.cut_extrude(_bolt_sk, depth=90.0 * mm, symmetric=True, name=f"HubBolt_{idx}")

        @part.sketch(part.offset_plane(part.XY_plane, -38.0 * mm))
        def lower_pkt_sk(sk):
            sk.polyline(
                [
                    (-40.0 * mm, -125.0 * mm),
                    (40.0 * mm, -125.0 * mm),
                    (40.0 * mm, -80.0 * mm),
                    (-40.0 * mm, -80.0 * mm),
                ],
                name="lower_pkt",
            )
            return sk

        part.cut_extrude(lower_pkt_sk, depth=24.0 * mm, name="LowerPocket")

    return part


@pytest.mark.occ
def test_export_glb_tessellates_machined_occ_brep_with_exact_bounds(tmp_path: Path):
    """Issue #99: machined extrude+cut_extrude part exports full OCC B-Rep mesh, not 8-vert bbox."""
    pytest.importorskip("OCC.Core.BRepPrimAPI", reason="pythonocc-core required")

    uncut = _build_machined_upright(include_cuts=False)
    machined = _build_machined_upright(include_cuts=True)

    uncut_glb = tmp_path / "uncut.glb"
    machined_glb = tmp_path / "machined.glb"
    uncut_res = uncut.export_glb(uncut_glb)
    machined_res = machined.export_glb(machined_glb)

    assert uncut_glb.exists() and machined_glb.exists()
    n_verts, n_tris, lo, hi = _parse_glb_mesh_stats(machined_res.glb_bytes)

    # Must be a rich tessellated B-Rep with bores & pockets, NOT an 8-vertex / 12-triangle bbox
    assert n_verts > 150
    assert n_tris > 150
    assert len(machined_res.glb_bytes) > 5_000
    assert len(machined_res.glb_bytes) > len(uncut_res.glb_bytes)

    # Exact glTF 2.0 metres Y-up bounds: CAD [-65..65, -145..145, -38..38] mm
    # maps via (x, y, z) -> (x, z, -y) * 0.001 to [-0.065, -0.038, -0.145] .. [0.065, 0.038, 0.145] m
    assert lo == pytest.approx([-0.065, -0.038, -0.145], abs=0.0002)
    assert hi == pytest.approx([0.065, 0.038, 0.145], abs=0.0002)


def test_export_glb_pure_python_fallback_when_use_occ_false(tmp_path: Path):
    """Pure-Python fallback (use_occ=False) still produces a valid GLB 2.0 asset."""
    part = _build_machined_upright(include_cuts=False)
    out_glb = tmp_path / "fallback.glb"
    res = part.export_glb(out_glb, use_occ=False)
    assert out_glb.exists()
    n_verts, n_tris, _lo, _hi = _parse_glb_mesh_stats(res.glb_bytes)
    assert n_verts >= 8
    assert n_tris >= 12
