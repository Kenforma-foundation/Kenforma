"""
spikes/drawings/probe_bracket_topology.py
==========================================
Deeper inspection of bracket's OCC topology. The V1 match spike showed
ZERO cylindrical faces on bracket despite four through-cut circular
holes. This script probes harder: face counts, edge counts, per-face
edge details, raw OCC GeomAbs values.

Hypotheses to distinguish:
  H_TESS: BRepBuilderAPI_MakeEdge(gp_Circ) returned a polyline approximation
          (would show 32-ish straight edges per "circle")
  H_FUSE: BRepAlgoAPI_Cut on the cylinder produced planar faces somehow
  H_TYPE: The faces ARE cylinders but BRepAdaptor_Surface.GetType() is wrong
          (unlikely in pythonocc 7.9.3 but possible)
  H_SEW:  The boolean operation tessellated the curved surfaces during sewing

For each OCC face, dump:
  - GeomAbs surface type as an integer
  - Surface type by name
  - For each edge on the face, GeomAbs curve type
  - Edge count, vertex count
  - Bounding box

For the bracket specifically, if any face has many short straight edges
in a circular pattern, that's H_TESS. If the geometry was once curved
but the surface is somehow planar, that's H_FUSE or H_TYPE.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))


def _surface_type_name(kind_int: int) -> str:
    """Map GeomAbs surface enum to name."""
    names = ['Plane', 'Cylinder', 'Cone', 'Sphere', 'Torus',
             'BezierSurface', 'BSplineSurface', 'SurfaceOfRevolution',
             'SurfaceOfExtrusion', 'OffsetSurface', 'OtherSurface']
    return names[kind_int] if 0 <= kind_int < len(names) else f'?({kind_int})'


def _curve_type_name(kind_int: int) -> str:
    """Map GeomAbs curve enum to name."""
    names = ['Line', 'Circle', 'Ellipse', 'Hyperbola', 'Parabola',
             'BezierCurve', 'BSplineCurve', 'OffsetCurve', 'OtherCurve']
    return names[kind_int] if 0 <= kind_int < len(names) else f'?({kind_int})'


def probe_bracket():
    from kenforma.units import execute_kenforma_source
    from kenforma.export.step import FeatureEvaluator
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface, BRepAdaptor_Curve
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_EDGE, TopAbs_VERTEX
    from OCC.Core.TopoDS import topods
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    print("=" * 76)
    print("BRACKET TOPOLOGY DEEP PROBE")
    print("=" * 76)

    src = (REPO_ROOT / 'examples' / 'bracket.kenforma').read_text()
    ns = execute_kenforma_source(src)
    part = ns['part']

    compound, _ = FeatureEvaluator(part).evaluate()

    # Top-level face enumeration
    face_explorer = TopExp_Explorer(compound, TopAbs_FACE)
    faces = []
    while face_explorer.More():
        faces.append(topods.Face(face_explorer.Current()))
        face_explorer.Next()
    print(f"\nTotal faces: {len(faces)}")

    for i, face in enumerate(faces):
        # Surface kind
        surf = BRepAdaptor_Surface(face)
        kind = surf.GetType()
        kname = _surface_type_name(kind)

        # Bbox
        bnd = Bnd_Box()
        brepbndlib.Add(face, bnd)
        if not bnd.IsVoid():
            x0, y0, z0, x1, y1, z1 = bnd.Get()
            bbox = f'({x0:+.1f}, {y0:+.1f}, {z0:+.1f}) -> ({x1:+.1f}, {y1:+.1f}, {z1:+.1f})'
        else:
            bbox = 'void'

        # Edges + vertices on this face
        edge_explorer = TopExp_Explorer(face, TopAbs_EDGE)
        edge_kinds = []
        n_edges = 0
        while edge_explorer.More():
            edge = topods.Edge(edge_explorer.Current())
            try:
                curve = BRepAdaptor_Curve(edge)
                ckind = curve.GetType()
                edge_kinds.append(_curve_type_name(ckind))
            except Exception:
                edge_kinds.append('?')
            n_edges += 1
            edge_explorer.Next()

        vert_explorer = TopExp_Explorer(face, TopAbs_VERTEX)
        n_verts = 0
        while vert_explorer.More():
            n_verts += 1
            vert_explorer.Next()

        # Tally edge kinds
        from collections import Counter
        edge_counter = Counter(edge_kinds)
        edge_summary = ', '.join(f'{count}x{name}' for name, count in edge_counter.most_common())

        print(f"\n[{i:2d}] {kname:<12} bbox={bbox}")
        print(f"     edges: {n_edges}, verts: {n_verts}, kinds: {edge_summary}")

    print()
    print("=" * 76)
    print("DIAGNOSIS HINTS")
    print("=" * 76)

    # Look for circular edges. If they exist on planar faces but no
    # cylinder face exists, that's a topology surprise.
    has_circular_edges = False
    has_cylinder_face = False
    for face in faces:
        kind = BRepAdaptor_Surface(face).GetType()
        if kind == 1:  # Cylinder
            has_cylinder_face = True
        edge_explorer = TopExp_Explorer(face, TopAbs_EDGE)
        while edge_explorer.More():
            edge = topods.Edge(edge_explorer.Current())
            try:
                ckind = BRepAdaptor_Curve(edge).GetType()
                if ckind == 1:  # Circle
                    has_circular_edges = True
                    break
            except Exception:
                pass
            edge_explorer.Next()
        if has_circular_edges:
            break

    print(f"\n  circular EDGES present in topology: {has_circular_edges}")
    print(f"  cylindrical FACES present:           {has_cylinder_face}")

    if has_circular_edges and not has_cylinder_face:
        print("\n  CIRCULAR EDGES BUT NO CYLINDRICAL FACES.")
        print("  The hole walls are missing. Possible explanations:")
        print("    1. The cut tool extends past Boss1's z range, so the cut")
        print("       wall faces are 'invisible' from the outside (correctly")
        print("       removed by the boolean) — but then OCC should still")
        print("       have cylindrical faces bounding the through-holes.")
        print("    2. The compound contains only the OUTER boundary faces")
        print("       and the holes are 'punched' but topologically the")
        print("       resulting solid is being represented without the wall")
        print("       faces. That's geometrically impossible — there must")
        print("       be walls.")
        print("    3. The compound is structured as multiple shells or")
        print("       solids and TopExp_Explorer(FACE) is only walking one.")
        print()
        print("  Possible next step: explore the compound's SHELL or SOLID")
        print("  hierarchy instead of just faces, see if there's nested")
        print("  structure.")
    elif not has_circular_edges and not has_cylinder_face:
        print("\n  NEITHER CIRCULAR EDGES NOR CYLINDRICAL FACES.")
        print("  The hole geometry has been completely tessellated to lines")
        print("  somewhere. The cut tool is being approximated as a polygonal")
        print("  prism rather than a circular one. Most likely H_TESS:")
        print("  BRepBuilderAPI_MakeEdge(gp_Circ) was somehow turned into")
        print("  a polyline before reaching the prism builder.")
    elif has_cylinder_face:
        print("\n  Cylinder faces exist. The V1 spike was wrong — re-check it.")


def main():
    try:
        probe_bracket()
    except Exception as e:
        print(f"!! failed: {type(e).__name__}: {e}")
        import traceback
        traceback.print_exc()
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
