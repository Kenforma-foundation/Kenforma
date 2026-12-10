"""Authoring helpers for B15 body ops.

Pure Python — no OCC. The evaluator builds the solid from the
params this module normalises.

Kinds: ``move_body``, ``delete_body``, ``split``, ``intersect``,
``derived``.
"""

from __future__ import annotations

UNKNOWN_BODY = (
    "Part.{op}: body {body!r} was not found. "
    "Bodies that resolve: {shown}."
)

ONLY_BODY = (
    "Part.delete_body cannot delete the only body {body!r}; "
    "the part would have no solid."
)

PLANE_MISSES = (
    "'{name}': split plane does not intersect body {body!r}."
)

EMPTY_INTERSECT = (
    "'{name}': intersect of {bodies} is empty. "
    "The bodies do not overlap."
)

OCC_REQUIRED = (
    'pythonocc-core is required for Part.{op}.'
)

NO_BODY = (
    "'{name}': {op} needs an existing solid. Add a pad "
    "or imported body first."
)

DERIVED_NEEDS_PART = (
    'Part.derived(src=...) needs a Part, got {got}.'
)

DERIVED_NEEDS_PLANE = (
    'Part.derived(mirror=...) needs a principal plane '
    '(XY_plane, XZ_plane, or YZ_plane).'
)

SPLIT_NEEDS_PLANE = (
    'Part.split(plane=...) needs a principal plane '
    '(XY_plane, XZ_plane, or YZ_plane).'
)

INTERSECT_NEEDS_BODIES = (
    'Part.intersect needs at least two bodies.'
)

MOVE_NEEDS_BODY = (
    'Part.move_body needs a body.'
)

DELETE_NEEDS_BODY = (
    'Part.delete_body needs a body.'
)

BAD_TRANSLATE = (
    'Part.move_body(translate=...) needs a 3-tuple of length '
    'Quantities (dx, dy, dz).'
)

BAD_ROTATE = (
    'Part.move_body(rotate=...) needs a 3-tuple of angle '
    'Quantities (rx, ry, rz).'
)

BAD_COPY = (
    'Part.move_body(copy=...) must be a bool.'
)

BAD_SPLIT_NAMES = (
    'Part.split(names=...) needs two body names.'
)

SPLIT_NAME_TAKEN = (
    "Part.split cannot use body name {name!r}; "
    "the halves must be two distinct names that are not already live."
)

_ADDITIVE_KINDS = frozenset({
    'extrude', 'revolve', 'sweep', 'loft', 'rib',
    'import_step', 'import_iges',
})

_MIRROR_PLANE_KINDS = frozenset({'XY', 'XZ', 'YZ'})

BODY_OP_KINDS = frozenset({
    'move_body', 'delete_body', 'split', 'intersect', 'derived',
})


def part_has_body_op(evaluator) -> bool:
    """True when the tree has any B15 body op.

    A disk checkpoint or a frozen-prefix resume skips
    ``_apply_feature``, so ``_body_shapes`` would start empty
    and a later body op or multi-body follow-on guard would
    see the wrong names. The evaluator walks cold when this
    is true — same shape as ``part_has_lip_groove``.
    """
    cached = getattr(evaluator, '_part_has_body_op', None)
    if cached is not None:
        return bool(cached)
    has = False
    part = getattr(evaluator, '_part', None)
    for node in getattr(part, '_features', ()) or ():
        if getattr(node, 'kind', None) in BODY_OP_KINDS:
            has = True
            break
    evaluator._part_has_body_op = has
    return has


def shown_bodies(names) -> str:
    """Comma-separated ``repr`` list, or ``(none)``."""
    items = [repr(str(name)) for name in names if name]
    return ', '.join(items) if items else '(none)'


def unknown_body(op: str, body, names) -> str:
    return UNKNOWN_BODY.format(
        op=op, body=str(body), shown=shown_bodies(names))


def empty_intersect(name: str, bodies) -> str:
    return EMPTY_INTERSECT.format(
        name=name, bodies=', '.join(repr(str(b)) for b in bodies))


def plane_kind_and_offset(plane) -> tuple[str, float]:
    """``('XY'|'XZ'|'YZ', offset_si)`` from a reference plane.

    Raises ``ValueError`` when the plane is not a principal plane.
    """
    if plane is None:
        raise ValueError(SPLIT_NEEDS_PLANE)
    sketch_plane = getattr(plane, 'plane', None)
    kind = getattr(sketch_plane, 'value', None)
    if kind is None:
        kind = getattr(plane, 'value', None)
    if kind is not None:
        kind = str(kind).replace('_plane', '').upper()
    if kind not in _MIRROR_PLANE_KINDS:
        text = str(plane)
        for token in _MIRROR_PLANE_KINDS:
            if token in text.upper():
                kind = token
                break
    if kind not in _MIRROR_PLANE_KINDS:
        raise ValueError(SPLIT_NEEDS_PLANE)
    try:
        offset = float(getattr(plane, 'offset', 0.0) or 0.0)
    except (TypeError, ValueError):
        offset = 0.0
    return kind, offset


def derived_plane_kind_and_offset(plane) -> tuple[str, float]:
    """Same as :func:`plane_kind_and_offset` with the derived refusal."""
    try:
        return plane_kind_and_offset(plane)
    except ValueError as exc:
        raise ValueError(DERIVED_NEEDS_PLANE) from exc


def body_name(body) -> str:
    """Feature name or string, without resolving liveness."""
    if body is None:
        return ''
    if isinstance(body, str):
        return body
    name = getattr(body, 'name', None)
    return str(name) if name else ''


def named_bodies(part) -> tuple[str, ...]:
    """Live body names implied by the feature tree (no OCC)."""
    bodies: list[str] = []
    for node in getattr(part, '_features', ()) or ():
        if getattr(node, 'suppressed', False):
            continue
        kind = getattr(node, 'kind', None)
        params = getattr(node, 'params', None) or {}
        if kind in _ADDITIVE_KINDS:
            if not bodies:
                bodies = [node.name]
        elif kind == 'union':
            if params.get('merge') is False:
                bodies = [str(n) for n in (params.get('bodies') or []) if n]
            else:
                bodies = [node.name]
        elif kind in ('difference', 'intersection'):
            bodies = [node.name]
        elif kind == 'split':
            results = [str(n) for n in (params.get('result_names') or []) if n]
            src = params.get('body')
            if src in bodies:
                idx = bodies.index(src)
                bodies[idx:idx + 1] = results
            else:
                bodies = results
        elif kind == 'move_body':
            if params.get('copy'):
                copy_name = params.get('copy_name') or node.name
                if copy_name not in bodies:
                    bodies.append(str(copy_name))
        elif kind == 'delete_body':
            victim = params.get('body')
            bodies = [n for n in bodies if n != victim]
        elif kind == 'intersect':
            ops = {str(n) for n in (params.get('bodies') or []) if n}
            bodies = [n for n in bodies if n not in ops]
            bodies.append(node.name)
        elif kind == 'derived':
            bodies = [node.name]
    return tuple(bodies)


def resolve_body_name(part, body, *, op: str) -> str:
    """A live body name, or ``ValueError`` with :data:`UNKNOWN_BODY`."""
    name = body_name(body)
    if not name:
        raise TypeError(
            MOVE_NEEDS_BODY if op == 'move_body'
            else DELETE_NEEDS_BODY if op == 'delete_body'
            else INTERSECT_NEEDS_BODIES
        )
    live = list(named_bodies(part))
    if name in live:
        return name
    if len(live) == 1:
        found = None
        getter = getattr(part, 'get_feature', None)
        if getter is not None:
            found = getter(name)
        if found is not None:
            return live[0]
    raise ValueError(unknown_body(op, name, live))


def as_xyz_tuple(value, *, n: int = 3):
    """``None`` or a sequence of ``n`` items."""
    if value is None:
        return None
    if isinstance(value, (str, bytes)):
        return None
    try:
        items = tuple(value)
    except TypeError:
        return None
    if len(items) != n:
        return None
    return items
