"""SolidWorks style spline: control-polygon Bezier / clamped B-spline.

``sk.style_spline(points, degree=3)`` is a single-span Bezier when
there are ``degree + 1`` control points, or a clamped uniform
B-spline of that degree when there are more (``n`` poles give
``n - degree`` spans). Degree is in ``{3, 5, 7}`` per SolidWorks.

Control points are sketch points, so the solver sees 2 DOF each.
The curve at ``t=0`` / ``t=1`` sits on the first / last pole; the
end tangent is the first / last control-polygon leg. Those ends
take ``sk.coincident`` and ``sk.tangent`` against a line.
"""

from __future__ import annotations

import math
from typing import Optional, Sequence

import numpy as np
import pint

from kenforma.color import ColorRegistry, EntityType
from kenforma.sketch._base import SketchEntity
from kenforma.sketch._entities_geom import SketchPoint
from kenforma.units import UnitSystem, meter

#: SolidWorks style-spline degrees.
SUPPORTED_DEGREES = (3, 5, 7)

#: Consecutive poles closer than this (SI metres) are degenerate.
_COINCIDENT_M = 1e-12

#: Samples of one span for profile tessellation.
SAMPLES_PER_SPAN = 16


def too_few_points_message(name: str, degree: int, n: int) -> str:
    need = int(degree) + 1
    return (
        f"sk.style_spline '{name}' needs at least {need} control points "
        f"for degree {degree}; got {n}."
    )


def unsupported_degree_message(name: str, degree) -> str:
    return (
        f"sk.style_spline '{name}' requires degree in {{3, 5, 7}}, "
        f"got {degree}."
    )


def coincident_control_points_message(name: str) -> str:
    return (
        f"sk.style_spline '{name}' has coincident consecutive control points."
    )


def coerce_degree(degree, *, name: str) -> int:
    """Refuse anything outside ``{3, 5, 7}``. A Quantity is unwrapped."""
    if isinstance(degree, pint.Quantity):
        degree = degree.magnitude
    try:
        value = int(degree)
    except (TypeError, ValueError):
        raise ValueError(unsupported_degree_message(name, degree)) from None
    if value != degree and not isinstance(degree, (int, np.integer)):
        raise ValueError(unsupported_degree_message(name, degree))
    if value not in SUPPORTED_DEGREES:
        raise ValueError(unsupported_degree_message(name, value))
    return value


def poles_si(points: Sequence[SketchPoint]) -> np.ndarray:
    return np.asarray([(float(p.x), float(p.y)) for p in points], dtype=float)


def refuse_degenerate(points_si: np.ndarray, *, name: str) -> None:
    for i in range(len(points_si) - 1):
        dx = float(points_si[i + 1, 0] - points_si[i, 0])
        dy = float(points_si[i + 1, 1] - points_si[i, 1])
        if not math.isfinite(dx) or not math.isfinite(dy):
            raise ValueError(coincident_control_points_message(name))
        if math.hypot(dx, dy) <= _COINCIDENT_M:
            raise ValueError(coincident_control_points_message(name))


def clamped_knot_vector(n_ctrl: int, degree: int) -> np.ndarray:
    """Clamped uniform knots. ``n_ctrl == degree + 1`` is a Bezier."""
    n_spans = int(n_ctrl) - int(degree)
    if n_spans < 1:
        raise ValueError(
            too_few_points_message('?', degree, n_ctrl)
        )
    interior = [i / n_spans for i in range(1, n_spans)]
    knots = [0.0] * (degree + 1) + interior + [1.0] * (degree + 1)
    return np.asarray(knots, dtype=float)


def unique_knots_and_multiplicities(
    n_ctrl: int, degree: int,
) -> tuple[list[float], list[int]]:
    """OCC form of :func:`clamped_knot_vector`: unique knots + multiplicities."""
    flat = clamped_knot_vector(n_ctrl, degree)
    knots: list[float] = []
    mults: list[int] = []
    index = 0
    n = len(flat)
    while index < n:
        value = float(flat[index])
        count = 1
        while index + count < n and float(flat[index + count]) == value:
            count += 1
        knots.append(value)
        mults.append(count)
        index += count
    return knots, mults


def _bernstein(degree: int, i: int, t: float) -> float:
    return math.comb(degree, i) * (t ** i) * ((1.0 - t) ** (degree - i))


def evaluate_bezier(poles: np.ndarray, t: float) -> np.ndarray:
    """Single-span Bezier. ``t`` is clamped to ``[0, 1]``."""
    u = min(max(float(t), 0.0), 1.0)
    degree = len(poles) - 1
    if u <= 0.0:
        return poles[0].copy()
    if u >= 1.0:
        return poles[-1].copy()
    acc = np.zeros(2, dtype=float)
    for i, pole in enumerate(poles):
        acc = acc + _bernstein(degree, i, u) * pole
    return acc


def _knot_span(knots: np.ndarray, degree: int, u: float) -> int:
    """Largest ``k`` with ``knots[k] <= u < knots[k+1]``, last span at 1."""
    n_ctrl = len(knots) - degree - 2
    if u >= knots[n_ctrl + 1]:
        return n_ctrl
    lo = degree
    hi = n_ctrl + 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if u < knots[mid]:
            hi = mid
        else:
            lo = mid
    return lo


def evaluate_clamped_bspline(
    poles: np.ndarray, degree: int, t: float,
) -> np.ndarray:
    """Clamped uniform B-spline. A single span is a Bezier."""
    n = len(poles)
    if n == degree + 1:
        return evaluate_bezier(poles, t)
    u = min(max(float(t), 0.0), 1.0)
    if u <= 0.0:
        return poles[0].copy()
    if u >= 1.0:
        return poles[-1].copy()
    knots = clamped_knot_vector(n, degree)
    k = _knot_span(knots, degree, u)
    d = [poles[j + k - degree].copy() for j in range(degree + 1)]
    for r in range(1, degree + 1):
        for j in range(degree, r - 1, -1):
            left = knots[j + k - degree]
            right = knots[j + 1 + k - r]
            denom = right - left
            alpha = 0.0 if denom == 0.0 else (u - left) / denom
            d[j] = (1.0 - alpha) * d[j - 1] + alpha * d[j]
    return d[degree]


def sample_style_spline(
    poles: np.ndarray, degree: int, *, n: Optional[int] = None,
) -> np.ndarray:
    """Polyline samples, endpoints on the first and last poles."""
    n_spans = max(1, len(poles) - degree)
    count = int(n) if n is not None else n_spans * SAMPLES_PER_SPAN + 1
    count = max(2, count)
    ts = np.linspace(0.0, 1.0, count)
    return np.vstack([evaluate_clamped_bspline(poles, degree, t) for t in ts])


class SketchStyleSpline(SketchEntity):
    """Control-polygon style spline (Bezier / clamped B-spline).

    Parameters
    ----------
    points : sequence of SketchPoint
        Control polygon. ``degree + 1`` poles is one Bezier span.
        More poles are a clamped uniform B-spline of that degree.
    degree : int
        ``3``, ``5``, or ``7``.
    name : str
    """

    def __init__(
        self,
        points: Sequence[SketchPoint],
        degree: int,
        name: str,
        registry: ColorRegistry,
        units: UnitSystem,
    ):
        super().__init__(name, registry, units)
        self._degree = int(degree)
        self._points = list(points)
        refuse_degenerate(poles_si(self._points), name=name)

    @property
    def entity_type(self) -> EntityType:
        return EntityType.SPLINE

    @property
    def degree(self) -> int:
        return self._degree

    @property
    def control_points(self) -> list[SketchPoint]:
        return list(self._points)

    @property
    def n_points(self) -> int:
        return len(self._points)

    @property
    def start(self) -> SketchPoint:
        return self._points[0]

    @property
    def end(self) -> SketchPoint:
        return self._points[-1]

    def poles_si(self) -> np.ndarray:
        return poles_si(self._points)

    def evaluate_at(self, t: float) -> np.ndarray:
        """Point on the curve in SI metres. ``t`` is clamped to ``[0, 1]``."""
        return evaluate_clamped_bspline(self.poles_si(), self._degree, t)

    def tangent_at_end(self, which: str = 'start') -> np.ndarray:
        """Control-polygon leg at ``start`` (``P1−P0``) or ``end``."""
        poles = self.poles_si()
        if which == 'end':
            return poles[-1] - poles[-2]
        return poles[1] - poles[0]

    def to_polyline(self, n: Optional[int] = None) -> np.ndarray:
        """Tessellation in SI metres for profiles and extrude."""
        return sample_style_spline(self.poles_si(), self._degree, n=n)

    def to_dict(self) -> dict:
        return {
            'type': 'style_spline',
            'name': self.name,
            'degree': self._degree,
            'points': [p.name for p in self._points],
            'points_si': [
                (float(p.x), float(p.y)) for p in self._points
            ],
        }

    @classmethod
    def from_dict(
        cls,
        payload: dict,
        *,
        registry: ColorRegistry,
        units: UnitSystem,
        points: Sequence[SketchPoint],
    ) -> 'SketchStyleSpline':
        """Rebuild from :meth:`to_dict` plus the resolved control points."""
        return cls(
            points=points,
            degree=int(payload['degree']),
            name=str(payload['name']),
            registry=registry,
            units=units,
        )

    def __repr__(self) -> str:
        return (
            f"SketchStyleSpline('{self.name}', degree={self._degree}, "
            f"{len(self._points)} pts)"
        )
