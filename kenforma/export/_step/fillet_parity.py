"""OCC builders for SolidWorks-parity fillet and vertex chamfer.

Called from ``FeatureEvaluator._rounding``. Face fillets reuse
``_build_rounding`` / ``MakeFillet``. Full-round replaces the
center face with a cylinder of radius half the side-to-side gap
(``MakeFillet`` refuses when that radius consumes the face).
Vertex chamfer cuts an outward-oriented tetrahedron off the corner.
"""

from __future__ import annotations

from kenforma.export._step.errors import FeatureBuildError
from kenforma.geometry.face import EDGE_KEY_PLACES
from kenforma.geometry.vertex import parse_vertex_identifier
from kenforma.part._fillet_parity import (
    CENTER_NOT_BETWEEN,
    CHAMFER_VOLUME_WRONG,
    CURVED_INCIDENT_EDGE,
    DISTANCE_EXCEEDS_EDGE,
    NON_ADJACENT_FACES,
    NONPOSITIVE_DISTANCES,
    RADIUS_TOO_LARGE,
    SIDES_NOT_PLANAR_PARALLEL,
    VERTEX_NOT_3_VALENT,
)

#: |n1·n2| must be this close to 1 for f1 ∥ f2.
_PARALLEL_DOT_TOL = 1e-6
#: Distance may not reach this close to the incident edge length.
_EDGE_LENGTH_TOL_MM = 1e-6
#: GProp noise floor for the vertex-chamfer removed-volume check.
_CHAMFER_VOLUME_TOL_MM3 = 1e-3


def build_full_round(evaluator, node, params, solid):
    """Fillet the two seams of ``center`` so its radius is half thickness."""
    f1_id = params.get('f1') or '?'
    center_id = params.get('center') or '?'
    f2_id = params.get('f2') or '?'
    named_1 = evaluator._rounding_target_face(node, 'fillet', f1_id)
    named_c = evaluator._rounding_target_face(node, 'fillet', center_id)
    named_2 = evaluator._rounding_target_face(node, 'fillet', f2_id)
    occ_1 = evaluator._matched_faces_on(solid, named_1, node, 'fillet')
    occ_c = evaluator._matched_faces_on(solid, named_c, node, 'fillet')
    occ_2 = evaluator._matched_faces_on(solid, named_2, node, 'fillet')

    edges_1c = _shared_edges(solid, occ_1, occ_c)
    edges_2c = _shared_edges(solid, occ_2, occ_c)
    edges_12 = _shared_edges(solid, occ_1, occ_2)
    if not edges_1c or not edges_2c or edges_12:
        raise FeatureBuildError(CENTER_NOT_BETWEEN)
    if not _faces_planar_and_parallel(occ_1, occ_2):
        raise FeatureBuildError(SIDES_NOT_PLANAR_PARALLEL)

    radius_mm = _face_set_distance_mm(occ_1, occ_2) / 2.0
    if not (radius_mm > 0.0):
        raise FeatureBuildError(CENTER_NOT_BETWEEN)
    return _full_round_cylinder(
        evaluator, node, solid, occ_c, edges_1c, edges_2c, radius_mm,
    )


def build_face_fillet(evaluator, node, params, solid):
    """Fillet every edge shared by the two face sets."""
    set1 = list(params.get('set1') or ())
    set2 = list(params.get('set2') or ())
    faces_1 = _match_face_ids(evaluator, node, solid, set1)
    faces_2 = _match_face_ids(evaluator, node, solid, set2)
    if set(id(face) for face in faces_1) & set(id(face) for face in faces_2):
        raise FeatureBuildError(NON_ADJACENT_FACES)
    edges = _shared_edges(solid, faces_1, faces_2)
    if not edges:
        raise FeatureBuildError(NON_ADJACENT_FACES)

    radius_si = float(params.get('radius_si') or 0.0)
    radius_mm = radius_si * 1000.0
    if radius_mm <= 0.0 or _radius_exceeds_faces(faces_1 + faces_2, radius_mm):
        raise FeatureBuildError(RADIUS_TOO_LARGE)

    occ_faces = list(faces_1) + list(faces_2)
    selector = params.get('selector') or (set1[0] if set1 else '?')
    try:
        return evaluator._build_rounding(
            node, 'fillet', selector, solid, edges, radius_mm,
            params=params, occ_faces=occ_faces,
        )
    except FeatureBuildError as exc:
        text = str(exc)
        if text == RADIUS_TOO_LARGE:
            raise
        if 'could not fillet' in text or 'refused to fillet' in text:
            raise FeatureBuildError(RADIUS_TOO_LARGE) from exc
        raise


def build_vertex_chamfer(evaluator, node, params, solid):
    """Cut a tetrahedron off a 3-valent vertex."""
    d1 = float(params.get('distance_si') or 0.0) * 1000.0
    d2 = float(params.get('distance2_si') or 0.0) * 1000.0
    d3 = float(params.get('distance3_si') or 0.0) * 1000.0
    if min(d1, d2, d3) <= 0.0:
        raise FeatureBuildError(NONPOSITIVE_DISTANCES)

    vertex = _resolve_vertex(evaluator, node, params, solid)
    edges = _incident_edges(solid, vertex)
    if len(edges) != 3:
        raise FeatureBuildError(VERTEX_NOT_3_VALENT)

    from OCC.Core.BRep import BRep_Tool

    origin = BRep_Tool.Pnt(vertex)
    ranked = _sorted_edges(edges, origin)
    distances = (d1, d2, d3)
    for edge, dist in zip(ranked, distances):
        if not _edge_is_line(edge):
            raise FeatureBuildError(CURVED_INCIDENT_EDGE)
        if dist >= _edge_length(edge) - _EDGE_LENGTH_TOL_MM:
            raise FeatureBuildError(DISTANCE_EXCEEDS_EDGE)
    points = [_point_along_edge(edge, origin, dist)
              for edge, dist in zip(ranked, distances)]
    tet = _tetrahedron_solid(origin, points[0], points[1], points[2])
    vol_tet = evaluator._solid_volume(tet)
    if vol_tet < 0.0:
        tet.Reverse()
        vol_tet = evaluator._solid_volume(tet)
    if vol_tet <= 0.0:
        raise FeatureBuildError(
            f"'{node.name}': vertex chamfer produced no solid."
        )
    try:
        cut = evaluator._cut(solid, tet)
    except FeatureBuildError:
        tet.Reverse()
        cut = evaluator._cut(solid, tet)
    vol_solid = evaluator._solid_volume(solid)
    vol_cut = evaluator._solid_volume(cut)
    expected = vol_solid - abs(vol_tet)
    if abs(vol_cut - expected) > abs(vol_cut - abs(vol_tet)):
        tet.Reverse()
        cut = evaluator._cut(solid, tet)
        vol_cut = evaluator._solid_volume(cut)
    tol = max(_CHAMFER_VOLUME_TOL_MM3, 1e-6 * abs(vol_solid))
    if abs(vol_cut - expected) > tol:
        raise FeatureBuildError(CHAMFER_VOLUME_WRONG)
    return cut


def _full_round_cylinder(
        evaluator, node, solid, occ_c, edges_1c, edges_2c, radius_mm):
    """Replace the center face with a half-cylinder of ``radius_mm``.

    ``MakeFillet`` cannot place two radii that consume the whole
    center face — the SolidWorks full-round case, radius = half
    the gap. Cut that slab off and fuse back its intersection
    with the tangent cylinder.
    """
    from OCC.Core.BRepPrimAPI import (
        BRepPrimAPI_MakeCylinder,
        BRepPrimAPI_MakePrism,
    )
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Vec

    center_face = occ_c[0]
    e1 = edges_1c[0]
    e2 = edges_2c[0]
    q1 = _edge_point(e1, 0.5)
    q2 = _edge_point(e2, 0.5)
    mid = gp_Pnt(
        0.5 * (q1.X() + q2.X()),
        0.5 * (q1.Y() + q2.Y()),
        0.5 * (q1.Z() + q2.Z()),
    )
    inward = _inward_from_centroids(solid, center_face)
    axis_pnt = gp_Pnt(
        mid.X() + inward.X() * radius_mm,
        mid.Y() + inward.Y() * radius_mm,
        mid.Z() + inward.Z() * radius_mm,
    )
    axis_dir = _edge_direction(e1)
    edge_len = _edge_length(e1)
    extra = max(1.0, 0.05 * edge_len)
    height = edge_len + 2.0 * extra
    start = gp_Pnt(
        axis_pnt.X() - axis_dir.X() * (height / 2.0),
        axis_pnt.Y() - axis_dir.Y() * (height / 2.0),
        axis_pnt.Z() - axis_dir.Z() * (height / 2.0),
    )
    cylinder = BRepPrimAPI_MakeCylinder(
        gp_Ax2(start, gp_Dir(axis_dir.X(), axis_dir.Y(), axis_dir.Z())),
        float(radius_mm),
        float(height),
    ).Solid()
    vec = gp_Vec(
        inward.X() * radius_mm,
        inward.Y() * radius_mm,
        inward.Z() * radius_mm,
    )
    prism = BRepPrimAPI_MakePrism(center_face, vec)
    if not prism.IsDone():
        raise FeatureBuildError(
            f"'{node.name}': full-round could not extrude the center face."
        )
    slab = prism.Shape()
    body = evaluator._cut(solid, slab)
    blend = evaluator._common(slab, cylinder)
    fused = evaluator._fuse(body, blend)
    if evaluator._solid_volume(fused) >= evaluator._solid_volume(solid):
        raise FeatureBuildError(
            f"'{node.name}': full-round did not consume the center face."
        )
    return fused


def _inward_from_centroids(solid, face):
    """Unit direction from the face centroid toward the solid centroid."""
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.gp import gp_Dir, gp_Vec

    face_props = GProp_GProps()
    brepgprop.SurfaceProperties(face, face_props)
    face_c = face_props.CentreOfMass()
    solid_props = GProp_GProps()
    brepgprop.VolumeProperties(solid, solid_props)
    solid_c = solid_props.CentreOfMass()
    vec = gp_Vec(face_c, solid_c)
    if vec.Magnitude() <= 1e-12:
        raise FeatureBuildError(CENTER_NOT_BETWEEN)
    return gp_Dir(vec)


def _edge_point(edge, fraction):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve

    curve = BRepAdaptor_Curve(edge)
    u0, u1 = curve.FirstParameter(), curve.LastParameter()
    return curve.Value(u0 + float(fraction) * (u1 - u0))


def _edge_direction(edge):
    from OCC.Core.gp import gp_Dir, gp_Vec

    p0 = _edge_point(edge, 0.0)
    p1 = _edge_point(edge, 1.0)
    vec = gp_Vec(p0, p1)
    if vec.Magnitude() <= 1e-12:
        raise FeatureBuildError(CENTER_NOT_BETWEEN)
    return gp_Dir(vec)


def _edge_length(edge) -> float:
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.GCPnts import GCPnts_AbscissaPoint

    curve = BRepAdaptor_Curve(edge)
    return float(GCPnts_AbscissaPoint.Length(curve))


def _edge_is_line(edge) -> bool:
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.GeomAbs import GeomAbs_Line

    return BRepAdaptor_Curve(edge).GetType() == GeomAbs_Line


def _face_is_plane(face) -> bool:
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Plane

    return BRepAdaptor_Surface(face, True).GetType() == GeomAbs_Plane


def _faces_planar_and_parallel(faces_a, faces_b) -> bool:
    """True when every face is a plane and the two sets are parallel."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface

    faces = list(faces_a) + list(faces_b)
    if not faces_a or not faces_b:
        return False
    normals = []
    for face in faces:
        if not _face_is_plane(face):
            return False
        direction = BRepAdaptor_Surface(face, True).Plane().Axis().Direction()
        normals.append(direction)
    reference = normals[0]
    return all(
        abs(reference.Dot(other)) >= 1.0 - _PARALLEL_DOT_TOL
        for other in normals[1:]
    )


def _match_face_ids(evaluator, node, solid, identifiers):
    faces = []
    seen = []
    for ident in identifiers:
        named = evaluator._rounding_target_face(node, 'fillet', ident)
        for occ in evaluator._matched_faces_on(solid, named, node, 'fillet'):
            if any(occ.IsSame(prev) for prev in seen):
                continue
            seen.append(occ)
            faces.append(occ)
    return faces


def _edge_face_map(solid):
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCC.Core.TopExp import topexp
    from OCC.Core.TopoDS import topods
    from OCC.Core.TopTools import TopTools_IndexedDataMapOfShapeListOfShape

    ancestors = TopTools_IndexedDataMapOfShapeListOfShape()
    topexp.MapShapesAndAncestors(solid, TopAbs_EDGE, TopAbs_FACE, ancestors)
    mapping = []
    for index in range(1, ancestors.Size() + 1):
        edge = topods.Edge(ancestors.FindKey(index))
        faces = ancestors.FindFromIndex(index)
        pair = []
        if faces.Size() >= 1:
            pair.append(topods.Face(faces.First()))
        if faces.Size() >= 2:
            last = topods.Face(faces.Last())
            if not last.IsSame(pair[0]):
                pair.append(last)
        mapping.append((edge, pair))
    return mapping


def _shared_edges(solid, faces_a, faces_b):
    shared = []
    for edge, pair in _edge_face_map(solid):
        if len(pair) < 2:
            continue
        a0 = any(pair[0].IsSame(face) for face in faces_a)
        a1 = any(pair[1].IsSame(face) for face in faces_a)
        b0 = any(pair[0].IsSame(face) for face in faces_b)
        b1 = any(pair[1].IsSame(face) for face in faces_b)
        if (a0 and b1) or (a1 and b0):
            shared.append(edge)
    return shared


def _face_set_distance_mm(faces_a, faces_b) -> float:
    """Distance between two face sets, millimetres."""
    from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape

    best = None
    for a in faces_a:
        for b in faces_b:
            extrema = BRepExtrema_DistShapeShape(a, b)
            extrema.Perform()
            if not extrema.IsDone() or extrema.NbSolution() < 1:
                continue
            dist = float(extrema.Value())
            if best is None or dist < best:
                best = dist
    if best is None:
        return 0.0
    return best


def _radius_exceeds_faces(faces, radius_mm) -> bool:
    """True when ``radius_mm`` is larger than a supporting face."""
    for face in faces:
        span = _face_in_plane_span_mm(face)
        if radius_mm + 1e-6 >= span:
            return True
    return False


def _face_in_plane_span_mm(face) -> float:
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    box = Bnd_Box()
    brepbndlib.Add(face, box)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
    spans = sorted([
        float(xmax - xmin), float(ymax - ymin), float(zmax - zmin),
    ])
    return spans[1] if len(spans) == 3 else 0.0


def _resolve_vertex(evaluator, node, params, solid):
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.gp import gp_Pnt

    ident = params.get('vertex')
    parsed = parse_vertex_identifier(ident) if isinstance(ident, str) else None
    if parsed is not None:
        face_id, index = parsed
        named = evaluator._rounding_target_face(node, 'chamfer', face_id)
        occ_faces = evaluator._matched_faces_on(
            solid, named, node, 'chamfer')
        vertices = _sorted_face_vertices(occ_faces)
        if index < 0 or index >= len(vertices):
            raise FeatureBuildError(VERTEX_NOT_3_VALENT)
        return vertices[index][1]

    point_si = params.get('vertex_point_si')
    if not isinstance(point_si, (list, tuple)) or len(point_si) != 3:
        raise FeatureBuildError(VERTEX_NOT_3_VALENT)
    target = gp_Pnt(
        float(point_si[0]) * 1000.0,
        float(point_si[1]) * 1000.0,
        float(point_si[2]) * 1000.0,
    )
    best = None
    best_d2 = None
    for _key, vertex in _all_vertices(solid):
        point = BRep_Tool.Pnt(vertex)
        d2 = ((point.X() - target.X()) ** 2
              + (point.Y() - target.Y()) ** 2
              + (point.Z() - target.Z()) ** 2)
        if best_d2 is None or d2 < best_d2:
            best_d2 = d2
            best = vertex
    if best is None or best_d2 is None or best_d2 > 1e-6:
        raise FeatureBuildError(VERTEX_NOT_3_VALENT)
    return best


def _sorted_face_vertices(occ_faces):
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_VERTEX
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    seen = {}
    for face in occ_faces:
        walk = TopExp_Explorer(face, TopAbs_VERTEX)
        while walk.More():
            vertex = topods.Vertex(walk.Current())
            point = BRep_Tool.Pnt(vertex)
            key = (
                round(point.X(), EDGE_KEY_PLACES),
                round(point.Y(), EDGE_KEY_PLACES),
                round(point.Z(), EDGE_KEY_PLACES),
            )
            seen.setdefault(key, vertex)
            walk.Next()
    return sorted(seen.items(), key=lambda item: item[0])


def _all_vertices(solid):
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_VERTEX
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    seen = {}
    walk = TopExp_Explorer(solid, TopAbs_VERTEX)
    while walk.More():
        vertex = topods.Vertex(walk.Current())
        point = BRep_Tool.Pnt(vertex)
        key = (
            round(point.X(), EDGE_KEY_PLACES),
            round(point.Y(), EDGE_KEY_PLACES),
            round(point.Z(), EDGE_KEY_PLACES),
        )
        seen.setdefault(key, vertex)
        walk.Next()
    return list(seen.items())


def _incident_edges(solid, vertex):
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_VERTEX
    from OCC.Core.TopExp import topexp
    from OCC.Core.TopoDS import topods
    from OCC.Core.TopTools import TopTools_IndexedDataMapOfShapeListOfShape

    ancestors = TopTools_IndexedDataMapOfShapeListOfShape()
    topexp.MapShapesAndAncestors(solid, TopAbs_VERTEX, TopAbs_EDGE, ancestors)
    for index in range(1, ancestors.Size() + 1):
        key = topods.Vertex(ancestors.FindKey(index))
        if not key.IsSame(vertex):
            continue
        edges = []
        listing = ancestors.FindFromIndex(index)
        seen = []
        for edge in _edges_of(solid):
            if not _edge_has_vertex(edge, vertex):
                continue
            if any(edge.IsSame(prev) for prev in seen):
                continue
            seen.append(edge)
            edges.append(edge)
        if edges:
            return edges
        if listing.Size() >= 1:
            first = topods.Edge(listing.First())
            edges.append(first)
        if listing.Size() >= 2:
            last = topods.Edge(listing.Last())
            if not any(last.IsSame(prev) for prev in edges):
                edges.append(last)
        return edges
    return []


def _edges_of(solid):
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    edges = []
    walk = TopExp_Explorer(solid, TopAbs_EDGE)
    while walk.More():
        edges.append(topods.Edge(walk.Current()))
        walk.Next()
    return edges


def _edge_has_vertex(edge, vertex) -> bool:
    from OCC.Core.TopExp import topexp

    return bool(
        topexp.FirstVertex(edge).IsSame(vertex)
        or topexp.LastVertex(edge).IsSame(vertex)
    )


def _sorted_edges(edges, origin):
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopExp import topexp

    ranked = []
    for edge in edges:
        first = BRep_Tool.Pnt(topexp.FirstVertex(edge))
        last = BRep_Tool.Pnt(topexp.LastVertex(edge))
        d_first = ((first.X() - origin.X()) ** 2
                   + (first.Y() - origin.Y()) ** 2
                   + (first.Z() - origin.Z()) ** 2)
        other = last if d_first <= 1e-12 else first
        key = (
            round(other.X(), EDGE_KEY_PLACES),
            round(other.Y(), EDGE_KEY_PLACES),
            round(other.Z(), EDGE_KEY_PLACES),
        )
        ranked.append((key, edge))
    ranked.sort(key=lambda item: item[0])
    return [edge for _key, edge in ranked]


def _point_along_edge(edge, origin, distance_mm):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.GCPnts import GCPnts_AbscissaPoint
    from OCC.Core.gp import gp_Pnt

    curve = BRepAdaptor_Curve(edge)
    u0, u1 = curve.FirstParameter(), curve.LastParameter()
    p0, p1 = curve.Value(u0), curve.Value(u1)

    def _d2(point):
        return ((point.X() - origin.X()) ** 2
                + (point.Y() - origin.Y()) ** 2
                + (point.Z() - origin.Z()) ** 2)

    if _d2(p0) <= _d2(p1):
        u_start, sign = u0, 1.0
    else:
        u_start, sign = u1, -1.0
    walker = GCPnts_AbscissaPoint(curve, sign * float(distance_mm), u_start)
    if not walker.IsDone():
        raise FeatureBuildError(VERTEX_NOT_3_VALENT)
    point = curve.Value(walker.Parameter())
    return gp_Pnt(point.X(), point.Y(), point.Z())


def _tetrahedron_solid(p0, p1, p2, p3):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.BRepLib import breplib
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Vec

    v1 = gp_Vec(p0, p1)
    v2 = gp_Vec(p0, p2)
    v3 = gp_Vec(p0, p3)
    # Outward winding: the face opposite p3 must not face p3.
    if v1.Dot(v2.Crossed(v3)) >= 0.0:
        tris = ((p0, p2, p1), (p0, p3, p2), (p0, p1, p3), (p1, p2, p3))
    else:
        tris = ((p0, p1, p2), (p0, p2, p3), (p0, p3, p1), (p1, p3, p2))
    faces = []
    for tri in tris:
        poly = BRepBuilderAPI_MakePolygon()
        for point in tri:
            poly.Add(point)
        poly.Close()
        if not poly.IsDone():
            raise FeatureBuildError(
                'Part.chamfer_vertex: could not build the corner tetrahedron.'
            )
        maker = BRepBuilderAPI_MakeFace(poly.Wire())
        if not maker.IsDone():
            raise FeatureBuildError(
                'Part.chamfer_vertex: could not build the corner tetrahedron.'
            )
        faces.append(maker.Face())
    sew = BRepBuilderAPI_Sewing()
    for face in faces:
        sew.Add(face)
    sew.Perform()
    sewn = sew.SewedShape()
    try:
        shell = topods.Shell(sewn)
    except Exception:
        from OCC.Core.TopAbs import TopAbs_SHELL
        from OCC.Core.TopExp import TopExp_Explorer

        walk = TopExp_Explorer(sewn, TopAbs_SHELL)
        if not walk.More():
            raise FeatureBuildError(
                'Part.chamfer_vertex: could not sew the corner tetrahedron.'
            )
        shell = topods.Shell(walk.Current())
    solid_maker = BRepBuilderAPI_MakeSolid(shell)
    if not solid_maker.IsDone():
        raise FeatureBuildError(
            'Part.chamfer_vertex: could not solidify the corner tetrahedron.'
        )
    solid = solid_maker.Solid()
    try:
        breplib.OrientClosedSolid(solid)
    except Exception:
        pass
    return solid


def _cut_solid(solid, tool):
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    cutter = BRepAlgoAPI_Cut(solid, tool)
    cutter.Build()
    if not cutter.IsDone():
        return None
    shape = cutter.Shape()
    if shape is None or shape.IsNull():
        return None
    if not BRepCheck_Analyzer(shape).IsValid():
        return None
    return shape
