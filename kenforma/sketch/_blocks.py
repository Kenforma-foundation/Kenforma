"""
kenforma.sketch._blocks
=======================
Sketch blocks: named definitions and rigidly placed instances.

``sk.block([ents], name='B', insertion=(0*mm, 0*mm))`` registers a
definition. The entities stay in the sketch — they are the live
definition. ``sk.insert_block(blk, at=(x, y), angle=0, scale=1)``
copies them through a rigid placement (translation + rotation;
scale is fixed at insert).

Instance points carry a rigid lock (baseline distance plus
per-extra ``block_along`` / ``block_across`` in that frame) so an
instance is a rigid body: 3 DOF (x, y, angle). Scale is not a
free variable. A block with one distinct point (a lone point or
a circle centre) has 2 DOF — rotation is not a DOF. Two or more
points that all coincide are refused. Ellipse and polyline
entities are refused (their stored axes / vertices are not
solver state). Reading ``instance.entities`` does not re-apply
the insert pose. Call ``sync()`` after a definition edit.

``Sketch.to_dict`` writes ``block_format: 1`` only when a block
exists. A dump without that key is format 0 and loads unchanged.
A reader that sees ``block_format`` greater than 1 refuses.
"""

from __future__ import annotations

import math
import pint

from kenforma.sketch._base import ConstraintExpr
from kenforma.units import Q_, meter, radian


#: Written on :meth:`kenforma.sketch.Sketch.to_dict` only when the
#: dump carries a block definition or instance. Missing is format 0.
SKETCH_BLOCK_FORMAT = 1

MSG_EMPTY = 'sk.block() refuses an empty block.'
MSG_NAME = 'sk.block() requires a name.'
MSG_DUPLICATE = 'sk.block(name=...) duplicate name {name!r}.'
MSG_SCALE = 'sk.insert_block(scale=...) requires scale > 0.'
MSG_UNKNOWN = 'sk.insert_block() unknown block {name!r}.'
MSG_PAIRS = (
    'block instance entity count {got} does not match '
    'definition {need}.'
)
MSG_KIND = 'sk.block() does not accept ellipse or polyline entities.'
MSG_COINCIDENT = (
    'sk.block() needs two distinct points for a 3-DOF rigid body; '
    'these points coincide.'
)
MSG_FORMAT = (
    'this reader is block_format {reader}; '
    'the file requires block_format {needed}.'
)
MSG_FORMAT_INT = 'block_format {raw!r} is not an integer.'
MSG_ENTITY_FIELD = 'Sketch.from_dict: {kind} is missing {field!r}.'
MSG_ENTITY_NUMBER = (
    'Sketch.from_dict: {kind} {field!r} must be a finite number, '
    'got {value!r}.'
)
MSG_ENTITY_POINT = (
    'Sketch.from_dict: {kind} {field!r} must be a point name, '
    'got {value!r}.'
)


class BlockError(ValueError):
    """A block definition or insert was refused."""


class SketchBlock:
    """Named block definition. Entities are the live definition."""

    def __init__(self, name: str, entities, insertion_si):
        self._name = str(name)
        self._entities = list(entities)
        self._insertion_si = (float(insertion_si[0]), float(insertion_si[1]))
        self._instances: list[SketchBlockInstance] = []

    @property
    def name(self) -> str:
        return self._name

    @property
    def entities(self) -> list:
        return list(self._entities)

    @property
    def insertion_si(self) -> tuple:
        return self._insertion_si

    @property
    def instances(self) -> list:
        return list(self._instances)

    def sync(self) -> None:
        """Re-place every instance from the current definition."""
        for inst in self._instances:
            inst.sync()

    def to_dict(self) -> dict:
        ix, iy = self._insertion_si
        return {
            'name': self._name,
            'insertion_si': [ix, iy],
            'entities': [e.name for e in self._entities],
        }

    def __repr__(self) -> str:
        return (
            f"SketchBlock('{self._name}', "
            f"entities={len(self._entities)})"
        )


class SketchBlockInstance:
    """One rigid insert of a :class:`SketchBlock`."""

    def __init__(self, definition, entities, at_si, angle_rad, scale, pairs):
        self._definition = definition
        self._entities = list(entities)
        self._at_si = (float(at_si[0]), float(at_si[1]))
        self._angle_rad = float(angle_rad)
        self._scale = float(scale)
        self._pairs = list(pairs)
        self._rigid: list = []

    @property
    def definition(self) -> SketchBlock:
        return self._definition

    @property
    def name(self) -> str:
        return self._definition.name

    @property
    def entities(self) -> list:
        return list(self._entities)

    @property
    def at_si(self) -> tuple:
        return self._at_si

    @property
    def angle_rad(self) -> float:
        return self._angle_rad

    @property
    def scale(self) -> float:
        return self._scale

    def sync(self) -> None:
        """Write current definition geometry through the live pose.

        Recovers translation and rotation from the instance points so
        a solved or dragged placement is kept. The stored insert pose
        is only the fallback when no point pair is available.
        """
        at_si, angle_rad = _recover_pose(
            self._definition.insertion_si,
            self._scale,
            self._pairs,
            self._at_si,
            self._angle_rad,
        )
        self._at_si = at_si
        self._angle_rad = angle_rad
        place = _placement(
            self._definition.insertion_si, self._at_si,
            self._angle_rad, self._scale,
        )
        factor = self._scale
        for src, dst in self._pairs:
            _apply_pair(src, dst, place, factor)
        _refresh_rigid(self)

    def to_dict(self) -> dict:
        ax, ay = self._at_si
        return {
            'block': self._definition.name,
            'at_si': [ax, ay],
            'angle_rad': self._angle_rad,
            'scale': self._scale,
            'entities': [e.name for e in self._entities],
        }

    def __repr__(self) -> str:
        return (
            f"SketchBlockInstance('{self._definition.name}', "
            f"entities={len(self._entities)})"
        )


def require_block_format(payload) -> None:
    """Refuse a dump newer than :data:`SKETCH_BLOCK_FORMAT`."""
    raw = payload.get('block_format')
    if raw is None:
        return
    try:
        needed = int(raw)
    except (TypeError, ValueError) as exc:
        raise BlockError(MSG_FORMAT_INT.format(raw=raw)) from exc
    if needed > SKETCH_BLOCK_FORMAT:
        raise BlockError(MSG_FORMAT.format(
            reader=SKETCH_BLOCK_FORMAT, needed=needed,
        ))


def define_block(sketch, entities, name, insertion=None) -> SketchBlock:
    """Register a named block definition on ``sketch``."""
    ents = _entity_list(entities)
    if not ents:
        raise BlockError(MSG_EMPTY)
    if name is None or str(name).strip() == '':
        raise BlockError(MSG_NAME)
    name = str(name)
    _refuse_unsupported_kinds(ents)
    blocks = _block_store(sketch)
    if name in blocks:
        raise BlockError(MSG_DUPLICATE.format(name=name))
    ents = _with_points(ents)
    _refuse_coincident_points(ents)
    if insertion is None:
        zero = Q_(0.0, sketch._units.length)
        insertion = (zero, zero)
    ix, iy = _xy_si(insertion, what='insertion')
    block = SketchBlock(name, ents, (ix, iy))
    blocks[name] = block
    return block


def insert_block(
    sketch, block, at, angle=0, scale=1,
) -> SketchBlockInstance:
    """Place one rigid instance of ``block`` on ``sketch``."""
    definition = _resolve_block(sketch, block)
    _refuse_unsupported_kinds(definition.entities)
    _refuse_coincident_points(definition.entities)
    factor = _require_scale(scale)
    at_si = _xy_si(at, what='at')
    angle_rad = _angle_rad(angle)
    place = _placement(definition.insertion_si, at_si, angle_rad, factor)
    created, pairs = _copy_definition(sketch, definition, place, factor)
    instance = SketchBlockInstance(
        definition, created, at_si, angle_rad, factor, pairs,
    )
    _lock_rigid(sketch, instance)
    definition._instances.append(instance)
    _instance_store(sketch).append(instance)
    return instance


def dump_blocks(sketch) -> dict:
    """Extra ``to_dict`` keys. Empty when the sketch has no blocks."""
    blocks = list((getattr(sketch, '_blocks', None) or {}).values())
    instances = list(getattr(sketch, '_block_instances', None) or ())
    if not blocks and not instances:
        return {}
    return {
        'block_format': SKETCH_BLOCK_FORMAT,
        'blocks': [block.to_dict() for block in blocks],
        'block_instances': [inst.to_dict() for inst in instances],
    }


def restore_blocks(sketch, payload) -> None:
    """Attach definitions and instances from a ``to_dict`` dump."""
    require_block_format(payload)
    by_name = {e.name: e for e in sketch._entities}
    by_name['origin'] = sketch.origin
    by_name['sk.origin'] = sketch.origin
    store = _block_store(sketch)
    for rec in payload.get('blocks') or ():
        if not isinstance(rec, dict):
            continue
        name = rec.get('name')
        if not name:
            continue
        ents = [_need_entity(by_name, item) for item in rec.get('entities') or ()]
        _refuse_unsupported_kinds(ents)
        insertion = rec.get('insertion_si') or (0.0, 0.0)
        block = SketchBlock(str(name), ents, insertion)
        store[block.name] = block
    for rec in payload.get('block_instances') or ():
        if not isinstance(rec, dict):
            continue
        definition = store.get(rec.get('block'))
        if definition is None:
            raise BlockError(MSG_UNKNOWN.format(name=rec.get('block')))
        ents = [_need_entity(by_name, item) for item in rec.get('entities') or ()]
        pairs = _pairs_from_names(definition.entities, ents)
        instance = SketchBlockInstance(
            definition, ents,
            rec.get('at_si') or (0.0, 0.0),
            float(rec.get('angle_rad') or 0.0),
            float(rec.get('scale') or 1.0),
            pairs,
        )
        _lock_rigid(sketch, instance)
        definition._instances.append(instance)
        _instance_store(sketch).append(instance)


def sketch_from_dict(payload, *, units=None, registry=None, root=None):
    """Rebuild a :class:`Sketch` from :meth:`Sketch.to_dict`.

    Geometry, block tables, and pictures. User constraints are
    not restored (``to_dict`` stores ``n_constraints``, not the
    expressions). Unknown planes, newer ``min_reader`` or
    ``block_format``, and unknown entity kinds are refused.
    """
    from kenforma.color import ColorRegistry
    from kenforma.sketch._base import SketchPlane
    from kenforma.sketch._entities_picture import (
        MSG_PLANE, require_sketch_min_reader,
    )
    from kenforma.sketch._sketch import Sketch
    from kenforma.units import UnitSystem

    if not isinstance(payload, dict):
        raise TypeError('Sketch.from_dict requires a dict.')
    require_sketch_min_reader(payload)
    require_block_format(payload)

    plane_value = payload.get('plane', 'XY')
    try:
        plane = SketchPlane(plane_value)
    except ValueError:
        raise ValueError(MSG_PLANE.format(plane=plane_value)) from None
    sketch = Sketch(
        plane=plane,
        units=units or UnitSystem(),
        registry=registry or ColorRegistry(),
        name=str(payload.get('name') or 'sketch'),
    )
    _load_entities(sketch, payload.get('entities') or (), root=root)
    restore_blocks(sketch, payload)
    from kenforma.sketch._close_to_model import restore_close_to_model
    restore_close_to_model(sketch, payload)
    from kenforma.assembly.external import load_sketch_external_references
    load_sketch_external_references(sketch, payload)
    return sketch


def _block_store(sketch) -> dict:
    store = getattr(sketch, '_blocks', None)
    if store is None:
        store = {}
        sketch._blocks = store
    return store


def _instance_store(sketch) -> list:
    store = getattr(sketch, '_block_instances', None)
    if store is None:
        store = []
        sketch._block_instances = store
    return store


def _resolve_block(sketch, block) -> SketchBlock:
    store = _block_store(sketch)
    if isinstance(block, SketchBlock):
        found = store.get(block.name)
        if found is block:
            return found
        raise BlockError(MSG_UNKNOWN.format(name=block.name))
    name = getattr(block, 'name', block)
    found = store.get(name)
    if found is None:
        raise BlockError(MSG_UNKNOWN.format(name=name))
    return found


def _require_scale(scale) -> float:
    if isinstance(scale, bool) or not isinstance(scale, (int, float)):
        if isinstance(scale, pint.Quantity):
            raise BlockError(MSG_SCALE)
        raise TypeError(
            'sk.insert_block(scale=...) requires a number > 0, '
            f'got {type(scale).__name__}.'
        )
    value = float(scale)
    if not math.isfinite(value) or value <= 0.0:
        raise BlockError(MSG_SCALE)
    return value


def _xy_si(value, *, what: str) -> tuple:
    if not isinstance(value, (tuple, list)) or len(value) != 2:
        raise TypeError(
            f'{what}= is a (x, y) pair of length Quantities '
            f'(e.g. {what}=(0 * mm, 0 * mm))'
        )
    out = []
    for name, item in (('x', value[0]), ('y', value[1])):
        if not isinstance(item, pint.Quantity):
            raise TypeError(
                f'{what}= {name} requires a length Quantity '
                f'(e.g. 0 * mm), got {type(item).__name__}.'
            )
        try:
            ok = item.check('[length]')
        except (pint.DimensionalityError, ValueError):
            ok = False
        if not ok:
            raise TypeError(
                f'{what}= {name} requires a length Quantity '
                f'(e.g. 0 * mm), got {item.dimensionality}.'
            )
        out.append(float(item.to(meter).magnitude))
    return (out[0], out[1])


def _angle_rad(angle) -> float:
    if angle is None:
        return 0.0
    if isinstance(angle, pint.Quantity):
        try:
            return float(angle.to(radian).magnitude)
        except (pint.DimensionalityError, ValueError) as exc:
            raise TypeError(
                'angle requires an angle Quantity '
                '(e.g. 0 * degree) or a number of degrees.'
            ) from exc
    if isinstance(angle, bool) or not isinstance(angle, (int, float)):
        raise TypeError(
            'angle requires an angle Quantity '
            f'(e.g. 0 * degree) or a number of degrees, got '
            f'{type(angle).__name__}.'
        )
    return math.radians(float(angle))


def _placement(insertion_si, at_si, angle_rad, scale):
    ix, iy = insertion_si
    ax, ay = at_si
    cos_t = math.cos(angle_rad)
    sin_t = math.sin(angle_rad)

    def place(x, y):
        vx = (float(x) - ix) * scale
        vy = (float(y) - iy) * scale
        return (
            ax + vx * cos_t - vy * sin_t,
            ay + vx * sin_t + vy * cos_t,
        )

    return place


def _entity_list(entities) -> list:
    if entities is None:
        return []
    if isinstance(entities, (str, bytes)):
        raise TypeError(
            'sk.block() takes a sequence of sketch entities, '
            f'got {type(entities).__name__}.'
        )
    try:
        items = list(entities)
    except TypeError as exc:
        raise TypeError(
            'sk.block() takes a sequence of sketch entities, '
            f'got {type(entities).__name__}.'
        ) from exc
    return [item for item in items if item is not None]


def _geom(entity):
    underlying = getattr(entity, 'underlying', None)
    if underlying is not None:
        return underlying
    return entity


def _with_points(entities) -> list:
    from kenforma.sketch._entities_curve import (
        SketchCircle, SketchEllipse,
    )
    from kenforma.sketch._entities_geom import SketchArc, SketchLine, SketchPoint

    found = []
    seen = set()

    def add(item):
        if item is None or id(item) in seen:
            return
        seen.add(id(item))
        found.append(item)

    for entity in entities:
        geom = _geom(entity)
        if isinstance(geom, SketchPoint):
            add(geom)
        elif isinstance(geom, SketchLine):
            add(geom.start)
            add(geom.end)
        elif isinstance(geom, (SketchCircle, SketchArc, SketchEllipse)):
            add(geom.center)
            if isinstance(geom, SketchArc) and getattr(geom, 'ends_authored', False):
                add(geom.start)
                add(geom.end)
        add(entity)
    return found


def _copy_definition(sketch, definition, place, factor):
    from kenforma.sketch._entities_curve import (
        SketchCircle, SketchConstruction, SketchEllipse, SketchPolyline,
    )
    from kenforma.sketch._entities_geom import SketchArc, SketchLine, SketchPoint

    point_map = {}
    pairs = []
    created = []

    def image_point(point):
        if point in point_map:
            return point_map[point]
        x, y = place(point.x, point.y)
        image = sketch.point(Q_(x, meter), Q_(y, meter))
        point_map[point] = image
        pairs.append((point, image))
        return image

    for entity in definition.entities:
        geom = _geom(entity)
        if isinstance(geom, SketchPoint):
            copy = image_point(geom)
        elif isinstance(geom, SketchLine):
            copy = sketch.line(image_point(geom.start), image_point(geom.end))
            pairs.append((geom, copy))
        elif isinstance(geom, SketchCircle):
            copy = sketch.circle(
                image_point(geom.center),
                Q_(float(geom.radius) * factor, meter),
            )
            pairs.append((geom, copy))
        elif isinstance(geom, SketchArc):
            copy = _copy_arc(sketch, geom, factor, image_point)
            pairs.append((geom, copy))
        elif isinstance(geom, (SketchEllipse, SketchPolyline)):
            raise BlockError(MSG_KIND)
        else:
            continue
        if isinstance(entity, SketchConstruction):
            copy = sketch.construction(copy)
        created.append(copy)
    return created, pairs


def _lock_rigid(sketch, instance: SketchBlockInstance) -> None:
    """Orientation-preserving rigid lock that leaves 3 DOF.

    Baseline distance(P0, P1) plus per-extra ``block_along`` /
    ``block_across`` in that frame: ``1 + 2*(N-2) = 2N-3``. The
    signed across residual blocks a mirror flip and stays full rank
    when an extra point is collinear with the baseline.
    """
    from kenforma.sketch._entities_curve import SketchCircle
    from kenforma.sketch._entities_geom import SketchArc

    points = _instance_points(instance)
    instance._rigid = []
    baseline = _pick_baseline(points)
    if baseline is not None:
        p0, p1 = baseline
        instance._rigid.append(_drive_distance(sketch, p0, p1))
        for extra in points:
            if extra is p0 or extra is p1:
                continue
            instance._rigid.append(_drive_along(sketch, p0, p1, extra))
            instance._rigid.append(_drive_across(sketch, p0, p1, extra))
    for _src, dst in instance._pairs:
        geom = _geom(dst)
        if isinstance(geom, (SketchCircle, SketchArc)):
            instance._rigid.append(_drive_radius(sketch, geom, geom.radius))


def _drive_distance(sketch, a, b):
    length = Q_(a.distance_to(b), meter)
    expr = sketch.distance(a, b) == length
    sketch.constrain(expr)
    return expr


def _drive_radius(sketch, entity, radius_si):
    target = Q_(float(radius_si), meter)
    expr = sketch.radius(entity) == target
    sketch.constrain(expr)
    return expr


def _drive_along(sketch, origin, axis, point):
    expr = ConstraintExpr(
        kind='block_along',
        lhs=point,
        rhs=origin,
        params={'axis': axis, 'target': _along_target(origin, axis, point)},
    )
    sketch.constrain(expr)
    return expr


def _drive_across(sketch, origin, axis, point):
    expr = ConstraintExpr(
        kind='block_across',
        lhs=point,
        rhs=origin,
        params={'axis': axis, 'target': _across_target(origin, axis, point)},
    )
    sketch.constrain(expr)
    return expr


def _along_target(origin, axis, point) -> float:
    return (
        (float(point.x) - float(origin.x)) * (float(axis.x) - float(origin.x))
        + (float(point.y) - float(origin.y)) * (float(axis.y) - float(origin.y))
    )


def _across_target(origin, axis, point) -> float:
    return (
        (float(point.x) - float(origin.x)) * (float(axis.y) - float(origin.y))
        - (float(point.y) - float(origin.y)) * (float(axis.x) - float(origin.x))
    )


def _refresh_rigid(instance: SketchBlockInstance) -> None:
    from kenforma.sketch._entities_curve import SketchCircle
    from kenforma.sketch._entities_geom import SketchArc, SketchPoint

    for expr in instance._rigid:
        kind = getattr(expr, 'kind', None)
        if kind == 'distance':
            a, b = expr.lhs, expr.rhs
            if isinstance(a, SketchPoint) and isinstance(b, SketchPoint):
                value = Q_(a.distance_to(b), meter)
                expr.value = value
        elif kind == 'radius':
            entity = expr.lhs
            if isinstance(entity, (SketchCircle, SketchArc)):
                value = Q_(float(entity.radius), meter)
                expr.value = value
                expr.rhs = value
        elif kind in ('block_along', 'block_across'):
            origin = expr.rhs
            axis = expr.params.get('axis')
            point = expr.lhs
            if axis is None:
                continue
            if kind == 'block_along':
                expr.params['target'] = _along_target(origin, axis, point)
            else:
                expr.params['target'] = _across_target(origin, axis, point)


def _apply_pair(src, dst, place, factor) -> None:
    from kenforma.sketch._entities_curve import SketchCircle
    from kenforma.sketch._entities_geom import SketchArc, SketchPoint

    if isinstance(src, SketchPoint) and isinstance(dst, SketchPoint):
        x, y = place(src.x, src.y)
        dst._x_si = x
        dst._y_si = y
        return
    if isinstance(src, SketchCircle) and isinstance(dst, SketchCircle):
        dst._radius_si = float(src.radius) * factor
        return
    if isinstance(src, SketchArc) and isinstance(dst, SketchArc):
        dst._radius_si = float(src.radius) * factor
        if getattr(dst, 'ends_authored', False):
            dst._sync_angles_from_points()
        else:
            ox, oy = place(0.0, 0.0)
            ux, uy = place(1.0, 0.0)
            rot = math.atan2(uy - oy, ux - ox)
            dst._start_rad = float(src.start_angle) + rot
            dst._sweep_rad = float(src.sweep_angle)
            dst._refresh_derived_ends()
        return


def _pair_coordinates(src, dst):
    """Corresponding (x, y) pairs used to recover the live instance pose."""
    from kenforma.sketch._entities_geom import SketchArc, SketchPoint

    out = []
    if isinstance(src, SketchPoint) and isinstance(dst, SketchPoint):
        out.append(((float(src.x), float(src.y)), (float(dst.x), float(dst.y))))
    s, d = _geom(src), _geom(dst)
    if isinstance(s, SketchArc) and isinstance(d, SketchArc):
        out.append((
            (float(s.start.x), float(s.start.y)),
            (float(d.start.x), float(d.start.y)),
        ))
        out.append((
            (float(s.end.x), float(s.end.y)),
            (float(d.end.x), float(d.end.y)),
        ))
    return out


def _recover_pose(insertion_si, scale, pairs, fallback_at, fallback_angle):
    """Translation and rotation from live instance / definition points."""
    src_pts = []
    dst_pts = []
    for src, dst in pairs:
        for sxy, dxy in _pair_coordinates(src, dst):
            src_pts.append(sxy)
            dst_pts.append(dxy)
    if len(src_pts) >= 2:
        i0, i1 = _longest_pair_indices(src_pts)
        dsrc = (src_pts[i1][0] - src_pts[i0][0], src_pts[i1][1] - src_pts[i0][1])
        ddst = (dst_pts[i1][0] - dst_pts[i0][0], dst_pts[i1][1] - dst_pts[i0][1])
        if dsrc[0] ** 2 + dsrc[1] ** 2 < 1e-24:
            return fallback_at, fallback_angle
        angle = math.atan2(ddst[1], ddst[0]) - math.atan2(dsrc[1], dsrc[0])
        ix, iy = insertion_si
        sx, sy = src_pts[i0]
        dx, dy = dst_pts[i0]
        vx = (sx - ix) * scale
        vy = (sy - iy) * scale
        cos_t = math.cos(angle)
        sin_t = math.sin(angle)
        at = (
            dx - (vx * cos_t - vy * sin_t),
            dy - (vx * sin_t + vy * cos_t),
        )
        return at, angle
    if len(src_pts) == 1:
        ix, iy = insertion_si
        sx, sy = src_pts[0]
        dx, dy = dst_pts[0]
        vx = (sx - ix) * scale
        vy = (sy - iy) * scale
        cos_t = math.cos(fallback_angle)
        sin_t = math.sin(fallback_angle)
        at = (
            dx - (vx * cos_t - vy * sin_t),
            dy - (vx * sin_t + vy * cos_t),
        )
        return at, fallback_angle
    return fallback_at, fallback_angle


def _longest_pair_indices(points):
    best = (0, 1)
    best_d2 = -1.0
    for i in range(len(points)):
        for j in range(i + 1, len(points)):
            dx = points[j][0] - points[i][0]
            dy = points[j][1] - points[i][1]
            d2 = dx * dx + dy * dy
            if d2 > best_d2:
                best_d2 = d2
                best = (i, j)
    return best


def _pick_baseline(points):
    if len(points) < 2:
        return None
    best = None
    best_d2 = 0.0
    for i, a in enumerate(points):
        for b in points[i + 1:]:
            dx = float(a.x) - float(b.x)
            dy = float(a.y) - float(b.y)
            d2 = dx * dx + dy * dy
            if d2 > best_d2:
                best_d2 = d2
                best = (a, b)
    if best is None or best_d2 < 1e-24:
        return None
    return best


def _instance_points(instance: SketchBlockInstance) -> list:
    from kenforma.sketch._entities_curve import SketchCircle
    from kenforma.sketch._entities_geom import SketchArc, SketchLine, SketchPoint

    points = []
    seen = set()

    def add(item):
        geom = _geom(item)
        if not isinstance(geom, SketchPoint) or id(geom) in seen:
            return
        seen.add(id(geom))
        points.append(geom)

    def add_entity(item):
        geom = _geom(item)
        if isinstance(geom, SketchPoint):
            add(geom)
        elif isinstance(geom, SketchLine):
            add(geom.start)
            add(geom.end)
        elif isinstance(geom, (SketchCircle, SketchArc)):
            add(geom.center)
            if isinstance(geom, SketchArc):
                add(geom.start)
                add(geom.end)

    for _src, dst in instance._pairs:
        add_entity(dst)
    for entity in instance._entities:
        add_entity(entity)
    return points


def _copy_arc(sketch, geom, factor, image_point):
    center = image_point(geom.center)
    start = image_point(geom.start)
    end = image_point(geom.end)
    return _add_authored_arc(
        sketch,
        center,
        Q_(float(geom.radius) * factor, meter),
        Q_(float(geom.start_angle), radian),
        Q_(float(geom.sweep_angle), radian),
        start,
        end,
    )


def _add_authored_arc(
    sketch, center, radius, start_angle, sweep_angle, start, end, name=None,
):
    from kenforma.sketch._entities_geom import SketchArc

    name = name or sketch._auto_name('A', sketch._arcs)
    if name in sketch._arcs:
        raise ValueError(f"Arc '{name}' already exists in sketch")
    if not isinstance(radius, pint.Quantity):
        radius = Q_(float(radius), meter)
    if not isinstance(start_angle, pint.Quantity):
        start_angle = Q_(float(start_angle), radian)
    if not isinstance(sweep_angle, pint.Quantity):
        sweep_angle = Q_(float(sweep_angle), radian)
    arc = SketchArc(
        center, radius, start_angle, sweep_angle,
        name=name, registry=sketch._registry, units=sketch._units,
        start=start, end=end,
    )
    sketch._arcs[name] = arc
    sketch._entities.append(arc)
    return arc


def _refuse_unsupported_kinds(entities) -> None:
    from kenforma.sketch._entities_curve import SketchEllipse, SketchPolyline

    for entity in entities:
        geom = _geom(entity)
        if isinstance(geom, (SketchEllipse, SketchPolyline)):
            raise BlockError(MSG_KIND)


def _refuse_coincident_points(entities) -> None:
    from kenforma.sketch._entities_geom import SketchPoint

    points = []
    seen = set()
    for entity in entities:
        geom = _geom(entity)
        if isinstance(geom, SketchPoint) and id(geom) not in seen:
            seen.add(id(geom))
            points.append(geom)
    if len(points) < 2:
        return
    distinct = []
    for point in points:
        xy = (round(float(point.x), 12), round(float(point.y), 12))
        if xy not in distinct:
            distinct.append(xy)
    if len(distinct) < 2:
        raise BlockError(MSG_COINCIDENT)


def _need_entity(by_name, name):
    entity = by_name.get(name)
    if entity is None:
        raise BlockError(MSG_UNKNOWN.format(name=name))
    return entity


def _pairs_from_names(definition_entities, instance_entities):
    if len(definition_entities) != len(instance_entities):
        raise BlockError(MSG_PAIRS.format(
            got=len(instance_entities), need=len(definition_entities),
        ))
    return list(zip(definition_entities, instance_entities))


def _load_entities(sketch, records, *, root=None) -> None:
    from kenforma.sketch._entities_picture import MSG_FROM_DICT, SketchPicture

    points = {'origin': sketch.origin, 'sk.origin': sketch.origin}
    pending = []
    for rec in records:
        if not isinstance(rec, dict):
            raise ValueError(MSG_FROM_DICT.format(kind=type(rec).__name__))
        kind = rec.get('type')
        if kind == 'point':
            pt = sketch.point(
                Q_(float(rec.get('x_si', 0.0)), meter),
                Q_(float(rec.get('y_si', 0.0)), meter),
                name=rec.get('name'),
            )
            points[pt.name] = pt
            continue
        pending.append(rec)

    for rec in pending:
        kind = rec.get('type')
        name = rec.get('name')
        if kind == 'line':
            sketch.line(
                _need_point(sketch, points, rec.get('start')),
                _need_point(sketch, points, rec.get('end')),
                name=name,
            )
        elif kind == 'circle':
            sketch.circle(
                _need_point(sketch, points, rec.get('center')),
                Q_(float(rec.get('radius_si', 0.0)), meter),
                name=name,
            )
        elif kind == 'arc':
            center = _need_point(sketch, points, rec.get('center'))
            radius = Q_(float(rec.get('radius_si', 0.0)), meter)
            start_name = rec.get('start')
            end_name = rec.get('end')
            if start_name and end_name:
                _add_authored_arc(
                    sketch,
                    center,
                    radius,
                    float(rec.get('start_rad', 0.0)),
                    float(rec.get('sweep_rad', 0.0)),
                    _need_point(sketch, points, start_name),
                    _need_point(sketch, points, end_name),
                    name=name,
                )
            else:
                sketch.arc(
                    center,
                    radius,
                    float(rec.get('start_rad', 0.0)),
                    float(rec.get('sweep_rad', 0.0)),
                    name=name,
                )
        elif kind == 'ellipse':
            sketch.ellipse(
                _need_point(sketch, points, rec.get('center')),
                Q_(float(rec.get('semi_major', 0.0)), meter),
                Q_(float(rec.get('semi_minor', 0.0)), meter),
                math.degrees(float(rec.get('angle_rad', 0.0))),
                name=name,
            )
        elif kind == 'polyline':
            pts = rec.get('points') or ()
            sketch.polyline(
                [(Q_(float(x), meter), Q_(float(y), meter)) for x, y in pts],
                name=name,
                closed=rec.get('closed', True),
            )
        elif kind == 'construction':
            inner = rec.get('underlying') or {}
            target = None
            inner_name = inner.get('name')
            if inner_name:
                target = sketch.get_entity(inner_name)
            if target is not None:
                sketch.construction(target, name=name)
        elif kind == 'conic':
            start = _require_saved_point_name(rec, 'start', kind='conic')
            end = _require_saved_point_name(rec, 'end', kind='conic')
            apex = _require_saved_point_name(rec, 'apex', kind='conic')
            rho = _require_saved_number(rec, 'rho', kind='conic')
            sketch.conic(
                _need_point(sketch, points, start),
                _need_point(sketch, points, end),
                _need_point(sketch, points, apex),
                rho=rho,
                name=name,
            )
        elif kind == 'parabola':
            focus = _require_saved_point_name(rec, 'focus', kind='parabola')
            vertex = _require_saved_point_name(rec, 'vertex', kind='parabola')
            start = _require_saved_point_name(rec, 'start', kind='parabola')
            end = _require_saved_point_name(rec, 'end', kind='parabola')
            sketch.parabola(
                _need_point(sketch, points, focus),
                _need_point(sketch, points, vertex),
                _need_point(sketch, points, start),
                _need_point(sketch, points, end),
                name=name,
            )
        elif kind == 'infinite_line':
            direction = rec.get('dir_si') or (0.0, 0.0)
            sketch.infinite_line(
                _need_point(sketch, points, rec.get('point')),
                (Q_(float(direction[0]), meter),
                 Q_(float(direction[1]), meter)),
                name=name,
            )
        elif kind == 'picture':
            entity = SketchPicture.from_dict(
                rec, sketch._registry, sketch._units, root=root,
            )
            if entity.name in sketch._pictures:
                raise ValueError(
                    f"Picture '{entity.name}' already exists in sketch"
                )
            sketch._pictures[entity.name] = entity
            sketch._entities.append(entity)
        else:
            raise ValueError(MSG_FROM_DICT.format(
                kind=kind if kind is not None else 'entity',
            ))


def _need_point(sketch, points, name):
    if name in ('origin', 'sk.origin'):
        return sketch.origin
    point = points.get(name)
    if point is None:
        raise BlockError(MSG_UNKNOWN.format(name=name))
    return point


def _require_saved_number(rec, field, *, kind) -> float:
    """A required finite number from a ``to_dict`` record. No default."""
    if field not in rec:
        raise ValueError(MSG_ENTITY_FIELD.format(kind=kind, field=field))
    value = rec[field]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(MSG_ENTITY_NUMBER.format(
            kind=kind, field=field, value=value,
        ))
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(MSG_ENTITY_NUMBER.format(
            kind=kind, field=field, value=value,
        ))
    return number


def _require_saved_point_name(rec, field, *, kind) -> str:
    """A required point-name string from a ``to_dict`` record. No default."""
    if field not in rec:
        raise ValueError(MSG_ENTITY_FIELD.format(kind=kind, field=field))
    value = rec[field]
    if not isinstance(value, str) or value == '':
        raise ValueError(MSG_ENTITY_POINT.format(
            kind=kind, field=field, value=value,
        ))
    return value
