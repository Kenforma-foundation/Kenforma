"""
kenforma.geometry.hashing
=========================
The full-part geometry hash, and the per-feature and per-face hashes it
is composed from.

``docs/phase-d1-named-faces-design.md`` §C4 specified this and said D1
produced it. It did not: every ``hashlib`` call in the tree hashed
source text, a URL or a colour seed, and ``geometry_hash`` was carried
as a field in three modules and never computed by any of them. This is
the thing itself.

What it is for
--------------
Two uses, and Andrew decided it serves both:

* **Change detection.** Did this part's geometry move? A pin records the
  hash; a later build that differs is a real change, not a reformat.
* **Drawing relevance.** Which drawings does this change affect? A
  drawing references named faces, so comparing *per-face* hashes answers
  it without a second hashing scheme — which is why this module exposes
  the components and not only the total.

The properties it has to have
-----------------------------
* **Deterministic** across processes and platforms. No ``hash()``, no
  ``id()``, no dict iteration order, no unstable float formatting.
* **Independent of source formatting.** It reads the *evaluated* feature
  tree, so whitespace, comments, renamed locals and reordered keyword
  arguments cannot move it.
* **Changes when, and only when, the evaluated geometry changes.**

Why not §C4's canonical form as written
---------------------------------------
§C4 gives one line per face::

    identifier|alias|status|created_by|provenance:[f1,f2,...]

Every field there is a *name*, a status or a provenance chain. None of
them moves when a dimension does: a 10 mm extrude and a 25 mm extrude
produce identical face identifiers, identical statuses and identical
provenance, and therefore an identical §C4 hash. Measured — it is the
first test in ``tests/test_geometry_hash.py``. A hash with that property
cannot do either job it was specified for.

So §C4's line is kept, because the naming *is* part of the contract and
a rename genuinely is a change worth seeing, and the geometry is added
to it: each face's hash also folds in the hash of the feature that
created it, and each feature's hash covers its evaluated SI parameters
and its sketch's entity geometry. The doc's §C4 is corrected in the same
change rather than left to disagree with the code.

Why the feature tree rather than the B-rep
-------------------------------------------
The kernel has no OpenCASCADE — CI's pure-Python tier has none, and
hashing must work there. It does not need one: the feature tree in SI
*determines* the B-rep, so two parts with identical trees have identical
solids. Hashing the tree is both cheaper and available everywhere, and
it is the level at which "which feature changed" is answerable, which
is what drawing relevance needs.

Versioning
----------
``GEOMETRY_HASH_VERSION`` is folded into the digest so a stored hash
from an older form compares unequal rather than silently appearing to
match. Bump it only when an already-stored hash would change. Adding
lines that never appear for existing parts does not need one. The
``rollback|<index>`` line is that case: it is written only while a
rollback is active, so a part that has not rolled back keeps its hash.
The loft token ``corr:auto1`` is the same kind of line: identity lofts
omit it, so they stay byte-identical to v1. That omission is not a
unique-name encoding change and does not bump the version.

Feature identity
----------------
A feature's identity is its place in the ordered feature list, plus
its kind, its evaluated parameters and its suppressed state. The name
is data inside that digest — face identifiers derive from it — and not
the key the digest is stored under. Two features may share a name
(``_register_feature`` accepts any name, and ``_auto_name`` does not
look at names the caller already chose). The part hash writes one line
per feature, in build order, carrying that feature's own digest.

Name-keyed views stay name-keyed, because faces, feature references
and ``feature_geometry_hash`` are asked for by name. A unique name
still maps to that feature's own digest, so a part whose names are all
unique hashes byte-for-byte as before. A repeated name maps to the
combination of every same-named digest seen so far, so the view moves
when any of them moves. ``created_at`` is not hashed: ``FeatureNode``
has no stable id, and the timestamp is a ``time.perf_counter`` default.

A rollback bar is part of that identity too, but only while it is
down. The part hash gains a ``rollback|<index>`` line for the stored
index. No bar, no line, so a part that has not rolled back does not
move and stays byte-identical to v1. The index, not the feature's
name: two features can share a name, and parking after the first is
not parking after the second.

A ``.kendraw`` geometry pin taken while the bar is down (rolled back
to feature k) reads stale — ``geometry_changed=True`` — once the bar
is moved back to the end, and a pin taken at the end reads stale once
the bar is down at k. A relevance pin of the named faces does not
move with the bar: propagation honours ``suppressed`` and not the
bar, so the part hash is the pin that goes stale.

Refusing rather than guessing
-----------------------------
An unserializable parameter raises :class:`GeometryHashError` naming the
feature, the key and the type. Silently skipping it would produce a hash
that ignores real geometry — a change-detector that misses changes is
worse than none, and it would fail quietly. A new feature kind or a new
sketch entity therefore has to be taught to this module deliberately.
"""

from __future__ import annotations

import hashlib

from kenforma.geometry.face import FaceStatus


#: Bump when the canonical form below changes, so hashes from an older
#: form compare unequal instead of appearing to match.
#:
#: The occurrence-indexed identity fix deliberately did not bump this
#: (the lead's ruling). A part whose feature names are all unique, and
#: whose rollback bar is up, hashes byte-identical to v1. Only a part
#: with repeated feature names changes, and its v1 hash was wrong — it
#: stored the last same-named digest for every one of them — so an old
#: pin of that part reads stale, which is the fix. Any future encoding
#: change that moves a unique-name hash MUST bump this.
GEOMETRY_HASH_VERSION = 1

#: Significant digits kept for every float. Wide enough that no real
#: dimension collapses (a micron on a 100 mm part is 6 digits), tight
#: enough to absorb last-bit noise from a different libm or a different
#: order of the same arithmetic.
_SIGNIFICANT_DIGITS = 12


class GeometryHashError(TypeError):
    """A part holds something this module cannot serialize.

    Raised rather than skipped: a hash that ignores a parameter it does
    not recognise would silently stop detecting changes to it.
    """


# ── Canonical scalars ─────────────────────────────────────────────────────────

def _num(value: float, *, where: str) -> str:
    """A float in canonical form.

    ``-0.0`` and ``0.0`` are the same point in space, so they get the
    same text. NaN and infinity are refused: a model carrying one is
    broken, and a hash that accepted it would make the breakage look
    like an ordinary revision.
    """
    number = float(value)
    if number != number:
        raise GeometryHashError(f'{where} is NaN; there is no geometry to hash.')
    if number in (float('inf'), float('-inf')):
        raise GeometryHashError(f'{where} is infinite; there is no geometry '
                                f'to hash.')
    if number == 0.0:
        number = 0.0                      # collapses -0.0
    return format(number, f'.{_SIGNIFICANT_DIGITS}g')


def _snap_component(value: float) -> float:
    """Collapse a component smaller than 1e-12 so two frames agree."""
    number = float(value)
    if abs(number) < 1e-12:
        return 0.0
    return number


def _joined(components, *, where: str) -> str:
    return ','.join(_num(_snap_component(component), where=where)
                    for component in components)


def _placed_plane(plane, frame, *, where: str) -> str:
    """``plane:{enum}@{offset}|o=…|x=…|y=…|n=…`` with the item-4 snap."""
    origin = tuple(float(c) for c in frame.origin)
    normal = tuple(float(c) for c in frame.normal)
    offset = _snap_component(sum(a * b for a, b in zip(origin, normal)))
    return (f'plane:{plane}@{_num(offset, where=where)}'
            f'|o={_joined(origin, where=where)}'
            f'|x={_joined(frame.ax_x, where=where)}'
            f'|y={_joined(frame.ax_y, where=where)}'
            f'|n={_joined(normal, where=where)}')


def _wrapped_section(value, *, where: str) -> str:
    """Placement fields of a ``WrappedSection``. No point list."""
    half = value.half_angle
    half_text = 'null' if half is None else _num(float(half), where=where)
    carrier = value.carrier
    carrier_text = 'null' if not carrier else f'str:{carrier}'
    return (f'wrapped:{value.surface}'
            f'|r={_num(float(value.radius), where=where)}'
            f'|a={half_text}'
            f'|ax={_joined(value.axis, where=where)}'
            f'|o={_joined(value.origin, where=where)}'
            f'|c={carrier_text}'
            f'|sk={value.sketch_name}')


def _scalar(value, *, where: str) -> str:
    """Canonical text for one leaf value."""
    if value is None:
        return 'null'
    if value is True:
        return 'true'
    if value is False:
        return 'false'
    if isinstance(value, str):
        return f'str:{value}'
    if isinstance(value, int):
        return f'int:{value}'
    if isinstance(value, float):
        return f'num:{_num(value, where=where)}'
    return None                            # not a leaf; caller recurses


def _hash_token(value: str) -> str:
    """Escape ``\\`` then ``|`` so a pipe cannot split a hash field."""
    return str(value).replace('\\', '\\\\').replace('|', '\\|')


# ── Sketch entities ───────────────────────────────────────────────────────────

def _point(entity, *, where: str) -> str:
    return (f'({_num(entity._x_si, where=where)},'
            f'{_num(entity._y_si, where=where)})')


def _point3(entity, *, where: str) -> str:
    return (
        f'({_num(entity._x_si, where=where)},'
        f'{_num(entity._y_si, where=where)},'
        f'{_num(entity._z_si, where=where)})'
    )


def _quantity_si(value, *, where: str) -> str:
    """Constraint value in SI (metres or radians). No unit fallback."""
    import pint

    from kenforma.units import meter, radian

    if value is None:
        return ''
    to_si = getattr(value, 'to', None)
    if to_si is None:
        return _num(float(value), where=where)
    try:
        return _num(float(to_si(meter).magnitude), where=where)
    except pint.DimensionalityError:
        try:
            return _num(float(to_si(radian).magnitude), where=where)
        except pint.DimensionalityError as exc:
            raise GeometryHashError(
                f'{where}: cannot convert constraint value to SI metres '
                f'or radians.'
            ) from exc


def _sketch3d_constraint(expr, *, where: str) -> str:
    """One hash line for a 3D-sketch constraint, including its value."""
    kind = getattr(expr, 'kind', '') or ''
    lhs = getattr(getattr(expr, 'lhs', None), 'name', None) or ''
    rhs = getattr(expr, 'rhs', None)
    rhs_name = getattr(rhs, 'name', None)
    if rhs_name is None:
        rhs_token = (
            _quantity_si(rhs, where=f'{where}.rhs') if rhs is not None else ''
        )
    else:
        rhs_token = _hash_token(str(rhs_name))
    value = getattr(expr, 'value', None)
    value_si = (
        _quantity_si(value, where=f'{where}.value') if value is not None else ''
    )
    params = getattr(expr, 'params', None) or {}
    return (
        f'constraint|{_hash_token(str(kind))}|'
        f'{_hash_token(str(lhs))}|{rhs_token}|{value_si}|'
        f'{_value(params, where=f"{where}.params")}'
    )


def _sketch3d_entities(sketch, *, where: str) -> list:
    """One canonical line per 3D-sketch entity and constraint."""
    lines = []

    def name_of(entity):
        return getattr(entity, '_name', '') or ''

    for entity in (getattr(sketch, '_points', None) or {}).values():
        lines.append(f'point3d|{name_of(entity)}|{_point3(entity, where=where)}')

    for entity in (getattr(sketch, '_lines', None) or {}).values():
        lines.append(
            f'line3d|{name_of(entity)}|'
            f'{_point3(entity.start, where=where)}|'
            f'{_point3(entity.end, where=where)}'
        )

    for entity in (getattr(sketch, '_splines', None) or {}).values():
        pts = ','.join(
            _point3(p, where=where) for p in getattr(entity, 'points', ())
        )
        lines.append(f'spline3d|{name_of(entity)}|[{pts}]')

    for expr in getattr(sketch, '_constraints', None) or ():
        lines.append(_sketch3d_constraint(expr, where=where))

    return sorted(lines)


def _sketch_entities(sketch, *, where: str) -> list:
    """One canonical line per boundary entity, sorted.

    Sorted by the line itself rather than by entity name: a sketch whose
    entities were renamed but not moved is the same geometry. The name
    is still carried in the line, because a named face's identifier
    derives from it — so a rename does change the hash, which is
    correct, and the sort merely makes the order independent of how the
    dict happens to be built.

    Keyed off the collection each entity lives in, not ``entity_type``:
    polylines, circles and ellipses all report ``EntityType.CIRCLE``.
    """
    lines = []
    constructions = set(getattr(sketch, '_constructions', None) or ())

    def name_of(entity):
        return getattr(entity, '_name', '') or ''

    for entity in (getattr(sketch, '_points', None) or {}).values():
        lines.append(f'point|{name_of(entity)}|{_point(entity, where=where)}')

    for entity in (getattr(sketch, '_lines', None) or {}).values():
        lines.append(f'line|{name_of(entity)}|'
                     f'{_point(entity._start, where=where)}|'
                     f'{_point(entity._end, where=where)}')

    for entity in (getattr(sketch, '_polylines', None) or {}).values():
        formatted = []
        for point in (entity._points_si or ()):
            coords = tuple(float(c) for c in point)
            if len(coords) != 2:
                raise GeometryHashError(
                    f"{where}: _points_si must be 2-D sketch "
                    f"coordinates, not a 3-tuple."
                )
            formatted.append(
                f'({_num(coords[0], where=where)},'
                f'{_num(coords[1], where=where)})')
        points = ','.join(formatted)
        # Append '|open' only when the polyline is explicitly open so
        # existing closed-polyline hashes stay put.
        if getattr(entity, 'closed', True) is False:
            lines.append(f'polyline|{name_of(entity)}|[{points}]|open')
        else:
            lines.append(f'polyline|{name_of(entity)}|[{points}]')

    for entity in (getattr(sketch, '_circles', None) or {}).values():
        lines.append(f'circle|{name_of(entity)}|'
                     f'{_point(entity._center, where=where)}|'
                     f'{_num(entity._radius_si, where=where)}')

    for entity in (getattr(sketch, '_ellipses', None) or {}).values():
        lines.append(f'ellipse|{name_of(entity)}|'
                     f'{_point(entity._center, where=where)}|'
                     f'{_num(entity._semi_major, where=where)}|'
                     f'{_num(entity._semi_minor, where=where)}|'
                     f'{_num(entity._angle_rad, where=where)}')

    for entity in (getattr(sketch, '_conics', None) or {}).values():
        lines.append(f'conic|{name_of(entity)}|'
                     f'{_point(entity._start, where=where)}|'
                     f'{_point(entity._end, where=where)}|'
                     f'{_point(entity._apex, where=where)}|'
                     f'{_num(entity._rho, where=where)}')

    for entity in (getattr(sketch, '_parabolas', None) or {}).values():
        lines.append(f'parabola|{name_of(entity)}|'
                     f'{_point(entity._focus, where=where)}|'
                     f'{_point(entity._vertex, where=where)}|'
                     f'{_point(entity._start, where=where)}|'
                     f'{_point(entity._end, where=where)}')

    for entity in (getattr(sketch, '_arcs', None) or {}).values():
        lines.append(f'arc|{name_of(entity)}|'
                     f'{_point(entity._center, where=where)}|'
                     f'{_num(entity._radius_si, where=where)}|'
                     f'{_num(entity.start_angle, where=where)}|'
                     f'{_num(entity.sweep_angle, where=where)}')

    for entity in (getattr(sketch, '_curves', None) or {}).values():
        form = getattr(entity, '_form', None)
        if form != 'points':
            raise GeometryHashError(
                f"{where}: only a points-form curve is hashed. "
                f"curve '{getattr(entity, '_name', '')}' has form "
                f"'{form}'."
            )
        scale = entity._length_to_si(1.0)
        coords = ','.join(
            f'({_num(float(x) * scale, where=where)},'
            f'{_num(float(y) * scale, where=where)})'
            for x, y in entity._points
        )
        flag = 'closed' if entity._closed else 'open'
        # Construction curves still emit this line. The construction
        # record below names them again, so the hash does not drop them.
        lines.append(
            f'curve|{name_of(entity)}|points|{flag}|[{coords}]'
        )

    for entity in (getattr(sketch, '_style_splines', None) or {}).values():
        formatted = []
        for point in entity.control_points:
            formatted.append(_point(point, where=where))
        points = ','.join(formatted)
        lines.append(
            f'style_spline|{name_of(entity)}|{int(entity.degree)}|[{points}]'
        )
    # Appended after the existing kinds so a sketch with no text
    # produces the same lines it did before this entity existed.
    for entity in (getattr(sketch, '_texts', None) or {}).values():
        along = getattr(entity, '_along_name', None)
        along_text = (
            'null' if along in (None, '') else f'str:{_hash_token(along)}'
        )
        construction = 'true' if getattr(entity, '_construction', False) else 'false'
        ident = getattr(entity, '_font_id', None)
        family = getattr(ident, 'family', '') if ident is not None else ''
        style = getattr(ident, 'style', '') if ident is not None else ''
        file_hash = getattr(ident, 'file_hash', '') if ident is not None else ''
        lines.append(
            f'text|{_hash_token(name_of(entity))}|'
            f'str:{_hash_token(getattr(entity, "_text", ""))}|'
            f'({_num(float(getattr(entity, "_at_x", 0.0)), where=where)},'
            f'{_num(float(getattr(entity, "_at_y", 0.0)), where=where)})|'
            f'{_num(float(getattr(entity, "_height_si", 0.0)), where=where)}|'
            f'str:{_hash_token(getattr(entity, "_font", ""))}|'
            f'family:{_hash_token(family)}|'
            f'style:{_hash_token(style)}|'
            f'file:sha256:{file_hash}|'
            f'{_num(float(getattr(entity, "_angle_rad", 0.0)), where=where)}|'
            f'along={along_text}|{construction}'
        )
        for loop in getattr(entity, '_loops_si', None) or ():
            formatted = []
            for point in loop:
                coords = tuple(float(c) for c in point)
                if len(coords) != 2:
                    raise GeometryHashError(
                        f"{where}: text outline points must be 2-D."
                    )
                formatted.append(
                    f'({_num(coords[0], where=where)},'
                    f'{_num(coords[1], where=where)})')
            lines.append(
                f'text|{name_of(entity)}|loop|[{",".join(formatted)}]'
            )

    # Appended after the existing kinds so a sketch with no infinite
    # line or close_to_model produces the same lines it did before.
    for entity in (getattr(sketch, '_infinite_lines', None) or {}).values():
        dx, dy = getattr(entity, 'dir_si', (0.0, 0.0))
        point = getattr(entity, 'point', None)
        lines.append(
            f'infinite_line|{name_of(entity)}|'
            f'{_point(point, where=where) if point is not None else "(0,0)"}|'
            f'({_num(float(dx), where=where)},'
            f'{_num(float(dy), where=where)})'
        )
    close_edges = list(getattr(sketch, '_close_to_model_edges', None) or ())
    if close_edges:
        lines.append(
            'close_to_model|' + ','.join(str(item) for item in close_edges)
        )

    if constructions:
        lines.append('construction|' + ','.join(sorted(str(c)
                                                       for c in constructions)))

    plane = getattr(sketch, '_plane', None)
    lines.append(f'plane|{getattr(plane, "value", plane)}')
    return sorted(lines)


# ── Feature parameters ────────────────────────────────────────────────────────

def _value(value, *, where: str) -> str:
    """Canonical text for any parameter value."""
    leaf = _scalar(value, where=where)
    if leaf is not None:
        return leaf

    # pint Quantity — internals are SI already, but a helper may hand one
    # through. Take its magnitude in SI rather than its printed form.
    magnitude = getattr(value, 'magnitude', None)
    if magnitude is not None and hasattr(value, 'units'):
        return _value(magnitude, where=where)

    if isinstance(value, (list, tuple)):
        inner = ','.join(_value(v, where=where) for v in value)
        return f'[{inner}]'

    if isinstance(value, dict):
        inner = ','.join(f'{k}={_value(value[k], where=where)}'
                         for k in sorted(value, key=str))
        return f'{{{inner}}}'

    # A wrapped section is placement only. The source sketch's own
    # entity lines travel through the ``sketch`` reference key; a
    # point list here would hash the samples twice and move when the
    # sampler changes.
    if type(value).__name__ == 'WrappedSection':
        return _wrapped_section(value, where=where)

    # A ReferencePlane carries the plane and its offset, both geometry.
    # The frame is appended only when ``placement`` is set, so an
    # untagged XY / XZ / YZ plane stays ``plane:{enum}@{offset}``.
    if hasattr(value, 'plane') and hasattr(value, 'offset'):
        plane = getattr(value.plane, 'value', value.plane)
        if getattr(value, 'placement', None) and getattr(value, 'frame', None) is not None:
            return _placed_plane(plane, value.frame, where=where)
        return f'plane:{plane}@{_num(value.offset or 0.0, where=where)}'

    # A SketchPlane enum on its own.
    if type(value).__name__ == 'SketchPlane':
        return f'plane:{getattr(value, "value", value)}'

    # A Sketch: its entities are the profile, which is geometry.
    if type(value).__name__ == 'Sketch':
        return 'sketch:[' + '\n'.join(_sketch_entities(value,
                                                       where=where)) + ']'

    # A 3D sketch. The prefix is new; existing 2D parts never store
    # this type, so their hashes stay put (GEOMETRY_HASH_VERSION = 1).
    if type(value).__name__ == 'Sketch3D':
        return 'sketch3d:[' + '\n'.join(_sketch3d_entities(value,
                                                          where=where)) + ']'

    raise GeometryHashError(
        f'{where}: cannot serialize a {type(value).__name__} for the '
        f'geometry hash. Skipping it would make the hash blind to that '
        f'value; teach kenforma.geometry.hashing to read it instead.'
    )


#: Parameter keys whose value *names another feature* rather than
#: carrying geometry of its own. A cut that references sketch 'h1'
#: stores only the string 'h1', so widening that sketch's circle would
#: not move the cut's own hash — and the faces the cut creates are
#: exactly the ones that moved. Substituting the referenced feature's
#: hash makes the dependency transitive, which is what drawing
#: relevance needs: change a sketch, and every face downstream of it
#: moves.
#:
#: An explicit list rather than "any string that happens to match a
#: feature name": ``direction='+Z'`` must not become a reference
#: because somebody named a feature ``+Z``.
_REFERENCE_KEYS = frozenset({
    'sketch', 'feature', 'features', 'bodies',
    'sketch_start', 'sketch_end',
    # Helix and polyline paths. A pitch edit has to move the sweep
    # face hash. ``spine`` stays a plain sketch name so existing
    # spine-sweep hashes do not move, and ``path`` is the file path
    # ``import_step`` already stores, so it is not this key.
    'path_feature',
    'guides',
    # Driven-pattern curve (sketch / helix / polyline_path name).
    # Existing features have no ``curve`` key, so hashes stay put.
    'curve',
    'surfaces',
    'surface',
    # Surface trim tool. New key — existing features never store
    # ``trim_tool``. Folding the tool's digest means a cutter move
    # moves the trim face hash.
    'trim_tool',
    # Derived / shared sketch. New key — existing sketches never
    # store ``derived_from``, so their hashes stay put. The value
    # is a reference: the source feature's content hash is folded
    # in, so a source edit moves the derived digest. Rebuild
    # re-copies the UV entities; the stored sketch param then
    # matches that source.
    'derived_from',
    # Boundary boss. New keys — existing loft ``sketches`` hashes
    # do not move.
    'dir1',
    'dir2',
})
# ``guides`` is a reference so a 1 µm rail move changes the loft
# digest (T4 ``eq``/``Box``). ``sketches`` stays out: adding it
# would move every unguided loft.

#: Params that are not geometry. ``s1_naming`` selects which S1
#: import face-name algorithm runs; Andrew's #2869 ruling keeps
#: it out of the part hash so versioning does not move pins.
_HASH_SKIP_KEYS = frozenset({
    's1_naming',
})

#: Cosmetic-thread stamps on an existing feature (B9). They ride
#: ``thread_cosmetic=True`` so a real ``thread_hole`` / ``thread_bolt``
#: digest is unchanged; tagging a cylinder is not a geometry change.
#: The B-rep cache and the assembly XCAF prototype key on this hash
#: for the *solid* only. A tag does not move the solid, so a cache
#: hit is the same B-rep. STEP / drawing thread PMI is out of scope
#: and is not stored under this key.
_COSMETIC_THREAD_HASH_SKIP = frozenset({
    'thread_cosmetic',
    'thread_face',
    'thread_spec',
    'thread_spec_authored',
    'thread_hand',
    'thread_standard',
    'thread_major_si',
    'thread_minor_si',
    'thread_pitch_si',
    'thread_depth_si',
    'thread_through',
    'thread_blind',
    'thread_internal',
})


def referenced_feature_names(node) -> tuple[str, ...]:
    """Feature names this node stores in its reference parameters.

    The keys are :data:`_REFERENCE_KEYS` — the same list the geometry
    hash uses to fold a named input into the node's digest. That is the
    feature graph the hash already walks; this function just names the
    edges instead of hashing them.

    Order is the key's sort order, then the value's list order. A
    sketch node's own ``params['sketch']`` object is skipped when its
    name is the node itself. Non-string values contribute their
    ``.name`` when they have one.
    """
    params = getattr(node, 'params', None) or {}
    own = getattr(node, 'name', None)
    names: list[str] = []
    seen: set[str] = set()
    for key in sorted(params, key=str):
        if key not in _REFERENCE_KEYS:
            continue
        for name in _collect_reference_names(params[key]):
            if not name or name == own or name in seen:
                continue
            seen.add(name)
            names.append(name)
    return tuple(names)


def _collect_reference_names(value) -> list[str]:
    """Pull feature-name strings out of a reference-parameter value."""
    if isinstance(value, (list, tuple)):
        names: list[str] = []
        for item in value:
            names.extend(_collect_reference_names(item))
        return names
    if isinstance(value, str):
        return [value]
    name = getattr(value, 'name', None)
    return [name] if isinstance(name, str) else []


def _reference(value, resolved: dict, *, where: str) -> str:
    """Canonical text for a parameter that names other features."""
    if isinstance(value, (list, tuple)):
        return '[' + ','.join(_reference(v, resolved, where=where)
                              for v in value) + ']'
    if not isinstance(value, str):
        return _value(value, where=where)
    if value in resolved:
        return f'ref:{value}@{resolved[value]}'
    # Names nothing this part built — an 'unknown' placeholder, or a
    # forward reference. Carried as the bare name so it still counts.
    return f'ref:{value}@unresolved'


def _combine_name_digests(digests: list[str]) -> str:
    """The name-keyed view of one or more occurrence digests.

    One occurrence returns that digest unchanged, which is what keeps a
    part with unique names byte-identical to the name-keyed hash. More
    than one combines them in build order, so the view moves when any
    occurrence does.
    """
    if len(digests) == 1:
        return digests[0]
    payload = 'name-occurrences\n' + '\n'.join(digests)
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def _feature_digest(node, resolved: dict, part=None) -> str:
    """Hex digest of one feature's own kind, name, parameters, suppression.

    ``resolved`` maps a name to the combined digest of every earlier
    feature that carries it. The name is in the digest because face
    identifiers derive from it. The feature's position is not: the part
    hash records that by writing one line per feature, in build order.
    ``created_at`` is not in it either. Keys in
    :data:`_HASH_SKIP_KEYS` (``s1_naming``) are skipped. Cosmetic
    ``thread_*`` stamps (``thread_cosmetic=True``) are skipped so a
    tag does not move the solid pin.

    ``part`` is the walk ``part_geometry_hash`` uses. For ``kind ==
    'loft'`` only, that walk classifies the named sketches and may
    append ``corr:auto1``. A call without ``part`` does not classify.
    """
    name = getattr(node, 'name', '')
    kind = getattr(node, 'kind', '')
    params = getattr(node, 'params', None) or {}

    lines = [f'kind|{kind}', f'name|{name}']
    for key in sorted(params, key=str):
        if key in _HASH_SKIP_KEYS:
            continue
        if params.get('thread_cosmetic') and key in _COSMETIC_THREAD_HASH_SKIP:
            continue
        where = f'feature {name!r} ({kind}) parameter {key!r}'
        if key in _REFERENCE_KEYS:
            text = _reference(params[key], resolved, where=where)
        else:
            text = _value(params[key], where=where)
        lines.append(f'param|{key}|{text}')
    if getattr(node, 'suppressed', False):
        lines.append('suppressed|true')
    host_line = _host_digest_line(node)
    if host_line is not None:
        lines.append(host_line)
    if part is not None and kind == 'loft' and _loft_correspondence_applied(part, node):
        lines.append('corr:auto1')
    if part is not None and kind == 'derived':
        src = getattr(part, '_derived_source', None)
        if src is not None:
            lines.append(f'source|{part_geometry_hash(src)}')

    return hashlib.sha256('\n'.join(lines).encode('utf-8')).hexdigest()


def _walk_feature_digests(part) -> tuple[list, list[str], dict]:
    """``(nodes, own digests, name-keyed view)`` in build order.

    ``own`` is one digest per feature, the digest of that feature alone.
    The name-keyed view, at each step, is the combination of every
    same-named digest seen so far — which for a unique name is that
    feature's own digest, and is what a reference parameter folds in.
    """
    nodes = list(getattr(part, '_features', None) or ())
    own: list[str] = []
    buckets: dict[str, list[str]] = {}
    resolved: dict[str, str] = {}
    for node in nodes:
        digest = _feature_digest(node, resolved, part)
        own.append(digest)
        name = getattr(node, 'name', '')
        bucket = buckets.setdefault(name, [])
        bucket.append(digest)
        resolved[name] = _combine_name_digests(bucket)
    return nodes, own, resolved


def _world_xy(plane, x, y):
    """Sketch (x, y) in SI metres → world metres via the sketch plane."""
    from kenforma.geometry.sketch_frame import sketch_plane_frame, sketch_plane_name

    frame = sketch_plane_frame(plane) if plane is not None else None
    if frame is not None:
        origin, ax_x, ax_y = frame.origin, frame.ax_x, frame.ax_y
        return (
            origin[0] + x * ax_x[0] + y * ax_y[0],
            origin[1] + x * ax_x[1] + y * ax_y[1],
            origin[2] + x * ax_x[2] + y * ax_y[2],
        )
    offset = float(getattr(plane, 'offset', 0.0) or 0.0)
    name = sketch_plane_name(plane) or 'XY'
    if name == 'XZ':
        return (x, offset, y)
    if name == 'YZ':
        return (offset, x, y)
    return (x, y, offset)


def _world_normal(plane):
    from kenforma.geometry.sketch_frame import sketch_plane_frame, sketch_plane_name

    frame = sketch_plane_frame(plane) if plane is not None else None
    if frame is not None:
        return tuple(float(c) for c in frame.normal)
    name = sketch_plane_name(plane) or 'XY'
    if name == 'XZ':
        return (0.0, 1.0, 0.0)
    if name == 'YZ':
        return (1.0, 0.0, 0.0)
    return (0.0, 0.0, 1.0)


def _as_vertex_tuple(point):
    return tuple(float(c) for c in point)


def _lift_vertices(points, plane):
    lifted = []
    for point in points:
        coords = _as_vertex_tuple(point)
        if len(coords) != 2:
            raise GeometryHashError(
                "_points_si must be 2-D sketch coordinates, not a 3-tuple."
            )
        lifted.append(_world_xy(plane, coords[0], coords[1]))
    return lifted


def _sketch_correspondence_profile(sketch, plane=None):
    """World-metre VertexLoop / vertices, CircleProfile, or EllipseProfile."""
    from kenforma.sketch._catmull import points_to_si
    from kenforma.sketch.profile_correspondence import (
        CircleProfile, EllipseProfile,
    )

    curves = list((getattr(sketch, '_curves', None) or {}).values())
    points = [
        curve for curve in curves
        if getattr(curve, '_form', None) == 'points' and curve._closed
    ]
    if len(points) == 1:
        scale = points[0]._length_to_si(1.0)
        return _lift_vertices(
            [(float(x), float(y))
             for x, y in points_to_si(points[0]._points, scale)],
            plane,
        )
    polylines = list((getattr(sketch, '_polylines', None) or {}).values())
    if len(polylines) == 1:
        return _lift_vertices(polylines[0]._points_si or (), plane)
    circles = list((getattr(sketch, '_circles', None) or {}).values())
    if len(circles) == 1:
        circle = circles[0]
        cx = float(circle._center._x_si)
        cy = float(circle._center._y_si)
        return CircleProfile(
            centre=_world_xy(plane, cx, cy),
            normal=_world_normal(plane),
            radius=float(circle._radius_si),
        )
    ellipses = list((getattr(sketch, '_ellipses', None) or {}).values())
    if len(ellipses) == 1:
        ellipse = ellipses[0]
        cx = float(ellipse._center._x_si)
        cy = float(ellipse._center._y_si)
        return EllipseProfile(
            centre=_world_xy(plane, cx, cy),
            normal=_world_normal(plane),
            major=float(ellipse._semi_major),
            minor=float(ellipse._semi_minor),
            rotation=float(ellipse._angle_rad),
        )
    return None


def _loft_pairing_ms(section, reference):
    """Mean-square vertex distance after subtracting each centroid."""
    n = len(section)
    if n == 0 or n != len(reference):
        return float('inf')
    dim = 3
    cs = tuple(sum(point[i] for point in section) / n for i in range(dim))
    cr = tuple(sum(point[i] for point in reference) / n for i in range(dim))
    acc = 0.0
    for a, b in zip(section, reference):
        dx = (a[0] - cs[0]) - (b[0] - cr[0])
        dy = (a[1] - cs[1]) - (b[1] - cr[1])
        dz = (a[2] - cs[2]) - (b[2] - cr[2])
        acc += dx * dx + dy * dy + dz * dz
    return acc / n


def _sketches_on_part(part):
    found = {}
    for feature in getattr(part, '_features', None) or ():
        if getattr(feature, 'kind', '') != 'sketch':
            continue
        params = getattr(feature, 'params', None) or {}
        sketch = params.get('sketch')
        if sketch is None:
            continue
        plane = params.get('plane_obj')
        found[getattr(sketch, 'name', '')] = (sketch, plane)
        found[getattr(feature, 'name', '')] = (sketch, plane)
    return found


def _loft_correspondence_walk(profiles) -> bool:
    """Apply the same reverse / restart / unequal rule as ``step.py``.

    Raises ``CorrespondenceError``. The roll uses ``% len`` so a shift
    of ``n`` or ``-1`` matches ``FeatureEvaluator._correspond_loft_sections``.
    """
    from kenforma.sketch.profile_correspondence import (
        centroid_shift,
        deterministic_start_point,
        section_winding,
    )

    def _is_vertices(profile):
        return not hasattr(profile, 'centre')

    applied = False
    reference = None
    reference_is_vertices = False
    for index, profile in enumerate(profiles):
        deterministic_start_point(profile)
        is_vertices = _is_vertices(profile)
        if index == 0:
            reference = list(profile) if is_vertices else None
            reference_is_vertices = is_vertices
            continue
        if reference_is_vertices and is_vertices:
            aligned, did_reverse = section_winding(profile, reference)
            if did_reverse:
                applied = True
            shift = centroid_shift(aligned, reference)
            working = list(aligned)
            if shift is not None:
                k = int(shift) % len(working)
                rolled = working[k:] + working[:k]
                if _loft_pairing_ms(rolled, reference) < _loft_pairing_ms(
                        working, reference):
                    applied = True
                    working = rolled
            if len(working) != len(reference):
                applied = True
            reference = working
        elif reference_is_vertices != is_vertices:
            applied = True
    return applied


def _loft_correspondence_applied(part, node) -> bool:
    """True when this loft applies a reverse, restart, or unequal reconcile.

    ``CorrespondenceError`` is caught: hashing must not raise it, must
    not append ``corr:auto1``, and must still write the feature line.
    """
    from kenforma.sketch.profile_correspondence import CorrespondenceError

    names = list((getattr(node, 'params', None) or {}).get('sketches') or [])
    if len(names) < 2:
        return False
    sketches = _sketches_on_part(part)
    profiles = []
    for name in names:
        item = sketches.get(name)
        if item is None:
            return False
        sketch, plane = item
        profiles.append(_sketch_correspondence_profile(sketch, plane))
    if any(profile is None for profile in profiles):
        return False

    try:
        return _loft_correspondence_walk(profiles)
    except CorrespondenceError:
        return False
    except GeometryHashError:
        return False


def feature_geometry_hash(node, part=None, *, resolved=None) -> str:
    """A hex digest over one feature's kind, name and evaluated inputs.

    The name is in it because face identifiers derive from it, so
    renaming a feature really does change what the part's faces are
    called — and a drawing that references them cares.

    Called on a feature that belongs to ``part``, the return is the
    name-keyed view: that feature's own digest when the name is unique,
    and the combination of every feature with that name when it is not.
    The view therefore moves when any same-named feature moves. A
    caller that already has the occurrence digest passes it through
    ``resolved`` and gets this feature's own digest back; that is how
    :func:`part_geometry_hash` writes one line per feature.

    ``resolved`` maps already-hashed feature names to their digests, so
    a parameter naming another feature folds in that feature's hash
    rather than only its name. Omitted, it is computed from ``part`` in
    build order.
    """
    if resolved is not None:
        return _feature_digest(node, resolved)
    if part is None:
        return _feature_digest(node, {})
    nodes, _own, name_view = _walk_feature_digests(part)
    for candidate in nodes:
        if candidate is node:
            return name_view[getattr(node, 'name', '')]
    # Not in this part: hash against the part's name-keyed view, the
    # same inputs the old walk produced once it had passed every node.
    return _feature_digest(node, name_view)


# ── Faces ─────────────────────────────────────────────────────────────────────

def _d1_face_line(face) -> str:
    """§C4's canonical line, unchanged.

    Kept verbatim so the naming half of the hash is the one the design
    doc specified, and so a reader can see exactly what was added to it.
    """
    provenance = ','.join(str(p) for p in (face.provenance or ()))
    status = face.status.name if isinstance(face.status, FaceStatus) \
        else str(face.status)
    return (f'{face.identifier}|{face.alias or ""}|{status}|'
            f'{face.created_by}|provenance:[{provenance}]')


def face_geometry_hash(face, part, *, feature_hashes=None) -> str:
    """A hex digest for one named face: its §C4 line plus its geometry.

    The geometry comes from the feature that created it — that feature's
    parameters are what decide where the face is and how big. Two faces
    of the same feature therefore move together, which is right: a
    change to the feature moves both. The lookup is by the creating
    feature's name. When several features share that name, the origin
    is the combination of all of them, so the face moves when any of
    them does. A unique name still contributes that feature's own digest.

    ``feature_hashes`` is the map :func:`geometry_hash_components`
    already built, passed in so a whole-part sweep does not re-hash
    every feature once per face.
    """
    if feature_hashes is None:
        feature_hashes = geometry_hash_components(part)['features']
    origin = feature_hashes.get(face.created_by, '')
    payload = f'{_d1_face_line(face)}\nfeature|{face.created_by}|{origin}'
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


# ── The whole part ────────────────────────────────────────────────────────────

def _hash_components(part) -> tuple[list, list[str], dict]:
    """One walk: nodes, per-feature digests, and the public component map.

    ``features`` in the map is the name-keyed view. ``own`` is parallel
    to ``nodes`` and is what the part hash writes, one line per feature.
    """
    nodes, own, features = _walk_feature_digests(part)
    faces = {}
    ensure = getattr(part, '_ensure_face_registry', None)
    if callable(ensure):
        ensure()
    registry = getattr(part, '_face_registry', None)
    if registry is not None:
        for face in registry.all_faces():
            faces[face.identifier] = face_geometry_hash(
                face, part, feature_hashes=features)
    return nodes, own, {'features': features, 'faces': faces}


def geometry_hash_components(part) -> dict:
    """``{'features': {...}, 'faces': {...}}`` — the parts of the total.

    This is what makes "which drawings does this change affect"
    answerable without a second scheme: a drawing names faces, so
    comparing this map's ``faces`` between two builds gives exactly the
    set of referenced faces whose geometry moved.

    ``features`` is keyed by name. A unique name maps to that feature's
    own digest. A repeated name maps to the combination of every
    feature with that name, so the entry moves when any of them does.
    The part hash does not read this map back: it writes each feature's
    own digest, in build order.

    Faces of every status are included, not just ACTIVE. A face that
    became REMOVED is a change a drawing referencing it very much needs
    to see.
    """
    _nodes, _own, components = _hash_components(part)
    return components


def _active_rollback_index(part):
    """Feature index the rollback bar is parked on, or None.

    ``None`` — the bar is up, which is every part that has not called
    ``rollback_to`` — is omitted from the canonical form entirely.
    Encoding a sentinel for "no bar" would move every existing hash,
    and a unique-name part with no rollback active has to stay
    byte-identical to v1. A pin of the hash taken at one parking
    point does not match the hash at another, including the bar
    being up.
    """
    index = getattr(part, '_rollback_index', None)
    if index is None:
        return None
    return int(index)


def _host_triple(vec, *, where: str) -> str:
    """``(x,y,z)`` with each component ``_num(round(v, 9))`` (N1)."""
    values = [float(v) for v in vec]
    if len(values) != 3:
        raise GeometryHashError(
            f'{where}: host frame component must be a 3-vector, '
            f'got {len(values)} values.'
        )
    parts = [_num(round(v, 9), where=where) for v in values]
    return f'({parts[0]},{parts[1]},{parts[2]})'


def _host_digest_line(node) -> str | None:
    """Sketch digest line for a host ``ContextHandle`` (N2), or None.

    Appended only when ``source_kind == 'host'`` on a sketch node.
    Origin, normal, and x-axis are the posed frame stored on the
    plane (identity ``pose_frame`` while ``Part.set_pose`` is not
    on main).
    """
    if getattr(node, 'kind', None) != 'sketch':
        return None
    if getattr(node, 'source_kind', None) != 'host':
        return None
    params = getattr(node, 'params', None) or {}
    plane = params.get('plane_obj')
    slot = (
        getattr(plane, 'name', None)
        or params.get('plane')
        or ''
    )
    instance = getattr(node, 'source_instance', None) or ''
    ident = getattr(node, 'source_id', None) or ''
    kind = (
        getattr(node, 'source_handle_kind', None)
        or getattr(plane, 'source_handle_kind', None)
        or 'face'
    )
    frame = getattr(plane, 'frame', None) if plane is not None else None
    origin = getattr(frame, 'origin', None)
    normal = getattr(frame, 'normal', None)
    x_axis = getattr(frame, 'ax_x', None)
    if origin is None or normal is None or x_axis is None:
        raise GeometryHashError(
            f'feature {getattr(node, "name", "")!r}: host source kind '
            f'has no posed frame to hash.'
        )
    where = f'feature {getattr(node, "name", "")!r} host frame'
    return (
        f'host|{slot}|{instance}|{ident}|{kind}|'
        f'o={_host_triple(origin, where=where)}|'
        f'n={_host_triple(normal, where=where)}|'
        f'x={_host_triple(x_axis, where=where)}'
    )


def part_geometry_hash(part) -> str:
    """``'sha256:<hex>'`` for the whole part.

    Composed from the components above: one line per feature, in
    **build order**, carrying that feature's own digest. Reordering
    features is a different part. The line still names the feature,
    because a rename is a change, but the name is not the lookup key —
    two features with one name contribute two digests. A rollback bar
    adds ``rollback|<index>`` after the header, and only then: the bar
    being up leaves the canonical form unchanged.     Face hashes are
    sorted by identifier, because their registry order is an
    implementation detail. Imported-part hashes include those
    identifiers (``Imported.plane_0``, …): a rename is a
    different part. The import node's ``s1_naming`` version is
    not in the feature digest, so a writer stamping v2 on a
    new import does not move a v1 pin by itself.

    The version in the header is :data:`GEOMETRY_HASH_VERSION`. The
    occurrence-indexed identity fix deliberately left it at 1: a
    unique-name part with the bar up is byte-identical to v1, and a
    repeated-name part's v1 hash was wrong, so its old pin reads stale
    on purpose. Any future encoding change that moves a unique-name
    hash MUST bump the version.
    """
    if getattr(part, '_host_geometry_uncacheable', False):
        raise GeometryHashError(
            'a host part_geometry_hash raised GeometryHashError; '
            'this child is uncacheable'
        )
    nodes, own, components = _hash_components(part)
    faces = components['faces']

    lines = [f'kenforma-geometry-hash|v{GEOMETRY_HASH_VERSION}']
    rollback = _active_rollback_index(part)
    if rollback is not None:
        lines.append(f'rollback|{rollback}')
    for node, digest in zip(nodes, own):
        lines.append(f'feature|{node.name}|{digest}')
    for identifier in sorted(faces):
        lines.append(f'face|{identifier}|{faces[identifier]}')

    digest = hashlib.sha256('\n'.join(lines).encode('utf-8')).hexdigest()
    return f'sha256:{digest}'


def prefix_geometry_hashes(part) -> list[str]:
    """One hex digest per feature: the prefix ``0..i`` inclusive.

    Faces are omitted. A later feature's registry entries must not
    move an earlier checkpoint. An edit at feature *K* moves the
    digest for every ``i >= K`` and leaves ``i < K`` unchanged.

    The header is ``kenforma-geometry-hash|v{version}|prefix``. Each
    feature appends ``feature|{name}|{own digest}`` in build order.
    ``through`` is implicit in the number of feature lines, so two
    parts that share features ``0..K`` share the *K*-th digest.
    """
    nodes, own, _resolved = _walk_feature_digests(part)
    hasher = hashlib.sha256()
    hasher.update(
        f'kenforma-geometry-hash|v{GEOMETRY_HASH_VERSION}|prefix\n'.encode(
            'utf-8',
        ),
    )
    out: list[str] = []
    for node, digest in zip(nodes, own):
        hasher.update(f'feature|{node.name}|{digest}\n'.encode('utf-8'))
        out.append(hasher.copy().hexdigest())
    return out


def prefix_geometry_hash(part, through: int, *, hashes: list[str] | None = None
                        ) -> str:
    """Hex digest of features ``0..through`` inclusive.

    See :func:`prefix_geometry_hashes`. ``through`` is an index into
    ``part._features``, the same index
    :func:`kenforma.part.feature_names.occurrence_of` returns. Out of
    range raises ``IndexError``. Pass ``hashes`` to reuse one
    :func:`prefix_geometry_hashes` walk.
    """
    if hashes is None:
        hashes = prefix_geometry_hashes(part)
    return hashes[through]
