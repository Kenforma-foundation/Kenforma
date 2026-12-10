"""
kenforma.sketch.transform
=========================
Mirror, linear pattern, circular pattern, and move / copy / rotate /
scale / stretch of sketch entities.

Part-level ``mirror`` / ``pattern_linear`` / ``pattern_circular`` copy
a finished feature. This module copies the entities inside one sketch:
points, lines, arcs, circles, and ellipses. New geometry is added only
through :class:`~kenforma.sketch.Sketch`'s public constructors
(``point``, ``line``, ``arc``, ``circle``, ``ellipse``, ``construction``)
and, for the relationships the solver can hold, ``symmetric`` /
``equal`` / ``on_curve`` / ``distance`` / ``parallel`` / ``angle`` /
``equal_point_line_distance``.

The public names
:class:`SketchTransformError`, :func:`mirror_entities`,
:func:`linear_pattern_entities`, :func:`circular_pattern_entities`,
:func:`move_entities`, :func:`rotate_entities`,
:func:`scale_entities`, and :func:`stretch_entities` are also
re-exported from ``kenforma.sketch``.

Coordinates
-----------
Copies are placed from the coordinates stored on the source
entities. A transform never assigns a solved position onto any
existing point, whether or not that point is in the copied set.
A point stored at x=9 is still at x=9 when the call returns, and
source radii and angles are unchanged. When the sketch already
has constraints and a copied point's solved position differs from
those stored coordinates by more than 1 nm, the transform raises
:class:`SketchTransformError` with code ``unsolved_sketch`` and
names the point. The sketch is left unchanged: no coordinate,
radius, or angle is written, and no snapshot is kept. Radii and
arc angles are not solver columns; a copied circle or arc is
tied to its source with ``sk.equal`` so a later solve keeps the
radius.

Mirror axis
-----------
``axis`` is a :class:`~kenforma.sketch.SketchLine` (a construction
wrapper around a line is unwrapped) or two sketch points. The axis is
the infinite line through them. A zero-length axis raises
:class:`SketchTransformError` with code ``degenerate_axis``.

An entity that lies on that line is not copied: a point within 1 nm
of the line, a line whose endpoints both do, a circle whose centre
does (the circle is its own mirror), an ellipse centred on the line
whose axes already align with it, and an arc whose mirrored span is
the same set of points — including a full-turn arc (sweep a non-zero
multiple of 360°) centred on the line. A line that merely touches the
axis at one end is copied; the on-axis end is the original point.

A point that is not that close, but is still within 1 µm of the axis,
is copied and reported with :class:`SketchTransformWarning`. The
image is about twice that far from the original, and a profile the
exporter chains by point identity will not close.

Construction
------------
A :class:`~kenforma.sketch.SketchConstruction` wrapper is unwrapped,
the underlying geometry is copied, and the copy is wrapped again with
``sk.construction``. The same wrap is applied when the caller passes
the underlying entity and some construction already in the sketch
wraps it. A mirrored centreline stays a centreline.

Symmetric constraint
--------------------
Each mirrored point and its image are registered with
``sk.constrain(sk.symmetric(src, image, about=line))``. That is
``ConstraintBuilder._symmetric``: the midpoint lies on the line and
the segment joining the pair is perpendicular to it. The residual is
point/point/line only, so line, arc, and circle pairs are not given a
``symmetric`` constraint — their endpoints or centres are. A mirrored
circle or arc is also ``sk.equal`` to its source (equal radius). A
point that is reused because it lies on the axis is
``sk.on_curve`` of that axis line, so a later solve keeps it there.
There is no constraint when the axis is two points that no sketch
line joins, because ``symmetric`` and ``on_curve`` need a line.

Patterns
--------
``count`` includes the seed. ``count < 1`` (and a non-integer count,
including ``bool``) raises code ``count`` and does not modify the
sketch. A ``numpy`` integer is accepted. ``count == 1`` adds nothing.

Linear copies sit at ``i * spacing`` along the unit direction, for
``i = 1 .. count-1``. The seed is instance 0. ``skip=(2, 5)`` omits
those instance indices without renumbering (instance 3 stays at
``3 * spacing``). Index 0 is the seed and cannot be skipped.
An index of 0, an index outside ``0 .. count-1``, or the same
index twice, raises code ``skip``. ``direction`` is a line,
two sketch points, or a pair of components. Both components must
be plain numbers, or both length Quantities; ``(1 * mm, 1)`` is
refused. ``spacing`` is a length Quantity. A negative spacing
reverses the direction. A direction with no length uses code
``degenerate_axis``. A spacing of no length (``spacing == 0``, or
shorter than :data:`_DEGENERATE_M`) with ``count > 1`` raises code
``coincident_copy``: every copy would sit on the seed.

Each copied point is held by ``sk.distance`` of ``i * |spacing|``.
When the direction is a sketch line (or two sketch points that
already have one), ``sk.equal_point_line_distance`` keeps the copy
along that line. When the direction is a pair of components, a
construction line from the source point to the copy is held at
that angle. A copied line does not also take ``equal`` or
``parallel``: the two endpoints already fix its length and
direction. Copied circles and arcs take ``sk.equal`` (equal radius).

Circular copies are rotations about ``center``. ``total_angle``
defaults to a full turn (``None``, stored as 360°). It must be an
angle Quantity, the same rule as ``Part.revolve``: ``360 * degree``
or ``2 * pi * radian``. A bare number is refused — it used to be
read as degrees, so ``2 * pi`` became 6.28°. Any non-zero multiple
of 360° (within 1e-6°), including 720°, is spaced by
``total_angle / count``, and the station at ``total_angle`` is not
emitted. 720° with count 5 is four copies at 144° and does not land
on the seed. 360° with count 6 is six instances and not a seventh
on the seed. Any other angle includes both ends:
``total_angle / (count - 1)``, so 90° with count 3 is 0°, 45°, 90°.

A pattern whose stations land on the seed or on each other raises
code ``coincident_copy`` and does not modify the sketch. That
includes a total of 0°, a total within 1e-6° of 0, and 720° with
count 6 (the full-turn step puts a copy at 360°, and 480° on top
of 120°). It also includes an entity the rotation does not move,
such as a point at the centre, and a copy that would land within
1 µm of an existing station. A total such as ``6.28318`` rad or
``360.0001°`` is outside the 1e-6° full-turn check and outside the
1 nm identity check, and at a 10 mm radius the last copy of count 6
still falls inside that 1 µm band. The message names the stations.
Rotating a line about one of its own endpoints reuses that point;
it does not stack a second point on it.

When ``center`` is a sketch point, a copy at an odd multiple of
180° is the point reflection: a construction line from the source
to the copy has the centre as its midpoint. Any other angle is
tied to the live seed and the live centre. A construction spoke
from the centre to the seed and one from the centre to the copy
are equal in length, and the angle between those spokes is the
pattern angle. The radius is not the number the seed had when the
pattern was built, so a radial move (20 mm out to 25 mm) and a
move of the centre are in the formulation. 180° does not also
emit that pair: the orbit and the chord are the same condition
there, and an angle row is the parallel residual. A copied line
does not also take ``equal`` or ``angle``. Copied circles and
arcs take ``sk.equal``.

A later drag of the source is that same formulation. Mirror, a
half turn, and other millimetre-scale seed moves follow: a linear
3 mm / 5 mm move, a +10° or +90° circular move, and a radial or
centre shift all re-solve. The copy stays the rigid image of the
live seed.

Names
-----
Auto-names (``P0``, ``L0``, ``A0``, …) skip a token that is
already in the sketch. A user-named ``P3`` while the copy would
walk the counter through ``P3`` becomes ``P4``; the existing
point is unchanged. Linear and circular patterns do the same as
mirror. There is no ``name`` refusal.
"""

from __future__ import annotations

import math
import operator
import warnings
from typing import Optional

import pint

from kenforma.sketch._base import Point2D, SketchEntity
from kenforma.sketch._entities_curve import (
    SketchCircle,
    SketchConstruction,
    SketchEllipse,
)
from kenforma.sketch._entities_geom import SketchArc, SketchLine, SketchPoint
from kenforma.units import Q_, degree, meter, radian


#: Distance to the axis, in metres, at which a point is treated as
#: lying on it. One nanometre: the same length ``_trim`` uses to call
#: a parameter an endpoint.
_ON_AXIS_M = 1e-9

#: A point farther than this from the axis is an ordinary copy. Inside
#: the band, and outside :data:`_ON_AXIS_M`, the copy is still made and
#: a :class:`SketchTransformWarning` names the point. One micrometre.
_NEAR_AXIS_M = 1e-6

#: An axis or a direction shorter than this, in metres, does not
#: define a line. Well under ``_ON_AXIS_M``, so a real short axis is
#: still an axis. A linear spacing this short stacks the copies.
_DEGENERATE_M = 1e-12

#: How close two direction angles are, in radians, before an arc or
#: an ellipse is treated as its own mirror.
_ANGLE_EPS = 1e-8

#: How close a circular station is to a multiple of 360°, in degrees,
#: before it is the same place as the seed or as another station.
#: The same absolute tolerance the full-turn test uses.
_STATION_EPS_DEG = 1e-6

_SUPPORTED = (SketchPoint, SketchLine, SketchArc, SketchCircle, SketchEllipse)

_MISSING = object()


class SketchTransformError(ValueError):
    """A sketch mirror or pattern that was refused.

    ``code`` is stable:

    * ``count`` — ``count`` is not an integer >= 1
    * ``degenerate_axis`` — the mirror axis, or a pattern direction,
      has no length
    * ``unsupported_entity`` — not a point, line, arc, circle, or ellipse
    * ``coincident_copy`` — a pattern copy lands on the seed, on
      another copy, or within 1 µm of either
    * ``non_finite`` — a length, angle, or coordinate is NaN or infinite
    * ``unsolved`` — the sketch has constraints and they did not solve,
      so a copied point cannot be checked against that geometry
    * ``unsolved_sketch`` — a copied point's solved position differs
      from its stored coordinates by more than 1 nm. Nothing is moved
    * ``fixed_point`` — a moved point is ``sk.fixed_point``
    * ``dimension_pinned`` — a moved point is held by a driving
      dimension (length, distance, radius, angle, length_ratio,
      length_difference) to unselected geometry
    * ``shared_arc_end`` — a moved point is an authored end of an
      unselected arc
    * ``scale_factor`` — ``scale_entities`` was given a factor <= 0
    * ``dimensioned`` — in-place scale of an entity with a driving
      length, radius, or distance
    * ``stretch_arc`` — an arc has one end inside the stretch box
    * ``skip`` — a linear-pattern ``skip`` index is 0 (the seed),
      outside ``0 .. count-1``, or the same index is listed twice
    """

    def __init__(self, message: str, *, code: str):
        super().__init__(message)
        self.code = code


class SketchTransformWarning(UserWarning):
    """A copy was made, and a profile chained by point identity may not close.

    Emitted when a mirrored point is within 1 µm of the axis and more
    than 1 nm from it. The point is not reused, so the extrude chain
    sees two endpoints.
    """


def mirror_entities(sketch, entities, axis) -> list:
    """Add the mirror of ``entities`` across ``axis``.

    ``axis`` is a sketch line or two points (sketch points or
    :class:`~kenforma.sketch.Point2D`). Entities that lie on the axis
    are not copied. A construction entity stays construction. Returns
    the new entities, in the same order as ``entities``, omitting
    anything that was not copied and anything listed twice.

    Each new point is constrained symmetric to its source about the
    axis line when the sketch has that line. A reused on-axis point
    is held on that line. A copied circle or arc has the source's
    radius. See the module docstring.
    """
    entities = _dedupe(_entity_list(entities))
    _require_supported(entities)
    origin, normal, axis_line = _resolve_axis(sketch, axis)
    if not entities:
        return []
    xform = _Mirror(origin, normal)
    edit = _SketchEdit(sketch)
    try:
        _refuse_if_unsolved(sketch, _points_of(entities))
        positions = None
        created, point_map, pairs = _copy_entities(
            sketch, entities, xform, positions,
            reuse_fixed=True, apply=True,
        )
        _constrain_mirror(sketch, point_map, pairs, axis_line)
    except Exception:
        edit.rollback()
        raise
    edit.restore_status()
    return created


def linear_pattern_entities(
    sketch, entities, direction, count, spacing, *, skip=None,
) -> list:
    """Add translated copies of ``entities``.

    The seed is instance 0 and is left where it is. Instance ``i`` is
    translated by ``i * spacing`` along ``direction``. ``count``
    includes the seed, so the copies are instances ``1 .. count-1``.
    ``skip`` is a sequence of those instance indices to omit
    (``skip=(2, 5)`` drops instances 2 and 5 and does not renumber
    the rest). Index 0 is the seed and cannot be skipped.
    An index of 0, an index outside ``0 .. count-1``, or the same
    index twice, raises :class:`SketchTransformError` with
    code ``skip``.
    ``spacing`` is a length Quantity; a negative value reverses
    ``direction``. A spacing of no length raises
    :class:`SketchTransformError` with code ``coincident_copy``.
    Returns the new entities, instance by instance. The same entity
    listed twice is copied once.

    Corresponding points are held ``i * |spacing|`` apart, and along
    the direction line when the sketch has one. See the module docstring.
    """
    count = _require_count(count)
    skip_set = _require_skip(skip, count)
    entities = _dedupe(_entity_list(entities))
    _require_supported(entities)
    (ux, uy), direction_line = _unit_direction(sketch, direction)
    spacing_m = _length_m(spacing, 'spacing')
    instances = [i for i in range(1, count) if i not in skip_set]
    if not instances or not entities:
        return []
    if abs(spacing_m) <= _DEGENERATE_M:
        raise SketchTransformError(
            f"Linear pattern spacing is {spacing!s} ({spacing_m:.6g} m) "
            f"with count={count}, so every copy lands on the seed.",
            code='coincident_copy',
        )
    xforms = [
        _Rigid(dx=ux * spacing_m * i, dy=uy * spacing_m * i)
        for i in instances
    ]
    descriptions = [f"{spacing_m * i:.6g} m" for i in instances]
    direction_angle = None
    if direction_line is None:
        sign = -1.0 if spacing_m < 0.0 else 1.0
        direction_angle = math.atan2(uy * sign, ux * sign)
    return _pattern(
        sketch, entities, xforms, descriptions,
        lambda point_map, pairs, index: _constrain_linear(
            sketch, point_map, pairs, direction_line,
            abs(spacing_m * instances[index]), direction_angle,
        ),
    )


def circular_pattern_entities(
    sketch, entities, center, count, total_angle=None,
) -> list:
    """Add ``count - 1`` rotated copies of ``entities`` about ``center``.

    ``center`` is a sketch point or a :class:`~kenforma.sketch.Point2D`.
    ``total_angle`` defaults to a full turn (``None``). Pass an angle
    Quantity (``360 * degree``, ``2 * pi * radian``). A bare number is
    refused. Any non-zero multiple of 360°, including 720°, is spaced
    by ``total_angle / count`` and does not emit the station at
    ``total_angle``. 720° with count 5 is four copies at 144° and does
    not land on the seed. Any other span is
    ``total_angle / (count - 1)`` and includes both ends. A span whose
    copies land on the seed or on each other raises
    :class:`SketchTransformError` with code ``coincident_copy``.
    Returns the new entities, instance by instance.
    """
    count = _require_count(count)
    entities = _dedupe(_entity_list(entities))
    _require_supported(entities)
    total_deg = _angle_degrees(total_angle)
    cx, cy = _center_xy(center)
    if count == 1 or not entities:
        return []
    angles = _copy_angles_rad(count, total_deg)
    xforms = [
        _Rigid(pivot=(cx, cy), cos_t=math.cos(theta), sin_t=math.sin(theta))
        for theta in angles
    ]
    descriptions = [f"{math.degrees(theta):.6g}°" for theta in angles]
    spokes: dict = {}
    return _pattern(
        sketch, entities, xforms, descriptions,
        lambda point_map, pairs, index: _constrain_circular(
            sketch, point_map, pairs, center, angles[index], spokes,
        ),
    )


def move_entities(sketch, entities, dx, dy, *, copy=False) -> list:
    """Translate ``entities`` by ``(dx, dy)``, or copy them.

    ``dx`` and ``dy`` are length Quantities. ``copy=True`` adds new
    entities through the same path as a one-instance linear pattern
    and returns those copies. Driving length, radius, distance, and
    angle dimensions on the selection are copied onto the images at
    the same value. A distance whose other end is outside the
    selection is not copied. No relation is added between a copy
    and its seed. ``copy=False`` moves free points in place, including
    a shared endpoint that also belongs to an unselected line.
    An authored end of an unselected arc is refused.
    """
    entities = _dedupe(_entity_list(entities))
    _require_supported(entities)
    xform = _Rigid(dx=_length_m(dx, 'dx'), dy=_length_m(dy, 'dy'))
    if copy:
        return _copy_once(sketch, entities, xform, 'translation')
    return _transform_in_place(sketch, entities, xform, 'move_entities')


def rotate_entities(sketch, entities, center, angle, *, copy=False) -> list:
    """Rotate ``entities`` about ``center`` by ``angle``, or copy them.

    ``center`` is a sketch point or a :class:`~kenforma.sketch.Point2D`.
    ``angle`` is an angle Quantity. ``copy=True`` adds new entities
    through the same path as a one-instance circular pattern and
    returns those copies. Driving dimensions are copied onto the
    images the same way as :func:`move_entities`, except a unary
    ``sk.angle(L)`` (absolute from +X) is shifted by ``angle`` and
    wrapped to ``[0, 180°)``. A two-line (relative) angle is
    unchanged. No relation is added between a copy and its seed.
    ``copy=False`` moves free points in place.
    """
    entities = _dedupe(_entity_list(entities))
    _require_supported(entities)
    cx, cy = _center_xy(center)
    theta = _require_angle_rad(angle, 'angle')
    xform = _Rigid(
        pivot=(cx, cy),
        cos_t=math.cos(theta),
        sin_t=math.sin(theta),
    )
    if copy:
        return _copy_once(
            sketch, entities, xform, f'{math.degrees(theta):.6g}°',
            rotation=theta,
        )
    return _transform_in_place(sketch, entities, xform, 'rotate_entities')


def scale_entities(sketch, entities, center, factor, *, copy=False) -> list:
    """Uniform-scale ``entities`` about ``center`` by ``factor``, or copy them.

    ``factor`` must be a number greater than 0. ``copy=True`` adds new
    entities through a one-instance uniform-scale ``_Rigid`` and
    copies driving dimensions onto the images: length, radius, and
    distance are multiplied by ``factor``; angle is unchanged. A
    distance whose other end is outside the selection is not copied.
    No relation is added between a copy and its seed.
    ``copy=False`` refuses if a driving length, radius, or distance
    would change.
    """
    factor = _require_factor(factor)
    entities = _dedupe(_entity_list(entities))
    _require_supported(entities)
    cx, cy = _center_xy(center)
    xform = _Rigid(pivot=(cx, cy), scale=factor)
    if copy:
        return _copy_once(
            sketch, entities, xform, f'scale {factor}', factor=factor,
        )
    _refuse_dimensioned(sketch, entities, 'scale_entities')
    return _transform_in_place(sketch, entities, xform, 'scale_entities')


def stretch_entities(sketch, entities, box, dx, dy) -> list:
    """Translate points of ``entities`` that lie inside ``box``.

    ``box`` is ``((u0, v0), (u1, v1))`` of length Quantities. A line
    that crosses the box stretches. An arc with exactly one end
    inside the box is refused.
    """
    entities = _dedupe(_entity_list(entities))
    _require_supported(entities)
    bounds = _box_bounds(box)
    dx_m = _length_m(dx, 'dx')
    dy_m = _length_m(dy, 'dy')
    moving = _stretch_moving_points(entities, bounds)
    xform = _Rigid(dx=dx_m, dy=dy_m)
    return _transform_in_place(
        sketch, entities, xform, 'stretch_entities', moving=moving,
    )


def _copy_once(
    sketch, entities, xform, description, factor=1.0, rotation=0.0,
) -> list:
    """One ``_pattern`` instance with no seed-to-copy relations.

    Driving dimensions are copied after the geometry exists, not
    inside the pattern constrain callback, so a dry-run never
    writes them and a mid-copy refusal rolls the sketch back.
    ``rotation`` (radians) is added to a unary ``sk.angle(L)``.
    """
    return _pattern(
        sketch, entities, [xform], [description],
        lambda point_map, pairs, index: None,
        after=lambda point_map, pairs: _copy_driving_dimensions(
            sketch, point_map, pairs, factor, rotation=rotation,
        ),
    )


def _pattern(sketch, entities, xforms, descriptions, constrain, after=None):
    """Shared body of the two patterns.

    ``constrain(point_map, pairs, i)`` registers the copy's constraints.
    ``after(point_map, pairs)`` runs once the copies exist, still
    inside the rollback window. Copies are placed from stored
    coordinates. Auto-names skip a token that is already in the
    sketch, the same way mirror does.
    """
    if not entities:
        return []
    edit = _SketchEdit(sketch)
    try:
        _refuse_if_unsolved(sketch, _points_of(entities))
        positions = None
        _refuse_stacked(entities, xforms, descriptions, positions)
        created: list = []
        last_map = last_pairs = None
        for index, xform in enumerate(xforms):
            copies, point_map, pairs = _copy_entities(
                sketch, entities, xform, positions,
                reuse_fixed=False, apply=True,
            )
            constrain(point_map, pairs, index)
            created.extend(copies)
            last_map, last_pairs = point_map, pairs
        if after is not None and last_map is not None:
            after(last_map, last_pairs)
    except Exception:
        edit.rollback()
        raise
    edit.restore_status()
    return created


# ── Transforms ────────────────────────────────────────────────────────────────


class _Mirror:
    """Reflection across the line through ``origin`` with unit normal."""

    def __init__(self, origin, normal):
        self.origin = origin
        self.normal = normal

    def point(self, x: float, y: float) -> tuple:
        ox, oy = self.origin
        nx, ny = self.normal
        vx, vy = x - ox, y - oy
        dot = vx * nx + vy * ny
        return (x - 2.0 * dot * nx, y - 2.0 * dot * ny)

    def direction(self, angle: float) -> float:
        dx, dy = math.cos(angle), math.sin(angle)
        rx, ry = _reflect_free(dx, dy, self.normal)
        return math.atan2(ry, rx)

    @property
    def sweep_factor(self) -> float:
        return -1.0

    def on_axis(self, x: float, y: float) -> bool:
        return self.distance(x, y) <= _ON_AXIS_M

    def distance(self, x: float, y: float) -> float:
        ox, oy = self.origin
        nx, ny = self.normal
        return abs((x - ox) * nx + (y - oy) * ny)


class _Rigid:
    """Translation, rotation about ``pivot``, or uniform scale about it."""

    def __init__(
        self, dx=0.0, dy=0.0, pivot=None, cos_t=1.0, sin_t=0.0, scale=1.0,
    ):
        self.dx = dx
        self.dy = dy
        self.pivot = pivot
        self.cos_t = cos_t
        self.sin_t = sin_t
        self.scale = float(scale)

    def point(self, x: float, y: float) -> tuple:
        if self.pivot is None:
            return (x * self.scale + self.dx, y * self.scale + self.dy)
        px, py = self.pivot
        vx = (x - px) * self.scale
        vy = (y - py) * self.scale
        return (
            px + vx * self.cos_t - vy * self.sin_t,
            py + vx * self.sin_t + vy * self.cos_t,
        )

    def direction(self, angle: float) -> float:
        return angle + math.atan2(self.sin_t, self.cos_t)

    @property
    def sweep_factor(self) -> float:
        return 1.0

    def on_axis(self, x: float, y: float) -> bool:
        return False


def _reflect_free(dx, dy, normal) -> tuple:
    nx, ny = normal
    dot = dx * nx + dy * ny
    return (dx - 2.0 * dot * nx, dy - 2.0 * dot * ny)


# ── Copying ───────────────────────────────────────────────────────────────────


class _New:
    """Placeholder for a point a dry-run tally has not constructed."""


def _warm_cache(sketch) -> dict:
    """Warm-start vectors for ``sketch``, copied so a probe can be undone."""
    from kenforma.solver.solver import _SKETCH_CACHE

    return {
        key: value.copy()
        for key, value in list(_SKETCH_CACHE._cache.items())
        if _SKETCH_CACHE.belongs(key, sketch)
    }


def _restore_warm_cache(sketch, saved: dict) -> None:
    from kenforma.solver.solver import _SKETCH_CACHE

    for key in list(_SKETCH_CACHE._cache):
        if _SKETCH_CACHE.belongs(key, sketch):
            _SKETCH_CACHE._cache.pop(key, None)
    for key, value in saved.items():
        _SKETCH_CACHE._cache[key] = value.copy()


class _SketchEdit:
    """Restore a sketch when a transform raises after it has touched it.

    A successful copy keeps the new entities and leaves every
    source coordinate as stored. It puts ``_system_status`` back so
    the pre-copy solve is not left as the sketch's rank. An
    in-place edit does not restore that status: it re-solves, or
    marks the sketch unsolved when stored geometry no longer
    satisfies the constraints.

    ``rollback`` restores the warm-start cache and puts radii, arc
    angles, and ellipse parameters back with the point coordinates,
    so a refused transform does not keep a probe's cache entries
    or a write the miss put onto an entity.
    """

    def __init__(self, sketch):
        self.sketch = sketch
        self.entities = list(sketch._entities)
        self.constraints = list(sketch._constraints)
        self.counters = dict(sketch._counters)
        # .items() includes the reserved origin; dict(sk._points) omits it.
        self.points = dict(sketch._points.items())
        self.lines = dict(sketch._lines)
        self.arcs = dict(sketch._arcs)
        self.circles = dict(sketch._circles)
        self.ellipses = dict(sketch._ellipses)
        self.style_splines = dict(getattr(sketch, '_style_splines', {}) or {})
        self.constructions = dict(sketch._constructions)
        self.coords = {
            id(point): (point._x_si, point._y_si)
            for point in sketch._points.values()
        }
        self.radii = {
            id(entity): entity._radius_si
            for entity in (
                *sketch._circles.values(),
                *sketch._arcs.values(),
            )
        }
        self.arc_angles = {
            id(entity): (entity._start_rad, entity._sweep_rad)
            for entity in sketch._arcs.values()
        }
        self.ellipse_params = {
            id(entity): (
                entity._semi_major, entity._semi_minor, entity._angle_rad,
            )
            for entity in sketch._ellipses.values()
        }
        self.had_status = hasattr(sketch, '_system_status')
        self.status = getattr(sketch, '_system_status', None)
        self.cache = _warm_cache(sketch)

    def rollback(self) -> None:
        sketch = self.sketch
        sketch._entities[:] = self.entities
        sketch._constraints[:] = self.constraints
        sketch._counters.clear()
        sketch._counters.update(self.counters)
        for store, saved in (
            (sketch._points, self.points),
            (sketch._lines, self.lines),
            (sketch._arcs, self.arcs),
            (sketch._circles, self.circles),
            (sketch._ellipses, self.ellipses),
            (getattr(sketch, '_style_splines', {}), self.style_splines),
            (sketch._constructions, self.constructions),
        ):
            store.clear()
            store.update(saved)
        for point in self.points.values():
            x, y = self.coords[id(point)]
            point._x_si = x
            point._y_si = y
        for entity in (*self.circles.values(), *self.arcs.values()):
            entity._radius_si = self.radii[id(entity)]
        for entity in self.arcs.values():
            entity._start_rad, entity._sweep_rad = self.arc_angles[id(entity)]
        for entity in self.ellipses.values():
            (
                entity._semi_major,
                entity._semi_minor,
                entity._angle_rad,
            ) = self.ellipse_params[id(entity)]
        _restore_warm_cache(sketch, self.cache)
        self.restore_status()

    def restore_status(self) -> None:
        sketch = self.sketch
        if self.had_status:
            sketch._system_status = self.status
        elif hasattr(sketch, '_system_status'):
            del sketch._system_status


def _copy_entities(
    sketch, entities, xform, positions, *,
    reuse_fixed: bool, apply: bool, counts=None,
):
    """Copy ``entities`` through ``xform``.

    Points referenced by more than one entity in this call share one
    image. When ``reuse_fixed`` is set (mirror), a point that lands on
    itself is the original point, and an entity that is its own mirror
    is omitted. ``apply`` false only counts the auto-names.
    """
    point_map: dict = {}
    pairs: list = []
    created = []
    seen_geom: set = set()

    def loc(point) -> tuple:
        if positions is not None and point.name in positions:
            return positions[point.name]
        return (point.x, point.y)

    def image_point(point: SketchPoint):
        if point in point_map:
            return point_map[point]
        x, y = loc(point)
        _finite_pair(x, y, f"point {point.name!r}")
        if reuse_fixed and xform.on_axis(x, y):
            point_map[point] = point
            return point
        ix, iy = xform.point(x, y)
        _finite_pair(ix, iy, f"image of {point.name!r}")
        # A point rotated about itself, or otherwise left within 1 nm,
        # is the original point. A second point is not stacked on it.
        if math.hypot(ix - x, iy - y) <= _ON_AXIS_M:
            point_map[point] = point
            return point
        if apply and isinstance(xform, _Mirror):
            _warn_near_axis(point, xform.distance(x, y))
        if not apply:
            counts['P'] += 1
            marker = _New()
            point_map[point] = marker
            return marker
        new = sketch.point(Q_(ix, meter), Q_(iy, meter))
        point_map[point] = new
        return new

    for entity in entities:
        geom = _geom(entity)
        # A construction wrapper and its underlying are one copy.
        if id(geom) in seen_geom:
            continue
        seen_geom.add(id(geom))
        copy = _copy_one(
            sketch, geom, xform, image_point, counts, apply,
        )
        if copy is None:
            continue
        if apply and not isinstance(geom, SketchPoint):
            pairs.append((geom, copy))
        if _needs_construction(sketch, entity, geom):
            if apply:
                copy = sketch.construction(copy)
            else:
                counts['CL'] += 1
        if apply:
            created.append(copy)
    return created, point_map, pairs


def _copy_one(sketch, entity, xform, image_point, counts, apply):
    if isinstance(entity, SketchPoint):
        image = image_point(entity)
        if image is entity:
            return None
        return image

    if isinstance(entity, SketchLine):
        start = image_point(entity.start)
        end = image_point(entity.end)
        if start is entity.start and end is entity.end:
            return None
        if not apply:
            counts['L'] += 1
            return _New()
        return sketch.line(start, end)

    if isinstance(entity, SketchCircle):
        center = image_point(entity.center)
        if reuse_fixed_same_center(xform, center, entity):
            return None
        if not apply:
            counts['C'] += 1
            return _New()
        return sketch.circle(center, Q_(entity.radius * _xform_scale(xform), meter))

    if isinstance(entity, SketchArc):
        center = image_point(entity.center)
        new_start = xform.direction(entity.start_angle)
        new_sweep = entity.sweep_angle * xform.sweep_factor
        if (center is entity.center
                and _same_arc(entity.start_angle, entity.sweep_angle,
                              new_start, new_sweep)):
            return None
        if not apply:
            counts['A'] += 1
            return _New()
        return sketch.arc(
            center,
            Q_(entity.radius * _xform_scale(xform), meter),
            Q_(new_start, radian),
            Q_(new_sweep, radian),
        )

    if isinstance(entity, SketchEllipse):
        center = image_point(entity.center)
        new_angle = xform.direction(entity.angle_rad)
        if (center is entity.center
                and _same_ellipse_angle(entity.angle_rad, new_angle)):
            return None
        if not apply:
            counts['E'] += 1
            return _New()
        return sketch.ellipse(
            center,
            Q_(entity.semi_major * _xform_scale(xform), meter),
            Q_(entity.semi_minor * _xform_scale(xform), meter),
            math.degrees(new_angle),
        )

    raise SketchTransformError(
        f"Cannot transform {type(entity).__name__}.",
        code='unsupported_entity',
    )


def reuse_fixed_same_center(xform, center, entity) -> bool:
    """A circle whose centre was reused is its own mirror.

    Patterns never reuse a centre, so a translated or rotated circle
    is always a new one. The argument is the image centre, which is
    the original point only when the mirror left it on the axis.
    """
    return center is entity.center and isinstance(xform, _Mirror)


def _needs_construction(sketch, entity, geom) -> bool:
    if isinstance(entity, SketchConstruction):
        return True
    return _wrapped_in_sketch(sketch, geom)


def _wrapped_in_sketch(sketch, geom) -> bool:
    for wrapper in sketch._constructions.values():
        if _geom(wrapper) is geom:
            return True
    return False


def _same_arc(start, sweep, new_start, new_sweep) -> bool:
    """True when the two spans are the same set of points.

    A non-zero multiple of a full turn is the whole circle, whatever
    its start angle, so a 360° arc centred on the mirror axis is its
    own mirror.
    """
    if _full_turn(sweep) and _full_turn(new_sweep):
        return True
    if _angle_close(start, new_start) and abs(sweep - new_sweep) <= _ANGLE_EPS:
        return True
    if (_angle_close(start, new_start + new_sweep)
            and abs(sweep + new_sweep) <= _ANGLE_EPS):
        return True
    return False


def _full_turn(sweep: float) -> bool:
    if abs(sweep) <= _ANGLE_EPS:
        return False
    turns = abs(sweep) / (2.0 * math.pi)
    nearest = round(turns)
    if nearest == 0:
        return False
    return abs(abs(sweep) - nearest * 2.0 * math.pi) <= _ANGLE_EPS


def _same_ellipse_angle(a, b) -> bool:
    """Ellipse axes repeat every half turn."""
    d = (a - b) % math.pi
    if d > math.pi / 2.0:
        d -= math.pi
    return abs(d) <= _ANGLE_EPS


def _angle_close(a, b) -> bool:
    d = (a - b) % (2.0 * math.pi)
    if d > math.pi:
        d -= 2.0 * math.pi
    return abs(d) <= _ANGLE_EPS


def _warn_near_axis(point, distance: float) -> None:
    if not (_ON_AXIS_M < distance <= _NEAR_AXIS_M):
        return
    warnings.warn(
        f"Point {point.name!r} is {distance:.6e} m from the mirror axis "
        f"(more than 1 nm, within 1 µm). It is copied to a separate "
        f"point {2.0 * distance:.6e} m away, so a profile that should "
        f"meet on the axis will not close.",
        SketchTransformWarning,
        stacklevel=4,
    )


# ── Constraints ───────────────────────────────────────────────────────────────


def _constrain_mirror(sketch, point_map, pairs, axis_line) -> None:
    if axis_line is None:
        return
    for src, image in point_map.items():
        if src is image:
            sketch.constrain(sketch.on_curve(src, axis_line))
        else:
            sketch.constrain(sketch.symmetric(src, image, about=axis_line))
    for src, image in pairs:
        if isinstance(src, (SketchCircle, SketchArc)):
            sketch.constrain(sketch.equal(src, image))


def _constrain_linear(
    sketch, point_map, pairs, direction_line, distance_m, direction_angle,
):
    """One independent pair of rows per copied point, plus equal radii.

    ``equal`` and ``parallel`` on a copied line are implied by its
    endpoints and are not added. An ``(x, y)`` direction has no line,
    so a construction line carries the angle instead of
    ``equal_point_line_distance``.
    """
    for src, image in point_map.items():
        if src is image:
            continue
        sketch.constrain(
            sketch.distance(src, image) == Q_(distance_m, meter),
        )
        if direction_line is not None:
            sketch.constrain(sketch.equal_point_line_distance(
                src, direction_line, image, direction_line,
            ))
        else:
            link = sketch.line(src, image)
            sketch.construction(link)
            sketch.constrain(
                sketch.angle(link) == Q_(direction_angle, radian),
            )
    for src, image in pairs:
        if isinstance(src, (SketchCircle, SketchArc)):
            sketch.constrain(sketch.equal(src, image))


def _half_turn(theta: float) -> bool:
    """True when ``theta`` is an odd multiple of 180°."""
    if abs(theta) <= _ANGLE_EPS:
        return False
    steps = abs(theta) / math.pi
    nearest = round(steps)
    if nearest <= 0 or nearest % 2 == 0:
        return False
    return abs(abs(theta) - nearest * math.pi) <= _ANGLE_EPS


def _constrain_circular(sketch, point_map, pairs, center, theta, spokes):
    """Hold each copy without a row another row already implies.

    At 180° the spoke length and the chord are the same condition
    and an angle row is the parallel residual, so the copy is the
    point reflection through ``center`` (a linear midpoint). Any
    other angle uses two construction spokes that share the live
    centre: the copy's spoke equals the seed's spoke, and the angle
    from the seed spoke to the copy spoke is ``theta``. Both read
    the centre and the seed as they are now, not the radius the
    pattern was built at. Line ``equal`` / ``angle`` are not added
    on top of a copied line's endpoints. ``spokes`` remembers the
    seed spoke so later copies of the same point reuse it.
    """
    for src, image in pairs:
        if isinstance(src, (SketchCircle, SketchArc)):
            sketch.constrain(sketch.equal(src, image))
    if not isinstance(center, SketchPoint):
        return
    for src, image in point_map.items():
        if src is image:
            continue
        if math.hypot(src.x - center.x, src.y - center.y) <= _DEGENERATE_M:
            continue
        if _half_turn(theta):
            link = sketch.line(src, image)
            sketch.construction(link)
            sketch.constrain(sketch.midpoint(center, link))
            continue
        spoke_src = spokes.get(id(src))
        if spoke_src is None:
            spoke_src = sketch.line(center, src)
            sketch.construction(spoke_src)
            spokes[id(src)] = spoke_src
        spoke_img = sketch.line(center, image)
        sketch.construction(spoke_img)
        sketch.constrain(sketch.equal(spoke_src, spoke_img))
        sketch.constrain(
            sketch.angle(spoke_src, spoke_img) == Q_(theta, radian),
        )


# ── Solved geometry, names, stacked copies ───────────────────────────────────


def _solved_positions(sketch):
    """Solved point positions, or ``None`` when nothing constrains them.

    ``None`` means nothing constrains the sketch. A dict is the
    solve. Callers compare it with the stored coordinates and never
    assign it onto a point.
    """
    if not sketch.constraints:
        return None
    from kenforma.solver import ConstraintSolver

    result = ConstraintSolver().solve(sketch)
    if not result.converged:
        raise SketchTransformError(
            "The sketch did not solve, so copies cannot be taken from "
            f"its geometry (status={result.status.value}).",
            code='unsolved',
        )
    for name, (x, y) in result.positions.items():
        if not (math.isfinite(x) and math.isfinite(y)):
            raise SketchTransformError(
                f"Solved position of {name!r} is not finite ({x}, {y}).",
                code='non_finite',
            )
    return result.positions


def _refuse_if_unsolved(sketch, points) -> None:
    """Refuse when a copied point's solution is not where it is stored.

    The whole sketch is solved only so those points can be compared.
    No coordinate is written. An empty copy list does not call this.
    """
    if not points or not sketch.constraints:
        return
    positions = _solved_positions(sketch)
    drifted = []
    for point in points:
        solved = positions.get(point.name)
        if solved is None:
            continue
        sx, sy = solved
        if math.hypot(float(sx) - point.x, float(sy) - point.y) > _ON_AXIS_M:
            drifted.append(point.name)
    if not drifted:
        return
    names = ', '.join(repr(name) for name in drifted)
    raise SketchTransformError(
        f"Solved position of {names} differs from the stored "
        f"coordinates by more than 1 nm. Nothing was moved.",
        code='unsolved_sketch',
    )


def _points_of(entities) -> list:
    """Sketch points a transform would read to place ``entities``."""
    points = []
    seen: set = set()
    for entity in entities:
        geom = _geom(entity)
        if isinstance(geom, SketchPoint):
            found = (geom,)
        elif isinstance(geom, SketchLine):
            found = (geom.start, geom.end)
        elif isinstance(geom, (SketchCircle, SketchArc, SketchEllipse)):
            found = (geom.center,)
        else:
            found = ()
        for point in found:
            if id(point) in seen:
                continue
            seen.add(id(point))
            points.append(point)
    return points


def _movable_points(entities) -> list:
    """Sketch points an in-place transform would write.

    Authored arc ends move with the selection. Derived ends follow the
    stored locus after the centre and angles are updated.
    """
    points = []
    seen: set = set()
    for entity in entities:
        geom = _geom(entity)
        if isinstance(geom, SketchPoint):
            found = (geom,)
        elif isinstance(geom, SketchLine):
            found = (geom.start, geom.end)
        elif isinstance(geom, (SketchCircle, SketchEllipse)):
            found = (geom.center,)
        elif isinstance(geom, SketchArc):
            found = (geom.center,)
            if geom.ends_authored:
                found = (geom.center, geom.start, geom.end)
        else:
            found = ()
        for point in found:
            if id(point) in seen:
                continue
            seen.add(id(point))
            points.append(point)
    return points


def _xform_scale(xform) -> float:
    return float(getattr(xform, 'scale', 1.0))


def _transform_in_place(sketch, entities, xform, op_name, *, moving=None):
    """Move free points through ``xform``. Roll back on any refusal."""
    if not entities:
        return []
    points = list(moving) if moving is not None else _movable_points(entities)
    edit = _SketchEdit(sketch)
    try:
        _refuse_if_unsolved(sketch, points)
        _refuse_shared_arc_end(sketch, entities, points, op_name)
        _refuse_fixed_or_pinned(sketch, entities, points, op_name)
        for point in points:
            nx, ny = xform.point(point.x, point.y)
            _finite_pair(nx, ny, f"point {point.name!r}")
            point._x_si = nx
            point._y_si = ny
        _apply_size_and_angles(entities, xform)
    except Exception:
        edit.rollback()
        raise
    _refresh_status_after_in_place(sketch, edit)
    return list(entities)


def _mark_unsolved(sketch) -> None:
    """Drop a stored solve status so chrome cannot report stale solved."""
    if hasattr(sketch, '_system_status'):
        del sketch._system_status


def _refresh_status_after_in_place(sketch, edit) -> None:
    """Re-solve, or mark unsolved. Never restore a pre-edit solved status."""
    if not sketch.constraints:
        edit.restore_status()
        return
    try:
        from kenforma.solver import ConstraintSolver
        result = ConstraintSolver().solve(sketch)
    except Exception:
        _mark_unsolved(sketch)
        return
    if not getattr(result, 'converged', False):
        _mark_unsolved(sketch)
        return
    by_name = {point.name: point for point in sketch._points.values()}
    for name, xy in (result.positions or {}).items():
        point = by_name.get(name)
        if point is None:
            continue
        sx, sy = xy
        if math.hypot(float(sx) - point.x, float(sy) - point.y) > _ON_AXIS_M:
            _mark_unsolved(sketch)
            return


def _refuse_shared_arc_end(sketch, entities, points, op_name) -> None:
    """Refuse a moved authored end that belongs to an unselected arc."""
    selected = {_geom(entity) for entity in entities}
    moving = {id(point) for point in points}
    if not moving:
        return
    for entity in sketch.entities:
        geom = _geom(entity)
        if not isinstance(geom, SketchArc) or not geom.ends_authored:
            continue
        if geom in selected:
            continue
        for role, point in (('start', geom.start), ('end', geom.end)):
            if id(point) not in moving:
                continue
            raise SketchTransformError(
                f'{op_name} cannot move {point.name}: it is an authored '
                f'{role} of unselected arc {geom.name}. Select the arc '
                f'or pass copy=True.',
                code='shared_arc_end',
            )


def _apply_size_and_angles(entities, xform) -> None:
    """Scale radii and rotate stored angles after points have moved."""
    scale = _xform_scale(xform)
    rot = math.atan2(xform.sin_t, xform.cos_t) if hasattr(xform, 'sin_t') else 0.0
    for entity in entities:
        geom = _geom(entity)
        if isinstance(geom, SketchCircle):
            if scale != 1.0:
                geom._radius_si *= scale
        elif isinstance(geom, SketchArc):
            if scale != 1.0:
                geom._radius_si *= scale
            if geom.ends_authored:
                geom._sync_angles_from_points()
            elif abs(rot) > _ANGLE_EPS:
                geom._set_angles(
                    geom._start_rad + rot,
                    geom._sweep_rad * xform.sweep_factor,
                )
            else:
                geom._refresh_derived_ends()
        elif isinstance(geom, SketchEllipse):
            if scale != 1.0:
                geom._semi_major *= scale
                geom._semi_minor *= scale
            if abs(rot) > _ANGLE_EPS:
                geom._angle_rad = xform.direction(geom._angle_rad)


_DRIVING_DIMENSION_KINDS = frozenset({
    'length', 'distance', 'radius', 'angle',
    'length_ratio', 'length_difference',
    'path_length', 'arc_length',
})


def _refuse_fixed_or_pinned(sketch, entities, points, op_name) -> None:
    """Refuse a fixed point, or one pinned to an unselected entity."""
    moving = {id(point) for point in points}
    if not moving:
        return
    for expr in sketch.constraints:
        if expr.kind == 'fixed_point' and id(expr.lhs) in moving:
            name = expr.lhs.name
            raise SketchTransformError(
                f'{op_name} cannot move a fixed point: {name}. '
                f'Remove sk.fixed_point({name}) or pass copy=True.',
                code='fixed_point',
            )
        if expr.is_reference or expr.value is None:
            continue
        if expr.kind not in _DRIVING_DIMENSION_KINDS:
            continue
        pinned = _pinned_moving_point(expr, moving)
        if pinned is not None:
            name = pinned.name
            raise SketchTransformError(
                f'{op_name} cannot move {name}: it is pinned by a '
                f'driving {expr.kind} dimension. Make the dimension '
                f'driven, or pass copy=True.',
                code='dimension_pinned',
            )


def _dimension_points(expr) -> list:
    """Points a driving dimension names, including line/arc/circle ends."""
    points = []

    def take(obj) -> None:
        if obj is None:
            return
        if isinstance(obj, (list, tuple, set, frozenset)):
            for item in obj:
                take(item)
            return
        geom = _geom(obj) if isinstance(obj, SketchEntity) else obj
        if isinstance(geom, SketchPoint):
            points.append(geom)
        elif isinstance(geom, SketchLine):
            points.extend((geom.start, geom.end))
        elif isinstance(geom, SketchArc):
            points.append(geom.center)
            if geom.ends_authored:
                points.extend((geom.start, geom.end))
        elif isinstance(geom, (SketchCircle, SketchEllipse)):
            points.append(geom.center)

    take(expr.lhs)
    if expr.kind not in ('radius', 'arc_length'):
        take(expr.rhs)
    return points


def _pinned_moving_point(expr, moving: set):
    """A moving point held by a driving dimension to an unmoved point."""
    pts = _dimension_points(expr)
    if not pts:
        return None
    moving_pts = [point for point in pts if id(point) in moving]
    unmoved = [point for point in pts if id(point) not in moving]
    if moving_pts and unmoved:
        return moving_pts[0]
    return None


def _refuse_dimensioned(sketch, entities, op_name) -> None:
    """Refuse in-place scale when a driving length/radius/distance is on the set."""
    selected = {_geom(entity) for entity in entities}
    selected.update(_movable_points(entities))
    for expr in sketch.constraints:
        if expr.is_reference or expr.value is None:
            continue
        if expr.kind not in (
            'length', 'radius', 'distance', 'path_length', 'arc_length',
        ):
            continue
        name = _dimensioned_name(expr, selected)
        if name is None:
            continue
        raise SketchTransformError(
            f'{op_name} cannot scale a dimensioned entity: {name}. '
            f'Make the dimension driven, or pass copy=True.',
            code='dimensioned',
        )


def _dimensioned_name(expr, selected) -> Optional[str]:
    sides = [expr.lhs]
    if expr.kind == 'distance':
        sides.append(expr.rhs)
    if expr.kind == 'path_length' and isinstance(expr.lhs, (list, tuple)):
        sides = list(expr.lhs)
    for side in sides:
        if side in selected:
            return getattr(side, 'name', None)
        if isinstance(side, SketchLine) and (
            side.start in selected or side.end in selected
        ):
            return side.name
        if isinstance(side, SketchArc) and side.center in selected:
            return side.name
    return None


def _wrap_unsigned_from_plus_x(radians: float) -> float:
    """Fold a unary ``sk.angle(L)`` into ``[0, π)``.

    That is the stored convention: unsigned from +X. The residual
    is the same at ``θ`` and ``θ + π``.
    """
    folded = math.fmod(radians, math.pi)
    if folded < 0.0:
        folded += math.pi
    if folded >= math.pi - _ANGLE_EPS or folded <= _ANGLE_EPS:
        return 0.0
    return folded


def _shifted_absolute_angle(value, rotation_rad: float):
    """Unary angle dim plus ``rotation_rad``, wrapped to ``[0, π)``."""
    if abs(rotation_rad) <= _ANGLE_EPS:
        return value
    orig = float(value.to(radian).magnitude)
    wrapped = _wrap_unsigned_from_plus_x(orig + rotation_rad)
    qty = Q_(wrapped, radian)
    try:
        return qty.to(value.units)
    except (AttributeError, pint.DimensionalityError):
        return qty


def _copy_driving_dimensions(
    sketch, point_map, pairs, factor, rotation=0.0,
) -> None:
    """Copy driving dimensions onto images after the copies exist.

    Length, radius, and distance values are multiplied by ``factor``.
    A two-line (relative) angle is copied unchanged. A unary
    ``sk.angle(L)`` (absolute from +X) is shifted by ``rotation``
    and wrapped to ``[0, 180°)``. A distance or two-line angle
    whose other operand is outside the selection is skipped.
    Called from ``_copy_once`` after ``_copy_entities``, not from
    the pattern constrain callback, so a dry-run never writes
    dimensions.
    """
    geom_map = {src: image for src, image in pairs}
    geom_map.update(point_map)
    originals = [
        expr for expr in sketch._constraints
        if not expr.is_reference
        and expr.value is not None
        and expr.kind in (
            'length', 'radius', 'distance', 'angle',
            'path_length', 'arc_length',
        )
    ]
    for expr in originals:
        if expr.kind == 'path_length':
            items = (
                expr.lhs if isinstance(expr.lhs, (list, tuple))
                else (expr.lhs,)
            )
            images = [_image_of(item, geom_map) for item in items]
            if any(image is None for image in images):
                continue
            sketch.constrain(
                sketch.path_length(images) == expr.value * factor)
            continue
        new_lhs = _image_of(expr.lhs, geom_map)
        if new_lhs is None:
            continue
        if expr.kind == 'length':
            sketch.constrain(sketch.length(new_lhs) == expr.value * factor)
        elif expr.kind == 'radius':
            sketch.constrain(sketch.radius(new_lhs) == expr.value * factor)
        elif expr.kind == 'arc_length':
            sketch.constrain(
                sketch.arc_length(new_lhs) == expr.value * factor)
        elif expr.kind == 'distance':
            new_rhs = _image_of(expr.rhs, geom_map)
            if new_rhs is None:
                continue
            sketch.constrain(
                sketch.distance(new_lhs, new_rhs) == expr.value * factor,
            )
        else:
            if isinstance(expr.rhs, SketchEntity):
                new_rhs = _image_of(expr.rhs, geom_map)
                if new_rhs is None:
                    continue
                sketch.constrain(sketch.angle(new_lhs, new_rhs) == expr.value)
            else:
                sketch.constrain(
                    sketch.angle(new_lhs)
                    == _shifted_absolute_angle(expr.value, rotation),
                )


def _image_of(obj, geom_map):
    if obj is None:
        return None
    image = geom_map.get(obj)
    if image is None:
        return None
    return image


def _stretch_moving_points(entities, bounds) -> list:
    """Points inside ``bounds``, or a fully-inside arc's centre and ends."""
    moving = []
    seen: set = set()

    def take(point):
        if id(point) in seen:
            return
        seen.add(id(point))
        moving.append(point)

    for entity in entities:
        geom = _geom(entity)
        if isinstance(geom, SketchArc):
            start_in = _in_box(geom.start.x, geom.start.y, bounds)
            end_in = _in_box(geom.end.x, geom.end.y, bounds)
            if start_in != end_in:
                raise SketchTransformError(
                    f'stretch_entities cannot stretch arc {geom.name} '
                    f'across the box edge.',
                    code='stretch_arc',
                )
            if start_in and end_in:
                take(geom.center)
                if geom.ends_authored:
                    take(geom.start)
                    take(geom.end)
            continue
        for point in _movable_points([entity]):
            if _in_box(point.x, point.y, bounds):
                take(point)
    return moving


def _lookup(point, positions) -> tuple:
    if positions is not None and point.name in positions:
        return positions[point.name]
    return (point.x, point.y)


def _refuse_stacked(entities, xforms, descriptions, positions) -> None:
    """Refuse a copy on, or within 1 µm of, the seed or another copy.

    The 1 nm identity check misses a near-full turn that is also
    outside the 1e-6° full-turn test. At 10 mm, ``6.28318`` rad with
    count 6 leaves the last copy about 53 nm from the seed.
    """
    for entity in entities:
        geom = _geom(entity)
        seed = _signature(geom, _Rigid(), positions)
        copies = [
            _signature(geom, xform, positions) for xform in xforms
        ]
        for index, copy in enumerate(copies):
            _refuse_near(
                geom, descriptions[index], seed, copy, other='the seed',
            )
            for earlier in range(index):
                _refuse_near(
                    geom, descriptions[index], copies[earlier], copy,
                    other=f'the copy at {descriptions[earlier]}',
                )


def _refuse_near(geom, where, left, right, *, other: str) -> None:
    gap = _station_gap(left, right)
    if gap is None or gap > _NEAR_AXIS_M:
        return
    if gap <= _ON_AXIS_M:
        if other == 'the seed':
            detail = 'coincides with the seed.'
        else:
            detail = f'coincides with {other}.'
    else:
        detail = (
            f"is {gap:.6e} m from {other} (within 1 µm). "
            f"A near-full turn can fall between the 1e-6° full-turn "
            f"check and the 1 nm stacking check."
        )
    raise SketchTransformError(
        f"Pattern copy of {geom.name!r} at {where} {detail}",
        code='coincident_copy',
    )


def _station_gap(a, b):
    """Metres between two stations, or ``None`` when they differ in kind.

    A gap of 0 is the same station. A gap within 1 µm is the
    near-full-turn band the 1 nm check does not see.
    """
    if a[0] != b[0] or a[0] == 'other':
        return None
    kind = a[0]
    if kind == 'point':
        return _xy_gap(a[1], b[1])
    if kind == 'line':
        direct = max(_xy_gap(a[1], b[1]), _xy_gap(a[2], b[2]))
        flipped = max(_xy_gap(a[1], b[2]), _xy_gap(a[2], b[1]))
        return min(direct, flipped)
    if kind == 'circle':
        return max(_xy_gap(a[1], b[1]), abs(a[2] - b[2]))
    if kind == 'arc':
        radius = max(a[2], b[2], 0.0)
        # A full-turn arc is the same set of points at any start.
        if _full_turn(a[4]) and _full_turn(b[4]):
            angle = 0.0
        else:
            angle = max(_angle_delta(a[3], b[3]), abs(a[4] - b[4])) * radius
        return max(_xy_gap(a[1], b[1]), abs(a[2] - b[2]), angle)
    if kind == 'ellipse':
        radius = max(a[2], a[3], b[2], b[3], 0.0)
        # Axes repeat every half turn: fold into ±π/2, not ±π.
        half = (a[4] - b[4]) % math.pi
        if half > math.pi / 2.0:
            half -= math.pi
        angle = abs(half) * radius
        return max(
            _xy_gap(a[1], b[1]),
            abs(a[2] - b[2]),
            abs(a[3] - b[3]),
            angle,
        )
    return None


def _xy_gap(a, b) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _angle_delta(a, b) -> float:
    d = (a - b) % (2.0 * math.pi)
    if d > math.pi:
        d -= 2.0 * math.pi
    return abs(d)


def _signature(geom, xform, positions):
    def xy(point):
        x, y = _lookup(point, positions)
        return xform.point(x, y)

    if isinstance(geom, SketchPoint):
        return ('point', xy(geom))
    if isinstance(geom, SketchLine):
        return ('line', xy(geom.start), xy(geom.end))
    scale = _xform_scale(xform)
    if isinstance(geom, SketchCircle):
        return ('circle', xy(geom.center), geom.radius * scale)
    if isinstance(geom, SketchArc):
        return (
            'arc', xy(geom.center), geom.radius * scale,
            xform.direction(geom.start_angle),
            geom.sweep_angle * xform.sweep_factor,
        )
    if isinstance(geom, SketchEllipse):
        return (
            'ellipse', xy(geom.center),
            geom.semi_major * scale, geom.semi_minor * scale,
            xform.direction(geom.angle_rad),
        )
    return ('other', id(geom))


# ── Arguments ─────────────────────────────────────────────────────────────────


def _entity_list(entities) -> list:
    if isinstance(entities, SketchEntity):
        return [entities]
    if isinstance(entities, (str, bytes)):
        raise SketchTransformError(
            "entities must be sketch entities, not a string.",
            code='unsupported_entity',
        )
    try:
        return list(entities)
    except TypeError:
        raise SketchTransformError(
            f"Cannot transform {type(entities).__name__}.",
            code='unsupported_entity',
        ) from None


def _dedupe(entities) -> list:
    """Same object listed twice is copied once. Order is kept."""
    seen = set()
    unique = []
    for entity in entities:
        key = id(entity)
        if key in seen:
            continue
        seen.add(key)
        unique.append(entity)
    return unique


def _require_supported(entities) -> None:
    for entity in entities:
        geom = _geom(entity)
        if not isinstance(geom, _SUPPORTED):
            raise SketchTransformError(
                f"Cannot transform {type(entity).__name__}. "
                f"Points, lines, arcs, circles, and ellipses are supported.",
                code='unsupported_entity',
            )


def _geom(entity):
    current = entity
    seen = set()
    while isinstance(current, SketchConstruction):
        if id(current) in seen:
            raise SketchTransformError(
                "Construction wrapper is cyclic.",
                code='unsupported_entity',
            )
        seen.add(id(current))
        current = current.underlying
    return current


def _require_count(count) -> int:
    if isinstance(count, bool):
        raise SketchTransformError(
            f"count must be an integer >= 1, got {count!r}.",
            code='count',
        )
    try:
        index = operator.index(count)
    except TypeError:
        raise SketchTransformError(
            f"count must be an integer >= 1, got {count!r}.",
            code='count',
        ) from None
    if index < 1:
        raise SketchTransformError(
            f"count must be an integer >= 1, got {count!r}.",
            code='count',
        )
    return index


def _require_skip(skip, count: int) -> frozenset:
    """Instance indices a linear pattern omits. The seed is 0.

    Valid skip indices are ``1 .. count-1``. Index 0 is refused
    first, then an index outside ``0 .. count-1``, then a
    duplicate. Each raises code ``skip`` with a fixed message.
    """
    if skip is None:
        items = ()
    elif isinstance(skip, bool):
        items = (skip,)
    elif isinstance(skip, (list, tuple)):
        items = skip
    else:
        try:
            items = (operator.index(skip),)
        except TypeError as exc:
            raise TypeError(
                "skip must be a sequence of instance indices, "
                f"got {type(skip).__name__}."
            ) from exc
    indices = []
    for item in items:
        if isinstance(item, bool):
            raise TypeError(
                "skip entries must be integers, "
                f"got {type(item).__name__}."
            )
        try:
            indices.append(operator.index(item))
        except TypeError as exc:
            raise TypeError(
                "skip entries must be integers, "
                f"got {type(item).__name__}."
            ) from exc
    if 0 in indices:
        raise SketchTransformError(
            'Linear pattern skip cannot include 0 (the seed).',
            code='skip',
        )
    seen: set[int] = set()
    for index in indices:
        if index < 0 or index >= count:
            raise SketchTransformError(
                f"Linear pattern skip index {index} is out of range "
                f"for count={count}; valid indices are 0..{count - 1}.",
                code='skip',
            )
        if index in seen:
            raise SketchTransformError(
                f"Linear pattern skip has duplicate index {index}.",
                code='skip',
            )
        seen.add(index)
    return frozenset(seen)


def _resolve_axis(sketch, axis):
    """``(origin_xy, unit_normal, line_or_none)``."""
    line = _unwrap_line(axis)
    if line is not None:
        frame = _frame(line.start.x, line.start.y, line.end.x, line.end.y)
        return (*frame, line)

    pair = _point_pair(axis)
    if pair is None:
        raise TypeError(
            "axis must be a sketch line or two points, "
            f"got {type(axis).__name__}."
        )
    a, b = pair
    ax, ay = _xy(a, 'axis point')
    bx, by = _xy(b, 'axis point')
    frame = _frame(ax, ay, bx, by)
    found = None
    if isinstance(a, SketchPoint) and isinstance(b, SketchPoint):
        found = _line_joining(sketch, a, b)
    return (*frame, found)


def _frame(ax, ay, bx, by):
    if not all(math.isfinite(value) for value in (ax, ay, bx, by)):
        raise SketchTransformError(
            "The mirror axis is not finite.",
            code='non_finite',
        )
    dx, dy = bx - ax, by - ay
    length = math.hypot(dx, dy)
    if length <= _DEGENERATE_M:
        raise SketchTransformError(
            "The mirror axis has no length.",
            code='degenerate_axis',
        )
    # Unit normal, rotated 90° CCW from the axis direction. The sign
    # cancels in the reflection formula.
    return (ax, ay), (-dy / length, dx / length)


def _unwrap_line(value) -> Optional[SketchLine]:
    current = value
    seen = set()
    while isinstance(current, SketchConstruction):
        if id(current) in seen:
            return None
        seen.add(id(current))
        current = current.underlying
    if isinstance(current, SketchLine):
        return current
    return None


def _point_pair(value):
    if isinstance(value, (str, bytes, SketchEntity)):
        return None
    if isinstance(value, (tuple, list)) and len(value) == 2:
        return value[0], value[1]
    return None


def _xy(value, what: str) -> tuple:
    if isinstance(value, (SketchPoint, Point2D)):
        x, y = float(value.x), float(value.y)
        _finite_pair(x, y, what)
        return x, y
    raise TypeError(
        f"{what} must be a SketchPoint or Point2D, "
        f"got {type(value).__name__}."
    )


def _finite_pair(x, y, what: str) -> None:
    if not (math.isfinite(x) and math.isfinite(y)):
        raise SketchTransformError(
            f"{what} is not finite ({x}, {y}).",
            code='non_finite',
        )


def _line_joining(sketch, a: SketchPoint, b: SketchPoint):
    want = {id(a), id(b)}
    for entity in sketch.entities:
        line = _unwrap_line(entity)
        if line is None:
            continue
        if {id(line.start), id(line.end)} == want:
            return line
    return None


def _unit_direction(sketch, direction):
    """``((ux, uy), line_or_none)``."""
    line = _unwrap_line(direction)
    if line is not None:
        dx = line.end.x - line.start.x
        dy = line.end.y - line.start.y
        return _normalize(dx, dy), line

    pair = _point_pair(direction)
    if pair is not None and all(
        isinstance(point, (SketchPoint, Point2D)) for point in pair
    ):
        ax, ay = _xy(pair[0], 'direction point')
        bx, by = _xy(pair[1], 'direction point')
        found = None
        if isinstance(pair[0], SketchPoint) and isinstance(pair[1], SketchPoint):
            found = _line_joining(sketch, pair[0], pair[1])
        return _normalize(bx - ax, by - ay), found

    dx, dy = _free_vector(direction)
    return _normalize(dx, dy), None


def _normalize(dx, dy) -> tuple:
    if not (math.isfinite(dx) and math.isfinite(dy)):
        raise SketchTransformError(
            "The pattern direction is not finite.",
            code='non_finite',
        )
    length = math.hypot(dx, dy)
    if length <= _DEGENERATE_M:
        raise SketchTransformError(
            "The pattern direction has no length.",
            code='degenerate_axis',
        )
    return dx / length, dy / length


def _free_vector(direction) -> tuple:
    if isinstance(direction, (str, bytes)) or not isinstance(
        direction, (tuple, list)
    ) or len(direction) != 2:
        raise TypeError(
            "direction must be a sketch line, two points, or a pair "
            f"of components, got {type(direction).__name__}."
        )
    left, right = direction
    if isinstance(left, bool) or isinstance(right, bool):
        raise TypeError(
            "A direction component must be a number or a length "
            f"Quantity, got {type(left).__name__} and {type(right).__name__}."
        )
    left_qty = isinstance(left, pint.Quantity)
    right_qty = isinstance(right, pint.Quantity)
    if left_qty != right_qty:
        raise TypeError(
            "Direction components must both be numbers or both be "
            "length Quantities. Mixed unitless and length "
            f"({left!r}, {right!r}) is refused."
        )
    return _component(left), _component(right)


def _component(value) -> float:
    """One dimensionless direction component, or a length Quantity."""
    if isinstance(value, bool):
        raise TypeError(
            "A direction component must be a number or a length "
            f"Quantity, got {type(value).__name__}."
        )
    if isinstance(value, pint.Quantity):
        try:
            magnitude = float(value.to(meter).magnitude)
        except pint.DimensionalityError:
            raise TypeError(
                "A direction component Quantity must be a length."
            ) from None
        if not math.isfinite(magnitude):
            raise SketchTransformError(
                f"A direction component is not finite ({magnitude}).",
                code='non_finite',
            )
        return magnitude
    if isinstance(value, (int, float)):
        magnitude = float(value)
        if not math.isfinite(magnitude):
            raise SketchTransformError(
                f"A direction component is not finite ({magnitude}).",
                code='non_finite',
            )
        return magnitude
    raise TypeError(
        "A direction component must be a number or a length "
        f"Quantity, got {type(value).__name__}."
    )


def _length_m(value, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, pint.Quantity):
        raise TypeError(
            f"{what} requires a length Quantity (e.g. 10 * mm), "
            f"got {type(value).__name__}."
        )
    try:
        magnitude = float(value.to(meter).magnitude)
    except pint.DimensionalityError:
        raise TypeError(
            f"{what} requires a length Quantity."
        ) from None
    if not math.isfinite(magnitude):
        raise SketchTransformError(
            f"{what} is not finite ({magnitude}).",
            code='non_finite',
        )
    return magnitude


def _center_xy(center) -> tuple:
    if isinstance(center, (SketchPoint, Point2D)):
        return _xy(center, 'center')
    raise TypeError(
        "center must be a SketchPoint or Point2D, "
        f"got {type(center).__name__}."
    )


def _require_factor(factor) -> float:
    """A dimensionless scale factor. Must be a finite number > 0."""
    if isinstance(factor, bool) or not isinstance(factor, (int, float)):
        raise TypeError(
            "factor must be a number > 0, "
            f"got {type(factor).__name__}."
        )
    if not math.isfinite(float(factor)):
        raise SketchTransformError(
            f"scale_entities needs a factor > 0, got {factor}.",
            code='non_finite',
        )
    if factor <= 0:
        raise SketchTransformError(
            f"scale_entities needs a factor > 0, got {factor}.",
            code='scale_factor',
        )
    return float(factor)


def _require_angle_rad(angle, what: str) -> float:
    """Radians from a required angle Quantity. A bare number is refused."""
    if isinstance(angle, bool) or not isinstance(angle, pint.Quantity):
        raise TypeError(
            f"{what} requires an angle Quantity "
            "(e.g. 90 * degree or 0.5 * pi * radian). "
            f"A bare number is refused; got {type(angle).__name__}."
        )
    try:
        radians = float(angle.to(radian).magnitude)
    except pint.DimensionalityError:
        raise TypeError(
            f"{what} requires an angle Quantity "
            "(e.g. 90 * degree or 0.5 * pi * radian)."
        ) from None
    if not math.isfinite(radians):
        raise SketchTransformError(
            f"{what} is not finite ({radians}).",
            code='non_finite',
        )
    return radians


def _box_bounds(box) -> tuple:
    """``(u_min, u_max, v_min, v_max)`` in metres from ``((u0, v0), (u1, v1))``."""
    if isinstance(box, (str, bytes)) or not isinstance(box, (tuple, list)) or len(box) != 2:
        raise TypeError(
            "box must be ((u0, v0), (u1, v1)), "
            f"got {type(box).__name__}."
        )
    first, second = box
    if (
        not isinstance(first, (tuple, list)) or len(first) != 2
        or not isinstance(second, (tuple, list)) or len(second) != 2
    ):
        raise TypeError("box must be ((u0, v0), (u1, v1)).")
    u0 = _length_m(first[0], 'box u0')
    v0 = _length_m(first[1], 'box v0')
    u1 = _length_m(second[0], 'box u1')
    v1 = _length_m(second[1], 'box v1')
    return (min(u0, u1), max(u0, u1), min(v0, v1), max(v0, v1))


def _in_box(x: float, y: float, bounds) -> bool:
    u0, u1, v0, v1 = bounds
    return u0 <= x <= u1 and v0 <= y <= v1


def _angle_degrees(total_angle) -> float:
    """Degrees from an angle Quantity. ``None`` is a full turn.

    A bare number is refused. ``Part.revolve`` and ``Assembly`` use
    the same rule: ``360 * degree`` or ``2 * pi * radian``. Reading a
    bare ``2 * pi`` as degrees made a full turn into 6.28°.
    """
    if total_angle is None:
        return 360.0
    if isinstance(total_angle, bool) or not isinstance(total_angle, pint.Quantity):
        raise TypeError(
            "total_angle requires an angle Quantity "
            "(e.g. 360 * degree or 2 * pi * radian). "
            f"A bare number is refused; got {type(total_angle).__name__}."
        )
    try:
        degrees = float(total_angle.to(degree).magnitude)
    except pint.DimensionalityError:
        raise TypeError(
            "total_angle requires an angle Quantity "
            "(e.g. 360 * degree or 2 * pi * radian)."
        ) from None
    if not math.isfinite(degrees):
        raise SketchTransformError(
            f"total_angle is not finite ({degrees}).",
            code='non_finite',
        )
    return degrees


def _copy_angles_rad(count: int, total_deg: float) -> list:
    """Angles of the copies, in radians. The seed at 0 is not included.

    Any non-zero multiple of 360° (within 1e-6°), including 720°,
    is a full turn: the step is ``total / count`` and the station at
    ``total`` is not emitted. 720° with count 5 steps by 144° and
    does not land on the seed. Every other span includes both ends,
    so the step is ``total / (count - 1)``.

    Stations that land on the seed or on each other raise
    ``coincident_copy``. 720° with count 6 is one of those: the step
    ``total / count`` puts a copy at 360°, and 480° on top of 120°.
    """
    turns = total_deg / 360.0
    nearest = round(turns)
    if nearest != 0 and abs(total_deg - nearest * 360.0) <= _STATION_EPS_DEG:
        step = total_deg / count
    else:
        step = total_deg / (count - 1)
    stations = [step * i for i in range(1, count)]
    problems = _station_problems(stations)
    if problems:
        listed = ', '.join(f'{station:.6g}' for station in stations)
        raise SketchTransformError(
            f"Circular pattern copies coincide with the seed or with "
            f"each other: total_angle={total_deg:.6g}°, count={count}, "
            f"stations=[{listed}]°. {problems}",
            code='coincident_copy',
        )
    return [math.radians(station) for station in stations]


def _fold_deg(angle: float) -> float:
    folded = math.fmod(angle, 360.0)
    if folded < 0.0:
        folded += 360.0
    if (folded <= _STATION_EPS_DEG
            or folded >= 360.0 - _STATION_EPS_DEG):
        return 0.0
    return folded


def _station_problems(stations: list) -> str:
    folded = [_fold_deg(station) for station in stations]
    problems = []
    for index, (raw, fold) in enumerate(zip(stations, folded)):
        if fold == 0.0:
            problems.append(
                f"station {raw:.6g}° (copy {index + 1}) lands on the seed"
            )
        for earlier in range(index):
            if abs(fold - folded[earlier]) <= _STATION_EPS_DEG:
                problems.append(
                    f"station {raw:.6g}° (copy {index + 1}) coincides with "
                    f"station {stations[earlier]:.6g}° (copy {earlier + 1})"
                )
    return '; '.join(problems)
