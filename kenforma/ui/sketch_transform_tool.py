"""
kenforma.ui.sketch_transform_tool
=================================
Write one move / copy / rotate / scale / stretch call. No Qt.

The kernel already has the four public functions. This module names
the selected overlay entities and appends one call to the sitting
sketch. Esc never reaches here: the draw session drops the draft
first. A kernel refusal is returned as that same string.
"""

from __future__ import annotations

import ast
import math

from kenforma.sketch import Sketch, SketchCircle, SketchLine
from kenforma.sketch._entities_geom import SketchArc, SketchPoint
from kenforma.sketch.transform import (
    SketchTransformError,
    move_entities,
    rotate_entities,
    scale_entities,
    stretch_entities,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import (
    OverlayCircle,
    OverlayLine,
    OverlayPoint,
    _sitting_function,
    is_overlay_origin,
)
from kenforma.ui.sketch_construction import _ensure_geom_name
from kenforma.ui.sketch_draw import arc_polyline, can_author
from kenforma.ui.sketch_emit import (
    SourceEdit,
    _append_to_sketch,
    _ensure_angle_unit,
    _ensure_length_unit,
    _imported_names,
    _join,
    _last_import_line,
    _length_text,
    _angle_text,
    _parse,
    _part_name,
    reserved_sketch_names,
)
from kenforma.ui.dimension_drag import format_magnitude
from kenforma.units import execute_kenforma_source, meter, radian

KIND_MOVE = 'move'
KIND_COPY = 'copy'
KIND_ROTATE = 'rotate'
KIND_SCALE = 'scale'
KIND_STRETCH = 'stretch'
TRANSFORM_KINDS = (KIND_MOVE, KIND_COPY, KIND_ROTATE, KIND_SCALE, KIND_STRETCH)
FAMILY = 'move'
ACTION_TEXT = '&Move Entities'
# Decision 5 — user-facing strings. Tests pin the quoted literals.
MSG_EMPTY = 'Select sketch entities first.'
HINT_EMPTY = 'Click the entities, then Move Entities.'
MSG_NO_DELTA = 'Pick a destination different from the base point.'
HINT_NO_DELTA = 'Click the destination, or type a value.'
MSG_TYPED_NO_DIRECTION = (
    'Move the cursor to set the direction, then type the distance.')
MSG_NO_CENTER = 'Click a sketch point for the centre.'
HINT_NO_CENTER = 'Snap to a point, or click the origin.'
MSG_NO_REFERENCE = (
    'Click a reference point different from the base point.')
HINT_NO_REFERENCE = (
    'The factor is |target − base| / |reference − base|, not a length.')
MSG_NO_BOX = 'Drag or click a selection box first.'
HINT_NO_BOX = (
    'The box is the stretch window. Then pick a base point and a '
    'destination.')
MSG_BAD_FACTOR = 'scale_entities needs a factor > 0, got {0}.'
HINT_PREVIEW = 'Change the destination or the typed value.'
MSG_NOT_PLANAR = (
    '{0} is not a planar face or reference plane a sketch can sit on.')
HINT_NOT_PLANAR = (
    'Sit the sketch on XY, XZ, YZ, an offset of those, or a '
    'named planar face, then transform.')
MSG_NO_PART = 'This file has no Part to transform in.'
MSG_NO_SKETCH = 'This plane has no sketch to transform in.'
TIP_SKETCH_MOVE = (
    'Move the selected entities. Pick a base point, then a destination '
    'or a typed value.')
TIP_SKETCH_COPY = (
    'Copy the selected entities. Pick a base point, then a destination '
    'or a typed value.')
TIP_SKETCH_ROTATE = (
    'Rotate the selected entities. Pick a centre, then a reference, '
    'then a target, or type an angle.')
TIP_SKETCH_SCALE = (
    'Scale the selected entities. Pick a base point, then a reference, '
    'then a target, or type a factor.')
TIP_SKETCH_STRETCH = (
    'Stretch the selected entities. Drag or click a selection box, '
    'then a base point, then a destination.')
TIP_SKETCH_MOVE_EMPTY = 'Select sketch entities first.'
HINTS_MOVE = (
    'Move Entities: click the base point.',
    'Move Entities: click the destination. Type a distance.',
)
HINTS_COPY = (
    'Copy Entities: click the base point.',
    'Copy Entities: click the destination. Type a distance.',
)
HINTS_ROTATE = (
    'Rotate Entities: click the centre.',
    'Rotate Entities: click the reference point. Type an angle.',
    'Rotate Entities: click the target. Type an angle.',
)
HINTS_SCALE = (
    'Scale Entities: click the base point.',
    'Scale Entities: click the reference point. Type a factor.',
    'Scale Entities: click the target. Type a factor.',
)
HINTS_STRETCH = (
    'Stretch Entities: click the first corner of the box.',
    'Stretch Entities: click the opposite corner of the box.',
    'Stretch Entities: click the base point.',
    'Stretch Entities: click the destination. Type a distance.',
)
TRANSFORM_HINTS = {
    KIND_MOVE: HINTS_MOVE,
    KIND_COPY: HINTS_COPY,
    KIND_ROTATE: HINTS_ROTATE,
    KIND_SCALE: HINTS_SCALE,
    KIND_STRETCH: HINTS_STRETCH,
}
_IMPORT = {
    KIND_MOVE: 'from kenforma.sketch.transform import move_entities',
    KIND_COPY: 'from kenforma.sketch.transform import move_entities',
    KIND_ROTATE: 'from kenforma.sketch.transform import rotate_entities',
    KIND_SCALE: 'from kenforma.sketch.transform import scale_entities',
    KIND_STRETCH: 'from kenforma.sketch.transform import stretch_entities',
}
_CALL = {
    KIND_MOVE: 'move_entities',
    KIND_COPY: 'move_entities',
    KIND_ROTATE: 'rotate_entities',
    KIND_SCALE: 'scale_entities',
    KIND_STRETCH: 'stretch_entities',
}
_POINT2D = 'from kenforma.sketch import Point2D'
_KINDS = (OverlayLine, OverlayPoint, OverlayCircle)
_GONE = Refusal('The sketch disappeared while the transform was written.')


def transform_targets(entities) -> tuple:
    """Points, lines, arcs, and circles from a selection."""
    found = []
    for item in entities or ():
        if isinstance(item, _KINDS):
            if is_overlay_origin(item):
                continue
            found.append(item)
    return tuple(found)


def plan_from_clicks(kind, base, dest, *, typed=None, center_name='',
                     reference=None, box=None):
    """Turn clicks (and an optional typed value) into kernel args.

    Scale click: factor = |target − base| / |reference − base|.
    Rotate click: sweep from the reference ray to the target ray.
    Stretch: ``box`` is the selection window; ``base``/``dest`` is the move.
    """
    if kind not in TRANSFORM_KINDS:
        return Refusal(f'Unknown transform {kind!r}.')
    origin = _xy_pair(base, MSG_NO_DELTA, HINT_NO_DELTA)
    if isinstance(origin, Refusal):
        return origin
    target = _xy_pair(dest, MSG_NO_DELTA, HINT_NO_DELTA)
    if isinstance(target, Refusal):
        return target
    bx, by = origin
    dx, dy = target
    du, dv = dx - bx, dy - by
    if typed is None and math.hypot(du, dv) < 1e-12:
        return Refusal(MSG_NO_DELTA, HINT_NO_DELTA)
    if kind in (KIND_MOVE, KIND_COPY):
        if typed is not None:
            du, dv = _typed_delta(du, dv, typed)
        return _plan(kind, dx=du, dy=dv)
    if kind == KIND_STRETCH:
        window = _stretch_box(box)
        if isinstance(window, Refusal):
            return window
        if typed is not None:
            du, dv = _typed_delta(du, dv, typed)
        return _plan(kind, dx=du, dy=dv, box=window)
    center = (bx, by)
    if kind == KIND_ROTATE:
        if typed is not None:
            angle = float(typed)
        else:
            angle = _sweep_angle(center, reference, target)
            if isinstance(angle, Refusal):
                return angle
        return _plan(
            kind, center=center, center_name=str(center_name or ''),
            angle=angle)
    if typed is not None:
        factor = float(typed)
    else:
        factor = _scale_ratio(center, reference, target)
        if isinstance(factor, Refusal):
            return factor
    if factor <= 0:
        return Refusal(MSG_BAD_FACTOR.format(factor), HINT_PREVIEW)
    return _plan(
        kind, center=center, center_name=str(center_name or ''),
        factor=factor)


def _xy_pair(pt, message, hint):
    try:
        x, y = float(pt[0]), float(pt[1])
    except (TypeError, ValueError, IndexError):
        return Refusal(message, hint)
    if not (math.isfinite(x) and math.isfinite(y)):
        return Refusal(message, hint)
    return x, y


def _typed_delta(du, dv, typed):
    span = math.hypot(du, dv)
    if span < 1e-12:
        return float(typed), 0.0
    scale = float(typed) / span
    return du * scale, dv * scale


def _stretch_box(box):
    if box is None or len(box) != 2:
        return Refusal(MSG_NO_BOX, HINT_NO_BOX)
    a = _xy_pair(box[0], MSG_NO_BOX, HINT_NO_BOX)
    if isinstance(a, Refusal):
        return a
    b = _xy_pair(box[1], MSG_NO_BOX, HINT_NO_BOX)
    if isinstance(b, Refusal):
        return b
    if math.hypot(b[0] - a[0], b[1] - a[1]) < 1e-12:
        return Refusal(MSG_NO_BOX, HINT_NO_BOX)
    return (a, b)


def _reference_xy(center, reference):
    ref = _xy_pair(reference, MSG_NO_REFERENCE, HINT_NO_REFERENCE)
    if isinstance(ref, Refusal):
        return ref
    if math.hypot(ref[0] - center[0], ref[1] - center[1]) < 1e-12:
        return Refusal(MSG_NO_REFERENCE, HINT_NO_REFERENCE)
    return ref


def _sweep_angle(center, reference, dest):
    ref = _reference_xy(center, reference)
    if isinstance(ref, Refusal):
        return ref
    a0 = math.atan2(ref[1] - center[1], ref[0] - center[0])
    a1 = math.atan2(dest[1] - center[1], dest[0] - center[0])
    return a1 - a0


def _scale_ratio(center, reference, dest) -> float:
    """|target − base| / |reference − base|. Never a raw millimetre length."""
    ref = _reference_xy(center, reference)
    if isinstance(ref, Refusal):
        return ref
    ref_span = math.hypot(ref[0] - center[0], ref[1] - center[1])
    dest_span = math.hypot(dest[0] - center[0], dest[1] - center[1])
    return dest_span / ref_span


def _plan(kind, *, dx=0.0, dy=0.0, box=(), center=(0.0, 0.0),
          center_name='', angle=0.0, factor=1.0, copy=False):
    return {
        'kind': kind, 'dx': dx, 'dy': dy, 'box': box,
        'center': center, 'center_name': center_name,
        'angle': angle, 'factor': factor, 'copy': bool(copy),
    }


def preview_polylines(entities, kind, base, dest, *, typed=None,
                      center_name='', reference=None, box=None,
                      source='', placed=None):
    """UV polylines of a live transform, or a :class:`Refusal`."""
    targets = transform_targets(entities)
    if not targets:
        return Refusal(MSG_EMPTY, HINT_EMPTY)
    plan = plan_from_clicks(
        kind, base, dest, typed=typed, center_name=center_name,
        reference=reference, box=box)
    if isinstance(plan, Refusal):
        return plan
    live = _dry_run(targets, plan, source=source, placed=placed)
    if isinstance(live, Refusal):
        return live
    return tuple(
        chain for chain in (_entity_polyline(item) for item in live) if chain)


def commit_move(source, placed, entities, dx_m, dy_m, *, copy=False):
    """Write ``move_entities``. ``copy=True`` is Copy Entities."""
    return commit_transform(source, placed, entities, _plan(
        KIND_COPY if copy else KIND_MOVE, dx=float(dx_m), dy=float(dy_m),
        copy=copy))


def commit_rotate(source, placed, entities, center, angle_rad):
    """Write ``rotate_entities`` about ``center`` by ``angle_rad``."""
    name, uv = _center_parts(center)
    return commit_transform(source, placed, entities, _plan(
        KIND_ROTATE, center=uv, center_name=name, angle=float(angle_rad)))


def commit_scale(source, placed, entities, center, factor, *, copy=False):
    """Write ``scale_entities``. ``copy=True`` is written through."""
    name, uv = _center_parts(center)
    return commit_transform(source, placed, entities, _plan(
        KIND_SCALE, center=uv, center_name=name, factor=float(factor),
        copy=copy))


def commit_stretch(source, placed, entities, box, dx_m, dy_m):
    """Write ``stretch_entities`` with ``box`` ``((u0, v0), (u1, v1))``."""
    return commit_transform(source, placed, entities, _plan(
        KIND_STRETCH, dx=float(dx_m), dy=float(dy_m), box=box))


def commit_transform(source, placed, entities, plan):
    """Write one kernel call into the sitting sketch. One SourceEdit."""
    targets = transform_targets(entities)
    if not targets:
        return Refusal(MSG_EMPTY, HINT_EMPTY)
    if not can_author(placed):
        name = getattr(placed, 'identifier', 'that face') if placed else 'nothing'
        return Refusal(MSG_NOT_PLANAR.format(name), HINT_NOT_PLANAR)
    kind = plan['kind']
    if kind == KIND_SCALE and float(plan['factor']) <= 0:
        return Refusal(MSG_BAD_FACTOR.format(plan['factor']), HINT_PREVIEW)
    preview = _dry_run(targets, plan, source=source, placed=placed)
    if isinstance(preview, Refusal):
        return preview

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    part = _part_name(tree)
    if part is None:
        return Refusal(MSG_NO_PART)
    target = _sitting_function(tree, part, placed)
    if target is None:
        return Refusal(MSG_NO_SKETCH)

    text, used, names = source, reserved_sketch_names(source, target), []
    for entity in targets:
        name, text, target, used = _ensure_geom_name(
            text, target, entity, used)
        if isinstance(name, Refusal):
            return name
        names.append(name)
        target = _sitting_function(ast.parse(text), part, placed)
        if target is None:
            return _GONE
        used = reserved_sketch_names(text, target) | set(used)

    unit, text, tree = _ensure_length_unit(text, ast.parse(text))
    angle_unit = 'degree'
    if kind == KIND_ROTATE:
        angle_unit, text, tree = _ensure_angle_unit(text, ast.parse(text))
    text, tree = _ensure_import(text, tree, _IMPORT[kind], _CALL[kind])
    center_expr = ''
    if kind in (KIND_ROTATE, KIND_SCALE):
        center_expr, text, tree = _center_expr(
            text, tree, part, placed, plan, unit)
        if isinstance(center_expr, Refusal):
            return center_expr
    target = _sitting_function(tree, part, placed)
    if target is None:
        return _GONE
    call = _call_text(kind, names, plan, unit, angle_unit, center_expr)
    text, call_line = _append_to_sketch(text, target, [call])
    label = names[0] if len(names) == 1 else f'{len(names)} entities'
    return SourceEdit(
        text=text, call_line=call_line, summary=_summary(kind, label, plan, unit),
        base=source,
    )


def _center_parts(center):
    if isinstance(center, OverlayPoint):
        name = 'sk.origin' if is_overlay_origin(center) else (
            center.write_name or center.name)
        uv = center.uv or (0.0, 0.0)
        return name, (float(uv[0]), float(uv[1]))
    if isinstance(center, str):
        return center, (0.0, 0.0)
    return '', (float(center[0]), float(center[1]))


def _center_expr(text, tree, part, placed, plan, unit):
    del part, placed, unit
    name = str(plan.get('center_name') or '')
    if name == 'origin':
        name = 'sk.origin'
    if name:
        return name, text, tree
    uv = plan.get('center') or (0.0, 0.0)
    if abs(float(uv[0])) < 1e-12 and abs(float(uv[1])) < 1e-12:
        return 'sk.origin', text, tree
    text, tree = _ensure_import(text, tree, _POINT2D, 'Point2D')
    expr = f'Point2D({float(uv[0])!r}, {float(uv[1])!r})'
    return expr, text, tree


def _call_text(kind, names, plan, unit, angle_unit, center_expr) -> str:
    listed = ', '.join(names)
    fn = _CALL[kind]
    if kind in (KIND_MOVE, KIND_COPY):
        extra = ', copy=True' if kind == KIND_COPY else ''
        return (
            f'{fn}(sk, [{listed}], {_length_text(plan["dx"], unit)}, '
            f'{_length_text(plan["dy"], unit)}{extra})'
        )
    if kind == KIND_ROTATE:
        return (
            f'{fn}(sk, [{listed}], {center_expr}, '
            f'{_angle_text(plan["angle"], angle_unit)})'
        )
    if kind == KIND_SCALE:
        extra = ', copy=True' if plan.get('copy') else ''
        return (
            f'{fn}(sk, [{listed}], {center_expr}, '
            f'{format_magnitude(plan["factor"])}{extra})'
        )
    (u0, v0), (u1, v1) = plan['box']
    box = (
        f'(({_length_text(float(u0), unit)}, {_length_text(float(v0), unit)}), '
        f'({_length_text(float(u1), unit)}, {_length_text(float(v1), unit)}))'
    )
    return (
        f'{fn}(sk, [{listed}], {box}, {_length_text(plan["dx"], unit)}, '
        f'{_length_text(plan["dy"], unit)})'
    )


def _summary(kind, label, plan, unit) -> str:
    if kind == KIND_COPY:
        return (
            f'Copy {label} by {_length_text(plan["dx"], unit)}, '
            f'{_length_text(plan["dy"], unit)}.'
        )
    if kind == KIND_MOVE:
        return (
            f'Move {label} by {_length_text(plan["dx"], unit)}, '
            f'{_length_text(plan["dy"], unit)}.'
        )
    if kind == KIND_ROTATE:
        return f'Rotate {label}.'
    if kind == KIND_SCALE:
        factor = format_magnitude(plan['factor'])
        if plan.get('copy'):
            return f'Copy {label} scaled by {factor}.'
        return f'Scale {label} by {factor}.'
    return f'Stretch {label}.'


def _ensure_import(source, tree, line, name):
    if name in _imported_names(tree):
        return source, tree
    after = _last_import_line(tree)
    lines = source.splitlines()
    if after <= 0:
        new = [line, ''] + lines
    else:
        insert = [line]
        if after <= len(lines) and lines[after - 1].strip():
            insert = [''] + insert
        new = lines[:after] + insert + lines[after:]
    text = _join(source, new)
    return text, ast.parse(text)


def _dry_run(entities, plan, *, source='', placed=None):
    if source and placed is not None:
        live = _live_apply(source, placed, entities, plan)
        if live is not None:
            return live
    built = _throwaway(entities)
    if isinstance(built, Refusal):
        return built
    sketch, handles = built
    return _call_kernel(sketch, handles, plan)


def _live_apply(source, placed, entities, plan):
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return None
    part = _part_name(tree)
    target = _sitting_function(tree, part, placed) if part else None
    if target is None:
        return None
    ns = execute_kenforma_source(source)
    fn = ns.get(getattr(target, 'name', ''))
    if not callable(fn):
        return None
    sketch = fn()
    handles = _match_handles(sketch, entities)
    if handles is None:
        return None
    return _call_kernel(sketch, handles, plan, sketch_for_center=sketch)


def _call_kernel(sketch, handles, plan, sketch_for_center=None):
    kind = plan['kind']
    host = sketch_for_center if sketch_for_center is not None else sketch
    try:
        if kind in (KIND_MOVE, KIND_COPY):
            return move_entities(
                sketch, handles, plan['dx'] * meter, plan['dy'] * meter,
                copy=kind == KIND_COPY)
        if kind == KIND_ROTATE:
            center = _center_handle(host, plan)
            if isinstance(center, Refusal):
                return center
            return rotate_entities(
                sketch, handles, center, plan['angle'] * radian)
        if kind == KIND_SCALE:
            center = _center_handle(host, plan)
            if isinstance(center, Refusal):
                return center
            return scale_entities(
                sketch, handles, center, plan['factor'],
                copy=bool(plan.get('copy')))
        (u0, v0), (u1, v1) = plan['box']
        box = (
            (float(u0) * meter, float(v0) * meter),
            (float(u1) * meter, float(v1) * meter),
        )
        return stretch_entities(
            sketch, handles, box, plan['dx'] * meter, plan['dy'] * meter)
    except SketchTransformError as exc:
        return Refusal(str(exc), HINT_PREVIEW)
    except (TypeError, ValueError) as exc:
        return Refusal(str(exc), HINT_PREVIEW)


def _center_handle(sketch, plan):
    name = str(plan.get('center_name') or '')
    if name in ('origin', 'sk.origin'):
        return sketch.origin
    if name and name in getattr(sketch, '_points', {}):
        return sketch._points[name]
    uv = plan.get('center')
    if uv is None:
        return Refusal(MSG_NO_CENTER, HINT_NO_CENTER)
    from kenforma.sketch import Point2D
    return Point2D(float(uv[0]), float(uv[1]))


def _match_handles(sketch, entities):
    handles = []
    for entity in entities:
        handle = _match_one(sketch, entity)
        if handle is None:
            return None
        handles.append(handle)
    return handles


def _match_one(sketch, entity):
    name = str(getattr(entity, 'write_name', '') or getattr(entity, 'name', '') or '')
    if isinstance(entity, OverlayPoint):
        if is_overlay_origin(entity) or name in ('origin', 'sk.origin'):
            return sketch.origin
        if name and name in sketch._points:
            return sketch._points[name]
        return _point_at(sketch, entity.uv)
    if isinstance(entity, OverlayLine):
        if name and name in sketch._lines:
            return sketch._lines[name]
        return None
    if not isinstance(entity, OverlayCircle):
        return None
    store = sketch._arcs if entity.kind == 'arc' else sketch._circles
    if name and name in store:
        return store[name]
    return None


def _point_at(sketch, uv):
    if uv is None:
        return None
    x, y = float(uv[0]), float(uv[1])
    for point in sketch._points.values():
        if math.hypot(point.x - x, point.y - y) < 1e-9:
            return point
    return None


def _throwaway(entities):
    sketch, cache, handles = Sketch(name='transform_preview'), {}, []
    missing = Refusal(
        'Those entities have no position this can transform yet.',
        'Run again (F5) so the overlay has live coordinates.')
    for entity in entities:
        handle = _one(sketch, cache, entity, missing)
        if isinstance(handle, Refusal):
            return handle
        handles.append(handle)
    return sketch, handles


def _pt(sketch, cache, uv):
    key = (round(float(uv[0]), 12), round(float(uv[1]), 12))
    if key not in cache:
        cache[key] = sketch.point(key[0] * meter, key[1] * meter)
    return cache[key]


def _one(sketch, cache, entity, missing):
    if isinstance(entity, OverlayPoint):
        return missing if entity.uv is None else _pt(sketch, cache, entity.uv)
    if isinstance(entity, OverlayLine):
        if entity.start_uv is None or entity.end_uv is None:
            return missing
        return sketch.line(
            _pt(sketch, cache, entity.start_uv),
            _pt(sketch, cache, entity.end_uv))
    if not isinstance(entity, OverlayCircle):
        return Refusal(MSG_EMPTY, HINT_EMPTY)
    if entity.center_uv is None or entity.radius is None:
        return missing
    center = _pt(sketch, cache, entity.center_uv)
    radius = float(entity.radius) * meter
    if entity.kind != 'arc':
        return sketch.circle(center, radius)
    if entity.start_angle is None or entity.sweep_angle is None:
        return missing
    return sketch.arc(
        center, radius,
        float(entity.start_angle) * radian,
        float(entity.sweep_angle) * radian)


def _entity_polyline(entity):
    if isinstance(entity, SketchLine):
        return (
            (float(entity.start.x), float(entity.start.y)),
            (float(entity.end.x), float(entity.end.y)),
        )
    if isinstance(entity, SketchArc):
        return tuple(arc_polyline(
            (float(entity.center.x), float(entity.center.y)),
            float(entity.radius),
            float(entity.start_angle),
            float(entity.sweep_angle)))
    if isinstance(entity, SketchCircle):
        cx, cy = float(entity.center.x), float(entity.center.y)
        radius = float(entity.radius)
        return tuple(
            (cx + radius * math.cos(2.0 * math.pi * k / 32),
             cy + radius * math.sin(2.0 * math.pi * k / 32))
            for k in range(33)
        )
    if isinstance(entity, SketchPoint):
        return ((float(entity.x), float(entity.y)),) * 2
    return ()


def nearest_center_name(entities, uv, *, tol=1e-6) -> str:
    """Name of the overlay point under ``uv``, or ``''``."""
    if uv is None:
        return ''
    best, dist = '', float(tol)
    for item in entities or ():
        if not isinstance(item, OverlayPoint) or item.uv is None:
            continue
        span = math.hypot(float(item.uv[0]) - uv[0], float(item.uv[1]) - uv[1])
        if span <= dist:
            if is_overlay_origin(item):
                best = 'sk.origin'
            else:
                best = item.write_name or item.name
            dist = span
    return best
