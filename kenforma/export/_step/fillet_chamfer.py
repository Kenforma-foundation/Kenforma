"""Chamfer modes and two-radius fillet law / refusal sentences."""

from __future__ import annotations

from kenforma.export._step import step_attr
from kenforma.export._step.errors import FeatureBuildError
from kenforma.export._step.occ_util import _edge_as_oriented_in_face, _outward_normal_angle, _outward_normal_at_station, _vertex_xyz


def _two_adjacent_faces(faces):
    """The first two faces of a ``TopTools_ListOfShape``.

    pythonocc-core 7.9.3 does not wrap a list-of-shape iterator.
    The methods that *are* on this OCC are the ones
    ``drawing/view/assembly.py`` already calls: ``Size`` and
    ``First``. A manifold edge has exactly two faces, so ``Last``
    is the other one.
    """
    if faces.Size() < 2:
        return None
    return faces.First(), faces.Last()


def chamfer_reference_face(solid, edge, named_faces, *, feature, edge_id,
                           flip=False):
    """The OCC face, inside ``named_faces``, that contains ``edge``.

    ``TopExp.MapShapesAndAncestors`` is the adjacency test. A face
    that does not touch the edge is ``FeatureBuildError``. ``flip``
    returns the edge's other face.
    """
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCC.Core.TopExp import topexp
    from OCC.Core.TopoDS import topods
    from OCC.Core.TopTools import TopTools_IndexedDataMapOfShapeListOfShape

    ancestors = TopTools_IndexedDataMapOfShapeListOfShape()
    topexp.MapShapesAndAncestors(solid, TopAbs_EDGE, TopAbs_FACE, ancestors)
    found = None
    for index in range(1, ancestors.Size() + 1):
        key = topods.Edge(ancestors.FindKey(index))
        if key.IsSame(edge):
            found = ancestors.FindFromIndex(index)
            break
    pair = _two_adjacent_faces(found) if found is not None else None
    if pair is None:
        raise FeatureBuildError(
            f"'{feature}' cannot place a chamfer on {edge_id}: the face "
            f"does not touch that edge.",
            feature=feature, edge_ids=(edge_id,),
        )
    named = None
    other = None
    for face in pair:
        if any(face.IsSame(candidate) for candidate in named_faces):
            named = face
        else:
            other = face
    if named is None or (flip and other is None):
        raise FeatureBuildError(
            f"'{feature}' cannot place a chamfer on {edge_id}: the face "
            f"does not touch that edge.",
            feature=feature, edge_ids=(edge_id,),
        )
    return other if flip else named


def _chamfer_mode(params) -> str:
    if params.get('angle_rad') is not None:
        return 'distance-angle'
    if params.get('distance2_si') is not None:
        return 'distance-distance'
    return 'equal-distance'


_STRIPE_STATUS = {
    0: 'ChFiDS_Ok',
    1: 'ChFiDS_Error',
    2: 'ChFiDS_WalkingFailure',
    3: 'ChFiDS_StartsolFailure',
    4: 'ChFiDS_TwistedSurface',
}


def _chamfer_fault_size(params, mode, size_mm) -> str:
    """Mode and both setbacks, for a chamfer fault sentence."""
    if mode == 'distance-distance':
        other = float(params.get('distance2_si') or 0.0) * 1000.0
        return (
            f"distance-distance distances {size_mm:g} mm and {other:g} mm"
        )
    if mode == 'distance-angle':
        import math
        degrees = math.degrees(float(params.get('angle_rad') or 0.0))
        return f"distance-angle distance {size_mm:g} mm at {degrees:g}°"
    if mode:
        return f"{mode} distance {size_mm:g} mm"
    return f"distance {size_mm:g} mm"


def _fillet_sets_are_edges(params) -> bool:
    """False when a set names a face rather than ``<face>.edge_<N>``."""
    from kenforma.geometry.rounding_select import is_edge_identifier

    groups = params.get('sets') or ()
    if not groups:
        return True
    idents = [
        ident for group in groups for ident in (group.get('edges') or ())
    ]
    if not idents:
        return True
    return all(is_edge_identifier(ident) for ident in idents)


def _unit_vec(vector) -> tuple:
    length = float(vector.Magnitude()) if hasattr(vector, 'Magnitude') else 0.0
    if length <= 1e-12:
        return (1.0, 0.0, 0.0)
    return (vector.X() / length, vector.Y() / length, vector.Z() / length)


def _two_radius_law_start_xyz(edge):
    """Lex-min endpoint of ``edge``, already rounded to ``EDGE_KEY_PLACES``.

    Printed with ``.3f`` after ``v + 0.0`` so ``-0.0`` becomes ``0.000``.
    """
    from kenforma.geometry.face import edge_sort_key

    x, y, z = edge_sort_key(edge)[0]
    return (x + 0.0, y + 0.0, z + 0.0)


def _two_radius_start_text(edge) -> str:
    x, y, z = _two_radius_law_start_xyz(edge)
    return f'({x:.3f}, {y:.3f}, {z:.3f})'


def _two_radius_law_of(r_start_mm, r_end_mm, selector) -> str:
    return (
        f'a two-radius law of {r_start_mm:g} mm to {r_end_mm:g} mm '
        f'on {selector!r}'
    )


def _two_radius_closed_sentence(name, r_start_mm, r_end_mm, selector, edge):
    return (
        f"'{name}': Part.fillet cannot apply "
        f"{_two_radius_law_of(r_start_mm, r_end_mm, selector)}: "
        f"the edge is closed, OpenCASCADE's BRepFilletAPI_MakeFillet "
        f"silently builds a constant-radius torus at the first radius, "
        f"and the start-to-end rule is undefined when the first vertex "
        f"is the last vertex. Start of the law is "
        f"{_two_radius_start_text(edge)} mm."
    )


def _two_radius_tangent_sentence(name, r_start_mm, r_end_mm, selector, edge):
    return (
        f"'{name}': Part.fillet cannot apply "
        f"{_two_radius_law_of(r_start_mm, r_end_mm, selector)}: "
        f"the edge is part of a tangent-continuous chain, and "
        f"OpenCASCADE's BRepFilletAPI_MakeFillet spreads the law, and "
        f"invented radii, over every tangent neighbour. Start of the "
        f"law is {_two_radius_start_text(edge)} mm."
    )


def _two_radius_two_faces_sentence(name, r_start_mm, r_end_mm, selector, edge):
    return (
        f"'{name}': Part.fillet cannot apply "
        f"{_two_radius_law_of(r_start_mm, r_end_mm, selector)}: "
        f"the named edge does not have exactly two adjacent faces. "
        f"Start of the law is {_two_radius_start_text(edge)} mm."
    )


def _two_radius_not_planar_sentence(name, r_start_mm, r_end_mm, selector, edge):
    return (
        f"'{name}': Part.fillet cannot apply "
        f"{_two_radius_law_of(r_start_mm, r_end_mm, selector)}: "
        f"an adjacent face is not planar, so in-face extent from the "
        f"edge is undefined. Start of the law is "
        f"{_two_radius_start_text(edge)} mm."
    )


def _two_radius_face_fit_sentence(name, r_start_mm, r_end_mm, selector, edge):
    return (
        f"'{name}': Part.fillet cannot apply "
        f"{_two_radius_law_of(r_start_mm, r_end_mm, selector)}: "
        f"r*tan(alpha/2) does not fit an adjacent face within 1e-6 mm. "
        f"Start of the law is {_two_radius_start_text(edge)} mm."
    )


def _two_radius_brepcheck_sentence(name, r_start_mm, r_end_mm, selector, edge):
    return (
        f"'{name}': OpenCASCADE built an invalid solid for the "
        f"two-radius fillet of {r_start_mm:g} mm to {r_end_mm:g} mm on "
        f"{selector!r} (BRepCheck_Analyzer reports it invalid), so it "
        f"is not exported. Start of the law is "
        f"{_two_radius_start_text(edge)} mm."
    )


def _two_radius_build_fail_sentence(
        name, r_start_mm, r_end_mm, selector, edge, detail):
    return (
        f"'{name}': OpenCASCADE could not build the two-radius fillet "
        f"of {r_start_mm:g} mm to {r_end_mm:g} mm on {selector!r} — "
        f"{detail}. The usual cause is an end radius larger than an "
        f"adjacent face allows. Start of the law is "
        f"{_two_radius_start_text(edge)} mm."
    )


def _two_radius_one_edge_sentence(name, r_start_mm, r_end_mm, selector, edge):
    start = (
        f' Start of the law is {_two_radius_start_text(edge)} mm.'
        if edge is not None else ''
    )
    return (
        f"'{name}': Part.fillet cannot apply "
        f"{_two_radius_law_of(r_start_mm, r_end_mm, selector)}: "
        f"a two-radius pair applies to one named edge.{start}"
    )


def _two_radius_edge_is_closed(edge) -> bool:
    from OCC.Core.TopExp import topexp

    first = topexp.FirstVertex(edge)
    last = topexp.LastVertex(edge)
    return bool(first.IsSame(last))


def _align_two_radius_to_first_vertex(edge, r_start_mm, r_end_mm):
    """Map stored (lex-min, lex-max) radii onto OCC First/LastVertex.

    ``R1`` is ``TopExp.FirstVertex(E)`` with default ``CumOri=False``.
    Swap when the curve's ``u0`` end is the lex-larger end. Both
    ends come from one source (``edge_geom_key`` / ``edge_sort_key``)
    so a vertex ``Pnt`` vs curve-value rounding split cannot reverse
    the law.
    """
    from kenforma.geometry.face import edge_geom_key, edge_sort_key

    if edge_geom_key(edge)[0] == edge_sort_key(edge)[0]:
        return r_start_mm, r_end_mm
    return r_end_mm, r_start_mm


def _two_radius_face_is_planar(face) -> bool:
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Plane

    return BRepAdaptor_Surface(face, True).GetType() == GeomAbs_Plane


def _refuse_two_radius_if_not_planar(
        name, r_start_mm, r_end_mm, selector, edge, face_a, face_b):
    for face in (face_a, face_b):
        if not _two_radius_face_is_planar(face):
            raise FeatureBuildError(
                _two_radius_not_planar_sentence(
                    name, r_start_mm, r_end_mm, selector, edge))


def _in_face_inward_n_cross_t(face, edge, station_xyz):
    """Unit ``n_out × t`` as the edge is oriented in ``face``. No classifier."""
    import math

    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.TopAbs import TopAbs_REVERSED

    # `_outward_normal_at_station` already reverses when
    # `face.Orientation()` is TopAbs_REVERSED. Do not adjust n_out again.
    normal = step_attr(
        '_outward_normal_at_station', _outward_normal_at_station)(
        face, edge, station_xyz)
    if normal is None:
        raise RuntimeError('outward face normal is undefined at the station')
    face_edge = _edge_as_oriented_in_face(face, edge)
    curve = BRepAdaptor_Curve(face_edge)
    u0, u1 = curve.FirstParameter(), curve.LastParameter()
    p0, p1 = curve.Value(u0), curve.Value(u1)

    def _dist2(point):
        return ((point.X() - station_xyz[0]) ** 2
                + (point.Y() - station_xyz[1]) ** 2
                + (point.Z() - station_xyz[2]) ** 2)

    u = u0 if _dist2(p0) <= _dist2(p1) else u1
    tangent = curve.DN(u, 1)
    tx, ty, tz = tangent.X(), tangent.Y(), tangent.Z()
    tlen = math.sqrt(tx * tx + ty * ty + tz * tz)
    if tlen < 1e-15:
        raise RuntimeError('edge tangent is undefined at the station')
    tx, ty, tz = tx / tlen, ty / tlen, tz / tlen
    # BRepAdaptor_Curve does not reverse the parameterisation of a
    # REVERSED edge; honour the face-wire orientation here, before n×t.
    if face_edge.Orientation() == TopAbs_REVERSED:
        tx, ty, tz = -tx, -ty, -tz
    nx, ny, nz = normal
    dx = ny * tz - nz * ty
    dy = nz * tx - nx * tz
    dz = nx * ty - ny * tx
    dlen = math.sqrt(dx * dx + dy * dy + dz * dz)
    if dlen < 1e-15:
        raise RuntimeError(
            'in-face inward direction is undefined at the station')
    return (dx / dlen, dy / dlen, dz / dlen)


class InFaceDirectionOutError(RuntimeError):
    """The in-face inward probe landed ``TopAbs_OUT``."""


#: ``BRepClass_FaceClassifier.Perform`` tolerance, mm. The 0.05 mm
#: end-station inset is ``5e4`` times this (#3461 / KR-A S2).
_FACE_CLASSIFIER_TOL_MM = 1e-6


def _in_face_inward_direction(face, edge, station_xyz, *, probe_mm=0.01):
    """Unit in-face inward: ``n_out × t`` as the edge is oriented in ``face``.

    The face centroid is never used. A ``BRepClass_FaceClassifier``
    probe of ``station + probe_mm·d`` never flips ``d``; OUT raises
    ``InFaceDirectionOutError``. There is no opt-out of that check.
    """
    from OCC.Core.BRepClass import BRepClass_FaceClassifier
    from OCC.Core.TopAbs import TopAbs_OUT
    from OCC.Core.gp import gp_Pnt

    dx, dy, dz = _in_face_inward_n_cross_t(face, edge, station_xyz)
    if probe_mm <= 0.0:
        raise FeatureBuildError(
            'Part.fillet cannot measure in-face extent: '
            'the inward probe length is not positive.')
    step = float(probe_mm)
    probe = gp_Pnt(
        station_xyz[0] + dx * step,
        station_xyz[1] + dy * step,
        station_xyz[2] + dz * step,
    )
    classifier = BRepClass_FaceClassifier()
    classifier.Perform(face, probe, _FACE_CLASSIFIER_TOL_MM)
    # OUT leaves the face (hook taper). ON at a vertex is the adjacent
    # edge graze — still on the face — and must not refuse a rectangle.
    if classifier.State() == TopAbs_OUT:
        raise InFaceDirectionOutError(
            'in-face inward direction leaves the face at the station')
    return (dx, dy, dz)


def _face_bbox_diagonal(face) -> float:
    import math

    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    box = Bnd_Box()
    brepbndlib.Add(face, box)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
    return math.sqrt(
        (xmax - xmin) ** 2 + (ymax - ymin) ** 2 + (zmax - zmin) ** 2)


def _ray_edge_hit_distances(origin, direction, edge, max_len):
    """Positive distances along ``direction`` to intersections with ``edge``."""
    import math

    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.GeomAbs import GeomAbs_Line

    hits = []
    curve = BRepAdaptor_Curve(edge)
    u0, u1 = curve.FirstParameter(), curve.LastParameter()
    p0, p1 = curve.Value(u0), curve.Value(u1)
    eps = 1e-6

    def _add(px, py, pz):
        vx = px - origin[0]
        vy = py - origin[1]
        vz = pz - origin[2]
        t = (vx * direction[0] + vy * direction[1] + vz * direction[2])
        if t <= eps or t > max_len:
            return
        rx = vx - t * direction[0]
        ry = vy - t * direction[1]
        rz = vz - t * direction[2]
        if rx * rx + ry * ry + rz * rz > 1e-8:
            return
        hits.append(t)

    if curve.GetType() == GeomAbs_Line:
        ax, ay, az = p0.X(), p0.Y(), p0.Z()
        ux, uy, uz = p1.X() - ax, p1.Y() - ay, p1.Z() - az
        elen = math.sqrt(ux * ux + uy * uy + uz * uz)
        if elen < 1e-15:
            return hits
        ux, uy, uz = ux / elen, uy / elen, uz / elen
        cross2 = (
            (direction[1] * uz - direction[2] * uy) ** 2
            + (direction[2] * ux - direction[0] * uz) ** 2
            + (direction[0] * uy - direction[1] * ux) ** 2
        )
        w0x = origin[0] - ax
        w0y = origin[1] - ay
        w0z = origin[2] - az
        if cross2 < 1e-12:
            cx = w0y * uz - w0z * uy
            cy = w0z * ux - w0x * uz
            cz = w0x * uy - w0y * ux
            if cx * cx + cy * cy + cz * cz > 1e-8:
                return hits
            _add(p0.X(), p0.Y(), p0.Z())
            _add(p1.X(), p1.Y(), p1.Z())
            return hits
        du = (direction[0] * ux + direction[1] * uy + direction[2] * uz)
        w_d = (w0x * direction[0] + w0y * direction[1] + w0z * direction[2])
        w_u = w0x * ux + w0y * uy + w0z * uz
        denom = 1.0 - du * du
        if abs(denom) < 1e-15:
            return hits
        s = (w_u - du * w_d) / denom
        t = -w_d + du * s
        if s < -eps or s > elen + eps:
            return hits
        hx = origin[0] + t * direction[0]
        hy = origin[1] + t * direction[1]
        hz = origin[2] + t * direction[2]
        qx = ax + s * ux
        qy = ay + s * uy
        qz = az + s * uz
        if (hx - qx) ** 2 + (hy - qy) ** 2 + (hz - qz) ** 2 > 1e-8:
            return hits
        if t > eps and t <= max_len:
            hits.append(t)
        return hits

    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape
    from OCC.Core.gp import gp_Pnt

    start = gp_Pnt(
        origin[0] + direction[0] * 1e-4,
        origin[1] + direction[1] * 1e-4,
        origin[2] + direction[2] * 1e-4,
    )
    end = gp_Pnt(
        origin[0] + direction[0] * max_len,
        origin[1] + direction[1] * max_len,
        origin[2] + direction[2] * max_len,
    )
    maker = BRepBuilderAPI_MakeEdge(start, end)
    if not maker.IsDone():
        return hits
    extrema = BRepExtrema_DistShapeShape(maker.Edge(), edge)
    extrema.Perform()
    if not extrema.IsDone() or extrema.NbSolution() < 1:
        return hits
    for index in range(1, extrema.NbSolution() + 1):
        a = extrema.PointOnShape1(index)
        b = extrema.PointOnShape2(index)
        if ((a.X() - b.X()) ** 2 + (a.Y() - b.Y()) ** 2
                + (a.Z() - b.Z()) ** 2) > 1e-8:
            continue
        t = ((a.X() - origin[0]) * direction[0]
             + (a.Y() - origin[1]) * direction[1]
             + (a.Z() - origin[2]) * direction[2])
        if t > eps and t <= max_len:
            hits.append(t)
    return hits


# Local run-off bound at an end with no far hit (acute corner, or a
# 90° end whose only hit is a vertex-sharing neighbour). Refuse when
# s > w(f·L). f = 0.10. Resolved: Kernel comment 5897744989 @
# 2b7e5364, confirmed by Lead 2. Scale-invariant; angle-aware
# through the ray-cast width; runoff station is min(f, 0.25)·L
# (retune guard; never binds at f = 0.10). Refusal-only;
# no GEOMETRY_HASH_VERSION bump.
# 1→3 on the 20 mm 60° triangle has x* = 3·cot(60°) = 1.732 mm =
# 0.0866·L, so f must be ≥ 0.087 to keep that must-build. 0.10 is
# the smallest one-significant-figure value above 8.66%.
_ACUTE_END_RUNOFF_FRACTION = 0.10

#: Keep the small inset inside the runoff station (#2893 item 5,
#: #3461 KR-A N1): 0.5 · min(f, 0.25) · L, not raw 0.5 · f · L.
_END_INSET_VS_RUNOFF = 0.5


# Inset / probe scale with L. At L = 20 mm these recover the phase-1
# 0.05 mm inset and 0.01 mm probe. The 0.05 mm absolute ceiling plus
# the 0.25·L cap means the cap binds for L < 0.2 mm. The probe is
# 0.2× the inset, so it stays inside a 60° corner
# (need probe < inset·tan θ; 0.2 < tan 60°). OUT for θ ≲ 11.3°.
_EDGE_END_INSET_FRACTION = 0.0025

#: Absolute inset at the 20 mm calibration body, expressed as a
#: multiple of the classifier tolerance (#3461 / KR-A S2): 0.05 / 1e-6
#: == 5e4. Keep the literal 0.05 — ``5e4 * 1e-6`` is 1 ULP below
#: 0.05 and would move inset/probe at L = 1, 2, 5, 19.99 mm. The
#: 0.2× inset probe is 0.01 mm at L = 20. This is still a length
#: scale (#3311): after the 0.5·min(f, 0.25)·L clamp it binds for
#: 1 mm ≤ L ≤ 20 mm.
_EDGE_END_INSET_ABS_OVER_CLASSIFIER = 5e4

_EDGE_END_INSET_ABS_MM = 0.05

_EDGE_END_INSET_CAP_FRACTION = 0.25

_IN_FACE_PROBE_FRACTION_OF_INSET = 0.2

_ZERO_EDGE_LENGTH_MM = 1e-15


def _edge_end_xyz(edge):
    from OCC.Core.TopExp import topexp

    return (_vertex_xyz(topexp.FirstVertex(edge)),
            _vertex_xyz(topexp.LastVertex(edge)))


def _live_edge_length_mm(edge) -> float:
    from kenforma.export._step import step_attr
    return step_attr('_edge_length_mm', _edge_length_mm)(edge)


def _edge_length_mm(edge) -> float:
    """True curve length, mm (``GCPnts_AbscissaPoint``).

    Equal to the end-to-end chord on a line, which is the only
    two-radius edge that passes the §2.4 not-planar check. A
    curved edge (D-profile arc) is still measured by arc length
    so a later planar-adjacent curve does not silently use the
    chord.
    """
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.GCPnts import GCPnts_AbscissaPoint

    return float(GCPnts_AbscissaPoint.Length(BRepAdaptor_Curve(edge)))


def _runoff_mm(length) -> float:
    """Runoff sample distance, mm: ``min(f, 0.25)·L`` (#3461 KR-A N1).

    ``_inset_station_along_edge`` already caps a raw ``f·L`` at
    ``0.25·L``. The small-inset clamp must use this same station so
    a later ``f`` above 0.25 cannot invert the two samples again.
    """
    return min(
        _ACUTE_END_RUNOFF_FRACTION * length,
        _EDGE_END_INSET_CAP_FRACTION * length,
    )


def _end_inset_mm(length) -> float:
    """Small inset from an edge end, mm. Relative to ``length``, capped.

    ``min(0.25·L, max(0.0025·L, min(0.05, 0.25·L)))``, then
    ``0.5·min(f, 0.25)·L`` (#2893 item 5, #3461 KR-A N1).
    """
    if length <= _ZERO_EDGE_LENGTH_MM:
        return 0.0
    cap = _EDGE_END_INSET_CAP_FRACTION * length
    relative = _EDGE_END_INSET_FRACTION * length
    absolute = min(_EDGE_END_INSET_ABS_MM, cap)
    inset = min(cap, max(relative, absolute))
    return min(inset, _END_INSET_VS_RUNOFF * _runoff_mm(length))


def _end_probe_mm(inset_mm) -> float:
    return _IN_FACE_PROBE_FRACTION_OF_INSET * float(inset_mm)


def _vertex_contains_xyz(vertex, station_xyz) -> bool:
    """True when ``station_xyz`` lies inside ``vertex``'s OCC tolerance."""
    from OCC.Core.BRep import BRep_Tool

    point = BRep_Tool.Pnt(vertex)
    tol = float(BRep_Tool.Tolerance(vertex))
    if tol < 1e-7:
        tol = 1e-7
    return ((point.X() - station_xyz[0]) ** 2
            + (point.Y() - station_xyz[1]) ** 2
            + (point.Z() - station_xyz[2]) ** 2) <= tol * tol


def _end_vertex_at_station(edge, station_xyz):
    """The end vertex of ``edge`` that contains ``station_xyz``, or None."""
    from OCC.Core.TopExp import topexp

    first = topexp.FirstVertex(edge)
    last = topexp.LastVertex(edge)
    if _vertex_contains_xyz(first, station_xyz):
        return first
    if _vertex_contains_xyz(last, station_xyz):
        return last
    return None


def _edge_has_vertex(other, vertex) -> bool:
    from OCC.Core.TopExp import topexp

    return bool(
        topexp.FirstVertex(other).IsSame(vertex)
        or topexp.LastVertex(other).IsSame(vertex))


def _inset_station_along_edge(edge, station_xyz, inset_mm):
    """Move an end-station a step along ``edge`` toward the other end.

    Walks the curve (``GCPnts_AbscissaPoint``), not the chord.
    ``inset_mm`` is clamped at ``0.25·L``.
    """
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.GCPnts import GCPnts_AbscissaPoint
    from OCC.Core.TopExp import topexp

    first_v = topexp.FirstVertex(edge)
    last_v = topexp.LastVertex(edge)
    if _vertex_contains_xyz(first_v, station_xyz):
        origin_v = first_v
    elif _vertex_contains_xyz(last_v, station_xyz):
        origin_v = last_v
    else:
        return station_xyz
    length = _live_edge_length_mm(edge)
    if length < _ZERO_EDGE_LENGTH_MM:
        raise FeatureBuildError(
            'Part.fillet cannot measure in-face extent: '
            'the named edge has zero length.')
    step = min(float(inset_mm), _EDGE_END_INSET_CAP_FRACTION * length)
    curve = BRepAdaptor_Curve(edge)
    u_first, u_last = curve.FirstParameter(), curve.LastParameter()
    origin = _vertex_xyz(origin_v)

    def _dist2(point):
        return ((point.X() - origin[0]) ** 2
                + (point.Y() - origin[1]) ** 2
                + (point.Z() - origin[2]) ** 2)

    # Closed-edge pick is undefined; two-radius refuses those first.
    if _dist2(curve.Value(u_first)) <= _dist2(curve.Value(u_last)):
        u0, sign = u_first, 1.0
    else:
        u0, sign = u_last, -1.0
    walker = GCPnts_AbscissaPoint(curve, sign * step, u0)
    if not walker.IsDone():
        raise FeatureBuildError(
            'Part.fillet cannot measure in-face extent: '
            'the abscissa walk along the named edge failed.')
    point = curve.Value(walker.Parameter())
    return (point.X(), point.Y(), point.Z())


def _nearest_in_face_hit(
        face, edge, sample, direction, *, end_vertex=None,
        drop_sharing=False):
    """Nearest positive ray hit on ``face``'s boundary, mm, or None."""
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    max_len = max(_face_bbox_diagonal(face) * 2.0, 1.0)
    nearest = None
    walk = TopExp_Explorer(face, TopAbs_EDGE)
    while walk.More():
        other = topods.Edge(walk.Current())
        if other.IsSame(edge):
            walk.Next()
            continue
        if drop_sharing and end_vertex is not None:
            if _edge_has_vertex(other, end_vertex):
                walk.Next()
                continue
        for hit in _ray_edge_hit_distances(
                sample, direction, other, max_len):
            if nearest is None or hit < nearest:
                nearest = hit
        walk.Next()
    return nearest


def _local_width_at_runoff_fraction(
        face, edge, station_xyz, end_vertex, length, probe_mm) -> float:
    """Nearest hit, including vertex-sharing edges, at ``min(f, 0.25)·L``."""
    sample = _inset_station_along_edge(
        edge, station_xyz, inset_mm=_runoff_mm(length))
    try:
        direction = _in_face_inward_direction(
            face, edge, sample, probe_mm=probe_mm)
    except InFaceDirectionOutError:
        return 0.0
    hit = _nearest_in_face_hit(
        face, edge, sample, direction,
        end_vertex=end_vertex, drop_sharing=False)
    return 0.0 if hit is None else hit


def _in_face_extent_from_edge(face, edge, station_xyz) -> float:
    """In-face perpendicular span from ``edge`` at ``station_xyz``, mm.

    Inward is ``n_out × t`` as the edge is oriented in this face.
    A mid-edge station uses the nearest boundary hit.

    At an edge end ("sampled just inside the corner"):

    * Inset along E by ``_end_inset_mm(L)``. Hits on edges that
      share the end vertex (``IsSame`` / ``BRep_Tool.Tolerance``)
      are dropped. A remaining far hit is the face width.
    * No far hit (acute corner, or a 90° end whose only hit is a
      vertex-sharing neighbour — the D-profile chord): local width
      at ``min(f, 0.25)·L``, ``f = 0.10`` (Resolved: Kernel comment
      5897744989 @ 2b7e5364, confirmed by Lead 2; ``f·L``
      clamped at ``0.25·L``), including those sharing hits. The
      neighbour's full inward reach is not used. Small inset
      also ``min(..., 0.5·min(f, 0.25)·L)`` (#2893 item 5,
      #3461 KR-A N1).
    * ``InFaceDirectionOutError`` at the small inset resamples at
      ``min(f, 0.25)·L`` with the same inside check; still-OUT
      is width 0.
    * A zero-length edge is ``FeatureBuildError``.
    """
    length = _live_edge_length_mm(edge)
    if length < _ZERO_EDGE_LENGTH_MM:
        raise FeatureBuildError(
            'Part.fillet cannot measure in-face extent: '
            'the named edge has zero length.')
    end_vertex = _end_vertex_at_station(edge, station_xyz)
    at_end = end_vertex is not None
    inset = _end_inset_mm(length)
    probe = _end_probe_mm(inset)
    sample = (
        _inset_station_along_edge(edge, station_xyz, inset_mm=inset)
        if at_end else station_xyz
    )
    try:
        direction = _in_face_inward_direction(
            face, edge, sample, probe_mm=probe)
    except InFaceDirectionOutError:
        if not at_end:
            raise
        return _local_width_at_runoff_fraction(
            face, edge, station_xyz, end_vertex, length, probe)
    if at_end:
        far = _nearest_in_face_hit(
            face, edge, sample, direction,
            end_vertex=end_vertex, drop_sharing=True)
        if far is not None:
            return far
        return _local_width_at_runoff_fraction(
            face, edge, station_xyz, end_vertex, length, probe)
    hit = _nearest_in_face_hit(
        face, edge, sample, direction, drop_sharing=False)
    return 0.0 if hit is None else hit


def _refuse_two_radius_if_unfit(
        name, r_start_mm, r_end_mm, selector, edge,
        face_a, face_b, r1_mm, r2_mm):
    import math

    from OCC.Core.TopExp import topexp

    if _live_edge_length_mm(edge) < _ZERO_EDGE_LENGTH_MM:
        raise FeatureBuildError(
            _two_radius_build_fail_sentence(
                name, r_start_mm, r_end_mm, selector, edge,
                'the named edge has zero length'))
    first_xyz = _vertex_xyz(topexp.FirstVertex(edge))
    last_xyz = _vertex_xyz(topexp.LastVertex(edge))
    r_max = max(r1_mm, r2_mm)
    at_law_max = first_xyz if r1_mm >= r2_mm else last_xyz
    stations = (
        (r1_mm, first_xyz),
        (r2_mm, last_xyz),
        (r_max, at_law_max),
    )
    for radius, station in stations:
        try:
            alpha = _outward_normal_angle(face_a, face_b, edge, station)
        except FeatureBuildError:
            raise
        except RuntimeError as exc:
            raise FeatureBuildError(
                _two_radius_build_fail_sentence(
                    name, r_start_mm, r_end_mm, selector, edge, str(exc))
            ) from exc
        setback = radius * math.tan(alpha / 2.0)
        for face in (face_a, face_b):
            try:
                extent = _in_face_extent_from_edge(face, edge, station)
            except FeatureBuildError:
                raise
            except RuntimeError as exc:
                raise FeatureBuildError(
                    _two_radius_build_fail_sentence(
                        name, r_start_mm, r_end_mm, selector, edge, str(exc))
                ) from exc
            if setback > extent - 1e-6:
                raise FeatureBuildError(
                    _two_radius_face_fit_sentence(
                        name, r_start_mm, r_end_mm, selector, edge))


def _drop_periodic_seam_edges(solid, edges: list) -> list:
    """Keep only real corners — drop a leftover's periodic seam.

    ``MakeFace`` of ``Offset(SurfaceOfRevolution)`` (and the same
    wrap of a canonic cylinder) over ``u = 0 … 2π`` sews the two
    generatrices into one edge that bounds the wall twice. That
    is not a corner. ``BRepFilletAPI_MakeFillet`` then reports
    ``could not fillet the 3 edges`` (two rims + the seam) on an
    imported ``Housing.offset_N`` — the Wave 145 laptop bind
    failure. Same-face ancestors are the seam; leave the rims.
    Missing wraps or a non-manifold edge stay in the list.
    """
    if not edges:
        return edges
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCC.Core.TopExp import topexp
    from OCC.Core.TopTools import TopTools_IndexedDataMapOfShapeListOfShape

    ancestors = TopTools_IndexedDataMapOfShapeListOfShape()
    try:
        topexp.MapShapesAndAncestors(
            solid, TopAbs_EDGE, TopAbs_FACE, ancestors)
    except Exception:
        return list(edges)
    kept = []
    for edge in edges:
        try:
            if BRep_Tool.Degenerated(edge):
                continue
        except Exception:
            pass
        pair = None
        try:
            pair = _two_adjacent_faces(ancestors.FindFromKey(edge))
        except Exception:
            pair = None
        if pair is not None and pair[0].IsSame(pair[1]):
            continue
        closed_on_own_face = False
        if pair is not None:
            for face in pair:
                try:
                    if BRep_Tool.IsClosed(edge, face):
                        closed_on_own_face = True
                        break
                except Exception:
                    continue
        if closed_on_own_face:
            continue
        kept.append(edge)
    return kept
