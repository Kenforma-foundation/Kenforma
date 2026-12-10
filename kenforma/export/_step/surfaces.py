"""OCC builders for surface_extrude, surface_revolve, knit, replace_face,
planar_surface, surface_trim, and surface_extend.

The evaluator dispatches here. Authoring lives in
``kenforma.part.surfaces`` and does not import OCC.
"""

from __future__ import annotations

from kenforma.export._step.errors import FeatureBuildError
from kenforma.part.surfaces import (
    _name_echo,
    DEFAULT_KNIT_TOLERANCE_MM,
    EXTEND_CURVED_EDGE,
    EXTEND_CURVED_FACE,
    EXTEND_CURVED_NEIGHBOR,
    EXTEND_NO_SURFACE,
    EXTEND_NOT_BOUND,
    EXTEND_NOT_ON_SURFACE,
    EXTEND_ONE_PER_FACE,
    EXTEND_SHARED_EDGE,
    EXTEND_STALE,
    KNIT_GAP,
    KNIT_MANY_SHELLS,
    KNIT_NO_SURFACE,
    KNIT_OPEN_SOLID,
    KNIT_STRAY_FACES,
    OFFSET_NOT_PLANAR,
    PLANAR_SURFACE_MANY_FACES,
    PLANAR_SURFACE_OPEN,
    REPLACE_MANY_KEEPERS,
    REPLACE_NO_ADJACENT,
    REPLACE_NO_BODY,
    REPLACE_NO_INTERSECT,
    REPLACE_NO_SEPARATE,
    REPLACE_NO_SURFACE,
    TRIM_KEEP_OFF,
    TRIM_KEEP_ON_CUT,
    TRIM_NO_INTERSECT,
    TRIM_NO_SURFACE,
    TRIM_NO_TOOL,
    TRIM_NONPLANAR_TOOL,
    TRIM_PICK_TOL_MM,
    TRIM_STALE,
    TRIM_UNDECIDED,
    format_trim_point,
    named_face_on_surface,
)

#: Nearby-but-unsewn edges closer than this (mm) and farther than
#: the knit tolerance are a gap refusal, not a disjoint pair.
_KNIT_NEARBY_MM = 1.0

#: Distance at or below this (mm) counts as intersecting.
_INTERSECT_MM = 1e-6


def build_surface_extrude(evaluator, node, params, current_solid):
    """Sweep a sketch wire into an open surface body. Does not fuse."""
    shape = _surface_prism(evaluator, node, params)
    _store_surface(evaluator, node.name, shape, node)
    evaluator._cache_seed_shape(
        node.name, shape, additive=False, node=node)
    return current_solid


def build_knit(evaluator, node, params, current_solid):
    """Sew named surface bodies. ``solid=True`` makes a closed solid."""
    names = list(params.get('surfaces') or [])
    if not names:
        raise FeatureBuildError(
            f"'{node.name}': knit has no surfaces."
        )
    shapes = [_lookup_surface(evaluator, node, name) for name in names]
    try:
        tol_si = float(params.get('tolerance_si'))
    except (TypeError, ValueError):
        tol_si = 0.0
    tol_mm = max(0.0, tol_si * 1000.0)
    gap = _unsewn_gap_mm(shapes, tol_mm)
    if gap is not None and gap > tol_mm:
        raise FeatureBuildError(
            KNIT_GAP.format(name=node.name, gap=gap, tol=tol_mm)
        )
    sewn = _sew_shapes(shapes, tol_mm)
    if sewn is None or getattr(sewn, 'IsNull', lambda: True)():
        raise FeatureBuildError(
            f"'{node.name}': knit produced no shape."
        )
    make_solid = bool(params.get('solid'))
    if make_solid:
        n_closed = _count_closed_shells(sewn)
        n_open = _count_open_shells(sewn)
        if n_closed > 1:
            raise FeatureBuildError(
                KNIT_MANY_SHELLS.format(name=node.name, n=n_closed)
            )
        if n_closed != 1:
            raise FeatureBuildError(KNIT_OPEN_SOLID.format(name=node.name))
        if n_open or _has_stray_faces(sewn):
            raise FeatureBuildError(KNIT_STRAY_FACES.format(name=node.name))
        if not _is_closed_shell(sewn):
            raise FeatureBuildError(KNIT_OPEN_SOLID.format(name=node.name))
        solid = _solid_from_shell(sewn)
        if solid is None or not _shape_has_solid(solid):
            raise FeatureBuildError(KNIT_OPEN_SOLID.format(name=node.name))
        for name in names:
            _drop_surface(
                evaluator, name, _feature_for_host(evaluator, name))
        evaluator._cache_seed_shape(
            node.name, solid, additive=True, node=node)
        return evaluator._fuse(current_solid, solid)
    for name in names:
        _drop_surface(
            evaluator, name, _feature_for_host(evaluator, name))
    _store_surface(evaluator, node.name, sewn, node)
    evaluator._cache_seed_shape(
        node.name, sewn, additive=False, node=node)
    return current_solid


def build_replace_face(evaluator, node, params, current_solid):
    """Replace one solid face with an intersecting surface."""
    if current_solid is None or getattr(current_solid, 'IsNull', lambda: True)():
        raise FeatureBuildError(REPLACE_NO_BODY.format(name=node.name))
    face_id = params.get('face')
    surface_name = params.get('surface')
    if not face_id:
        raise FeatureBuildError(
            f"'{node.name}': replace_face has no face."
        )
    if not surface_name:
        raise FeatureBuildError(
            REPLACE_NO_SURFACE.format(
                name=node.name,
                surface=_name_echo(surface_name) if isinstance(surface_name, str)
                else surface_name)
        )
    surface = _lookup_surface(evaluator, node, surface_name)
    if not _shapes_intersect(current_solid, surface):
        raise FeatureBuildError(
            REPLACE_NO_INTERSECT.format(
                name=node.name, old=face_id, new=_name_echo(surface_name))
        )
    old_faces = _resolve_named_faces(
        evaluator, node, current_solid, face_id)
    if not _surface_covers_old_faces(surface, old_faces):
        raise FeatureBuildError(
            REPLACE_NO_SEPARATE.format(
                name=node.name, old=face_id, new=_name_echo(surface_name))
        )
    result, reason = _split_keep_opposite(
        current_solid, surface, old_faces)
    if result is None or getattr(result, 'IsNull', lambda: True)():
        if reason == 'many':
            refusal = REPLACE_MANY_KEEPERS
        elif reason == 'adjacent':
            refusal = REPLACE_NO_ADJACENT
        else:
            refusal = REPLACE_NO_SEPARATE
        raise FeatureBuildError(
            refusal.format(
                name=node.name, old=face_id, new=_name_echo(surface_name))
        )
    _drop_surface(
        evaluator, surface_name, _feature_for_host(evaluator, surface_name))
    evaluator._cache_seed_shape(
        node.name, result, additive=False, node=node)
    return result


def build_surface_revolve(evaluator, node, params, current_solid):
    """Revolve a sketch wire into an open surface body. Does not fuse."""
    shape = _surface_revol(evaluator, node, params)
    _store_surface(evaluator, node.name, shape, node)
    evaluator._cache_seed_shape(
        node.name, shape, additive=False, node=node)
    return current_solid


def attach_surface_bodies(evaluator, current_solid):
    """Compound leftover surface bodies onto the accumulator."""
    leftover = [
        shape for shape in (getattr(evaluator, '_surface_bodies', {}) or {}).values()
        if shape is not None
    ]
    if not leftover:
        return current_solid
    if current_solid is None:
        if len(leftover) == 1:
            return leftover[0]
        return evaluator._compound_shapes(leftover)
    return evaluator._compound_shapes([current_solid, *leftover])


def shape_has_solid(shape) -> bool:
    """True when ``shape`` contains at least one ``TopAbs_SOLID``."""
    return _shape_has_solid(shape)


def _surface_prism(evaluator, node, params):
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.gp import gp_Vec
    from kenforma.geometry._propagation import extrude_face_shift_mm
    from kenforma.export._step.occ_util import _translate_shape

    sk, plane_obj = evaluator._resolve_sketch(params)
    if sk is None:
        raise FeatureBuildError(
            f"'{node.name}': sketch {params.get('sketch')!r} was not found."
        )
    depth = params.get('depth_si')
    if depth is None or float(depth) <= 0.0:
        raise FeatureBuildError(
            f"'{node.name}': surface_extrude depth is missing or not positive."
        )
    base = _surface_profile_base(evaluator, sk, plane_obj, node)
    nx, ny, nz = evaluator._plane_normal(plane_obj)
    depth_mm = float(depth) * 1000.0
    sign = evaluator._prism_sign(node, params, nx, ny, nz)
    shift, depth_mm = extrude_face_shift_mm(
        params, (nx, ny, nz), sign, depth_mm)
    if any(shift):
        base = _translate_shape(base, *shift)
    prism_vec = gp_Vec(
        nx * depth_mm * sign,
        ny * depth_mm * sign,
        nz * depth_mm * sign,
    )
    prism = BRepPrimAPI_MakePrism(base, prism_vec)
    if not prism.IsDone():
        raise FeatureBuildError(
            f"'{node.name}': BRepPrimAPI_MakePrism failed for surface_extrude."
        )
    shape = prism.Shape()
    if shape is None or shape.IsNull():
        raise FeatureBuildError(
            f"'{node.name}': surface_extrude produced no shape."
        )
    if _shape_has_solid(shape):
        raise FeatureBuildError(
            f"'{node.name}': surface_extrude produced a solid; "
            f"a surface body must stay open."
        )
    return shape


def _surface_revol(evaluator, node, params):
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt

    sk, plane_obj = evaluator._resolve_sketch(params)
    if sk is None:
        raise FeatureBuildError(
            f"'{node.name}': sketch {params.get('sketch')!r} was not found."
        )
    angle = params.get('angle_rad')
    if angle is None or float(angle) <= 0.0:
        raise FeatureBuildError(
            f"'{node.name}': surface_revolve angle is missing or not positive."
        )
    base = _surface_profile_base(evaluator, sk, plane_obj, node)
    px, py, pz = (float(v) * 1000.0 for v in params.get(
        'axis_point', (0.0, 0.0, 0.0)))
    dx, dy, dz = (float(v) for v in params.get(
        'axis_dir', (0.0, 0.0, 1.0)))
    ax = gp_Ax1(gp_Pnt(px, py, pz), gp_Dir(dx, dy, dz))
    if float(angle) > 2.0 * 3.141592653589793 + 1e-12:
        raise FeatureBuildError(
            f"'{node.name}': surface_revolve angle exceeds a full turn."
        )
    revol = BRepPrimAPI_MakeRevol(base, ax, float(angle))
    if not revol.IsDone():
        raise FeatureBuildError(
            f"'{node.name}': BRepPrimAPI_MakeRevol failed for surface_revolve."
        )
    shape = revol.Shape()
    if shape is None or shape.IsNull():
        raise FeatureBuildError(
            f"'{node.name}': surface_revolve produced no shape."
        )
    if _shape_has_solid(shape):
        raise FeatureBuildError(
            f"'{node.name}': surface_revolve produced a solid; "
            f"a surface body must stay open."
        )
    if _count_faces(shape) < 1:
        raise FeatureBuildError(
            f"'{node.name}': surface_revolve produced no faces.",
            reason='empty_shell',
        )
    if not _shape_is_valid(shape):
        raise FeatureBuildError(
            f"'{node.name}': surface_revolve produced an invalid shell.",
            reason='invalid_shell',
        )
    return shape


def _surface_profile_base(evaluator, sk, plane_obj, node):
    """Wire (or compound of wires) for an open or closed sketch."""
    from kenforma.export.sketch_loops import closed_profile_loops

    try:
        loops = closed_profile_loops(sk, feature=node.name)
    except FeatureBuildError:
        loops = None
    if loops:
        wires = [evaluator._occ_wire(loop, plane_obj) for loop in loops]
        if len(wires) == 1:
            return wires[0]
        return evaluator._compound_shapes(wires)
    return evaluator._open_wire(
        sk, plane_obj, node, role='surface profile')


def _store_surface(evaluator, name, shape, node=None) -> None:
    cache = getattr(evaluator, '_surface_bodies', None)
    if cache is None:
        cache = {}
        evaluator._surface_bodies = cache
    # Key by the occurrence stem (``Wall``, ``Wall.occ_2``) so a
    # later same-named body does not overwrite this one and so
    # leftover compounding keeps every occurrence (#4378 FU-1
    # HIGH-1 / Kernel MED-2). A unique name has stem == name.
    cache[_face_stem_of(node) or str(name)] = shape


def _face_stem_of(node):
    if node is None:
        return None
    from kenforma.part.feature_names import face_stem
    stem = face_stem(node)
    return stem if isinstance(stem, str) and stem else None


def _drop_surface(evaluator, name, node=None) -> None:
    cache = getattr(evaluator, '_surface_bodies', None)
    if cache is not None:
        # Rank 1 keeps the bare stem ``Wall``. An op on Wall #1
        # stores ``'Wall'`` and must pop cache['Wall'], even when
        # later duplicates make the bare name ambiguous (Andrew
        # rejected a refusal here).
        cache.pop(_face_stem_of(node) or str(name), None)


def _lookup_surface(evaluator, node, name, *, as_tool: bool = False):
    cache = getattr(evaluator, '_surface_bodies', None) or {}
    shape = cache.get(str(name))
    if shape is None:
        host = _feature_for_host(evaluator, name)
        stem = _face_stem_of(host)
        if stem:
            shape = cache.get(stem)
    if shape is not None:
        return shape
    seed_node = _feature_for_host(evaluator, name)
    seed = evaluator._lookup_seed(str(name), seed_node)
    if seed is not None and seed[0] is not None:
        return seed[0]
    kind = getattr(node, 'kind', None)
    if kind == 'knit':
        raise FeatureBuildError(
            KNIT_NO_SURFACE.format(name=node.name, surface=_name_echo(name))
        )
    if kind == 'surface_trim':
        if as_tool:
            raise FeatureBuildError(
                TRIM_NO_TOOL.format(name=node.name, tool=_name_echo(name))
            )
        raise FeatureBuildError(
            TRIM_NO_SURFACE.format(name=node.name, surface=_name_echo(name))
        )
    if kind == 'surface_extend':
        raise FeatureBuildError(
            EXTEND_NO_SURFACE.format(name=node.name, surface=_name_echo(name))
        )
    raise FeatureBuildError(
        REPLACE_NO_SURFACE.format(name=node.name, surface=_name_echo(name))
    )


def _sew_shapes(shapes, tol_mm: float):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Sewing
    from OCC.Core.TopAbs import TopAbs_FACE

    sew = (BRepBuilderAPI_Sewing(float(tol_mm))
           if tol_mm > 0.0 else BRepBuilderAPI_Sewing())
    for shape in shapes:
        for face in _iter_sub(shape, TopAbs_FACE):
            sew.Add(face)
    sew.Perform()
    sewn = sew.SewedShape()
    return sewn


def _unsewn_gap_mm(shapes, tol_mm: float):
    """Largest nearby inter-body gap, or None when every pair meets."""
    from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape
    from OCC.Core.TopAbs import TopAbs_EDGE

    edges = [_list_sub(shape, TopAbs_EDGE) for shape in shapes]
    worst = None
    nearby = max(_KNIT_NEARBY_MM, 10.0 * float(tol_mm))
    for i, lefts in enumerate(edges):
        for rights in edges[i + 1:]:
            for left in lefts:
                for right in rights:
                    extrema = BRepExtrema_DistShapeShape(left, right)
                    extrema.Perform()
                    if not extrema.IsDone() or extrema.NbSolution() < 1:
                        continue
                    dist = float(extrema.Value())
                    if dist <= float(tol_mm):
                        continue
                    if dist <= nearby:
                        if worst is None or dist > worst:
                            worst = dist
    return worst


def _is_closed_shell(shape) -> bool:
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_SHELL, TopAbs_SOLID

    if shape is None or getattr(shape, 'IsNull', lambda: True)():
        return False
    if _shape_has_solid(shape):
        return True
    closed = False
    for shell in _iter_sub(shape, TopAbs_SHELL):
        if BRep_Tool.IsClosed(shell):
            closed = True
        else:
            return False
    if closed:
        return True
    # A single sewn face is not closed. A compound of faces that
    # already form a closed shell may still be a SHELL.
    solids = _count_sub(shape, TopAbs_SOLID)
    shells = _count_sub(shape, TopAbs_SHELL)
    return solids >= 1 and shells >= 1


def _count_closed_shells(shape) -> int:
    """Closed shells on ``shape``, including those inside solids."""
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_SHELL

    if shape is None or getattr(shape, 'IsNull', lambda: True)():
        return 0
    return sum(
        1 for shell in _iter_sub(shape, TopAbs_SHELL)
        if BRep_Tool.IsClosed(shell)
    )


def _count_open_shells(shape) -> int:
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_SHELL

    if shape is None or getattr(shape, 'IsNull', lambda: True)():
        return 0
    return sum(
        1 for shell in _iter_sub(shape, TopAbs_SHELL)
        if not BRep_Tool.IsClosed(shell)
    )


def _has_stray_faces(shape) -> bool:
    """True when a face is not part of the closed shell(s)."""
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_SHELL

    if shape is None or getattr(shape, 'IsNull', lambda: True)():
        return False
    n_all = _count_sub(shape, TopAbs_FACE)
    n_in_closed = 0
    for shell in _iter_sub(shape, TopAbs_SHELL):
        if BRep_Tool.IsClosed(shell):
            n_in_closed += _count_sub(shell, TopAbs_FACE)
    return n_all > n_in_closed


def _solid_from_shell(shape):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeSolid
    from OCC.Core.TopAbs import TopAbs_SHELL, TopAbs_SOLID
    from OCC.Core.TopoDS import topods

    if _shape_has_solid(shape):
        for solid in _iter_sub(shape, TopAbs_SOLID):
            return solid
        return shape
    solid = None
    try:
        from OCC.Core.ShapeFix import ShapeFix_Solid
        for shell in _iter_sub(shape, TopAbs_SHELL):
            fixer = ShapeFix_Solid()
            if hasattr(fixer, 'SetCreateOpenSolidMode'):
                fixer.SetCreateOpenSolidMode(False)
            solid = fixer.SolidFromShell(topods.Shell(shell))
            if solid is not None and not solid.IsNull():
                return solid
    except Exception:
        solid = None
    maker = BRepBuilderAPI_MakeSolid()
    added = False
    for shell in _iter_sub(shape, TopAbs_SHELL):
        maker.Add(topods.Shell(shell))
        added = True
    if added and maker.IsDone():
        return maker.Solid()
    return solid


def _shapes_intersect(solid, surface) -> bool:
    from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape

    extrema = BRepExtrema_DistShapeShape(solid, surface)
    extrema.Perform()
    if not extrema.IsDone() or extrema.NbSolution() < 1:
        return False
    return float(extrema.Value()) <= _INTERSECT_MM


def _resolve_named_faces(evaluator, node, solid, ident):
    from kenforma.export._step.face_ops import _resolve_op_faces

    return _resolve_op_faces(
        evaluator, node, {'faces': [ident]}, solid, op='replace_face')


def _split_keep_opposite(solid, surface, old_faces):
    """Split the host solid by ``surface`` and keep the opposite piece.

    Solids the old face does not sit on are not sent to the
    splitter; they are re-attached unchanged. Returns
    ``(shape, None)`` on success. Returns ``(None, reason)`` when
    the split did not replace the old face: ``'separate'`` if the
    surface did not cut that face off, ``'adjacent'`` if the
    removed piece is not bounded by the old face, the new surface
    and the old face's neighbouring sides, ``'many'`` if more than
    one piece qualifies to be kept.
    """
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Splitter
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopTools import TopTools_ListOfShape

    originals = list(_iter_sub(solid, TopAbs_SOLID))
    if not originals:
        return None, 'separate'
    hosts = [
        body for body in originals
        if _piece_contains_old_face(body, old_faces)
    ]
    untouched = [
        body for body in originals
        if not _piece_contains_old_face(body, old_faces)
    ]
    if not hosts:
        return None, 'separate'
    host = hosts[0] if len(hosts) == 1 else _compound_solids(hosts)
    args = TopTools_ListOfShape()
    args.Append(host)
    tools = TopTools_ListOfShape()
    tools.Append(surface)
    splitter = BRepAlgoAPI_Splitter()
    splitter.SetArguments(args)
    splitter.SetTools(tools)
    splitter.Build()
    if not splitter.IsDone():
        return None, 'separate'
    pieces = list(_iter_sub(splitter.Shape(), TopAbs_SOLID))
    if len(pieces) < 2:
        return None, 'separate'
    dropped = [
        piece for piece in pieces
        if _piece_contains_old_face(piece, old_faces)
    ]
    keep = [
        piece for piece in pieces
        if not _piece_contains_old_face(piece, old_faces)
    ]
    if not keep or not dropped:
        return None, 'separate'
    neighbours = _neighbour_faces(solid, old_faces)
    adjacent = [
        piece for piece in keep
        if _piece_adjacent_to_neighbours(piece, neighbours)
        and _piece_has_cutter_face(piece, surface)
    ]
    if (
        not adjacent
        or not all(
            _is_replace_cap(piece, old_faces, surface, neighbours)
            for piece in dropped
        )
    ):
        return None, 'adjacent'
    if len(adjacent) > 1:
        return None, 'many'
    kept = adjacent[0]
    if not untouched:
        return kept, None
    return _compound_solids([kept, *untouched]), None


def _compound_solids(shapes):
    """Compound two or more solids. A single shape is returned as-is."""
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.TopoDS import TopoDS_Compound

    if len(shapes) == 1:
        return shapes[0]
    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)
    for shape in shapes:
        builder.Add(compound, shape)
    return compound


def _surface_covers_old_faces(surface, old_faces) -> bool:
    """True when ``surface`` covers every old face, not merely touches it."""
    samples = []
    for _named, occ in old_faces:
        samples.extend(_face_samples_with_normals(occ))
    if not samples:
        return False
    touching = 0
    for point, normal in samples:
        dist = _ray_hit_distance_mm(point, normal, surface)
        if dist is None:
            return False
        if dist <= _INTERSECT_MM:
            touching += 1
    return touching < len(samples)


def _piece_contains_old_face(piece, old_faces) -> bool:
    """True when the old-face centroid or a face sample still lies on ``piece``."""
    from OCC.Core.TopAbs import TopAbs_FACE

    faces = list(_iter_sub(piece, TopAbs_FACE))
    if not faces:
        return False
    for _named, occ in old_faces:
        centre = _face_centre_mm(occ)
        if any(_point_on_face(centre, face) for face in faces):
            return True
        for point, _normal in _face_samples_with_normals(occ, n=3):
            if any(_point_on_face(point, face) for face in faces):
                return True
    return False


def _neighbour_faces(solid, old_faces) -> list:
    """Faces of ``solid`` that share an edge with an old face."""
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCC.Core.TopExp import topexp
    from OCC.Core.TopTools import TopTools_IndexedDataMapOfShapeListOfShape

    ancestors = TopTools_IndexedDataMapOfShapeListOfShape()
    topexp.MapShapesAndAncestors(solid, TopAbs_EDGE, TopAbs_FACE, ancestors)
    old_occ = [occ for _named, occ in old_faces]
    found = []
    for occ in old_occ:
        for edge in _iter_sub(occ, TopAbs_EDGE):
            for face in _ancestor_faces(ancestors, edge):
                if any(face.IsSame(old) for old in old_occ):
                    continue
                if any(face.IsSame(seen) for seen in found):
                    continue
                found.append(face)
    return found


def _ancestor_faces(ancestors, edge) -> list:
    try:
        lst = ancestors.FindFromKey(edge)
    except Exception:
        return []
    if lst is None or lst.Size() < 1:
        return []
    if lst.Size() == 1:
        return [lst.First()]
    return [lst.First(), lst.Last()]


def _piece_adjacent_to_neighbours(piece, neighbours) -> bool:
    from OCC.Core.TopAbs import TopAbs_FACE

    if not neighbours:
        return False
    for face in _iter_sub(piece, TopAbs_FACE):
        if any(_face_lies_on_surface(face, neigh) for neigh in neighbours):
            return True
    return False


def _piece_has_cutter_face(piece, surface) -> bool:
    from OCC.Core.TopAbs import TopAbs_FACE

    return any(
        _face_lies_on_surface(face, surface)
        for face in _iter_sub(piece, TopAbs_FACE)
    )


def _is_replace_cap(piece, old_faces, surface, neighbours) -> bool:
    """Dropped piece uses only the old face, the cutter, and neighbour sides."""
    from OCC.Core.TopAbs import TopAbs_FACE

    faces = list(_iter_sub(piece, TopAbs_FACE))
    if not faces:
        return False
    if not _piece_contains_old_face(piece, old_faces):
        return False
    if not _piece_has_cutter_face(piece, surface):
        return False
    old_occ = [occ for _named, occ in old_faces]
    for face in faces:
        if any(_face_lies_on_surface(face, old) for old in old_occ):
            continue
        if _face_lies_on_surface(face, surface):
            continue
        if any(_face_lies_on_surface(face, neigh) for neigh in neighbours):
            continue
        return False
    return True


def _face_lies_on_surface(face, surface) -> bool:
    samples = _face_samples_with_normals(face, n=3)
    if not samples:
        return False
    return all(_point_on_shape(point, surface) for point, _n in samples)


def _point_on_shape(point, shape) -> bool:
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape
    from OCC.Core.gp import gp_Pnt

    vertex = BRepBuilderAPI_MakeVertex(gp_Pnt(*point)).Vertex()
    extrema = BRepExtrema_DistShapeShape(vertex, shape)
    extrema.Perform()
    return (
        extrema.IsDone()
        and extrema.NbSolution() >= 1
        and float(extrema.Value()) <= _INTERSECT_MM
    )


def _face_samples_with_normals(face, n=5):
    """Interior UV samples on ``face`` with unit surface normals."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.gp import gp_Pnt, gp_Vec
    from OCC.Core.TopAbs import TopAbs_REVERSED

    adaptor = BRepAdaptor_Surface(face, True)
    umin, umax = adaptor.FirstUParameter(), adaptor.LastUParameter()
    vmin, vmax = adaptor.FirstVParameter(), adaptor.LastVParameter()
    samples = []
    for i in range(n):
        u = umin + (umax - umin) * (i + 0.5) / n
        for j in range(n):
            v = vmin + (vmax - vmin) * (j + 0.5) / n
            pnt = adaptor.Value(u, v)
            point = (float(pnt.X()), float(pnt.Y()), float(pnt.Z()))
            if not _point_on_face(point, face):
                continue
            try:
                origin = gp_Pnt()
                du = gp_Vec()
                dv = gp_Vec()
                adaptor.D1(u, v, origin, du, dv)
                normal = du.Crossed(dv)
                if normal.Magnitude() <= 1e-12:
                    continue
                normal.Normalize()
                nx, ny, nz = (
                    float(normal.X()), float(normal.Y()), float(normal.Z()))
            except Exception:
                continue
            if face.Orientation() == TopAbs_REVERSED:
                nx, ny, nz = -nx, -ny, -nz
            samples.append((point, (nx, ny, nz)))
    return samples


def _ray_hit_distance_mm(point, normal, surface):
    """Distance along ``normal`` from ``point`` to ``surface``, or None."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape
    from OCC.Core.gp import gp_Pnt

    nx, ny, nz = normal
    span = 1.0e4
    start = gp_Pnt(
        point[0] - nx * span, point[1] - ny * span, point[2] - nz * span)
    end = gp_Pnt(
        point[0] + nx * span, point[1] + ny * span, point[2] + nz * span)
    maker = BRepBuilderAPI_MakeEdge(start, end)
    if not maker.IsDone():
        return None
    extrema = BRepExtrema_DistShapeShape(maker.Edge(), surface)
    extrema.Perform()
    if not extrema.IsDone() or extrema.NbSolution() < 1:
        return None
    hits = []
    for index in range(1, extrema.NbSolution() + 1):
        on_ray = extrema.PointOnShape1(index)
        on_surf = extrema.PointOnShape2(index)
        if _dist2(
            (on_ray.X(), on_ray.Y(), on_ray.Z()),
            (on_surf.X(), on_surf.Y(), on_surf.Z()),
        ) > _INTERSECT_MM * _INTERSECT_MM:
            continue
        hits.append(_dist2(
            point, (on_surf.X(), on_surf.Y(), on_surf.Z())))
    if not hits:
        return None
    return min(hits) ** 0.5


def _face_centre_mm(face):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.SurfaceProperties(face, props)
    centre = props.CentreOfMass()
    return (float(centre.X()), float(centre.Y()), float(centre.Z()))


def _point_on_face(point, face) -> bool:
    from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCC.Core.gp import gp_Pnt

    vertex = BRepBuilderAPI_MakeVertex(gp_Pnt(*point)).Vertex()
    extrema = BRepExtrema_DistShapeShape(vertex, face)
    extrema.Perform()
    return (
        extrema.IsDone()
        and extrema.NbSolution() >= 1
        and float(extrema.Value()) <= _INTERSECT_MM
    )


def _volume_mm3(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return float(props.Mass())


def _dist2(left, right) -> float:
    dx = left[0] - right[0]
    dy = left[1] - right[1]
    dz = left[2] - right[2]
    return dx * dx + dy * dy + dz * dz


def _count_faces(shape) -> int:
    from OCC.Core.TopAbs import TopAbs_FACE

    return _count_sub(shape, TopAbs_FACE)


def _shape_is_valid(shape) -> bool:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    try:
        return bool(BRepCheck_Analyzer(shape).IsValid())
    except Exception:
        return False


def _shape_has_solid(shape) -> bool:
    from OCC.Core.TopAbs import TopAbs_SOLID

    if shape is None:
        return False
    try:
        if shape.IsNull():
            return False
        if shape.ShapeType() == TopAbs_SOLID:
            return True
    except Exception:
        return False
    return _count_sub(shape, TopAbs_SOLID) >= 1


def _iter_sub(shape, kind):
    from OCC.Core.TopExp import TopExp_Explorer

    if shape is None:
        return
    walk = TopExp_Explorer(shape, kind)
    while walk.More():
        yield walk.Current()
        walk.Next()


def _list_sub(shape, kind) -> list:
    return list(_iter_sub(shape, kind))


def _count_sub(shape, kind) -> int:
    return sum(1 for _ in _iter_sub(shape, kind))


def build_surface_offset(evaluator, node, params, current_solid):
    """Offset a named planar face into a new surface body. Host is kept."""
    ident = params.get('face')
    if not ident:
        raise FeatureBuildError(
            f"'{node.name}': surface_offset has no face."
        )
    try:
        distance_mm = float(params.get('distance_si')) * 1000.0
    except (TypeError, ValueError):
        raise FeatureBuildError(
            f"'{node.name}': surface_offset distance is missing."
        ) from None
    if distance_mm == 0.0:
        raise FeatureBuildError(
            f"'{node.name}': surface_offset distance is zero."
        )
    faces = _resolve_surface_or_solid_faces(
        evaluator, node, ident, current_solid)
    shape = _offset_faces(faces, distance_mm, node)
    _require_valid(shape, node)
    _store_surface(evaluator, node.name, shape, node)
    evaluator._cache_seed_shape(
        node.name, shape, additive=False, node=node)
    return current_solid


def preflight_surface_offset(part, face_id, distance_si, preview) -> bool:
    """Call-time planarity / build check. ``False`` when OCC is missing."""
    ctx = _preflight_evaluator(part)
    if ctx is None:
        return False
    ev, solid = ctx
    node = type('N', (), {
        'name': preview, 'kind': 'surface_offset', 'params': {},
    })()
    faces = _resolve_surface_or_solid_faces(ev, node, face_id, solid)
    shape = _offset_faces(faces, float(distance_si) * 1000.0, node)
    _require_valid(shape, node)
    return True


def _preflight_evaluator(part):
    """``(evaluator, compound)`` or ``None`` when OCC is missing."""
    from kenforma.export._step.occ_util import _occ_available

    if not _occ_available():
        return None
    from kenforma.export.step import FeatureEvaluator

    ev = FeatureEvaluator(part, posed=False)
    compound, _shapes = ev.evaluate(use_cache=False)
    return ev, compound


def _offset_faces(faces, distance_mm, node):
    pieces = [_offset_one_face(face, distance_mm, node) for face in faces]
    if not pieces:
        raise FeatureBuildError(
            f"'{node.name}': surface_offset produced no shape."
        )
    return pieces[0] if len(pieces) == 1 else _compound_solids(pieces)


def _require_valid(shape, node) -> None:
    """Refuse a result ``BRepCheck_Analyzer`` does not accept."""
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    if shape is None or getattr(shape, 'IsNull', lambda: True)():
        raise FeatureBuildError(
            f"'{node.name}': {node.kind} produced no shape."
        )
    if not BRepCheck_Analyzer(shape).IsValid():
        raise FeatureBuildError(
            f"'{node.name}': {node.kind} produced an invalid shape "
            f"(BRepCheck_Analyzer)."
        )


def _host_stem_from_ident(ident):
    """``Wall.occ_2`` from ``Wall.occ_2.side_2``; ``None`` if unsplit."""
    if not isinstance(ident, str) or '.side_' not in ident:
        return None
    stem = ident.rsplit('.side_', 1)[0]
    return stem or None


def _feature_for_host(evaluator, key):
    """The feature ``key`` names, or ``None`` when missing or ambiguous."""
    part = getattr(evaluator, '_part', None)
    index = getattr(part, '_feature_index', None) if part is not None else None
    if index is None or not key:
        return None
    if index.is_ambiguous(key):
        return None
    return index.get(key)


def _surface_body_for_ident(evaluator, ident, host):
    """The evaluated surface body for ``ident``, or ``None``.

    An occ_ stem (``Wall.occ_2.side_2``) binds that occurrence: the
    stem is looked up with ``part._feature_index.get`` (form C) and
    the cache key is ``face_stem(feature)``. A bare duplicate name
    is not used: the stem is ambiguous, so the call still refuses
    it (HIGH-1 / form C). ``created_by`` is used only when it is
    not ambiguous.
    """
    cache = getattr(evaluator, '_surface_bodies', None) or {}
    stem = _host_stem_from_ident(ident)
    feature = _feature_for_host(evaluator, stem)
    if feature is not None:
        shape = cache.get(_face_stem_of(feature) or '')
        if shape is not None:
            return shape
    if host and host != stem:
        feature = _feature_for_host(evaluator, host)
        if feature is not None:
            return cache.get(_face_stem_of(feature) or '')
    return None


def _resolve_surface_or_solid_faces(evaluator, node, ident, current_solid):
    """OCC faces for a named face on a surface body or the solid."""
    from kenforma.export._step.face_ops import _face_for_op

    named = _face_for_op(evaluator, node, ident, op=node.kind)
    host = getattr(named, 'created_by', None)
    shape = _surface_body_for_ident(evaluator, ident, host)
    if shape is not None:
        return _faces_on(evaluator, node, named, shape)
    if current_solid is not None and not getattr(
            current_solid, 'IsNull', lambda: True)():
        return evaluator._matched_faces_on(
            current_solid, named, node, node.kind)
    seed_key = _host_stem_from_ident(ident) or host
    if seed_key:
        # LOW-3: _seed_occurrence keys by node. Pass the HOST
        # occurrence, not this consumer node.
        seed_node = _feature_for_host(evaluator, seed_key)
        seed = evaluator._lookup_seed(str(seed_key), seed_node)
        if seed is not None and seed[0] is not None:
            return _faces_on(evaluator, node, named, seed[0])
    raise FeatureBuildError(
        f"'{node.name}': could not identify {ident!r} on a surface "
        f"or solid."
    )


#: Kinds whose ``<stem>.side_<i>`` names follow the evaluated body's
#: own face order (OCC explorer order). The order is re-read every
#: build; nothing is saved.
_SIDE_ORDERED_KINDS = frozenset({
    'surface_extrude', 'surface_revolve', 'surface_trim', 'surface_extend',
})


def _side_index(evaluator, named):
    """Return ``i`` when ``named`` is ``<stem>.side_<i>`` of a side-ordered body.

    ``named.identifier`` must be ``<stem>.side_<digits>`` and
    ``named.created_by`` must be a feature whose kind is in
    ``_SIDE_ORDERED_KINDS``. The index is the evaluated body's own
    face order and is re-read every build; nothing is saved.
    """
    ident = getattr(named, 'identifier', None)
    if not isinstance(ident, str):
        return None
    stem, sep, rest = ident.rpartition('.')
    if not stem or sep != '.' or not rest.startswith('side_'):
        return None
    digits = rest[len('side_'):]
    if not (digits.isascii() and digits.isdecimal()):
        return None
    created = getattr(named, 'created_by', None)
    if not created:
        return None
    part = getattr(evaluator, '_part', None)
    if part is None:
        return None
    # The builder's soft lookup on the face's own stem (#4378 Kernel
    # FU-1): ``Wall.occ_2`` names one occurrence and binds it; a bare
    # stem shared by two features stays unbound (None), so the call
    # refuses it as before. A missing name is None, not a raise.
    index = getattr(part, '_feature_index', None)
    if index is None or index.is_ambiguous(stem):
        return None
    feature = index.get(stem)
    if feature is None:
        return None
    if getattr(feature, 'kind', None) not in _SIDE_ORDERED_KINDS:
        return None
    return int(digits)


def _faces_on(evaluator, node, named, shape):
    """Bind ``named`` to face(s) of ``shape``.

    A one-face body is that face. On a multi-face body whose kind is
    in ``_SIDE_ORDERED_KINDS``, ``<stem>.side_<i>`` is the i-th face
    of the evaluated body (OCC explorer order). That order is the
    body's own and is re-read every build; nothing is saved. Otherwise
    the drawing matcher is used.
    """
    from OCC.Core.TopAbs import TopAbs_FACE

    faces = _list_sub(shape, TopAbs_FACE)
    if len(faces) == 1:
        return faces
    index = _side_index(evaluator, named)
    if index is not None and index < len(faces):
        return [faces[index]]
    return evaluator._matched_faces_on(shape, named, node, node.kind)


def _offset_one_face(face, distance_mm, node):
    """Translate a planar face along its normal by ``distance_mm``."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.gp import gp_Trsf, gp_Vec

    try:
        nx, ny, nz = _face_normal(face)
    except (TypeError, RuntimeError, ValueError) as exc:
        raise FeatureBuildError(
            OFFSET_NOT_PLANAR.format(name=node.name)
        ) from exc
    trsf = gp_Trsf()
    trsf.SetTranslation(gp_Vec(
        nx * float(distance_mm),
        ny * float(distance_mm),
        nz * float(distance_mm),
    ))
    moved = BRepBuilderAPI_Transform(face, trsf, True).Shape()
    if moved is None or moved.IsNull():
        raise FeatureBuildError(
            f"'{node.name}': surface_offset transform failed."
        )
    return moved


def _face_normal(face):
    """Outward unit normal of a planar face (orientation applied)."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from OCC.Core.TopAbs import TopAbs_REVERSED

    adaptor = BRepAdaptor_Surface(face, True)
    if adaptor.GetType() != GeomAbs_Plane:
        raise TypeError('face is not a plane')
    direction = adaptor.Plane().Axis().Direction()
    nx, ny, nz = float(direction.X()), float(direction.Y()), float(direction.Z())
    if face.Orientation() == TopAbs_REVERSED:
        nx, ny, nz = -nx, -ny, -nz
    return (nx, ny, nz)


def build_planar_surface(evaluator, node, params, current_solid):
    """Fill a closed sketch profile with a flat surface body.

    The face comes from ``FeatureEvaluator._sketch_to_face``, the same
    builder ``extrude`` uses, so nesting, holes and every refusal match
    a pad of the same sketch. The solid is untouched.
    """
    sk, plane_obj = evaluator._resolve_sketch(params)
    if sk is None:
        raise FeatureBuildError(
            f"'{node.name}': sketch {params.get('sketch')!r} was not found."
        )
    polylines = getattr(sk, '_polylines', None) or {}
    if any(not bool(getattr(pl, 'closed', True))
           for pl in polylines.values()):
        raise FeatureBuildError(
            PLANAR_SURFACE_OPEN.format(name=node.name, sketch=_name_echo(sk.name)),
            reason='open_profile',
        )
    shape = evaluator._sketch_to_face(sk, plane_obj, node)
    if shape is None or shape.IsNull() or _count_faces(shape) < 1:
        raise FeatureBuildError(
            f"'{node.name}': planar_surface produced no faces.",
            reason='empty_shell',
        )
    n_faces = _count_faces(shape)
    if n_faces != 1:
        raise FeatureBuildError(
            PLANAR_SURFACE_MANY_FACES.format(name=node.name, n=n_faces),
            reason='many_faces',
        )
    if _shape_has_solid(shape):
        raise FeatureBuildError(
            f"'{node.name}': planar_surface produced a solid; "
            f"a surface body must stay open."
        )
    _require_valid(shape, node)
    _store_surface(evaluator, node.name, shape, node)
    evaluator._cache_seed_shape(
        node.name, shape, additive=False, node=node)
    return current_solid


def build_surface_trim(evaluator, node, params, current_solid):
    """Split a surface body with a planar tool; keep the picked piece.

    The solid is untouched. The target is dropped; the tool stays.
    """
    surf_name = params.get('surface')
    tool_name = params.get('trim_tool')
    keep_si = params.get('keep_si')
    if not surf_name:
        raise FeatureBuildError(
            TRIM_NO_SURFACE.format(
                name=node.name,
                surface=_name_echo(surf_name) if isinstance(surf_name, str)
                else surf_name)
        )
    if not tool_name:
        raise FeatureBuildError(
            TRIM_NO_TOOL.format(
                name=node.name,
                tool=_name_echo(tool_name) if isinstance(tool_name, str)
                else tool_name)
        )
    surf = _lookup_surface(evaluator, node, surf_name)
    tool = _lookup_surface(evaluator, node, tool_name, as_tool=True)
    kept = _trim_or_refuse(
        surf, tool, keep_si, node.name, surf_name, tool_name)
    recorded = params.get('n_faces')
    if recorded is not None and int(recorded) != len(kept):
        raise FeatureBuildError(
            TRIM_STALE.format(
                name=node.name, got=len(kept), want=int(recorded))
        )
    if recorded is None:
        raise FeatureBuildError(
            TRIM_STALE.format(
                name=node.name, got=len(kept), want='none')
        )
    shape = kept[0] if len(kept) == 1 else _compound_solids(kept)
    _require_valid(shape, node)
    _drop_surface(
        evaluator, surf_name, _feature_for_host(evaluator, surf_name))
    _store_surface(evaluator, node.name, shape, node)
    evaluator._cache_seed_shape(
        node.name, shape, additive=False, node=node)
    return current_solid


def preflight_surface_trim(part, surf_name, tool_name, keep_si, preview):
    """Call-time OCC trim check. ``None`` when OCC is missing.

    Returns the kept face count. Does not register a feature.
    """
    ctx = _preflight_evaluator(part)
    if ctx is None:
        return None
    ev, _solid = ctx
    node = type('N', (), {
        'name': preview, 'kind': 'surface_trim', 'params': {},
    })()
    surf = _lookup_surface(ev, node, surf_name)
    tool = _lookup_surface(ev, node, tool_name, as_tool=True)
    kept = _trim_or_refuse(
        surf, tool, keep_si, preview, surf_name, tool_name)
    return len(kept)


def _trim_or_refuse(surf, tool, keep_si, name, surf_name, tool_name):
    """Kept faces of ``surf`` on the side holding ``keep_si``, or raise."""
    if _tool_has_nonplanar_face(tool):
        raise FeatureBuildError(
            TRIM_NONPLANAR_TOOL.format(name=name, tool=_name_echo(tool_name))
        )
    planes = _unique_tool_planes(tool)
    if len(planes) != 1:
        raise FeatureBuildError(
            TRIM_UNDECIDED.format(
                name=name, surf=_name_echo(surf_name), tool=_name_echo(tool_name))
        )
    if _any_in_tool_plane(surf, planes):
        raise FeatureBuildError(
            TRIM_UNDECIDED.format(
                name=name, surf=_name_echo(surf_name), tool=_name_echo(tool_name))
        )
    if not _shapes_intersect(surf, tool):
        raise FeatureBuildError(
            TRIM_NO_INTERSECT.format(
                name=name, surf=_name_echo(surf_name), tool=_name_echo(tool_name))
        )
    split = _split_shape(surf, tool)
    if split is None or getattr(split, 'IsNull', lambda: True)():
        raise FeatureBuildError(
            TRIM_NO_INTERSECT.format(
                name=name, surf=_name_echo(surf_name), tool=_name_echo(tool_name))
        )
    sides, reason = _split_sides(split, tool, before=_count_faces(surf))
    if reason == 'undecided':
        raise FeatureBuildError(
            TRIM_UNDECIDED.format(
                name=name, surf=_name_echo(surf_name), tool=_name_echo(tool_name))
        )
    if reason == 'no_intersect' or sides is None:
        raise FeatureBuildError(
            TRIM_NO_INTERSECT.format(
                name=name, surf=_name_echo(surf_name), tool=_name_echo(tool_name))
        )
    plus, minus = sides
    kept = _side_holding_point(
        plus, minus, tool, keep_si, name, surf_name, tool_name)
    return sorted(kept, key=_face_order_key)


def _split_shape(shape, tool):
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Splitter
    from OCC.Core.TopTools import TopTools_ListOfShape

    args = TopTools_ListOfShape()
    args.Append(shape)
    tools = TopTools_ListOfShape()
    tools.Append(tool)
    splitter = BRepAlgoAPI_Splitter()
    splitter.SetArguments(args)
    splitter.SetTools(tools)
    splitter.Build()
    if not splitter.IsDone():
        return None
    return splitter.Shape()


def _split_sides(split, tool, *, before):
    """Partition leftover faces of ``split`` into + / − of the tool.

    ``(None, 'no_intersect')`` when the tool did not cut (a miss or
    a touch that makes no new face: ``len(faces) <= before``).
    ``(None, 'undecided')`` when a leftover straddles a tool plane,
    lies in it, or cannot be classified. A split face that lies on
    the tool is undecided and is not dropped from leftover.
    Untouched faces go with their side by plane sign or by
    connectivity to a cut piece. There is no largest-piece fallback.
    """
    from OCC.Core.TopAbs import TopAbs_FACE

    faces = list(_iter_sub(split, TopAbs_FACE))
    if len(faces) <= int(before):
        return None, 'no_intersect'
    leftover = list(faces)
    if any(_face_lies_on_surface(face, tool) for face in leftover):
        return None, 'undecided'
    if not leftover:
        return None, 'no_intersect'
    planes = _unique_tool_planes(tool)
    cut_plus, cut_minus, untouched = [], [], []
    for face in leftover:
        cutters = _cutting_tool_faces(face, tool)
        if not cutters:
            untouched.append(face)
            continue
        sign = _kept_by_cutters(face, cutters)
        if sign is None:
            return None, 'undecided'
        (cut_plus if sign > 0 else cut_minus).append(face)
    if not cut_plus and not cut_minus:
        return None, 'no_intersect'
    plus, minus = list(cut_plus), list(cut_minus)
    for face in untouched:
        decided = _classify_untouched(face, planes, cut_plus, cut_minus)
        if decided is None:
            return None, 'undecided'
        (plus if decided else minus).append(face)
    if not plus or not minus:
        return None, 'no_intersect'
    return (plus, minus), None


def _side_holding_point(plus, minus, tool, keep_si, name, surf_name, tool_name):
    """The leftover side whose face holds ``keep_si`` (metres)."""
    keep_mm = tuple(float(c) * 1000.0 for c in keep_si)
    point = format_trim_point(keep_si)
    if _dist_to_shape_mm(tool, keep_mm) <= TRIM_PICK_TOL_MM:
        raise FeatureBuildError(
            TRIM_KEEP_ON_CUT.format(
                name=name, point=point, surf=_name_echo(surf_name), tool=_name_echo(tool_name))
        )
    d_plus = _min_dist_to_faces_mm(plus, keep_mm)
    d_minus = _min_dist_to_faces_mm(minus, keep_mm)
    close_plus = d_plus <= TRIM_PICK_TOL_MM
    close_minus = d_minus <= TRIM_PICK_TOL_MM
    if close_plus and close_minus:
        raise FeatureBuildError(
            TRIM_KEEP_ON_CUT.format(
                name=name, point=point, surf=_name_echo(surf_name), tool=_name_echo(tool_name))
        )
    if not close_plus and not close_minus:
        raise FeatureBuildError(
            TRIM_KEEP_OFF.format(
                name=name, point=point, surf=_name_echo(surf_name), tool=_name_echo(tool_name))
        )
    return plus if close_plus else minus


def _face_order_key(face):
    """Sort key: centre x, then y, then z, rounded to 1e-6 mm."""
    x, y, z = _face_centre_mm(face)
    return (round(x, 6), round(y, 6), round(z, 6))


def _dist_to_shape_mm(shape, point_mm) -> float:
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape
    from OCC.Core.gp import gp_Pnt

    vertex = BRepBuilderAPI_MakeVertex(
        gp_Pnt(float(point_mm[0]), float(point_mm[1]), float(point_mm[2]))
    ).Vertex()
    extrema = BRepExtrema_DistShapeShape(vertex, shape)
    extrema.Perform()
    if not extrema.IsDone() or extrema.NbSolution() < 1:
        return float('inf')
    return float(extrema.Value())


def _min_dist_to_faces_mm(faces, point_mm) -> float:
    if not faces:
        return float('inf')
    return min(_dist_to_shape_mm(face, point_mm) for face in faces)


def _any_in_tool_plane(shape, planes) -> bool:
    """True when any face of ``shape`` lies in a tool plane."""
    from OCC.Core.TopAbs import TopAbs_FACE

    for face in _iter_sub(shape, TopAbs_FACE):
        for origin, normal in planes:
            if _face_in_plane(face, origin, normal):
                return True
    return False


def _face_in_plane(face, origin, normal) -> bool:
    plane = _infinite_plane_face(origin, normal)
    if plane is None:
        return False
    signs = _signed_set_against_plane(face, origin, normal, plane)
    return signs is not None and signs <= {0} and 0 in signs


def _kept_by_cutters(face, cutters):
    """``1`` if + of every cutter, ``-1`` if − of every, else ``None``.

    Side is the sign of the leftover's face centre against each
    cutter plane. Zero (on the plane) is undecided. BRepExtrema is
    not used: on pythonocc-core 8.0.1.2 it can return a (0, 0, 0)
    solution that is not on the face.
    """
    centre = _face_centre_mm(face)
    votes = []
    for cutter in cutters:
        try:
            origin = _face_centre_mm(cutter)
            normal = _face_normal(cutter)
        except (TypeError, RuntimeError, ValueError):
            return None
        sign = _sign_of_point(centre, origin, normal)
        if sign == 0:
            return None
        votes.append(sign)
    if not votes:
        return None
    if all(v > 0 for v in votes):
        return 1
    if all(v < 0 for v in votes):
        return -1
    return None


def _classify_untouched(face, planes, cut_kept, cut_dropped):
    """Keep / drop an uncut leftover, or None when that is undecidable.

    Side is the face-to-plane signed distance (BRepExtrema) and a
    section against the infinite plane. A leftover that straddles a
    plane or lies in it is None. Connectivity to a cut piece is the
    fallback when more than one plane is in play. There is no
    centre-of-mass fallback.
    """
    if len(planes) == 1:
        return _side_of_planes(face, planes)
    near_kept = any(_faces_share_edge(face, other) for other in cut_kept)
    near_drop = any(_faces_share_edge(face, other) for other in cut_dropped)
    if near_kept and not near_drop:
        return True
    if near_drop and not near_kept:
        return False
    if planes:
        votes = [_side_of_planes(face, [plane]) for plane in planes]
        if any(vote is None for vote in votes):
            return None
        if all(votes):
            return True
        if not any(votes):
            return False
    return None


def _side_of_planes(face, planes):
    """True = all +; False = all −; None = straddle, in-plane, or unknown."""
    for origin, normal in planes:
        decided = _side_of_plane(face, origin, normal)
        if decided is None:
            return None
        if not decided:
            return False
    return True


def _side_of_plane(face, origin, normal):
    """True = +; False = −; None = straddle, in-plane, or undecidable."""
    plane = _infinite_plane_face(origin, normal)
    if plane is None:
        return None
    pieces = _split_off_plane(face, plane)
    if pieces is None:
        return None
    if len(pieces) > 1:
        return None
    signs = _signed_set_against_plane(face, origin, normal, plane)
    if signs is None:
        return None
    if 1 in signs and -1 in signs:
        return None
    if signs <= {0}:
        return None
    if -1 in signs:
        return False
    return True


def _infinite_plane_face(origin, normal):
    """A large planar face on the infinite plane through ``origin``."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    nx, ny, nz = (float(normal[0]), float(normal[1]), float(normal[2]))
    mag = (nx * nx + ny * ny + nz * nz) ** 0.5
    if mag <= 1e-12:
        return None
    pln = gp_Pln(
        gp_Pnt(float(origin[0]), float(origin[1]), float(origin[2])),
        gp_Dir(nx / mag, ny / mag, nz / mag),
    )
    maker = BRepBuilderAPI_MakeFace(pln, -1.0e5, 1.0e5, -1.0e5, 1.0e5)
    if not maker.IsDone():
        return None
    face = maker.Face()
    if face is None or getattr(face, 'IsNull', lambda: True)():
        return None
    return face


def _split_off_plane(face, plane):
    """Leftover faces of ``face`` after a split by ``plane``, or None."""
    from OCC.Core.TopAbs import TopAbs_FACE

    split = _split_shape(face, plane)
    if split is None or getattr(split, 'IsNull', lambda: True)():
        return None
    return [
        item for item in _iter_sub(split, TopAbs_FACE)
        if not _face_lies_on_surface(item, plane)
    ]


def _signed_set_against_plane(face, origin, normal, plane):
    """``{−1, 0, +1}`` from BRepExtrema and interior surface points."""
    from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape

    extrema = BRepExtrema_DistShapeShape(face, plane)
    extrema.Perform()
    if not extrema.IsDone() or extrema.NbSolution() < 1:
        return None
    signs = set()
    for index in range(1, extrema.NbSolution() + 1):
        point = extrema.PointOnShape1(index)
        signs.add(_sign_of_point(
            (float(point.X()), float(point.Y()), float(point.Z())),
            origin, normal,
        ))
    for sample, _n in _face_samples_with_normals(face, n=5):
        signs.add(_sign_of_point(sample, origin, normal))
    return signs


def _sign_of_point(point, origin, normal) -> int:
    signed = (
        (point[0] - origin[0]) * normal[0]
        + (point[1] - origin[1]) * normal[1]
        + (point[2] - origin[2]) * normal[2]
    )
    if signed > _INTERSECT_MM:
        return 1
    if signed < -_INTERSECT_MM:
        return -1
    return 0


def _unique_tool_planes(tool):
    """Distinct oriented planes of ``tool`` (origin, normal)."""
    from OCC.Core.TopAbs import TopAbs_FACE

    unique = []
    for face in _iter_sub(tool, TopAbs_FACE):
        try:
            origin = _face_centre_mm(face)
            normal = _face_normal(face)
        except (TypeError, RuntimeError, ValueError):
            continue
        if not any(_same_plane(origin, normal, other[0], other[1])
                   for other in unique):
            unique.append((origin, normal))
    return unique


def _same_plane(o1, n1, o2, n2) -> bool:
    align = abs(abs(
        n1[0] * n2[0] + n1[1] * n2[1] + n1[2] * n2[2]
    ) - 1.0)
    if align > 1e-6:
        return False
    offset = abs(
        (o2[0] - o1[0]) * n1[0]
        + (o2[1] - o1[1]) * n1[1]
        + (o2[2] - o1[2]) * n1[2]
    )
    return offset <= _INTERSECT_MM


def _faces_share_edge(left, right) -> bool:
    from OCC.Core.TopAbs import TopAbs_EDGE

    rights = list(_iter_sub(right, TopAbs_EDGE))
    for edge in _iter_sub(left, TopAbs_EDGE):
        if any(edge.IsSame(other) for other in rights):
            return True
    return False


def _cutting_tool_faces(leftover, tool):
    """Tool faces that actually cut ``leftover`` (shared section edge)."""
    from OCC.Core.TopAbs import TopAbs_FACE

    tool_faces = list(_iter_sub(tool, TopAbs_FACE))
    if not tool_faces:
        return []
    found = []
    for edge in _iter_sub(leftover, _topabs_edge()):
        sample = _edge_sample_point(edge)
        if sample is None:
            continue
        for tface in tool_faces:
            if not _point_on_face(sample, tface):
                continue
            if any(tface.IsSame(seen) for seen in found):
                continue
            found.append(tface)
    return found


def _topabs_edge():
    from OCC.Core.TopAbs import TopAbs_EDGE
    return TopAbs_EDGE


def _edge_sample_point(edge):
    """Point at the curve-parameter midpoint of ``edge``."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve

    try:
        curve = BRepAdaptor_Curve(edge)
        mid = 0.5 * (curve.FirstParameter() + curve.LastParameter())
        point = curve.Value(mid)
        return (float(point.X()), float(point.Y()), float(point.Z()))
    except (RuntimeError, ValueError, TypeError):
        return _edge_midpoint(edge)


def _edge_midpoint(edge):
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopExp import topexp

    first = topexp.FirstVertex(edge)
    last = topexp.LastVertex(edge)
    a = BRep_Tool.Pnt(first)
    b = BRep_Tool.Pnt(last)
    return (
        0.5 * (float(a.X()) + float(b.X())),
        0.5 * (float(a.Y()) + float(b.Y())),
        0.5 * (float(a.Z()) + float(b.Z())),
    )


def _tool_has_nonplanar_face(tool) -> bool:
    """True when any face of ``tool`` is not a plane.

    An empty tool is treated as non-planar.
    """
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from OCC.Core.TopAbs import TopAbs_FACE

    faces = list(_iter_sub(tool, TopAbs_FACE))
    if not faces:
        return True
    for face in faces:
        if BRepAdaptor_Surface(face, True).GetType() != GeomAbs_Plane:
            return True
    return False


def build_surface_extend(evaluator, node, params, current_solid):
    """Grow chosen free straight edges of a planar surface body.

    The solid is untouched. The target is dropped.
    """
    surf_name = params.get('surface')
    edge_ids = list(params.get('edges') or [])
    if not surf_name:
        raise FeatureBuildError(
            EXTEND_NO_SURFACE.format(
                name=node.name,
                surface=_name_echo(surf_name) if isinstance(surf_name, str)
                else surf_name)
        )
    try:
        distance_mm = float(params.get('distance_si')) * 1000.0
    except (TypeError, ValueError):
        raise FeatureBuildError(
            f"'{node.name}': surface_extend distance is missing."
        ) from None
    if distance_mm <= 0.0:
        raise FeatureBuildError(
            f"'{node.name}': surface_extend distance is not positive."
        )
    shape = _extend_or_refuse(
        evaluator, node, surf_name, edge_ids, distance_mm)
    recorded = params.get('n_faces')
    got = _count_faces(shape)
    if recorded is not None and int(recorded) != got:
        raise FeatureBuildError(
            EXTEND_STALE.format(
                name=node.name, got=got, surface=_name_echo(surf_name),
                want=int(recorded))
        )
    _require_valid(shape, node)
    _drop_surface(
        evaluator, surf_name, _feature_for_host(evaluator, surf_name))
    _store_surface(evaluator, node.name, shape, node)
    evaluator._cache_seed_shape(
        node.name, shape, additive=False, node=node)
    return current_solid


def preflight_surface_extend(part, surf_name, edge_ids, distance_si, preview):
    """Call-time OCC extend check. ``None`` when OCC is missing.

    Returns the grown face count. Does not register a feature.
    """
    ctx = _preflight_evaluator(part)
    if ctx is None:
        return None
    ev, _solid = ctx
    node = type('N', (), {
        'name': preview, 'kind': 'surface_extend', 'params': {},
    })()
    shape = _extend_or_refuse(
        ev, node, surf_name, list(edge_ids),
        float(distance_si) * 1000.0)
    return _count_faces(shape)


def _extend_or_refuse(evaluator, node, surf_name, edge_ids, distance_mm):
    """Grown faces of ``surf_name``, sewn in host order, or raise."""
    from kenforma.export._step.face_ops import _face_for_op
    from kenforma.geometry.face import edge_sort_key
    from kenforma.geometry.rounding_select import parse_edge_identifier
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepTools import breptools
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE

    host = _lookup_surface(evaluator, node, surf_name)
    host_faces = _list_sub(host, TopAbs_FACE)
    picked = []
    seen_faces = []
    for ident in edge_ids:
        parsed = parse_edge_identifier(ident)
        if parsed is None:
            raise FeatureBuildError(
                f"'{node.name}': {ident!r} is not a named edge."
            )
        face_id, index = parsed
        named = _face_for_op(
            evaluator, node, face_id, op=node.kind)
        occ_faces = _faces_on(evaluator, node, named, host)
        if not named_face_on_surface(named, surf_name):
            raise FeatureBuildError(
                EXTEND_NOT_ON_SURFACE.format(
                    name=node.name, edge=ident, surface=_name_echo(surf_name))
            )
        if len(occ_faces) != 1:
            raise FeatureBuildError(
                EXTEND_NOT_BOUND.format(
                    name=node.name, face=face_id, surface=_name_echo(surf_name),
                    count=len(occ_faces))
            )
        face = occ_faces[0]
        if any(face.IsSame(seen) for seen in seen_faces):
            count = sum(
                1 for other in edge_ids
                if _same_bound_face(evaluator, node, other, host, face))
            raise FeatureBuildError(
                EXTEND_ONE_PER_FACE.format(
                    name=node.name, face=face_id, count=count)
            )
        try:
            if BRepAdaptor_Surface(face, True).GetType() != GeomAbs_Plane:
                raise FeatureBuildError(
                    EXTEND_CURVED_FACE.format(name=node.name, face=face_id)
                )
        except FeatureBuildError:
            raise
        except (TypeError, RuntimeError, ValueError) as exc:
            raise FeatureBuildError(
                EXTEND_CURVED_FACE.format(name=node.name, face=face_id)
            ) from exc
        ordered = _unique_edges([face])
        ordered.sort(key=edge_sort_key)
        if index < 0 or index >= len(ordered):
            raise FeatureBuildError(
                f"'{node.name}': {ident!r} is past the {len(ordered)} "
                f"edge(s) of {face_id!r}."
            )
        edge = ordered[index]
        if not _edge_is_line(edge):
            raise FeatureBuildError(
                EXTEND_CURVED_EDGE.format(name=node.name, edge=ident)
            )
        owners = _faces_containing_edge(host_faces, edge)
        if len(owners) > 1:
            raise FeatureBuildError(
                EXTEND_SHARED_EDGE.format(
                    name=node.name, edge=ident, surface=_name_echo(surf_name))
            )
        outer = breptools.OuterWire(face)
        on_outer = (
            outer is not None
            and not getattr(outer, 'IsNull', lambda: True)()
            and any(item.IsSame(edge) for item in _iter_sub(outer, TopAbs_EDGE))
        )
        if not on_outer:
            raise FeatureBuildError(
                f"'{node.name}': surface_extend cannot extend a hole "
                f"edge {ident!r}."
            )
        seen_faces.append(face)
        picked.append((face, edge, ident))
    grown = []
    for host_face in host_faces:
        match = next(
            (item for item in picked if host_face.IsSame(item[0])),
            None,
        )
        if match is None:
            grown.append(host_face)
            continue
        _face, edge, ident = match
        grown.append(_extend_planar_face(
            host_face, edge, distance_mm, node, ident))
    if not grown:
        raise FeatureBuildError(
            f"'{node.name}': surface_extend produced no shape."
        )
    shape = _sew_in_order(grown, node)
    _require_valid(shape, node)
    return shape


def _face_of_edge_id(edge_id):
    """``'<face>'`` of ``'<face>.edge_<N>'`` (OCC LOW-B: name the face)."""
    face_id, sep, rest = str(edge_id).rpartition('.edge_')
    return face_id if sep and rest.isdecimal() else edge_id


def _same_bound_face(evaluator, node, ident, host, face):
    """True when edge id ``ident`` binds to ``face`` of ``host``."""
    from kenforma.export._step.face_ops import _face_for_op
    from kenforma.geometry.rounding_select import parse_edge_identifier

    parsed = parse_edge_identifier(ident)
    if parsed is None:
        return False
    try:
        named = _face_for_op(evaluator, node, parsed[0], op=node.kind)
        bound = _faces_on(evaluator, node, named, host)
    except FeatureBuildError:
        return False
    return len(bound) == 1 and bound[0].IsSame(face)


def _extend_planar_face(face, edge, distance_mm, node, edge_id):
    """Translate ``edge`` outward; keep the real outer wire and holes."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.BRepTools import breptools
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_WIRE
    from OCC.Core.TopoDS import topods

    outward = _outward_in_plane(face, edge)
    if outward is None:
        if not _edge_is_line(edge):
            raise FeatureBuildError(
                EXTEND_CURVED_EDGE.format(name=node.name, edge=edge_id)
            )
        raise FeatureBuildError(
            EXTEND_CURVED_FACE.format(
                name=node.name, face=_face_of_edge_id(edge_id))
        )
    outer = breptools.OuterWire(face)
    if outer is None or getattr(outer, 'IsNull', lambda: True)():
        raise FeatureBuildError(
            f"'{node.name}': surface_extend could not read the face wire."
        )
    holes = [
        wire for wire in _iter_sub(face, TopAbs_WIRE)
        if not wire.IsSame(outer)
    ]
    if not any(item.IsSame(edge) for item in _iter_sub(outer, TopAbs_EDGE)):
        raise FeatureBuildError(
            f"'{node.name}': surface_extend cannot extend a hole "
            f"edge {edge_id!r}."
        )
    new_outer = _extend_wire(
        outer, edge, outward, distance_mm, node, edge_id)
    adaptor = BRepAdaptor_Surface(face, True)
    if adaptor.GetType() != GeomAbs_Plane:
        raise FeatureBuildError(
            EXTEND_CURVED_FACE.format(
                name=node.name, face=_face_of_edge_id(edge_id))
        )
    plane = adaptor.Plane()
    maker = BRepBuilderAPI_MakeFace(plane, topods.Wire(new_outer))
    for hole in holes:
        maker.Add(topods.Wire(hole))
    if not maker.IsDone():
        raise FeatureBuildError(
            f"'{node.name}': surface_extend could not build the new face."
        )
    result = maker.Face()
    if result is None or result.IsNull():
        raise FeatureBuildError(
            f"'{node.name}': surface_extend produced no face."
        )
    return _match_orientation(result, face)


def _extend_wire(wire, edge, outward, distance_mm, node, edge_id):
    """Translate ``edge``; rebuild adjacent lines; refuse adjacent curves."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeWire
    from OCC.Core.BRepTools import BRepTools_WireExplorer
    from OCC.Core.TopoDS import topods

    ox, oy, oz = outward
    d = float(distance_mm)
    delta = (ox * d, oy * d, oz * d)
    selected = _vertices_of(edge)
    maker = BRepBuilderAPI_MakeWire()
    walk = BRepTools_WireExplorer(topods.Wire(wire))
    found = False
    while walk.More():
        current = walk.Current()
        if current.IsSame(edge):
            found = True
            maker.Add(_translate_edge(current, delta))
            walk.Next()
            continue
        shared = None
        for vertex in _vertices_of(current):
            if any(vertex.IsSame(item) for item in selected):
                shared = vertex
                break
        if shared is None:
            maker.Add(current)
            walk.Next()
            continue
        if not _edge_is_line(current):
            raise FeatureBuildError(
                EXTEND_CURVED_NEIGHBOR.format(name=node.name, edge=edge_id)
            )
        point = _vertex_point(shared)
        moved = (point[0] + delta[0], point[1] + delta[1], point[2] + delta[2])
        maker.Add(_rebuild_line_edge(current, shared, moved, node))
        walk.Next()
    if not found or not maker.IsDone():
        raise FeatureBuildError(
            f"'{node.name}': surface_extend could not close the new wire."
        )
    return maker.Wire()


def _sew_in_order(faces, node):
    """Sew ``faces`` at the knit tolerance; rebuild the shell in input order."""
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Sewing
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopoDS import TopoDS_Shell, topods

    if not faces:
        raise FeatureBuildError(
            f"'{node.name}': surface_extend produced no shape."
        )
    if len(faces) == 1:
        return faces[0]
    tol_mm = float(DEFAULT_KNIT_TOLERANCE_MM)
    sew = BRepBuilderAPI_Sewing(tol_mm)
    for face in faces:
        sew.Add(face)
    sew.Perform()
    builder = BRep_Builder()
    shell = TopoDS_Shell()
    builder.MakeShell(shell)
    for face in faces:
        mapped = _sewn_face(sew, face)
        builder.Add(shell, topods.Face(mapped))
    got = _count_faces(shell)
    if got < len(faces):
        raise FeatureBuildError(
            f"'{node.name}': surface_extend sewed {got} face(s); "
            f"{len(faces)} were passed in."
        )
    if got < 1:
        sewn = sew.SewedShape()
        if sewn is None or getattr(sewn, 'IsNull', lambda: True)():
            raise FeatureBuildError(
                f"'{node.name}': surface_extend produced no shape."
            )
        return sewn
    return shell


def _sewn_face(sew, face):
    """The sewn copy of ``face``, or ``face`` when Sewing left it alone."""
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopoDS import topods

    mapped = None
    try:
        if sew.IsModified(face):
            mapped = sew.Modified(face)
    except Exception:
        mapped = None
    if mapped is None or getattr(mapped, 'IsNull', lambda: True)():
        mapped = face
    if mapped.ShapeType() == TopAbs_FACE:
        return topods.Face(mapped)
    faces = _list_sub(mapped, TopAbs_FACE)
    if faces:
        return topods.Face(faces[0])
    return topods.Face(face)


def _faces_containing_edge(faces, edge):
    from OCC.Core.TopAbs import TopAbs_EDGE

    found = []
    for face in faces:
        if any(item.IsSame(edge) for item in _iter_sub(face, TopAbs_EDGE)):
            found.append(face)
    return found


def _unique_edges(faces):
    from OCC.Core.TopAbs import TopAbs_EDGE

    found = []
    for face in faces:
        for edge in _iter_sub(face, TopAbs_EDGE):
            if any(edge.IsSame(seen) for seen in found):
                continue
            found.append(edge)
    return found


def _translate_edge(edge, delta):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Trsf, gp_Vec

    trsf = gp_Trsf()
    trsf.SetTranslation(gp_Vec(*delta))
    moved = BRepBuilderAPI_Transform(edge, trsf, True).Shape()
    return topods.Edge(moved)


def _rebuild_line_edge(edge, old_vertex, new_point, node):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCC.Core.gp import gp_Pnt

    first, last = _vertices_of(edge)
    start = new_point if first.IsSame(old_vertex) else _vertex_point(first)
    end = new_point if last.IsSame(old_vertex) else _vertex_point(last)
    maker = BRepBuilderAPI_MakeEdge(gp_Pnt(*start), gp_Pnt(*end))
    if not maker.IsDone():
        raise FeatureBuildError(
            f"'{node.name}': surface_extend could not rebuild an adjacent "
            f"line."
        )
    return maker.Edge()


def _edge_is_line(edge) -> bool:
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.GeomAbs import GeomAbs_Line

    try:
        return BRepAdaptor_Curve(edge).GetType() == GeomAbs_Line
    except Exception:
        return False


def _vertices_of(edge):
    from OCC.Core.TopExp import topexp

    return topexp.FirstVertex(edge), topexp.LastVertex(edge)


def _vertex_point(vertex):
    from OCC.Core.BRep import BRep_Tool

    point = BRep_Tool.Pnt(vertex)
    return (float(point.X()), float(point.Y()), float(point.Z()))


#: Probe length (mm) for the outward-side classifier. Far enough to
#: leave the edge, close enough to stay on a narrow face.
_EXTEND_OUTWARD_PROBE_MM = 1e-3


def _outward_in_plane(face, edge):
    """Unit in-plane direction that leaves the face at the edge midpoint.

    ``n × t`` is the candidate. ``BRepClass_FaceClassifier`` at
    mid + eps·o decides the sign: IN means o points into the face,
    so flip. The face centroid is not used as the primary test — on
    a re-entrant edge it can lie on the outward side and would
    shrink the face.
    """
    try:
        nx, ny, nz = _face_normal(face)
    except Exception:
        return None
    direction = _edge_direction(edge)
    if direction is None:
        return None
    dx, dy, dz = direction
    ox = ny * dz - nz * dy
    oy = nz * dx - nx * dz
    oz = nx * dy - ny * dx
    mag = (ox * ox + oy * oy + oz * oz) ** 0.5
    if mag <= 1e-12:
        return None
    ox, oy, oz = ox / mag, oy / mag, oz / mag
    mid = _edge_sample_point(edge)
    if mid is None:
        mid = _edge_midpoint(edge)
    if mid is None:
        return (ox, oy, oz)
    inside = _probe_is_in_face(
        face, mid, (ox, oy, oz), _EXTEND_OUTWARD_PROBE_MM)
    if inside is True:
        return (-ox, -oy, -oz)
    if inside is False:
        return (ox, oy, oz)
    centre = _face_centre_mm(face)
    inward = (centre[0] - mid[0], centre[1] - mid[1], centre[2] - mid[2])
    if ox * inward[0] + oy * inward[1] + oz * inward[2] > 0.0:
        return (-ox, -oy, -oz)
    return (ox, oy, oz)


def _probe_is_in_face(face, origin, direction, eps_mm):
    """True when ``origin + eps·direction`` classifies as IN.

    ``None`` when the classifier cannot run.
    """
    from OCC.Core.BRepClass import BRepClass_FaceClassifier
    from OCC.Core.TopAbs import TopAbs_IN
    from OCC.Core.gp import gp_Pnt

    point = gp_Pnt(
        origin[0] + direction[0] * float(eps_mm),
        origin[1] + direction[1] * float(eps_mm),
        origin[2] + direction[2] * float(eps_mm),
    )
    classifier = BRepClass_FaceClassifier()
    try:
        classifier.Perform(face, point, 1e-6)
        return classifier.State() == TopAbs_IN
    except Exception:
        return None


def _edge_direction(edge):
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopExp import topexp

    first = topexp.FirstVertex(edge)
    last = topexp.LastVertex(edge)
    a = BRep_Tool.Pnt(first)
    b = BRep_Tool.Pnt(last)
    dx = float(b.X()) - float(a.X())
    dy = float(b.Y()) - float(a.Y())
    dz = float(b.Z()) - float(a.Z())
    mag = (dx * dx + dy * dy + dz * dz) ** 0.5
    if mag <= 1e-12:
        return None
    return (dx / mag, dy / mag, dz / mag)


def _match_orientation(result, original):
    """Reverse ``result`` when its oriented normal opposes ``original``."""
    try:
        n0 = _face_normal(original)
        n1 = _face_normal(result)
    except Exception:
        return result
    if n0[0] * n1[0] + n0[1] * n1[1] + n0[2] * n1[2] < 0.0:
        return result.Reversed()
    return result
