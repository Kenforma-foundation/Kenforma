"""OCC-free profile correspondence for a closed loop.

T4 imports this module and does not copy it. Unequal edge counts stay
in the loft build. This module owns the start point, the centroid
shift, and the winding sign. ``ProfileLoop.vertices`` is empty for a
circle and an ellipse, so their start is this frame, not a vertex index.

The frame is the same for a loop and its reverse. ``n̂`` is flipped so
its dominant component is positive. Components of the unit normal
within ``1e-9`` of the largest magnitude tie, and the tie breaks on
the lowest axis index. ``û`` is the unit projection of world +X onto
that plane, or of world +Y when ``|n̂ · x̂| ≥ 0.9``. That ``0.9``
switch is exact: a normal with ``|n̂ · x̂|`` within a few ulps of
``0.9`` can still change ``û``. ``v̂ = n̂ × û``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

_ERROR_TIE_RAD = 1e-9
_RELATIVE_TIE = 1e-9
_PLANE_LEAVE_M = 1e-9
_WINDING_DOT_MIN = 0.1
_X_HAT = (1.0, 0.0, 0.0)
_Y_HAT = (0.0, 1.0, 0.0)
_NORMAL_SWITCH = 0.9


class CorrespondenceError(ValueError):
    """Raised when a profile correspondence is not defined.

    Messages this class raises:

    * ``ambiguous index`` — two vertices tie inside the restart gate.
    * ``degenerate profile normal`` — the Newell normal (or a supplied
      normal) has zero length.
    * ``a profile point has N coordinates; expected 2 or 3``.
    * ``winding is not defined`` — the unit Newell dot is below ``0.1``,
      or a section leaves its plane by more than ``1e-6`` mm.

    T4 maps these to ``FeatureBuildError`` when the loft is built. This
    module does not import that type.
    """


@dataclass(frozen=True)
class VertexLoop:
    """A closed polygon. A bare sequence of vertices is the same thing."""

    vertices: tuple


@dataclass(frozen=True)
class CircleProfile:
    """A circle. ``vertices`` is empty; the start is ``centre + radius · û``."""

    centre: tuple
    normal: tuple
    radius: float


@dataclass(frozen=True)
class EllipseProfile:
    """An ellipse. ``major`` and ``minor`` are semi-axes.

    ``rotation`` is the major-axis angle from ``û``, counterclockwise
    about the normal, in radians. The start is the major-axis end in
    that direction.
    """

    centre: tuple
    normal: tuple
    major: float
    minor: float
    rotation: float


def deterministic_start_point(
    profile: VertexLoop | Sequence[tuple[float, ...]] | CircleProfile | EllipseProfile,
) -> tuple[float, ...]:
    """Geometric start of one closed profile.

    ``hashing.py`` and ``step.py`` call this name. Creation order is
    not an argument. A vertex loop returns one vertex of the loop. The
    geometric key is the folded polar angle about the centroid. Vertices
    whose angles differ by an arc length of at most
    ``tol = 1e-9 ×`` the loop's bounding-box diagonal are tied, and the
    tie breaks on the lowest vertex index in authored order. Coordinates
    are not rounded. A circle or an ellipse returns ``circle_point`` or
    ``ellipse_point`` at ``t = 0``. The return is that point, not a
    vertex index.
    """
    if isinstance(profile, CircleProfile):
        return circle_point(profile, 0.0)
    if isinstance(profile, EllipseProfile):
        return ellipse_point(profile, 0.0)
    vertices = profile.vertices if isinstance(profile, VertexLoop) else profile
    return _vertex_start(vertices)


def centroid_shift(
    section: Sequence[tuple[float, ...]],
    reference: Sequence[tuple[float, ...]],
) -> int | None:
    """Restart index into ``section``, or None to keep the authored start.

    ``hashing.py`` and ``step.py`` call this name. The return is the
    index, not a record.

    The authored start stays (``None``) unless its unsigned error is
    greater than ``π / n`` and the best vertex's error is at most
    ``π / (2n)``. Vertices whose errors differ by less than ``1e-9``
    rad tie. Index 0 in that tie keeps the authored start. Two or more
    other vertices tying inside the gate raises
    :class:`CorrespondenceError` with message ``ambiguous index``.
    The vertex list is not reversed.
    """
    sec = [_pad3(point) for point in section]
    ref = [_pad3(point) for point in reference]
    n = len(sec)
    if n == 0 or len(ref) == 0:
        return None
    normal = _canonical_normal(_newell(ref))
    centre_sec = _mean(sec)
    centre_ref = _mean(ref)
    target = _project(_sub(ref[0], centre_ref), normal)
    errors = [
        _unsigned_angle(_project(_sub(point, centre_sec), normal), target)
        for point in sec
    ]
    best = min(errors)
    tie = [i for i, error in enumerate(errors) if abs(error - best) < _ERROR_TIE_RAD]
    if 0 in tie:
        return None
    # ``≤ π/(2n)`` with the same 1e-9 rad tie. An exact three-quarter
    # pitch on a square is π/8, and the float angle lands one ulp over.
    quarter = math.pi / (2.0 * n)
    if not (errors[0] > math.pi / n and best - quarter < _ERROR_TIE_RAD):
        return None
    if len(tie) >= 2:
        raise CorrespondenceError('ambiguous index')
    return tie[0]


def section_winding(
    section: Sequence[tuple[float, ...]],
    reference: Sequence[tuple[float, ...]],
) -> tuple[tuple[tuple[float, ...], ...], bool]:
    """Align ``section`` to the winding of ``reference``.

    ``hashing.py`` and ``step.py`` call this name. The sign is
    ``Newell(section) · Newell(reference)`` after both normals are
    unit length. A negative dot reverses the section with the one
    convention ``[s0] + reversed(rest)`` (the authored first vertex
    stays put). A non-negative dot returns the section unchanged.

    The result is not defined, and this raises
    :class:`CorrespondenceError` with message ``winding is not defined``,
    when the absolute unit dot is ``< 0.1`` or either loop leaves its
    Newell plane by more than ``1e-9`` m (``1e-6`` mm). Coordinates are
    SI metres. The vertex list's seam is not shifted; that roll is
    :func:`cyclic_shift_to_centroid_seam`.
    """
    sec = [_pad3(point) for point in section]
    ref = [_pad3(point) for point in reference]
    if len(sec) < 3 or len(ref) < 3:
        raise CorrespondenceError('winding is not defined')
    n_sec = _newell(sec)
    n_ref = _newell(ref)
    if (
        _leaves_plane(sec, n_sec)
        or _leaves_plane(ref, n_ref)
    ):
        raise CorrespondenceError('winding is not defined')
    dot = _dot(_unit(n_sec), _unit(n_ref))
    if abs(dot) < _WINDING_DOT_MIN:
        raise CorrespondenceError('winding is not defined')
    authored = tuple(_as_point(point) for point in section)
    if dot >= 0.0:
        return authored, False
    rest = authored[1:]
    aligned = (authored[0],) + tuple(reversed(rest))
    return aligned, True


def cyclic_shift_to_centroid_seam(section, reference):
    """Roll ``section`` by :func:`centroid_shift`.

    One implementation. ``kenforma.sketch._catmull`` calls this and
    only wraps the result as an array. This does not reverse winding;
    :func:`section_winding` owns that. ``None`` from
    :func:`centroid_shift` keeps the authored start. For a spline the
    seam is ``points[0]``, rebuilt on the same ``k/n`` knots.
    """
    sec = [tuple(float(coord) for coord in point) for point in section]
    ref = [tuple(float(coord) for coord in point) for point in reference]
    if not sec or not ref:
        return sec
    index = centroid_shift(sec, ref)
    if index is None:
        return sec
    k = int(index) % len(sec)
    return sec[k:] + sec[:k]


def circle_point(profile: CircleProfile, t: float) -> tuple:
    """``centre + radius · (cos(t) û + sin(t) v̂)``, ``t`` in ``[0, 2π)``.

    ``t = 0`` is the start. ``t`` increases counterclockwise about the
    normal.
    """
    _normal, u_hat, v_hat = _frame(profile.normal)
    centre = _pad3(profile.centre)
    cos_t = math.cos(t)
    sin_t = math.sin(t)
    point = tuple(
        centre[i] + profile.radius * (cos_t * u_hat[i] + sin_t * v_hat[i])
        for i in range(3)
    )
    return _match_dim(point, profile.centre)


def ellipse_point(profile: EllipseProfile, t: float) -> tuple:
    """``centre + major·cos(t)·m̂ + minor·sin(t)·b̂``.

    ``m̂`` is ``û`` rotated by ``rotation`` about the normal.
    ``b̂ = n̂ × m̂``. ``t = 0`` is the major-axis end in the direction
    of ``rotation``, not the opposite end.
    """
    normal, u_hat, v_hat = _frame(profile.normal)
    major_hat = _add(
        _scale(u_hat, math.cos(profile.rotation)),
        _scale(v_hat, math.sin(profile.rotation)),
    )
    minor_hat = _cross(normal, major_hat)
    centre = _pad3(profile.centre)
    cos_t = math.cos(t)
    sin_t = math.sin(t)
    point = tuple(
        centre[i]
        + profile.major * cos_t * major_hat[i]
        + profile.minor * sin_t * minor_hat[i]
        for i in range(3)
    )
    return _match_dim(point, profile.centre)


def _vertex_start(vertices: Sequence) -> tuple:
    points = list(vertices)
    padded = [_pad3(point) for point in points]
    _normal, u_hat, v_hat = _frame(_newell(padded))
    centroid = _mean(padded)
    tol = _loop_tol(padded)
    deltas = [_sub(point, centroid) for point in padded]
    radius = max((math.sqrt(_dot(delta, delta)) for delta in deltas), default=0.0)
    ang_tol = (tol / radius) if radius > 0.0 else 0.0
    folded = [
        _fold_cut(math.atan2(_dot(v_hat, delta), _dot(u_hat, delta)), ang_tol)
        for delta in deltas
    ]
    best = min(folded) if folded else 0.0
    if radius == 0.0:
        tied = list(range(len(points)))
    else:
        # Arc length ``(angle − best) · radius``. Exactly ``tol`` ties.
        tied = [
            i for i, angle in enumerate(folded)
            if (angle - best) * radius <= tol
        ]
    return _as_point(points[min(tied)])


def _loop_tol(points: Sequence) -> float:
    """``1e-9`` times the loop's axis-aligned bounding-box diagonal."""
    return _RELATIVE_TIE * _bbox_diagonal(points)


def _bbox_diagonal(points: Sequence) -> float:
    if not points:
        return 0.0
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    zs = [point[2] for point in points]
    return math.sqrt(
        (max(xs) - min(xs)) ** 2
        + (max(ys) - min(ys)) ** 2
        + (max(zs) - min(zs)) ** 2
    )


def _fold_cut(angle: float, ang_tol: float) -> float:
    """Keep the ``−û`` direction on the high side of the ``±π`` cut.

    ``atan2`` is in ``(−π, π]``. A vertex on ``−û`` is at ``+π``. Noise
    that pushes it just across the cut returns a value just above
    ``−π``, which would otherwise become the minimum and jump the start
    to that vertex. An angle within ``ang_tol`` of ``−π`` is that same
    direction, folded by ``+2π``. ``ang_tol`` is ``tol / radius``, so
    the band is the loop-scaled length tolerance, not a rounded
    coordinate.
    """
    if angle <= -math.pi + ang_tol:
        return angle + 2.0 * math.pi
    return angle


def _frame(normal: Sequence):
    n_hat = _canonical_normal(_pad3(normal))
    source = _Y_HAT if abs(_dot(n_hat, _X_HAT)) >= _NORMAL_SWITCH else _X_HAT
    u_hat = _unit(_project(source, n_hat))
    v_hat = _cross(n_hat, u_hat)
    return n_hat, u_hat, v_hat


def _canonical_normal(raw: tuple) -> tuple:
    n_hat = _unit(raw)
    magnitudes = [abs(component) for component in n_hat]
    largest = max(magnitudes)
    # Within ``1e-9`` of the largest magnitude the axis is a tie.
    # The lowest index does not move when noise swaps two equal
    # components (a 45° datum, ``n ∝ (1, −1, 0)``).
    tied = [
        index for index, magnitude in enumerate(magnitudes)
        if largest - magnitude <= _RELATIVE_TIE
    ]
    dominant = min(tied)
    if n_hat[dominant] < 0.0:
        return _scale(n_hat, -1.0)
    return n_hat


def _newell(points: Sequence) -> tuple:
    acc = [0.0, 0.0, 0.0]
    count = len(points)
    for i in range(count):
        a = points[i]
        b = points[(i + 1) % count]
        acc[0] += (a[1] - b[1]) * (a[2] + b[2])
        acc[1] += (a[2] - b[2]) * (a[0] + b[0])
        acc[2] += (a[0] - b[0]) * (a[1] + b[1])
    return (acc[0], acc[1], acc[2])


def _unsigned_angle(a: tuple, b: tuple) -> float:
    """``atan2(||a × b||, a · b)``, in ``[0, π]``. Not ``acos``."""
    if _dot(a, a) == 0.0 or _dot(b, b) == 0.0:
        return math.pi
    cross = _cross(a, b)
    return math.atan2(math.sqrt(_dot(cross, cross)), _dot(a, b))


def _leaves_plane(points: Sequence, normal: tuple) -> bool:
    """True when a vertex is more than ``1e-9`` m off the Newell plane."""
    n_hat = _unit(normal)
    centre = _mean(points)
    return any(
        abs(_dot(_sub(point, centre), n_hat)) > _PLANE_LEAVE_M
        for point in points
    )


def _project(vector: tuple, normal: tuple) -> tuple:
    along = _dot(vector, normal)
    return _sub(vector, _scale(normal, along))


def _mean(points: Sequence) -> tuple:
    count = float(len(points))
    return (
        sum(point[0] for point in points) / count,
        sum(point[1] for point in points) / count,
        sum(point[2] for point in points) / count,
    )


def _as_point(point) -> tuple:
    return tuple(float(coord) for coord in point)


def _pad3(point) -> tuple:
    coords = _as_point(point)
    if len(coords) == 2:
        return (coords[0], coords[1], 0.0)
    if len(coords) == 3:
        return coords
    raise CorrespondenceError(
        f'a profile point has {len(coords)} coordinates; expected 2 or 3'
    )


def _match_dim(point3: tuple, template) -> tuple:
    if len(_as_point(template)) == 2:
        return (point3[0], point3[1])
    return point3


def _unit(vector: tuple) -> tuple:
    length = math.sqrt(_dot(vector, vector))
    if length == 0.0:
        raise CorrespondenceError('degenerate profile normal')
    return _scale(vector, 1.0 / length)


def _dot(a: tuple, b: tuple) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: tuple, b: tuple) -> tuple:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _add(a: tuple, b: tuple) -> tuple:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _sub(a: tuple, b: tuple) -> tuple:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _scale(vector: tuple, factor: float) -> tuple:
    return (vector[0] * factor, vector[1] * factor, vector[2] * factor)
