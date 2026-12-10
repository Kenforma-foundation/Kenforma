"""Wrapped cylindrical and conical sections.

``(s, z)`` are metres: arc length along the parallel, and axial
distance. The chart is pure Python. OpenCASCADE edges are built in
``kenforma.export.step``, not here.

``WrapLoftError`` subclasses ``FeatureBuildError`` so a wrapped loft
that would export the wrong solid is not swallowed as a warning.
Importing that base pulls ``kenforma.export.step``, whose module
import does not load OpenCASCADE. ``step`` imports this module only
inside the functions that raise, so the cycle is not at import time.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Sequence

from kenforma.export.step import FeatureBuildError
from kenforma.geometry.datum_plane import angle0_basis


class WrapSketchError(ValueError):
    """A wrapped section could not be placed. ``code`` names the reason."""

    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


class WrapLoftError(FeatureBuildError):
    """A wrapped loft was refused, or the sewn solid was not valid.

    ``code`` is ``profile_kind``, ``vertex_count``, or ``winding``
    for those three refusals. The guides sentence and a failed sew
    leave it ``None``. ``FeatureBuildError`` itself has no ``code``.
    """

    def __init__(self, message: str, code: Optional[str] = None):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class WrappedSection:
    """Placement of one wrapped section. No point list."""

    name: str
    sketch_name: str
    surface: str
    radius: float
    half_angle: Optional[float]
    axis: tuple[float, float, float]
    origin: tuple[float, float, float]
    carrier: Optional[str] = None


_Vec = tuple[float, float, float]
_ZERO_EDGE = 1e-15


def _dot(a: Sequence[float], b: Sequence[float]) -> float:
    return float(a[0]) * float(b[0]) + float(a[1]) * float(b[1]) + float(a[2]) * float(b[2])


def _sub(a: Sequence[float], b: Sequence[float]) -> _Vec:
    return (float(a[0]) - float(b[0]), float(a[1]) - float(b[1]), float(a[2]) - float(b[2]))


def _add(a: Sequence[float], b: Sequence[float]) -> _Vec:
    return (float(a[0]) + float(b[0]), float(a[1]) + float(b[1]), float(a[2]) + float(b[2]))


def _scale(a: Sequence[float], k: float) -> _Vec:
    return (float(a[0]) * k, float(a[1]) * k, float(a[2]) * k)


def _norm(a: Sequence[float]) -> float:
    return math.sqrt(_dot(a, a))


def cone_radius(radius_ref: float, half_angle: float, z: float) -> float:
    """``r(z) = r_ref + z tan α``. ``z`` and the radius are metres."""
    return float(radius_ref) + float(z) * math.tan(float(half_angle))


def chart_point(
    *,
    surface: str,
    radius: float,
    half_angle: Optional[float],
    axis: Sequence[float],
    origin: Sequence[float],
    s: float,
    z: float,
) -> _Vec:
    """World point, metres, of chart ``(s, z)``."""
    u0, v0, a = angle0_basis(axis)
    if surface == 'cone':
        if half_angle is None:
            raise WrapSketchError(
                'a cone wrap needs a half-angle.', code='carrier_kind')
        radial = cone_radius(radius, half_angle, z)
    else:
        radial = float(radius)
    if radial <= 0.0:
        raise WrapSketchError(
            'cone radius collapsed at a vertex.', code='cone_radius_collapsed')
    theta = float(s) / radial
    radial_vec = _add(_scale(u0, math.cos(theta) * radial),
                      _scale(v0, math.sin(theta) * radial))
    return _add(origin, _add(radial_vec, _scale(a, float(z))))


def chart_segment_length(
    *,
    surface: str,
    radius: float,
    half_angle: Optional[float],
    s0: float,
    z0: float,
    s1: float,
    z1: float,
) -> float:
    """Length in metres of the chart image of one straight sketch segment.

    A cylinder chart is Euclidean in ``(s, z)``, so the length is
    ``hypot(Δs, Δz)``. A cone is not: the length is the integral of
    the chart speed. ``θ = s / r(z)``, not ``s / r_ref``.
    """
    ds = float(s1) - float(s0)
    dz = float(z1) - float(z0)
    # Cylinder (s, z) is Euclidean. A cone parallel (dz == 0) is an
    # arc of length |Δs|. Anything with axial travel is integrated.
    if surface != 'cone' or half_angle is None or dz == 0.0:
        return math.hypot(ds, dz)

    alpha = float(half_angle)
    tangent = math.tan(alpha)

    def speed(t: float) -> float:
        s = float(s0) + t * ds
        z = float(z0) + t * dz
        radial = cone_radius(radius, alpha, z)
        if radial <= 0.0:
            raise WrapSketchError(
                'cone radius collapsed at a vertex.',
                code='cone_radius_collapsed')
        dr = tangent * dz
        # r dθ/dt = ds − (s/r) dr/dt
        rdtheta = ds - (s / radial) * dr
        return math.sqrt(dr * dr + rdtheta * rdtheta + dz * dz)

    steps = 4000
    total = speed(0.0) + speed(1.0)
    for i in range(1, steps):
        weight = 4.0 if i % 2 else 2.0
        total += weight * speed(i / steps)
    return total / (3.0 * steps)


def cylinder_chord_length(radius: float, delta_s: float) -> float:
    """Straight chord of an arc of length ``delta_s``. Not the edge."""
    if radius <= 0.0:
        return 0.0
    half = float(delta_s) / (2.0 * float(radius))
    return 2.0 * float(radius) * math.sin(half)


def cylinder_sagitta(radius: float, delta_s: float) -> float:
    """How far the chord midpoint sits inside the cylinder."""
    if radius <= 0.0:
        return 0.0
    half = float(delta_s) / (2.0 * float(radius))
    return float(radius) * (1.0 - math.cos(half))


def cylinder_segments_for_sag(radius: float, delta_s: float,
                              sag: float) -> int:
    """Smallest ``n ≥ 1`` so each piece's sagitta stays ≤ ``sag``.

    ``radius``, ``delta_s``, and ``sag`` are metres. A zero span is
    one piece (the endpoints). ``sag ≥ radius`` allows a semicircle
    per piece.
    """
    if radius <= 0.0 or sag <= 0.0:
        return 1
    span = abs(float(delta_s))
    if span == 0.0:
        return 1
    ratio = 1.0 - min(1.0, float(sag) / float(radius))
    max_half = math.acos(max(-1.0, min(1.0, ratio)))
    max_ds = 2.0 * float(radius) * max_half
    if max_ds <= 0.0:
        return 1
    return max(1, math.ceil(span / max_ds))


def section_chart_point(section: WrappedSection, s: float, z: float) -> _Vec:
    return chart_point(
        surface=section.surface,
        radius=section.radius,
        half_angle=section.half_angle,
        axis=section.axis,
        origin=section.origin,
        s=s,
        z=z,
    )


def profile_vertices(sketch) -> Optional[list[tuple[float, float]]]:
    """Closed polyline or closed line loop, in sketch metres.

    ``None`` when the sketch is not one of those. The first point is
    the author's first polyline point, or the first point
    ``_chain_lines_into_closed_loop`` returns. Nothing is rotated.
    """
    if sketch is None:
        return None
    polylines = list((getattr(sketch, '_polylines', None) or {}).values())
    lines = list((getattr(sketch, '_lines', None) or {}).values())
    others = sum(
        len(getattr(sketch, name, None) or {})
        for name in ('_circles', '_ellipses', '_arcs', '_conics',
                     '_parabolas', '_curves'))
    if len(polylines) == 1 and not lines and not others:
        points = list(getattr(polylines[0], '_points_si', None)
                      or getattr(polylines[0], 'points_si', None) or ())
        if len(points) < 3:
            return None
        return [(float(x), float(y)) for x, y in points]
    if lines and not polylines and not others:
        from kenforma.export.step import _chain_lines_into_closed_loop
        chained = _chain_lines_into_closed_loop(lines)
        if not chained:
            return None
        return [(float(point.x), float(point.y)) for point in chained]
    return None


def world_points_of_section(section: WrappedSection, sketch) -> Optional[list[_Vec]]:
    uv = profile_vertices(sketch)
    if uv is None:
        return None
    return [section_chart_point(section, s, z) for s, z in uv]


def lift_planar(frame, uv: Sequence[tuple[float, float]]) -> list[_Vec]:
    origin = frame.origin
    ax_x = frame.ax_x
    ax_y = frame.ax_y
    points = []
    for x, y in uv:
        points.append((
            origin[0] + x * ax_x[0] + y * ax_y[0],
            origin[1] + x * ax_x[1] + y * ax_y[1],
            origin[2] + x * ax_x[2] + y * ax_y[2],
        ))
    return points


def world_newell(points: Sequence[Sequence[float]]) -> _Vec:
    """Area-weighted Newell vector (half the usual vertex sum)."""
    nx = ny = nz = 0.0
    count = len(points)
    for index in range(count):
        x1, y1, z1 = points[index]
        x2, y2, z2 = points[(index + 1) % count]
        nx += (y1 - y2) * (z1 + z2)
        ny += (z1 - z2) * (x1 + x2)
        nz += (x1 - x2) * (y1 + y2)
    return (nx / 2.0, ny / 2.0, nz / 2.0)


def _centroid(points: Sequence[Sequence[float]]) -> _Vec:
    count = float(len(points))
    return (
        sum(point[0] for point in points) / count,
        sum(point[1] for point in points) / count,
        sum(point[2] for point in points) / count,
    )


def windings_oppose(first: Sequence[Sequence[float]],
                    second: Sequence[Sequence[float]]) -> bool:
    """World windings disagree along the loft direction.

    Each section's sign is its Newell vector dotted with the
    centroid-to-centroid direction. Opposite signs are opposite
    windings. A vanishing travel falls back to the neighbour Newell.
    """
    travel = _sub(_centroid(second), _centroid(first))
    if _norm(travel) < _ZERO_EDGE:
        travel = world_newell(second)
    left = _dot(world_newell(first), travel)
    right = _dot(world_newell(second), travel)
    return left * right < 0.0


def surface_edge_samples(
    section: WrappedSection,
    uv: Sequence[tuple[float, float]],
    *,
    per_segment: int = 5,
) -> list[_Vec]:
    """Chart samples of each closed edge, including every midpoint."""
    if len(uv) < 2:
        return []
    count = max(int(per_segment), 3)
    if count % 2 == 0:
        count += 1
    samples: list[_Vec] = []
    ring = list(uv) + [uv[0]]
    for start, end in zip(ring, ring[1:]):
        for index in range(count):
            t = index / (count - 1)
            s = start[0] + t * (end[0] - start[0])
            z = start[1] + t * (end[1] - start[1])
            samples.append(section_chart_point(section, s, z))
    return samples


def planar_refusal(feature: str, sketch_name: str, verb: str) -> str:
    return (f"'{feature}': sketch '{sketch_name}' is a wrapped section; "
            f"{verb} needs a planar profile. Loft wrapped sections instead.")


def profile_kind_refusal(feature: str, sketch_name: str) -> str:
    return (f"'{feature}': sketch '{sketch_name}' is a wrapped section "
            f"whose profile is not a closed polyline or a closed line loop.")


def guides_refusal(feature: str) -> str:
    return (f"'{feature}': a wrapped section does not take guides= in "
            f"this unit. Remove guides= from '{feature}'.")


def vertex_count_refusal(feature: str, n0: int, n1: int,
                         name0: str, name1: str) -> str:
    return (f"'{feature}': loft sections have {n0} and {n1} vertices "
            f"('{name0}', '{name1}'). Every section needs the same count, "
            f"the same start vertex, and the same winding.")


def winding_refusal(feature: str, name0: str, name1: str) -> str:
    return (f"'{feature}': loft sections '{name0}' and '{name1}' wind "
            f"opposite ways. Every section needs the same start vertex "
            f"and the same winding.")


def apex_metres(apex_mm: Sequence[float]) -> _Vec:
    """``expected_attrs`` apex is millimetres. The chart is metres."""
    return (float(apex_mm[0]) * 1e-3,
            float(apex_mm[1]) * 1e-3,
            float(apex_mm[2]) * 1e-3)


def read_carrier(carrier, part=None) -> dict:
    """Cylinder ``FaceFrame`` or a cone ``expected_attrs`` dict.

    Does not widen ``FaceFrame``. A cone apex is converted from
    millimetres. Any other kind is ``carrier_kind``.
    """
    from kenforma.geometry.face_frame import FaceFrame

    if isinstance(carrier, FaceFrame):
        if carrier.kind != 'cylinder' or carrier.axis is None or carrier.radius is None:
            raise WrapSketchError(
                'wrap carrier must be a cylinder or a cone.',
                code='carrier_kind')
        return {
            'surface': 'cylinder',
            'axis': tuple(float(c) for c in carrier.axis),
            'point': tuple(float(c) for c in carrier.point),
            'radius': float(carrier.radius),
            'half_angle': None,
            'apex': None,
            'carrier': getattr(carrier, 'identifier', None),
        }

    attrs = carrier if isinstance(carrier, dict) else None
    if attrs is None and hasattr(carrier, 'identifier') and part is not None:
        from kenforma.drawing.binding.expected import expected_attrs
        from kenforma.geometry.face_frame import named_face_frame
        frame = named_face_frame(part, carrier.identifier)
        if frame is not None and frame.kind == 'cylinder':
            return read_carrier(frame)
        attrs = expected_attrs(carrier, part)
    if not isinstance(attrs, dict):
        raise WrapSketchError(
            'wrap carrier must be a cylinder or a cone.',
            code='carrier_kind')

    kind = attrs.get('kind')
    if kind == 'cylinder':
        point = attrs.get('point')
        axis = attrs.get('axis')
        radius = attrs.get('radius')
        if point is None or axis is None or radius is None:
            raise WrapSketchError(
                'wrap carrier must be a cylinder or a cone.',
                code='carrier_kind')
        # expected_attrs lengths are millimetres. A FaceFrame is not.
        return {
            'surface': 'cylinder',
            'axis': tuple(float(c) for c in axis),
            'point': tuple(float(c) * 1e-3 for c in point),
            'radius': float(radius) * 1e-3,
            'half_angle': None,
            'apex': None,
            'carrier': attrs.get('carrier'),
        }
    if kind == 'cone':
        apex = attrs.get('apex')
        axis = attrs.get('axis')
        half_angle = attrs.get('half_angle')
        if apex is None or axis is None or half_angle is None:
            raise WrapSketchError(
                'wrap carrier must be a cylinder or a cone.',
                code='carrier_kind')
        return {
            'surface': 'cone',
            'axis': tuple(float(c) for c in axis),
            'point': apex_metres(apex),
            'radius': None,
            'half_angle': float(half_angle),
            'apex': apex_metres(apex),
            'carrier': attrs.get('carrier'),
        }
    raise WrapSketchError(
        'wrap carrier must be a cylinder or a cone.',
        code='carrier_kind')
