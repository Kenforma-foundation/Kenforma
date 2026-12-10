"""Sketch conic and parabola entities.

``sk.conic`` is a rational quadratic Bézier. The middle weight is
``w = rho / (1 - rho)``. ``rho`` must lie in ``(0, 1)``. ``rho = 0.5``
gives ``w = 1``, an integral quadratic — a parabola.

``sk.parabola`` is the unique parabola with the given focus and vertex,
trimmed from start to end. Both ends must lie on that parabola.

Control points are the authoring ``SketchPoint``s and stay solver
points. Ends take coincident (they are points) and tangent (the end
tangent is the control-polygon chord).
"""

from __future__ import annotations

import math
from typing import Optional, Union

import pint

from kenforma.color import ColorRegistry, EntityType
from kenforma.units import UnitSystem

from kenforma.sketch._base import SketchEntity
from kenforma.sketch._entities_geom import SketchPoint

# Distance from apex to the start–end chord that still counts as
# collinear. Matches the arc off-circle floor (1e-9 m).
_COLLINEAR_M = 1e-9

# On-curve length residual |local_x − U²/(4f)|. 1e-6 m matches
# OCC's vertex/edge tolerance and the solver's max metre-scaled
# residual (SolverConfig.tol). A just-converged solve (~1e-8 RMS)
# must still build; the old 1e-9 m floor refused it.
_ON_PARABOLA_M = 1e-6


class ConicRhoError(ValueError):
    """``rho`` is outside the open unit interval."""


class ConicDegenerateError(ValueError):
    """Start, apex and end are collinear; the conic has no area."""


class ParabolaOffCurveError(ValueError):
    """An authored start or end does not lie on the parabola."""


def conic_weight(rho: float) -> float:
    """Middle Bézier weight ``w = rho / (1 - rho)``."""
    return float(rho) / (1.0 - float(rho))


def _as_rho(rho) -> float:
    """Bare float, or a pint magnitude. ``rho`` is unitless."""
    if isinstance(rho, pint.Quantity):
        return float(rho.magnitude)
    return float(rho)


def _xy(point) -> tuple[float, float]:
    return (float(point.x), float(point.y))


def conic_eval(p0, p1, p2, rho: float, t: float) -> tuple[float, float]:
    """Point on the rational quadratic Bézier at ``t`` ∈ [0, 1]."""
    w = conic_weight(rho)
    omt = 1.0 - t
    b0 = omt * omt
    b1 = 2.0 * omt * t
    b2 = t * t
    denom = b0 + b1 * w + b2
    x = (b0 * p0[0] + b1 * w * p1[0] + b2 * p2[0]) / denom
    y = (b0 * p0[1] + b1 * w * p1[1] + b2 * p2[1]) / denom
    return (x, y)


def conic_tangent(p0, p1, p2, rho: float, t: float) -> tuple[float, float]:
    """Tangent vector of the rational quadratic at ``t``.

    At the ends this is the control-polygon chord: ``apex − start``
    at ``t = 0`` and ``end − apex`` at ``t = 1``.
    """
    if t <= 0.0:
        return (p1[0] - p0[0], p1[1] - p0[1])
    if t >= 1.0:
        return (p2[0] - p1[0], p2[1] - p1[1])
    # Derivative of C = N/D. Quotient rule on each coordinate.
    w = conic_weight(rho)
    omt = 1.0 - t
    b0 = omt * omt
    b1 = 2.0 * omt * t
    b2 = t * t
    db0 = -2.0 * omt
    db1 = 2.0 * (1.0 - 2.0 * t)
    db2 = 2.0 * t
    d_n_x = db0 * p0[0] + db1 * w * p1[0] + db2 * p2[0]
    d_n_y = db0 * p0[1] + db1 * w * p1[1] + db2 * p2[1]
    n_x = b0 * p0[0] + b1 * w * p1[0] + b2 * p2[0]
    n_y = b0 * p0[1] + b1 * w * p1[1] + b2 * p2[1]
    d = b0 + b1 * w + b2
    dd = db0 + db1 * w + db2
    return ((d_n_x * d - n_x * dd) / (d * d),
            (d_n_y * d - n_y * dd) / (d * d))


def conic_samples(p0, p1, p2, rho: float, n: int = 16) -> list:
    """``n`` points from start to end, inclusive."""
    if n < 2:
        n = 2
    return [conic_eval(p0, p1, p2, rho, i / (n - 1)) for i in range(n)]


def conic_is_collinear(p0, p1, p2, *, tol: float = _COLLINEAR_M) -> bool:
    """True when ``p1`` lies on the line through ``p0`` and ``p2``."""
    dx = p2[0] - p0[0]
    dy = p2[1] - p0[1]
    chord = math.hypot(dx, dy)
    cross = (p1[0] - p0[0]) * dy - (p1[1] - p0[1]) * dx
    if chord <= tol:
        return True
    return abs(cross) / chord <= tol


def parabola_frame(focus, vertex):
    """``(axis_unit, normal, focal)`` or ``None`` when focus = vertex.

    ``axis_unit`` points from the vertex toward the focus (the opening).
    ``normal`` is a 90° CCW rotate of that axis, so local ``U`` is the
    signed height used by OCC ``Geom_Parabola``.
    """
    dx = focus[0] - vertex[0]
    dy = focus[1] - vertex[1]
    focal = math.hypot(dx, dy)
    if focal <= 0.0:
        return None
    ux, uy = dx / focal, dy / focal
    return (ux, uy), (-uy, ux), focal


def parabola_local(focus, vertex, point) -> Optional[tuple[float, float, float]]:
    """``(local_x, local_y, focal)`` in the vertex frame, or ``None``."""
    frame = parabola_frame(focus, vertex)
    if frame is None:
        return None
    (ux, uy), (nx, ny), focal = frame
    px = point[0] - vertex[0]
    py = point[1] - vertex[1]
    return (px * ux + py * uy, px * nx + py * ny, focal)


def parabola_parameter(focus, vertex, point) -> Optional[float]:
    """OCC ``U`` for ``point``: the local Y of the vertex frame."""
    local = parabola_local(focus, vertex, point)
    if local is None:
        return None
    return local[1]


def parabola_eval(focus, vertex, u: float) -> tuple[float, float]:
    """Point at OCC parameter ``U``: ``P = V + (U²/(4f)) axis + U normal``."""
    frame = parabola_frame(focus, vertex)
    if frame is None:
        return (float(vertex[0]), float(vertex[1]))
    (ux, uy), (nx, ny), focal = frame
    along = (u * u) / (4.0 * focal)
    return (vertex[0] + along * ux + u * nx,
            vertex[1] + along * uy + u * ny)


def parabola_tangent(focus, vertex, u: float) -> tuple[float, float]:
    """``dP/dU = (U/(2f)) axis + normal``."""
    frame = parabola_frame(focus, vertex)
    if frame is None:
        return (0.0, 1.0)
    (ux, uy), (nx, ny), focal = frame
    scale = u / (2.0 * focal)
    return (scale * ux + nx, scale * uy + ny)


def parabola_samples(focus, vertex, u0: float, u1: float, n: int = 16) -> list:
    if n < 2:
        n = 2
    return [
        parabola_eval(focus, vertex, u0 + (u1 - u0) * i / (n - 1))
        for i in range(n)
    ]


def point_on_parabola(focus, vertex, point, *, tol: float = _ON_PARABOLA_M) -> bool:
    """True when ``P`` is within ``tol`` metres of the focus/vertex parabola.

    The residual is the axis-direction length
    ``|local_x − local_y² / (4f)|``. Always applied, including after a
    solve moves focus, vertex, start, or end. ``tol`` defaults to
    ``1e-6`` m — OCC's vertex/edge tolerance and
    ``SolverConfig.tol``. A just-converged leftover (~1e-8 RMS)
    is on-curve; a miss larger than 1 µm is refused.
    """
    local = parabola_local(focus, vertex, point)
    if local is None:
        return False
    local_x, local_y, focal = local
    if focal <= 0.0:
        return False
    delta = local_x - (local_y * local_y) / (4.0 * focal)
    return abs(delta) <= tol


def refuse_conic_geometry(start, end, apex, rho, *, name=None) -> float:
    """Raise on bad ``rho`` or a collinear apex. Returns the unitless rho.

    Does not consume an auto-name. Call this before ``_auto_name``.
    """
    value = _as_rho(rho)
    prefix = f'SketchConic {name!r}: ' if name is not None else 'SketchConic: '
    if not (0.0 < value < 1.0):
        raise ConicRhoError(f'{prefix}rho must be in (0, 1), got {value}.')
    if conic_is_collinear(_xy(start), _xy(apex), _xy(end)):
        raise ConicDegenerateError(
            f'{prefix}apex is collinear with start and end.')
    return value


def refuse_parabola_geometry(focus, vertex, start, end, *, name=None) -> None:
    """Raise when start or end is off the focus/vertex parabola.

    Does not consume an auto-name. Call this before ``_auto_name``.
    Ends are checked always, not only at first authoring.
    """
    prefix = (
        f'SketchParabola {name!r}: ' if name is not None else 'SketchParabola: '
    )
    focus_xy, vertex_xy = _xy(focus), _xy(vertex)
    if parabola_frame(focus_xy, vertex_xy) is None:
        raise ParabolaOffCurveError(
            f'{prefix}start is not on the parabola defined by '
            f'focus and vertex.')
    for role, point in (('start', start), ('end', end)):
        if not point_on_parabola(focus_xy, vertex_xy, _xy(point)):
            raise ParabolaOffCurveError(
                f'{prefix}{role} is not on the parabola defined by '
                f'focus and vertex.')


def _require_point(value, *, method: str, arg: str) -> SketchPoint:
    if not isinstance(value, SketchPoint):
        raise TypeError(
            f"{method}({arg}=...) requires a SketchPoint, got "
            f"{type(value).__name__}."
        )
    return value


class SketchConic(SketchEntity):
    """Rational quadratic Bézier from ``start`` to ``end`` through ``apex``.

    Parameters
    ----------
    start, end, apex : SketchPoint
    rho : float
        Shoulder weight in ``(0, 1)``. Default 0.5 is a parabola.
    """

    def __init__(
        self,
        start: SketchPoint,
        end: SketchPoint,
        apex: SketchPoint,
        rho: Union[float, pint.Quantity],
        name: str,
        registry: ColorRegistry,
        units: UnitSystem,
    ):
        super().__init__(name, registry, units)
        self._start = start
        self._end = end
        self._apex = apex
        self._rho = refuse_conic_geometry(start, end, apex, rho, name=name)

    @property
    def entity_type(self) -> EntityType:
        return EntityType.CONIC

    @property
    def start(self) -> SketchPoint:
        return self._start

    @property
    def end(self) -> SketchPoint:
        return self._end

    @property
    def apex(self) -> SketchPoint:
        return self._apex

    @property
    def rho(self) -> float:
        return self._rho

    @property
    def weight(self) -> float:
        return conic_weight(self._rho)

    def point_at(self, t: float) -> tuple[float, float]:
        """SI-metre point at parameter ``t`` ∈ [0, 1]."""
        return conic_eval(_xy(self._start), _xy(self._apex),
                          _xy(self._end), self._rho, float(t))

    def tangent_at(self, t: float) -> tuple[float, float]:
        return conic_tangent(_xy(self._start), _xy(self._apex),
                             _xy(self._end), self._rho, float(t))

    def samples(self, n: int = 16) -> list:
        return conic_samples(_xy(self._start), _xy(self._apex),
                             _xy(self._end), self._rho, n)

    def to_dict(self) -> dict:
        return {
            'type': 'conic',
            'name': self.name,
            'start': self._start.name,
            'end': self._end.name,
            'apex': self._apex.name,
            'rho': self._rho,
        }

    def __repr__(self) -> str:
        return (f"SketchConic('{self.name}', start='{self._start.name}', "
                f"end='{self._end.name}', apex='{self._apex.name}', "
                f"rho={self._rho})")


class SketchParabola(SketchEntity):
    """Parabola from ``focus`` and ``vertex``, trimmed ``start`` → ``end``.

    Parameters
    ----------
    focus, vertex, start, end : SketchPoint
        Start and end must lie on the parabola.
    """

    def __init__(
        self,
        focus: SketchPoint,
        vertex: SketchPoint,
        start: SketchPoint,
        end: SketchPoint,
        name: str,
        registry: ColorRegistry,
        units: UnitSystem,
    ):
        super().__init__(name, registry, units)
        self._focus = focus
        self._vertex = vertex
        self._start = start
        self._end = end
        refuse_parabola_geometry(focus, vertex, start, end, name=name)

    def check_ends(self) -> None:
        """Refuse if start or end is off the current focus/vertex parabola."""
        refuse_parabola_geometry(
            self._focus, self._vertex, self._start, self._end, name=self.name)

    @property
    def entity_type(self) -> EntityType:
        return EntityType.CONIC

    @property
    def focus(self) -> SketchPoint:
        return self._focus

    @property
    def vertex(self) -> SketchPoint:
        return self._vertex

    @property
    def start(self) -> SketchPoint:
        return self._start

    @property
    def end(self) -> SketchPoint:
        return self._end

    def parameter_of(self, point: SketchPoint) -> float:
        """OCC ``U`` of ``point`` in the vertex frame."""
        u = parabola_parameter(_xy(self._focus), _xy(self._vertex), _xy(point))
        return 0.0 if u is None else u

    def point_at(self, u: float) -> tuple[float, float]:
        """SI-metre point at OCC parameter ``U``."""
        return parabola_eval(_xy(self._focus), _xy(self._vertex), float(u))

    def tangent_at(self, u: float) -> tuple[float, float]:
        return parabola_tangent(_xy(self._focus), _xy(self._vertex), float(u))

    def samples(self, n: int = 16) -> list:
        u0 = self.parameter_of(self._start)
        u1 = self.parameter_of(self._end)
        return parabola_samples(
            _xy(self._focus), _xy(self._vertex), u0, u1, n)

    def to_dict(self) -> dict:
        return {
            'type': 'parabola',
            'name': self.name,
            'focus': self._focus.name,
            'vertex': self._vertex.name,
            'start': self._start.name,
            'end': self._end.name,
        }

    def __repr__(self) -> str:
        return (f"SketchParabola('{self.name}', "
                f"focus='{self._focus.name}', vertex='{self._vertex.name}', "
                f"start='{self._start.name}', end='{self._end.name}')")
