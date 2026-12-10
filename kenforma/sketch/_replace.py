"""
kenforma.sketch._replace
========================
Replace a sketch entity and keep downstream references.

``sk.replace_entity(old, new)`` remaps constraints, construction
wrappers, block tables, and start / end / centre slots from ``old``
to ``new``, then removes ``old``. The sketch origin cannot be
replaced. ``old`` and ``new`` must be the same kind after
unwrapping construction. An unresolved relation operand (#3493)
may be repaired by a real entity of the kind each mentioning
constraint expects for that slot.

``Sketch.to_dict`` writes ``replace_format: 1`` and the op list
only when a replacement exists. A dump without those keys is
format 0 and loads unchanged. A reader that sees
``replace_format`` greater than 1 refuses. A dump that carries
``replacements`` requires a real integer
``1 <= replace_format <= 1``; malformed records raise.
A chain (AB → AB2 → AB3) is valid when the last name is on
the sketch; a cycle or a dangling chain end is refused.
"""

from __future__ import annotations

import math

from kenforma.sketch._base import SketchEntity
from kenforma.sketch._entities_curve import (
    SketchCircle, SketchConstruction, SketchCurve, SketchEllipse,
    SketchPolyline,
)
from kenforma.sketch._entities_geom import SketchArc, SketchLine, SketchPoint
from kenforma.sketch._entities_text import SketchText
from kenforma.sketch._fates import ConstraintFate, mentions, substitute
from kenforma.sketch._trim import POINT_MATCH_M
from kenforma.sketch._unresolved import is_unresolved_operand


#: Written on :meth:`kenforma.sketch.Sketch.to_dict` only when the
#: dump carries a replace-entity op. Missing is format 0.
SKETCH_REPLACE_FORMAT = 1

MSG_TYPE = 'sk.replace_entity() old and new must be sketch entities.'
MSG_SAME = 'sk.replace_entity(old, new) needs two distinct entities.'
MSG_MISSING_OLD = 'sk.replace_entity() old entity is not on this sketch.'
MSG_MISSING_NEW = 'sk.replace_entity() new entity is not on this sketch.'
MSG_KIND = 'sk.replace_entity() old and new must be the same kind.'
MSG_ORIGIN = 'sk.replace_entity() cannot replace the sketch origin.'
MSG_ORIGIN_NEW = (
    'sk.replace_entity() cannot replace an entity with the sketch origin.'
)
MSG_FORMAT = (
    'this reader is replace_format {reader}; '
    'the file requires replace_format {needed}.'
)
MSG_FORMAT_INT = 'replace_format {raw!r} is not an integer.'
MSG_FORMAT_REQUIRED = 'replacements requires replace_format.'
MSG_RECORD = 'replacements record is malformed.'
MSG_ALIAS_NEW = (
    'replacements names a new entity that is not on this sketch.'
)
MSG_ALIAS_CYCLE = 'replacements chain contains a cycle.'
MSG_DEGENERATE = (
    'sk.replace_entity() would produce a zero-length line or arc.'
)
MSG_OFF_CIRCLE = (
    'sk.replace_entity() would move an arc end off its circle.'
)
MSG_WRAPS = (
    'sk.replace_entity() cannot replace an entity with a wrapper of itself.'
)

_CHILD_ATTRS = ('_start', '_end', '_center', '_entity')
_KIND_TYPES = (
    (SketchPoint, 'point'),
    (SketchLine, 'line'),
    (SketchArc, 'arc'),
    (SketchCircle, 'circle'),
    (SketchEllipse, 'ellipse'),
    (SketchPolyline, 'polyline'),
    (SketchCurve, 'curve'),
    (SketchText, 'text'),
    (SketchConstruction, 'construction'),
)

_SAME_KIND = frozenset({
    'parallel', 'perpendicular', 'collinear', 'equal', 'coincident',
    'tangent', 'concentric',
})
_KIND_BY_CONSTRAINT = {
    'horizontal': 'line',
    'vertical': 'line',
    'length': 'line',
    'parallel': 'line',
    'perpendicular': 'line',
    'collinear': 'line',
    'angle': 'line',
    'length_ratio': 'line',
    'length_difference': 'line',
    'equal_angle': 'line',
    'coincident': 'point',
    'fixed_point': 'point',
    'horizontally_symmetric': 'point',
    'vertically_symmetric': 'point',
    'above': 'point',
    'left_of': 'point',
    'arc_length': 'arc',
    'start_angle': 'arc',
    'sweep_angle': 'arc',
}
_ARC_OR_CIRCLE = frozenset({'radius', 'concentric'})
_SLOT_KIND = {
    'midpoint': {'lhs': 'point', 'rhs': 'line'},
    'on_curve': {'lhs': 'point'},
    'equal_point_line_distance': {
        'lhs': 'point', 'rhs': 'line',
        'point_b': 'point', 'line_b': 'line',
    },
    'symmetric': {'about': 'line'},
}


class ReplaceError(ValueError):
    """A replace that cannot be planned or applied."""


def require_replace_format(payload) -> None:
    """Refuse a dump newer than :data:`SKETCH_REPLACE_FORMAT`.

    ``replacements`` requires a real integer
    ``1 <= replace_format <= SKETCH_REPLACE_FORMAT``. Missing
    ``replace_format`` without ``replacements`` is format 0.
    """
    if not isinstance(payload, dict):
        return
    raw = payload.get('replace_format')
    has_replacements = bool(payload.get('replacements'))
    if raw is None:
        if has_replacements:
            raise ReplaceError(MSG_FORMAT_REQUIRED)
        return
    if not isinstance(raw, int) or isinstance(raw, bool):
        raise ReplaceError(MSG_FORMAT_INT.format(raw=raw))
    if has_replacements and not 1 <= raw <= SKETCH_REPLACE_FORMAT:
        raise ReplaceError(MSG_FORMAT.format(
            reader=SKETCH_REPLACE_FORMAT, needed=raw,
        ))
    if raw > SKETCH_REPLACE_FORMAT:
        raise ReplaceError(MSG_FORMAT.format(
            reader=SKETCH_REPLACE_FORMAT, needed=raw,
        ))


def dump_replacements(sketch) -> dict:
    """Extra ``to_dict`` keys. Empty when the sketch has no replacements."""
    ops = list(getattr(sketch, '_replace_ops', None) or ())
    if not ops:
        return {}
    return {
        'replace_format': SKETCH_REPLACE_FORMAT,
        'replacements': [dict(op) for op in ops],
    }


def restore_replacements(sketch, payload) -> None:
    """Attach the op list from a ``to_dict`` dump. Geometry is already loaded."""
    if not isinstance(payload, dict):
        raise ReplaceError(MSG_RECORD)
    require_replace_format(payload)
    raw_ops = payload.get('replacements')
    if raw_ops is None:
        sketch._replace_ops = []
        return
    if not isinstance(raw_ops, (list, tuple)):
        raise ReplaceError(MSG_RECORD)
    ops = []
    for rec in raw_ops:
        if not isinstance(rec, dict):
            raise ReplaceError(MSG_RECORD)
        old = rec.get('old')
        new = rec.get('new')
        if not isinstance(old, str) or not old:
            raise ReplaceError(MSG_RECORD)
        if not isinstance(new, str) or not new:
            raise ReplaceError(MSG_RECORD)
        ops.append({'old': old, 'new': new})
    for op in ops:
        _require_chain_end(sketch, ops, op['new'])
    sketch._replace_ops = ops


def _require_chain_end(sketch, ops, start: str) -> None:
    """Walk ``start`` through ``ops`` until a store hit.

    Intermediate names may be gone (AB → AB2 → AB3). Refuse when
    the walk loops or ends on a name that is not on the sketch.
    """
    current = start
    seen: set[str] = set()
    while _store_lookup(sketch, current) is None:
        if current in seen:
            raise ReplaceError(MSG_ALIAS_CYCLE)
        seen.add(current)
        nxt = None
        for op in ops:
            if op['old'] == current:
                nxt = op['new']
                break
        if not nxt:
            raise ReplaceError(MSG_ALIAS_NEW)
        if nxt == current:
            raise ReplaceError(MSG_ALIAS_CYCLE)
        current = nxt


def resolve_replacement(sketch, name: str):
    """The entity ``name`` now refers to, or ``None``.

    Store hits win: a later entity that reused the old name is that
    entity. Only a name that is gone from the stores walks the op
    list.
    """
    current = str(name)
    seen: set[str] = set()
    while current not in seen:
        seen.add(current)
        nxt = None
        for op in getattr(sketch, '_replace_ops', None) or ():
            if op.get('old') == current:
                nxt = op.get('new')
                break
        if not nxt or nxt == current:
            break
        current = str(nxt)
    if current == str(name):
        return None
    return _store_lookup(sketch, current)


def apply_replace(sketch, old, new):
    """Apply a replace and return ``new``. A refusal leaves the sketch."""
    old_ent = _resolve_old(sketch, old)
    new_ent = _resolve_new(sketch, new)
    _refuse_pair(sketch, old_ent, new_ent)
    snapshot = _snapshot(sketch)
    try:
        _apply(sketch, old_ent, new_ent)
    except Exception:
        _restore(sketch, snapshot)
        raise
    return new_ent


def _apply(sketch, old, new) -> None:
    _retarget_constraints(sketch, old, new)
    _retarget_children(sketch, old, new)
    _retarget_blocks(sketch, old, new)
    _forget(sketch, old)
    ops = getattr(sketch, '_replace_ops', None)
    if ops is None:
        ops = []
        sketch._replace_ops = ops
    ops.append({'old': _op_name(old), 'new': _op_name(new)})
    _forget_registry(old)


def _retarget_constraints(sketch, old, new) -> None:
    kept = []
    fates = []
    action = 'repaired' if is_unresolved_operand(old) else 'reanchored'
    for expr in list(sketch._constraints):
        if not mentions(expr, old):
            kept.append(expr)
            continue
        updated = substitute(expr, old, new)
        kept.append(updated)
        fates.append(ConstraintFate(
            kind=expr.kind, action=action, source=old, results=(new,),
        ))
    sketch._constraints = kept
    sketch.constraint_report = tuple(fates)


def _retarget_children(sketch, old, new) -> None:
    for entity in list(sketch._entities):
        if entity is old or entity is new:
            continue
        for attr in _CHILD_ATTRS:
            if getattr(entity, attr, None) is old:
                setattr(entity, attr, new)


def _retarget_blocks(sketch, old, new) -> None:
    for block in (getattr(sketch, '_blocks', None) or {}).values():
        ents = getattr(block, '_entities', None)
        if ents:
            block._entities = [new if item is old else item for item in ents]
        insts = getattr(block, '_instances', None) or ()
        for inst in insts:
            _retarget_instance(inst, old, new)
    for inst in getattr(sketch, '_block_instances', None) or ():
        _retarget_instance(inst, old, new)


def _retarget_instance(inst, old, new) -> None:
    ents = getattr(inst, '_entities', None)
    if ents:
        inst._entities = [new if item is old else item for item in ents]
    pairs = getattr(inst, '_pairs', None)
    if pairs:
        inst._pairs = [
            (new if a is old else a, new if b is old else b)
            for a, b in pairs
        ]


def _forget(sketch, old) -> None:
    if is_unresolved_operand(old):
        return
    for store in _stores(sketch):
        for name, entity in list(store.items()):
            if entity is old:
                del store[name]
    sketch._entities = [
        entity for entity in sketch._entities if entity is not old
    ]


def _forget_registry(old) -> None:
    if is_unresolved_operand(old):
        return
    registry = getattr(old, '_registry', None)
    if registry is not None:
        registry._registry.pop((old.name, old.entity_type), None)


def _refuse_pair(sketch, old, new) -> None:
    if old is new:
        raise ReplaceError(MSG_SAME)
    origin = getattr(sketch, '_origin', None)
    if old is origin:
        raise ReplaceError(MSG_ORIGIN)
    if new is origin:
        raise ReplaceError(MSG_ORIGIN_NEW)
    if not is_unresolved_operand(old) and not _on_sketch(sketch, old):
        raise ReplaceError(MSG_MISSING_OLD)
    if not _on_sketch(sketch, new):
        raise ReplaceError(MSG_MISSING_NEW)
    if _wraps(new, old) or _wraps(old, new):
        raise ReplaceError(MSG_WRAPS)
    if is_unresolved_operand(old):
        _refuse_unresolved_kind(sketch, old, new)
    elif _kind_key(old) != _kind_key(new):
        raise ReplaceError(MSG_KIND)
    _refuse_degenerate_children(sketch, old, new)


def _wraps(outer, inner) -> bool:
    """True when ``inner`` appears in the construction chain of ``outer``."""
    if outer is inner:
        return False
    seen = set()
    current = outer
    while isinstance(current, SketchConstruction):
        if id(current) in seen:
            return current is inner
        seen.add(id(current))
        current = current.underlying
        if current is inner:
            return True
    return current is inner


def _refuse_unresolved_kind(sketch, old, new) -> None:
    new_kind = _kind_key(new)
    for expr in getattr(sketch, '_constraints', ()) or ():
        if not mentions(expr, old):
            continue
        expected = _expected_kind(expr, old)
        if expected is None:
            continue
        if isinstance(expected, (set, frozenset)):
            if new_kind not in expected:
                raise ReplaceError(MSG_KIND)
        elif new_kind != expected:
            raise ReplaceError(MSG_KIND)


def _expected_kind(expr, old):
    slot = _slot_name(expr, old)
    mapped = _SLOT_KIND.get(expr.kind)
    if mapped and slot in mapped:
        return mapped[slot]
    if expr.kind in _ARC_OR_CIRCLE:
        sibling = _sibling_kind(expr, old)
        if sibling is not None:
            return sibling
        return frozenset({'arc', 'circle'})
    sibling = _sibling_kind(expr, old)
    if sibling is not None and expr.kind in _SAME_KIND:
        return sibling
    return _KIND_BY_CONSTRAINT.get(expr.kind)


def _slot_name(expr, old):
    if expr.lhs is old:
        return 'lhs'
    if expr.rhs is old:
        return 'rhs'
    params = getattr(expr, 'params', None) or {}
    if isinstance(params, dict):
        for key, value in params.items():
            if value is old:
                return key
            if isinstance(value, (list, tuple, set, frozenset)) and old in value:
                return key
    if isinstance(expr.lhs, (list, tuple, set, frozenset)) and old in expr.lhs:
        return 'lhs'
    return None


def _sibling_kind(expr, old):
    for item in _expr_values(expr):
        if item is old or item is None:
            continue
        if is_unresolved_operand(item):
            continue
        if isinstance(item, SketchEntity):
            return _kind_key(item)
    return None


def _refuse_degenerate_children(sketch, old, new) -> None:
    for entity in list(sketch._entities):
        if entity is old:
            continue
        start = new if getattr(entity, '_start', None) is old else getattr(
            entity, '_start', None)
        end = new if getattr(entity, '_end', None) is old else getattr(
            entity, '_end', None)
        center = new if getattr(entity, '_center', None) is old else getattr(
            entity, '_center', None)
        changed = (
            getattr(entity, '_start', None) is old
            or getattr(entity, '_end', None) is old
            or getattr(entity, '_center', None) is old
        )
        if not changed:
            continue
        if isinstance(entity, (SketchLine, SketchArc)):
            if start is end:
                raise ReplaceError(MSG_DEGENERATE)
            start_xy = _point_xy(start)
            end_xy = _point_xy(end)
            if start_xy is None or end_xy is None:
                raise ReplaceError(MSG_DEGENERATE)
            if math.hypot(
                start_xy[0] - end_xy[0], start_xy[1] - end_xy[1],
            ) <= POINT_MATCH_M:
                raise ReplaceError(MSG_DEGENERATE)
        if isinstance(entity, SketchArc):
            radius = getattr(entity, '_radius_si', None)
            if radius is None or not _arc_end_on_circle(center, start, radius):
                raise ReplaceError(MSG_OFF_CIRCLE)
            if not _arc_end_on_circle(center, end, radius):
                raise ReplaceError(MSG_OFF_CIRCLE)


def _point_xy(entity):
    geom = _unwrap(entity)
    x = getattr(geom, 'x', None)
    y = getattr(geom, 'y', None)
    if x is None or y is None:
        return None
    return float(x), float(y)


def _arc_end_on_circle(center, point, radius) -> bool:
    centre_xy = _point_xy(center)
    point_xy = _point_xy(point)
    if centre_xy is None or point_xy is None:
        return False
    dist = math.hypot(
        point_xy[0] - centre_xy[0], point_xy[1] - centre_xy[1],
    )
    return abs(dist - abs(float(radius))) <= POINT_MATCH_M


def _resolve_old(sketch, value):
    if is_unresolved_operand(value) or isinstance(value, SketchEntity):
        return value
    if isinstance(value, str):
        found = _store_lookup(sketch, value)
        if found is not None:
            return found
        dangling = _unresolved_named(sketch, value)
        if dangling is not None:
            return dangling
        raise ReplaceError(MSG_MISSING_OLD)
    raise TypeError(MSG_TYPE)


def _resolve_new(sketch, value):
    if isinstance(value, SketchEntity) and not is_unresolved_operand(value):
        return value
    if isinstance(value, str):
        found = _store_lookup(sketch, value)
        if found is not None:
            return found
        alias = resolve_replacement(sketch, value)
        if alias is not None:
            return alias
        raise ReplaceError(MSG_MISSING_NEW)
    raise TypeError(MSG_TYPE)


def _unresolved_named(sketch, name: str):
    for expr in getattr(sketch, '_constraints', ()) or ():
        for item in _expr_values(expr):
            if is_unresolved_operand(item) and item.name == name:
                return item
    return None


def _expr_values(expr):
    yield getattr(expr, 'lhs', None)
    yield getattr(expr, 'rhs', None)
    params = getattr(expr, 'params', None) or {}
    if isinstance(params, dict):
        values = params.values()
    else:
        values = ()
    for value in values:
        if isinstance(value, (list, tuple, set, frozenset)):
            yield from value
        else:
            yield value


def _kind_key(entity) -> str:
    geom = _unwrap(entity)
    if is_unresolved_operand(geom):
        return 'unresolved'
    for cls, key in _KIND_TYPES:
        if isinstance(geom, cls):
            return key
    return type(geom).__name__


def _unwrap(entity):
    if is_unresolved_operand(entity):
        return entity
    seen = set()
    current = entity
    while isinstance(current, SketchConstruction):
        if id(current) in seen:
            return current
        seen.add(id(current))
        current = current.underlying
    return current


def _on_sketch(sketch, entity) -> bool:
    if entity is getattr(sketch, '_origin', None):
        return True
    if any(item is entity for item in sketch._entities):
        return True
    return any(
        item is entity
        for store in _stores(sketch)
        for item in store.values()
    )


def _store_lookup(sketch, name: str):
    if name == 'origin':
        return None
    for store in _stores(sketch):
        if name in store:
            return store[name]
    return None


def _stores(sketch):
    return (
        sketch._points, sketch._lines, sketch._arcs, sketch._circles,
        sketch._ellipses, sketch._polylines, sketch._constructions,
        sketch._curves, sketch._texts,
    )


def _op_name(entity) -> str:
    name = getattr(entity, 'name', None)
    if name:
        return str(name)
    return type(entity).__name__


def _snapshot(sketch) -> dict:
    from kenforma.sketch._trim import _snapshot as _trim_snapshot
    snap = _trim_snapshot(sketch)
    snap['replace_ops'] = list(getattr(sketch, '_replace_ops', None) or ())
    snap['blocks'] = dict(getattr(sketch, '_blocks', None) or {})
    snap['block_instances'] = list(
        getattr(sketch, '_block_instances', None) or (),
    )
    snap['children'] = [
        (entity, {
            attr: getattr(entity, attr)
            for attr in _CHILD_ATTRS
            if hasattr(entity, attr)
        })
        for entity in sketch._entities
    ]
    snap['block_ents'] = [
        (block, list(getattr(block, '_entities', None) or ()))
        for block in (getattr(sketch, '_blocks', None) or {}).values()
    ]
    insts = []
    for block in (getattr(sketch, '_blocks', None) or {}).values():
        insts.extend(getattr(block, '_instances', None) or ())
    insts.extend(getattr(sketch, '_block_instances', None) or ())
    seen = set()
    snap['instance_lists'] = []
    for inst in insts:
        if id(inst) in seen:
            continue
        seen.add(id(inst))
        snap['instance_lists'].append((
            inst,
            list(getattr(inst, '_entities', None) or ()),
            list(getattr(inst, '_pairs', None) or ()),
        ))
    return snap


def _restore(sketch, snapshot: dict) -> None:
    from kenforma.sketch._trim import _restore as _trim_restore
    _trim_restore(sketch, snapshot)
    sketch._replace_ops = list(snapshot.get('replace_ops') or ())
    sketch._blocks = dict(snapshot.get('blocks') or {})
    sketch._block_instances = list(snapshot.get('block_instances') or ())
    for entity, slots in snapshot.get('children') or ():
        for attr, value in slots.items():
            setattr(entity, attr, value)
    for block, ents in snapshot.get('block_ents') or ():
        block._entities = list(ents)
    for inst, ents, pairs in snapshot.get('instance_lists') or ():
        inst._entities = list(ents)
        inst._pairs = list(pairs)
