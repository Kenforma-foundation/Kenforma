"""OCC availability, fuse cache, tolerances, and shape transforms."""

from __future__ import annotations

from kenforma.export._step import step_attr

# ── Availability check ────────────────────────────────────────────────────────

def _occ_available() -> bool:
    try:
        import OCC.Core.TopoDS  # noqa: F401
        return True
    except ImportError:
        return False


#: A cut changing volume by less than this took nothing off (smallest
#: shipped cut ~170 mm3; well above OCC volume-integration noise).
_CUT_VOLUME_EPS_MM3 = 1e-6


#: ``BRepClass3d_SolidClassifier`` tolerance for the fuse drop-check.
_FUSE_INCLUSION_TOL_MM = 1e-7


#: AABB containment slack for ``AddOptimal`` boxes. B-spline
#: ``AddOptimal(..., False, False)`` is approximate to about 1e-4 mm,
#: not the classifier's 1e-7.
_FUSE_BBOX_TOL_MM = 1e-4


#: Linear deflection (mm) for the refuse-only mesh fallback (any OUT
#: node refuses; meshed on a copy).
_FUSE_MESH_DEFLECTION_MM = 0.5


#: OCC ``HashCode`` bound (pythonocc 7; pythonocc 8 uses ``hash``).
_FUSE_SHAPE_HASH_BOUND = 2147483647


def _fuse_shape_hash(shape):
    """Bucket key for one TopoDS shape: TShape plus Location.

    Never ``id(shape)`` — a fuse wrapper and its operand can share a
    Python id across calls and mix volumes. ``HashCode`` / ``hash``
    bucket; ``IsSame`` confirms. ``None`` when the shape cannot be
    hashed; the caller then computes without caching.
    """
    try:
        tshape = shape.TShape()
        location = shape.Location()
    except Exception:
        return None
    parts = []
    hasher = getattr(tshape, 'HashCode', None)
    if callable(hasher):
        try:
            parts.append(int(hasher(_FUSE_SHAPE_HASH_BOUND)))
        except Exception:
            hasher = None
    if not parts:
        try:
            parts.append(hash(tshape))
        except Exception:
            return None
    try:
        from kenforma.geometry.located import location_fingerprint

        parts.append(location_fingerprint(location))
    except Exception:
        loc_hasher = getattr(location, 'HashCode', None)
        if callable(loc_hasher):
            try:
                parts.append(int(loc_hasher(_FUSE_SHAPE_HASH_BOUND)))
            except Exception:
                return None
        else:
            try:
                parts.append(hash(location))
            except Exception:
                return None
    return tuple(parts)


#: ``gp_Trsf.ScaleFactor()`` must be 1 before a patterned copy reuses
#: the first instance's samples, vertices, mesh or volume. A uniform
#: scale would reuse the wrong volume (factor s³).
_FUSE_RIGID_SCALE_TOL = 1e-12


#: ``gp_TrsfForm`` codes that are not a rigid direct isometry. OCC
#: order: Identity=0, Rotation=1, Translation=2, PntMirror=3,
#: Ax1Mirror=4, Ax2Mirror=5, Scale=6, CompoundTrsf=7, Other=8.
#: A mirror is also ScaleFactor −1; this set is the form-level guard.
#: Ax1Mirror is a 180° half-turn (ScaleFactor +1). Keep it here so the
#: scale check is not later loosened to "compensate" for a form that
#: is already a negative isometry in the other mirror cases.
_FUSE_MIRROR_OR_SCALE_FORMS = frozenset((3, 4, 5, 6))


def _transform_points_mm(points, trsf):
    """Apply ``gp_Trsf`` to ``(x, y, z)`` millimetre triples."""
    from OCC.Core.gp import gp_Pnt

    out = []
    for point in points:
        pnt = gp_Pnt(float(point[0]), float(point[1]), float(point[2]))
        pnt.Transform(trsf)
        out.append((float(pnt.X()), float(pnt.Y()), float(pnt.Z())))
    return out


def _trsf_form_code(form):
    """Integer ``gp_TrsfForm`` code, or ``None`` when it cannot be read."""
    if form is None:
        return None
    try:
        return int(form)
    except (TypeError, ValueError):
        pass
    value = getattr(form, 'value', None)
    if value is not None:
        try:
            return int(value() if callable(value) else value)
        except (TypeError, ValueError):
            pass
    return None


def _form_is_mirror_or_scale(form) -> bool:
    """True when ``form`` is a point/axis/plane mirror or a scale."""
    from OCC.Core import gp as gp_mod

    for name in ('gp_PntMirror', 'gp_Ax1Mirror', 'gp_Ax2Mirror', 'gp_Scale'):
        named = getattr(gp_mod, name, None)
        if named is not None and form == named:
            return True
    code = _trsf_form_code(form)
    return code in _FUSE_MIRROR_OR_SCALE_FORMS


def _placement_is_rigid(trsf) -> bool:
    """True when ``trsf`` is a ``gp_Trsf`` with scale 1 and no mirror/scale form.

    Pattern reuse inverse-transforms the first copy's samples. A
    uniform scale would reuse the wrong volume (factor s³). A mirror
    is a negative isometry (``ScaleFactor`` −1, form ``*Mirror``).
    ``gp_GTrsf`` and any unreadable placement fall back to computing
    the operand directly.
    """
    from OCC.Core.gp import gp_Trsf

    if not isinstance(trsf, gp_Trsf):
        return False
    try:
        if abs(float(trsf.ScaleFactor()) - 1.0) >= _FUSE_RIGID_SCALE_TOL:
            return False
        if _form_is_mirror_or_scale(trsf.Form()):
            return False
    except Exception:
        return False
    return True


class _FuseCallCache:
    """Per-``_validate_boolean_result`` geometry cache.

    Keyed by TShape plus Location (``HashCode`` / ``hash``, then
    ``IsSame``). Cleared at the end of that call. Patterned copies
    pass their ``gp_Trsf`` list so later instances reuse the first
    copy's samples, vertices, mesh and volume by inverse-transforming
    into that instance's frame. Reuse requires a rigid ``gp_Trsf``
    (scale 1, no mirror or scale form); otherwise the operand is
    computed directly.
    """

    def __init__(self, tools=None, placements=None):
        self._buckets = {}
        self.tools = list(tools or ())
        self.placements = list(placements or ())
        if len(self.tools) != len(self.placements):
            self.tools = []
            self.placements = []

    def get(self, shape):
        key = _fuse_shape_hash(shape)
        if key is None:
            return None
        for stored, payload in self._buckets.get(key, ()):
            try:
                if stored.IsSame(shape):
                    return payload
            except Exception:
                continue
        return None

    def put(self, shape, **fields):
        payload = self.get(shape)
        if payload is None:
            key = _fuse_shape_hash(shape)
            if key is None:
                return None
            payload = {}
            self._buckets.setdefault(key, []).append((shape, payload))
        payload.update(fields)
        return payload

    def relative_trsf(self, shape):
        """``gp_Trsf`` from the first patterned copy onto ``shape``.

        Inverse-transforms into the first instance's frame, then
        applies this copy's placement. ``None`` for the first copy,
        a shape that is not in the family, or a placement that is
        not a rigid ``gp_Trsf`` (scale ≠ 1, or a mirror/scale form).
        """
        if not self.placements:
            return None
        index = None
        for i, tool in enumerate(self.tools):
            try:
                if tool.IsSame(shape):
                    index = i
                    break
            except Exception:
                continue
        if index is None or index == 0:
            return None
        try:
            src = self.placements[0]
            dst = self.placements[index]
            if not _placement_is_rigid(src) or not _placement_is_rigid(dst):
                return None
            rel = dst.Multiplied(src.Inverted())
            if not _placement_is_rigid(rel):
                return None
            return rel
        except Exception:
            return None

    def clear(self):
        self._buckets.clear()
        self.tools.clear()
        self.placements.clear()


# ── Shape transform helpers (need OCC) ────────────────────────────────────────
#
# Per-instance transforms for pattern propagation. Both functions return
# a fresh TopoDS_Shape; the original ``shape`` is unchanged.

def _translate_shape(shape, dx: float, dy: float, dz: float):
    """Translate a TopoDS_Shape by (dx, dy, dz) millimetres.

    Uses BRepBuilderAPI_Transform with a non-copy translation, which
    is fast (the underlying B-rep is shared, only the location is
    different — OCC handles this efficiently).
    """
    from OCC.Core.gp import gp_Trsf, gp_Vec
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform

    trsf = gp_Trsf()
    trsf.SetTranslation(gp_Vec(dx, dy, dz))
    op = BRepBuilderAPI_Transform(shape, trsf, False)
    if not op.IsDone():
        raise RuntimeError(
            f"Translate failed for shape "
            f"by ({dx:.3f}, {dy:.3f}, {dz:.3f})"
        )
    return op.Shape()


def _rotate_shape(shape, ax: float, ay: float, az: float, angle_rad: float):
    """Rotate a TopoDS_Shape around an axis through the origin by
    angle_rad radians. The axis vector is (ax, ay, az) — assumed
    already unit length.
    """
    from OCC.Core.gp import gp_Trsf, gp_Ax1, gp_Pnt, gp_Dir
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform

    trsf = gp_Trsf()
    axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(ax, ay, az))
    trsf.SetRotation(axis, angle_rad)
    op = BRepBuilderAPI_Transform(shape, trsf, False)
    if not op.IsDone():
        raise RuntimeError(
            f"Rotate failed for shape "
            f"around ({ax:.3f}, {ay:.3f}, {az:.3f}) by {angle_rad:.4f} rad"
        )
    return op.Shape()


def _count_faces(shape) -> int:
    """Distinct faces on ``shape``, or 0 if there is no shape."""
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    if shape is None or getattr(shape, 'IsNull', lambda: True)():
        return 0
    seen = TopTools_IndexedMapOfShape()
    walk = TopExp_Explorer(shape, TopAbs_FACE)
    while walk.More():
        seen.Add(walk.Current())
        walk.Next()
    return seen.Size()


def _vertex_xyz(vertex):
    from OCC.Core.BRep import BRep_Tool

    point = BRep_Tool.Pnt(vertex)
    return (float(point.X()), float(point.Y()), float(point.Z()))


def _outward_normal_at_station(face, edge, station_xyz):
    """Orientation-corrected face normal at the edge station, as a 3-tuple."""
    from OCC.Core.BRepAdaptor import (
        BRepAdaptor_Curve, BRepAdaptor_Curve2d, BRepAdaptor_Surface,
    )
    from OCC.Core.BRepLProp import BRepLProp_SLProps
    from OCC.Core.TopAbs import TopAbs_REVERSED

    curve = BRepAdaptor_Curve(edge)
    u0, u1 = curve.FirstParameter(), curve.LastParameter()
    p0, p1 = curve.Value(u0), curve.Value(u1)

    def _dist2(point):
        return ((point.X() - station_xyz[0]) ** 2
                + (point.Y() - station_xyz[1]) ** 2
                + (point.Z() - station_xyz[2]) ** 2)

    u = u0 if _dist2(p0) <= _dist2(p1) else u1
    c2d = BRepAdaptor_Curve2d(edge, face)
    cu0, cu1 = c2d.FirstParameter(), c2d.LastParameter()
    if abs(cu0 - u0) <= 1e-9 and abs(cu1 - u1) <= 1e-9:
        u2d = u
    else:
        u2d = cu0 if abs(u - u0) <= abs(u - u1) else cu1
    uv = c2d.Value(u2d)
    props = BRepLProp_SLProps(
        BRepAdaptor_Surface(face, True), uv.X(), uv.Y(), 1, 1e-6)
    if not props.IsNormalDefined():
        return None
    normal = props.Normal()
    if face.Orientation() == TopAbs_REVERSED:
        normal.Reverse()
    return (float(normal.X()), float(normal.Y()), float(normal.Z()))


def _outward_normal_angle(face_a, face_b, edge, station_xyz) -> float:
    import math

    at_station = step_attr(
        '_outward_normal_at_station', _outward_normal_at_station)
    n1 = at_station(face_a, edge, station_xyz)
    n2 = at_station(face_b, edge, station_xyz)
    if n1 is None or n2 is None:
        raise RuntimeError('outward face normal is undefined at the station')
    dot = n1[0] * n2[0] + n1[1] * n2[1] + n1[2] * n2[2]
    if dot > 1.0:
        dot = 1.0
    elif dot < -1.0:
        dot = -1.0
    return math.acos(dot)


def _edge_as_oriented_in_face(face, edge):
    """The ``IsSame(E)`` occurrence in ``face``, carrying that wire's orientation."""
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    walk = TopExp_Explorer(face, TopAbs_EDGE)
    while walk.More():
        current = walk.Current()
        if current.IsSame(edge):
            return topods.Edge(current)
        walk.Next()
    return edge


def _wire_edges_are_lines(wire) -> bool:
    """True when every edge of ``wire`` is a straight ``GeomAbs_Line``."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.BRepTools import BRepTools_WireExplorer
    from OCC.Core.GeomAbs import GeomAbs_Line

    explorer = BRepTools_WireExplorer(wire)
    if not explorer.More():
        return False
    while explorer.More():
        if BRepAdaptor_Curve(explorer.Current()).GetType() != GeomAbs_Line:
            return False
        explorer.Next()
    return True


def _closed_valid_solid(solid) -> bool:
    """True when ``solid`` is a valid closed solid (analyzer + closed shell)."""
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.TopAbs import TopAbs_SHELL
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    if solid is None or getattr(solid, 'IsNull', lambda: True)():
        return False
    try:
        if not BRepCheck_Analyzer(solid).IsValid():
            return False
        walk = TopExp_Explorer(solid, TopAbs_SHELL)
        if not walk.More():
            return False
        if not topods.Shell(walk.Current()).Closed():
            return False
    except Exception:
        return False
    return True


def _planar_ruled_polygon(wires):
    """Sewn solid of two straight polygonal sections and planar side quads.

    None when either wire has a non-line edge, the wires are not
    equal closed polygons, a quad is not planar, sewing does not
    yield a closed valid solid, or the analyzer rejects it. The
    caller then uses ThruSections.
    """
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.BRepTools import BRepTools_WireExplorer
    from OCC.Core.TopAbs import TopAbs_SHELL, TopAbs_SOLID
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Vec

    def points(wire):
        found = []
        explorer = BRepTools_WireExplorer(wire)
        while explorer.More():
            found.append(BRep_Tool.Pnt(explorer.CurrentVertex()))
            explorer.Next()
        return found

    if len(wires) < 2:
        return None
    if not all(_wire_edges_are_lines(wire) for wire in wires[:2]):
        return None
    try:
        bottom = points(wires[0])
        top = points(wires[1])
    except Exception:
        return None
    n = len(bottom)
    if n < 3 or n != len(top):
        return None

    def shoelace(pts):
        acc = 0.0
        for i in range(n):
            acc += pts[i].X() * pts[(i + 1) % n].Y()
            acc -= pts[(i + 1) % n].X() * pts[i].Y()
        return acc

    # Opposite winding paired by index crosses the sides and the
    # ThruSections fallback of those wires is a valid solid of
    # volume 0. Reverse the top loop and keep its start next to
    # bottom[0] so the sewn quads are the prism walls.
    if shoelace(bottom) * shoelace(top) < 0.0:
        top = list(reversed(top))
        origin = bottom[0]
        shift = min(range(n), key=lambda i: origin.Distance(top[i]))
        if shift:
            top = top[shift:] + top[:shift]

    def coplanar(a, b, c, d) -> bool:
        ab = gp_Vec(a, b)
        ac = gp_Vec(a, c)
        ad = gp_Vec(a, d)
        scale = max(ab.Magnitude(), ac.Magnitude(), ad.Magnitude(), 1.0)
        return abs(ab.Dot(ac.Crossed(ad))) <= 1e-4 * scale * scale

    faces = []
    try:
        for wire in wires:
            maker = BRepBuilderAPI_MakeFace(wire)
            if not maker.IsDone():
                return None
            faces.append(maker.Face())
        for i in range(n):
            a = bottom[i]
            b = bottom[(i + 1) % n]
            c = top[(i + 1) % n]
            d = top[i]
            if not coplanar(a, b, c, d):
                return None
            poly = BRepBuilderAPI_MakePolygon(a, b, c, d, True)
            if not poly.IsDone():
                return None
            side = BRepBuilderAPI_MakeFace(poly.Wire())
            if not side.IsDone():
                return None
            faces.append(side.Face())
        sew = BRepBuilderAPI_Sewing()
        for face in faces:
            sew.Add(face)
        sew.Perform()
        sewed = sew.SewedShape()
        if sewed is None:
            return None
        kind = sewed.ShapeType()
        solid = None
        if kind == TopAbs_SOLID:
            solid = topods.Solid(sewed)
        elif kind == TopAbs_SHELL:
            maker = BRepBuilderAPI_MakeSolid()
            maker.Add(topods.Shell(sewed))
            if maker.IsDone():
                solid = maker.Solid()
        if solid is None:
            return None
        # Sewing can leave the shell inside-out. A negative volume
        # is that orientation; the geometry matches ThruSections.
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)
        if float(props.Mass()) < 0.0:
            solid.Reverse()
        if not _closed_valid_solid(solid):
            return None
        return solid
    except Exception:
        return None
    return None
