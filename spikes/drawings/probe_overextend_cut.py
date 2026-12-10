"""
spikes/drawings/probe_overextend_cut.py
========================================
Test the hypothesis: bracket's missing cylindrical walls are caused
by the cut tool being EXACTLY coplanar with the host at top and
bottom. Standard CAD fix is to over-extend the cut tool slightly so
its caps don't coincide with the host's outer faces.

We build a minimal bracket-like part programmatically, with the cut
tool extended by 0.1 mm above and below the host, then check whether
cylindrical faces appear in the result.

If cylinders appear: the fix is well-targeted. We patch _extrude (or
_cut) to over-extend cut tools as a hint to BRepAlgoAPI_Cut.

If cylinders don't appear: it's a different / deeper bug.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))


def test_overextend():
    from OCC.Core.gp import gp_Pnt, gp_Vec, gp_Ax2, gp_Dir, gp_Circ
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
    )
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopoDS import topods

    # Bracket dimensions in mm
    W, H, T = 152.4, 101.6, 6.35
    hole_x, hole_y, hole_r = 19.05, 19.05, 4.7625

    def build_host():
        # Rectangle at z=0, extruded to z=T
        poly = BRepBuilderAPI_MakePolygon()
        poly.Add(gp_Pnt(0, 0, 0))
        poly.Add(gp_Pnt(W, 0, 0))
        poly.Add(gp_Pnt(W, H, 0))
        poly.Add(gp_Pnt(0, H, 0))
        poly.Close()
        face = BRepBuilderAPI_MakeFace(poly.Wire()).Face()
        prism = BRepPrimAPI_MakePrism(face, gp_Vec(0, 0, T))
        return prism.Shape()

    def build_cyl_tool(z_start, z_end):
        ax = gp_Ax2(gp_Pnt(hole_x, hole_y, z_start), gp_Dir(0, 0, 1))
        circ = gp_Circ(ax, hole_r)
        edge = BRepBuilderAPI_MakeEdge(circ).Edge()
        wire = BRepBuilderAPI_MakeWire(edge).Wire()
        face = BRepBuilderAPI_MakeFace(wire).Face()
        prism = BRepPrimAPI_MakePrism(face, gp_Vec(0, 0, z_end - z_start))
        return prism.Shape()

    def count_face_kinds(shape):
        from collections import Counter
        names = ['Plane', 'Cylinder', 'Cone', 'Sphere', 'Torus']
        kinds = []
        exp = TopExp_Explorer(shape, TopAbs_FACE)
        while exp.More():
            f = topods.Face(exp.Current())
            k = BRepAdaptor_Surface(f).GetType()
            kinds.append(names[k] if 0 <= k < len(names) else f'kind_{k}')
            exp.Next()
        return Counter(kinds)

    print("=" * 60)
    print("Over-extended cut tool test")
    print("=" * 60)

    # ── Case 1: exact through-cut (current bracket behavior) ──
    host = build_host()
    tool_exact = build_cyl_tool(0.0, T)
    op = BRepAlgoAPI_Cut(host, tool_exact)
    op.Build()
    result_exact = op.Shape()
    kinds_exact = count_face_kinds(result_exact)
    print(f"\nCase 1: cut tool from z=0 to z={T} (exact match):")
    print(f"  faces: {sum(kinds_exact.values())}  {dict(kinds_exact)}")

    # ── Case 2: over-extend by 0.001 mm ──
    eps = 0.001
    host = build_host()
    tool_eps = build_cyl_tool(-eps, T + eps)
    op = BRepAlgoAPI_Cut(host, tool_eps)
    op.Build()
    result_eps = op.Shape()
    kinds_eps = count_face_kinds(result_eps)
    print(f"\nCase 2: cut tool from z={-eps} to z={T + eps} ('eps' over-extend):")
    print(f"  faces: {sum(kinds_eps.values())}  {dict(kinds_eps)}")

    # ── Case 3: over-extend by 0.1 mm ──
    big_eps = 0.1
    host = build_host()
    tool_big = build_cyl_tool(-big_eps, T + big_eps)
    op = BRepAlgoAPI_Cut(host, tool_big)
    op.Build()
    result_big = op.Shape()
    kinds_big = count_face_kinds(result_big)
    print(f"\nCase 3: cut tool from z={-big_eps} to z={T + big_eps} ('big' over-extend):")
    print(f"  faces: {sum(kinds_big.values())}  {dict(kinds_big)}")

    # ── Verdict ──
    print()
    print("=" * 60)
    print("VERDICT")
    print("=" * 60)
    if kinds_exact.get('Cylinder', 0) > 0:
        print("Cylinders ALREADY exist with exact cut — V1 spike was wrong somehow.")
    elif kinds_eps.get('Cylinder', 0) > 0 or kinds_big.get('Cylinder', 0) > 0:
        print("Over-extending the cut tool DOES produce cylindrical wall faces.")
        print("Standard CAD trick works. Fix: extend cut_extrude tools by a")
        print("small epsilon in _extrude() before the boolean.")
        print()
        if kinds_eps.get('Cylinder', 0) > 0:
            print(f"  eps={eps}mm:    {kinds_eps.get('Cylinder', 0)} cylinder face(s)")
        if kinds_big.get('Cylinder', 0) > 0:
            print(f"  eps={big_eps}mm:   {kinds_big.get('Cylinder', 0)} cylinder face(s)")
    else:
        print("Over-extending didn't help. The bug is deeper than coplanar")
        print("face fusion. Possible: gp_Circ tessellation, MakePrism bug,")
        print("or BRepAlgoAPI_Cut tolerance settings.")


def main():
    try:
        test_overextend()
    except Exception as e:
        print(f"!! failed: {type(e).__name__}: {e}")
        import traceback
        traceback.print_exc()
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
