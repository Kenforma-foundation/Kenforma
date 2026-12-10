"""OCC builders for thicken, offset-face, delete-face, move-face,
and rotate-face.

The evaluator dispatches here. Authoring lives in
``kenforma.part.face_ops`` and does not import OCC.
"""

from __future__ import annotations

from kenforma.export._step.errors import FeatureBuildError, _HEAL_MAX_TOLERANCE_MM
from kenforma.export._step.occ_util import _CUT_VOLUME_EPS_MM3, _translate_shape
from kenforma.part.face_ops import (
    ANGLE_TOO_LARGE,
    AXIS_NOT_IN_PLANE,
    AXIS_SPLITS_FACE,
    DELETE_DID_NOT_HEAL,
    DELETE_WOULD_OPEN,
    FACE_THICKEN_OUTWARD_ONLY,
    IN_PLANE_MOVE,
    MIN_THICKNESS_MM,
    MOVE_FACE_COLLAPSE,
    MOVE_FACE_SLIVER,
    MOVE_FACE_UNCHANGED,
    NO_BODY_DELETE,
    NO_BODY_MOVE,
    NO_BODY_OFFSET,
    NO_BODY_ROTATE,
    NO_BODY_THICKEN_FACE,
    NO_SKETCH,
    NO_SOLID,
    NOT_A_SINGLE_SOLID,
    NOT_PLANAR,
    OFFSET_UNCHANGED,
    ROTATE_FACE_COLLAPSE,
    ROTATE_FACE_SLIVER,
    ROTATE_FACE_UNCHANGED,
    ROTATE_FACE_WALLS_NOT_SQUARE,
    THICKEN_UNCHANGED,
    ZERO_ANGLE,
    ZERO_AXIS,
    ZERO_TRANSLATE,
    rodrigues,
    signed_axis_distance,
    thickness_offsets_mm,
)


#: Kissing-fuse overlap so a slab grown from a host face is not
#: coplanar-tangent with the solid (the rib path uses the same
#: millimetre-scale overlap).
_OVERLAP_MM = 0.05

#: Offset shorter than this cannot change a solid. Below it, OCC
#: GProp noise (~1e-6·|V|) and the 1e-6 mm fuzzy boolean retry
#: look like a real volume change and would silently "succeed".
#: Prism construction already refuses ``abs(length) < 1e-9``.
_OFFSET_NOOP_MM = 1e-6

#: |n · u| above this means the axis is out of the face plane.
#: Same magnitude as the shared linear noop in this module.
_AXIS_IN_PLANE_DOT = _OFFSET_NOOP_MM

#: Origin offset along the face normal, millimetres. Shared
#: project linear 1e-4 mm (`_HEAL_MAX_TOLERANCE_MM`); also the
#: split-face vertex sign gate.
_AXIS_IN_PLANE_OFFSET_MM = _HEAL_MAX_TOLERANCE_MM


def build_thicken(evaluator, node, params, current_solid):
    """Thicken a planar sketch or a planar named face into a solid."""
    vol_before = _volume_or_zero(evaluator, current_solid)
    sketch_name = params.get('sketch')
    if sketch_name:
        tool = _thicken_from_sketch(evaluator, node, params)
        # S2/N2: the plate itself must be one valid closed solid.
        # The fuse onto an existing body may be a compound of
        # closed solids (disjoint plate + pad).
        _require_closed_solid(node, tool, faces=(), op='thicken')
        evaluator._cache_seed_shape(
            node.name, tool, additive=True, node=node)
        solid = evaluator._fuse(current_solid, tool)
        return _require_changed_solid(
            evaluator, node, solid, vol_before, op='thicken')

    if current_solid is None or current_solid.IsNull():
        raise FeatureBuildError(NO_BODY_THICKEN_FACE.format(name=node.name))
    _refuse_inward_face_thicken(node, params)
    tool = _thicken_from_faces(evaluator, node, params, current_solid)
    evaluator._cache_seed_shape(node.name, tool, additive=True, node=node)
    solid = evaluator._fuse(current_solid, tool)
    return _require_changed_solid(
        evaluator, node, solid, vol_before, op='thicken')


def build_offset_face(evaluator, node, params, current_solid):
    """Offset named planar faces of the current solid."""
    if current_solid is None or current_solid.IsNull():
        raise FeatureBuildError(NO_BODY_OFFSET.format(name=node.name))

    import math

    try:
        distance_si = float(params.get('distance_si'))
    except (TypeError, ValueError):
        distance_si = 0.0
    if not math.isfinite(distance_si) or distance_si == 0.0:
        raise FeatureBuildError(
            f"'{node.name}': offset_face distance must be non-zero, "
            f"got {params.get('distance_si')!r}."
        )
    distance_mm = distance_si * 1000.0
    vol_before = evaluator._solid_volume(current_solid)
    if abs(distance_mm) < _OFFSET_NOOP_MM:
        raise FeatureBuildError(
            OFFSET_UNCHANGED.format(name=node.name, volume=vol_before))
    faces = _resolve_op_faces(evaluator, node, params, current_solid,
                              op='offset')
    solid = current_solid
    for named, occ_face in faces:
        nx, ny, nz = _planar_normal(node, occ_face, named.identifier,
                                    op='offset_face')
        # Fuse needs a kissing overlap into the host. A cut already
        # sweeps through material; the same overlap would remove
        # extra volume.
        overlap = _OVERLAP_MM if distance_mm > 0.0 else 0.0
        tool = _prism_from_face(
            occ_face, (nx, ny, nz), distance_mm, overlap_mm=overlap)
        if distance_mm > 0.0:
            solid = evaluator._fuse(solid, tool)
        else:
            solid = evaluator._cut(solid, tool)
    return _require_changed_solid(
        evaluator, node, solid, vol_before, op='offset_face')


def build_delete_face(evaluator, node, params, current_solid):
    """Delete named faces and heal the solid."""
    if current_solid is None or current_solid.IsNull():
        raise FeatureBuildError(NO_BODY_DELETE.format(name=node.name))

    faces = _resolve_op_faces(evaluator, node, params, current_solid,
                              op='delete')
    occ_faces = [occ for _named, occ in faces]
    listed = ', '.join(named.identifier for named, _occ in faces)
    vol_before = evaluator._solid_volume(current_solid)
    try:
        shape = _defeaturing(current_solid, occ_faces)
    except FeatureBuildError:
        raise
    except Exception as exc:
        raise FeatureBuildError(
            DELETE_DID_NOT_HEAL.format(
                name=node.name, faces=listed,
                reason=f'{type(exc).__name__}: {exc}',
            )
        ) from exc

    if shape is None or shape.IsNull():
        raise FeatureBuildError(DELETE_WOULD_OPEN.format(face=listed))
    _require_closed_solid(node, shape, faces, op='delete_face')
    # A box-cap delete on OCC 8.0.1.2 can "heal" by filling the
    # opening back to the same solid. That is a no-op fill, not a
    # delete. Hard-refuse it. Fill-then-refuse (export an open
    # shell, then refuse) is a follow-up.
    vol_after = evaluator._solid_volume(shape)
    if abs(vol_after - vol_before) < 1e-3:
        raise FeatureBuildError(DELETE_WOULD_OPEN.format(face=listed))
    return shape


def build_move_face(evaluator, node, params, current_solid):
    """Translate named planar faces along their normals only (S1).

    An in-plane component beyond ``_OFFSET_NOOP_MM`` is S5. The
    prism sweeps ``n · t`` along the face normal — the same
    construction as offset-face — so an oblique vector cannot
    shear the solid.
    """
    if current_solid is None or current_solid.IsNull():
        raise FeatureBuildError(NO_BODY_MOVE.format(name=node.name))

    import math

    tx_mm, ty_mm, tz_mm = _translate_mm(node, params)
    mag_mm = math.sqrt(tx_mm * tx_mm + ty_mm * ty_mm + tz_mm * tz_mm)
    if mag_mm < _OFFSET_NOOP_MM:
        raise FeatureBuildError(ZERO_TRANSLATE.format(name=node.name))
    vol_before = evaluator._solid_volume(current_solid)
    faces = _resolve_op_faces(evaluator, node, params, current_solid,
                              op='move')
    solid = current_solid
    for named, occ_face in faces:
        nx, ny, nz = _planar_normal(node, occ_face, named.identifier,
                                    op='move_face')
        n_dot_mm = nx * tx_mm + ny * ty_mm + nz * tz_mm
        in_plane_mm = math.sqrt(max(0.0, mag_mm * mag_mm - n_dot_mm * n_dot_mm))
        if (abs(n_dot_mm) < _OFFSET_NOOP_MM
                or in_plane_mm > _OFFSET_NOOP_MM):
            raise FeatureBuildError(
                IN_PLANE_MOVE.format(
                    name=node.name, face=named.identifier))
        if n_dot_mm < 0.0:
            try:
                _refuse_inward_collapse(
                    node, named.identifier, occ_face, (nx, ny, nz),
                    solid, -n_dot_mm)
            except FeatureBuildError:
                raise
            except Exception as exc:
                raise FeatureBuildError(
                    f"'{node.name}': move_face of {named.identifier!r} "
                    f"failed ({type(exc).__name__}: {exc})."
                ) from exc
        # Fuse needs a kissing overlap into the host. A cut already
        # sweeps through material; the same overlap would remove
        # extra volume.
        overlap = _OVERLAP_MM if n_dot_mm > 0.0 else 0.0
        try:
            tool = _prism_from_face(
                occ_face, (nx, ny, nz), n_dot_mm, overlap_mm=overlap)
        except FeatureBuildError:
            raise
        except Exception as exc:
            raise FeatureBuildError(
                f"'{node.name}': move_face of {named.identifier!r} "
                f"failed ({type(exc).__name__}: {exc})."
            ) from exc
        if n_dot_mm > 0.0:
            solid = evaluator._fuse(solid, tool)
        else:
            solid = evaluator._cut(solid, tool)
    return _require_moved_solid(
        evaluator, node, solid, vol_before, faces=faces)


def build_rotate_face(evaluator, node, params, current_solid):
    """Tilt named planar faces about an in-plane axis (S2).

    Adjacent walls stay put and must be perpendicular to the
    host; a draft or chamfer neighbour is refused. The face
    plane rotates about the authored axis; a prism of the host
    face is clipped to the new plane and fused (outward) or
    cut (inward). An axis that is not in the face plane, or
    that splits the face, is refused.
    """
    if current_solid is None or current_solid.IsNull():
        raise FeatureBuildError(NO_BODY_ROTATE.format(name=node.name))

    import math

    origin_mm, axis_dir, angle = _rotate_axis_mm(node, params)
    if abs(angle) < 1e-12:
        raise FeatureBuildError(ZERO_ANGLE.format(name=node.name))
    if abs(angle) >= math.pi / 2.0:
        raise FeatureBuildError(ANGLE_TOO_LARGE.format(name=node.name))
    vol_before = evaluator._solid_volume(current_solid)
    faces = _resolve_op_faces(evaluator, node, params, current_solid,
                              op='rotate')
    solid = current_solid
    tan_a = math.tan(angle)
    for named, occ_face in faces:
        nx, ny, nz = _planar_normal(node, occ_face, named.identifier,
                                    op='rotate_face')
        normal = (nx, ny, nz)
        _refuse_axis_not_in_plane(
            node, named.identifier, occ_face, normal, origin_mm, axis_dir)
        _refuse_adjacent_not_square(
            node, named.identifier, occ_face, normal, solid)
        stations = _face_axis_stations_mm(
            occ_face, origin_mm, axis_dir, normal)
        distances = [d for _point, d in stations]
        _refuse_axis_splits_face(
            node, named.identifier, distances)
        max_abs_d = max((abs(d) for d in distances), default=0.0)
        lever_mm = max_abs_d * abs(tan_a)
        if lever_mm < _OFFSET_NOOP_MM:
            raise FeatureBuildError(
                ROTATE_FACE_UNCHANGED.format(
                    name=node.name, volume=vol_before))
        inward_pairs = [
            (point, max(0.0, -d * tan_a)) for point, d in stations]
        inward_mm = max((drop for _point, drop in inward_pairs), default=0.0)
        if inward_mm > _OFFSET_NOOP_MM:
            far_point = max(inward_pairs, key=lambda item: item[1])[0]
            try:
                _refuse_rotate_collapse(
                    node, named.identifier, occ_face, normal,
                    solid, inward_mm, origin_mm=far_point)
            except FeatureBuildError:
                raise
            except Exception as exc:
                raise FeatureBuildError(
                    f"'{node.name}': rotate_face of {named.identifier!r} "
                    f"failed ({type(exc).__name__}: {exc})."
                ) from exc
        sense = 1.0
        if distances:
            representative = max(distances, key=lambda d: abs(d))
            if representative * tan_a < 0.0:
                sense = -1.0
        overlap = _OVERLAP_MM if sense > 0.0 else 0.0
        try:
            tool = _prism_from_face(
                occ_face, normal, sense * (lever_mm + _OVERLAP_MM),
                overlap_mm=overlap)
            n_new = rodrigues(normal, axis_dir, angle)
            centroid = _face_centroid_mm(occ_face)
            keep = (
                centroid[0] - origin_mm[0],
                centroid[1] - origin_mm[1],
                centroid[2] - origin_mm[2],
            )
            tool = _clip_to_new_plane(tool, origin_mm, n_new, keep)
        except FeatureBuildError:
            raise
        except Exception as exc:
            raise FeatureBuildError(
                f"'{node.name}': rotate_face of {named.identifier!r} "
                f"failed ({type(exc).__name__}: {exc})."
            ) from exc
        if sense > 0.0:
            solid = evaluator._fuse(solid, tool)
        else:
            solid = evaluator._cut(solid, tool)
    return _require_rotated_solid(
        evaluator, node, solid, vol_before, faces=faces)


def _rotate_axis_mm(node, params):
    """``(origin_mm, unit direction, angle_rad)`` from stored params."""
    import math

    raw_origin = params.get('axis_origin_si')
    raw_dir = params.get('axis_dir')
    try:
        origin_si = tuple(float(c) for c in raw_origin)
        direction = tuple(float(c) for c in raw_dir)
        angle = float(params.get('angle_si'))
    except (TypeError, ValueError):
        origin_si = ()
        direction = ()
        angle = 0.0
    if (len(origin_si) != 3
            or len(direction) != 3
            or not all(math.isfinite(c) for c in origin_si)
            or not all(math.isfinite(c) for c in direction)
            or not math.isfinite(angle)):
        raise FeatureBuildError(
            f"'{node.name}': rotate_face axis must be a finite "
            f"origin, direction, and angle, got "
            f"origin={params.get('axis_origin_si')!r} "
            f"dir={params.get('axis_dir')!r} "
            f"angle={params.get('angle_si')!r}."
        )
    mag = math.sqrt(sum(c * c for c in direction))
    if mag == 0.0:
        raise FeatureBuildError(ZERO_AXIS.format(name=node.name))
    if abs(angle) >= math.pi / 2.0:
        raise FeatureBuildError(ANGLE_TOO_LARGE.format(name=node.name))
    direction = tuple(c / mag for c in direction)
    return tuple(c * 1000.0 for c in origin_si), direction, angle


def _refuse_axis_not_in_plane(node, ident, occ_face, normal, origin_mm,
                              axis_dir):
    """Axis must lie in the planar face (direction and origin)."""
    nx, ny, nz = (float(c) for c in normal)
    ux, uy, uz = (float(c) for c in axis_dir)
    if abs(nx * ux + ny * uy + nz * uz) > _AXIS_IN_PLANE_DOT:
        raise FeatureBuildError(
            AXIS_NOT_IN_PLANE.format(name=node.name, face=ident))
    centroid = _face_centroid_mm(occ_face)
    ox, oy, oz = (float(c) for c in origin_mm)
    offset = ((centroid[0] - ox) * nx
              + (centroid[1] - oy) * ny
              + (centroid[2] - oz) * nz)
    if abs(offset) > _AXIS_IN_PLANE_OFFSET_MM:
        raise FeatureBuildError(
            AXIS_NOT_IN_PLANE.format(name=node.name, face=ident))


def _refuse_adjacent_not_square(node, ident, occ_face, normal, solid):
    """Refuse a draft / chamfer neighbour that is not ⟂ the host."""
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer, topexp
    from OCC.Core.TopoDS import topods
    from OCC.Core.TopTools import TopTools_IndexedDataMapOfShapeListOfShape

    from kenforma.export._step.fillet_chamfer import _two_adjacent_faces

    ancestors = TopTools_IndexedDataMapOfShapeListOfShape()
    topexp.MapShapesAndAncestors(solid, TopAbs_EDGE, TopAbs_FACE, ancestors)
    nx, ny, nz = (float(c) for c in normal)
    walk = TopExp_Explorer(occ_face, TopAbs_EDGE)
    while walk.More():
        edge = topods.Edge(walk.Current())
        walk.Next()
        try:
            pair = _two_adjacent_faces(ancestors.FindFromKey(edge))
        except Exception:
            continue
        if pair is None:
            continue
        for neighbor in pair:
            if neighbor.IsSame(occ_face):
                continue
            try:
                ax, ay, az = _planar_normal(
                    node, neighbor, ident, op='rotate_face')
            except FeatureBuildError:
                raise FeatureBuildError(
                    ROTATE_FACE_WALLS_NOT_SQUARE.format(
                        name=node.name, face=ident))
            if abs(nx * ax + ny * ay + nz * az) > _AXIS_IN_PLANE_DOT:
                raise FeatureBuildError(
                    ROTATE_FACE_WALLS_NOT_SQUARE.format(
                        name=node.name, face=ident))


def _refuse_axis_splits_face(node, ident, distances):
    """Refuse an axis that has vertices on both sides of the face."""
    positive = [d for d in distances if d > _AXIS_IN_PLANE_OFFSET_MM]
    negative = [d for d in distances if d < -_AXIS_IN_PLANE_OFFSET_MM]
    if positive and negative:
        raise FeatureBuildError(
            AXIS_SPLITS_FACE.format(name=node.name, face=ident))


def _face_axis_stations_mm(occ_face, origin_mm, axis_dir, normal):
    """``(point_mm, signed n×u distance)`` for each face vertex."""
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_VERTEX
    from OCC.Core.TopExp import TopExp_Explorer

    stations = []
    walk = TopExp_Explorer(occ_face, TopAbs_VERTEX)
    while walk.More():
        occ_point = BRep_Tool.Pnt(walk.Current())
        point = (occ_point.X(), occ_point.Y(), occ_point.Z())
        stations.append((
            point,
            signed_axis_distance(point, origin_mm, axis_dir, normal),
        ))
        walk.Next()
    return stations


def _face_axis_distances_mm(occ_face, origin_mm, axis_dir, normal):
    """Signed ``n × u`` distances of the face vertices, millimetres."""
    return [d for _point, d in _face_axis_stations_mm(
        occ_face, origin_mm, axis_dir, normal)]


def _face_centroid_mm(occ_face):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.SurfaceProperties(occ_face, props)
    centre = props.CentreOfMass()
    return (float(centre.X()), float(centre.Y()), float(centre.Z()))


def _clip_to_new_plane(shape, origin_mm, plane_n, keep_vec):
    """``shape ∩`` the half-space of the rotated plane that holds ``keep``."""
    import math

    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeHalfSpace
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    ox, oy, oz = (float(c) for c in origin_mm)
    nx, ny, nz = (float(c) for c in plane_n)
    mag_n = math.sqrt(nx * nx + ny * ny + nz * nz)
    if mag_n < 1e-15:
        raise RuntimeError('rotate_face new-plane normal is zero')
    nx, ny, nz = nx / mag_n, ny / mag_n, nz / mag_n
    kx, ky, kz = (float(c) for c in keep_vec)
    if abs(nx * kx + ny * ky + nz * kz) < 1e-9:
        kx, ky, kz = nx, ny, nz
    plane = gp_Pln(gp_Pnt(ox, oy, oz), gp_Dir(nx, ny, nz))
    face = BRepBuilderAPI_MakeFace(plane).Face()
    ref = gp_Pnt(ox + kx, oy + ky, oz + kz)
    half = BRepPrimAPI_MakeHalfSpace(face, ref)
    if not half.IsDone():
        raise RuntimeError('MakeHalfSpace failed for rotate_face')
    common = BRepAlgoAPI_Common(shape, half.Solid())
    common.Build()
    if not common.IsDone():
        raise RuntimeError('half-space clip failed for rotate_face')
    clipped = common.Shape()
    if clipped is None or clipped.IsNull():
        raise RuntimeError('rotate_face clip produced no solid')
    return clipped


def _refuse_rotate_collapse(node, ident, occ_face, normal, solid,
                            inward_mm, *, origin_mm=None):
    """Refuse an inward rotate that collapses the wall or leaves a sliver.

    Thickness is cast at ``origin_mm`` — the far-edge drop vertex —
    not the face centroid. A step or pocket under that edge must
    refuse ``ROTATE_FACE_COLLAPSE`` rather than a generic cut.
    """
    thickness_mm = _local_thickness_mm(
        occ_face, normal, solid, origin_mm=origin_mm)
    if thickness_mm is None:
        return
    remaining_mm = thickness_mm - float(inward_mm)
    if (float(inward_mm) >= thickness_mm - _OFFSET_NOOP_MM
            or remaining_mm <= 0.0):
        raise FeatureBuildError(
            ROTATE_FACE_COLLAPSE.format(
                name=node.name, face=ident,
                inward=float(inward_mm), thickness=thickness_mm))
    if remaining_mm <= MIN_THICKNESS_MM:
        raise FeatureBuildError(
            ROTATE_FACE_SLIVER.format(
                name=node.name, face=ident,
                remaining=remaining_mm, minimum=MIN_THICKNESS_MM))


def _require_rotated_solid(evaluator, node, solid, vol_before, *, faces):
    """Refuse a missing, open, multi-body, or volume-unchanged rotate."""
    if solid is None or solid.IsNull():
        raise FeatureBuildError(
            NO_SOLID.format(name=node.name, op='rotate_face'))
    _require_closed_solid(node, solid, faces, op='rotate_face')
    vol_after = float(evaluator._solid_volume(solid))
    if vol_after <= _CUT_VOLUME_EPS_MM3:
        raise FeatureBuildError(
            NO_SOLID.format(name=node.name, op='rotate_face'))
    if (len(faces) <= 1
            and _volume_delta_is_noop(vol_before, vol_after)):
        raise FeatureBuildError(
            ROTATE_FACE_UNCHANGED.format(name=node.name, volume=vol_after))
    return solid


def _translate_mm(node, params):
    """World-XYZ millimetres from ``params['translate_si']``."""
    import math

    raw = params.get('translate_si')
    try:
        components = tuple(float(c) for c in raw)
    except (TypeError, ValueError):
        components = ()
    if (len(components) != 3
            or not all(math.isfinite(c) for c in components)):
        raise FeatureBuildError(
            f"'{node.name}': move_face translate must be a "
            f"finite XYZ length, got {params.get('translate_si')!r}."
        )
    return tuple(c * 1000.0 for c in components)


def _refuse_inward_collapse(node, ident, occ_face, normal, solid,
                            inward_mm):
    """Refuse an inward move that collapses the wall or leaves a sliver."""
    thickness_mm = _local_thickness_mm(occ_face, normal, solid)
    if thickness_mm is None:
        return
    remaining_mm = thickness_mm - float(inward_mm)
    if (float(inward_mm) >= thickness_mm - _OFFSET_NOOP_MM
            or remaining_mm <= 0.0):
        raise FeatureBuildError(
            MOVE_FACE_COLLAPSE.format(
                name=node.name, face=ident,
                inward=float(inward_mm), thickness=thickness_mm))
    if remaining_mm <= MIN_THICKNESS_MM:
        raise FeatureBuildError(
            MOVE_FACE_SLIVER.format(
                name=node.name, face=ident,
                remaining=remaining_mm, minimum=MIN_THICKNESS_MM))


def _local_thickness_mm(face, normal, solid, *, origin_mm=None):
    """Distance from ``origin_mm`` (or the centroid) along ``−n``.

    OCC millimetres. ``None`` when the ray misses — the boolean
    then refuses a missing / open / multi-body result. A vertex
    on the boundary is nudged toward the centroid in-plane so
    the ray is inside the wall, not on it.
    """
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.IntCurvesFace import IntCurvesFace_ShapeIntersector
    from OCC.Core.gp import gp_Dir, gp_Lin, gp_Pnt

    props = GProp_GProps()
    brepgprop.SurfaceProperties(face, props)
    centre = props.CentreOfMass()
    nx, ny, nz = (float(c) for c in normal)
    if origin_mm is None:
        ox, oy, oz = float(centre.X()), float(centre.Y()), float(centre.Z())
    else:
        ox, oy, oz = (float(c) for c in origin_mm)
        vx = float(centre.X()) - ox
        vy = float(centre.Y()) - oy
        vz = float(centre.Z()) - oz
        along_n = vx * nx + vy * ny + vz * nz
        vx -= nx * along_n
        vy -= ny * along_n
        vz -= nz * along_n
        mag = (vx * vx + vy * vy + vz * vz) ** 0.5
        if mag > 1e-9:
            nudge = _OVERLAP_MM
            ox += vx / mag * nudge
            oy += vy / mag * nudge
            oz += vz / mag * nudge
    # Sit a hair inside so the host face is not the first hit.
    eps = 1e-4
    origin = gp_Pnt(
        ox - nx * eps,
        oy - ny * eps,
        oz - nz * eps,
    )
    line = gp_Lin(origin, gp_Dir(-nx, -ny, -nz))
    intersector = IntCurvesFace_ShapeIntersector()
    intersector.Load(solid, 1e-7)
    if hasattr(intersector, 'PerformNearest'):
        intersector.PerformNearest(line, 0.0, 1.0e6)
    else:
        intersector.Perform(line, 0.0, 1.0e6)
    n_hits = int(intersector.NbPnt())
    if n_hits < 1:
        return None
    best = None
    for i in range(1, n_hits + 1):
        w = float(intersector.WParameter(i))
        if w < 0.0:
            continue
        if best is None or w < best:
            best = w
    if best is None:
        return None
    return best + eps


def _require_moved_solid(evaluator, node, solid, vol_before, *, faces):
    """Refuse a missing, open, multi-body, or volume-unchanged move.

    A multi-face move of opposite caps with one vector can shift
    the slab without changing volume. That is still one closed
    solid, so the volume gate applies only to a single face.
    """
    if solid is None or solid.IsNull():
        raise FeatureBuildError(
            NO_SOLID.format(name=node.name, op='move_face'))
    _require_closed_solid(node, solid, faces, op='move_face')
    vol_after = float(evaluator._solid_volume(solid))
    if vol_after <= _CUT_VOLUME_EPS_MM3:
        raise FeatureBuildError(
            NO_SOLID.format(name=node.name, op='move_face'))
    if (len(faces) <= 1
            and _volume_delta_is_noop(vol_before, vol_after)):
        raise FeatureBuildError(
            MOVE_FACE_UNCHANGED.format(name=node.name, volume=vol_after))
    return solid


def _thicken_from_sketch(evaluator, node, params):
    """Prism a planar sketch into a solid of the stored thickness."""
    sk, plane_obj = evaluator._resolve_sketch(params)
    if sk is None:
        raise FeatureBuildError(
            NO_SKETCH.format(name=node.name,
                             sketch=params.get('sketch')))
    face = evaluator._sketch_to_face(sk, plane_obj, node)
    nx, ny, nz = evaluator._plane_normal(plane_obj)
    return _prism_along_normal(face, (nx, ny, nz), params, node)


def _thicken_from_faces(evaluator, node, params, solid):
    """Prism each named planar face and fuse the slabs."""
    faces = _resolve_op_faces(evaluator, node, params, solid, op='thicken')
    tools = []
    for named, occ_face in faces:
        nx, ny, nz = _planar_normal(node, occ_face, named.identifier,
                                    op='thicken')
        tools.append(_prism_along_normal(occ_face, (nx, ny, nz), params,
                                         node, overlap_mm=_OVERLAP_MM))
    tool = tools[0]
    for extra in tools[1:]:
        tool = evaluator._fuse(tool, extra)
    return tool


def _prism_along_normal(face, normal, params, node, *, overlap_mm=0.0):
    """One prism for the stored side / flip / thickness."""
    import math

    try:
        thickness_si = float(params.get('thickness_si'))
    except (TypeError, ValueError):
        thickness_si = 0.0
    if not math.isfinite(thickness_si) or thickness_si <= 0.0:
        raise FeatureBuildError(
            f"'{node.name}': thicken thickness must be positive, "
            f"got {params.get('thickness_si')!r}."
        )
    thickness_mm = thickness_si * 1000.0
    side = str(params.get('side') or 'one')
    flip = bool(params.get('flip'))
    thickness2_mm = None
    raw_t2 = params.get('thickness2_si')
    if raw_t2 is not None:
        try:
            t2_si = float(raw_t2)
        except (TypeError, ValueError):
            t2_si = 0.0
        if math.isfinite(t2_si) and t2_si > 0.0:
            thickness2_mm = t2_si * 1000.0
    t_neg, t_pos = thickness_offsets_mm(
        thickness_mm, side, flip, thickness2_mm=thickness2_mm)
    # Sweep the full span along +normal after sitting the start
    # face on the − side. ``t_pos - t_neg`` is zero for midplane
    # and for both when T2 == T.
    return _prism_from_face(face, normal, t_neg + t_pos,
                            back_mm=t_neg, overlap_mm=overlap_mm)


def _prism_from_face(face, normal, signed_mm, *, back_mm=0.0,
                     overlap_mm=0.0):
    """Copy ``face``, shift it, and sweep ``signed_mm`` along ``normal``.

    ``back_mm`` is a shift *against* the sweep so mid-plane and
    both-sides sit across the sheet. ``overlap_mm`` grows a host-face
    slab into the solid so the fuse is not a kissing contact.
    """
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Copy
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.gp import gp_Vec

    nx, ny, nz = (float(c) for c in normal)
    copy = BRepBuilderAPI_Copy(face).Shape()
    shift_back = float(back_mm) + float(overlap_mm)
    if shift_back:
        # Mid-plane / both: sit the start face on the − side.
        # Overlap: push a host-face slab into the solid.
        sign = 1.0 if signed_mm >= 0.0 else -1.0
        copy = _translate_shape(
            copy,
            -nx * shift_back * sign,
            -ny * shift_back * sign,
            -nz * shift_back * sign,
        )
    length = float(signed_mm)
    if overlap_mm:
        length = length + (overlap_mm if length >= 0.0 else -overlap_mm)
    if abs(length) < 1e-9:
        raise RuntimeError('thicken / offset prism length is zero')
    prism = BRepPrimAPI_MakePrism(
        copy, gp_Vec(nx * length, ny * length, nz * length))
    if not prism.IsDone():
        raise RuntimeError('BRepPrimAPI_MakePrism failed')
    shape = prism.Shape()
    if shape is None or shape.IsNull():
        raise RuntimeError('BRepPrimAPI_MakePrism produced no solid')
    return shape


def _planar_normal(node, face, ident, *, op: str):
    """Outward unit normal of a planar OCC face, or raise."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from OCC.Core.TopAbs import TopAbs_REVERSED

    surf = BRepAdaptor_Surface(face)
    if surf.GetType() != GeomAbs_Plane:
        raise FeatureBuildError(
            NOT_PLANAR.format(name=node.name, op=op, face=ident))
    direction = surf.Plane().Axis().Direction()
    nx, ny, nz = direction.X(), direction.Y(), direction.Z()
    if face.Orientation() == TopAbs_REVERSED:
        nx, ny, nz = -nx, -ny, -nz
    return (nx, ny, nz)


def _resolve_op_faces(evaluator, node, params, solid, *, op: str):
    """``(NamedFace, OCC face)`` pairs for ``params['faces']``."""
    ids = list(params.get('faces') or [])
    if not ids:
        raise FeatureBuildError(
            f"'{node.name}': {op} has no faces."
        )
    found = []
    for ident in ids:
        named = _face_for_op(evaluator, node, ident, op=op)
        for occ_face in evaluator._matched_faces_on(
                solid, named, node, op):
            found.append((named, occ_face))
    if not found:
        raise FeatureBuildError(
            f"'{node.name}': could not identify {ids!r} on the solid."
        )
    return found


def _face_for_op(evaluator, node, selector, *, op: str):
    """NamedFace for this op, including a face this feature removed."""
    from kenforma.geometry import FaceStatus

    registry = getattr(evaluator._part, '_face_registry', None)
    named = registry.find(selector) if registry is not None else None
    if named is None:
        reason = evaluator._part._unresolved_face_reason(selector)
        raise FeatureBuildError(
            f"'{node.name}' asks to {op} {selector!r}, which is "
            f"not a face on this part: {reason}"
        )
    if named.status is FaceStatus.ACTIVE:
        return named
    # This feature just retired the face (removed, or welded
    # inside the solid). Resolve it anyway so the OCC builder
    # can see the host / deleted surface.
    if named.provenance and named.provenance[-1] == node.name:
        return named
    try:
        evaluator._part.named_face(named.identifier)
    except Exception as exc:
        raise FeatureBuildError(
            f"'{node.name}' asks to {op} {selector!r}, which is "
            f"not an active face on this part: {exc}."
        ) from exc
    return named


def _defeaturing(solid, occ_faces):
    """``BRepAlgoAPI_Defeaturing`` of ``occ_faces``, or raise."""
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Defeaturing

    maker = BRepAlgoAPI_Defeaturing()
    maker.SetShape(solid)
    for face in occ_faces:
        maker.AddFaceToRemove(face)
    if hasattr(maker, 'SetRunParallel'):
        maker.SetRunParallel(False)
    if hasattr(maker, 'Build'):
        maker.Build()
    elif hasattr(maker, 'Perform'):
        maker.Perform()
    else:
        raise RuntimeError('BRepAlgoAPI_Defeaturing has no Build')
    if hasattr(maker, 'IsDone') and not maker.IsDone():
        extra = ''
        if hasattr(maker, 'DumpErrorsToString'):
            extra = f' {maker.DumpErrorsToString()}'
        raise RuntimeError(
            f'BRepAlgoAPI_Defeaturing was not done.{extra}')
    return maker.Shape()


def _refuse_inward_face_thicken(node, params):
    """A host-face thicken may only add material along +normal."""
    side = str(params.get('side') or 'one')
    if bool(params.get('flip')) or side in ('midplane', 'both'):
        raise FeatureBuildError(
            FACE_THICKEN_OUTWARD_ONLY.format(name=node.name))


def _volume_or_zero(evaluator, solid) -> float:
    if solid is None or solid.IsNull():
        return 0.0
    return float(evaluator._solid_volume(solid))


def _volume_delta_is_noop(vol_before, vol_after) -> bool:
    """True when GProp reports no material change.

    ``_CUT_VOLUME_EPS_MM3`` (1e-6 mm³) is the project floor.
    ``1e-6 · |V|`` is OCC GProp noise on a body of volume V — the
    same scale the evaluator uses for imported-boolean overshoot.
    A 10 mm cube is ~1000 mm³, so noise is ~1e-3 mm³; a 1 nm
    offset on a 10×10 face is 1e-7 mm³ and must stay a no-op.
    """
    before = float(vol_before)
    after = float(vol_after)
    scale = max(abs(before), abs(after), 1.0)
    return abs(after - before) < max(_CUT_VOLUME_EPS_MM3, 1e-6 * scale)


def _require_changed_solid(evaluator, node, solid, vol_before, *, op: str):
    """Refuse a missing, open, or volume-unchanged result."""
    if solid is None or solid.IsNull():
        raise FeatureBuildError(NO_SOLID.format(name=node.name, op=op))
    _require_closed_result(node, solid, faces=(), op=op)
    vol_after = float(evaluator._solid_volume(solid))
    if _volume_delta_is_noop(vol_before, vol_after):
        if op == 'thicken':
            raise FeatureBuildError(
                THICKEN_UNCHANGED.format(name=node.name, volume=vol_after))
        raise FeatureBuildError(
            OFFSET_UNCHANGED.format(name=node.name, volume=vol_after))
    return solid


def _count_shapes(shape, to_find, to_avoid=None) -> int:
    from OCC.Core.TopExp import TopExp_Explorer

    walk = (TopExp_Explorer(shape, to_find, to_avoid)
            if to_avoid is not None
            else TopExp_Explorer(shape, to_find))
    count = 0
    while walk.More():
        count += 1
        walk.Next()
    return count


def _shape_integrity(shape):
    """Counts and closed/valid flags for a thicken / offset / delete result."""
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_SHELL, TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer

    n_solids = _count_shapes(shape, TopAbs_SOLID)
    n_free_shells = _count_shapes(shape, TopAbs_SHELL, TopAbs_SOLID)
    n_free_faces = _count_shapes(shape, TopAbs_FACE, TopAbs_SOLID)
    closed = True
    walk = TopExp_Explorer(shape, TopAbs_SHELL)
    while walk.More():
        if not BRep_Tool.IsClosed(walk.Current()):
            closed = False
            break
        walk.Next()
    valid = bool(BRepCheck_Analyzer(shape).IsValid())
    return n_solids, n_free_shells, n_free_faces, closed, valid


def _require_closed_solid(node, shape, faces, *, op: str):
    """Refuse anything that is not exactly one valid closed solid.

    S2/N2 on the *tool*: a thicken plate or a delete result must be
    one solid. Loose faces or an open shell are an error.
    """
    listed = ', '.join(named.identifier for named, _occ in faces)
    n_solids, n_free_shells, n_free_faces, closed, valid = (
        _shape_integrity(shape))
    if n_solids == 1 and n_free_shells == 0 and n_free_faces == 0 and closed and valid:
        return
    if op == 'delete_face':
        if not valid and n_solids == 1 and n_free_shells == 0 and n_free_faces == 0:
            raise FeatureBuildError(
                DELETE_DID_NOT_HEAL.format(
                    name=node.name, faces=listed,
                    reason='BRepCheck_Analyzer is not valid',
                )
            )
        raise FeatureBuildError(DELETE_WOULD_OPEN.format(face=listed))
    raise FeatureBuildError(NOT_A_SINGLE_SOLID.format(name=node.name, op=op))


def _require_closed_result(node, shape, faces, *, op: str):
    """Refuse loose faces / open shells; allow a multi-body fuse.

    A sketch thicken next to an existing pad is a compound of two
    closed solids (the first-slice plate-volume pin). S2/N2 still
    refuses a compound of loose faces. Delete Face stays on
    :func:`_require_closed_solid` (exactly one solid).
    """
    listed = ', '.join(named.identifier for named, _occ in faces)
    n_solids, n_free_shells, n_free_faces, closed, valid = (
        _shape_integrity(shape))
    if (
        n_solids >= 1
        and n_free_shells == 0
        and n_free_faces == 0
        and closed
        and valid
    ):
        return
    if op == 'delete_face':
        raise FeatureBuildError(DELETE_WOULD_OPEN.format(face=listed))
    raise FeatureBuildError(NOT_A_SINGLE_SOLID.format(name=node.name, op=op))
