"""
kenforma.sketch._entities
==========================
Concrete sketch entities: SketchPoint, SketchLine, SketchArc, SketchCircle,
SketchConstruction, SketchCurve.
"""

from __future__ import annotations

import math
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Callable, Optional, Union

import numpy as np
import pint

from kenforma.color import ColorRegistry, EntityType, RenderStyle
from kenforma.units import UnitSystem, Q_, inch, meter, radian

from kenforma.sketch._base import (
    SketchPlane, Point2D, ConstraintExpr, SketchEntity
)

from kenforma.sketch._entities_geom import SketchPoint, SketchLine, SketchArc


def _eval_bspline_si(poles, knots, multiplicities, deg, periodic, n):
    """Sample a 2D B-spline whose poles are already SI metres."""
    poles_arr = np.asarray(poles, dtype=float)
    if poles_arr.ndim != 2 or poles_arr.shape[0] < 2:
        return poles_arr.reshape(-1, 2) if poles_arr.size else np.zeros((2, 2))
    if n < 2:
        n = 2
    if not knots:
        count = int(poles_arr.shape[0])
        knots = [0.0] * (deg + 1) + [1.0] * (deg + 1)
        if count > 2:
            inner = [
                (i + 1) / (count - 1) for i in range(count - 2)
            ]
            knots = [0.0] * (deg + 1) + inner + [1.0] * (deg + 1)
        multiplicities = []
    knot_vec = []
    if multiplicities and len(multiplicities) == len(knots):
        for knot, mult in zip(knots, multiplicities):
            knot_vec.extend([float(knot)] * int(mult))
    else:
        knot_vec = [float(k) for k in knots]
    if len(knot_vec) < 2:
        return poles_arr
    low, high = knot_vec[deg], knot_vec[len(poles_arr)]
    if high <= low:
        low, high = knot_vec[0], knot_vec[-1]
    ts = np.linspace(low, high, n, endpoint=not periodic)
    pts = []
    for t in ts:
        pts.append(_de_boor(poles_arr, knot_vec, deg, float(t)))
    return np.asarray(pts, dtype=float)


def _de_boor(poles, knots, deg, t):
    n = len(poles) - 1
    k = deg
    span = k
    for i in range(k, n + 1):
        if t < knots[i + 1] or i == n:
            span = i
            break
    d = [np.array(poles[span - k + j], dtype=float) for j in range(k + 1)]
    for r in range(1, k + 1):
        for j in range(k, r - 1, -1):
            i = span - k + j
            denom = knots[i + k - r + 1] - knots[i]
            alpha = 0.0 if abs(denom) < 1e-15 else (t - knots[i]) / denom
            d[j] = (1.0 - alpha) * d[j - 1] + alpha * d[j]
    return d[k]


class SketchCircle(SketchEntity):
    """
    A full circle defined by center and radius.

    Parameters
    ----------
    center : SketchPoint
    radius : float or pint.Quantity (length)
    name   : str
    """

    def __init__(
        self,
        center:   SketchPoint,
        radius:   Union[float, pint.Quantity],
        name:     str,
        registry: ColorRegistry,
        units:    UnitSystem,
    ):
        super().__init__(name, registry, units)
        self._center    = center
        self._radius_si = self._to_si_length(radius)

    def _to_si_length(self, val) -> float:
        """Convert a length Quantity to SI meters."""
        if not isinstance(val, pint.Quantity):
            raise TypeError(
                f"SketchCircle(radius=...) requires a length Quantity "
                f"(e.g. 1.0 * inch), got {type(val).__name__}."
            )
        return float(val.to(meter).magnitude)

    @property
    def entity_type(self) -> EntityType:
        return EntityType.CIRCLE

    @property
    def center(self) -> SketchPoint:
        return self._center

    @property
    def radius(self) -> float:
        """Radius in SI (meters)."""
        return self._radius_si

    @property
    def radius_display(self) -> pint.Quantity:
        return Q_(self._radius_si, meter).to(self._units.length)

    @property
    def diameter(self) -> float:
        return 2.0 * self._radius_si

    @property
    def area(self) -> float:
        """Area in SI (m²)."""
        return math.pi * self._radius_si ** 2

    @property
    def circumference(self) -> float:
        return 2.0 * math.pi * self._radius_si

    def contains_point(self, p: Point2D) -> bool:
        """True if point is inside the circle."""
        return self._center.position.distance_to(p) <= self._radius_si

    def to_polyline(self, n: int = 128) -> np.ndarray:
        """
        Discretize circle to n points for rendering.
        Returns (n, 2) array in SI coordinates (closed polygon).
        """
        angles = np.linspace(0, 2 * math.pi, n, endpoint=False)
        x = self._center.x + self._radius_si * np.cos(angles)
        y = self._center.y + self._radius_si * np.sin(angles)
        return np.column_stack([x, y])

    def to_dict(self) -> dict:
        payload = {
            'type':      'circle',
            'name':      self.name,
            'center':    self._center.name,
            'radius_si': self._radius_si,
        }
        payload.update(self._convert_dict())
        return payload

    def __repr__(self) -> str:
        return (f"SketchCircle('{self.name}', center='{self._center.name}', "
                f"radius={self.radius_display:.4g~})")


# ── SketchConstruction ────────────────────────────────────────────────────────

class SketchConstruction(SketchEntity):
    """
    A construction entity — wraps any sketch entity with construction
    rendering (dashed, lighter, thinner).

    Construction entities participate in constraints but do not
    produce solid geometry. Typically used for centerlines, symmetry
    axes, and reference geometry.

    Parameters
    ----------
    entity : SketchEntity
        The underlying entity to make into construction geometry.
    name   : str
    """

    def __init__(
        self,
        entity:   SketchEntity,
        name:     str,
        registry: ColorRegistry,
        units:    UnitSystem,
    ):
        super().__init__(name, registry, units)
        self._entity = entity

    @property
    def entity_type(self) -> EntityType:
        return EntityType.CONSTRUCTION

    @property
    def underlying(self) -> SketchEntity:
        """The wrapped geometric entity."""
        return self._entity

    def to_dict(self) -> dict:
        return {
            'type':       'construction',
            'name':       self.name,
            'underlying': self._entity.to_dict(),
        }

    def __repr__(self) -> str:
        return f"SketchConstruction('{self.name}', {self._entity!r})"


# ── SketchCurve (equation-driven) ─────────────────────────────────────────────

class SketchCurve(SketchEntity):
    """
    An equation-driven curve — the killer feature of Kenforma.

    Supports three forms:
    - Parametric: x(t), y(t)  for t ∈ [t0, t1]
    - Explicit:   y = f(x)    for x ∈ [x0, x1]
    - Implicit:   f(x, y) = 0 (marching squares at solve time)
    - Points:     numpy array of (x, y) coordinates

    All coordinates given in ambient units, stored in SI.

    Parameters
    ----------
    form : str
        One of 'parametric', 'explicit', 'implicit', 'points'
    name : str
    n    : int
        Number of evaluation points for GPU sampling.
    """

    def __init__(
        self,
        form:     str,
        name:     str,
        registry: ColorRegistry,
        units:    UnitSystem,
        n:        int = 512,
        # Parametric
        x_func:   Optional[Callable] = None,
        y_func:   Optional[Callable] = None,
        t_range:  Optional[tuple]    = None,
        # Explicit
        f_func:   Optional[Callable] = None,
        x_range:  Optional[tuple]    = None,
        # Implicit
        g_func:   Optional[Callable] = None,
        # Points
        points:   Optional[np.ndarray] = None,
        closed:   bool = False,
    ):
        super().__init__(name, registry, units)
        self._form   = form
        self._n      = n
        self._closed = closed

        # Store callables and ranges
        self._x_func  = x_func
        self._y_func  = y_func
        # t_range is a dimensionless parameter space (0→1 typical).
        # Strip pint units if present — the AST transformer may have wrapped
        # bare floats like (0.0, 1.0) with the ambient length unit, producing
        # (0.0*inch, 1.0*inch). t is not a length; it's a curve parameter.
        self._t_range = (
            tuple(float(v.magnitude) if hasattr(v, 'magnitude') else float(v)
                  for v in t_range)
            if t_range is not None else None
        )
        self._f_func  = f_func
        self._x_range = x_range
        self._g_func  = g_func
        # Ambient units, like every other coordinate this class takes —
        # ``evaluate`` scales them to SI. The comment here used to read
        # "already in SI if from points form", which contradicted both
        # the class docstring above and ``evaluate``'s own points branch;
        # nothing in the code ever treated them as SI.
        self._points  = points

        # Cached evaluated polyline (SI)
        self._polyline_cache: Optional[np.ndarray] = None

    @property
    def entity_type(self) -> EntityType:
        return EntityType.CURVE

    @property
    def form(self) -> str:
        return self._form

    @property
    def n_points(self) -> int:
        return self._n

    @property
    def closed(self) -> bool:
        return self._closed

    def _length_to_si(self, val) -> float:
        """Convert ambient length scalar or pint Quantity to SI meters.

        When a curve function is defined inside a .kenforma file the AST
        transformer wraps bare float literals with the ambient LENGTH unit.
        So `lambda t: t * 8.0` becomes `lambda t: t * Q_(8.0, inch)`, which
        returns a pint Quantity, not a bare float. We must handle both cases:
        - pint Quantity: convert directly, no re-wrapping
        - bare float:    wrap with ambient unit, then convert
        """
        if hasattr(val, 'to'):
            # Already a pint Quantity — convert directly
            return float(val.to(meter).magnitude)
        qty = self._units.wrap_float(float(val))
        return float(qty.to(meter).magnitude)

    def evaluate(self) -> np.ndarray:
        """
        Evaluate the curve to a polyline in SI coordinates.
        Returns (n, 2) array of (x, y) in meters.
        Caches result for subsequent calls.

        Vectorized: passes the full t/x array to the user function at once
        rather than looping in Python, giving 10-100x speedup for large n.
        Falls back to the Python loop if vectorized call raises (e.g. when
        function returns pint Quantities that numpy can't stack directly).
        """
        if self._polyline_cache is not None:
            return self._polyline_cache

        if self._form == 'parametric':
            t      = np.linspace(self._t_range[0], self._t_range[1], self._n)
            result = self._eval_parametric_vectorized(t)

        elif self._form == 'explicit':
            xs_amb = np.linspace(self._x_range[0], self._x_range[1], self._n)
            result = self._eval_explicit_vectorized(xs_amb)

        elif self._form == 'implicit':
            # Marching squares on a bounding grid
            # Crude CPU fallback — GPU version in kernel module
            result = self._march_squares()

        elif self._form == 'points':
            # Points are stored in ambient units. One or two nodes stay
            # that node list (two nodes are one segment). Three or more
            # are the centripetal Catmull–Rom, sampled like the draft
            # stroke, after the span and simplicity checks. A bad curve
            # raises here, including a sketch that only draws it.
            if self._points is not None:
                from kenforma.sketch._catmull import (
                    sample_catmull, validate_points_curve,
                )
                scale = self._length_to_si(1.0)  # 1 ambient unit in SI
                pts = np.asarray(self._points, dtype=float) * scale
                if len(pts) >= 3:
                    validate_points_curve(pts, self._closed, self._name)
                    result = sample_catmull(pts, self._closed)
                else:
                    result = pts
            else:
                result = np.zeros((2, 2))

        elif self._form == 'bspline':
            poles = getattr(self, '_poles_si', None) or ()
            if len(poles) < 2:
                result = np.zeros((2, 2))
            else:
                result = _eval_bspline_si(
                    poles,
                    getattr(self, '_knots', ()) or (),
                    getattr(self, '_multiplicities', ()) or (),
                    int(getattr(self, '_degree', 1) or 1),
                    bool(getattr(self, '_periodic', False)),
                    int(self._n),
                )
        else:
            raise ValueError(f"Unknown curve form: '{self._form}'")

        self._polyline_cache = result
        return result

    def _eval_parametric_vectorized(self, t):
        """Vectorized parametric evaluation — passes full t array to x/y funcs."""
        try:
            xs_raw = self._x_func(t)
            ys_raw = self._y_func(t)
            xs = np.array([self._length_to_si(v) for v in xs_raw], dtype=float)
            ys = np.array([self._length_to_si(v) for v in ys_raw], dtype=float)
            return np.column_stack([xs, ys])
        except (TypeError, ValueError):
            # The user's x_func/y_func may not accept array input
            # (e.g. they call math.sin instead of np.sin). Fall back to
            # element-wise evaluation.
            xs = np.array([self._length_to_si(self._x_func(ti)) for ti in t])
            ys = np.array([self._length_to_si(self._y_func(ti)) for ti in t])
            return np.column_stack([xs, ys])

    def _eval_explicit_vectorized(self, xs_amb):
        """Vectorized explicit evaluation — passes full xs array to f_func."""
        try:
            xs_si  = np.array([self._length_to_si(x) for x in xs_amb], dtype=float)
            ys_raw = self._f_func(xs_amb)
            ys_si  = np.array([self._length_to_si(v) for v in ys_raw], dtype=float)
            return np.column_stack([xs_si, ys_si])
        except (TypeError, ValueError):
            # Same fallback rationale as _eval_parametric_vectorized.
            xs_si = np.array([self._length_to_si(x) for x in xs_amb], dtype=float)
            ys_si = np.array([self._length_to_si(self._f_func(x)) for x in xs_amb], dtype=float)
            return np.column_stack([xs_si, ys_si])

    def _march_squares(self) -> np.ndarray:
        """
        CPU marching squares for implicit curves f(x,y)=0.
        Crude fallback — GPU version replaces this.
        """
        # Sample on a grid in ambient units [-10, 10] x [-10, 10]
        # (placeholder grid — proper version uses sketch bounding box)
        n_grid = 64
        xs = np.linspace(-1.0, 1.0, n_grid)   # ambient units
        ys = np.linspace(-1.0, 1.0, n_grid)
        X, Y = np.meshgrid(xs, ys)
        Z = np.vectorize(self._g_func)(X, Y)

        # Simple contour extraction — collect zero crossings
        pts = []
        for i in range(n_grid - 1):
            for j in range(n_grid - 1):
                cell = [Z[i,j], Z[i,j+1], Z[i+1,j+1], Z[i+1,j]]
                if min(cell) < 0 < max(cell):
                    # Approximate zero crossing at cell center
                    cx = (xs[j] + xs[j+1]) / 2
                    cy = (ys[i] + ys[i+1]) / 2
                    pts.append([self._length_to_si(cx),
                                self._length_to_si(cy)])

        if not pts:
            return np.zeros((2, 2))
        return np.array(pts)

    def invalidate_cache(self) -> None:
        """Clear evaluated polyline cache."""
        self._polyline_cache = None

    def start_point(self) -> Optional[Point2D]:
        """First point of evaluated curve."""
        pts = self.evaluate()
        if len(pts) == 0:
            return None
        return Point2D(pts[0, 0], pts[0, 1])

    def end_point(self) -> Optional[Point2D]:
        """Last point of evaluated curve."""
        pts = self.evaluate()
        if len(pts) == 0:
            return None
        return Point2D(pts[-1, 0], pts[-1, 1])

    def to_dict(self) -> dict:
        return {
            'type':   'curve',
            'form':   self._form,
            'name':   self.name,
            'n':      self._n,
            'closed': self._closed,
        }

    def __repr__(self) -> str:
        return f"SketchCurve('{self.name}', form='{self._form}', n={self._n})"


# ── Sketch ────────────────────────────────────────────────────────────────────



class SketchEllipse(SketchEntity):
    """
    An ellipse defined by center, semi-major axis, semi-minor axis, and rotation.

    Parameters
    ----------
    center     : SketchPoint
    semi_major : float or pint.Quantity  — half the long axis
    semi_minor : float or pint.Quantity  — half the short axis
    angle_deg  : float                   — rotation of major axis from +X (degrees)
    name       : str
    """

    def __init__(
        self,
        center:     'SketchPoint',
        semi_major: Union[float, 'pint.Quantity'],
        semi_minor: Union[float, 'pint.Quantity'],
        angle_deg:  float,
        name:       str,
        registry:   'ColorRegistry',
        units:      'UnitSystem',
    ):
        super().__init__(name, registry, units)
        self._center     = center
        self._semi_major = self._to_si_length(semi_major)
        self._semi_minor = self._to_si_length(semi_minor)
        # angle_deg may be a Pint quantity (AST transformer wraps bare floats)
        import pint as _pint
        if isinstance(angle_deg, _pint.Quantity):
            # Strip units — treat magnitude as degrees (ambient angle unit)
            _deg = float(angle_deg.magnitude)
        else:
            _deg = float(angle_deg)
        self._angle_rad  = _deg * 3.14159265358979 / 180.0

    def _to_si_length(self, val) -> float:
        import pint as _pint
        from kenforma.units import meter
        if not isinstance(val, _pint.Quantity):
            raise TypeError(
                f"SketchEllipse axis requires a length Quantity "
                f"(e.g. 1.0 * inch), got {type(val).__name__}."
            )
        return float(val.to(meter).magnitude)

    @property
    def entity_type(self):
        return EntityType.CIRCLE   # reuse CIRCLE for now

    @property
    def center(self):
        return self._center

    @property
    def semi_major(self) -> float:
        """Semi-major axis in SI (meters)."""
        return self._semi_major

    @property
    def semi_minor(self) -> float:
        """Semi-minor axis in SI (meters)."""
        return self._semi_minor

    @property
    def angle_rad(self) -> float:
        """Rotation angle of major axis (radians)."""
        return self._angle_rad

    @property
    def radius(self) -> float:
        """Compatibility: return semi-major as 'radius' for circle-like code."""
        return self._semi_major

    def to_dict(self) -> dict:
        return {
            'type':       'ellipse',
            'name':       self.name,
            'center':     self._center.name,
            'semi_major': self._semi_major,
            'semi_minor': self._semi_minor,
            'angle_rad':  self._angle_rad,
        }

    def bounding_box_si(self):
        """Axis-aligned bounding box (xmin,ymin,xmax,ymax) in SI."""
        import math
        a, b, t = self._semi_major, self._semi_minor, self._angle_rad
        dx = math.sqrt((a*math.cos(t))**2 + (b*math.sin(t))**2)
        dy = math.sqrt((a*math.sin(t))**2 + (b*math.cos(t))**2)
        cx, cy = self._center.x, self._center.y
        return cx - dx, cy - dy, cx + dx, cy + dy

    def __repr__(self):
        return (f"SketchEllipse('{self.name}', "
                f"a={self._semi_major:.4f}m, b={self._semi_minor:.4f}m, "
                f"angle={math.degrees(self._angle_rad):.1f}°)")


class SketchPolyline(SketchEntity):
    """
    A polyline defined by a list of (x, y) points in SI meters.

    ``closed=True`` (the default) connects the last point back to the
    first — equation-driven profiles (volutes, airfoils, cam lobes).
    ``closed=False`` is an open chain (a rib path of three or more
    points). The geometry hash still reads only ``_points_si``.

    Parameters
    ----------
    points    : list of (float, float)  — (x, y) in SI meters
    name      : str
    closed    : bool
    """

    def __init__(
        self,
        points:   list,
        name:     str,
        registry: 'ColorRegistry',
        units:    'UnitSystem',
        closed:   bool = True,
    ):
        super().__init__(name, registry, units)
        # Store as plain SI float tuples — points are already in meters
        self._points_si = [(float(x), float(y)) for x, y in points]
        self.closed = bool(closed)

        # ── Validation (Tier 2.2) ─────────────────────────────────────────────
        # Catch the silent CAD-correctness bug class: too-few points, zero
        # area, explicit closing point, consecutive duplicates, and
        # self-intersection. Errors raise (clearly broken geometry);
        # warnings are captured for the caller to surface via runner
        # warnings / RunResult. An open chain skips the closed-polygon
        # area test — it is a path, not a section.
        from kenforma.polygon_validation import (
            PolylineValidationResult, validate_polyline,
        )
        if self.closed:
            self._validation = validate_polyline(self._points_si, name=name)
            if self._validation.errors:
                raise ValueError(
                    "; ".join(self._validation.errors)
                )
        else:
            self._validation = PolylineValidationResult()
            if len(self._points_si) < 2:
                raise ValueError(
                    f"Open polyline '{name}' needs at least two points."
                )

    @property
    def entity_type(self):
        return EntityType.CIRCLE   # reuse for now

    @property
    def points_si(self) -> list:
        """List of (x, y) tuples in SI meters."""
        return self._points_si

    @property
    def n_points(self) -> int:
        return len(self._points_si)

    @property
    def validation_warnings(self) -> list:
        """Non-fatal validation warnings captured at construction time."""
        return list(getattr(self, '_validation', None).warnings) \
               if getattr(self, '_validation', None) else []

    def bounding_box_si(self):
        """Axis-aligned bounding box (xmin, ymin, xmax, ymax) in SI."""
        xs = [p[0] for p in self._points_si]
        ys = [p[1] for p in self._points_si]
        return min(xs), min(ys), max(xs), max(ys)

    def to_dict(self) -> dict:
        return {
            'type':   'polyline',
            'name':   self.name,
            'points': self._points_si,
        }

    def __repr__(self):
        return f"SketchPolyline('{self.name}', {len(self._points_si)} pts)"
