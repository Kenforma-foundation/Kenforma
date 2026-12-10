"""Part custom-property table and sketch-dimension links.

A14: ``part.set_prop('Width', 20*mm)`` stores a Quantity;
``part.prop('Width')`` is a live :class:`PropertyRef` that a
dimensional constraint can take:

    sk.constrain(sk.distance(a, b) == part.prop('Width'))

The table is a save-format extension of :meth:`Part.to_dict`. Old
dumps omit ``property_format`` / ``properties`` and load as an
empty table. A reader that sees ``property_format`` greater than
:data:`PROPERTY_FORMAT` refuses. Quantity cells reuse
:func:`kenforma.part.configuration.encode_override_value`.
"""

from __future__ import annotations

import math

from kenforma.part.configuration import (
    decode_override_value,
    encode_override_value,
)


PROPERTY_FORMAT = 1

UNKNOWN_PROPERTY = 'Unknown part property {name!r}.'
PROPERTY_NOT_NUMERIC = (
    'Part.set_prop({name!r}, ...) requires a numeric Quantity '
    '(length or angle, e.g. 20 * mm), got {got}.'
)
PROPERTY_UNIT_MISMATCH_LENGTH = (
    'Property {name!r} is an angle; a length dimension requires a '
    'length Quantity (e.g. 20 * mm).'
)
PROPERTY_UNIT_MISMATCH_ANGLE = (
    'Property {name!r} is a length; an angle dimension requires an '
    'angle Quantity (e.g. 45 * degree).'
)
PROPERTY_FORMAT_UNSUPPORTED = (
    'Property table format {got} is not supported '
    f'(expected {PROPERTY_FORMAT}).'
)
PROPERTY_NAME_REFUSAL = (
    'Part.set_prop() requires a property name string, got {got}.'
)

LENGTH_KINDS = frozenset({
    'length', 'distance', 'radius', 'length_difference',
    'above', 'left_of', 'taller', 'inside',
})
ANGLE_KINDS = frozenset({
    'angle', 'start_angle', 'sweep_angle',
})
DIMENSION_NEED = {
    **{kind: 'length' for kind in LENGTH_KINDS},
    **{kind: 'angle' for kind in ANGLE_KINDS},
}

#: Sketch origin is a reserved datum; ``_points.get('origin')`` refuses.
_ORIGIN_NAMES = frozenset({'origin', 'sk.origin'})


def _is_origin_name(name) -> bool:
    return name in _ORIGIN_NAMES


def require_property_format(payload) -> int:
    """Return the dump format. Missing is 0 (old files)."""
    if not isinstance(payload, dict):
        return 0
    raw = payload.get('property_format')
    if raw is None:
        return 0
    try:
        got = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            PROPERTY_FORMAT_UNSUPPORTED.format(got=repr(raw))
        ) from exc
    if got > PROPERTY_FORMAT:
        raise ValueError(PROPERTY_FORMAT_UNSUPPORTED.format(got=got))
    return got


def require_prop_name(name) -> str:
    if not isinstance(name, str) or not name:
        raise TypeError(
            PROPERTY_NAME_REFUSAL.format(got=type(name).__name__)
        )
    return name


def is_length_qty(value) -> bool:
    check = getattr(value, 'check', None)
    if not callable(check):
        return False
    try:
        return bool(check('[length]'))
    except Exception:
        return False


def is_angle_qty(value) -> bool:
    """True for a Quantity that converts to radian and names an angle unit.

    Pint treats degree/radian as dimensionless, so ``check('[angle]')``
    is not defined on this registry. A bare dimensionless Quantity
    (``Q_(1, '')``) also converts to radian and is not an angle.
    """
    to = getattr(value, 'to', None)
    if not callable(to):
        return False
    try:
        from kenforma.units import radian
        to(radian)
    except Exception:
        return False
    if is_length_qty(value):
        return False
    units = getattr(value, 'units', None)
    if units is None:
        return False
    try:
        text = f'{units:~P}'
    except Exception:
        text = str(units)
    return bool(text) and text != 'dimensionless'


def require_numeric_quantity(name, value):
    """Refuse anything that is not a length or angle Quantity."""
    if is_length_qty(value) or is_angle_qty(value):
        return value
    got = type(value).__name__
    dim = getattr(value, 'dimensionality', None)
    if dim is not None:
        got = str(dim)
    raise TypeError(PROPERTY_NOT_NUMERIC.format(name=name, got=got))


def unit_mismatch_message(name: str, need: str) -> str:
    if need == 'length':
        return PROPERTY_UNIT_MISMATCH_LENGTH.format(name=name)
    return PROPERTY_UNIT_MISMATCH_ANGLE.format(name=name)


def property_links_from_sketch(sketch) -> list:
    """``[{index, name}, ...]`` for constraints whose value is a property."""
    links = []
    for index, expr in enumerate(getattr(sketch, '_constraints', ()) or ()):
        ref = property_ref_of(expr)
        if ref is None:
            continue
        links.append({'index': int(index), 'name': ref.name})
    return links


def property_ref_of(expr):
    """The :class:`PropertyRef` on ``value`` or ``rhs``, if any."""
    for slot in (getattr(expr, 'value', None), getattr(expr, 'rhs', None)):
        if getattr(slot, 'is_part_property', False):
            return slot
    return None


def apply_sketch_property_links(sketch, payload, part) -> None:
    """Restore ``property_links`` from a :meth:`Sketch.to_dict` dump.

    Missing ``property_format`` / ``property_links`` is a no-op (old
    files). A format newer than this reader is refused.
    """
    if not payload:
        return
    require_property_format(payload)
    links = payload.get('property_links') if isinstance(payload, dict) else None
    if not links:
        return
    constraints = list(getattr(sketch, '_constraints', ()) or ())
    for rec in links:
        if not isinstance(rec, dict):
            continue
        try:
            index = int(rec['index'])
        except (KeyError, TypeError, ValueError):
            continue
        name = rec.get('name')
        if not isinstance(name, str) or not name:
            continue
        if index < 0 or index >= len(constraints):
            continue
        expr = constraints[index]
        ref = part.prop(name)
        expr.value = ref
        if expr.kind in ('length', 'radius', 'start_angle', 'sweep_angle'):
            if getattr(expr, 'rhs', None) is None or getattr(
                    expr.rhs, 'is_part_property', False):
                expr.rhs = ref
        ref.require_dimension(expr.kind)


def _named_movable_points(sketch) -> dict:
    """User sketch points keyed by name. Origin is not writable here."""
    store = getattr(sketch, '_points', None)
    if store is None:
        return {}
    named = {}
    for name, point in store.items():
        if _is_origin_name(name) or _is_origin_name(getattr(point, 'name', None)):
            continue
        if not hasattr(point, '_x_si') or not hasattr(point, '_y_si'):
            continue
        named[name] = point
    return named


def _xy_si(xy):
    """``(x, y)`` SI floats, or ``None`` if malformed or non-finite."""
    try:
        x, y = xy
    except (TypeError, ValueError):
        return None
    try:
        x = float(x)
        y = float(y)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(x) and math.isfinite(y)):
        return None
    return x, y


def _solved_position_writes(sketch, result):
    """``[(point, x_si, y_si), ...]`` to publish, or ``None`` to skip.

    A failed / non-converged solve returns ``None``. Every positions
    entry must be well-formed and finite, and every movable point
    must be present. One missing, malformed, or non-finite entry
    skips the whole sketch so the last valid geometry is untouched.
    """
    if not getattr(result, 'converged', False):
        return None
    positions = getattr(result, 'positions', None)
    if not isinstance(positions, dict):
        return None
    for _name, xy in positions.items():
        if _xy_si(xy) is None:
            return None
    named = _named_movable_points(sketch)
    writes = []
    for name, point in named.items():
        if name not in positions:
            return None
        xy = _xy_si(positions[name])
        if xy is None:
            return None
        writes.append((point, xy[0], xy[1]))
    return writes


def _store_sketch_system_status(sketch, status) -> None:
    """Same publish as ``ConstraintSolver._store_system_status``."""
    if status is None:
        return
    try:
        sketch._system_status = status
    except (AttributeError, TypeError):
        pass


def _publish_solved_positions(sketch, result) -> bool:
    """Write solved SI positions onto sketch points.

    Returns True when a converged, complete result was applied.
    False leaves every coordinate as it was (failed solve, missing
    or malformed entry, non-finite, or nothing to write). After a
    failed solve the property table may already hold the new value;
    this helper does not roll that back. Assignments are rolled back
    if any write raises, so a sketch never keeps a partial set of
    new coordinates. A successful write refreshes ``_system_status``.
    """
    writes = _solved_position_writes(sketch, result)
    if not writes:
        return False
    previous = [(point, point._x_si, point._y_si) for point, _x, _y in writes]
    try:
        for point, x, y in writes:
            point._x_si = x
            point._y_si = y
    except Exception:
        for point, x, y in previous:
            point._x_si = x
            point._y_si = y
        raise
    _store_sketch_system_status(
        sketch, getattr(result, 'system_status', None))
    return True


def _mark_sketch_feature_dirty(part, sketch) -> None:
    """Mark the sketch feature node dirty after geometry moves."""
    for node in getattr(part, '_features', ()) or ():
        stored = (getattr(node, 'params', None) or {}).get('sketch')
        if stored is not sketch:
            continue
        mark = getattr(node, 'mark_dirty', None)
        if callable(mark):
            mark()


class PropertyRef:
    """Live link to a part custom property, usable as a dimension value.

    Duck-typed through ``is_part_property`` / ``resolve_for`` /
    ``require_dimension`` so sketch and solver do not import
    :mod:`kenforma.part`.
    """

    is_part_property = True

    def __init__(self, name: str, part=None):
        self.name = name
        self._part = part

    def quantity(self):
        """Current Quantity in the part table. Unknown is refused."""
        table = getattr(self._part, '_properties', None)
        if not table or self.name not in table:
            raise ValueError(UNKNOWN_PROPERTY.format(name=self.name))
        return table[self.name]

    def resolve_for(self, need: str):
        """Quantity for a length or angle residual, or the unit refusal."""
        qty = self.quantity()
        if need == 'length' and not is_length_qty(qty):
            raise TypeError(unit_mismatch_message(self.name, 'length'))
        if need == 'angle' and not is_angle_qty(qty):
            raise TypeError(unit_mismatch_message(self.name, 'angle'))
        return qty

    def require_dimension(self, kind: str) -> None:
        need = DIMENSION_NEED.get(kind)
        if need is not None:
            self.resolve_for(need)

    def to(self, unit):
        return self.quantity().to(unit)

    def to_base_units(self):
        return self.quantity().to_base_units()

    @property
    def magnitude(self):
        return self.quantity().magnitude

    @property
    def units(self):
        return self.quantity().units

    @property
    def dimensionality(self):
        return self.quantity().dimensionality

    def __repr__(self) -> str:
        return f'PropertyRef({self.name!r})'


class PropertyMixin:
    """Custom-property table on a Part."""

    def _init_properties(self) -> None:
        self._properties: dict = {}

    def _migrate_properties(self) -> None:
        """Fill a missing table so a pre-A14 pickle loads."""
        data = self.__dict__
        data.setdefault('_properties', {})
        self._rebind_property_refs()

    def _rebind_property_refs(self) -> None:
        """Point stored refs at this Part after pickle / restore."""
        for _sk, _expr, slot in self._iter_sketch_property_exprs():
            slot._part = self

    def _iter_sketch_property_exprs(self, name=None):
        for node in getattr(self, '_features', ()) or ():
            if getattr(node, 'kind', None) != 'sketch':
                continue
            sketch = (getattr(node, 'params', None) or {}).get('sketch')
            if sketch is None:
                continue
            for expr in getattr(sketch, '_constraints', None) or ():
                ref = property_ref_of(expr)
                if ref is None:
                    continue
                if name is not None and ref.name != name:
                    continue
                yield sketch, expr, ref

    def _assert_prop_links_accept(self, name: str, qty) -> None:
        for _sk, expr, _ref in self._iter_sketch_property_exprs(name):
            need = DIMENSION_NEED.get(expr.kind)
            if need == 'length' and not is_length_qty(qty):
                raise TypeError(unit_mismatch_message(name, 'length'))
            if need == 'angle' and not is_angle_qty(qty):
                raise TypeError(unit_mismatch_message(name, 'angle'))

    def _resolve_property_sketches(self, name: str) -> None:
        from kenforma.solver import ConstraintSolver

        solver = ConstraintSolver()
        seen: set[int] = set()
        for sketch, _expr, ref in self._iter_sketch_property_exprs(name):
            ref._part = self
            ident = id(sketch)
            if ident in seen:
                continue
            seen.add(ident)
            result = solver.solve(sketch)
            if _publish_solved_positions(sketch, result):
                _mark_sketch_feature_dirty(self, sketch)

    def set_prop(self, name, value):
        """Store a length or angle Quantity on the part.

        Linked sketches are re-solved after the write. A converged
        solve publishes point positions onto the sketch entities so
        later profile extraction and rebuild see the new shape. A
        non-numeric value, or a unit that would break an existing
        length/angle link, is refused and the table is unchanged. A
        failed or overconstrained solve does not move coordinates:
        the property value updates but the geometry keeps its last
        valid state.
        """
        name = require_prop_name(name)
        qty = require_numeric_quantity(name, value)
        self._assert_prop_links_accept(name, qty)
        table = getattr(self, '_properties', None)
        if table is None:
            table = {}
            self._properties = table
        table[name] = qty
        self._resolve_property_sketches(name)
        return self.prop(name)

    def prop(self, name) -> PropertyRef:
        """Live link to ``name``. Unknown names are refused."""
        name = require_prop_name(name)
        table = getattr(self, '_properties', None) or {}
        if name not in table:
            raise ValueError(UNKNOWN_PROPERTY.format(name=name))
        return PropertyRef(name, part=self)

    def property_table(self) -> dict:
        """Copy of the custom-property table (name → Quantity)."""
        table = getattr(self, '_properties', None) or {}
        return dict(table)

    def _attach_properties_dump(self, dumped: dict) -> None:
        """Write ``property_format`` / ``properties`` when the table is used."""
        table = self.property_table()
        if not table:
            return
        dumped['property_format'] = PROPERTY_FORMAT
        dumped['properties'] = {
            name: encode_override_value(value)
            for name, value in table.items()
        }

    def load_properties(self, payload) -> None:
        """Restore :meth:`to_dict` properties. Missing is a no-op.

        Old files and old pickles have no ``property_format`` or
        ``properties`` key. A ``property_format`` newer than this
        reader is refused.
        """
        if not payload or not isinstance(payload, dict):
            return
        if 'property_format' not in payload and 'properties' not in payload:
            return
        require_property_format(payload)
        raw = payload.get('properties')
        if raw is None:
            self._properties = {}
            return
        if not isinstance(raw, dict):
            raise ValueError(
                PROPERTY_FORMAT_UNSUPPORTED.format(got=type(raw).__name__)
            )
        table = {}
        for name, stored in raw.items():
            key = require_prop_name(name)
            qty = decode_override_value(stored)
            table[key] = require_numeric_quantity(key, qty)
        self._properties = table
        self._rebind_property_refs()
