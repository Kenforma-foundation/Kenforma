"""3D sketch entities: point, line, through-point spline."""

from __future__ import annotations

import math
from typing import Sequence

import numpy as np
import pint

from kenforma.color import ColorRegistry, EntityType
from kenforma.sketch._base import SketchEntity
from kenforma.units import Q_, UnitSystem, meter

#: Consecutive points closer than this (SI metres) are the same point.
#: Matches ``kenforma.geometry.sweep_path.POINT_GAP_M``.
ZERO_LENGTH_M = 1e-7

ZERO_LENGTH_LINE = "sk3.line '{name}' is a zero-length line."

SPLINE_MIN_POINTS = (
    "sk3.spline '{name}' needs at least 3 points; got {n}."
)
SPLINE_COINCIDENT = (
    "sk3.spline '{name}' has coincident consecutive points."
)


def _to_si_length(val, *, what: str) -> float:
    """A length Quantity in SI metres. Bare numbers are refused."""
    if not isinstance(val, pint.Quantity):
        raise TypeError(
            f"{what} requires length Quantities "
            f"(e.g. 0.0 * mm), got {type(val).__name__}."
        )
    try:
        return float(val.to(meter).magnitude)
    except pint.DimensionalityError as exc:
        raise TypeError(
            f"{what} requires length Quantities "
            f"(e.g. 0.0 * mm), got a Quantity with non-length "
            f"dimensionality."
        ) from exc


def xyz_si(triple, *, what: str) -> tuple[float, float, float]:
    """``(x, y, z)`` length Quantities → SI metres."""
    if not isinstance(triple, (tuple, list)) or len(triple) != 3:
        raise TypeError(
            f"{what} needs an (x, y, z) triple of length Quantities."
        )
    return (
        _to_si_length(triple[0], what=f"{what} x"),
        _to_si_length(triple[1], what=what + ' y'),
        _to_si_length(triple[2], what=what + ' z'),
    )


def _finite_gap(a: Sequence[float], b: Sequence[float]) -> float:
    return math.sqrt(
        (float(a[0]) - float(b[0])) ** 2
        + (float(a[1]) - float(b[1])) ** 2
        + (float(a[2]) - float(b[2])) ** 2
    )


class Sketch3DPoint(SketchEntity):
    """A point in world XYZ. Three solver DOF (x, y, z) in SI metres."""

    def __init__(
        self,
        xyz,
        name: str,
        registry: ColorRegistry,
        units: UnitSystem,
    ):
        super().__init__(name, registry, units)
        self._x_si, self._y_si, self._z_si = xyz_si(
            xyz, what='Sketch3DPoint(x, y, z)')

    @property
    def entity_type(self) -> EntityType:
        return EntityType.POINT

    @property
    def x(self) -> float:
        return self._x_si

    @property
    def y(self) -> float:
        return self._y_si

    @property
    def z(self) -> float:
        return self._z_si

    @property
    def xyz(self) -> tuple[float, float, float]:
        return (self._x_si, self._y_si, self._z_si)

    def set_si(self, x: float, y: float, z: float) -> None:
        """Write solved SI coordinates back onto the point."""
        self._x_si = float(x)
        self._y_si = float(y)
        self._z_si = float(z)

    def distance_to(self, other: 'Sketch3DPoint') -> float:
        return _finite_gap(self.xyz, other.xyz)

    def to_dict(self) -> dict:
        return {
            'type': 'point3d',
            'name': self.name,
            'x_si': self._x_si,
            'y_si': self._y_si,
            'z_si': self._z_si,
        }

    def __repr__(self) -> str:
        u = self._units.length
        xd = Q_(self._x_si, meter).to(u).magnitude
        yd = Q_(self._y_si, meter).to(u).magnitude
        zd = Q_(self._z_si, meter).to(u).magnitude
        return (
            f"Sketch3DPoint('{self.name}', "
            f"x={xd:.4g}, y={yd:.4g}, z={zd:.4g} {u:~})"
        )


class Sketch3DLine(SketchEntity):
    """A line segment between two 3D points. No extra solver columns."""

    def __init__(
        self,
        start: Sketch3DPoint,
        end: Sketch3DPoint,
        name: str,
        registry: ColorRegistry,
        units: UnitSystem,
    ):
        if start.distance_to(end) < ZERO_LENGTH_M:
            raise ValueError(ZERO_LENGTH_LINE.format(name=name))
        super().__init__(name, registry, units)
        self._start = start
        self._end = end

    @property
    def entity_type(self) -> EntityType:
        return EntityType.LINE

    @property
    def start(self) -> Sketch3DPoint:
        return self._start

    @property
    def end(self) -> Sketch3DPoint:
        return self._end

    @property
    def length_si(self) -> float:
        return self._start.distance_to(self._end)

    def direction_si(self) -> tuple[float, float, float]:
        dx = self._end.x - self._start.x
        dy = self._end.y - self._start.y
        dz = self._end.z - self._start.z
        return (dx, dy, dz)

    def to_dict(self) -> dict:
        return {
            'type': 'line3d',
            'name': self.name,
            'start': self._start.name,
            'end': self._end.name,
        }

    def __repr__(self) -> str:
        return (
            f"Sketch3DLine('{self.name}', "
            f"{self._start.name}→{self._end.name})"
        )


def _catmull_point(p0, p1, p2, p3, t: float) -> np.ndarray:
    """Uniform cubic Catmull–Rom on one span. ``t`` in [0, 1]."""
    t2 = t * t
    t3 = t2 * t
    return 0.5 * (
        2.0 * p1
        + (-p0 + p2) * t
        + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
        + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
    )


class Sketch3DSpline(SketchEntity):
    """An open spline through three or more 3D points (uniform Catmull–Rom).

    A sweep path uses the control-point polyline
    (``tuple(p.xyz for p in spline.points)``), not an OCC spline
    edge and not the Catmull–Rom samples from :meth:`sample_si`.
    """

    def __init__(
        self,
        points: Sequence[Sketch3DPoint],
        name: str,
        registry: ColorRegistry,
        units: UnitSystem,
    ):
        n = len(points)
        if n < 3:
            raise ValueError(SPLINE_MIN_POINTS.format(name=name, n=n))
        for i in range(n - 1):
            if points[i].distance_to(points[i + 1]) < ZERO_LENGTH_M:
                raise ValueError(SPLINE_COINCIDENT.format(name=name))
        super().__init__(name, registry, units)
        self._points = list(points)

    @property
    def entity_type(self) -> EntityType:
        return EntityType.SPLINE

    @property
    def points(self) -> list[Sketch3DPoint]:
        return list(self._points)

    def evaluate_at(self, t: float) -> tuple[float, float, float]:
        """World-SI point at ``t`` in [0, 1] along the open spline."""
        pts = [np.array(p.xyz, dtype=float) for p in self._points]
        n = len(pts)
        if n == 1:
            x, y, z = pts[0]
            return (float(x), float(y), float(z))
        t = min(1.0, max(0.0, float(t)))
        n_spans = n - 1
        raw = t * n_spans
        span = min(int(raw), n_spans - 1)
        local = raw - span
        p1 = pts[span]
        p2 = pts[span + 1]
        p0 = pts[span - 1] if span > 0 else p1
        p3 = pts[span + 2] if span + 2 < n else p2
        xyz = _catmull_point(p0, p1, p2, p3, local)
        return (float(xyz[0]), float(xyz[1]), float(xyz[2]))

    def sample_si(self, count: int = 17) -> tuple[tuple[float, float, float], ...]:
        """Inclusive samples from t=0 to t=1."""
        if count < 2:
            count = 2
        last = count - 1
        return tuple(self.evaluate_at(i / last) for i in range(count))

    def to_dict(self) -> dict:
        return {
            'type': 'spline3d',
            'name': self.name,
            'points': [p.name for p in self._points],
        }

    def __repr__(self) -> str:
        names = ', '.join(p.name for p in self._points)
        return f"Sketch3DSpline('{self.name}', [{names}])"
