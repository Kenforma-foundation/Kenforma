"""Extracted helper module `_aidl_core_2` (Wave 6A monolith burn-down)."""

from __future__ import annotations

from typing import Optional

from kenforma.solver import aidl as _aidl


def _emit_sketch(sketch) -> str:
    units = sketch._units
    referenced = _aidl._referenced_names(sketch)
    fixed = _aidl._fixed_point_names(sketch)
    groups = _aidl._structure_groups(sketch)
    if len(groups) >= 2:
        return _aidl._emit_structures(sketch, units, referenced, groups, fixed)
    return _aidl._emit_flat(sketch, units, referenced, fixed)


def _emit_flat(sketch, units, referenced, fixed) -> str:
    lines = [f'Solid({_aidl._quote(sketch.name)})']
    _aidl._append_entities(lines, sketch, units, referenced, names=None,
                     fixed=fixed)
    for expr in sketch.constraints:
        emitted = _aidl._emit_constraint(expr, units)
        if emitted is not None:
            lines.append(emitted)
    return '\n'.join(lines) + '\n'


def _emit_structures(sketch, units, referenced, groups, fixed) -> str:
    grouped_names = [_aidl._names_for_group(group) for group in groups]
    _aidl._attach_interior_lines(sketch, grouped_names)
    _aidl._attach_interior_circles(sketch, grouped_names)
    claimed = set().union(*grouped_names) if grouped_names else set()

    lines = [f'Solid({_aidl._quote(sketch.name)})']
    _aidl._append_entities(lines, sketch, units, referenced, names=claimed,
                     invert=True, fixed=fixed)
    for i, group in enumerate(groups):
        ident = f'g{i}'
        lines.append(f'{ident} = Structure({_aidl._quote(ident)})')
        lines.append(f'with {ident}:')
        body: list[str] = []
        _aidl._append_entities(body, sketch, units, referenced,
                         names=grouped_names[i], fixed=fixed)
        for expr in group:
            emitted = _aidl._emit_constraint(expr, units)
            if emitted is not None:
                body.append(emitted)
        lines.extend(f'    {row}' for row in body)
    lines.extend(_aidl._emit_parent_compositional(sketch, grouped_names))
    return '\n'.join(lines) + '\n'


def _append_entities(lines, sketch, units, referenced, names, invert=False,
                     fixed=None):
    fixed = fixed or set()
    for entity in sketch.entities:
        if isinstance(entity, _aidl.SketchPoint):
            if entity.name == 'origin' and 'origin' not in referenced:
                continue
            if names is not None and invert == (entity.name in names):
                continue
            lines.append(_aidl._emit_point(entity, units, entity.name in fixed))
        elif isinstance(entity, _aidl.SketchLine):
            if names is not None and invert == (entity.name in names):
                continue
            lines.append(_aidl._emit_line(entity))
        elif isinstance(entity, _aidl.SketchCircle):
            if names is not None and invert == (entity.name in names):
                continue
            lines.append(_aidl._emit_circle(entity, units))


def _referenced_names(sketch) -> set[str]:
    """Names a declaration or constraint operand will mention."""
    names: set[str] = set()
    for entity in sketch.entities:
        if isinstance(entity, _aidl.SketchLine):
            names.add(_aidl._unwrap(entity.start).name)
            names.add(_aidl._unwrap(entity.end).name)
        elif isinstance(entity, _aidl.SketchCircle):
            names.add(_aidl._unwrap(entity.center).name)
    for expr in sketch.constraints:
        if not _aidl._is_emittable(expr):
            continue
        names |= _aidl._names_for_grouping(expr)
    return names


def _operand_entities(expr):
    for side in (expr.lhs, expr.rhs):
        if side is not None:
            yield _aidl._unwrap(side)
    about = (expr.params or {}).get('about')
    if about is not None:
        yield _aidl._unwrap(about)


def _operand_names(expr) -> set[str]:
    names: set[str] = set()
    for entity in _aidl._operand_entities(expr):
        name = getattr(entity, 'name', None)
        if name:
            names.add(name)
    return names


def _names_for_grouping(expr) -> set[str]:
    """Operand names plus endpoints / centres of line or circle operands."""
    names = _aidl._operand_names(expr)
    for entity in _aidl._operand_entities(expr):
        if isinstance(entity, _aidl.SketchLine):
            start = getattr(_aidl._unwrap(entity.start), 'name', None)
            end = getattr(_aidl._unwrap(entity.end), 'name', None)
            if start:
                names.add(start)
            if end:
                names.add(end)
        elif isinstance(entity, _aidl.SketchCircle):
            center = getattr(_aidl._unwrap(entity.center), 'name', None)
            if center:
                names.add(center)
    return names


def _names_for_group(group) -> set[str]:
    names: set[str] = set()
    for expr in group:
        names |= _aidl._names_for_grouping(expr)
    return names


def _attach_interior_lines(sketch, grouped_names: list[set[str]]) -> None:
    """A line whose both ends sit in one group belongs to that group."""
    for names in grouped_names:
        for entity in sketch.entities:
            if not isinstance(entity, _aidl.SketchLine):
                continue
            start = getattr(_aidl._unwrap(entity.start), 'name', None)
            end = getattr(_aidl._unwrap(entity.end), 'name', None)
            if start in names and end in names:
                names.add(entity.name)


def _attach_interior_circles(sketch, grouped_names: list[set[str]]) -> None:
    """A circle whose centre sits in one group belongs to that group."""
    for names in grouped_names:
        for entity in sketch.entities:
            if not isinstance(entity, _aidl.SketchCircle):
                continue
            center = getattr(_aidl._unwrap(entity.center), 'name', None)
            if center in names:
                names.add(entity.name)


def _is_grouping(expr) -> bool:
    """True when this constraint joins a SolveSpace-style group.

    Compositional kinds sit on the parent Solid and name child
    Structures — they must not union the groups they relate.
    """
    return _aidl._is_emittable(expr) and expr.kind not in _aidl._COMPOSITIONAL


def _structure_groups(sketch) -> list[list]:
    """Connected components of grouping constraints (SolveSpace groups)."""
    emittable = [expr for expr in sketch.constraints if _aidl._is_grouping(expr)]
    if not emittable:
        return []

    parent: dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for i, expr in enumerate(emittable):
        node = f'#c{i}'
        find(node)
        names = _aidl._names_for_grouping(expr)
        if not names:
            continue
        first = next(iter(names))
        union(node, first)
        for name in names:
            union(first, name)

    groups: dict[str, list] = {}
    order: list[str] = []
    for i, expr in enumerate(emittable):
        key = find(f'#c{i}')
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(expr)
    return [groups[k] for k in order]


def _fixed_point_names(sketch) -> set[str]:
    """Names of points pinned by ``sk.fixed_point`` (Geometry ``fixed=``)."""
    names: set[str] = set()
    for expr in sketch.constraints:
        if expr.kind != 'fixed_point' or expr.lhs is None:
            continue
        entity = _aidl._unwrap(expr.lhs)
        name = getattr(entity, 'name', None)
        if name and isinstance(entity, _aidl.SketchPoint):
            names.add(name)
    return names


def _emit_point(point: _aidl.SketchPoint, units, fixed: bool = False) -> str:
    x = _aidl._format_si_length(point.x, units)
    y = _aidl._format_si_length(point.y, units)
    suffix = ', fixed=True' if fixed else ''
    if _aidl._is_ident(point.name):
        return f'{point.name} = Point(({x}, {y}){suffix})'
    return f'Point({_aidl._quote(point.name)}, {x}, {y}{suffix})'


def _emit_line(line: _aidl.SketchLine) -> str:
    start = _aidl._ref(line.start)
    end   = _aidl._ref(line.end)
    if _aidl._is_ident(line.name):
        return f'{line.name} = Line({start}, {end})'
    return f'Line({_aidl._quote(line.name)}, {start}, {end})'


def _emit_circle(circle: _aidl.SketchCircle, units) -> str:
    center = _aidl._ref(circle.center)
    radius = _aidl._format_si_length(circle.radius, units)
    if _aidl._is_ident(circle.name):
        return f'{circle.name} = Circle({center}, {radius})'
    return f'Circle({_aidl._quote(circle.name)}, {center}, {radius})'


def _is_emittable(expr) -> bool:
    """True when this slice will write an ``AddConstraint`` line."""
    if getattr(expr, 'is_reference', False):
        return False
    kind = expr.kind
    if kind not in _aidl.EMITTABLE_KINDS:
        return False
    if kind == 'distance':
        return (
            expr.lhs is not None
            and expr.rhs is not None
            and expr.value is not None
        )
    if kind == 'midpoint':
        return _aidl._emit_midpoint(expr) is not None
    if kind == 'symmetric':
        return _aidl._emit_symmetric(expr) is not None
    if kind == 'tangent':
        return _aidl._emit_tangent(expr) is not None
    if kind == 'on_curve':
        return _aidl._emit_on_curve(expr) is not None
    if kind == 'concentric':
        return _aidl._emit_concentric(expr) is not None
    if kind == 'fixed_point':
        return _aidl._emit_fixed_point(expr) is not None
    if kind == 'radius':
        return _aidl._emit_radius(expr, None) is not None
    if kind == 'length':
        return _aidl._emit_length(expr, None) is not None
    if kind == 'angle':
        return _aidl._emit_angle(expr, None) is not None
    if kind in _aidl._COMPOSITIONAL:
        return _aidl._emit_compositional(expr, None, None) is not None
    if kind in _aidl._UNARY:
        return expr.lhs is not None
    return expr.lhs is not None and expr.rhs is not None


def _emit_constraint(expr, units) -> Optional[str]:
    kind = expr.kind
    if not _aidl._is_emittable(expr):
        return None
    if kind == 'distance':
        return _aidl._emit_distance(expr, units)
    if kind == 'midpoint':
        return _aidl._emit_midpoint(expr)
    if kind == 'symmetric':
        return _aidl._emit_symmetric(expr)
    if kind == 'tangent':
        return _aidl._emit_tangent(expr)
    if kind == 'on_curve':
        return _aidl._emit_on_curve(expr)
    if kind == 'concentric':
        return _aidl._emit_concentric(expr)
    if kind == 'fixed_point':
        return None
    if kind == 'radius':
        return _aidl._emit_radius(expr, units)
    if kind == 'length':
        return _aidl._emit_length(expr, units)
    if kind == 'angle':
        return _aidl._emit_angle(expr, units)
    if kind in _aidl._COMPOSITIONAL:
        return _aidl._emit_compositional(expr, None, units)
    if kind in _aidl._UNARY:
        if expr.lhs is None:
            return None
        return f'AddConstraint({_aidl._CTOR[kind]}({_aidl._ref(expr.lhs)}))'
    if expr.lhs is None or expr.rhs is None:
        return None
    ctor = _aidl._CTOR[kind]
    return f'AddConstraint({ctor}({_aidl._ref(expr.lhs)}, {_aidl._ref(expr.rhs)}))'


def _emit_distance(expr, units) -> Optional[str]:
    if expr.lhs is None or expr.rhs is None or expr.value is None:
        return None
    span = _aidl._format_quantity(expr.value, units)
    return (
        f'AddConstraint(Equation(Distance({_aidl._ref(expr.lhs)}, '
        f'{_aidl._ref(expr.rhs)}) == {span}))'
    )


def _emit_midpoint(expr) -> Optional[str]:
    if expr.lhs is None or expr.rhs is None:
        return None
    point = _aidl._unwrap(expr.lhs)
    line = _aidl._unwrap(expr.rhs)
    if not (isinstance(point, _aidl.SketchPoint) and isinstance(line, _aidl.SketchLine)):
        return None
    return f'AddConstraint(AtMidpoint({_aidl._ref(point)}, {_aidl._ref(line)}))'


def _emit_symmetric(expr) -> Optional[str]:
    if expr.lhs is None or expr.rhs is None:
        return None
    a = _aidl._unwrap(expr.lhs)
    b = _aidl._unwrap(expr.rhs)
    about = _aidl._unwrap((expr.params or {}).get('about'))
    if not (isinstance(a, _aidl.SketchPoint) and
            isinstance(b, _aidl.SketchPoint) and
            isinstance(about, _aidl.SketchLine)):
        return None
    return (
        f'AddConstraint(Symmetric({_aidl._ref(a)}, {_aidl._ref(b)}, {_aidl._ref(about)}))'
    )


def _emit_tangent(expr) -> Optional[str]:
    if expr.lhs is None or expr.rhs is None:
        return None
    a = _aidl._unwrap(expr.lhs)
    b = _aidl._unwrap(expr.rhs)
    if _aidl._is_emittable_tangent_pair(a, b):
        return f'AddConstraint(Tangent({_aidl._ref(a)}, {_aidl._ref(b)}))'
    return None
