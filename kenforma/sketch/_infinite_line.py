"""
kenforma.sketch._infinite_line
==============================
``sk.infinite_line(p, dir)`` — a construction infinite line (SW 28.14.6).

The line is authored by a sketch point and a direction vector. It is
not a profile edge: loop collection reads ``_lines``, not
``_infinite_lines``. Solver residuals that accept a ``SketchLine``
still see start / end (the point and ``point + dir``).

``to_dict`` writes ``type: infinite_line``. A dump without that kind
is the pre-infinite-line form and loads unchanged.
"""

from __future__ import annotations

import math

import pint

from kenforma.color import EntityType
from kenforma.sketch._entities_geom import SketchLine, SketchPoint
from kenforma.units import Q_, meter


MSG_POINT = (
    'sk.infinite_line(p, dir) requires a SketchPoint for p, '
    'got {got}.'
)
MSG_DIR = (
    'sk.infinite_line(p, dir) requires a direction (dx, dy) of '
    'length Quantities (e.g. (1.0 * mm, 0.0 * mm)), got {got}.'
)
MSG_DIR_COMPONENT = (
    'sk.infinite_line(p, dir) {name} requires a length Quantity '
    '(e.g. 1.0 * mm), got {got}.'
)
MSG_ZERO = 'sk.infinite_line(p, dir) refuses a zero-length direction.'
MSG_DUP = "Infinite line '{name}' already exists in sketch"


class InfiniteLineError(ValueError):
    """``sk.infinite_line`` was refused."""


class SketchInfiniteLine(SketchLine):
    """Infinite construction line through ``point`` along ``dir_si``."""

    def __init__(self, point, dir_si, name, registry, units):
        dx, dy = float(dir_si[0]), float(dir_si[1])
        end = SketchPoint(
            Q_(float(point.x) + dx, meter),
            Q_(float(point.y) + dy, meter),
            name=f'{name}_dir',
            registry=registry,
            units=units,
        )
        super().__init__(point, end, name=name, registry=registry, units=units)
        self._dx = dx
        self._dy = dy

    @property
    def entity_type(self) -> EntityType:
        return EntityType.CONSTRUCTION

    @property
    def point(self) -> SketchPoint:
        return self._start

    @property
    def dir_si(self) -> tuple:
        return (self._dx, self._dy)

    @property
    def end(self) -> SketchPoint:
        self._end._x_si = float(self._start.x) + self._dx
        self._end._y_si = float(self._start.y) + self._dy
        return self._end

    def to_dict(self) -> dict:
        return {
            'type': 'infinite_line',
            'name': self.name,
            'point': self._start.name,
            'dir_si': [self._dx, self._dy],
        }

    def __repr__(self) -> str:
        return (
            f"SketchInfiniteLine('{self.name}', "
            f"point='{self._start.name}', "
            f"dir_si=({self._dx:.4g}, {self._dy:.4g}))"
        )


def parse_direction(direction) -> tuple:
    """Return ``(dx, dy)`` in SI metres, or raise."""
    if not isinstance(direction, (tuple, list)) or len(direction) != 2:
        raise TypeError(MSG_DIR.format(got=type(direction).__name__))
    out = []
    for name, val in (('dx', direction[0]), ('dy', direction[1])):
        if not isinstance(val, pint.Quantity):
            raise TypeError(
                MSG_DIR_COMPONENT.format(name=name, got=type(val).__name__)
            )
        try:
            ok = val.check('[length]')
        except (pint.DimensionalityError, ValueError):
            ok = False
        if not ok:
            raise TypeError(
                MSG_DIR_COMPONENT.format(name=name, got=val.dimensionality)
            )
        out.append(float(val.to(meter).magnitude))
    if not all(math.isfinite(v) for v in out):
        raise InfiniteLineError(MSG_ZERO)
    if math.hypot(out[0], out[1]) < 1e-12:
        raise InfiniteLineError(MSG_ZERO)
    return (out[0], out[1])
