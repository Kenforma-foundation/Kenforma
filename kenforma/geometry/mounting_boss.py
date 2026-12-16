"""Mounting boss — SolidWorks Fastening Feature parity (first slice).

``part.mounting_boss(face, at, od, id, height, fins=4)`` fuses a
hollow cylinder onto a planar face, then optional radial fins.
``at`` is a point in the face's authoring UV: the creating
sketch's axes, with origin at that sketch's (0, 0) projected
onto the face (not the face centroid). Authoring refusals are
pure Python. The OCC solid uses ``BRepPrimAPI_MakeCylinder``
for the boss and hole and a transformed box per fin.
"""

from __future__ import annotations

import math

NO_FACE = (
    "Part.mounting_boss(face=...) is required: name the planar face "
    "the boss sits on."
)
NOT_PLANAR = (
    "'{name}': face {face!r} is not a planar face a mounting boss "
    "can sit on."
)
NONPOSITIVE_OD = (
    "Part.mounting_boss(od=...) needs a positive outer diameter."
)
NONPOSITIVE_ID = (
    "Part.mounting_boss(id=...) needs a positive inner diameter."
)
NONPOSITIVE_HEIGHT = (
    "Part.mounting_boss(height=...) needs a positive height."
)
OD_NOT_NUMBER = (
    "Part.mounting_boss(od=...) needs a finite number, not a string "
    "or other non-numeric type."
)
ID_NOT_NUMBER = (
    "Part.mounting_boss(id=...) needs a finite number, not a string "
    "or other non-numeric type."
)
HEIGHT_NOT_NUMBER = (
    "Part.mounting_boss(height=...) needs a finite number, not a string "
    "or other non-numeric type."
)
ID_NOT_SMALLER = (
    "Part.mounting_boss(id=...) must be smaller than od=."
)
FINS_NOT_INT = (
    "Part.mounting_boss(fins=...) needs a non-negative integer count "
    "(e.g. fins=4), not a length."
)
FINS_NEGATIVE = (
    "Part.mounting_boss(fins=...) needs a non-negative integer count."
)
OFF_FACE = (
    "'{name}': mounting_boss at= is off face {face!r}."
)
OVERHANGING = (
    "'{name}': mounting_boss overhangs face {face!r}."
)
NO_OUTLINE = (
    "'{name}': mounting_boss cannot resolve the outline of face "
    "{face!r}."
)
DISJOINT = (
    "'{name}': mounting_boss fuse left {n} solids."
)
NULL_FINS = (
    "Part.mounting_boss(fins=...) produced no fin solid — "
    "the fins are degenerate."
)
NO_OCC = "pythonocc-core is required for Part.mounting_boss."
NO_SOLID = (
    "'{name}': mounting_boss contributed no solid."
)

#: Radial fin length past the outer wall, as a fraction of OD.
FIN_LENGTH_OVER_OD = 0.5
#: Fin width as a fraction of the annular wall (od − id) / 2.
FIN_WIDTH_OVER_WALL = 1.0
#: Fins start this fraction of the outer radius *inside* the OD so
#: the fuse overlaps the cylinder instead of kissing it. When
#: ``id/od`` is larger than ``1 − FIN_OVERLAP_OVER_OD``, the start
#: is clamped to the bore so the fin does not enter the hole.
FIN_OVERLAP_OVER_OD = 0.15
#: Bore cylinder overshoots the boss cap by this many metres so the
#: cut is not coincident with the top face. The hole floor stays
#: on the host face; only the free end is extended.
BORE_OVERSHOOT_SI = 1.0e-6
#: Relative area slop for disk-on-face. ``0.98`` allowed a ~2%
#: overhang; ``1e-6`` of the disk area is near-exact.
_DISK_AREA_REL_TOL = 1.0e-6


class MountingBossBuildError(RuntimeError):
    """A mounting boss failed to build and must not be skipped."""


_CATCH_BASE = (
    TypeError, ValueError, RuntimeError, ArithmeticError, OSError, LookupError,
)


def _occ_errors():
    """Specific failures an OCC helper may raise; not a bare Exception."""
    types = list(_CATCH_BASE)
    try:
        from OCC.Core.Standard import Standard_Failure
        if isinstance(Standard_Failure, type) and issubclass(
                Standard_Failure, BaseException):
            types.append(Standard_Failure)
    except (ImportError, TypeError, AttributeError):
        pass
    return tuple(types)


def require_occ() -> None:
    """Refuse when pythonocc-core is not importable."""
    try:
        import OCC.Core.BRepPrimAPI  # noqa: F401
    except ImportError as exc:
        raise MountingBossBuildError(NO_OCC) from exc


def occ_available() -> bool:
    try:
        import OCC.Core.BRepPrimAPI  # noqa: F401
    except ImportError:
        return False
    return True


def _require_positive_si(value, *, not_number, nonpositive):
    """A finite positive number, or raise ``ValueError`` with a named code."""
    if value is None or isinstance(value, bool) or type(value) not in (int, float):
        raise ValueError(not_number)
    if not math.isfinite(value) or float(value) <= 0.0:
        raise ValueError(nonpositive)
    return float(value)


def check_diameters(name, od_si, id_si, height_si) -> None:
    """Refuse non-numeric, non-positive, or inverted diameters / height."""
    od = _require_positive_si(
        od_si, not_number=OD_NOT_NUMBER, nonpositive=NONPOSITIVE_OD)
    ident = _require_positive_si(
        id_si, not_number=ID_NOT_NUMBER, nonpositive=NONPOSITIVE_ID)
    _require_positive_si(
        height_si, not_number=HEIGHT_NOT_NUMBER, nonpositive=NONPOSITIVE_HEIGHT)
    if ident >= od:
        raise ValueError(ID_NOT_SMALLER)
    _ = name


def check_fins(fins) -> int:
    """Return a non-negative fin count, or raise."""
    if isinstance(fins, bool) or not isinstance(fins, int):
        raise TypeError(FINS_NOT_INT)
    if fins < 0:
        raise ValueError(FINS_NEGATIVE)
    return fins


def boss_volume_si(od_si, id_si, height_si) -> float:
    """Annular cylinder volume in m³ (fins omitted)."""
    return math.pi * 0.25 * (float(od_si) ** 2 - float(id_si) ** 2) * float(height_si)


def fin_dims_si(od_si, id_si):
    """``(radial_start, radial_end, half_width)`` in metres.

    Start is ``max(r_id, r_od * (1 − overlap))`` so a thin wall
    (``id/od > 0.85``) does not put the fin box inside the bore.
    """
    r_od = 0.5 * float(od_si)
    r_id = 0.5 * float(id_si)
    wall = r_od - r_id
    start = max(r_id, r_od * (1.0 - FIN_OVERLAP_OVER_OD))
    end = r_od + float(od_si) * FIN_LENGTH_OVER_OD
    half = 0.5 * wall * FIN_WIDTH_OVER_WALL
    return start, end, half


def check_fin_geometry(od_si, id_si, fins) -> None:
    """Refuse a positive fin count that cannot make a solid."""
    if int(fins) <= 0:
        return
    start, end, half = fin_dims_si(od_si, id_si)
    if start >= end - 1e-15 or half <= 0.0:
        raise ValueError(NULL_FINS)


def _vec_add(a, b, scale=1.0):
    return (
        float(a[0]) + scale * float(b[0]),
        float(a[1]) + scale * float(b[1]),
        float(a[2]) + scale * float(b[2]),
    )


def _vec_scale(a, scale):
    return (float(a[0]) * scale, float(a[1]) * scale, float(a[2]) * scale)


def _dot(a, b):
    return (float(a[0]) * float(b[0])
            + float(a[1]) * float(b[1])
            + float(a[2]) * float(b[2]))


def _unit(v):
    length = math.sqrt(float(v[0]) ** 2 + float(v[1]) ** 2 + float(v[2]) ** 2)
    if length == 0.0:
        return None
    return (float(v[0]) / length, float(v[1]) / length, float(v[2]) / length)


def _cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _lookup_feature_sketch(part, feature_name):
    """``(sketch, plane_obj)`` of the feature that created ``feature_name``."""
    node = None
    for feat in getattr(part, '_features', ()) or ():
        if getattr(feat, 'name', None) == feature_name:
            node = feat
            break
    if node is None:
        return None, None
    sketch_ref = (getattr(node, 'params', None) or {}).get('sketch')
    if sketch_ref is None:
        return None, None
    for feat in getattr(part, '_features', ()) or ():
        if getattr(feat, 'kind', None) != 'sketch':
            continue
        params = getattr(feat, 'params', None) or {}
        if isinstance(sketch_ref, str):
            if feat.name == sketch_ref:
                return params.get('sketch'), params.get('plane_obj')
        elif params.get('sketch') is sketch_ref:
            return params.get('sketch'), params.get('plane_obj')
    if not isinstance(sketch_ref, str):
        return sketch_ref, None
    return None, None


def face_uv_frame(part, face_id):
    """Authoring UV of ``face_id``: origin / axes in SI metres.

    Origin is the creating sketch's (0, 0) projected onto the face
    when that sketch is known; otherwise the projection of the
    world origin onto the face along the face's UV axes. Axes match
    the creating sketch (or the canonical plane of the face normal).
    This is **not** the centroid-origin frame ``plane_from_face``
    uses for a later sketch.
    """
    from kenforma.geometry.face_frame import named_face_frame
    from kenforma.geometry.sketch_frame import (
        sketch_frame_from_face, sketch_plane_frame,
    )

    face_frame = named_face_frame(part, face_id)
    if face_frame is None or not face_frame.is_plane:
        return None
    placed = sketch_frame_from_face(face_frame)
    if placed is None:
        return None
    normal = _unit(placed.normal)
    ax_x = _unit(placed.ax_x)
    ax_y = _unit(placed.ax_y)
    if normal is None or ax_x is None or ax_y is None:
        return None

    created_by = None
    try:
        created_by = part.named_face(face_id).created_by
    except _occ_errors():
        created_by = None
    _sk, plane_obj = _lookup_feature_sketch(part, created_by)
    authored = sketch_plane_frame(plane_obj) if plane_obj is not None else None
    if authored is not None:
        a_x = _unit(authored.ax_x)
        a_y = _unit(authored.ax_y)
        a_n = _unit(authored.normal)
        if a_x is not None and a_y is not None and a_n is not None:
            if abs(_dot(a_n, normal)) >= math.cos(math.radians(5.0)):
                dist = _dot(_vec_add(face_frame.point, authored.origin,
                                     scale=-1.0), normal)
                origin = _vec_add(authored.origin, normal, scale=dist)
                return origin, a_x, a_y, normal

    origin = _vec_add(
        face_frame.point,
        _vec_add(_vec_scale(ax_x, -_dot(face_frame.point, ax_x)),
                 _vec_scale(ax_y, -_dot(face_frame.point, ax_y))),
    )
    return origin, ax_x, ax_y, normal


def world_to_uv(frame, point):
    """Sketch-UV ``(x, y)`` of a world point, in metres."""
    origin, ax_x, ax_y, _normal = frame
    delta = _vec_add(point, origin, scale=-1.0)
    return _dot(delta, ax_x), _dot(delta, ax_y)


def sketch_profile_si(sketch):
    """Closed profile in sketch UV (metres): ``('polygon', pts)`` / ``('disc', ...)``.

    ``pts`` is a list of ``(x, y)`` without a repeated close vertex.
    """
    from kenforma.sketch._spline_loop import construction_entity_ids

    if sketch is None:
        return None
    skip = construction_entity_ids(sketch)

    def _live(attr):
        return [
            item for item in (getattr(sketch, attr, None) or {}).values()
            if id(item) not in skip
        ]

    polylines = _live('_polylines')
    lines = _live('_lines')
    circles = _live('_circles')
    if len(polylines) == 1 and not lines and not circles:
        pts = [
            (float(x), float(y))
            for x, y in (getattr(polylines[0], 'points_si', ()) or ())
        ]
        if len(pts) >= 2 and pts[0] == pts[-1]:
            pts = pts[:-1]
        if len(pts) < 3:
            return None
        return 'polygon', pts
    if lines and not polylines and not circles:
        from kenforma.geometry._propagation import _walk_closed_line_chain
        raw = {
            name: ln for name, ln in (getattr(sketch, '_lines', None) or {}).items()
            if id(ln) not in skip
        }
        walk = _walk_closed_line_chain(raw) if raw else None
        if walk is None:
            return None
        first = raw[walk[0]]
        pts = [(float(first.start.x), float(first.start.y))]
        current = id(first.end)
        pts.append((float(first.end.x), float(first.end.y)))
        for name in walk[1:-1]:
            line = raw[name]
            nxt = line.end if id(line.start) == current else line.start
            pts.append((float(nxt.x), float(nxt.y)))
            current = id(nxt)
        if len(pts) >= 2 and pts[0] == pts[-1]:
            pts = pts[:-1]
        if len(pts) < 3:
            return None
        return 'polygon', pts
    if len(circles) == 1 and not polylines and not lines:
        circ = circles[0]
        centre = getattr(circ, 'center', None)
        radius = float(getattr(circ, 'radius', 0.0) or 0.0)
        if centre is None or radius <= 0.0:
            return None
        return 'disc', (float(centre.x), float(centre.y), radius)
    return None


_CUTTING_KINDS = frozenset({
    'cut_extrude', 'cut_revolve', 'cut_sweep', 'cut_loft',
    'vent', 'hole', 'fillet', 'chamfer', 'shell', 'draft',
    'difference', 'intersection', 'delete_face', 'thicken',
})


def face_profile_si(part, face_id):
    """Creating-sketch profile of the feature that minted ``face_id``.

    This is the cap outline, not a side face and not a later cut.
    Prefer :func:`face_outline_si` for containment.
    """
    try:
        created_by = part.named_face(face_id).created_by
    except _occ_errors():
        return None
    sketch, _plane = _lookup_feature_sketch(part, created_by)
    return sketch_profile_si(sketch)


def _later_cuts(part, created_by) -> bool:
    seen = created_by is None
    for feat in getattr(part, '_features', ()) or ():
        if not seen:
            if getattr(feat, 'name', None) == created_by:
                seen = True
            continue
        if getattr(feat, 'kind', None) in _CUTTING_KINDS:
            return True
    return False


def _occ_point_on_face(occ_face, world_si, *, tol=1e-5):
    from OCC.Core.BRepClass import BRepClass_FaceClassifier
    from OCC.Core.TopAbs import TopAbs_IN, TopAbs_ON
    from OCC.Core.gp import gp_Pnt

    clf = BRepClass_FaceClassifier()
    clf.Perform(
        occ_face,
        gp_Pnt(world_si[0] * 1000.0, world_si[1] * 1000.0, world_si[2] * 1000.0),
        tol,
    )
    return clf.State() in (TopAbs_IN, TopAbs_ON)


def _face_area_mm2(shape):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.SurfaceProperties(shape, props)
    return abs(float(props.Mass()))


def _make_disk_face_mm(frame, at_si, od_si):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeWire,
    )
    from OCC.Core.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

    origin, ax_x, ax_y, normal = frame
    world = _vec_add(
        origin,
        _vec_add(_vec_scale(ax_x, float(at_si[0])),
                 _vec_scale(ax_y, float(at_si[1]))),
    )
    n = _unit(normal)
    xdir = _unit(ax_x)
    if n is None or xdir is None:
        return None
    radius_mm = 0.5 * float(od_si) * 1000.0
    if radius_mm <= 0.0:
        return None
    ax = gp_Ax2(
        gp_Pnt(world[0] * 1000.0, world[1] * 1000.0, world[2] * 1000.0),
        gp_Dir(*n),
        gp_Dir(*xdir),
    )
    edge = BRepBuilderAPI_MakeEdge(gp_Circ(ax, radius_mm)).Edge()
    wire = BRepBuilderAPI_MakeWire(edge).Wire()
    face = BRepBuilderAPI_MakeFace(wire, True).Face()
    if face is None or face.IsNull():
        return None
    return face


def _inner_wire_overlaps_disk(occ_face, frame, at_si, od_si) -> bool:
    """True when a hole / inner loop meets the OD disk."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.BRepTools import BRepTools_WireExplorer, breptools
    from OCC.Core.GeomAbs import GeomAbs_Circle
    from OCC.Core.TopAbs import TopAbs_WIRE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    try:
        outer = breptools.OuterWire(occ_face)
    except _occ_errors():
        return False
    cx, cy = float(at_si[0]), float(at_si[1])
    radius = 0.5 * float(od_si)
    explorer = TopExp_Explorer(occ_face, TopAbs_WIRE)
    while explorer.More():
        wire = topods.Wire(explorer.Current())
        explorer.Next()
        try:
            if outer is not None and (not outer.IsNull()) and wire.IsSame(outer):
                continue
        except _occ_errors():
            continue
        walk = BRepTools_WireExplorer(wire)
        while walk.More():
            edge = walk.Current()
            walk.Next()
            try:
                curve = BRepAdaptor_Curve(edge)
            except _occ_errors():
                continue
            if curve.GetType() == GeomAbs_Circle:
                loc = curve.Circle().Location()
                hole_r = float(curve.Circle().Radius()) * 0.001
                hu, hv = world_to_uv(
                    frame, (loc.X() * 0.001, loc.Y() * 0.001, loc.Z() * 0.001))
                if math.hypot(hu - cx, hv - cy) < radius + hole_r - 1e-9:
                    return True
                continue
            u0, u1 = curve.FirstParameter(), curve.LastParameter()
            for i in range(9):
                t = u0 + (u1 - u0) * i / 8.0
                pt = curve.Value(t)
                uu, vv = world_to_uv(
                    frame, (pt.X() * 0.001, pt.Y() * 0.001, pt.Z() * 0.001))
                if math.hypot(uu - cx, vv - cy) <= radius + 1e-9:
                    return True
    return False


def _occ_disk_on_face(part, face_id, at_si, od_si, frame):
    """``True``/``False`` if the OD disk is on the OCC face; ``None`` if unknown.

    True face-vs-disk containment: the centre must sit on the face,
    no inner wire (hole / notch) may meet the disk, and the common
    of the disk with the host face must keep the disk's area
    (relative tolerance ``_DISK_AREA_REL_TOL`` of the disk).
    Centre-plus-rim samples miss a small hole under the annulus.
    An OCC exception, a missing disk, or a non-positive disk
    area is a refusal (``False``), not a fall-through to the
    hole-blind outline.
    """
    try:
        named = part.named_face(face_id)
        occ_face = named.occ_face()
    except _occ_errors():
        return None
    if occ_face is None:
        return None
    try:
        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common
    except ImportError:
        return None
    origin, ax_x, ax_y, _normal = frame
    world = _vec_add(
        origin,
        _vec_add(_vec_scale(ax_x, float(at_si[0])),
                 _vec_scale(ax_y, float(at_si[1]))),
    )
    try:
        if not _occ_point_on_face(occ_face, world):
            return False
        if _inner_wire_overlaps_disk(occ_face, frame, at_si, od_si):
            return False
        disk = _make_disk_face_mm(frame, at_si, od_si)
        if disk is None:
            return False
        op = BRepAlgoAPI_Common(disk, occ_face)
        op.Build()
        if not op.IsDone():
            return False
        disk_area = _face_area_mm2(disk)
        common_area = _face_area_mm2(op.Shape())
        if disk_area <= 0.0:
            return False
        return common_area >= disk_area * (1.0 - _DISK_AREA_REL_TOL)
    except _occ_errors():
        # Refuse rather than returning None (that falls through to
        # the hole-blind creating-sketch outline).
        return False


def _pnt_to_uv(frame, pnt):
    return world_to_uv(frame, (pnt.X() * 0.001, pnt.Y() * 0.001, pnt.Z() * 0.001))


def _sample_curve_uv(curve, frame, u0, u1, *, count):
    pts = []
    if count < 2:
        count = 2
    for i in range(count):
        t = u0 + (u1 - u0) * i / (count - 1)
        pts.append(_pnt_to_uv(frame, curve.Value(t)))
    return pts


def _outer_wire_ring_uv(occ_face, frame):
    """Outer-wire profile in UV. Arcs are sampled; they are not chorded."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.BRepTools import BRepTools_WireExplorer, breptools
    from OCC.Core.GeomAbs import GeomAbs_Circle, GeomAbs_Line
    from OCC.Core.TopAbs import TopAbs_REVERSED

    try:
        wire = breptools.OuterWire(occ_face)
    except _occ_errors():
        return None
    if wire is None or wire.IsNull():
        return None
    pieces = []
    full_circle = None
    explorer = BRepTools_WireExplorer(wire)
    while explorer.More():
        edge = explorer.Current()
        explorer.Next()
        try:
            curve = BRepAdaptor_Curve(edge)
        except _occ_errors():
            continue
        u0, u1 = curve.FirstParameter(), curve.LastParameter()
        try:
            if edge.Orientation() == TopAbs_REVERSED:
                u0, u1 = u1, u0
        except _occ_errors():
            pass
        kind = curve.GetType()
        if kind == GeomAbs_Circle:
            circ = curve.Circle()
            radius = float(circ.Radius()) * 0.001
            loc = circ.Location()
            center = world_to_uv(
                frame, (loc.X() * 0.001, loc.Y() * 0.001, loc.Z() * 0.001))
            span = abs(u1 - u0)
            if span >= 2.0 * math.pi - 1e-6:
                full_circle = ('disc', (center[0], center[1], radius))
                continue
            n = max(12, int(math.ceil(24.0 * span / math.pi)))
            pieces.append(_sample_curve_uv(curve, frame, u0, u1, count=n + 1))
            continue
        if kind == GeomAbs_Line:
            pieces.append(_sample_curve_uv(curve, frame, u0, u1, count=2))
            continue
        pieces.append(_sample_curve_uv(curve, frame, u0, u1, count=17))
    if full_circle is not None and not pieces:
        return full_circle
    ring = []
    for piece in pieces:
        if not piece:
            continue
        if not ring:
            ring.extend(piece)
            continue
        if math.hypot(piece[0][0] - ring[-1][0],
                      piece[0][1] - ring[-1][1]) <= 1e-9:
            ring.extend(piece[1:])
        else:
            ring.extend(piece)
    if len(ring) >= 2 and math.hypot(
            ring[0][0] - ring[-1][0], ring[0][1] - ring[-1][1]) <= 1e-9:
        ring = ring[:-1]
    if len(ring) < 3:
        return None
    return 'polygon', ring


def _edges_to_ring_uv(edges, frame, occ_face=None):
    """Outer-wire ring in UV. Never walks an inner loop or chords an arc.

    ``named.edges`` mixes the outer wire with hole edges and stores
    only endpoints, so a circular edge collapses to a zero-length
    chord. The OCC face's ``OuterWire`` is the outline.
    """
    if occ_face is None:
        for edge in edges or ():
            parent = getattr(edge, 'parent_face', None)
            getter = getattr(parent, 'occ_face', None) if parent is not None else None
            if not callable(getter):
                continue
            try:
                occ_face = getter()
            except _occ_errors():
                occ_face = None
            if occ_face is not None:
                break
    if occ_face is None:
        return None
    return _outer_wire_ring_uv(occ_face, frame)


def _extrude_side_outline(part, face_id, frame):
    """Rectangle of an extrude ``.side_N`` in ``frame`` UV, or ``None``."""
    ident = str(face_id)
    marker = '.side_'
    if marker not in ident:
        return None
    stem, _, tail = ident.partition(marker)
    try:
        index = int(tail.split('.')[0])
    except ValueError:
        return None
    created_by = None
    try:
        created_by = part.named_face(face_id).created_by
    except _occ_errors():
        return None
    node = None
    for feat in getattr(part, '_features', ()) or ():
        if getattr(feat, 'name', None) == created_by:
            node = feat
            break
    if node is None or getattr(node, 'kind', None) != 'extrude':
        return None
    if _later_cuts(part, created_by):
        return None
    sketch, plane_obj = _lookup_feature_sketch(part, created_by)
    profile = sketch_profile_si(sketch)
    if profile is None or profile[0] != 'polygon':
        return None
    ring = profile[1]
    if index < 0 or index >= len(ring):
        return None
    a = ring[index]
    b = ring[(index + 1) % len(ring)]
    depth = (getattr(node, 'params', None) or {}).get('depth_si')
    if depth is None:
        return None
    from kenforma.geometry.sketch_frame import sketch_plane_frame

    plane = sketch_plane_frame(plane_obj)
    if plane is None:
        return None
    n = _unit(plane.normal)
    if n is None:
        return None
    def _lift(uv, along=0.0):
        return _vec_add(
            plane.origin,
            _vec_add(
                _vec_add(_vec_scale(plane.ax_x, uv[0]),
                         _vec_scale(plane.ax_y, uv[1])),
                _vec_scale(n, along),
            ),
        )
    corners = [
        _lift(a, 0.0), _lift(b, 0.0),
        _lift(b, float(depth)), _lift(a, float(depth)),
    ]
    pts = [world_to_uv(frame, p) for p in corners]
    return 'polygon', pts


def face_outline_si(part, face_id):
    """This face's own outer wire in authoring UV, or ``None``.

    Uses the OCC face (holes and later cuts included) when the
    binder can match it. Otherwise a cap uses the creating sketch
    only when no later cut has edited the face, and an extrude
    ``.side_N`` uses that side's own rectangle — never the cap
    sketch. ``None`` means the outline cannot be proven.
    """
    frame = face_uv_frame(part, face_id)
    if frame is None:
        return None
    occ_face = None
    edges = ()
    try:
        named = part.named_face(face_id)
        occ_face = named.occ_face()
        edges = named.edges
    except _occ_errors():
        occ_face = None
        edges = ()
    walked = _edges_to_ring_uv(edges, frame, occ_face=occ_face)
    if walked is not None:
        return walked
    created_by = None
    try:
        created_by = part.named_face(face_id).created_by
    except _occ_errors():
        created_by = None
    ident = str(face_id)
    if '.side_' in ident:
        return _extrude_side_outline(part, face_id, frame)
    if _later_cuts(part, created_by):
        return None
    return face_profile_si(part, face_id)


def check_boss_on_face(name, part, face_id, at_si, od_si) -> None:
    """Refuse a boss whose OD disk is off or overhangs the host face.

    Containment is against **this face's** outline (side faces and
    later cuts included). An unresolvable outline is a refusal.
    """
    from kenforma.geometry._propagation import (
        _disc_in_polygon, _point_on_or_in_ring,
    )

    frame = face_uv_frame(part, face_id)
    if frame is not None:
        occ = _occ_disk_on_face(part, face_id, at_si, od_si, frame)
        if occ is True:
            return
        if occ is False:
            cx, cy = float(at_si[0]), float(at_si[1])
            profile = face_outline_si(part, face_id)
            if profile is not None and profile[0] == 'polygon':
                if not _point_on_or_in_ring(cx, cy, profile[1]):
                    raise ValueError(OFF_FACE.format(name=name, face=face_id))
            raise ValueError(OVERHANGING.format(name=name, face=face_id))

    profile = face_outline_si(part, face_id)
    if profile is None:
        msg = NO_OUTLINE.format(name=name, face=face_id)
        reg = getattr(part, '_face_registry', None)
        upstream_err = getattr(reg, '_cached_compound_error', None) if reg is not None else None
        if upstream_err:
            msg = f'{msg} (upstream build error: {upstream_err})'
        raise ValueError(msg)
    cx, cy = float(at_si[0]), float(at_si[1])
    radius = 0.5 * float(od_si)
    if profile[0] == 'disc':
        hx, hy, hr = profile[1]
        dist = math.hypot(cx - hx, cy - hy)
        if dist > hr + 1e-12:
            raise ValueError(OFF_FACE.format(name=name, face=face_id))
        if dist + radius > hr + 1e-9:
            raise ValueError(OVERHANGING.format(name=name, face=face_id))
        return
    if profile[0] != 'polygon':
        raise ValueError(NO_OUTLINE.format(name=name, face=face_id))
    ring = profile[1]
    if not _point_on_or_in_ring(cx, cy, ring):
        raise ValueError(OFF_FACE.format(name=name, face=face_id))
    if not _disc_in_polygon((cx, cy, radius), ring):
        raise ValueError(OVERHANGING.format(name=name, face=face_id))


def resolve_boss_frame(part, face_id, at_si):
    """World origin / axes for the boss, in SI metres.

    ``at_si`` is the (x, y) point in the face's authoring UV
    (:func:`face_uv_frame`), not the centroid-origin sketch frame.
    """
    frame = face_uv_frame(part, face_id)
    if frame is None:
        return None
    origin, ax_x, ax_y, normal = frame
    ax, ay = at_si
    world = _vec_add(
        origin,
        _vec_add(_vec_scale(ax_x, float(ax)),
                 _vec_scale(ax_y, float(ay))),
    )
    return world, ax_x, ax_y, normal


def _shape_ok(shape) -> bool:
    if shape is None:
        return False
    try:
        if shape.IsNull():
            return False
    except _occ_errors():
        return False
    return True


def _make_cylinder(origin_mm, normal, radius_mm, height_mm):
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    ax = gp_Ax2(gp_Pnt(*origin_mm), gp_Dir(*normal))
    return BRepPrimAPI_MakeCylinder(ax, float(radius_mm), float(height_mm)).Shape()


def _make_fin(origin_mm, radial, _tangent, normal, start_mm, end_mm,
              half_w_mm, height_mm):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Ax3, gp_Dir, gp_Pnt, gp_Trsf

    if float(end_mm) <= float(start_mm) or float(half_w_mm) <= 0.0:
        raise MountingBossBuildError(NULL_FINS)
    box = BRepPrimAPI_MakeBox(
        gp_Pnt(float(start_mm), -float(half_w_mm), 0.0),
        gp_Pnt(float(end_mm), float(half_w_mm), float(height_mm)),
    ).Shape()
    target = gp_Ax3(
        gp_Pnt(*origin_mm),
        gp_Dir(*normal),
        gp_Dir(*radial),
    )
    trsf = gp_Trsf()
    trsf.SetTransformation(target, gp_Ax3())
    return BRepBuilderAPI_Transform(box, trsf, True).Shape()


def _n_solids(shape) -> int:
    if not _shape_ok(shape):
        return 0
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer

    explorer = TopExp_Explorer(shape, TopAbs_SOLID)
    count = 0
    while explorer.More():
        count += 1
        explorer.Next()
    return count


def _brep_valid(shape) -> bool:
    if not _shape_ok(shape):
        return False
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    return bool(BRepCheck_Analyzer(shape).IsValid())


def _fuse_shapes(evaluator, base, extra):
    if not _shape_ok(extra):
        raise MountingBossBuildError(NULL_FINS)
    if not _shape_ok(base):
        return extra
    fused = evaluator._fuse(base, extra)
    if not _shape_ok(fused):
        raise MountingBossBuildError(NULL_FINS)
    return fused


def build_mounting_boss_solid(evaluator, node, params, current_solid):
    """OCC solid for ``kind='mounting_boss'``, in millimetres, or raise.

    Returns the updated accumulator (boss fused onto ``current_solid``).
    """
    require_occ()
    name = getattr(node, 'name', 'mounting_boss')
    part = getattr(evaluator, '_part', None)
    face_id = params.get('face')
    at = params.get('at_si') or (0.0, 0.0)
    od_si = params.get('od_si')
    id_si = params.get('id_si')
    height_si = params.get('height_si')
    try:
        fins = check_fins(params.get('fins', 4))
        check_diameters(name, od_si, id_si, height_si)
        check_fin_geometry(od_si, id_si, fins)
    except (ValueError, TypeError) as exc:
        raise MountingBossBuildError(str(exc)) from exc
    if part is None or not face_id:
        raise MountingBossBuildError(NOT_PLANAR.format(name=name, face=face_id))
    frame = resolve_boss_frame(part, str(face_id), at)
    if frame is None:
        raise MountingBossBuildError(NOT_PLANAR.format(name=name, face=face_id))
    origin, ax_x, ax_y, normal = frame
    origin_mm = tuple(c * 1000.0 for c in origin)
    r_od_mm = 0.5 * float(od_si) * 1000.0
    r_id_mm = 0.5 * float(id_si) * 1000.0
    height_mm = float(height_si) * 1000.0
    try:
        outer = _make_cylinder(origin_mm, normal, r_od_mm, height_mm)
        inner = _make_cylinder(
            origin_mm, normal, r_id_mm,
            height_mm + BORE_OVERSHOOT_SI * 1000.0)
    except _occ_errors() as exc:
        raise MountingBossBuildError(
            f"'{name}': mounting_boss cylinder failed: "
            f"{type(exc).__name__}: {exc}."
        ) from exc
    except Exception as exc:
        # K4: unexpected non-OCC errors must stay loud. Catching
        # only _occ_errors() let AttributeError reach the evaluator
        # skip handler and return the plate without the boss.
        raise MountingBossBuildError(
            f"'{name}': mounting_boss cylinder failed: "
            f"{type(exc).__name__}: {exc}."
        ) from exc
    if not _shape_ok(outer):
        raise MountingBossBuildError(NO_SOLID.format(name=name))
    boss = evaluator._cut(outer, inner)
    if not _shape_ok(boss):
        raise MountingBossBuildError(NO_SOLID.format(name=name))
    start, end, half = fin_dims_si(od_si, id_si)
    start_mm, end_mm, half_mm = start * 1000.0, end * 1000.0, half * 1000.0
    for i in range(fins):
        angle = 2.0 * math.pi * i / fins
        radial = _unit(_vec_add(
            _vec_scale(ax_x, math.cos(angle)),
            _vec_scale(ax_y, math.sin(angle)),
        ))
        tangent = _unit(_cross(normal, radial)) if radial is not None else None
        if radial is None or tangent is None:
            raise MountingBossBuildError(NULL_FINS)
        try:
            fin = _make_fin(
                origin_mm, radial, tangent, normal,
                start_mm, end_mm, half_mm, height_mm)
        except MountingBossBuildError:
            raise
        except _occ_errors() as exc:
            raise MountingBossBuildError(
                f"'{name}': mounting_boss fin {i} failed: "
                f"{type(exc).__name__}: {exc}."
            ) from exc
        except Exception as exc:
            raise MountingBossBuildError(
                f"'{name}': mounting_boss fin {i} failed: "
                f"{type(exc).__name__}: {exc}."
            ) from exc
        if not _shape_ok(fin):
            raise MountingBossBuildError(NULL_FINS)
        boss = _fuse_shapes(evaluator, boss, fin)
    if not _shape_ok(boss):
        raise MountingBossBuildError(NO_SOLID.format(name=name))
    evaluator._cache_seed_shape(name, boss, additive=True, node=node)
    fused = evaluator._fuse(current_solid, boss)
    if not _shape_ok(fused) or not _brep_valid(fused):
        raise MountingBossBuildError(NO_SOLID.format(name=name))
    n_solids = _n_solids(fused)
    if n_solids > 1:
        raise MountingBossBuildError(DISJOINT.format(name=name, n=n_solids))
    return fused
