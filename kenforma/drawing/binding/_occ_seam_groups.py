"""Seam-split face grouping helper (extracted from occ_attrs)."""

from __future__ import annotations

from kenforma.drawing.binding._occ_surface_identity import _surface_identity_key
from kenforma.drawing.binding.occ_attrs import occ_face_attrs


def seam_split_groups(occ_faces: list) -> list:
    """Group the faces that a boolean split along a periodic seam.

    A cylinder is one OCC face with a seam edge at u = 0 ≡ 2π. Cut a
    keyway into it and the seam is no longer interior: OCC hands back
    **two** faces on the same infinite cylinder, and the registry's one
    name for the bore (``FlangeBody.lateral_inner``) then has two
    candidates whose attributes are identical to the last digit. The
    matcher rejects both — not because it cannot see them, but because
    its gap test correctly reports that it cannot choose. There is
    nothing to choose: the name means the whole bore.

    Two faces belong to one group when

      1. their attrs describe the **same underlying surface** — same
         kind, same axis, same radius or apex and half-angle; and
      2. they **share a topologically identical edge** (``IsSame``,
         not a coincident copy); and
      3. that shared edge is a **straight line parallel to the axis** —
         a generatrix, which is what a circumferential split leaves
         behind.

    All three are needed, and the third is what makes the rule safe.
    Condition 1 alone would swallow spur_gear's 24 tooth-gap arcs,
    which sit on one cylinder at one axial band and differ only in u.
    Condition 2 rules those out — tooth material separates them, so no
    two of them touch. Condition 3 rules out an *axial* split, where
    two coaxial bands of equal radius meet along a circle: oring_piston
    has three such bands with grooves between them, and they are three
    features with three names, not one surface in three pieces.

    Restricted on purpose to faces that have an identity key from
    ``_surface_identity_key`` (see its docstring for the kinds) **and**
    an axis. Condition 3 needs the axis: a face with a key but no axis
    (a ruled loft's hyperbolic-paraboloid side, #4217) has no
    generatrix, so it is never grouped. Planes and general
    B-spline/Bezier surfaces, lofts and pipes get no key at all. Two
    coplanar faces that a boolean left sharing an edge are a different
    phenomenon, and are left alone rather than folded in on the
    strength of an analogy.

    Parameters
    ----------
    occ_faces
        The ``TopoDS_Face`` objects, in the order the caller will pass
        them to ``assign_matches``.

    Returns
    -------
    list
        Groups of **indices into** ``occ_faces``, each of length ≥ 2,
        in ascending order. Faces in no group are simply absent — a
        caller can treat any index it does not find as its own group of
        one.
    """
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.GeomAbs import GeomAbs_Line
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    from kenforma.drawing.autodim._catalog import AXIS_PARALLEL_DOT

    attrs = [occ_face_attrs(f) for f in occ_faces]

    # Bucket by underlying surface first, so the pairwise topology walk
    # below only ever runs inside a handful of candidates.
    buckets: dict = {}
    for i, a in enumerate(attrs):
        key = _surface_identity_key(a)
        # A ruled loft's twisted sides come back as hyperbolic
        # paraboloids: an identity key, but no axis. A vane cut by a
        # hub leaves pieces with one key, and the generatrix test
        # below then raised KeyError: 'axis' for every later fillet
        # (#4217). No axis means no generatrix, so leave them out.
        if key is not None and a.get('axis'):
            buckets.setdefault(key, []).append(i)

    def face_edges(index: int) -> list:
        out = []
        explorer = TopExp_Explorer(occ_faces[index], TopAbs_EDGE)
        while explorer.More():
            out.append(topods.Edge(explorer.Current()))
            explorer.Next()
        return out

    def is_generatrix(edge, axis: tuple) -> bool:
        curve = BRepAdaptor_Curve(edge)
        if curve.GetType() != GeomAbs_Line:
            return False
        d = curve.Line().Direction()
        dot = abs(d.X() * axis[0] + d.Y() * axis[1] + d.Z() * axis[2])
        return dot >= AXIS_PARALLEL_DOT

    parent = list(range(len(occ_faces)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(x: int, y: int) -> None:
        rx, ry = find(x), find(y)
        if rx != ry:
            parent[max(rx, ry)] = min(rx, ry)

    for members in buckets.values():
        if len(members) < 2:
            continue
        edges = {i: face_edges(i) for i in members}
        for a_pos in range(len(members)):
            for b_pos in range(a_pos + 1, len(members)):
                i, j = members[a_pos], members[b_pos]
                axis = attrs[i]['axis']
                if any(ea.IsSame(eb) and is_generatrix(ea, axis)
                       for ea in edges[i] for eb in edges[j]):
                    union(i, j)

    grouped: dict = {}
    for i in range(len(occ_faces)):
        if _surface_identity_key(attrs[i]) is None:
            continue
        grouped.setdefault(find(i), []).append(i)
    return [tuple(sorted(m)) for m in grouped.values() if len(m) > 1]
