"""Extracted helper module `_aidl_core_3` (Wave 6A monolith burn-down)."""

from __future__ import annotations

from typing import Optional

from kenforma.solver import aidl as _aidl


def _is_emittable_tangent_pair(a, b) -> bool:
    """Circle–line or circle–circle. Arcs / equation curves stay skipped."""
    circle_line = (
        isinstance(a, _aidl.SketchCircle) and isinstance(b, _aidl.SketchLine)
    ) or (
        isinstance(a, _aidl.SketchLine) and isinstance(b, _aidl.SketchCircle)
    )
    circle_circle = (
        isinstance(a, _aidl.SketchCircle) and isinstance(b, _aidl.SketchCircle)
    )
    return circle_line or circle_circle


def _emit_on_curve(expr) -> Optional[str]:
    """AIDL spells point-on-curve as Coincident(point, curve).

    Do not invent ``AddConstraint(OnCurve)`` / ``PointOn`` —
    Coincident is the established emit shape. Authored
    OnCurve / PointOn consume lives on the solve path.
    """
    if expr.lhs is None or expr.rhs is None:
        return None
    point = _aidl._unwrap(expr.lhs)
    curve = _aidl._unwrap(expr.rhs)
    if not isinstance(point, _aidl.SketchPoint):
        return None
    if not isinstance(curve, (_aidl.SketchLine, _aidl.SketchCircle)):
        return None
    # Kenforma SketchArc emit stays skipped — start / end
    # are not named points, and minting them would invent
    # geometry. Do not invent AddConstraint(OnCurve).
    return f'AddConstraint(Coincident({_aidl._ref(point)}, {_aidl._ref(curve)}))'


def _emit_concentric(expr) -> Optional[str]:
    """Two-circle concentric is coincident centres (AIDL has no ctor)."""
    if expr.lhs is None or expr.rhs is None:
        return None
    a = _aidl._unwrap(expr.lhs)
    b = _aidl._unwrap(expr.rhs)
    if not (isinstance(a, _aidl.SketchCircle) and isinstance(b, _aidl.SketchCircle)):
        return None
    return (
        f'AddConstraint(Coincident({_aidl._ref(a.center)}, {_aidl._ref(b.center)}))'
    )


def _emit_fixed_point(expr) -> Optional[str]:
    """True-shaped when Geometry ``fixed=True`` can be written.

    The AddConstraint line is omitted — AIDL pins the point on the
    Geometry constructor (Jones et al.; deGravity/aidl ``fixed=``).
    Returning a sentinel string lets ``_is_emittable`` share this check
    without emitting ``Fixed``.
    """
    if expr.lhs is None:
        return None
    point = _aidl._unwrap(expr.lhs)
    if not isinstance(point, _aidl.SketchPoint):
        return None
    if not getattr(point, 'name', None):
        return None
    return 'fixed'


def _emit_radius(expr, units) -> Optional[str]:
    """Circle radius → AIDL ``Diameter`` (unary; value is 2r). Arcs skip.

    AIDL has no Radius ctor — do not invent
    ``AddConstraint(Radius)``. Authored Radius consume
    lives on the solve path.
    """
    if expr.lhs is None:
        return None
    value = expr.value if expr.value is not None else expr.rhs
    if value is None:
        return None
    entity = _aidl._unwrap(expr.lhs)
    if not isinstance(entity, _aidl.SketchCircle):
        return None
    if units is None:
        return 'diameter'
    if hasattr(value, 'to'):
        si = float(value.to(_aidl.meter).magnitude)
    else:
        si = float(units.wrap_float(float(value)).to(_aidl.meter).magnitude)
    span = _aidl._format_si_length(2.0 * si, units)
    return f'AddConstraint(Diameter({_aidl._ref(entity)}, {span}))'


def _length_value(expr):
    """Dimensional target of ``sk.length(L) == value``.

    ``ConstraintExpr.__eq__`` lands the span in both ``rhs`` and
    ``value`` (rhs was unused). A line that slipped into ``rhs``
    is not a length.
    """
    value = expr.value if expr.value is not None else expr.rhs
    if value is None:
        return None
    if isinstance(_aidl._unwrap(value), (_aidl.SketchPoint, _aidl.SketchLine, _aidl.SketchCircle)):
        return None
    return value


def _emit_length(expr, units) -> Optional[str]:
    """Line length → AIDL-ish ``Length`` (unary; value is the span).

    AIDL has no Length ctor (Jones et al.; deGravity/aidl). Kenforma
    spells it like ``Diameter``. Arcs and a missing ``== value`` skip.
    """
    if expr.lhs is None:
        return None
    value = _aidl._length_value(expr)
    if value is None:
        return None
    entity = _aidl._unwrap(expr.lhs)
    if not isinstance(entity, _aidl.SketchLine):
        return None
    if units is None:
        return 'length'
    span = _aidl._format_quantity(value, units)
    return f'AddConstraint(Length({_aidl._ref(entity)}, {span}))'


def _angle_value(expr):
    """Dimensional target of ``sk.angle(...) == theta``.

    Two-line form keeps the second line in ``rhs`` and the angle in
    ``value``. Unary from-+X puts the angle in both (rhs was unused).
    """
    value = expr.value
    if value is None:
        rhs = expr.rhs
        if rhs is None:
            return None
        if isinstance(_aidl._unwrap(rhs), (_aidl.SketchPoint, _aidl.SketchLine, _aidl.SketchCircle)):
            return None
        return rhs
    if isinstance(_aidl._unwrap(value), (_aidl.SketchPoint, _aidl.SketchLine, _aidl.SketchCircle)):
        return None
    return value


def _angle_second_line(expr):
    """Second line of ``sk.angle(a, b)``, or None for unary from-+X."""
    if expr.rhs is None:
        return None
    line = _aidl._unwrap(expr.rhs)
    if isinstance(line, _aidl.SketchLine):
        return line
    return None


def _emit_angle(expr, units) -> Optional[str]:
    """Two-line angle → AIDL ``Angle(L1, L2, theta)`` (Jones et al.).

    Unary ``sk.angle(L) == theta`` (from +X) is ``Angle(L, theta)``.
    A missing ``== value`` skips. Emit does not pick clockwise vs
    counter-clockwise — AIDL defers that to the solver.
    """
    if expr.lhs is None:
        return None
    line_a = _aidl._unwrap(expr.lhs)
    if not isinstance(line_a, _aidl.SketchLine):
        return None
    value = _aidl._angle_value(expr)
    if value is None:
        return None
    if units is None:
        return 'angle'
    theta = _aidl._format_angle_quantity(value, units)
    line_b = _aidl._angle_second_line(expr)
    if line_b is not None:
        return (
            f'AddConstraint(Angle({_aidl._ref(line_a)}, {_aidl._ref(line_b)}, {theta}))'
        )
    return f'AddConstraint(Angle({_aidl._ref(line_a)}, {theta}))'


def _unwrap(entity):
    while isinstance(entity, _aidl.SketchConstruction):
        entity = entity.underlying
    return entity


def _ref(entity) -> str:
    entity = _aidl._unwrap(entity)
    name = getattr(entity, 'name', None)
    if not name:
        raise TypeError(
            f'AIDL emit needs a named entity, got {type(entity).__name__}'
        )
    if _aidl._is_ident(name):
        return name
    return _aidl._quote(name)


def _is_ident(name: str) -> bool:
    return name.isidentifier() and not _aidl.keyword.iskeyword(name)


def _quote(name: str) -> str:
    return '"' + name.replace('\\', '\\\\').replace('"', '\\"') + '"'


def _unit_token(unit) -> str:
    for candidate, token in _aidl._UNIT_TOKENS:
        if unit == candidate:
            return token
    return str(unit)


def _format_mag(value: float) -> str:
    if abs(value - round(value)) < 1e-9:
        return f'{float(round(value)):.1f}'
    return f'{value:.6g}'


def _format_si_length(si_meters: float, units) -> str:
    mag = float(_aidl.Q_(si_meters, _aidl.meter).to(units.length).magnitude)
    return f'{_aidl._format_mag(mag)} * {_aidl._unit_token(units.length)}'


def _format_quantity(value, units) -> str:
    if hasattr(value, 'to'):
        mag = float(value.to(units.length).magnitude)
    else:
        mag = float(units.wrap_float(float(value)).to(units.length).magnitude)
    return f'{_aidl._format_mag(mag)} * {_aidl._unit_token(units.length)}'


def _format_angle_quantity(value, units) -> str:
    """Angle Quantity (or bare number in the ambient angle unit)."""
    if hasattr(value, 'to'):
        mag = float(value.to(units.angle).magnitude)
    else:
        mag = float(_aidl.Q_(float(value), units.angle).to(units.angle).magnitude)
    return f'{_aidl._format_mag(mag)} * {_aidl._unit_token(units.angle)}'


def _emit_compositional(expr, grouped_names, units=None) -> Optional[str]:
    """AIDL ``Above`` / ``LeftOf`` / ``Taller`` / ``Inside`` / ``Centered``.

    Sketch Above / LeftOf write an optional third length when the
    author supplied a nonzero min-gap. Sketch Taller / Inside
    write an optional third length when the author supplied a
    nonzero size-delta / clearance. Two-arg stays the flush
    hinge — the length is never invented. Centered stays two-arg
    (midplane equality; a size is not invented).
    """
    ctor = _aidl._COMPOSITIONAL.get(expr.kind)
    if ctor is None or expr.lhs is None or expr.rhs is None:
        return None
    a = _aidl._unwrap(expr.lhs)
    b = _aidl._unwrap(expr.rhs)
    if not _aidl._is_compositional_entity(a) or not _aidl._is_compositional_entity(b):
        return None
    left = _aidl._compositional_ref(a, grouped_names)
    right = _aidl._compositional_ref(b, grouped_names)
    if left == right:
        left = _aidl._ref(a)
        right = _aidl._ref(b)
    gap = _aidl._authored_sketch_gap(expr, units)
    if gap is None:
        return f'AddConstraint({ctor}({left}, {right}))'
    return f'AddConstraint({ctor}({left}, {right}, {gap}))'


def _authored_sketch_gap(expr, units) -> Optional[str]:
    """Optional third-arg length from an authored sketch min-gap.

    Paper AIDL Above / LeftOf / Taller / Inside are two-arg.
    Kenforma writes the authored Quantity only when it is a
    nonzero length (min-gap, size-delta, or nest clearance).
    A missing third argument stays the flush hinge — the length
    is never invented. Centered has no size-distance.
    """
    if expr.kind not in ('above', 'left_of', 'taller', 'inside'):
        return None
    value = expr.value
    if value is None or not hasattr(value, 'to'):
        return None
    try:
        si = float(value.to(_aidl.meter).magnitude)
    except Exception:
        return None
    if abs(si) <= _aidl._SIZE_EPS_SI:
        return None
    if units is None:
        units = _aidl.UnitSystem(_aidl.inch, _aidl.degree)
    return _aidl._format_quantity(value, units)


def _is_compositional_entity(entity) -> bool:
    """Named point / line / circle. Arcs and equation curves skip."""
    name = getattr(entity, 'name', None)
    if not name:
        return False
    return isinstance(entity, (_aidl.SketchPoint, _aidl.SketchLine, _aidl.SketchCircle))


def _compositional_ref(entity, grouped_names) -> str:
    """Structure child ident when the operand lives in that group."""
    name = getattr(_aidl._unwrap(entity), 'name', None)
    if grouped_names and name:
        for i, names in enumerate(grouped_names):
            if name in names:
                return f'g{i}'
    return _aidl._ref(entity)


def _emit_parent_compositional(sketch, grouped_names) -> list[str]:
    """Compositional lines after Structure children, on the parent Solid."""
    lines: list[str] = []
    for expr in sketch.constraints:
        if expr.kind not in _aidl._COMPOSITIONAL:
            continue
        emitted = _aidl._emit_compositional(expr, grouped_names, sketch._units)
        if emitted is not None:
            lines.append(emitted)
    return lines


def _emit_part(part) -> str:
    """``Solid`` plus ``Hole`` children for ``Part.hole`` stamps."""
    return '\n'.join(_aidl._part_lines(part)) + '\n'


def _part_lines(part) -> list[str]:
    """Rows of a ``Solid`` program (root ctor included)."""
    units = part.units
    sketches = _aidl._part_sketches(part)
    holes = _aidl._hole_bore_features(part)
    hole_sketch_names = _aidl._hole_child_sketch_names(part, holes)

    lines = [f'Solid({_aidl._quote(part.name)})']
    for feat in part.features:
        if feat.kind != 'sketch':
            continue
        sk = feat.params.get('sketch')
        if sk is None or getattr(sk, 'name', None) in hole_sketch_names:
            continue
        _aidl._append_sketch_body(lines, sk, units)

    for i, feat in enumerate(holes):
        ident = feat.name if _aidl._is_ident(feat.name) else f'h{i}'
        lines.append(f'{ident} = Hole({_aidl._quote(feat.name)})')
        body: list[str] = []
        _aidl._append_hole_child_sketches(body, sketches, part, feat, units)
        if body:
            lines.append(f'with {ident}:')
            lines.extend(f'    {row}' for row in body)
    return lines


def _emit_assembly(assembly) -> str:
    """Root ``Assembly``; Solid / nested Assembly / Drawing children."""
    return '\n'.join(_aidl._assembly_lines(assembly)) + '\n'
