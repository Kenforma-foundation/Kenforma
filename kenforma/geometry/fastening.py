"""OCC builders for snap-hook and lip/groove.

The evaluator dispatches here. Authoring lives in
``kenforma.part._fastening`` and does not import OCC.
"""

from __future__ import annotations

import math

from kenforma.export._step.errors import FeatureBuildError
from kenforma.part._fastening import (
    DEFAULT_LEAD_RAD,
    HOOK_TALLER_THAN_BODY,
    LIP_GROOVE_AMBIGUOUS,
    LIP_GROOVE_BAD_LEAD,
    LIP_GROOVE_GROOVE_OUTSIDE,
    LIP_GROOVE_LIP_EMPTY,
    LIP_GROOVE_NEEDS_BODIES,
    LIP_GROOVE_NEEDS_GAP,
    LIP_GROOVE_NEEDS_LOOP,
    LIP_GROOVE_NO_LINEAGE,
    LIP_GROOVE_NOT_PLANAR,
    LIP_GROOVE_NOT_SEPARATE,
    LIP_GROOVE_SELF_INTERSECTS,
    NEGATIVE_GAP,
    NONPOSITIVE_SIZE,
    OCC_REQUIRED,
    SNAP_HOOK_NEEDS_AT,
    SNAP_HOOK_NOT_PLANAR,
    offset_polygon_2d,
    polygon_inside,
    polygon_self_intersects,
)


#: Kissing-fuse overlap so a hook / lip grown from a host face
#: is not coplanar-tangent with the solid.
_OVERLAP_SI = 5e-5
_OVERLAP_MM = _OVERLAP_SI * 1000.0

def require_occ(op: str) -> None:
    """Import OCC or raise the pinned no-OCC sentence."""
    try:
        _import_occ()
    except ImportError as exc:
        raise FeatureBuildError(OCC_REQUIRED.format(op=op)) from exc


def _import_occ():
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox  # noqa: F401
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt  # noqa: F401


def build_snap_hook(evaluator, node, params, current_solid):
    """Fuse a cantilever hook onto ``current_solid`` at the stored ``at``."""
    require_occ('snap_hook')
    if current_solid is None or current_solid.IsNull():
        raise FeatureBuildError(
            f"'{node.name}': snap_hook needs an existing solid. "
            f"Add a pad or imported body first."
        )

    width_mm, height_mm, depth_mm, lip_mm, hook_mm = _hook_sizes(node, params)
    origin_mm, hook_dir, width_dir, normal = _hook_frame_mm(params)

    body = _box_from_corner(
        _offset_by(origin_mm, (
            (hook_dir, 0.0),
            (width_dir, -0.5 * width_mm),
            (normal, -_OVERLAP_MM),
        )),
        x_dir=hook_dir, y_dir=width_dir, z_dir=normal,
        dx=depth_mm, dy=width_mm, dz=height_mm + _OVERLAP_MM,
    )
    lip_box = _box_from_corner(
        _offset_by(origin_mm, (
            (hook_dir, depth_mm),
            (width_dir, -0.5 * width_mm),
            (normal, height_mm - hook_mm),
        )),
        x_dir=hook_dir, y_dir=width_dir, z_dir=normal,
        dx=lip_mm, dy=width_mm, dz=hook_mm,
    )
    tool = evaluator._native_boolean('fuse', body, lip_box)
    if tool is None or tool.IsNull():
        raise FeatureBuildError(
            f"'{node.name}': snap_hook tool produced no solid."
        )
    _require_valid_solid(node, tool, op='snap_hook')
    evaluator._cache_seed_shape(node.name, tool, additive=False, node=node)
    result = evaluator._fuse(current_solid, tool)
    if result is None or result.IsNull():
        raise FeatureBuildError(
            f"'{node.name}': snap_hook produced no solid."
        )
    _require_valid_solid(node, result, op='snap_hook')
    return result


def build_lip_groove(evaluator, node, params, current_solid):
    """Lip on body A, groove in body B; A and B stay separate solids.

    A and B are sub-solids of ``current_solid``, identified by
    IsSame / IsPartner from their creating-feature seeds (and the
    shape-history successor after a later cut, fillet or hook).
    The groove is cut into B and the lip is fused onto A. A fused
    A+B, a missing match, or an ambiguous match is refused. A lip
    fuse that adds no volume is refused.
    """
    require_occ('lip_groove')
    if current_solid is None or current_solid.IsNull():
        raise FeatureBuildError(
            f"'{node.name}': lip_groove needs an existing solid. "
            f"Add the two bodies first."
        )

    body_a = params.get('body_a')
    body_b = params.get('body_b')
    if not body_a or not body_b:
        raise FeatureBuildError(LIP_GROOVE_NEEDS_BODIES)

    width_mm, height_mm, gap_mm, lead_rad = _lip_sizes(node, params)
    solid_a, solid_b = identify_separate_bodies(
        evaluator, current_solid, str(body_a), str(body_b))
    loop_mm, normal = _stored_loop(node, params)
    _refuse_groove_outside(params, loop_mm, gap_mm, str(body_b))

    lip = _loop_ring_solid(
        loop_mm, normal,
        inner_offset_mm=width_mm,
        outer_expand_mm=0.0,
        height_mm=height_mm,
        lead_rad=lead_rad,
        overlap_mm=_OVERLAP_MM,
        extra_height_mm=0.0,
    )
    groove = _loop_ring_solid(
        loop_mm, normal,
        inner_offset_mm=width_mm + gap_mm,
        outer_expand_mm=gap_mm,
        height_mm=height_mm,
        lead_rad=lead_rad,
        overlap_mm=0.0,
        extra_height_mm=gap_mm,
    )

    a_prime = _require_lip(
        evaluator, node, solid_a, lip, body=str(body_a))
    b_prime = _require_groove(evaluator, node, solid_b, groove)
    pieces = []
    for solid in _solids_of(current_solid):
        if _is_same(solid, solid_a):
            pieces.append(a_prime)
        elif _is_same(solid, solid_b):
            pieces.append(b_prime)
        else:
            pieces.append(solid)
    result = _assemble_separate(pieces)
    if result is None or result.IsNull():
        raise FeatureBuildError(
            f"'{node.name}': lip_groove produced no solid."
        )
    _require_valid_solid(node, result, op='lip_groove')
    evaluator._cache_seed_shape(node.name, result, additive=False, node=node)
    history = _history(evaluator)
    result_solids = _solids_of(result)
    history[str(body_a)] = _require_exact(result_solids, a_prime, str(body_a))
    history[str(body_b)] = _require_exact(result_solids, b_prime, str(body_b))
    return result


def _require_exact(solids, origin, name):
    try:
        hits = _match_current_solids(solids, origin)
    except FeatureBuildError:
        raise
    except Exception as exc:
        raise FeatureBuildError(LIP_GROOVE_NO_LINEAGE.format(body=name)) from exc
    if len(hits) > 1:
        raise FeatureBuildError(LIP_GROOVE_AMBIGUOUS.format(body=name))
    if len(hits) != 1:
        raise FeatureBuildError(LIP_GROOVE_NO_LINEAGE.format(body=name))
    return hits[0]


def _hook_sizes(node, params):
    width_mm = _positive_mm(params.get('width_si'), op='snap_hook', arg='width')
    height_mm = _positive_mm(
        params.get('height_si'), op='snap_hook', arg='height')
    depth_mm = _positive_mm(params.get('depth_si'), op='snap_hook', arg='depth')
    lip_mm = _positive_mm(params.get('lip_si'), op='snap_hook', arg='lip')
    hook_mm = _positive_mm(
        params.get('hook_height_si'), op='snap_hook', arg='hook_height')
    if hook_mm >= height_mm:
        raise FeatureBuildError(HOOK_TALLER_THAN_BODY)
    _ = node
    return width_mm, height_mm, depth_mm, lip_mm, hook_mm


def _lip_sizes(node, params):
    width_mm = _positive_mm(params.get('width_si'), op='lip_groove', arg='width')
    height_mm = _positive_mm(
        params.get('height_si'), op='lip_groove', arg='height')
    if 'gap_si' not in params or params.get('gap_si') is None:
        raise FeatureBuildError(LIP_GROOVE_NEEDS_GAP)
    try:
        gap_si = float(params.get('gap_si'))
    except (TypeError, ValueError) as exc:
        raise FeatureBuildError(LIP_GROOVE_NEEDS_GAP) from exc
    if not math.isfinite(gap_si) or gap_si < 0.0:
        raise FeatureBuildError(NEGATIVE_GAP)
    if 'lead_rad' not in params or params.get('lead_rad') is None:
        lead_rad = float(DEFAULT_LEAD_RAD)
    else:
        try:
            lead_rad = float(params.get('lead_rad'))
        except (TypeError, ValueError) as exc:
            raise FeatureBuildError(LIP_GROOVE_BAD_LEAD) from exc
        if not math.isfinite(lead_rad) or lead_rad < 0.0:
            raise FeatureBuildError(LIP_GROOVE_BAD_LEAD)
    _ = node
    return width_mm, height_mm, gap_si * 1000.0, lead_rad


def _positive_mm(si, *, op: str, arg: str) -> float:
    try:
        value = float(si)
    except (TypeError, ValueError):
        value = 0.0
    if not math.isfinite(value) or value <= 0.0:
        raise FeatureBuildError(NONPOSITIVE_SIZE.format(op=op, arg=arg))
    return value * 1000.0


def _hook_frame_mm(params):
    """Authoring origin / axes only — never a face centroid fallback."""
    world = params.get('at_world_si')
    origin_si = params.get('at_origin_si')
    u_dir = params.get('at_u_si')
    v_dir = params.get('at_v_si')
    normal = params.get('at_normal_si')
    if not world or len(world) != 3:
        raise FeatureBuildError(SNAP_HOOK_NEEDS_AT)
    if not origin_si or not u_dir or not v_dir or not normal:
        raise FeatureBuildError(SNAP_HOOK_NEEDS_AT)
    origin_mm = (
        float(world[0]) * 1000.0,
        float(world[1]) * 1000.0,
        float(world[2]) * 1000.0,
    )
    hook_dir = _unit3(u_dir)
    width_dir = _unit3(v_dir)
    norm = _unit3(normal)
    if hook_dir is None or width_dir is None or norm is None:
        raise FeatureBuildError(SNAP_HOOK_NOT_PLANAR.format(
            name='snap_hook', face='at'))
    _ = origin_si
    return origin_mm, hook_dir, width_dir, norm


def _stored_loop(node, params):
    loop = params.get('loop_mm') or ()
    normal = _unit3(params.get('normal') or ())
    pts = [tuple(float(c) for c in p) for p in loop if len(p) == 3]
    if len(pts) >= 2 and all(abs(a - b) < 1e-9 for a, b in zip(pts[0], pts[-1])):
        pts = pts[:-1]
    if len(pts) < 3 or normal is None:
        faces = params.get('faces') or ['?']
        raise FeatureBuildError(LIP_GROOVE_NEEDS_LOOP.format(face=faces[0]))
    _ = node
    return pts, normal


def _loop_ring_solid(
        loop_mm, normal, *, inner_offset_mm, outer_expand_mm,
        height_mm, lead_rad, overlap_mm, extra_height_mm):
    """Edge-loop ring prism (optional lead) along ``normal``."""
    origin, u_dir, v_dir = _loop_frame(loop_mm, normal)
    poly2 = [_to_uv(p, origin, u_dir, v_dir) for p in loop_mm]
    if outer_expand_mm:
        outer2 = offset_polygon_2d(poly2, -float(outer_expand_mm))
    else:
        outer2 = list(poly2)
    inner2 = offset_polygon_2d(poly2, float(inner_offset_mm))
    if len(outer2) < 3 or len(inner2) < 3:
        raise FeatureBuildError(LIP_GROOVE_NEEDS_LOOP.format(face='loop'))

    start = -float(overlap_mm)
    lift = float(height_mm) + float(extra_height_mm) + float(overlap_mm)
    if lift <= 1e-12:
        raise FeatureBuildError(LIP_GROOVE_NOT_PLANAR.format(
            name='lip_groove', face='loop'))
    shrink = float(lift) * math.tan(float(lead_rad)) if lead_rad else 0.0

    outer_bot = _lift_poly(outer2, origin, u_dir, v_dir, normal, start)
    inner_bot = _lift_poly(inner2, origin, u_dir, v_dir, normal, start)
    if abs(shrink) > 1e-12:
        # Taper: outer insets, inner expands so the wall thins toward the tip.
        outer_top2 = offset_polygon_2d(outer2, shrink)
        inner_top2 = offset_polygon_2d(inner2, -shrink)
        if (len(outer_top2) < 3 or len(inner_top2) < 3
                or polygon_self_intersects(outer_top2)
                or polygon_self_intersects(inner_top2)):
            raise FeatureBuildError(LIP_GROOVE_SELF_INTERSECTS)
        outer_top = _lift_poly(
            outer_top2, origin, u_dir, v_dir, normal, start + lift)
        inner_top = _lift_poly(
            inner_top2, origin, u_dir, v_dir, normal, start + lift)
        outer_solid = _frustum_solid(outer_bot, outer_top)
        inner_solid = _frustum_solid(inner_bot, inner_top)
    else:
        outer_solid = _prism_solid(outer_bot, normal, lift)
        inner_solid = _prism_solid(inner_bot, normal, lift)
    return _cut_shapes(outer_solid, inner_solid)


def _loop_frame(loop_mm, normal):
    origin = tuple(float(c) for c in loop_mm[0])
    edge = None
    for i in range(1, len(loop_mm)):
        cand = (
            float(loop_mm[i][0]) - origin[0],
            float(loop_mm[i][1]) - origin[1],
            float(loop_mm[i][2]) - origin[2],
        )
        if math.sqrt(_dot(cand, cand)) > 1e-9:
            edge = cand
            break
    if edge is None:
        raise FeatureBuildError(LIP_GROOVE_NEEDS_LOOP.format(face='loop'))
    u_dir = _unit3(edge)
    n = _unit3(normal)
    if u_dir is None or n is None:
        raise FeatureBuildError(LIP_GROOVE_NEEDS_LOOP.format(face='loop'))
    v_dir = _unit3((
        n[1] * u_dir[2] - n[2] * u_dir[1],
        n[2] * u_dir[0] - n[0] * u_dir[2],
        n[0] * u_dir[1] - n[1] * u_dir[0],
    ))
    if v_dir is None:
        raise FeatureBuildError(LIP_GROOVE_NEEDS_LOOP.format(face='loop'))
    return origin, u_dir, v_dir


def _to_uv(point, origin, u_dir, v_dir):
    d = (float(point[0]) - origin[0],
         float(point[1]) - origin[1],
         float(point[2]) - origin[2])
    return (_dot(d, u_dir), _dot(d, v_dir))


def _lift_poly(poly2, origin, u_dir, v_dir, normal, along):
    pts = []
    for x, y in poly2:
        pts.append((
            origin[0] + u_dir[0] * x + v_dir[0] * y + normal[0] * along,
            origin[1] + u_dir[1] * x + v_dir[1] * y + normal[1] * along,
            origin[2] + u_dir[2] * x + v_dir[2] * y + normal[2] * along,
        ))
    return pts


def _polygon_wire_mm(points):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
    from OCC.Core.gp import gp_Pnt

    poly = BRepBuilderAPI_MakePolygon()
    for p in points:
        poly.Add(gp_Pnt(float(p[0]), float(p[1]), float(p[2])))
    poly.Close()
    if not poly.IsDone():
        raise FeatureBuildError('fastening loop wire failed.')
    return poly.Wire()


def _prism_solid(loop_mm, normal, height_mm):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.gp import gp_Vec

    wire = _polygon_wire_mm(loop_mm)
    face = BRepBuilderAPI_MakeFace(wire, True).Face()
    vec = gp_Vec(
        float(normal[0]) * float(height_mm),
        float(normal[1]) * float(height_mm),
        float(normal[2]) * float(height_mm),
    )
    prism = BRepPrimAPI_MakePrism(face, vec)
    shape = prism.Shape()
    if shape is None or shape.IsNull():
        raise FeatureBuildError('fastening prism produced no solid.')
    return shape


def _frustum_solid(bottom, top):
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_ThruSections

    maker = BRepOffsetAPI_ThruSections(True, True)
    maker.AddWire(_polygon_wire_mm(bottom))
    maker.AddWire(_polygon_wire_mm(top))
    maker.Build()
    if hasattr(maker, 'IsDone') and not maker.IsDone():
        raise FeatureBuildError('fastening lead frustum failed to build.')
    shape = maker.Shape()
    if shape is None or shape.IsNull():
        raise FeatureBuildError('fastening lead frustum produced no solid.')
    return shape


def _cut_shapes(outer, inner):
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut

    cut = BRepAlgoAPI_Cut(outer, inner)
    cut.Build()
    if hasattr(cut, 'IsDone') and not cut.IsDone():
        raise FeatureBuildError('fastening ring cut failed.')
    shape = cut.Shape()
    if shape is None or shape.IsNull():
        raise FeatureBuildError('fastening ring cut produced no solid.')
    return shape


def _require_lip(evaluator, node, solid, lip, *, body='?'):
    before = _shape_volume(solid)
    try:
        a_prime = evaluator._native_boolean('fuse', solid, lip)
    except FeatureBuildError:
        raise
    except Exception as exc:
        raise FeatureBuildError(
            f"'{node.name}': lip_groove lip fuse failed: "
            f"{type(exc).__name__}: {exc}."
        ) from exc
    if a_prime is None or a_prime.IsNull():
        raise FeatureBuildError(
            f"'{node.name}': lip_groove lip produced no solid."
        )
    _require_valid_solid(node, a_prime, op='lip_groove')
    after = _shape_volume(a_prime)
    if after <= before + 1e-6:
        raise FeatureBuildError(LIP_GROOVE_LIP_EMPTY.format(body=body))
    return a_prime


def _require_groove(evaluator, node, solid, groove):
    try:
        b_prime = evaluator._native_boolean('cut', solid, groove)
    except FeatureBuildError:
        raise
    except Exception as exc:
        raise FeatureBuildError(
            f"'{node.name}': lip_groove groove cut failed: "
            f"{type(exc).__name__}: {exc}."
        ) from exc
    if b_prime is None or b_prime.IsNull():
        raise FeatureBuildError(
            f"'{node.name}': lip_groove groove produced no solid."
        )
    _require_valid_solid(node, b_prime, op='lip_groove')
    return b_prime


def _is_same(a, b) -> bool:
    if a is None or b is None:
        return False
    if a.IsNull() or b.IsNull():
        return False
    return bool(a.IsSame(b))


def _is_partner(a, b) -> bool:
    if a is None or b is None:
        return False
    if a.IsNull() or b.IsNull():
        return False
    return bool(a.IsPartner(b))


def _shape_volume(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    if shape is None:
        raise FeatureBuildError(
            'lip_groove volume query got an empty shape.')
    try:
        if shape.IsNull():
            raise FeatureBuildError(
                'lip_groove volume query got an empty shape.')
        props = GProp_GProps()
        brepgprop.VolumeProperties(shape, props)
        return float(props.Mass())
    except FeatureBuildError:
        raise
    except Exception as exc:
        raise FeatureBuildError(
            'lip_groove volume query failed.'
        ) from exc


def _history(evaluator) -> dict:
    hist = getattr(evaluator, '_body_history', None)
    if hist is None:
        hist = {}
        evaluator._body_history = hist
    return hist


def part_has_lip_groove(evaluator) -> bool:
    cached = getattr(evaluator, '_part_has_lip_groove', None)
    if cached is not None:
        return bool(cached)
    has = False
    part = getattr(evaluator, '_part', None)
    for node in getattr(part, '_features', ()) or ():
        if getattr(node, 'kind', None) == 'lip_groove':
            has = True
            break
    evaluator._part_has_lip_groove = has
    return has


def note_creating_solid(evaluator, name, shape, node=None) -> None:
    """Remember the creating-feature solid for later IsSame / IsPartner."""
    kind = getattr(node, 'kind', None)
    if kind in (
        'snap_hook', 'lip_groove',
        'union', 'difference', 'intersection',
        'pattern_linear', 'pattern_circular', 'mirror',
    ):
        return
    if not part_has_lip_groove(evaluator):
        return
    solids = _solids_of(shape)
    if len(solids) != 1:
        return
    _history(evaluator)[str(name)] = solids[0]


def _creating_seed(evaluator, name):
    lookup = getattr(evaluator, '_lookup_seed', None)
    if callable(lookup):
        hit = lookup(name)
        if hit and hit[0] is not None:
            solids = _solids_of(hit[0])
            if len(solids) == 1:
                return solids[0]
    return None


def _match_current_solids(current_solids, origin):
    found = []
    for solid in current_solids:
        if _is_same(solid, origin) or _is_partner(solid, origin):
            if not any(_is_same(solid, existing) for existing in found):
                found.append(solid)
    return found


def track_creating_solids(evaluator, node, before, after) -> None:
    """Walk exact IsSame / IsPartner from each creating solid onto ``after``.

    A tie (more than one live solid) is AMBIGUOUS. No match drops
    the name so lip_groove can refuse NO_LINEAGE or NOT_SEPARATE.
    No only-candidate or geometry fallback.
    """
    if getattr(node, 'kind', None) == 'lip_groove':
        return
    hist = getattr(evaluator, '_body_history', None)
    if not hist or after is None:
        return
    result_solids = _solids_of(after)
    new_hist = {}
    for name, prev in list(hist.items()):
        try:
            hits = _match_current_solids(result_solids, prev)
        except FeatureBuildError:
            raise
        except Exception as exc:
            raise FeatureBuildError(
                LIP_GROOVE_NO_LINEAGE.format(body=name)
            ) from exc
        if len(hits) > 1:
            raise FeatureBuildError(LIP_GROOVE_AMBIGUOUS.format(body=name))
        if len(hits) == 1:
            new_hist[name] = hits[0]
    evaluator._body_history = new_hist
    _ = (node, before)


def identify_separate_bodies(evaluator, current_solid, body_a, body_b):
    """Exactly one current sub-solid for A and one for B, and they differ."""
    current = _solids_of(current_solid)
    try:
        hits_a = _hits_for_body(evaluator, current, body_a)
        hits_b = _hits_for_body(evaluator, current, body_b)
    except FeatureBuildError:
        raise
    except Exception as exc:
        raise FeatureBuildError(
            LIP_GROOVE_NO_LINEAGE.format(body=body_a)
        ) from exc
    if len(hits_a) > 1:
        raise FeatureBuildError(LIP_GROOVE_AMBIGUOUS.format(body=body_a))
    if len(hits_b) > 1:
        raise FeatureBuildError(LIP_GROOVE_AMBIGUOUS.format(body=body_b))
    if len(hits_a) == 1 and len(hits_b) == 1:
        if _is_same(hits_a[0], hits_b[0]) or _is_partner(hits_a[0], hits_b[0]):
            raise FeatureBuildError(LIP_GROOVE_NOT_SEPARATE.format(
                a=body_a, b=body_b))
        return hits_a[0], hits_b[0]
    if (
        _creating_seed(evaluator, body_a) is not None
        and _creating_seed(evaluator, body_b) is not None
        and len(current) == 1
    ):
        raise FeatureBuildError(LIP_GROOVE_NOT_SEPARATE.format(
            a=body_a, b=body_b))
    missing = body_a if len(hits_a) == 0 else body_b
    raise FeatureBuildError(LIP_GROOVE_NO_LINEAGE.format(body=missing))


def _hits_for_body(evaluator, current_solids, name):
    origins = []
    hist = getattr(evaluator, '_body_history', None) or {}
    if name in hist:
        origins.append(hist[name])
    seed = _creating_seed(evaluator, name)
    if seed is not None and not any(_is_same(seed, o) for o in origins):
        origins.append(seed)
    if not origins:
        raise FeatureBuildError(LIP_GROOVE_NO_LINEAGE.format(body=name))
    found = []
    for origin in origins:
        for hit in _match_current_solids(current_solids, origin):
            if not any(_is_same(hit, existing) for existing in found):
                found.append(hit)
    return found


def _assemble_separate(shapes):
    """Keep operand solids separate. No Fuse of A and B."""
    pieces = [s for s in shapes if s is not None]
    if not pieces:
        return None
    if len(pieces) == 1:
        return pieces[0]
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.TopoDS import TopoDS_Compound

    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)
    for shape in pieces:
        builder.Add(compound, shape)
    return compound


def _refuse_groove_outside(params, loop_mm, gap_mm, body_b) -> None:
    b_loop = params.get('b_loop_mm') or ()
    if not b_loop:
        return
    origin, u_dir, v_dir = _loop_frame(loop_mm, params.get('normal') or (0, 0, 1))
    loop2 = [_to_uv(p, origin, u_dir, v_dir) for p in loop_mm]
    b2 = [_to_uv(p, origin, u_dir, v_dir) for p in b_loop]
    groove_outer = offset_polygon_2d(loop2, -float(gap_mm)) if gap_mm else list(loop2)
    if not polygon_inside(groove_outer, b2):
        raise FeatureBuildError(LIP_GROOVE_GROOVE_OUTSIDE.format(body=body_b))


def _solids_of(shape):
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    if shape is None:
        return []
    try:
        if shape.IsNull():
            return []
    except Exception:
        return []
    try:
        if shape.ShapeType() == TopAbs_SOLID:
            return [shape]
    except Exception:
        pass
    found = []
    walk = TopExp_Explorer(shape, TopAbs_SOLID)
    while walk.More():
        found.append(topods.Solid(walk.Current()))
        walk.Next()
    return found


def _require_valid_solid(node, shape, *, op: str) -> None:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer

    walk = TopExp_Explorer(shape, TopAbs_SOLID)
    if not walk.More():
        raise FeatureBuildError(
            f"'{node.name}': {op} produced no solid."
        )
    if not bool(BRepCheck_Analyzer(shape).IsValid()):
        raise FeatureBuildError(
            f"'{node.name}': {op} produced an invalid solid."
        )


def _offset_by(origin, steps):
    x, y, z = origin
    for direction, scale in steps:
        x += direction[0] * scale
        y += direction[1] * scale
        z += direction[2] * scale
    return (x, y, z)


def _box_from_corner(origin, x_dir, y_dir, z_dir, dx, dy, dz):
    """``BRepPrimAPI_MakeBox`` with ``gp_Ax2(origin, z, x)``."""
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    _ = y_dir
    ax = gp_Ax2(
        gp_Pnt(float(origin[0]), float(origin[1]), float(origin[2])),
        gp_Dir(float(z_dir[0]), float(z_dir[1]), float(z_dir[2])),
        gp_Dir(float(x_dir[0]), float(x_dir[1]), float(x_dir[2])),
    )
    box = BRepPrimAPI_MakeBox(ax, float(dx), float(dy), float(dz))
    shape = box.Shape()
    if shape is None or shape.IsNull():
        raise FeatureBuildError('fastening box produced no solid.')
    return shape


def _dot(a, b) -> float:
    return float(a[0]) * float(b[0]) + float(a[1]) * float(b[1]) + float(
        a[2]) * float(b[2])


def _unit3(vec):
    if vec is None or len(vec) != 3:
        return None
    mag = math.sqrt(_dot(vec, vec))
    if mag < 1e-15 or not math.isfinite(mag):
        return None
    return (float(vec[0]) / mag, float(vec[1]) / mag, float(vec[2]) / mag)
