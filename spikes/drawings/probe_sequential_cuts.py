"""
spikes/drawings/probe_sequential_cuts.py
=========================================
Continuing the bracket topology investigation. probe_overextend_cut.py
established that ONE through-cut produces a clean cylindrical wall.
But the real bracket has FOUR holes and zero cylinders.

Hypothesis: pattern_linear performs 3 sequential cuts on top of the
Cut1 result. Each sequential cut adds topological complexity, and at
some point OCC drops the cylindrical walls.

This script reproduces the bracket EXACTLY through programmatic OCC
calls (no kenforma layer) and reports the face-kind tally after each
cut. If cylinders drop somewhere in the sequence, we can pinpoint the
step. If they don't drop here but DO drop in kenforma's pipeline, the
bug is in kenforma's pattern_linear code (most likely
_translate_shape).
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))


def test_sequential_cuts():
    from OCC.Core.gp import gp_Pnt, gp_Vec, gp_Ax2, gp_Dir, gp_Circ, gp_Trsf
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_Transform,
    )
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopoDS import topods

    W, H, T = 152.4, 101.6, 6.35
    R = 4.7625
    HOLE_POSITIONS = [
        (19.05, 19.05),
        (57.15, 19.05),
        (95.25, 19.05),
        (133.35, 19.05),
    ]

    def build_host():
        poly = BRepBuilderAPI_MakePolygon()
        poly.Add(gp_Pnt(0, 0, 0))
        poly.Add(gp_Pnt(W, 0, 0))
        poly.Add(gp_Pnt(W, H, 0))
        poly.Add(gp_Pnt(0, H, 0))
        poly.Close()
        face = BRepBuilderAPI_MakeFace(poly.Wire()).Face()
        return BRepPrimAPI_MakePrism(face, gp_Vec(0, 0, T)).Shape()

    def build_cyl_tool_at(x, y):
        ax = gp_Ax2(gp_Pnt(x, y, 0), gp_Dir(0, 0, 1))
        circ = gp_Circ(ax, R)
        edge = BRepBuilderAPI_MakeEdge(circ).Edge()
        wire = BRepBuilderAPI_MakeWire(edge).Wire()
        face = BRepBuilderAPI_MakeFace(wire).Face()
        return BRepPrimAPI_MakePrism(face, gp_Vec(0, 0, T)).Shape()

    def build_cyl_seed():
        """The 'seed' tool at the first hole position. Mimics what
        FeatureEvaluator does — builds at the first location, then
        translates clones."""
        return build_cyl_tool_at(HOLE_POSITIONS[0][0], HOLE_POSITIONS[0][1])

    def translate_shape(shape, tx, ty, tz):
        trsf = gp_Trsf()
        trsf.SetTranslation(gp_Vec(tx, ty, tz))
        return BRepBuilderAPI_Transform(shape, trsf, False).Shape()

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

    # ── Case A: 4 cuts each with a fresh tool built at the target position ──
    print("=" * 60)
    print("Case A: 4 sequential cuts, each tool built at its position")
    print("=" * 60)
    solid = build_host()
    print(f"  initial: {dict(count_face_kinds(solid))}")
    for i, (x, y) in enumerate(HOLE_POSITIONS):
        tool = build_cyl_tool_at(x, y)
        op = BRepAlgoAPI_Cut(solid, tool)
        op.Build()
        solid = op.Shape()
        print(f"  after cut {i} at ({x}, {y}): {dict(count_face_kinds(solid))}")

    # ── Case B: 4 cuts, tools 1-3 are translated copies of the seed ──
    print()
    print("=" * 60)
    print("Case B: 4 sequential cuts, tools 1-3 are translated seeds")
    print("       (this is what pattern_linear does)")
    print("=" * 60)
    solid = build_host()
    seed = build_cyl_seed()
    print(f"  initial: {dict(count_face_kinds(solid))}")
    # cut 0: with the original seed
    op = BRepAlgoAPI_Cut(solid, seed)
    op.Build()
    solid = op.Shape()
    print(f"  after seed cut at ({HOLE_POSITIONS[0]}): {dict(count_face_kinds(solid))}")
    # cuts 1-3: translated clones of the seed
    for i in range(1, 4):
        tx = HOLE_POSITIONS[i][0] - HOLE_POSITIONS[0][0]
        ty = HOLE_POSITIONS[i][1] - HOLE_POSITIONS[0][1]
        clone = translate_shape(seed, tx, ty, 0)
        op = BRepAlgoAPI_Cut(solid, clone)
        op.Build()
        solid = op.Shape()
        print(f"  after pattern instance {i} at ({HOLE_POSITIONS[i]}): "
              f"{dict(count_face_kinds(solid))}")

    # ── Case C: same as B but with kenforma's actual evaluator ──
    print()
    print("=" * 60)
    print("Case C: run the real kenforma bracket through FeatureEvaluator")
    print("=" * 60)
    from kenforma.units import execute_kenforma_source
    from kenforma.export.step import FeatureEvaluator
    src = (REPO_ROOT / 'examples' / 'bracket.kenforma').read_text()
    ns = execute_kenforma_source(src)
    part = ns['part']
    compound, _ = FeatureEvaluator(part).evaluate()
    print(f"  bracket compound: {dict(count_face_kinds(compound))}")

    print()
    print("=" * 60)
    print("VERDICT")
    print("=" * 60)
    print("Compare the three cases:")
    print("  - All three match (6 planes + 4 cylinders): the fix to ")
    print("    FeatureEvaluator._extrude (honor params['direction']) works.")
    print("    Bracket has real cylindrical hole walls.")
    print("  - Case C shows 'Plane: 10' with no cylinders: the _extrude")
    print("    direction bug is back. Revert and investigate.")
    print("  - A and B differ: BRepBuilderAPI_Transform issue (was not")
    print("    the cause in the original investigation).")
    print("  - A=B but ≠ C: kenforma's pipeline drift between the boolean")
    print("    op and the compound. Look at _apply_pattern_linear or the")
    print("    compound construction.")


def main():
    try:
        test_sequential_cuts()
    except Exception as e:
        print(f"!! failed: {type(e).__name__}: {e}")
        import traceback
        traceback.print_exc()
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
