"""OCC builders for B15 body ops.

The evaluator dispatches here. Authoring lives in
``kenforma.part.multibody`` and does not import OCC.
"""

from __future__ import annotations

import math

from kenforma.export.step import FeatureBuildError
from kenforma.part.multibody import (
    BODY_OP_KINDS,
    NO_BODY,
    OCC_REQUIRED,
    ONLY_BODY,
    PLANE_MISSES,
    empty_intersect,
    unknown_body,
)


# SI floor (m³). OCC ``_solid_volume`` is mm³; convert at the boundary.
# Relative floor catches a sliver half of a large solid.
_VOLUME_EPS_M3 = 1e-18
_VOLUME_REL = 1e-9


def _import_occ():
    import OCC.Core.TopoDS  # noqa: F401


def require_occ(op: str) -> None:
    """Refuse when pythonocc-core is not installed."""
    try:
        _import_occ()
    except ImportError as exc:
        raise FeatureBuildError(OCC_REQUIRED.format(op=op)) from exc


def iter_solids(shape):
    """Unique ``TopAbs_SOLID`` children of ``shape``."""
    if shape is None:
        return []
    try:
        if shape.IsNull():
            return []
    except Exception:
        return []
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    seen = TopTools_IndexedMapOfShape()
    walk = TopExp_Explorer(shape, TopAbs_SOLID)
    out = []
    while walk.More():
        solid = walk.Current()
        if seen.Add(solid):
            out.append(solid)
        walk.Next()
    return out


def solid_count(shape) -> int:
    return len(iter_solids(shape))


def _replace_body(shapes, old, additions):
    """Replace ``old`` with ``additions`` without scrambling map order."""
    items = list(shapes.items())
    shapes.clear()
    placed = False
    for key, val in items:
        if key == old:
            for name, piece in additions:
                shapes[name] = piece
            placed = True
        else:
            shapes[key] = val
    if not placed:
        for name, piece in additions:
            shapes[name] = piece


def compound_or_single(shapes):
    """One solid, a compound of two or more, or ``None``."""
    solids = []
    for shape in shapes:
        solids.extend(iter_solids(shape) or (
            [shape] if shape is not None else []))
    if not solids:
        return None
    if len(solids) == 1:
        return solids[0]
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.TopoDS import TopoDS_Compound

    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)
    for solid in solids:
        builder.Add(compound, solid)
    return compound


def _require_valid_solid(node, shape, *, op: str) -> None:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    if shape is None:
        raise FeatureBuildError(
            f"'{node.name}': {op} produced no solid."
        )
    try:
        if shape.IsNull():
            raise FeatureBuildError(
                f"'{node.name}': {op} produced no solid."
            )
    except FeatureBuildError:
        raise
    except Exception as exc:
        raise FeatureBuildError(
            f"'{node.name}': {op} produced no solid."
        ) from exc
    if solid_count(shape) < 1:
        raise FeatureBuildError(
            f"'{node.name}': {op} produced no solid."
        )
    if not bool(BRepCheck_Analyzer(shape).IsValid()):
        raise FeatureBuildError(
            f"'{node.name}': {op} produced an invalid solid."
        )


def _volume(evaluator, shape) -> float:
    if shape is None:
        return 0.0
    try:
        return float(evaluator._solid_volume(shape))
    except Exception:
        return 0.0


def _is_empty_volume(vol_mm3, source_mm3=0.0) -> bool:
    """True when ``vol_mm3`` is dust relative to ``source_mm3``.

    ``_solid_volume`` is mm³. The floor is SI (m³) and a fraction of
    the source so a sliver of a large body is empty too.
    """
    vol_m3 = float(vol_mm3) * 1e-9
    src_m3 = abs(float(source_mm3)) * 1e-9
    return vol_m3 <= max(_VOLUME_EPS_M3, _VOLUME_REL * src_m3)


def _plane_origin_normal_mm(params) -> tuple[tuple, tuple]:
    kind = str(params.get('plane_kind') or 'XY').replace('_plane', '').upper()
    try:
        offset_mm = float(params.get('plane_offset_si') or 0.0) * 1000.0
    except (TypeError, ValueError):
        offset_mm = 0.0
    if kind == 'YZ':
        return (offset_mm, 0.0, 0.0), (1.0, 0.0, 0.0)
    if kind == 'XZ':
        return (0.0, offset_mm, 0.0), (0.0, 1.0, 0.0)
    return (0.0, 0.0, offset_mm), (0.0, 0.0, 1.0)


def _rigid_trsf(translate_si, rotate_si):
    """World-origin ``gp_Trsf``: R = Rx·Ry·Rz, then translation (mm)."""
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec

    tx, ty, tz = translate_si or (0.0, 0.0, 0.0)
    rx, ry, rz = rotate_si or (0.0, 0.0, 0.0)
    trsf = gp_Trsf()
    # Multiply(T) is this ← this·T, so Rx then Ry then Rz is R = Rx·Ry·Rz.
    if rx:
        rot = gp_Trsf()
        rot.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(1, 0, 0)), float(rx))
        trsf.Multiply(rot)
    if ry:
        rot = gp_Trsf()
        rot.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 1, 0)), float(ry))
        trsf.Multiply(rot)
    if rz:
        rot = gp_Trsf()
        rot.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), float(rz))
        trsf.Multiply(rot)
    if tx or ty or tz:
        move = gp_Trsf()
        move.SetTranslation(gp_Vec(
            float(tx) * 1000.0,
            float(ty) * 1000.0,
            float(tz) * 1000.0,
        ))
        # Translation after rotation: T · R
        combined = gp_Trsf()
        combined.Multiply(move)
        combined.Multiply(trsf)
        return combined
    return trsf


def _mirror_trsf(params):
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf

    origin, normal = _plane_origin_normal_mm(params)
    trsf = gp_Trsf()
    trsf.SetMirror(gp_Ax2(gp_Pnt(*origin), gp_Dir(*normal)))
    return trsf


def _bbox_half_extent_mm(solid) -> float:
    """Half-size for a split face that covers ``solid`` with margin."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    box = Bnd_Box()
    try:
        brepbndlib.Add(solid, box)
        xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
    except Exception:
        return 1.0e5
    span = max(xmax - xmin, ymax - ymin, zmax - zmin, 1.0)
    if not math.isfinite(span):
        return 1.0e5
    return span * 2.0 + 10.0


def _split_solid(solid, origin_mm, normal):
    """Positive and negative halves of ``solid`` about a plane."""
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeHalfSpace
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    ox, oy, oz = origin_mm
    nx, ny, nz = normal
    mag = math.sqrt(nx * nx + ny * ny + nz * nz)
    if mag < 1e-15 or not math.isfinite(mag):
        raise FeatureBuildError('split plane has no finite normal.')
    nx, ny, nz = nx / mag, ny / mag, nz / mag
    pln = gp_Pln(gp_Pnt(ox, oy, oz), gp_Dir(nx, ny, nz))
    half = _bbox_half_extent_mm(solid)
    face = BRepBuilderAPI_MakeFace(pln, -half, half, -half, half).Face()
    ref = max(10.0, half * 0.05)
    ref_pos = gp_Pnt(ox + nx * ref, oy + ny * ref, oz + nz * ref)
    ref_neg = gp_Pnt(ox - nx * ref, oy - ny * ref, oz - nz * ref)
    hs_pos = BRepPrimAPI_MakeHalfSpace(face, ref_pos).Solid()
    hs_neg = BRepPrimAPI_MakeHalfSpace(face, ref_neg).Solid()
    pos = BRepAlgoAPI_Common(solid, hs_pos)
    pos.Build()
    neg = BRepAlgoAPI_Common(solid, hs_neg)
    neg.Build()
    if hasattr(pos, 'IsDone') and not pos.IsDone():
        raise FeatureBuildError('split positive half failed.')
    if hasattr(neg, 'IsDone') and not neg.IsDone():
        raise FeatureBuildError('split negative half failed.')
    return pos.Shape(), neg.Shape()


def _resolve_shape(evaluator, name, current_solid):
    """Named body shape, or the only solid."""
    shapes = getattr(evaluator, '_body_shapes', None)
    if shapes and name in shapes:
        return shapes[name]
    if shapes and len(shapes) == 1:
        return next(iter(shapes.values()))
    if current_solid is not None and solid_count(current_solid) <= 1:
        return current_solid
    return None


def _ensure_body_map(evaluator, current_solid, name: str | None = None) -> dict:
    shapes = getattr(evaluator, '_body_shapes', None)
    if shapes is None:
        evaluator._body_shapes = {}
        shapes = evaluator._body_shapes
    if shapes:
        return shapes
    if current_solid is not None:
        key = name or 'Body'
        solids = iter_solids(current_solid)
        if not solids:
            solids = [current_solid]
        if len(solids) == 1:
            shapes[key] = solids[0]
        else:
            for i, solid in enumerate(solids):
                shapes[f'{key}_{i}'] = solid
    return shapes


def build_move_body(evaluator, node, params, current_solid):
    """Translate / rotate one named body; ``copy`` keeps the original."""
    require_occ('move_body')
    name = params.get('body')
    if not name:
        raise FeatureBuildError(NO_BODY.format(name=node.name, op='move_body'))
    _ensure_body_map(evaluator, current_solid, name)
    shape = _resolve_shape(evaluator, name, current_solid)
    if shape is None:
        live = list((getattr(evaluator, '_body_shapes', None) or {}).keys())
        raise FeatureBuildError(unknown_body('move_body', name, live))

    translate = params.get('translate_si') or (0.0, 0.0, 0.0)
    rotate = params.get('rotate_si') or (0.0, 0.0, 0.0)
    trsf = _rigid_trsf(translate, rotate)
    moved = evaluator._apply_transform(shape, trsf, copy=True)
    _require_valid_solid(node, moved, op='move_body')

    shapes = evaluator._body_shapes
    if params.get('copy'):
        copy_name = params.get('copy_name') or node.name
        shapes[copy_name] = moved
        if name not in shapes:
            shapes[name] = shape
    else:
        # Keep insertion order: replace in place when possible.
        if name in shapes:
            shapes[name] = moved
        else:
            shapes.clear()
            shapes[name] = moved
    result = compound_or_single(shapes.values())
    _require_valid_solid(node, result, op='move_body')
    return result


def build_delete_body(evaluator, node, params, current_solid):
    """Remove one named body. Refuse when it is the only solid."""
    require_occ('delete_body')
    name = params.get('body')
    if not name:
        raise FeatureBuildError(NO_BODY.format(name=node.name, op='delete_body'))
    _ensure_body_map(evaluator, current_solid, name)
    shapes = evaluator._body_shapes
    if name not in shapes and len(shapes) == 1:
        name = next(iter(shapes))
    if name not in shapes:
        raise FeatureBuildError(
            unknown_body('delete_body', name, list(shapes)))
    if len(shapes) <= 1:
        raise FeatureBuildError(ONLY_BODY.format(body=name))
    del shapes[name]
    result = compound_or_single(shapes.values())
    if result is None:
        raise FeatureBuildError(ONLY_BODY.format(body=name))
    _require_valid_solid(node, result, op='delete_body')
    return result


def build_split(evaluator, node, params, current_solid):
    """Cut one body by a principal plane into two named solids."""
    require_occ('split')
    if current_solid is None:
        raise FeatureBuildError(NO_BODY.format(name=node.name, op='split'))
    src = params.get('body')
    _ensure_body_map(evaluator, current_solid, src)
    shapes = evaluator._body_shapes
    if src and src in shapes:
        target_name, target = src, shapes[src]
    elif src and len(shapes) == 1:
        target_name, target = next(iter(shapes.items()))
    elif not src and len(shapes) == 1:
        target_name, target = next(iter(shapes.items()))
    elif current_solid is not None and solid_count(current_solid) <= 1:
        target_name = src or next(iter(shapes), node.name)
        target = current_solid
    else:
        raise FeatureBuildError(
            unknown_body('split', src or '', list(shapes)))

    origin, normal = _plane_origin_normal_mm(params)
    pos, neg = _split_solid(target, origin, normal)
    v_src = _volume(evaluator, target)
    v_pos = _volume(evaluator, pos)
    v_neg = _volume(evaluator, neg)
    if _is_empty_volume(v_pos, v_src) or _is_empty_volume(v_neg, v_src):
        raise FeatureBuildError(
            PLANE_MISSES.format(name=node.name, body=target_name))

    names = list(params.get('result_names') or ())
    if len(names) != 2:
        names = [f'{node.name}.positive', f'{node.name}.negative']
    _replace_body(shapes, target_name, ((names[0], pos), (names[1], neg)))
    result = compound_or_single(shapes.values())
    _require_valid_solid(node, result, op='split')
    return result


def build_intersect(evaluator, node, params, current_solid):
    """Keep-common of two or more named bodies."""
    require_occ('intersect')
    names = [str(n) for n in (params.get('bodies') or []) if n]
    if len(names) < 2:
        raise FeatureBuildError(empty_intersect(node.name, names))
    _ensure_body_map(evaluator, current_solid, names[0])
    shapes = evaluator._body_shapes
    operands = []
    for name in names:
        piece = _resolve_shape(evaluator, name, current_solid)
        if piece is None:
            raise FeatureBuildError(
                unknown_body('intersect', name, list(shapes)))
        operands.append(piece)

    common = operands[0]
    for other in operands[1:]:
        try:
            common = evaluator._common(common, other)
        except FeatureBuildError as exc:
            raise FeatureBuildError(
                empty_intersect(node.name, names)) from exc
        if common is None or _is_empty_volume(
                _volume(evaluator, common), _volume(evaluator, operands[0])):
            raise FeatureBuildError(empty_intersect(node.name, names))
    _require_valid_solid(node, common, op='intersect')

    for name in names:
        shapes.pop(name, None)
    shapes[node.name] = common
    result = compound_or_single(shapes.values())
    _require_valid_solid(node, result, op='intersect')
    return result


def build_derived(evaluator, node, params, current_solid):
    """Mirror the live source part through a principal plane."""
    require_occ('derived')
    src = getattr(evaluator._part, '_derived_source', None)
    if src is None:
        raise FeatureBuildError(
            f"'{node.name}': derived part has no source."
        )
    from kenforma.export._step.evaluator import FeatureEvaluator

    src_eval = FeatureEvaluator(src)
    src_shape, _solids = src_eval.evaluate()
    if src_shape is None:
        raise FeatureBuildError(
            NO_BODY.format(name=node.name, op='derived'))
    trsf = _mirror_trsf(params)
    mirrored = evaluator._apply_transform(src_shape, trsf, copy=True)
    _require_valid_solid(node, mirrored, op='derived')
    evaluator._body_shapes = {node.name: mirrored}
    return mirrored


def sync_body_map(evaluator, node, solid) -> None:
    """Refresh ``_body_shapes`` after a non-body-op feature."""
    if solid is None:
        return
    kind = getattr(node, 'kind', None)
    params = getattr(node, 'params', None) or {}
    shapes = getattr(evaluator, '_body_shapes', None)
    if shapes is None:
        evaluator._body_shapes = {}
        shapes = evaluator._body_shapes

    if kind == 'union' and params.get('merge') is False:
        from kenforma.geometry._propagation import boolean_operand_names
        names = boolean_operand_names(node)
        solids = iter_solids(solid)
        shapes.clear()
        for name, piece in zip(names, solids):
            shapes[str(name)] = piece
        return
    if kind in ('difference', 'intersection') and solid is not None:
        shapes.clear()
        shapes[node.name] = solid
        return
    if kind in BODY_OP_KINDS:
        return
    n = solid_count(solid)
    if n <= 1:
        if not shapes:
            shapes[node.name] = solid
        elif len(shapes) == 1:
            key = next(iter(shapes))
            shapes[key] = solid
