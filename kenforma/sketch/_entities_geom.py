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
from kenforma.units import UnitSystem, Q_, inch, degree, meter, radian

from kenforma.sketch._base import (
    SketchPlane, Point2D, ConstraintExpr, SketchEntity
)

class SketchPoint(SketchEntity):
    """
    A 2D point in a sketch.

    Coordinates are given in ambient units and stored in SI (meters).

    Parameters
    ----------
    x : float or pint.Quantity
        X coordinate (ambient units if bare float).
    y : float or pint.Quantity
        Y coordinate (ambient units if bare float).
    name : str
        Entity name — drives color assignment and viewport label.
    registry : ColorRegistry
    units : UnitSystem
    """

    def __init__(
        self,
        x:        Union[float, pint.Quantity],
        y:        Union[float, pint.Quantity],
        name:     str,
        registry: ColorRegistry,
        units:    UnitSystem,
    ):
        super().__init__(name, registry, units)
        # Convert to SI
        self._x_si = self._to_si_length(x)
        self._y_si = self._to_si_length(y)

    def _to_si_length(self, val) -> float:
        """Convert a length Quantity to SI meters.

        Every dimensional value in a .kenforma file is an explicit
        pint.Quantity; bare numerics raise TypeError.
        """
        if not isinstance(val, pint.Quantity):
            raise TypeError(
                f"SketchPoint(x, y) requires length Quantities "
                f"(e.g. 0.0 * inch), got {type(val).__name__}."
            )
        return float(val.to(meter).magnitude)

    @property
    def entity_type(self) -> EntityType:
        return EntityType.POINT

    @property
    def x(self) -> float:
        """X coordinate in SI (meters)."""
        return self._x_si

    @property
    def y(self) -> float:
        """Y coordinate in SI (meters)."""
        return self._y_si

    @property
    def position(self) -> Point2D:
        """SI position as Point2D."""
        return Point2D(self._x_si, self._y_si)

    @property
    def x_display(self) -> pint.Quantity:
        """X in ambient display units."""
        return Q_(self._x_si, meter).to(self._units.length)

    @property
    def y_display(self) -> pint.Quantity:
        """Y in ambient display units."""
        return Q_(self._y_si, meter).to(self._units.length)

    def distance_to(self, other: 'SketchPoint') -> float:
        """Distance to another point in SI (meters)."""
        return self.position.distance_to(other.position)

    def to_dict(self) -> dict:
        return {
            'type': 'point',
            'name': self.name,
            'x_si': self._x_si,
            'y_si': self._y_si,
        }

    def __repr__(self) -> str:
        u = self._units.length
        xd = Q_(self._x_si, meter).to(u).magnitude
        yd = Q_(self._y_si, meter).to(u).magnitude
        return f"SketchPoint('{self.name}', x={xd:.4g}, y={yd:.4g} {u:~})"


# ── SketchLine ────────────────────────────────────────────────────────────────

class SketchLine(SketchEntity):
    """
    A line segment defined by two SketchPoints.

    Parameters
    ----------
    start : SketchPoint
    end   : SketchPoint
    name  : str
    """

    def __init__(
        self,
        start:    SketchPoint,
        end:      SketchPoint,
        name:     str,
        registry: ColorRegistry,
        units:    UnitSystem,
    ):
        super().__init__(name, registry, units)
        self._start = start
        self._end   = end

    @property
    def entity_type(self) -> EntityType:
        return EntityType.LINE

    @property
    def start(self) -> SketchPoint:
        return self._start

    @property
    def end(self) -> SketchPoint:
        return self._end

    @property
    def length(self) -> float:
        """Length in SI (meters)."""
        return self._start.distance_to(self._end)

    @property
    def length_display(self) -> pint.Quantity:
        """Length in ambient display units."""
        return Q_(self.length, meter).to(self._units.length)

    @property
    def midpoint(self) -> Point2D:
        return self._start.position.midpoint(self._end.position)

    @property
    def direction(self) -> np.ndarray:
        """Unit direction vector from start to end."""
        dx = self._end.x - self._start.x
        dy = self._end.y - self._start.y
        mag = math.sqrt(dx**2 + dy**2)
        if mag < 1e-12:
            return np.array([1.0, 0.0])
        return np.array([dx / mag, dy / mag])

    @property
    def angle(self) -> float:
        """Angle from +X axis in radians."""
        d = self.direction
        return math.atan2(d[1], d[0])

    @property
    def angle_display(self) -> pint.Quantity:
        """Angle in ambient angle units."""
        return Q_(math.degrees(self.angle), degree).to(self._units.angle)

    def normal(self) -> np.ndarray:
        """Unit normal (perpendicular, rotated 90° CCW)."""
        d = self.direction
        return np.array([-d[1], d[0]])

    def to_dict(self) -> dict:
        payload = {
            'type':  'line',
            'name':  self.name,
            'start': self._start.name,
            'end':   self._end.name,
        }
        payload.update(self._convert_dict())
        return payload

    def __repr__(self) -> str:
        return (f"SketchLine('{self.name}', "
                f"start='{self._start.name}', end='{self._end.name}', "
                f"length={self.length_display:.4g~})")


# ── SketchArc ─────────────────────────────────────────────────────────────────

# Ends that still sit on the authored centre / radius / angle locus
# keep those angles, including a stored ±π sweep. Recomputing through
# atan2 would flip the sign at the branch cut and move geometry hashes.
_ARC_END_MATCH_M = 1e-12


class ArcEndOffCircleError(ValueError):
    """Authored arc start or end does not lie on the circle."""


class ArcStartOnCentreError(ArcEndOffCircleError):
    """Authored arc start coincides with the centre; no polar angle."""


def _fmt_length(units: UnitSystem, metres: float) -> str:
    """House length text: integer when whole, else trimmed to 9 dp."""
    unit = units.length
    mag = round(float(Q_(metres, meter).to(unit).magnitude), 9)
    if abs(mag - round(mag)) < 1e-9:
        text = str(int(round(mag)))
    else:
        text = f'{mag:.9f}'.rstrip('0').rstrip('.')
    return f'{text} {unit:~}'


class SketchArc(SketchEntity):
    """
    A circular arc with centre, radius, and start / end SketchPoints.

    Authored from centre, radius, start angle, and sweep angle (the
    ``sk.arc`` / .kenforma form): start and end are derived points on
    that locus. Derived ends stay live — ``start``, ``end``,
    ``start_point``, and ``end_point`` refresh the same SketchPoint
    objects from the stored locus before returning them. Moving the
    centre or radius moves those ends; the angles stay put.

    Only authored ends (both ``start`` and ``end`` passed in) drive
    ``start_angle`` / ``sweep_angle``. If an authored end moves, the
    angles follow. Wrap picks among ``delta``, ``delta + 2π``, and
    ``delta − 2π`` the value with the stored sign closest to the
    previous sweep (a stored zero sweep is CCW). An authored end must
    lie on the circle: ``abs(distance_to_centre − radius)`` within
    ``max(1e-9 m, 1e-6 * r)``. Off-circle authored ends raise
    ``ArcEndOffCircleError`` at authoring time. An authored start on
    the centre raises ``ArcStartOnCentreError``. Derived-end arcs
    never reach this check. Live derived ends are an A2 prerequisite.

    Parameters
    ----------
    center      : SketchPoint
    radius      : float or pint.Quantity (length)
    start_angle : float or pint.Quantity (angle) — from +X axis
    sweep_angle : float or pint.Quantity (angle) — CCW positive;
                  a stored zero is CCW
    name        : str
    start, end  : optional SketchPoint — when both are given they are
                  the authored ends; angles are derived from them.
                  Omit both (the .kenforma sk.arc form) to derive them.
    """

    def __init__(
        self,
        center:      SketchPoint,
        radius:      Union[float, pint.Quantity],
        start_angle: Union[float, pint.Quantity],
        sweep_angle: Union[float, pint.Quantity],
        name:        str,
        registry:    ColorRegistry,
        units:       UnitSystem,
        start:       Optional[SketchPoint] = None,
        end:         Optional[SketchPoint] = None,
    ):
        super().__init__(name, registry, units)
        self._center      = center
        self._radius_si   = self._to_si_length(radius)
        self._start_rad   = self._to_si_angle(start_angle)
        self._sweep_rad   = self._to_si_angle(sweep_angle)
        self._bind_ends(start, end)

    def _to_si_length(self, val) -> float:
        """Convert length to SI meters, handling dimensionless Quantities."""
        if isinstance(val, pint.Quantity):
            if val.dimensionality == pint.Quantity(0, '').dimensionality:
                qty = self._units.wrap_float(float(val.magnitude))
                return float(qty.to(meter).magnitude)
            return float(val.to(meter).magnitude)
        qty = self._units.wrap_float(float(val))
        return float(qty.to(meter).magnitude)

    def _to_si_angle(self, val) -> float:
        if isinstance(val, pint.Quantity):
            return float(val.to(radian).magnitude)
        qty = Q_(float(val), self._units.angle)
        return float(qty.to(radian).magnitude)

    def _bind_ends(
        self,
        start: Optional[SketchPoint],
        end:   Optional[SketchPoint],
    ) -> None:
        """Attach start / end SketchPoints, derived or authored."""
        if start is None and end is None:
            self._start = self._derive_end_point('start', self._start_rad)
            self._end = self._derive_end_point(
                'end', self._start_rad + self._sweep_rad,
            )
            self._ends_authored = False
            return
        if start is None or end is None:
            raise TypeError(
                'SketchArc start and end must both be given, or neither.'
            )
        if not isinstance(start, SketchPoint):
            raise TypeError(
                'SketchArc(start=...) requires a SketchPoint, '
                f'got {type(start).__name__}.'
            )
        if not isinstance(end, SketchPoint):
            raise TypeError(
                'SketchArc(end=...) requires a SketchPoint, '
                f'got {type(end).__name__}.'
            )
        self._start = start
        self._end = end
        self._ends_authored = True
        self._refuse_authored_ends_off_circle()
        self._sync_angles_from_points()

    def _derive_end_point(self, role: str, angle: float) -> SketchPoint:
        """A SketchPoint on the circle at ``angle``. Not a sketch entity."""
        x = self._center.x + self._radius_si * math.cos(angle)
        y = self._center.y + self._radius_si * math.sin(angle)
        return SketchPoint(
            Q_(x, meter), Q_(y, meter),
            name=f'{self.name}.{role}',
            registry=self._registry,
            units=self._units,
        )

    def _locus_xy(self, angle: float) -> tuple[float, float]:
        return (
            self._center.x + self._radius_si * math.cos(angle),
            self._center.y + self._radius_si * math.sin(angle),
        )

    def _end_match_tol(self) -> float:
        return max(_ARC_END_MATCH_M, 1e-9 * abs(self._radius_si))

    def _ends_match_stored_angles(self) -> bool:
        """True when start / end still sit on the stored angle locus."""
        sx, sy = self._locus_xy(self._start_rad)
        ex, ey = self._locus_xy(self._start_rad + self._sweep_rad)
        tol = self._end_match_tol()
        return (
            math.hypot(self._start.x - sx, self._start.y - sy) <= tol
            and math.hypot(self._end.x - ex, self._end.y - ey) <= tol
        )

    def _refresh_derived_ends(self) -> None:
        """Write the stored locus onto the derived end points in place."""
        if self._ends_authored:
            return
        sx, sy = self._locus_xy(self._start_rad)
        self._start._x_si = sx
        self._start._y_si = sy
        ex, ey = self._locus_xy(self._start_rad + self._sweep_rad)
        self._end._x_si = ex
        self._end._y_si = ey

    def _set_angles(self, start_rad: float, sweep_rad: float) -> None:
        """Kernel setter: store start / sweep; derived ends follow."""
        self._start_rad = float(start_rad)
        self._sweep_rad = float(sweep_rad)
        self._refresh_derived_ends()

    def _unwrap_sweep(self, delta: float) -> float:
        """Pick among ``delta`` and ``delta ± 2π`` nearest the stored sweep.

        The stored sign is kept via ``math.copysign``. A stored zero
        sweep is CCW. ``atan2`` deltas live in ``[-2π, 2π]``, so one
        candidate is always same-sign or zero.
        """
        two_pi = 2.0 * math.pi
        previous = self._sweep_rad
        candidates = (delta, delta + two_pi, delta - two_pi)
        want = math.copysign(1.0, previous) if previous != 0.0 else 1.0
        signed = [
            c for c in candidates
            if c == 0.0 or math.copysign(1.0, c) == want
        ]
        return min(signed, key=lambda c: abs(c - previous))

    def _off_circle_tol(self) -> float:
        return max(1e-9, 1e-6 * abs(self._radius_si))

    def _refuse_authored_ends_off_circle(self) -> None:
        """Refuse authored ends that do not sit on the circle.

        Authoring only. Derived-end arcs never reach this check.
        """
        if not self._ends_authored:
            return
        radius = abs(self._radius_si)
        tol = self._off_circle_tol()
        for role, point in (('start', self._start), ('end', self._end)):
            dist = math.hypot(
                point.x - self._center.x, point.y - self._center.y,
            )
            if role == 'start' and dist <= self._end_match_tol():
                raise ArcStartOnCentreError(
                    f'SketchArc {self.name!r}: authored start lies on the '
                    f'centre; no polar angle can be derived.'
                )
            if abs(dist - radius) > tol:
                raise ArcEndOffCircleError(
                    f'SketchArc {self.name!r}: authored {role} lies '
                    f'{_fmt_length(self._units, dist)} from the centre, '
                    f'not on radius {_fmt_length(self._units, radius)}.'
                )

    def _sync_angles_from_points(self) -> None:
        """Derive start / sweep from authored ends; derived ends skip.

        Authoring already refused off-circle ends
        (``abs(distance_to_centre − radius)`` beyond
        ``max(1e-9 m, 1e-6 * r)``). This method does not re-check;
        reads, emit, hash, and solve never raise it.
        """
        if not self._ends_authored:
            return
        if self._ends_match_stored_angles():
            return
        dxs = self._start.x - self._center.x
        dys = self._start.y - self._center.y
        dxe = self._end.x - self._center.x
        dye = self._end.y - self._center.y
        start = math.atan2(dys, dxs)
        end = math.atan2(dye, dxe)
        self._start_rad = start
        self._sweep_rad = self._unwrap_sweep(end - start)

    @property
    def entity_type(self) -> EntityType:
        return EntityType.ARC

    @property
    def center(self) -> SketchPoint:
        return self._center

    @property
    def start(self) -> SketchPoint:
        """Start SketchPoint. Derived unless the caller authored both ends."""
        self._refresh_derived_ends()
        return self._start

    @property
    def end(self) -> SketchPoint:
        """End SketchPoint. Derived unless the caller authored both ends."""
        self._refresh_derived_ends()
        return self._end

    @property
    def ends_authored(self) -> bool:
        """True when start / end were passed in, not derived from angles."""
        return self._ends_authored

    @property
    def radius(self) -> float:
        """Radius in SI (meters)."""
        return self._radius_si

    @property
    def radius_display(self) -> pint.Quantity:
        return Q_(self._radius_si, meter).to(self._units.length)

    @property
    def start_angle(self) -> float:
        """Start angle in radians (from authored ends; stored otherwise)."""
        self._sync_angles_from_points()
        return self._start_rad

    @property
    def sweep_angle(self) -> float:
        """Sweep angle in radians (CCW positive; authored ends drive it)."""
        self._sync_angles_from_points()
        return self._sweep_rad

    @property
    def end_angle(self) -> float:
        """End angle in radians."""
        return self.start_angle + self.sweep_angle

    @property
    def start_point(self) -> Point2D:
        """Arc start as Point2D (not a SketchPoint; that is ``start``)."""
        self._refresh_derived_ends()
        return Point2D(self._start.x, self._start.y)

    @property
    def end_point(self) -> Point2D:
        """Arc end as Point2D (not a SketchPoint; that is ``end``)."""
        self._refresh_derived_ends()
        return Point2D(self._end.x, self._end.y)

    @property
    def arc_length(self) -> float:
        """Arc length in SI (meters)."""
        return abs(self._radius_si * self.sweep_angle)

    def point_at(self, t: float) -> Point2D:
        """
        Point on arc at parameter t ∈ [0, 1].
        t=0 → start, t=1 → end.
        """
        angle = self.start_angle + t * self.sweep_angle
        return Point2D(
            self._center.x + self._radius_si * math.cos(angle),
            self._center.y + self._radius_si * math.sin(angle),
        )

    def to_polyline(self, n: int = 64) -> np.ndarray:
        """
        Discretize arc to n+1 points for rendering.
        Returns (n+1, 2) array in SI coordinates.
        """
        ts     = np.linspace(0.0, 1.0, n + 1)
        angles = self.start_angle + ts * self.sweep_angle
        x      = self._center.x + self._radius_si * np.cos(angles)
        y      = self._center.y + self._radius_si * np.sin(angles)
        return np.column_stack([x, y])

    def emitted_source(self) -> dict:
        """Call shape a .kenforma emitter would write for this arc.

        Derived ends keep the centre / radius / angle form so existing
        sketches stay byte-identical. Authored ends name the points.
        """
        self._sync_angles_from_points()
        if self._ends_authored:
            return {
                'type':      'arc',
                'name':      self.name,
                'center':    self._center.name,
                'radius_si': self._radius_si,
                'start':     self._start.name,
                'end':       self._end.name,
            }
        return {
            'type':      'arc',
            'name':      self.name,
            'center':    self._center.name,
            'radius_si': self._radius_si,
            'start_rad': self._start_rad,
            'sweep_rad': self._sweep_rad,
        }

    def to_dict(self) -> dict:
        self._sync_angles_from_points()
        payload = {
            'type':        'arc',
            'name':        self.name,
            'center':      self._center.name,
            'radius_si':   self._radius_si,
            'start_rad':   self._start_rad,
            'sweep_rad':   self._sweep_rad,
        }
        if self._ends_authored:
            payload['start'] = self._start.name
            payload['end'] = self._end.name
        payload.update(self._convert_dict())
        return payload

    def __repr__(self) -> str:
        return (f"SketchArc('{self.name}', center='{self._center.name}', "
                f"radius={self.radius_display:.4g~}, "
                f"sweep={math.degrees(self._sweep_rad):.1f}°)")


# ── SketchCircle ──────────────────────────────────────────────────────────────

