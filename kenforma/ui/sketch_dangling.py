"""
kenforma.ui.sketch_dangling
===========================
Pure detector for relations that point at geometry the sitting
sketch no longer has. No Qt. No kernel API.

A relation or dimension is dangling when any operand that is a
``SketchEntity`` (``lhs``, ``rhs``, and ``params`` values;
construction wrappers are unwrapped) is not a live operand of
this sketch, or when an operand is an unresolved placeholder
(#3493). Live means identity membership in the sketch stores
(``_points``, ``_lines``, ``_arcs``, ``_circles``, ``_ellipses``,
``_polylines``, ``_constructions``, ``_curves``), plus derived
arc ends of registered arcs, plus Kernel-consumed walls
(fillet/chamfer virtual-sharp pair, transferable kinds only).
The origin counts as registered via the point table.
"""

from __future__ import annotations


_STORE_ATTRS = (
    '_points', '_lines', '_arcs', '_circles',
    '_ellipses', '_polylines',
    '_constructions', '_curves',
)


def dangling_relations(sketch) -> tuple:
    """Constraints whose entity operands are stale. One pass.

    Empty when ``sketch`` is missing or every operand is a live
    entity of this sketch. A foreign, copied, or dropped object
    counts as dangling.
    """
    if sketch is None:
        return ()
    hits = []
    for expr in getattr(sketch, 'constraints', ()) or ():
        if _expr_is_dangling(sketch, expr):
            hits.append(expr)
    return tuple(hits)


def _unwrap(entity):
    """Follow construction wrappers to the measured entity."""
    while getattr(entity, 'underlying', None) is not None:
        nxt = entity.underlying
        if nxt is entity:
            break
        entity = nxt
    return entity


def _operands(expr):
    values = [getattr(expr, 'lhs', None), getattr(expr, 'rhs', None)]
    params = getattr(expr, 'params', None) or {}
    if isinstance(params, dict):
        values.extend(params.values())
    return values


def _is_sketch_entity(entity) -> bool:
    from kenforma.sketch._base import SketchEntity

    return isinstance(entity, SketchEntity)


def _store_values(sketch):
    values = []
    for attr in _STORE_ATTRS:
        store = getattr(sketch, attr, None)
        if isinstance(store, dict):
            values.extend(store.values())
    return values


def _is_derived_arc_end(sketch, entity) -> bool:
    """True when ``entity`` is ``._start`` / ``._end`` of a sitting arc."""
    arcs = getattr(sketch, '_arcs', None)
    if not isinstance(arcs, dict):
        return False
    for arc in arcs.values():
        if entity is getattr(arc, '_start', None):
            return True
        if entity is getattr(arc, '_end', None):
            return True
    return False


def _registered_is(sketch, entity) -> bool:
    """Identity in the stores, or a derived end of a registered arc."""
    if any(item is entity for item in _store_values(sketch)):
        return True
    return _is_derived_arc_end(sketch, entity)


def _is_consumed_wall_operand(sketch, entity, expr) -> bool:
    """Kernel-consumed fillet/chamfer wall: extents + transferable kind."""
    from kenforma.sketch._base import measured_line_ends
    from kenforma.sketch._corner import _TRANSFERABLE
    from kenforma.sketch._entities_geom import SketchLine

    if not isinstance(entity, SketchLine):
        return False
    if getattr(expr, 'kind', None) not in _TRANSFERABLE:
        return False
    if (
        getattr(entity, '_extent_start', None) is None
        and getattr(entity, '_extent_end', None) is None
    ):
        return False
    for sharp in measured_line_ends(entity):
        if sharp is None or not _registered_is(sketch, sharp):
            return False
    return True


def _expr_is_dangling(sketch, expr) -> bool:
    for raw in _operands(expr):
        entity = _unwrap(raw)
        from kenforma.sketch._unresolved import UnresolvedOperand
        if isinstance(entity, UnresolvedOperand):
            return True
        if not _is_sketch_entity(entity):
            continue
        if _registered_is(sketch, entity):
            continue
        if _is_consumed_wall_operand(sketch, entity, expr):
            continue
        return True
    return False
