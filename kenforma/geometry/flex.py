"""OCC builder for ``Part.flex``.

Approximation
-------------
Flex is a space warp between two parallel trim planes. Open CASCADE
has no Flex primitive, so this module:

1. Refuses a multi-solid input (``body`` is the current single solid,
   or the named seed when there is not yet a current solid).
2. Imprints the trim planes (``BRepAlgoAPI_Splitter``) and fuses the
   pieces back so internal split walls are not meshed twice.
3. Tessellates the imprinted solid (serial ``BRepMesh_IncrementalMesh``).
4. Subdivides flex-region edges until the post-warp midpoint chord
   error is ≤ the stored deflection, so a 90° bend is an arc, not a
   straight cut-off corner.
5. Moves every mesh node with a vectorised SolidWorks-style warp
   (bend / twist / taper / stretch).
6. Rebuilds a closed solid by sewing the triangles and
   ``ShapeFix_Solid``. ``MakeShapeOnMesh`` is not used: on OCCT
   8.0.1 it yields a face compound, not a solid, and a failed
   first path must not fall through. Exceptions raise
   ``FeatureBuildError``; nothing is swallowed.

The result is a **faceted** planar-triangle B-rep. ``deflection=`` is
the chord tolerance: user-visible, stored on the feature, default
0.5 % of the AABB diagonal, and must be positive. A mesh above
:data:`MAX_TRIANGLES` is refused. Downstream fillet / chamfer /
shell / draft / ``named_face`` after bend or twist refuse — see
``kenforma.part.flex``.

Planar faces stay exact when the warp is affine on that face
(stretch; taper of a box). Bend and twist facet the laterals.
Taper also scales the far rigid region by ``factor`` (t=1).
Stretch of a box is volume-exact to mesh/sewing tolerance.

The bend / twist axis is **v**. Default: right-handed complement of
the trim normal, preferring +X then +Y (a +Z trim bends around +X).
Pass ``axis=`` to set it.

Authoring lives in ``kenforma.part.flex`` and does not import OCC.
"""

from __future__ import annotations

import math

import numpy as np

from kenforma.export.step import FeatureBuildError
from kenforma.part.flex import (
    ANGLE_WRAP,
    BODY_MISMATCH,
    CHORD_ERROR,
    DEGENERATE_SECTION,
    DEGENERATE_TAPER,
    DEGENERATE_TWIST,
    FREE_EDGES,
    IMPRINT,
    INVALID_SOLID,
    MULTI_SHELL,
    MULTI_SOLID,
    NO_BODY,
    NO_SOLID,
    NO_VOLUME,
    NONPOSITIVE_DEFLECTION,
    NOT_CLOSED,
    OCC_REQUIRED,
    REBUILD,
    REVERSED,
    SELF_FOLD,
    SEW_FACE,
    SOLID_FROM_SHELL,
    STRETCH_INVERT,
    TESSELLATE,
    TOO_MANY_TRIANGLES,
    ZERO_ANGLE,
    ZERO_DISTANCE,
    angle_wraps,
    bend_basis,
    bend_collision_message,
    deflection_from_bbox_diagonal_si,
    normalize_mode,
    project_s_cu,
    taper_factor,
)


_MM = 1000.0
_VOLUME_EPS_MM3 = 1e-6
_SEW_TOL_MM = 0.05
_SECTION_EPS_MM = 1e-9
MAX_TRIANGLES = 250_000
_MAX_SLABS = 64
_REFINE_PASSES = 24


def _import_occ():
    import OCC.Core.TopoDS  # noqa: F401


def require_occ() -> None:
    """Refuse when pythonocc-core is not installed."""
    try:
        _import_occ()
    except ImportError as exc:
        raise FeatureBuildError(OCC_REQUIRED) from exc


def build_flex(evaluator, node, params, current_solid):
    """Warp the named body (or the current single solid) by ``mode``."""
    require_occ()
    solid = _flex_solid(evaluator, node, params, current_solid)
    mode = normalize_mode(params.get('mode'))
    o1, n, length = _trim_frame(node, params)
    triad = _triad_origin_mm(solid, o1, n)
    u, v = bend_basis(n, params.get('axis'))
    angle, factor, distance = _mode_values(node, params, mode, length)
    deflection = _deflection_mm(node, params, solid)
    _refuse_bend_from_solid(
        node, mode, solid, triad, n, u, length, angle)

    imprinted = _imprint_trim_planes(
        node, solid, o1, n, length, deflection, mode, angle)
    positions, triangles = _mesh_triangles(imprinted, deflection)
    if not positions or not triangles:
        raise FeatureBuildError(TESSELLATE.format(name=node.name))
    _refuse_if_too_many(node, triangles)

    _refuse_self_fold_and_degenerate(
        node, mode, positions, triad, n, u, v, length, angle, factor)

    positions, triangles = _refine_mesh_to_deflection(
        node, positions, triangles,
        mode=mode, origin=triad, normal=n, u=u, v=v,
        length=length, angle=angle, factor=factor, distance=distance,
        deflection=deflection,
    )
    _refuse_if_too_many(node, triangles)

    warped = _warp_points(
        positions, mode=mode, origin=triad, normal=n, u=u, v=v,
        length=length, angle=angle, factor=factor, distance=distance,
    )
    shape = _solid_from_triangles(node, warped, triangles)
    shape = _require_closed_oriented_solid(evaluator, node, shape)
    evaluator._cache_seed_shape(node.name, shape, additive=True, node=node)
    return shape


def _flex_solid(evaluator, node, params, current_solid):
    """Honour ``body`` on a single solid; refuse a multi-solid input."""
    body_name = params.get('body')
    if current_solid is not None and not current_solid.IsNull():
        n_solids = _count_subshapes(current_solid, 'solid')
        if n_solids > 1:
            raise FeatureBuildError(
                MULTI_SOLID.format(name=node.name, count=n_solids))
        if n_solids < 1:
            raise FeatureBuildError(NO_BODY.format(name=node.name))
        return current_solid

    if not body_name:
        raise FeatureBuildError(NO_BODY.format(name=node.name))
    from kenforma.part.feature_names import resolve_feature

    seed_node = resolve_feature(evaluator._part, str(body_name), owner=node)
    seed_shape, additive, placements = evaluator._seed_placements(
        seed_node, str(body_name))
    if seed_shape is None:
        raise FeatureBuildError(NO_BODY.format(name=node.name))
    if additive is False:
        raise FeatureBuildError(NO_BODY.format(name=node.name))
    combined = None
    for placement in placements:
        clone = evaluator._apply_transform(
            seed_shape, placement, copy=True)
        combined = (clone if combined is None
                    else evaluator._fuse(combined, clone))
    if combined is None or combined.IsNull():
        raise FeatureBuildError(NO_BODY.format(name=node.name))
    n_solids = _count_subshapes(combined, 'solid')
    if n_solids != 1:
        raise FeatureBuildError(
            MULTI_SOLID.format(name=node.name, count=n_solids)
            if n_solids > 1
            else BODY_MISMATCH.format(name=node.name, body=body_name)
        )
    return combined


def _trim_frame(node, params):
    origins = params.get('trim_origins_si') or []
    normals = params.get('trim_normals') or []
    if len(origins) != 2 or len(normals) != 2:
        raise FeatureBuildError(
            f"'{node.name}': flex needs two trim planes."
        )
    o1 = _as_mm_point(origins[0])
    o2 = _as_mm_point(origins[1])
    n = _unit3(normals[0])
    if n is None:
        raise FeatureBuildError(
            f"'{node.name}': flex trim plane normal is degenerate."
        )
    length = _dot3(_sub3(o2, o1), n)
    if length <= 1e-6:
        raise FeatureBuildError(
            f"'{node.name}': flex trim planes must be distinct "
            "(separated along their normal)."
        )
    return o1, n, float(length)


def _mode_values(node, params, mode, length):
    if mode in ('bend', 'twist'):
        if 'angle_si' not in params:
            raise FeatureBuildError(ZERO_ANGLE.format(name=node.name))
        try:
            angle = float(params['angle_si'])
        except (TypeError, ValueError) as exc:
            raise FeatureBuildError(
                ZERO_ANGLE.format(name=node.name)) from exc
        if not math.isfinite(angle) or abs(angle) < 1e-12:
            raise FeatureBuildError(ZERO_ANGLE.format(name=node.name))
        if angle_wraps(angle):
            raise FeatureBuildError(ANGLE_WRAP.format(name=node.name))
        return angle, 1.0, 0.0
    if mode == 'taper':
        try:
            factor = taper_factor(params.get('factor'))
        except (TypeError, ValueError) as exc:
            raise FeatureBuildError(str(exc)) from exc
        return 0.0, factor, 0.0
    if 'distance_si' not in params:
        raise FeatureBuildError(ZERO_DISTANCE.format(name=node.name))
    try:
        distance = float(params['distance_si']) * _MM
    except (TypeError, ValueError) as exc:
        raise FeatureBuildError(ZERO_DISTANCE.format(name=node.name)) from exc
    if not math.isfinite(distance) or abs(distance) < 1e-9:
        raise FeatureBuildError(ZERO_DISTANCE.format(name=node.name))
    if length + distance <= 1e-6:
        raise FeatureBuildError(STRETCH_INVERT.format(name=node.name))
    return 0.0, 1.0, distance


def _deflection_mm(node, params, solid) -> float:
    raw = params.get('deflection_si')
    auto = bool(params.get('deflection_auto'))
    if auto or raw is None:
        diag_mm = _bbox_diagonal_mm(solid)
        value = deflection_from_bbox_diagonal_si(diag_mm / _MM) * _MM
    else:
        try:
            value = float(raw) * _MM
        except (TypeError, ValueError) as exc:
            raise FeatureBuildError(NONPOSITIVE_DEFLECTION) from exc
    if not math.isfinite(value) or value <= 0.0:
        raise FeatureBuildError(NONPOSITIVE_DEFLECTION)
    return float(value)


def _as_mm_point(raw):
    return (
        float(raw[0]) * _MM,
        float(raw[1]) * _MM,
        float(raw[2]) * _MM,
    )


def _dot3(a, b) -> float:
    return float(a[0] * b[0] + a[1] * b[1] + a[2] * b[2])


def _sub3(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _add3(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _scale3(vec, mag):
    return (vec[0] * mag, vec[1] * mag, vec[2] * mag)


def _cross3(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _unit3(vec):
    mag = math.sqrt(_dot3(vec, vec))
    if mag < 1e-15 or not math.isfinite(mag):
        return None
    return (vec[0] / mag, vec[1] / mag, vec[2] / mag)


def _solid_aabb_mm(solid):
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.Bnd import Bnd_Box

    box = Bnd_Box()
    brepbndlib.Add(solid, box)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
    return (xmin, ymin, zmin), (xmax, ymax, zmax)


def _refuse_bend_from_solid(
        node, mode, solid, origin, normal, u, length, angle):
    """Analytic fold / sweep-back from the OCC AABB, before meshing."""
    if mode != 'bend':
        return
    lo, hi = _solid_aabb_mm(solid)
    corners = [
        (float(x), float(y), float(z))
        for x in (lo[0], hi[0])
        for y in (lo[1], hi[1])
        for z in (lo[2], hi[2])
    ]
    s_min, s_max, cu_min, cu_max = project_s_cu(
        corners, origin, normal, u)
    message = bend_collision_message(
        node.name, angle, length, s_min, s_max, cu_min, cu_max)
    if message is not None:
        raise FeatureBuildError(message)


def _triad_origin_mm(solid, plane_origin, normal):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)
    com = props.CentreOfMass()
    point = (float(com.X()), float(com.Y()), float(com.Z()))
    along = _dot3(_sub3(point, plane_origin), normal)
    return _sub3(point, _scale3(normal, along))


def _bbox_diagonal_mm(solid) -> float:
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.Bnd import Bnd_Box

    box = Bnd_Box()
    brepbndlib.Add(solid, box)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
    return math.sqrt(
        (xmax - xmin) ** 2 + (ymax - ymin) ** 2 + (zmax - zmin) ** 2
    )


def _bbox_half_extent_mm(solid) -> float:
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.Bnd import Bnd_Box

    box = Bnd_Box()
    brepbndlib.Add(solid, box)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
    return 0.5 * max(xmax - xmin, ymax - ymin, zmax - zmin, 1.0)


def _coords(points, origin, normal, u, v):
    p = np.asarray(points, dtype=np.float64)
    o = np.asarray(origin, dtype=np.float64)
    n = np.asarray(normal, dtype=np.float64)
    uu = np.asarray(u, dtype=np.float64)
    vv = np.asarray(v, dtype=np.float64)
    rel = p - o
    return rel @ n, rel @ uu, rel @ vv


def _refuse_self_fold_and_degenerate(
        node, mode, positions, origin, normal, u, v, length, angle, factor):
    if not positions:
        raise FeatureBuildError(
            DEGENERATE_SECTION.format(name=node.name, mode=mode))
    _s, cu, cv = _coords(positions, origin, normal, u, v)
    radial = np.hypot(cu, cv)
    if float(np.max(radial)) < _SECTION_EPS_MM:
        raise FeatureBuildError(
            DEGENERATE_SECTION.format(name=node.name, mode=mode))
    if mode == 'bend':
        if angle_wraps(angle):
            raise FeatureBuildError(ANGLE_WRAP.format(name=node.name))
        signed = cu * (1.0 if angle > 0.0 else -1.0)
        if float(np.min(signed)) * abs(angle) / length <= -1.0 + 1e-12:
            raise FeatureBuildError(SELF_FOLD.format(name=node.name))
        message = bend_collision_message(
            node.name, angle, length,
            float(np.min(_s)), float(np.max(_s)),
            float(np.min(cu)), float(np.max(cu)))
        if message is not None:
            raise FeatureBuildError(message)
    elif mode == 'twist':
        if angle_wraps(angle):
            raise FeatureBuildError(ANGLE_WRAP.format(name=node.name))
        if not math.isfinite(angle):
            raise FeatureBuildError(DEGENERATE_TWIST.format(name=node.name))
    elif mode == 'taper':
        if not math.isfinite(factor) or factor <= 0.0:
            raise FeatureBuildError(DEGENERATE_TAPER.format(name=node.name))


def _warp_points(points, *, mode, origin, normal, u, v,
                 length, angle, factor, distance):
    """Vectorised SolidWorks-style warp. ``points`` is ``(N, 3)`` mm."""
    p = np.asarray(points, dtype=np.float64)
    if p.ndim != 2 or p.shape[-1] != 3 or p.size == 0:
        return []
    o = np.asarray(origin, dtype=np.float64)
    n = np.asarray(normal, dtype=np.float64)
    uu = np.asarray(u, dtype=np.float64)
    vv = np.asarray(v, dtype=np.float64)
    rel = p - o
    s = rel @ n
    cu = rel @ uu
    cv = rel @ vv
    t = np.clip(s / length, 0.0, 1.0)

    if mode == 'stretch':
        s2 = np.where(
            s <= 0.0, s,
            np.where(s >= length, s + distance,
                     s * (length + distance) / length),
        )
        cu2, cv2 = cu, cv
    elif mode == 'taper':
        scale = 1.0 + (factor - 1.0) * t
        cu2, cv2, s2 = cu * scale, cv * scale, s
    elif mode == 'twist':
        phi = angle * t
        cphi = np.cos(phi)
        sphi = np.sin(phi)
        cu2 = cu * cphi - cv * sphi
        cv2 = cu * sphi + cv * cphi
        s2 = s
    else:
        if abs(angle) < 1e-15:
            cu2, cv2, s2 = cu, cv, s
        else:
            radius = length / angle
            phi = np.where(
                s >= length, angle,
                np.where(s <= 0.0, 0.0, (s / length) * angle),
            )
            extra = np.where(s <= length, 0.0, s - length)
            rho = radius + cu
            cphi = np.cos(phi)
            sphi = np.sin(phi)
            cu2 = np.where(s <= 0.0, cu, rho * cphi - radius - extra * sphi)
            s2 = np.where(s <= 0.0, s, rho * sphi + extra * cphi)
            cv2 = cv
    out = (o + cu2[:, None] * uu + cv2[:, None] * vv + s2[:, None] * n)
    return [tuple(float(c) for c in row) for row in out]


def expected_warp_point(point, **kwargs):
    """One-point warp for tests (same math as the builder)."""
    warped = _warp_points([tuple(point)], **kwargs)
    return warped[0]


def _slab_count(length, angle, deflection, mode, rho_max):
    if mode in ('bend', 'twist') and abs(angle) > 1e-12:
        radius = max(abs(rho_max), abs(length / angle), deflection)
        ratio = min(0.999999, max(0.0, 1.0 - deflection / radius))
        dphi = 2.0 * math.acos(ratio)
        n = int(math.ceil(abs(angle) / max(dphi, 1e-9)))
        return max(4, min(n, _MAX_SLABS))
    n = int(math.ceil(length / max(deflection * 8.0, 1e-6)))
    return max(2, min(n, 32))


def _imprint_trim_planes(node, solid, origin, normal, length,
                         deflection, mode, angle):
    """Split on trim (and refine) planes; fuse back to one solid."""
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse, BRepAlgoAPI_Splitter
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.TopTools import TopTools_ListOfShape
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    half = max(_bbox_diagonal_mm(solid), 1.0) * 2.0 + 10.0
    rho_max = abs(length / angle) + _bbox_half_extent_mm(solid) if (
        mode in ('bend', 'twist') and abs(angle) > 1e-12) else length
    n_slabs = _slab_count(length, angle, deflection, mode, rho_max)
    alongs = [i * length / n_slabs for i in range(n_slabs + 1)]

    tools = TopTools_ListOfShape()
    for along in alongs:
        point = _add3(origin, _scale3(normal, along))
        face = BRepBuilderAPI_MakeFace(
            gp_Pln(gp_Pnt(*point), gp_Dir(*normal)),
            -half, half, -half, half,
        )
        if not face.IsDone():
            raise FeatureBuildError(IMPRINT.format(name=node.name))
        tools.Append(face.Face())
    args = TopTools_ListOfShape()
    args.Append(solid)
    splitter = BRepAlgoAPI_Splitter()
    splitter.SetArguments(args)
    splitter.SetTools(tools)
    splitter.Build()
    if hasattr(splitter, 'IsDone') and not splitter.IsDone():
        raise FeatureBuildError(IMPRINT.format(name=node.name))
    shape = splitter.Shape()
    if shape is None or shape.IsNull():
        raise FeatureBuildError(IMPRINT.format(name=node.name))

    solids = _unique_subshapes(shape, 'solid')
    if not solids:
        raise FeatureBuildError(IMPRINT.format(name=node.name))
    fused = solids[0]
    for extra in solids[1:]:
        fuse = BRepAlgoAPI_Fuse(fused, extra)
        fuse.Build()
        if hasattr(fuse, 'IsDone') and not fuse.IsDone():
            raise FeatureBuildError(IMPRINT.format(name=node.name))
        fused = fuse.Shape()
        if fused is None or fused.IsNull():
            raise FeatureBuildError(IMPRINT.format(name=node.name))
    n_solids = _count_subshapes(fused, 'solid')
    if n_solids != 1:
        raise FeatureBuildError(
            MULTI_SOLID.format(name=node.name, count=n_solids))
    return fused


def _mesh_triangles(shape, deflection):
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepMesh import BRepMesh_IncrementalMesh
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopLoc import TopLoc_Location

    # Serial: IncrementalMesh(parallel=True) is not hash-deterministic.
    mesher = BRepMesh_IncrementalMesh(
        shape, float(deflection), False, 0.5, False)
    if hasattr(mesher, 'Perform'):
        mesher.Perform()

    positions = []
    triangles = []
    index_of = {}

    def _add(xyz):
        key = (round(xyz[0], 7), round(xyz[1], 7), round(xyz[2], 7))
        existing = index_of.get(key)
        if existing is not None:
            return existing
        idx = len(positions)
        index_of[key] = idx
        positions.append(xyz)
        return idx

    walk = TopExp_Explorer(shape, TopAbs_FACE)
    while walk.More():
        face = walk.Current()
        location = TopLoc_Location()
        triangulation = BRep_Tool.Triangulation(face, location)
        walk.Next()
        if triangulation is None:
            continue
        if hasattr(triangulation, 'IsNull') and triangulation.IsNull():
            continue
        transform = location.Transformation()
        identity = (
            transform.IsIdentity() if hasattr(transform, 'IsIdentity')
            else False
        )
        reversed_face = face.Orientation() == TopAbs_REVERSED
        nodes = []
        for i in range(1, int(triangulation.NbNodes()) + 1):
            point = triangulation.Node(i)
            if not identity:
                point = point.Transformed(transform)
            nodes.append((
                float(point.X()), float(point.Y()), float(point.Z()),
            ))
        n_tri = int(triangulation.NbTriangles())
        for i in range(1, n_tri + 1):
            tri = triangulation.Triangle(i)
            i1, i2, i3 = tri.Get()
            if reversed_face:
                i1, i2, i3 = i1, i3, i2
            a, b, c = (
                _add(nodes[i1 - 1]),
                _add(nodes[i2 - 1]),
                _add(nodes[i3 - 1]),
            )
            if a == b or b == c or c == a:
                continue
            triangles.append((a, b, c))
    return positions, triangles


def _refine_mesh_to_deflection(
        node, positions, triangles, *, mode, origin, normal, u, v,
        length, angle, factor, distance, deflection):
    """Split edges whose post-warp midpoint misses the chord by > tol."""
    pts = [tuple(p) for p in positions]
    faces = [tuple(tri) for tri in triangles]
    warp_kw = dict(
        mode=mode, origin=origin, normal=normal, u=u, v=v,
        length=length, angle=angle, factor=factor, distance=distance,
    )

    for _pass in range(_REFINE_PASSES):
        _refuse_if_too_many(node, faces)
        edges = {}
        for a, b, c in faces:
            for i, j in ((a, b), (b, c), (c, a)):
                key = (i, j) if i < j else (j, i)
                edges.setdefault(key, 0)
                edges[key] += 1
        split_at = {}
        keys = list(edges)
        if not keys:
            break
        a_idx = np.array([k[0] for k in keys], dtype=np.int64)
        b_idx = np.array([k[1] for k in keys], dtype=np.int64)
        pa = np.asarray([pts[i] for i in a_idx], dtype=np.float64)
        pb = np.asarray([pts[i] for i in b_idx], dtype=np.float64)
        mid = 0.5 * (pa + pb)
        wa = np.asarray(_warp_points(pa, **warp_kw), dtype=np.float64)
        wb = np.asarray(_warp_points(pb, **warp_kw), dtype=np.float64)
        wm = np.asarray(_warp_points(mid, **warp_kw), dtype=np.float64)
        err = np.linalg.norm(wm - 0.5 * (wa + wb), axis=1)
        for key, e, xyz in zip(keys, err, mid):
            if float(e) > deflection:
                split_at[key] = (len(pts) + len(split_at), tuple(
                    float(c) for c in xyz))
        if not split_at:
            break
        for _key, (_idx, xyz) in split_at.items():
            pts.append(xyz)
        new_faces = []
        for a, b, c in faces:
            ab = split_at.get((a, b) if a < b else (b, a))
            bc = split_at.get((b, c) if b < c else (c, b))
            ca = split_at.get((c, a) if c < a else (a, c))
            mids = [x for x in (ab, bc, ca) if x is not None]
            if not mids:
                new_faces.append((a, b, c))
                continue
            if len(mids) == 1:
                idx = mids[0][0]
                if ab is not None:
                    new_faces.extend(((a, idx, c), (idx, b, c)))
                elif bc is not None:
                    new_faces.extend(((a, b, idx), (a, idx, c)))
                else:
                    new_faces.extend(((a, b, idx), (b, c, idx)))
            elif len(mids) == 2:
                if ab is None:
                    new_faces.extend((
                        (a, b, bc[0]), (a, bc[0], ca[0]), (ca[0], bc[0], c),
                    ))
                elif bc is None:
                    new_faces.extend((
                        (a, ab[0], ca[0]), (ab[0], b, c), (ca[0], ab[0], c),
                    ))
                else:
                    new_faces.extend((
                        (a, ab[0], c), (ab[0], b, bc[0]), (ab[0], bc[0], c),
                    ))
            else:
                new_faces.extend((
                    (a, ab[0], ca[0]),
                    (ab[0], b, bc[0]),
                    (ca[0], bc[0], c),
                    (ab[0], bc[0], ca[0]),
                ))
        faces = new_faces
    _refuse_if_too_many(node, faces)
    err_max = _max_chord_error(pts, faces, warp_kw)
    if err_max > deflection:
        raise FeatureBuildError(
            CHORD_ERROR.format(
                name=node.name, error=err_max, deflection=deflection))
    return pts, faces


def _max_chord_error(pts, faces, warp_kw) -> float:
    """Largest post-warp midpoint-to-chord distance over unique edges."""
    edges = set()
    for a, b, c in faces:
        for i, j in ((a, b), (b, c), (c, a)):
            edges.add((i, j) if i < j else (j, i))
    if not edges:
        return 0.0
    keys = list(edges)
    a_idx = np.array([k[0] for k in keys], dtype=np.int64)
    b_idx = np.array([k[1] for k in keys], dtype=np.int64)
    pa = np.asarray([pts[i] for i in a_idx], dtype=np.float64)
    pb = np.asarray([pts[i] for i in b_idx], dtype=np.float64)
    mid = 0.5 * (pa + pb)
    wa = np.asarray(_warp_points(pa, **warp_kw), dtype=np.float64)
    wb = np.asarray(_warp_points(pb, **warp_kw), dtype=np.float64)
    wm = np.asarray(_warp_points(mid, **warp_kw), dtype=np.float64)
    err = np.linalg.norm(wm - 0.5 * (wa + wb), axis=1)
    return float(np.max(err))


def _refuse_if_too_many(node, triangles) -> None:
    count = len(triangles)
    if count > MAX_TRIANGLES:
        raise FeatureBuildError(
            TOO_MANY_TRIANGLES.format(
                name=node.name, count=count, cap=MAX_TRIANGLES)
        )


def _solid_from_triangles(node, positions, triangles):
    """Sew the warped triangles. The only rebuild path — no fallback."""
    if not positions or not triangles:
        raise FeatureBuildError(REBUILD.format(name=node.name))
    shape = _solid_from_sewn_triangles(node, positions, triangles)
    if shape is None or shape.IsNull():
        raise FeatureBuildError(REBUILD.format(name=node.name))
    return shape


def _solid_from_sewn_triangles(node, positions, triangles):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.gp import gp_Pnt

    sewer = BRepBuilderAPI_Sewing(_SEW_TOL_MM)
    for a, b, c in triangles:
        poly = BRepBuilderAPI_MakePolygon()
        poly.Add(gp_Pnt(*positions[a]))
        poly.Add(gp_Pnt(*positions[b]))
        poly.Add(gp_Pnt(*positions[c]))
        poly.Close()
        if not poly.IsDone():
            raise FeatureBuildError(SEW_FACE.format(name=node.name))
        face = BRepBuilderAPI_MakeFace(poly.Wire(), True)
        if not face.IsDone():
            raise FeatureBuildError(SEW_FACE.format(name=node.name))
        sewer.Add(face.Face())
    sewer.Perform()
    sewed = sewer.SewedShape()
    if sewed is None or sewed.IsNull():
        raise FeatureBuildError(REBUILD.format(name=node.name))
    return _shell_to_solid(node, sewed)


def _shell_to_solid(node, shape):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeSolid
    from OCC.Core.ShapeFix import ShapeFix_Solid
    from OCC.Core.TopoDS import topods

    solids = _unique_subshapes(shape, 'solid')
    if len(solids) > 1:
        raise FeatureBuildError(
            MULTI_SOLID.format(name=node.name, count=len(solids)))
    if len(solids) == 1:
        n_shells = _count_subshapes(solids[0], 'shell')
        if n_shells > 1:
            raise FeatureBuildError(
                MULTI_SHELL.format(name=node.name, count=n_shells))
        if n_shells < 1:
            raise FeatureBuildError(NO_SOLID.format(name=node.name))
        return solids[0]

    shells = _unique_subshapes(shape, 'shell')
    if len(shells) > 1:
        raise FeatureBuildError(
            MULTI_SHELL.format(name=node.name, count=len(shells)))
    if not shells:
        raise FeatureBuildError(NO_SOLID.format(name=node.name))
    shell = topods.Shell(shells[0])
    fixer = ShapeFix_Solid()
    try:
        solid = fixer.SolidFromShell(shell)
    except Exception as exc:
        raise FeatureBuildError(
            SOLID_FROM_SHELL.format(name=node.name)) from exc
    if solid is not None and not solid.IsNull():
        return solid
    maker = BRepBuilderAPI_MakeSolid(shell)
    if maker.IsDone():
        return maker.Solid()
    raise FeatureBuildError(SOLID_FROM_SHELL.format(name=node.name))


def _require_closed_oriented_solid(evaluator, node, shape):
    """BRepCheck first, then one closed oriented shell, then volume."""
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    if shape is None or shape.IsNull():
        raise FeatureBuildError(NO_SOLID.format(name=node.name))
    if not bool(BRepCheck_Analyzer(shape).IsValid()):
        raise FeatureBuildError(INVALID_SOLID.format(name=node.name))

    solids = _unique_subshapes(shape, 'solid')
    if len(solids) != 1:
        raise FeatureBuildError(
            MULTI_SOLID.format(name=node.name, count=len(solids))
            if solids else NO_SOLID.format(name=node.name)
        )
    solid = solids[0]
    shells = _unique_subshapes(solid, 'shell')
    if len(shells) != 1:
        raise FeatureBuildError(
            MULTI_SHELL.format(name=node.name, count=len(shells))
            if shells else NOT_CLOSED.format(name=node.name)
        )
    shell = shells[0]
    if not bool(BRep_Tool.IsClosed(shell)):
        raise FeatureBuildError(NOT_CLOSED.format(name=node.name))
    free = _free_edge_count(shell)
    if free:
        raise FeatureBuildError(
            FREE_EDGES.format(name=node.name, count=free))

    vol = float(evaluator._solid_volume(solid))
    if vol < 0.0:
        solid.Reverse()
        vol = float(evaluator._solid_volume(solid))
        if vol < 0.0:
            raise FeatureBuildError(REVERSED.format(name=node.name))
        if not bool(BRepCheck_Analyzer(solid).IsValid()):
            raise FeatureBuildError(INVALID_SOLID.format(name=node.name))
    if vol <= _VOLUME_EPS_MM3:
        raise FeatureBuildError(
            NO_VOLUME.format(name=node.name, volume=vol))
    return solid


def _free_edge_count(shell) -> int:
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCC.Core.TopExp import topexp
    from OCC.Core.TopoDS import topods
    from OCC.Core.TopTools import TopTools_IndexedDataMapOfShapeListOfShape

    ancestors = TopTools_IndexedDataMapOfShapeListOfShape()
    topexp.MapShapesAndAncestors(
        shell, TopAbs_EDGE, TopAbs_FACE, ancestors)
    free = 0
    for index in range(1, ancestors.Size() + 1):
        edge = topods.Edge(ancestors.FindKey(index))
        if BRep_Tool.Degenerated(edge):
            continue
        if ancestors.FindFromIndex(index).Size() < 2:
            free += 1
    return free


def _count_subshapes(shape, kind: str) -> int:
    return len(_unique_subshapes(shape, kind))


def _unique_subshapes(shape, kind: str):
    from OCC.Core.TopAbs import TopAbs_SHELL, TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    if shape is None:
        return []
    if shape.IsNull():
        return []
    occ_kind = TopAbs_SOLID if kind == 'solid' else TopAbs_SHELL
    seen = TopTools_IndexedMapOfShape()
    walk = TopExp_Explorer(shape, occ_kind)
    while walk.More():
        seen.Add(walk.Current())
        walk.Next()
    return [seen.FindKey(i) for i in range(1, seen.Size() + 1)]
