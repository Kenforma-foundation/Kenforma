"""SolidWorks-parity extrude / cut_extrude up-to targets.

``Part.extrude`` and ``Part.cut_extrude`` share this path. Legacy
string ``up_to`` tokens (``'next'``, ``'all'``, a face name stored
as text) are left alone so existing files keep their params. A
``NamedFace``, ``up_to_vertex``, or ``up_to_body`` is resolved to
``depth_si`` here — the evaluator and the GPU compiler already
build a blind throw from that number.

``up_to_body`` is that feature's own solid, not the accumulated
part body. Later cuts and fusions are not applied. The first
contact over the profile must be a single plane perpendicular
to the extrude direction, covering the whole footprint. A
slanted, curved, or stepped hit cannot be a flat ``depth_si``
without a gap or a push-in, so those refuse. A cylinder or
cone wall whose axis runs alongside the throw is a side, not
an end-on hit.
"""

from __future__ import annotations

from kenforma.geometry.face import NamedFace

#: Repo length floor (SI metres). ``max(1e-9, 1e-9 × scale)``.
LENGTH_TOL_FLOOR_SI = 1e-9
#: Relative length term; scale is a bbox / origin length in metres.
LENGTH_TOL_RELATIVE = 1e-9
#: Angular tolerance on ``| |n·d| − 1 |`` (unit vectors).
ANGLE_TOL = 1e-9
#: Through-all prism length when the target bbox is empty (metres).
_BODY_THROW_SI = 10.0


def length_tol_si(scale: float) -> float:
    """Scale-aware length tolerance: ``max(1e-9 m, 1e-9 × |scale|)``."""
    return max(LENGTH_TOL_FLOOR_SI, LENGTH_TOL_RELATIVE * abs(float(scale)))


def _scale_of(*items) -> float:
    """Largest absolute metre from points, lengths, or ``None``."""
    scale = 0.0
    for item in items:
        if item is None:
            continue
        if isinstance(item, (int, float)):
            scale = max(scale, abs(float(item)))
            continue
        scale = max(
            scale,
            abs(float(item[0])),
            abs(float(item[1])),
            abs(float(item[2])),
        )
    return scale


def _tol_for(*items) -> float:
    return length_tol_si(_scale_of(*items))


def _method_refusals(method: str) -> dict[str, str]:
    return {
        'depth': f"{method} refuses depth combined with up_to.",
        'multiple': f"{method} refuses multiple up_to kwargs.",
        'not_reached': (
            f"{method} refuses a face not reached by the extrude "
            f"direction."
        ),
        'nonplanar': f"{method} refuses a non-planar up_to face.",
        'offset': (
            f"{method} refuses a negative offset beyond the target."
        ),
        'nonperp': (
            f"{method} refuses an up_to face that is not "
            f"perpendicular to the extrude direction."
        ),
        'occ': f"{method} refuses up_to_body without pythonocc-core.",
        'inside': (
            f"{method} refuses up_to_body when the profile starts "
            f"inside the target body."
        ),
        'zero': f"{method} refuses a zero depth.",
        'offset_orphan': (
            f"{method} refuses offset without an up_to target."
        ),
        'symmetric': (
            f"{method} refuses symmetric combined with up_to."
        ),
        'body_nonplanar': (
            f"{method} refuses a non-planar up_to_body contact."
        ),
        'body_nonperp': (
            f"{method} refuses an up_to_body contact that is not "
            f"perpendicular to the extrude direction."
        ),
        'body_not_single': (
            f"{method} refuses up_to_body when the first contact "
            f"is not a single plane over the profile."
        ),
    }


EXTRUDE_DEPTH_WITH_UP_TO = _method_refusals('Part.extrude')['depth']
EXTRUDE_MULTIPLE_UP_TO = _method_refusals('Part.extrude')['multiple']
EXTRUDE_FACE_NOT_REACHED = _method_refusals('Part.extrude')['not_reached']
EXTRUDE_NONPLANAR_UP_TO_FACE = _method_refusals('Part.extrude')['nonplanar']
EXTRUDE_NEGATIVE_OFFSET_BEYOND_TARGET = (
    _method_refusals('Part.extrude')['offset']
)
EXTRUDE_NONPERPENDICULAR_UP_TO_FACE = (
    _method_refusals('Part.extrude')['nonperp']
)
EXTRUDE_UP_TO_BODY_NEEDS_OCC = _method_refusals('Part.extrude')['occ']
EXTRUDE_UP_TO_BODY_PROFILE_INSIDE = (
    _method_refusals('Part.extrude')['inside']
)
EXTRUDE_OFFSET_WITHOUT_UP_TO = (
    _method_refusals('Part.extrude')['offset_orphan']
)
EXTRUDE_SYMMETRIC_WITH_UP_TO = (
    _method_refusals('Part.extrude')['symmetric']
)
EXTRUDE_UP_TO_BODY_NONPLANAR = (
    _method_refusals('Part.extrude')['body_nonplanar']
)
EXTRUDE_UP_TO_BODY_NONPERPENDICULAR = (
    _method_refusals('Part.extrude')['body_nonperp']
)
EXTRUDE_UP_TO_BODY_NOT_SINGLE_PLANE = (
    _method_refusals('Part.extrude')['body_not_single']
)

CUT_EXTRUDE_DEPTH_WITH_UP_TO = _method_refusals('Part.cut_extrude')['depth']
CUT_EXTRUDE_MULTIPLE_UP_TO = _method_refusals('Part.cut_extrude')['multiple']
CUT_EXTRUDE_FACE_NOT_REACHED = (
    _method_refusals('Part.cut_extrude')['not_reached']
)
CUT_EXTRUDE_NONPLANAR_UP_TO_FACE = (
    _method_refusals('Part.cut_extrude')['nonplanar']
)
CUT_EXTRUDE_NEGATIVE_OFFSET_BEYOND_TARGET = (
    _method_refusals('Part.cut_extrude')['offset']
)
CUT_EXTRUDE_NONPERPENDICULAR_UP_TO_FACE = (
    _method_refusals('Part.cut_extrude')['nonperp']
)
CUT_EXTRUDE_UP_TO_BODY_NEEDS_OCC = (
    _method_refusals('Part.cut_extrude')['occ']
)
CUT_EXTRUDE_UP_TO_BODY_PROFILE_INSIDE = (
    _method_refusals('Part.cut_extrude')['inside']
)
CUT_EXTRUDE_ZERO_DEPTH = _method_refusals('Part.cut_extrude')['zero']
CUT_EXTRUDE_OFFSET_WITHOUT_UP_TO = (
    _method_refusals('Part.cut_extrude')['offset_orphan']
)
CUT_EXTRUDE_SYMMETRIC_WITH_UP_TO = (
    _method_refusals('Part.cut_extrude')['symmetric']
)
CUT_EXTRUDE_UP_TO_BODY_NONPLANAR = (
    _method_refusals('Part.cut_extrude')['body_nonplanar']
)
CUT_EXTRUDE_UP_TO_BODY_NONPERPENDICULAR = (
    _method_refusals('Part.cut_extrude')['body_nonperp']
)
CUT_EXTRUDE_UP_TO_BODY_NOT_SINGLE_PLANE = (
    _method_refusals('Part.cut_extrude')['body_not_single']
)


def _dot(a, b) -> float:
    return float(a[0]) * float(b[0]) + float(a[1]) * float(b[1]) + float(
        a[2]) * float(b[2])


def _sub(a, b) -> tuple[float, float, float]:
    return (float(a[0]) - float(b[0]),
            float(a[1]) - float(b[1]),
            float(a[2]) - float(b[2]))


def _scale(v, s) -> tuple[float, float, float]:
    return (float(v[0]) * s, float(v[1]) * s, float(v[2]) * s)


def _occ_available() -> bool:
    from kenforma.export._step.occ_util import _occ_available as _check
    return bool(_check())


def is_face_target(up_to) -> bool:
    """True when ``up_to`` is a ``NamedFace`` (``part.face(...)``)."""
    return isinstance(up_to, NamedFace)


def count_up_to_kwargs(up_to, up_to_vertex, up_to_body) -> int:
    return sum(
        1 for value in (up_to, up_to_vertex, up_to_body)
        if value is not None
    )


def refuse_up_to_combos(
    *,
    method: str,
    depth,
    depth_1=None,
    depth_2=None,
    up_to=None,
    up_to_vertex=None,
    up_to_body=None,
    offset=None,
    symmetric=False,
) -> None:
    """Authoring-time combo refusals. Runs before a name is consumed."""
    messages = _method_refusals(method)
    if count_up_to_kwargs(up_to, up_to_vertex, up_to_body) > 1:
        raise ValueError(messages['multiple'])
    has_depth = any(slot is not None for slot in (depth, depth_1, depth_2))
    has_target = (
        is_face_target(up_to)
        or up_to_vertex is not None
        or up_to_body is not None
    )
    if has_depth and has_target:
        raise ValueError(messages['depth'])
    if offset is not None and not has_target:
        raise ValueError(messages['offset_orphan'])
    if symmetric and has_target:
        raise ValueError(messages['symmetric'])


def refuse_zero_depth(depth_si, *, method: str) -> None:
    """Refuse an explicit non-positive authored depth."""
    if depth_si is not None and float(depth_si) <= 0.0:
        raise ValueError(_method_refusals(method)['zero'])


def _offset_si(part, offset, *, method: str) -> float:
    if offset is None:
        return 0.0
    if offset == 0:
        return 0.0
    return float(part._to_si_length(
        offset, _method=method, _arg_name='offset'))


def _sketch_origin_normal(part, sketch, *, method: str):
    plane = part._plane_for_sketch(sketch)
    if plane is None:
        raise ValueError(
            f"{method} needs a sketch on a plane to resolve an "
            f"up-to target."
        )
    return part._plane_origin_normal(plane, method=method)


def _extrude_direction(normal, direction_str):
    from kenforma.geometry._propagation import parse_axis_string

    n = tuple(float(c) for c in normal)
    try:
        dir_vec = parse_axis_string(direction_str)
    except ValueError:
        return n
    dot = _dot(n, dir_vec)
    if dot < -0.5:
        return _scale(n, -1.0)
    return n


def _apply_offset(
    reach: float, offset_si: float, *, method: str, origin, target,
) -> float:
    messages = _method_refusals(method)
    tol = _tol_for(origin, target, reach, offset_si)
    if offset_si < 0.0 and (-offset_si) + tol >= reach:
        raise ValueError(messages['offset'])
    return float(reach) + float(offset_si)


def _reach_face(part, face, origin, direction, *, method: str) -> float:
    from kenforma.geometry.face_frame import named_face_frame
    from kenforma.geometry.reference import unit

    messages = _method_refusals(method)
    ident = face.identifier if isinstance(face, NamedFace) else str(face)
    ident = part.named_face(ident).identifier
    frame = named_face_frame(part, ident)
    if frame is None or not getattr(frame, 'is_plane', False):
        raise ValueError(messages['nonplanar'])
    face_n = unit(frame.normal, code='zero_normal')
    denom = _dot(direction, face_n)
    if abs(abs(denom) - 1.0) > ANGLE_TOL:
        raise ValueError(messages['nonperp'])
    reach = _dot(_sub(frame.point, origin), face_n) / denom
    tol = _tol_for(origin, frame.point, reach)
    if reach <= tol:
        raise ValueError(messages['not_reached'])
    return float(reach)


def _reach_vertex(part, vertex, origin, direction, *, method: str) -> float:
    messages = _method_refusals(method)
    point = part._resolve_ref_point(
        vertex, method=method, arg='up_to_vertex')
    reach = _dot(_sub(point, origin), direction)
    tol = _tol_for(origin, point, reach)
    if reach <= tol:
        raise ValueError(messages['not_reached'])
    return float(reach)


def _body_node(part, body, *, method: str):
    if getattr(body, 'kind', None) and getattr(body, 'name', None):
        node = body
    else:
        node = part.get_feature(str(getattr(body, 'name', body)))
    if node is None:
        raise ValueError(
            f"{method}(up_to_body=...) has no feature {body!r}."
        )
    return node


def _evaluator_for(part):
    from kenforma.export.step import FeatureEvaluator

    evaluator = FeatureEvaluator(part)
    evaluator._sketches_by_name = {}
    evaluator._path_by_name = {}
    evaluator._seed_shapes = {}
    for feature in part._features:
        if feature.kind == 'sketch':
            sketch = feature.params.get('sketch')
            plane_obj = feature.params.get('plane_obj')
            if sketch is not None:
                evaluator._sketches_by_name[sketch.name] = (
                    sketch, plane_obj)
            evaluator._sketches_by_name[feature.name] = (
                sketch, plane_obj)
        elif feature.kind in ('helix', 'polyline_path'):
            evaluator._path_by_name[feature.name] = feature
    return evaluator


def _shape_vertices_mm(shape):
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_VERTEX
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    seen: set[tuple[float, float, float]] = set()
    points = []
    explorer = TopExp_Explorer(shape, TopAbs_VERTEX)
    while explorer.More():
        point = BRep_Tool.Pnt(topods.Vertex(explorer.Current()))
        coord = (
            round(point.X(), 9),
            round(point.Y(), 9),
            round(point.Z(), 9),
        )
        if coord not in seen:
            seen.add(coord)
            points.append((point.X(), point.Y(), point.Z()))
        explorer.Next()
    return points


def _profile_centroid_mm(face):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.SurfaceProperties(face, props)
    centre = props.CentreOfMass()
    return (centre.X(), centre.Y(), centre.Z())


def _shape_empty(shape) -> bool:
    if shape is None:
        return True
    try:
        if shape.IsNull():
            return True
    except Exception:
        return True
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_VERTEX
    from OCC.Core.TopExp import TopExp_Explorer

    for kind in (TopAbs_FACE, TopAbs_EDGE, TopAbs_VERTEX):
        explorer = TopExp_Explorer(shape, kind)
        if explorer.More():
            return False
    return True


def _surface_area_mm2(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.SurfaceProperties(shape, props)
    return float(props.Mass())


def _iter_faces(shape):
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        yield topods.Face(explorer.Current())
        explorer.Next()


def _profile_edge_samples_mm(face):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer

    samples = []
    explorer = TopExp_Explorer(face, TopAbs_EDGE)
    while explorer.More():
        try:
            curve = BRepAdaptor_Curve(explorer.Current())
            first = float(curve.FirstParameter())
            last = float(curve.LastParameter())
            span = last - first
            for frac in (0.25, 0.5, 0.75):
                point = curve.Value(first + frac * span)
                samples.append((point.X(), point.Y(), point.Z()))
        except Exception:
            pass
        explorer.Next()
    return samples


def _profile_mesh_nodes_mm(face):
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Copy
    from OCC.Core.BRepMesh import BRepMesh_IncrementalMesh
    from OCC.Core.TopLoc import TopLoc_Location

    try:
        copy = BRepBuilderAPI_Copy(face, True, False).Shape()
        BRepMesh_IncrementalMesh(copy, 0.5)
    except Exception:
        return []
    samples = []
    seen: set[tuple[float, float, float]] = set()
    try:
        for mesh_face in _iter_faces(copy):
            location = TopLoc_Location()
            triangulation = BRep_Tool.Triangulation(mesh_face, location)
            if triangulation is None:
                continue
            transform = location.Transformation()
            identity = location.IsIdentity()
            for index in range(1, triangulation.NbNodes() + 1):
                point = triangulation.Node(index)
                if not identity:
                    point.Transform(transform)
                coord = (
                    round(point.X(), 5),
                    round(point.Y(), 5),
                    round(point.Z(), 5),
                )
                if coord in seen:
                    continue
                seen.add(coord)
                samples.append((point.X(), point.Y(), point.Z()))
    except Exception:
        return samples
    return samples


def _region_samples_mm(face):
    samples = list(_shape_vertices_mm(face))
    try:
        samples.append(_profile_centroid_mm(face))
    except Exception:
        pass
    samples.extend(_profile_edge_samples_mm(face))
    samples.extend(_profile_mesh_nodes_mm(face))
    return samples


def _profile_starts_inside(evaluator, solid, face) -> bool:
    """True when any part of the profile region is inside the solid.

    Vertices and the centroid are not enough: an edge can cross
    into the body while those samples stay outside. The face–solid
    common and a mesh of the profile test the region.
    """
    common = evaluator._raw_common(face, solid)
    if not _shape_empty(common):
        try:
            if _surface_area_mm2(common) > 1e-6:
                return True
        except Exception:
            pass
    samples = _region_samples_mm(face)
    if not samples:
        return False
    states = evaluator._classify_points(solid, samples)
    return any(state == 'in' for state in states)


def _revolution_axis(face):
    """Unit axis of a cylinder or cone, else ``None``."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder

    try:
        surf = BRepAdaptor_Surface(face, True)
        kind = surf.GetType()
        if kind == GeomAbs_Cylinder:
            direc = surf.Cylinder().Axis().Direction()
        elif kind == GeomAbs_Cone:
            direc = surf.Cone().Axis().Direction()
        else:
            return None
        return (float(direc.X()), float(direc.Y()), float(direc.Z()))
    except Exception:
        return None


def _is_side_wall(face, direction) -> bool:
    """True for a wall that only runs alongside the extrude.

    Planes with ``|n·d| ≈ 0``, and a cylinder or cone whose axis
    is parallel to the throw, are sides — not an end-on hit.
    """
    plane = _plane_of_face(face)
    if plane is not None:
        _, face_n = plane
        return abs(_dot(direction, face_n)) <= ANGLE_TOL
    axis = _revolution_axis(face)
    if axis is None:
        return False
    return abs(abs(_dot(axis, direction)) - 1.0) <= ANGLE_TOL


def _plane_of_face(face):
    """``(point_si, unit_normal)`` for a planar face, else ``None``."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from OCC.Core.TopAbs import TopAbs_REVERSED

    surf = BRepAdaptor_Surface(face, True)
    if surf.GetType() != GeomAbs_Plane:
        return None
    plane = surf.Plane()
    loc = plane.Location()
    direc = plane.Axis().Direction()
    normal = (float(direc.X()), float(direc.Y()), float(direc.Z()))
    if face.Orientation() == TopAbs_REVERSED:
        normal = _scale(normal, -1.0)
    point_si = (loc.X() / 1000.0, loc.Y() / 1000.0, loc.Z() / 1000.0)
    return point_si, normal


def _throw_si(part, node, origin, direction) -> float:
    bbox = part.feature_bbox_si(node, include_subtractive=False)
    throw = _BODY_THROW_SI
    if bbox is None:
        return throw
    lo, hi = bbox
    corners = (
        (lo[0], lo[1], lo[2]),
        (lo[0], lo[1], hi[2]),
        (lo[0], hi[1], lo[2]),
        (lo[0], hi[1], hi[2]),
        (hi[0], lo[1], lo[2]),
        (hi[0], lo[1], hi[2]),
        (hi[0], hi[1], lo[2]),
        (hi[0], hi[1], hi[2]),
    )
    for corner in corners:
        throw = max(throw, abs(_dot(_sub(corner, origin), direction)) + 1.0)
    return throw


def _reach_body(
    part, body, sketch, origin, direction, *, method: str,
) -> float:
    """First hit of ``body``'s own solid, not the accumulated part.

    ``evaluator._apply_feature_kind(node, None)`` rebuilds that
    feature alone. Later cuts, fusions, and patterns are not
    applied.
    """
    messages = _method_refusals(method)
    if not _occ_available():
        raise ValueError(messages['occ'])
    node = _body_node(part, body, method=method)
    evaluator = _evaluator_for(part)
    solid = evaluator._apply_feature_kind(node, None)
    if solid is None:
        raise ValueError(
            f"{method}(up_to_body=...) needs a solid body, got "
            f"{node.kind!r} {node.name!r}."
        )
    sk, plane_obj = evaluator._resolve_sketch(
        {'sketch': getattr(sketch, 'name', sketch)})
    if sk is None:
        sk, plane_obj = evaluator._resolve_sketch({'sketch': sketch})
    if sk is None:
        raise ValueError(
            f"{method} needs a sketch on a plane to resolve an "
            f"up-to target."
        )
    face = evaluator._sketch_to_face(sk, plane_obj)
    if face is None:
        raise ValueError(messages['not_reached'])
    if _profile_starts_inside(evaluator, solid, face):
        raise ValueError(messages['inside'])

    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.gp import gp_Vec

    throw_mm = _throw_si(part, node, origin, direction) * 1000.0
    prism = BRepPrimAPI_MakePrism(
        face,
        gp_Vec(
            float(direction[0]) * throw_mm,
            float(direction[1]) * throw_mm,
            float(direction[2]) * throw_mm,
        ),
    )
    if not prism.IsDone():
        raise ValueError(messages['not_reached'])
    common = evaluator._raw_common(prism.Shape(), solid)
    if _shape_empty(common):
        raise ValueError(messages['not_reached'])
    return _first_hit_perp_plane_reach(
        evaluator, solid, prism.Shape(), common, face, origin, direction,
        method=method, throw_si=throw_mm / 1000.0,
    )


def _first_hit_perp_plane_reach(
    evaluator, solid, prism_shape, common, profile_face, origin, direction,
    *, method: str, throw_si: float,
) -> float:
    """Reach of the first perp-plane hit, or refuse a mixed footprint.

    A blind ``depth_si`` can only end on one plane perpendicular to
    the throw, and that plane must cover the whole profile. A
    later perp step, a slant, or a curved hit inside the footprint
    is a gap. Side walls — including a cylinder or cone whose axis
    runs alongside the throw — are skipped.
    """
    messages = _method_refusals(method)
    perp: list[tuple[float, float]] = []
    slanted = False
    curved = False

    def _note_face(occ_face, piece) -> None:
        nonlocal slanted, curved
        if _is_side_wall(occ_face, direction):
            return
        try:
            area = _surface_area_mm2(piece)
        except Exception:
            area = 0.0
        if area <= 1e-6:
            return
        plane = _plane_of_face(occ_face)
        if plane is None:
            curved = True
            return
        point_si, face_n = plane
        denom = _dot(direction, face_n)
        if abs(abs(denom) - 1.0) <= ANGLE_TOL:
            reach = _dot(_sub(point_si, origin), face_n) / denom
            perp.append((float(reach), float(area)))
            return
        slanted = True

    for body_face in _iter_faces(solid):
        piece = evaluator._raw_common(prism_shape, body_face)
        if _shape_empty(piece):
            continue
        _note_face(body_face, piece)
    if not curved and not slanted and not perp:
        for hit_face in _iter_faces(common):
            _note_face(hit_face, hit_face)

    if curved:
        raise ValueError(messages['body_nonplanar'])
    if slanted:
        raise ValueError(messages['body_nonperp'])
    tol = _tol_for(origin, throw_si, *(reach for reach, _area in perp))
    first_perp = min((reach for reach, _area in perp), default=None)
    if first_perp is None or first_perp <= tol:
        raise ValueError(messages['not_reached'])
    first_area = sum(
        area for reach, area in perp if abs(reach - first_perp) <= tol)
    try:
        profile_area = _surface_area_mm2(profile_face)
    except Exception:
        profile_area = 0.0
    area_tol = max(1e-3, 1e-6 * max(profile_area, first_area, 1.0))
    if first_area + area_tol < profile_area:
        raise ValueError(messages['body_not_single'])
    return float(first_perp)


def resolve_up_to(
    part,
    sketch,
    *,
    method: str,
    direction: str,
    up_to=None,
    up_to_vertex=None,
    up_to_body=None,
    offset=None,
) -> dict:
    """Resolve a new-style target to ``depth_si`` and stored refs.

    Returns an empty dict when there is no new-style target (legacy
    string ``up_to`` or a blind depth). Combo refusals must already
    have run.
    """
    has_target = (
        is_face_target(up_to)
        or up_to_vertex is not None
        or up_to_body is not None
    )
    if not has_target:
        return {}

    origin, normal = _sketch_origin_normal(part, sketch, method=method)
    ext_dir = _extrude_direction(normal, direction)
    offset_si = _offset_si(part, offset, method=method)

    stored: dict = {'offset_si': float(offset_si)}
    if is_face_target(up_to):
        reach = _reach_face(part, up_to, origin, ext_dir, method=method)
        stored['up_to'] = up_to.identifier
        target_pt = origin
    elif up_to_vertex is not None:
        reach = _reach_vertex(
            part, up_to_vertex, origin, ext_dir, method=method)
        token = part._datum_token(up_to_vertex)
        stored['up_to_vertex'] = (
            token if isinstance(token, str) else 'vertex'
        )
        stored['up_to'] = None
        target_pt = origin
    else:
        reach = _reach_body(
            part, up_to_body, sketch, origin, ext_dir, method=method)
        stored['up_to_body'] = str(
            getattr(up_to_body, 'name', up_to_body))
        stored['up_to'] = None
        target_pt = origin

    stored['depth_si'] = _apply_offset(
        reach, offset_si, method=method, origin=origin, target=target_pt)
    return stored
