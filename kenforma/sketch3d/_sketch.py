"""Sketch3D — free 3D sketch on world XYZ."""

from __future__ import annotations

import copy
import sys
from typing import Optional, Sequence

import pint

from kenforma.color import ColorRegistry
from kenforma.sketch._base import ConstraintExpr, origin_from_frame
from kenforma.sketch3d._entities import (
    ZERO_LENGTH_LINE,
    ZERO_LENGTH_M,
    Sketch3DLine,
    Sketch3DPoint,
    Sketch3DSpline,
    _finite_gap,
    xyz_si,
)
from kenforma.units import Q_, UnitSystem, meter

SUPPORTED_CONSTRAINTS = frozenset({
    'coincident',
    'fixed',
    'fixed_point',
    'distance',
    'length',
    'parallel_to_axis',
    'start_angle',
    'sweep_angle',
})

UNSUPPORTED_CONSTRAINT = (
    "sk3.constrain: '{kind}' is not supported on a 3D sketch entity."
)

AXIS_REFUSAL = (
    "sk3.parallel_to_axis(axis=...) must be 'X', 'Y', or 'Z', "
    "got {value!r}."
)

POSITIVE_LENGTH = (
    "sk3.{kind} requires a positive length Quantity "
    "(e.g. 10 * mm)."
)

AXES = frozenset({'X', 'Y', 'Z'})

PATH_NOT_CONVERGED = (
    "3D sketch '{name}' has not converged "
    "(status={status}); cannot build a sweep path."
)
PATH_DISCONNECTED = (
    "3D sketch '{name}' path is disconnected: "
    "line '{line}' is not on the chain."
)
PATH_BRANCHING = (
    "3D sketch '{name}' path branches at point '{point}'."
)
PATH_MIXED = (
    "3D sketch '{name}' mixes lines and splines; "
    "mixed path chaining is not supported."
)
PATH_MANY_SPLINES = (
    "3D sketch '{name}' has {n} splines; a sweep path needs exactly one."
)
PATH_EMPTY = "3D sketch '{name}' has no line or spline to sweep."
PATH_ZERO_LENGTH = (
    "3D sketch '{name}': solved path has a zero-length segment."
)
UNKNOWN_ENTITY_TYPE = (
    "Sketch3D.from_dict: unknown entity type {kind!r}."
)
UNKNOWN_CONSTRAINT_KIND = (
    "Sketch3D.from_dict: '{kind}' is not supported on a 3D sketch entity."
)
MISSING_ENTITY = (
    "Sketch3D.from_dict: {role} {name!r} is not in this 3D sketch."
)


def _positive_length(value, *, kind: str) -> pint.Quantity:
    if not isinstance(value, pint.Quantity):
        raise TypeError(POSITIVE_LENGTH.format(kind=kind))
    try:
        si = float(value.to(meter).magnitude)
    except pint.DimensionalityError as exc:
        raise TypeError(POSITIVE_LENGTH.format(kind=kind)) from exc
    if not math_isfinite(si) or si <= 0.0:
        raise ValueError(POSITIVE_LENGTH.format(kind=kind))
    return value


def math_isfinite(number: float) -> bool:
    import math
    return math.isfinite(number)


class Sketch3D:
    """A 3D parametric sketch. Points live in world XYZ (SI metres)."""

    def __init__(
        self,
        units: Optional[UnitSystem] = None,
        registry: Optional[ColorRegistry] = None,
        name: str = 'sketch3d',
    ):
        self._units = units or UnitSystem()
        self._registry = registry or ColorRegistry()
        self._name = name
        self._points: dict[str, Sketch3DPoint] = {}
        self._lines: dict[str, Sketch3DLine] = {}
        self._splines: dict[str, Sketch3DSpline] = {}
        self._arcs: dict[str, object] = {}
        self._entities: list = []
        self._constraints: list[ConstraintExpr] = []
        self._counters = {'P': 0, 'L': 0, 'S': 0, 'A': 0}
        self._last_solve = None

    @property
    def name(self) -> str:
        return self._name

    def _auto_name(self, prefix: str, taken) -> str:
        n = self._counters.get(prefix, 0)
        while f'{prefix}{n}' in taken:
            n += 1
        self._counters[prefix] = n + 1
        return f'{prefix}{n}'

    def _peek_auto_name(self, prefix: str, taken) -> str:
        n = self._counters.get(prefix, 0)
        while f'{prefix}{n}' in taken:
            n += 1
        return f'{prefix}{n}'

    def _snapshot_authoring(self) -> tuple:
        return (
            dict(self._points),
            dict(self._lines),
            dict(self._splines),
            dict(self._arcs),
            list(self._entities),
            list(self._constraints),
            dict(self._counters),
        )

    def _restore_authoring(self, snapshot) -> None:
        (
            self._points,
            self._lines,
            self._splines,
            self._arcs,
            self._entities,
            self._constraints,
            self._counters,
        ) = (
            dict(snapshot[0]),
            dict(snapshot[1]),
            dict(snapshot[2]),
            dict(snapshot[3]),
            list(snapshot[4]),
            list(snapshot[5]),
            dict(snapshot[6]),
        )

    def _as_point(self, value, *, _method: str, _arg_name: str) -> Sketch3DPoint:
        if isinstance(value, Sketch3DPoint):
            if value not in self._points.values() and value not in self._entities:
                # A point this sketch created is always in _points. A
                # foreign point is refused so constraints cannot alias
                # another sketch's solver columns.
                raise TypeError(
                    f"{_method}({_arg_name}=...) requires a Sketch3DPoint "
                    f"from this 3D sketch, got a point named "
                    f"{value.name!r} that is not in '{self._name}'."
                )
            return value
        name = self._auto_name('P', self._points)
        return self.point(value, name=name)

    def _require_point(self, value, *, _method: str, _arg_name: str) -> Sketch3DPoint:
        if isinstance(value, Sketch3DPoint):
            return self._as_point(value, _method=_method, _arg_name=_arg_name)
        raise TypeError(
            f"{_method}({_arg_name}=...) requires a Sketch3DPoint, got "
            f"{type(value).__name__}."
        )

    def _require_line(self, value, *, _method: str, _arg_name: str) -> Sketch3DLine:
        if isinstance(value, Sketch3DLine):
            return value
        raise TypeError(
            f"{_method}({_arg_name}=...) requires a Sketch3DLine, got "
            f"{type(value).__name__}."
        )

    def point(self, xyz, name: Optional[str] = None) -> Sketch3DPoint:
        """``sk3.point((x, y, z))`` — three length Quantities."""
        name = name or self._auto_name('P', self._points)
        if name in self._points:
            raise ValueError(f"Point '{name}' already exists in 3D sketch")
        pt = Sketch3DPoint(
            xyz, name=name, registry=self._registry, units=self._units)
        self._points[name] = pt
        self._entities.append(pt)
        return pt

    def line(self, start, end, name: Optional[str] = None) -> Sketch3DLine:
        """``sk3.line((x, y, z), (x, y, z))`` or two ``Sketch3DPoint``s.

        A refused call leaves this sketch unchanged.
        """
        assigned = name if name is not None else self._peek_auto_name(
            'L', self._lines)
        if assigned in self._lines:
            raise ValueError(f"Line '{assigned}' already exists in 3D sketch")
        if isinstance(start, Sketch3DPoint):
            xyz0 = self._as_point(
                start, _method='sk3.line', _arg_name='start').xyz
        else:
            xyz0 = xyz_si(start, what='sk3.line start')
        if isinstance(end, Sketch3DPoint):
            xyz1 = self._as_point(
                end, _method='sk3.line', _arg_name='end').xyz
        else:
            xyz1 = xyz_si(end, what='sk3.line end')
        if _finite_gap(xyz0, xyz1) < ZERO_LENGTH_M:
            raise ValueError(ZERO_LENGTH_LINE.format(name=assigned))
        snapshot = self._snapshot_authoring()
        try:
            p0 = self._as_point(start, _method='sk3.line', _arg_name='start')
            p1 = self._as_point(end, _method='sk3.line', _arg_name='end')
            if name is None:
                assigned = self._auto_name('L', self._lines)
            ln = Sketch3DLine(
                p0, p1, name=assigned, registry=self._registry,
                units=self._units)
            self._lines[assigned] = ln
            self._entities.append(ln)
            return ln
        except Exception:
            self._restore_authoring(snapshot)
            raise

    def spline(self, points, name: Optional[str] = None) -> Sketch3DSpline:
        """Spline through three or more 3D points (uniform Catmull–Rom).

        A refused call leaves this sketch unchanged. A sweep path uses
        the control-point polyline, not the Catmull–Rom samples.
        """
        assigned = name if name is not None else self._peek_auto_name(
            'S', self._splines)
        if assigned in self._splines:
            raise ValueError(f"Spline '{assigned}' already exists in 3D sketch")
        if not isinstance(points, (list, tuple)) or len(points) < 3:
            raise ValueError(
                f"sk3.spline '{assigned}' needs at least 3 points; "
                f"got {0 if points is None else len(points)}."
            )
        coords = []
        for i, item in enumerate(points):
            if isinstance(item, Sketch3DPoint):
                coords.append(self._as_point(
                    item, _method='sk3.spline',
                    _arg_name=f'points[{i}]').xyz)
            else:
                coords.append(xyz_si(item, what=f'sk3.spline points[{i}]'))
        for i in range(len(coords) - 1):
            if _finite_gap(coords[i], coords[i + 1]) < ZERO_LENGTH_M:
                from kenforma.sketch3d._entities import SPLINE_COINCIDENT
                raise ValueError(SPLINE_COINCIDENT.format(name=assigned))
        snapshot = self._snapshot_authoring()
        try:
            pts = [
                self._as_point(
                    item, _method='sk3.spline', _arg_name=f'points[{i}]')
                for i, item in enumerate(points)
            ]
            if name is None:
                assigned = self._auto_name('S', self._splines)
            sp = Sketch3DSpline(
                pts, name=assigned, registry=self._registry, units=self._units)
            self._splines[assigned] = sp
            self._entities.append(sp)
            return sp
        except Exception:
            self._restore_authoring(snapshot)
            raise

    def arc(
        self,
        center,
        radius,
        start_angle=0.0,
        sweep_angle=90.0,
        name: Optional[str] = None,
    ):
        """Circular arc on a 3D sketch. Same ``SketchArc`` as 2D.

        Start and sweep are authored constants until the caller
        locks them with ``sk3.start_angle`` and ``sk3.sweep_angle``.
        The 3D solver does not add residual rows for the arc.
        """
        from kenforma.sketch._entities_geom import SketchArc, SketchPoint
        center = self._require_point(
            center, _method='sk3.arc', _arg_name='center')
        name = name or self._auto_name('A', self._arcs)
        if name in self._arcs:
            raise ValueError(f"Arc '{name}' already exists in 3D sketch")
        center_2d = SketchPoint(
            Q_(center.x, meter),
            Q_(center.y, meter),
            name=f'{center.name}__xy',
            registry=self._registry,
            units=self._units,
        )
        arc = SketchArc(
            center_2d, radius, start_angle, sweep_angle,
            name=name, registry=self._registry, units=self._units,
        )
        self._arcs[name] = arc
        self._entities.append(arc)
        return arc

    def start_angle(self, entity) -> ConstraintExpr:
        """Start-angle lock on an arc (from +X). Same kind as 2D."""
        return ConstraintExpr(kind='start_angle', lhs=entity)

    def sweep_angle(self, entity) -> ConstraintExpr:
        """Sweep-angle lock on an arc (CCW positive). Same kind as 2D."""
        return ConstraintExpr(kind='sweep_angle', lhs=entity)

    def coincident(self, a, b) -> ConstraintExpr:
        a = self._require_point(a, _method='sk3.coincident', _arg_name='a')
        b = self._require_point(b, _method='sk3.coincident', _arg_name='b')
        return ConstraintExpr(kind='coincident', lhs=a, rhs=b)

    def fixed(self, point) -> ConstraintExpr:
        """Fix a point at its current world-XYZ position (3 DOF)."""
        point = self._require_point(
            point, _method='sk3.fixed', _arg_name='point')
        return ConstraintExpr(
            kind='fixed',
            lhs=point,
            params={'xyz_si': point.xyz},
        )

    def fixed_point(self, point) -> ConstraintExpr:
        """Alias of :meth:`fixed` (2D name)."""
        expr = self.fixed(point)
        expr.kind = 'fixed'
        return expr

    def distance(self, a, b) -> ConstraintExpr:
        a = self._require_point(a, _method='sk3.distance', _arg_name='a')
        b = self._require_point(b, _method='sk3.distance', _arg_name='b')
        return ConstraintExpr(kind='distance', lhs=a, rhs=b)

    def length(self, line) -> ConstraintExpr:
        line = self._require_line(line, _method='sk3.length', _arg_name='line')
        return ConstraintExpr(kind='length', lhs=line)

    def parallel_to_axis(self, line, axis: str = 'X') -> ConstraintExpr:
        """Line is parallel to world +X, +Y, or +Z (2 residuals)."""
        line = self._require_line(
            line, _method='sk3.parallel_to_axis', _arg_name='line')
        if not isinstance(axis, str) or axis.upper() not in AXES:
            raise ValueError(AXIS_REFUSAL.format(value=axis))
        return ConstraintExpr(
            kind='parallel_to_axis',
            lhs=line,
            params={'axis': axis.upper()},
        )

    def constrain(self, *exprs: ConstraintExpr) -> 'Sketch3D':
        """Register constraints. A refused call leaves state unchanged."""
        origin = origin_from_frame(sys._getframe(1))
        checked: list[ConstraintExpr] = []
        for expr in exprs:
            if not isinstance(expr, ConstraintExpr):
                raise TypeError(
                    f"Expected ConstraintExpr, got {type(expr)}. "
                    f"Did you forget to call a constraint factory method?"
                )
            if expr.kind not in SUPPORTED_CONSTRAINTS:
                raise ValueError(
                    UNSUPPORTED_CONSTRAINT.format(kind=expr.kind)
                )
            if expr.kind in ('distance', 'length') and expr.value is not None:
                _positive_length(expr.value, kind=expr.kind)
            checked.append(expr)
        stored = {id(item) for item in self._constraints}
        snapshot = self._snapshot_authoring()
        try:
            for expr in checked:
                already = id(expr) in stored
                if already:
                    expr = copy.copy(expr)
                    if origin is not None:
                        expr.origin = origin
                elif expr.origin is None:
                    expr.origin = origin
                self._constraints.append(expr)
                stored.add(id(expr))
            return self
        except Exception:
            self._restore_authoring(snapshot)
            raise

    @property
    def entities(self) -> list:
        return list(self._entities)

    @property
    def constraints(self) -> list[ConstraintExpr]:
        return list(self._constraints)

    @property
    def n_entities(self) -> int:
        return len(self._entities)

    @property
    def n_constraints(self) -> int:
        return len(self._constraints)

    def get_entity(self, name: str):
        for store in (self._points, self._lines, self._splines, self._arcs):
            if name in store:
                return store[name]
        return None

    def _constraint_charge(self, expr: ConstraintExpr) -> int:
        if expr.is_reference:
            return 0
        kind = 'fixed' if expr.kind == 'fixed_point' else expr.kind
        return {
            'coincident': 3,
            'fixed': 3,
            'distance': 1,
            'length': 1,
            'parallel_to_axis': 2,
        }.get(kind, 0)

    def degrees_of_freedom(self) -> int:
        """Static leftover: 3 per point minus charged constraint rows."""
        dof = 3 * len(self._points)
        dof -= sum(self._constraint_charge(expr) for expr in self._constraints)
        return dof

    def solve(self):
        """Solve this 3D sketch. Does not call the 2D solver."""
        from kenforma.solver.solver3d import solve_sketch3d
        result = solve_sketch3d(self)
        self._last_solve = result
        return result

    def entity_dof(self):
        """Per-entity DOF report. Does not call the 2D ``entity_dof``."""
        from kenforma.solver.solver3d import entity_dof_3d
        return entity_dof_3d(self)

    def path_points_si(self) -> tuple[tuple[float, float, float], ...]:
        """Chained world-SI points for a sweep path, after solve.

        Does not mutate this sketch. Raises
        :class:`~kenforma.export.step.FeatureBuildError` unless the
        solve converged and is not over-constrained. A ``spline3d``
        path is the polyline through its control points, not an OCC
        spline edge.
        """
        from kenforma.export.step import FeatureBuildError
        from kenforma.solver.config import ConstraintSystemStatus

        saved = {name: pt.xyz for name, pt in self._points.items()}
        last = self._last_solve
        try:
            working = copy.deepcopy(self)
            result = working.solve()
            if (
                not result.converged
                or result.system_status
                is ConstraintSystemStatus.OVERCONSTRAINED
            ):
                raise FeatureBuildError(
                    PATH_NOT_CONVERGED.format(
                        name=self._name, status=result.system_status)
                )
            if working._lines and working._splines:
                raise FeatureBuildError(PATH_MIXED.format(name=self._name))
            if working._lines:
                points = _chain_line_points(
                    list(working._lines.values()), name=self._name)
            elif working._splines:
                if len(working._splines) != 1:
                    raise FeatureBuildError(
                        PATH_MANY_SPLINES.format(
                            name=self._name, n=len(working._splines))
                    )
                first = next(iter(working._splines.values()))
                points = tuple(pt.xyz for pt in first.points)
            else:
                raise FeatureBuildError(PATH_EMPTY.format(name=self._name))
            for a, b in zip(points, points[1:]):
                if _finite_gap(a, b) < ZERO_LENGTH_M:
                    raise FeatureBuildError(
                        PATH_ZERO_LENGTH.format(name=self._name)
                    )
            return points
        finally:
            for name, xyz in saved.items():
                self._points[name].set_si(*xyz)
            self._last_solve = last

    def to_dict(self) -> dict:
        constraints = []
        for expr in self._constraints:
            item = {
                'kind': expr.kind,
                'lhs': getattr(expr.lhs, 'name', None),
                'rhs': _dump_rhs(expr.rhs),
                'params': _dump_params(expr.params),
            }
            if expr.value is not None:
                item['value_si'] = _dump_value(expr.value)
            constraints.append(item)
        return {
            'name': self._name,
            'kind': 'sketch_3d',
            'entities': [e.to_dict() for e in self._entities],
            'constraints': constraints,
        }

    @classmethod
    def from_dict(
        cls,
        data: dict,
        units: Optional[UnitSystem] = None,
        registry: Optional[ColorRegistry] = None,
    ) -> 'Sketch3D':
        sk = cls(
            units=units,
            registry=registry,
            name=data.get('name', 'sketch3d'),
        )
        by_name: dict[str, Sketch3DPoint] = {}
        for item in data.get('entities') or ():
            if not isinstance(item, dict):
                raise TypeError(
                    'Sketch3D.from_dict: each entity must be a dict.'
                )
            kind = item.get('type')
            if kind == 'point3d':
                pt = Sketch3DPoint(
                    (
                        Q_(item['x_si'], meter),
                        Q_(item['y_si'], meter),
                        Q_(item['z_si'], meter),
                    ),
                    name=item['name'],
                    registry=sk._registry,
                    units=sk._units,
                )
                sk._points[pt.name] = pt
                sk._entities.append(pt)
                by_name[pt.name] = pt
            elif kind == 'line3d':
                start = _require_named_point(
                    by_name, item['start'], role='line start')
                end = _require_named_point(
                    by_name, item['end'], role='line end')
                ln = Sketch3DLine(
                    start, end,
                    name=item['name'],
                    registry=sk._registry,
                    units=sk._units,
                )
                sk._lines[ln.name] = ln
                sk._entities.append(ln)
            elif kind == 'spline3d':
                pts = [
                    _require_named_point(
                        by_name, n, role='spline point')
                    for n in item['points']
                ]
                sp = Sketch3DSpline(
                    pts, name=item['name'],
                    registry=sk._registry, units=sk._units,
                )
                sk._splines[sp.name] = sp
                sk._entities.append(sp)
            else:
                raise ValueError(UNKNOWN_ENTITY_TYPE.format(kind=kind))
        for item in data.get('constraints') or ():
            if not isinstance(item, dict):
                raise TypeError(
                    'Sketch3D.from_dict: each constraint must be a dict.'
                )
            kind = item['kind']
            if kind not in SUPPORTED_CONSTRAINTS:
                raise ValueError(UNKNOWN_CONSTRAINT_KIND.format(kind=kind))
            lhs = sk.get_entity(item['lhs'])
            if lhs is None:
                raise ValueError(
                    MISSING_ENTITY.format(role='lhs', name=item['lhs'])
                )
            rhs_name = item.get('rhs')
            rhs = None
            if isinstance(rhs_name, str):
                rhs = sk.get_entity(rhs_name)
                if rhs is None:
                    raise ValueError(
                        MISSING_ENTITY.format(role='rhs', name=rhs_name)
                    )
            params = dict(item.get('params') or {})
            value = None
            if 'value_si' in item and item['value_si'] is not None:
                raw = float(item['value_si'])
                if kind in ('start_angle', 'sweep_angle'):
                    from kenforma.units import radian
                    value = Q_(raw, radian)
                else:
                    value = Q_(raw, meter)
            if (
                kind in ('distance', 'length')
                and value is not None
                and rhs is None
            ):
                rhs = value
            expr = ConstraintExpr(
                kind=kind, lhs=lhs, rhs=rhs, value=value, params=params)
            sk._constraints.append(expr)
        return sk

    def __repr__(self) -> str:
        return (
            f"Sketch3D('{self._name}', "
            f"entities={self.n_entities}, "
            f"constraints={self.n_constraints}, "
            f"dof={self.degrees_of_freedom()})"
        )


def _dump_rhs(rhs):
    if rhs is None:
        return None
    name = getattr(rhs, 'name', None)
    if isinstance(name, str):
        return name
    return _dump_value(rhs)


def _require_named_point(by_name: dict, name: str, *, role: str):
    point = by_name.get(name)
    if point is None:
        raise ValueError(MISSING_ENTITY.format(role=role, name=name))
    return point


def _dump_value(value):
    if isinstance(value, pint.Quantity):
        try:
            return float(value.to(meter).magnitude)
        except pint.DimensionalityError:
            try:
                from kenforma.units import radian
                return float(value.to(radian).magnitude)
            except pint.DimensionalityError as exc:
                raise TypeError(
                    "sk3.to_dict cannot convert constraint value "
                    f"{value!r} to SI metres or radians."
                ) from exc
    if isinstance(value, (int, float)):
        return float(value)
    raise TypeError(
        "sk3.to_dict cannot serialize constraint value of type "
        f"{type(value).__name__}."
    )


def _dump_params(params: dict) -> dict:
    out = {}
    for key, value in (params or {}).items():
        if key == 'xyz_si':
            out[key] = tuple(float(c) for c in value)
        elif isinstance(value, (int, float, str, bool)):
            out[key] = value
        elif value is None:
            out[key] = None
        else:
            raise TypeError(
                f"sk3.to_dict cannot serialize constraint param {key!r} "
                f"of type {type(value).__name__}."
            )
    return out


def _chain_line_points(
    lines: Sequence[Sketch3DLine],
    *,
    name: str,
) -> tuple[tuple[float, float, float], ...]:
    """Walk lines by shared point identity. Branch or leftover raises."""
    from kenforma.export.step import FeatureBuildError

    if not lines:
        return ()
    incidence: dict[int, list[Sketch3DLine]] = {}
    point_by_id: dict[int, Sketch3DPoint] = {}
    for line in lines:
        for point in (line.start, line.end):
            incidence.setdefault(id(point), []).append(line)
            point_by_id[id(point)] = point
    for point_id, incident in incidence.items():
        if len(incident) > 2:
            raise FeatureBuildError(
                PATH_BRANCHING.format(
                    name=name, point=point_by_id[point_id].name)
            )
    unused = list(lines)
    chain = [unused.pop(0)]
    changed = True
    while changed and unused:
        changed = False
        head = chain[0].start
        tail = chain[-1].end
        for i, line in enumerate(unused):
            if line.start is tail:
                chain.append(line)
                unused.pop(i)
                changed = True
                break
            if line.end is tail:
                chain.append(_reversed_view(line))
                unused.pop(i)
                changed = True
                break
            if line.end is head:
                chain.insert(0, line)
                unused.pop(i)
                changed = True
                break
            if line.start is head:
                chain.insert(0, _reversed_view(line))
                unused.pop(i)
                changed = True
                break
    if unused:
        leftover = unused[0]
        leftover_name = getattr(leftover, 'name', None) or getattr(
            getattr(leftover, '_line', None), 'name', '?')
        raise FeatureBuildError(
            PATH_DISCONNECTED.format(name=name, line=leftover_name)
        )
    points = [chain[0].start.xyz]
    for line in chain:
        points.append(line.end.xyz)
    return tuple(points)


class _reversed_view:
    """Line with start/end swapped, for chaining only."""

    def __init__(self, line: Sketch3DLine):
        self._line = line

    @property
    def start(self):
        return self._line.end

    @property
    def end(self):
        return self._line.start
