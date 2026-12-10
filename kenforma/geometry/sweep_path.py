"""
kenforma.geometry.sweep_path
============================
Pure sweep contract shared by the kernel, the STEP builder, and the UI.

TJ-T6 (``docs/design/tj-t6-general-sweep.md``). No OpenCASCADE here.
Phase 2 ``Part.sweep`` and the MakePipeShell helper will call these
functions so the plain tests and the solid agree. Neither calls them
at this head. The circle block in
``FeatureEvaluator._sweep_along_spine`` does not: PR #2649 owns its
``Add`` flags.

Units are SI. Angles that are stored are radians. A callable is never
stored; samples are rounded with :func:`kenforma.geometry.hashing._num`
(12 significant digits) before they become parameter values.
"""

from __future__ import annotations

import math
import numbers
from dataclasses import dataclass
from decimal import Decimal

from kenforma.geometry.hashing import _num

SAMPLE_COUNT = 33
TWIST_F0_EPS = 1e-9
PROFILE_DISTANCE_LIMIT_M = 1e-4
BUILD_CURVE3D_TOLERANCE = 1e-7
BUILD_CURVE3D_CONTINUITY = 'C2'
BUILD_CURVE3D_MAX_DEGREE = 14
EMPTY_FIELD = 1e9
# Angle under this, between a binormal and a tangent, is parallel.
# 1e-8 in the cosine (about 0.008°) left an ill-conditioned frame.
BINORMAL_MIN_ANGLE_DEG = 1.0
# Consecutive path points closer than this are the same point.
# Also the helix length floor: OCC's Precision::Confusion is 1e-7 mm
# (1e-10 m). A radius or pitch under this gap is not a usable cylinder.
POINT_GAP_M = 1e-7
HELIX_MIN_M = POINT_GAP_M
# A swept solid at or under this is noise. Matches the cut epsilon.
SWEEP_VOLUME_EPS_MM3 = 1e-6
# O2. The orientation post-check samples at most this many points on
# one section. Two of them are ±90° from the tilt axis.
ORIENTATION_SAMPLE_CAP = 4
# |n · T| under this is a profile in the path's plane (collapsed).
# It is not a 60° tilt limit. The spec's XZ helix volume is
# area · cos γ · L with no bound on γ.
ORIENTATION_DEGENERATE_DOT = 1e-6
# Rounded end radii closer than this, relative to the larger one, are
# the same cylinder. An equal pair crashes Geom_ConicalSurface, and a
# near-equal pair puts the apex very far away.
END_RADIUS_REL = 1e-9
# Normal-plane 10 mm square, helix R20 / pitch 15 / 2 turns, correction
# off on the binormal frame. area · L is 25311.157; OCC 7.9 and 8.0.1
# measure 25311.137. Correction on tilts it to 25132.72.
HELIX_NORMAL_VOLUME_MM3 = 25311.14
HELIX_NORMAL_VOLUME_TOL_MM3 = 0.05

# This landing's helix axis. The stored binormal is the axis, so a
# later non-Z axis is what gets stored. (0, 0, 1) only because the
# axis is fixed at +Z here.
HELIX_AXIS = (0.0, 0.0, 1.0)

AUXILIARY_REFUSED = "orientation 'auxiliary' is not a sweep mode."
BINORMAL_REQUIRED = "orientation 'binormal' needs binormal=."
BINORMAL_REFUSED = "binormal= is only valid when orientation is 'binormal'."
PARALLEL_BINORMAL = 'A binormal parallel to the path tangent is refused.'
BINORMAL_FINITE = 'A binormal must be finite.'
TWIST_F0 = 'A twist law must be 0 at the start of the path.'
TWIST_BOTH = 'Pass twist_rad or a twist law, not both.'
TWIST_RAD_TYPE = 'twist_rad is a float in radians, not a Quantity.'
TWIST_FINITE = 'A twist angle must be finite.'
TWIST_MULTI_EDGE = (
    'A twist needs a one-edge path. A polyline or a multi-edge '
    'sketch cannot carry twist_rad or a twist law.'
)
GUIDE_NOT_TOUCHING = 'sweep guide {g} does not touch the profile.'
GUIDE_EMPTY = 'sweep guide {g} is empty.'
GUIDE_MULTI_EDGE = (
    'sweep {name}: a guide curve needs a one-edge path on this build.'
)
GUIDE_TOO_MANY = (
    'sweep {name}: {n} guides are not supported yet; use one guide.'
)
GUIDE_TOUCH_M = 1e-6
THIN_NONPOSITIVE = 'sweep thin needs a wall thickness > 0, got {t}.'
THIN_TOO_THICK = (
    'sweep {name}: thin wall {t} is thicker than the profile allows.'
)
THIN_SHARP_CORNER = (
    'sweep {name}: thin wall cannot mitre a sharp corner.'
)
THIN_FACE = "'{name}': the thin-sweep section face could not be built."
THIN_DIRS = frozenset({'inside', 'outside', 'both'})
HAND_VALUE = "hand must be 'right' or 'left'."
HELIX_POSITIVE = (
    'Helix radius, pitch, turns, and end radius must be greater than 0.'
)
HELIX_TYPE = (
    'Helix radius, pitch, turns, and end radius must be numbers, not bools.'
)
HELIX_KIND = (
    'Helix radius, pitch, turns, and end radius must be numbers, not {kind}.'
)
HELIX_LENGTH = (
    'Helix radius, pitch, and end radius must be at least 1e-7 m.'
)
HELIX_CURVE = (
    'Helix length must be at least 1e-7 m.'
)
PATH_FEATURE_REQUIRED = (
    'a helix or polyline path is stored as path_feature.'
)
PATH_FEATURE_REFUSED = (
    'path_feature is only for a helix or polyline path.'
)
POINT_REPEAT = "'{name}': the path repeats a point."
PATH_SHORT = "'{name}': the path needs at least two points."
PATH_NONFINITE = "'{name}': the path has a non-finite point."
PATH_REVERSAL = "'{name}': the path reverses on itself."
PATH_CLOSED = "'{name}': a closed sweep path is refused."
TANGENT_FINITE = 'A path tangent must be finite.'
PLANE_NORMAL_FINITE = 'A plane normal must be finite.'
END_RADIUS_SAME = (
    'Helix end radius must differ from the radius. Omit it for a cylinder.'
)
SCALE_POSITIVE = 'Scale must be greater than 0.'
SCALE_FINITE = 'Scale must be finite.'
SCALE_TYPE = 'Scale must be a number greater than 0.'

NOT_CLOSED = "'{name}': the sweep profile is not closed."
FAR_FROM_PATH = (
    "'{name}': the profile face is farther than 0.0001 m from the path start."
)
SELF_INTERSECTION = "'{name}': the sweep intersects itself."
HAS_HOLE = "'{name}': the sweep profile has a hole."
NO_VOLUME = "'{name}': the sweep produced a solid with no volume."

PALETTE_TITLE = 'Sweep…'
PALETTE_STEM = 'Sweep'
PALETTE_DESCRIPTION = (
    'Sweep a closed profile along a sketch path, a helix, or a 3D polyline.'
)
PALETTE_KEYWORDS = (
    'helix', 'twist', 'spine', 'orientation', 'path', 'pipe', 'spring', 'coil',
)
ASSEMBLY_REFUSAL = 'Sweeps belong on a part. Open the part, then place one.'
STATUS_NOT_CLOSED = (
    'The sweep profile is not closed. Close the sketch, then sweep.'
)
STATUS_FAR = (
    'The profile is farther than 0.0001 m from the path start. '
    'Move it onto the path, then sweep.'
)
STATUS_SELF = 'The sweep intersects itself.'
STATUS_HOLE = (
    'The sweep profile has a hole. Remove the inner profile, then sweep.'
)
STATUS_NO_VOLUME = 'The sweep produced a solid with no volume.'
STATUS_TWIST_LAW = (
    'This sweep uses a twist law written in code. Edit the script.'
)
STATUS_TWIST_MULTI_EDGE = (
    'A twist needs a one-edge path. Drop the twist, or use a helix '
    'or a single-edge sketch.'
)
ORIENTATION_MISMATCH = (
    "'{name}': the sweep section does not follow the orientation law."
)
FEATURES_SOLID_ORDER = (
    'Extrude', 'Rib…', 'Sweep…', 'Hole', 'Fillet', 'Chamfer', 'Draft',
    'Shell',
)
DRAWING_TIER = 'hide'

# The 3D-polyline fixture OCC measured. RightCorner, contact off,
# gives area × length on corrected Frenet. Transformed gives 2172.28
# and fails the check. WithCorrection does not move a perpendicular
# section on a Frenet frame. On a binormal it does: the section squares
# to the tangent projected off the binormal.
# P3: a circle in the arc's plane is volume 0 with correction off and
# 5054.182 with correction on. Frenet sweeps derive correction on.
COPLANAR_CIRCLE_VOLUME_MM3 = 5054.182
# OCCT 7.9 and 8.0.1. WithCorrection on T4's polygon guide-as-spine
# moves a deliberately non-perpendicular section off the guide by
# this many millimetres. That caller passes False.
GUIDE_CORRECTION_OFFSET_MM = (0.39, 2.0)
POLYLINE_PATH_MM = (
    (0.0, 0.0, 0.0),
    (40.0, 0.0, 15.0),
    (40.0, 30.0, 40.0),
    (10.0, 30.0, 70.0),
)
POLYLINE_SQUARE_MM = 8.0
TRANSFORMED_POLYLINE_VOLUME_MM3 = 2172.28

_FRAMES = frozenset({'frenet', 'corrected_frenet', 'binormal'})
_PATHS = frozenset({'straight', 'sketch', 'helix', 'polyline'})


def round_hash_float(value: float) -> float:
    """The float ``hashing._num`` will store: 12 significant digits."""
    return float(_num(float(value), where='sweep sample'))


def sweep_notice(name: str) -> str:
    """GL label for one undrawn sweep. One spelling, shared with T2's list."""
    return f"Sweep '{name}' built, but the 3D view can't draw it yet."


def not_closed_message(name: str) -> str:
    return NOT_CLOSED.format(name=name)


def far_from_path_message(name: str) -> str:
    return FAR_FROM_PATH.format(name=name)


def self_intersection_message(name: str) -> str:
    return SELF_INTERSECTION.format(name=name)


def has_hole_message(name: str) -> str:
    return HAS_HOLE.format(name=name)


def no_volume_message(name: str) -> str:
    return NO_VOLUME.format(name=name)


def _wrap_degrees(angle: float) -> float:
    """Degrees in ``(-180, 180]``. ``-180`` folds to ``180``."""
    if isinstance(angle, bool) or not isinstance(angle, (int, float)):
        raise TypeError('An orientation angle is a number of degrees.')
    if not math.isfinite(angle):
        raise ValueError('An orientation angle must be finite.')
    wrapped = math.fmod(float(angle) + 180.0, 360.0)
    if wrapped < 0.0:
        wrapped += 360.0
    wrapped -= 180.0
    if wrapped == -180.0:
        return 180.0
    return wrapped


def orientation_postcheck_samples(tilt_axis_deg: float) -> tuple[float, ...]:
    """At most four samples per section, including ±90° from the tilt axis.

    O2. The post-check does not walk the section. The tuple is the
    tilt axis, the opposite direction, and the two points ±90° from
    the axis, in degrees. The ±90° points are where a tilt moves the
    profile the most. Fewer than four distinct angles is a bug in
    the wrap, not a smaller cap.
    """
    axis = _wrap_degrees(tilt_axis_deg)
    samples = (
        _wrap_degrees(axis - 90.0),
        _wrap_degrees(axis + 90.0),
        axis,
        _wrap_degrees(axis + 180.0),
    )
    if len(samples) > ORIENTATION_SAMPLE_CAP:
        raise ValueError(
            'An orientation post-check takes at most '
            f'{ORIENTATION_SAMPLE_CAP} samples per section.'
        )
    if len(set(samples)) != ORIENTATION_SAMPLE_CAP:
        raise ValueError(
            'An orientation post-check needs four distinct samples, '
            'including the ±90° points.'
        )
    return samples


def no_volume_reason(name: str, volume_mm3: float) -> str | None:
    """The volume sentence, or ``None`` when the solid is above the noise.

    Phase 2 raises ``SweepNoVolume`` with this sentence, and it runs
    this check before ``BRepAlgoAPI_Check``. A collapsed solid can
    fail both. The check comes first so the error is stable.
    ``sweep_path`` does not import the exporter.
    """
    # ``not (v > eps)`` refuses NaN. ``v <= eps`` does not.
    if not (float(volume_mm3) > SWEEP_VOLUME_EPS_MM3):
        return no_volume_message(name)
    return None


def _unit(vector) -> tuple[float, float, float]:
    x, y, z = (float(vector[0]), float(vector[1]), float(vector[2]))
    # ``hypot`` scales before squaring. ``sqrt(x*x + ...)`` overflows a
    # component past about 1e154 to inf and returns (0, 0, 0).
    length = math.hypot(x, y, z)
    if length == 0.0:
        raise ValueError('A sweep direction must have a length.')
    return (x / length, y / length, z / length)


def _dot(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _finite_binormal(vector) -> tuple[float, float, float]:
    """Three finite floats. NaN and inf are a sweep sentence, not a hash error."""
    x, y, z = (float(vector[0]), float(vector[1]), float(vector[2]))
    if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
        raise ValueError(BINORMAL_FINITE)
    return (x, y, z)


def normalise_binormal(vector) -> tuple[float, float, float]:
    """Three hash-rounded floats, unit length before rounding."""
    x, y, z = _unit(_finite_binormal(vector))
    return (round_hash_float(x), round_hash_float(y), round_hash_float(z))


def _sin_between(a, b) -> float:
    """``|a × b| / (|a| |b|)``, the sine of the angle between them."""
    ax, ay, az = a
    bx, by, bz = b
    cx = ay * bz - az * by
    cy = az * bx - ax * bz
    cz = ax * by - ay * bx
    cross = math.sqrt(cx * cx + cy * cy + cz * cz)
    denom = math.sqrt(ax * ax + ay * ay + az * az) * math.sqrt(
        bx * bx + by * by + bz * bz)
    if denom == 0.0:
        raise ValueError('A sweep direction must have a length.')
    return cross / denom


def refuse_parallel_binormal(binormal, tangents) -> None:
    """Raise when ``binormal`` is under 1° from any sample tangent.

    Phase 2 calls this at ``Part.sweep`` time. ``extension_params``
    does not. The samples are the 33 arc-length stations plus every
    edge endpoint. A sketch arc also calls
    :func:`refuse_binormal_on_planar_arc`, because a finite sample
    set can miss the one tangent that lies along a binormal in the
    arc's plane.
    """
    direction = _unit(_finite_binormal(binormal))
    limit = math.sin(math.radians(BINORMAL_MIN_ANGLE_DEG))
    for tangent in tangents:
        if _sin_between(direction, _unit(tangent)) < limit:
            raise ValueError(PARALLEL_BINORMAL)


def refuse_binormal_on_planar_arc(binormal, plane_normal) -> None:
    """Raise when a binormal lies in the arc's plane.

    Then some tangent of a full turn is parallel to it. Phase 2
    uses this analytic check in addition to the sample list.
    """
    direction = _unit(_finite_binormal(binormal))
    nx, ny, nz = (float(plane_normal[0]), float(plane_normal[1]),
                  float(plane_normal[2]))
    if not (math.isfinite(nx) and math.isfinite(ny) and math.isfinite(nz)):
        raise ValueError(PLANE_NORMAL_FINITE)
    normal = _unit((nx, ny, nz))
    limit = math.sin(math.radians(BINORMAL_MIN_ANGLE_DEG))
    if abs(_dot(direction, normal)) < limit:
        raise ValueError(PARALLEL_BINORMAL)


def binormal_check_tangents(binormal, tangents, plane_normal=None) -> None:
    """Refuse a parallel or in-plane binormal at ``Part.sweep`` time.

    Review C N20. ``tangents`` are the 33 arc-length stations plus
    every edge endpoint. A NaN or inf tangent is refused here
    (phase-2 input), not as ``GeometryHashError``. A sketch arc
    also passes ``plane_normal`` so a finite sample set cannot miss
    the one tangent that lies along a binormal in the arc's plane.
    """
    checked = []
    for tangent in tangents:
        tx, ty, tz = (float(tangent[0]), float(tangent[1]), float(tangent[2]))
        if not (math.isfinite(tx) and math.isfinite(ty) and math.isfinite(tz)):
            raise ValueError(TANGENT_FINITE)
        checked.append((tx, ty, tz))
    refuse_parallel_binormal(binormal, checked)
    if plane_normal is not None:
        refuse_binormal_on_planar_arc(binormal, plane_normal)


def helix_sample_tangents(radius, pitch, turns, hand,
                          end_radius=None) -> tuple:
    """33 arc-length stations. Start and end are the edge endpoints."""
    validate_helix(radius, pitch, turns, hand, end_radius=end_radius)
    last = SAMPLE_COUNT - 1
    return tuple(
        _helix_tangent_at(radius, pitch, turns, hand, index / last,
                          end_radius)
        for index in range(SAMPLE_COUNT)
    )


def _helix_tangent_at(radius, pitch, turns, hand, u, end_radius=None):
    """Un-normalised helix tangent at arc-length fraction ``u``."""
    sign = 1.0 if hand == 'right' else -1.0
    theta = 2.0 * math.pi * float(turns) * float(u)
    radius0 = float(radius)
    if end_radius is None:
        return (
            -radius0 * math.sin(theta),
            sign * radius0 * math.cos(theta),
            float(pitch) / (2.0 * math.pi),
        )
    radius1 = float(end_radius)
    radius_u = radius0 + (radius1 - radius0) * float(u)
    d_radius = (radius1 - radius0) / (2.0 * math.pi * float(turns))
    return (
        d_radius * math.cos(theta) - radius_u * math.sin(theta),
        sign * (d_radius * math.sin(theta) + radius_u * math.cos(theta)),
        float(pitch) / (2.0 * math.pi),
    )


def polyline_sample_tangents(points) -> tuple:
    """33 arc-length stations plus the direction at every vertex."""
    pts = [tuple(float(coord) for coord in point) for point in points]
    if len(pts) < 2:
        return ()
    legs = []
    lengths = []
    for start, end in zip(pts, pts[1:]):
        direction = (
            end[0] - start[0], end[1] - start[1], end[2] - start[2],
        )
        length = math.dist(start, end)
        if length <= 0.0:
            continue
        legs.append(direction)
        lengths.append(length)
    if not legs:
        return ()
    total = sum(lengths)
    stations = []
    last = SAMPLE_COUNT - 1
    for index in range(SAMPLE_COUNT):
        target = (index / last) * total if total > 0.0 else 0.0
        walked = 0.0
        chosen = legs[0]
        for direction, length in zip(legs, lengths):
            if walked + length >= target or direction is legs[-1]:
                chosen = direction
                break
            walked += length
        stations.append(chosen)
    # Edge endpoints: incoming and outgoing at each vertex.
    endpoints = [legs[0]]
    for before, after in zip(legs, legs[1:]):
        endpoints.append(before)
        endpoints.append(after)
    endpoints.append(legs[-1])
    return tuple(stations + endpoints)


def is_general_sweep(params) -> bool:
    """True when stored params are not the circle cone / circle block."""
    if not params:
        return False
    if params.get('path_feature'):
        return True
    extras = (
        'orientation', 'twist_rad', 'twist_law', 'scale', 'binormal',
        'guides', 'thin_si',
    )
    if any(params.get(key) is not None for key in extras):
        return True
    return params.get('r_start') is None


def _construction_entity_ids(sketch) -> set:
    """Object ids wrapped by ``sk.construction``. Same rule as profiles."""
    from kenforma.sketch._spline_loop import construction_entity_ids
    return construction_entity_ids(sketch)


def spine_edge_count(*, path_kind, path_node=None, spine_sk=None) -> int:
    """How many edges the sweep path will have, without OCC.

    A helix or a straight +Z path is one edge. A polyline is one
    edge per leg. A sketch spine counts lines, arcs, and polyline
    legs, and skips construction entities (they are not path
    edges). Splines and other curve kinds are not counted here;
    the OCC ``_wire_edge_count`` at build is the backstop for
    those. Review B1: twist is legal only when this is 1.
    """
    if path_kind in ('helix', 'straight'):
        return 1
    if path_kind == 'polyline':
        points = ()
        if path_node is not None:
            if getattr(path_node, 'kind', None) == 'sketch_3d':
                sketch = (path_node.params or {}).get('sketch')
                if sketch is not None:
                    points = sketch.path_points_si()
            else:
                points = (path_node.params or {}).get('points_si') or ()
        return max(0, len(tuple(points)) - 1)
    n = 0
    if spine_sk is None:
        return 0
    skip = _construction_entity_ids(spine_sk)
    n += sum(
        1 for line in (getattr(spine_sk, '_lines', None) or {}).values()
        if id(line) not in skip
    )
    n += sum(
        1 for arc in (getattr(spine_sk, '_arcs', None) or {}).values()
        if id(arc) not in skip
    )
    for poly in (getattr(spine_sk, '_polylines', None) or {}).values():
        if id(poly) in skip:
            continue
        pts = (
            getattr(poly, 'points_si', None)
            or getattr(poly, 'points', None)
            or getattr(poly, '_points', None)
            or ()
        )
        n += max(0, len(list(pts)) - 1)
    return n


def refuse_twist_on_multi_edge(*, path_kind, path_node=None,
                               spine_sk=None) -> None:
    """Raise when twist_rad / twist_law would be dropped on many edges."""
    if spine_edge_count(
            path_kind=path_kind, path_node=path_node,
            spine_sk=spine_sk) > 1:
        raise ValueError(TWIST_MULTI_EDGE)


def _helix_component(value, *, length: bool) -> float:
    """A finite number. Lengths are also at least ``HELIX_MIN_M``.

    A bool is refused before ``float``: ``True`` would otherwise become
    ``1.0`` and pass the positive check. Any other non-number names its
    type. The bool sentence does not cover a string.
    """
    if isinstance(value, bool):
        raise TypeError(HELIX_TYPE)
    if not _is_real(value):
        raise TypeError(HELIX_KIND.format(kind=type(value).__name__))
    number = float(value)
    if not math.isfinite(number) or number <= 0.0:
        raise ValueError(HELIX_POSITIVE)
    if length and number < HELIX_MIN_M:
        raise ValueError(HELIX_LENGTH)
    return number


def validate_helix(radius: float, pitch: float, turns: float, hand: str,
                   end_radius: float | None = None) -> None:
    """Radius, pitch, turns, and an end radius when given, all legal.

    Each is a finite number greater than 0, and not a bool. Radius,
    pitch, and end radius are also at least ``HELIX_MIN_M`` (1e-7 m).
    Turns is dimensionless and has no metre floor. The curve length
    ``turns * hypot(2π R, pitch)`` must still be at least
    ``HELIX_MIN_M``. A cone uses that length on the start radius.
    It is not :func:`taper_length`.

    An end radius that stores equal to the radius, or within a relative
    ``1e-9`` of it, is refused. ``Geom_ConicalSurface`` raises
    ``Standard_ConstructionError`` on an equal pair. A cylinder omits
    the end radius.
    """
    radius_m = _helix_component(radius, length=True)
    pitch_m = _helix_component(pitch, length=True)
    turns_n = _helix_component(turns, length=False)
    if end_radius is not None:
        _helix_component(end_radius, length=True)
    if hand not in ('right', 'left'):
        raise ValueError(HAND_VALUE)
    if end_radius is not None and _end_radius_matches(radius, end_radius):
        raise ValueError(END_RADIUS_SAME)
    if helix_length(radius_m, pitch_m, turns_n) < HELIX_MIN_M:
        raise ValueError(HELIX_CURVE)


def _end_radius_matches(radius, end_radius) -> bool:
    """True when the rounded stored radii are equal or nearly equal.

    The comparison is on :func:`round_hash_float`, the values phase 2
    would send to the cone. ``0.02`` and ``0.0200000000000001`` both
    store as ``0.02``.
    """
    stored_radius = round_hash_float(radius)
    stored_end = round_hash_float(end_radius)
    span = max(stored_radius, stored_end)
    return abs(stored_end - stored_radius) <= END_RADIUS_REL * span


def helix_length(radius: float, pitch: float, turns: float) -> float:
    """``N * hypot(2π R, pitch)``. Constant radius."""
    return float(turns) * math.hypot(2.0 * math.pi * float(radius), float(pitch))


def helix_point(radius: float, pitch: float, hand: str, theta: float
                ) -> tuple[float, float, float]:
    """Point at angle ``theta`` radians from the start.

    Start is ``theta = 0`` → ``(R, 0, 0)``. Right-hand y is ``+R sin θ``.
    Left-hand y is ``−R sin θ``. Axis is +Z.
    """
    validate_helix(radius, pitch, 1.0, hand)
    sign = 1.0 if hand == 'right' else -1.0
    radius = float(radius)
    return (
        radius * math.cos(theta),
        sign * radius * math.sin(theta),
        float(pitch) * float(theta) / (2.0 * math.pi),
    )


def helix_start_tangent(radius: float, pitch: float, hand: str
                         ) -> tuple[float, float, float]:
    """Un-normalised derivative at the start: ``(0, ±R, pitch / 2π)``."""
    validate_helix(radius, pitch, 1.0, hand)
    sign = 1.0 if hand == 'right' else -1.0
    return (0.0, sign * float(radius), float(pitch) / (2.0 * math.pi))


def conical_start_tangent(radius0: float, radius1: float, pitch: float,
                          turns: float, hand: str
                          ) -> tuple[float, float, float]:
    """Start tangent of a conical helix, un-normalised.

    Radial component ``(R1 − R0) / (2π N)`` per radian, then the
    constant-radius tangent. Left-hand flips only the Y component.
    At θ = 0 the point is ``(R0, 0, 0)`` and the radius grows along +X.
    """
    validate_helix(radius0, pitch, turns, hand, end_radius=radius1)
    sign = 1.0 if hand == 'right' else -1.0
    d_radius = (float(radius1) - float(radius0)) / (
        2.0 * math.pi * float(turns))
    return (
        d_radius,
        sign * float(radius0),
        float(pitch) / (2.0 * math.pi),
    )


def helix_feature_params(radius: float, pitch: float, turns: float, hand: str,
                         end_radius: float | None = None) -> dict:
    """Stored helix keys. An end radius equal to the radius is refused.

    Sending that pair to ``Geom_ConicalSurface`` raises
    ``Standard_ConstructionError``. A cylinder omits ``end_radius``.
    """
    validate_helix(radius, pitch, turns, hand, end_radius=end_radius)
    params = {
        'radius_si': round_hash_float(radius),
        'pitch_si': round_hash_float(pitch),
        'turns': float(turns),
        'hand': hand,
    }
    if end_radius is not None:
        params['end_radius_si'] = round_hash_float(end_radius)
    return params


def validate_polyline(points, *, name: str) -> None:
    """Refuse a repeated point, a reversal, or a closed path.

    Consecutive points closer than ``POINT_GAP_M`` (1e-7 m) are the
    same point. A reversal is a leg whose direction is within 1° of
    the opposite of the previous leg. A path whose ends meet is closed
    and has no ``.top`` or ``.bottom``.
    """
    pts = []
    for point in points:
        coords = tuple(float(coord) for coord in point)
        if not all(math.isfinite(coord) for coord in coords):
            raise ValueError(PATH_NONFINITE.format(name=name))
        pts.append(coords)
    if len(pts) < 2:
        raise ValueError(PATH_SHORT.format(name=name))
    for start, end in zip(pts, pts[1:]):
        if math.dist(start, end) < POINT_GAP_M:
            raise ValueError(POINT_REPEAT.format(name=name))
    if math.dist(pts[0], pts[-1]) < POINT_GAP_M:
        raise ValueError(PATH_CLOSED.format(name=name))
    directions = []
    for start, end in zip(pts, pts[1:]):
        directions.append(_unit((
            end[0] - start[0], end[1] - start[1], end[2] - start[2],
        )))
    limit = -math.cos(math.radians(BINORMAL_MIN_ANGLE_DEG))
    for before, after in zip(directions, directions[1:]):
        if _dot(before, after) <= limit:
            raise ValueError(PATH_REVERSAL.format(name=name))


def cos_gamma_xz(radius: float, pitch: float, hand: str = 'right') -> float:
    """``|T · Y|`` at the start. Y is the normal of an XZ sketch.

    Swept volume of a planar XZ profile is ``area · cos γ · L``, with
    this cosine. ``γ`` is the angle between the path tangent and +Y.
    """
    tangent = _unit(helix_start_tangent(radius, pitch, hand))
    return abs(tangent[1])


def xz_helix_volume(area: float, radius: float, pitch: float, turns: float,
                    hand: str = 'right') -> float:
    """``area · cos γ · L`` for a profile that sits on XZ."""
    return (float(area) * cos_gamma_xz(radius, pitch, hand)
            * helix_length(radius, pitch, turns))


def taper_length(radius0: float, radius1: float, pitch: float, turns: float,
                 *, intervals: int = 64) -> float:
    """Simpson length of a linear radius taper. ``intervals`` is even.

    ``u`` in ``[0, 1]``, ``r(u) = R0 + (R1−R0) u``, ``H = N · pitch``,
    integrand ``sqrt((R1−R0)² + r(u)² (2π N)² + H²)``.
    """
    if intervals < 2 or intervals % 2:
        raise ValueError('Simpson intervals must be a positive even count.')
    height = float(turns) * float(pitch)
    delta = float(radius1) - float(radius0)
    wind = 2.0 * math.pi * float(turns)

    def integrand(u: float) -> float:
        radius = float(radius0) + delta * u
        return math.sqrt(delta * delta + (radius * wind) ** 2 + height * height)

    step = 1.0 / intervals
    total = integrand(0.0) + integrand(1.0)
    for index in range(1, intervals):
        weight = 4.0 if index % 2 else 2.0
        total += weight * integrand(index * step)
    return total * step / 3.0


def path_length(points) -> float:
    """Polyline length through ``points`` in order."""
    total = 0.0
    previous = None
    for point in points:
        if previous is not None:
            total += math.dist(previous, point)
        previous = point
    return total


def polyline_fixture_volume_mm3() -> float:
    """``area × Σ length`` for the 8 mm square on ``POLYLINE_PATH_MM``."""
    area = POLYLINE_SQUARE_MM * POLYLINE_SQUARE_MM
    return area * path_length(POLYLINE_PATH_MM)


def _finite_twist(value) -> float:
    """One finite angle. NaN and inf are a sweep sentence, not a hash error."""
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(TWIST_FINITE)
    return number


def twist_samples(law) -> tuple[float, ...]:
    """33 samples at arc-length fraction ``u = i/32``.

    ``|f(0)|`` above ``TWIST_F0_EPS`` raises. A NaN or inf sample,
    including ``f(0)``, raises ``TWIST_FINITE`` before hashing. The
    callable is not stored.
    """
    start = _finite_twist(law(0.0))
    if abs(start) > TWIST_F0_EPS:
        raise ValueError(TWIST_F0)
    samples = []
    last = SAMPLE_COUNT - 1
    for index in range(SAMPLE_COUNT):
        samples.append(round_hash_float(_finite_twist(law(index / last))))
    return tuple(samples)


def encode_twist_rad(angle) -> float:
    """One finite float, radians, hash-rounded.

    ``numbers.Real`` covers ``numpy`` floats and ``Decimal``. A bool
    or a Quantity is refused. NaN and inf get a sweep sentence, not
    ``GeometryHashError``.
    """
    if isinstance(angle, bool) or not _is_real(angle):
        raise TypeError(TWIST_RAD_TYPE)
    value = float(angle)
    if not math.isfinite(value):
        raise ValueError(TWIST_FINITE)
    return round_hash_float(value)


def _is_real(value) -> bool:
    """``numbers.Real``, plus ``Decimal``.

    ``Decimal`` is a real number and is not registered with
    ``numbers.Real``. A bool is a ``Real`` and is refused by the caller.
    """
    return isinstance(value, numbers.Real) or isinstance(value, Decimal)


def _positive_scale(value) -> float:
    if isinstance(value, bool) or not _is_real(value):
        raise TypeError(SCALE_TYPE)
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(SCALE_FINITE)
    if number <= 0.0:
        raise ValueError(SCALE_POSITIVE)
    return round_hash_float(number)


def encode_scale(scale):
    """``(start, end)`` for ``Law_Linear``, or 33 samples for ``Law_Interpol``.

    ``Law_Linear.Set(0, start, 1, end)`` is ``(Pdeb, Valdeb, Pfin, Valfin)``
    on the arc-length fraction. Samples use the same stations as twist,
    without the ``f(0) = 0`` rule. Every value is finite and > 0.
    """
    if callable(scale):
        last = SAMPLE_COUNT - 1
        return tuple(
            _positive_scale(scale(index / last))
            for index in range(SAMPLE_COUNT)
        )
    start, end = scale
    return (_positive_scale(start), _positive_scale(end))


def scale_is_identity(encoded) -> bool:
    """True when every stored scale sample is 1. That key is omitted."""
    return all(value == 1.0 for value in encoded)


def scale_law_name(scale) -> str:
    """Which OCC law consumes :func:`encode_scale`'s result."""
    if callable(scale):
        return 'Law_Interpol'
    return 'Law_Linear'


@dataclass(frozen=True)
class PipeShellPlan:
    """What one sweep asks of MakePipeShell.

    ``legacy='cone'`` is ``MakeCone`` / ``MakeCylinder`` (no pipe).
    ``legacy='circle_block'`` is ``_sweep_along_spine`` as #2649 left
    it: ``SetMode(True)``, ``Add(wire, False, True)``. T6 does not
    edit that line, and this plan does not derive that flag. The
    helper does not build the circle block.

    Every other plan derives ``add_correction`` from the stored frame
    with :func:`section_correction`, unless the caller passed
    ``correction``. That value is what the builder receives. Twist
    does not change a derived flag. A scale sends the same pair to
    ``SetLaw`` as ``law_contact`` and ``law_correction``, both
    explicit. Contact on an ``Add`` stays off.
    ``set_mode_explicit`` is true so corrected Frenet cannot arrive
    by OCC's default.
    """

    legacy: str | None
    frame: str | None
    base_frame: str | None
    add_contact: bool | None
    add_correction: bool | None
    law_contact: bool | None
    law_correction: bool | None
    transition: str | None
    aux_curvilinear_equivalence: bool | None
    aux_contact: str | None
    store_orientation: str | None
    store_binormal: str | None
    scale_law: str | None
    set_mode_explicit: bool


def _default_orientation(path_kind: str) -> str | None:
    if path_kind in ('straight', 'sketch'):
        return None
    if path_kind == 'helix':
        return 'binormal'
    if path_kind == 'polyline':
        return 'corrected_frenet'
    raise ValueError(f'Unknown sweep path kind {path_kind!r}.')


def _frame_for(stored: str | None) -> str:
    """Pipe frame when the user stored nothing is Frenet, today's call."""
    return stored if stored is not None else 'frenet'


def section_correction(frame: str) -> bool:
    """``WithCorrection`` from the stored frame. Not a stored key.

    Frenet and corrected Frenet are ``True``. On those frames a
    perpendicular section does not move, and a profile in the path's
    plane collapses without it.

    A binormal, which is a fixed direction, is ``False``. With it on,
    OCC squares the section to the tangent projected perpendicular to
    the binormal. A normal-plane square on the default helix then
    sweeps 25132.72 instead of 25311.14.

    Pass the stored frame, not ``aux``. Twist keeps this value.
    """
    if frame in ('frenet', 'corrected_frenet'):
        return True
    if frame == 'binormal':
        return False
    raise ValueError(f'No correction rule for frame {frame!r}.')


def profile_has_circle(sketch, path_kind: str) -> bool:
    """Today's circle acceptance for ``path_kind``. No geometric tolerance.

    Only ``sk.circle`` entities, the ``_circles`` collection, count.
    A line, polyline, ellipse, arc, or curve does not, however close
    its shape is to a circle. Equal ellipse axes and a full-turn arc
    stay non-circles.

    Straight, which is ``Part.sweep`` with no spine, reads
    ``circles[0]``: one or more circles, so a circle beside a polyline
    is still a cone. A sketch spine is ``_sweep_along_spine``: exactly
    one circle. Helix and polyline are not that acceptance.
    """
    if path_kind not in _PATHS:
        raise ValueError(f'Unknown sweep path kind {path_kind!r}.')
    if path_kind not in ('straight', 'sketch'):
        return False
    circles = getattr(sketch, '_circles', None) or {}
    count = len(circles)
    if path_kind == 'straight':
        return count >= 1
    return count == 1


def guide_spine_correction() -> bool:
    """T4's polygon guide-as-spine. Not a T6 frame, so it is not derived.

    Correction moves those sections off the guide by 0.39–2.0 mm
    on OCCT 7.9 and 8.0.1. The caller passes ``False``.
    """
    return False


def pipe_shell_builder(*, contact: bool, correction: bool) -> tuple[bool, bool]:
    """``(WithContact, WithCorrection)`` the MakePipeShell builder receives.

    Neither argument has a default. Phase 2 passes this pair to
    ``Add`` and to ``SetLaw`` and does not substitute
    :func:`section_correction` when a caller omits a flag, because a
    caller cannot omit one. T6 passes ``section_correction(frame)``.
    T4 passes :func:`guide_spine_correction`, which is ``False``, and
    that ``False`` is the value on the builder. The circle block does
    not call this.
    """
    if not isinstance(contact, bool) or not isinstance(correction, bool):
        raise TypeError('contact and correction must be True or False.')
    return (contact, correction)


def pipe_shell_plan(
    path_kind: str,
    *,
    profile_has_circle: bool,
    orientation: str | None = None,
    binormal=None,
    twist: bool = False,
    scale: str | None = None,
    correction: bool | None = None,
    guides: bool = False,
    thin: bool = False,
) -> PipeShellPlan:
    """Flags for one sweep. Omitted correction comes from the stored frame.

    ``correction=False`` is stored on the plan the builder reads, even
    when the frame would have derived ``True``. It is not a hash key:
    :func:`extension_params` does not take it. ``scale`` is ``None``,
    ``'linear'``, or ``'samples'``. A scale uses
    ``SetLaw(wire, law, law_contact, law_correction)`` and does not
    also ``Add`` that wire. Both law flags are explicit: OCC's default
    for ``SetLaw`` is correction off, which collapses a coplanar
    section (volume 0 instead of ``area · L``). Twist is an auxiliary
    spine, ``CurvilinearEquivalence=False``, ``BRepFill_NoContact``,
    on the path-kind base frame. It does not change a derived
    correction. ``orientation='auxiliary'`` is not a user mode.
    """
    if not isinstance(profile_has_circle, bool):
        raise TypeError('profile_has_circle must be True or False.')
    if correction is not None and not isinstance(correction, bool):
        raise TypeError('correction must be True or False.')
    if path_kind not in _PATHS:
        raise ValueError(f'Unknown sweep path kind {path_kind!r}.')
    if orientation == 'auxiliary':
        raise ValueError(AUXILIARY_REFUSED)
    if orientation is not None and orientation not in _FRAMES:
        raise ValueError(
            f"orientation {orientation!r} is not a sweep mode."
        )
    if scale not in (None, 'linear', 'samples'):
        raise ValueError("scale is 'linear', 'samples', or omitted.")

    legacy = (
        profile_has_circle
        and path_kind in ('straight', 'sketch')
        and orientation is None
        and binormal is None
        and not twist
        and scale is None
        and not guides
        and not thin
    )
    if legacy and correction is not None:
        raise ValueError(
            'The circle block does not take correction=. '
            'Its Add flags stay False, True.'
        )
    if legacy and path_kind == 'straight':
        return PipeShellPlan(
            legacy='cone', frame=None, base_frame=None,
            add_contact=None, add_correction=None,
            law_contact=None, law_correction=None, transition=None,
            aux_curvilinear_equivalence=None, aux_contact=None,
            store_orientation=None, store_binormal=None, scale_law=None,
            set_mode_explicit=False,
        )
    if legacy and path_kind == 'sketch':
        # #2649's line, not section_correction. The helper does not
        # build this block. The recorded flag matches Frenet, which
        # is also True, and a caller cannot pass a different one.
        return PipeShellPlan(
            legacy='circle_block', frame='frenet', base_frame='frenet',
            add_contact=False, add_correction=True,
            law_contact=None, law_correction=None, transition=None,
            aux_curvilinear_equivalence=None, aux_contact=None,
            store_orientation=None, store_binormal=None, scale_law=None,
            set_mode_explicit=True,
        )

    stored = orientation if orientation is not None else _default_orientation(
        path_kind)
    if orientation == 'binormal' and binormal is None:
        raise ValueError(BINORMAL_REQUIRED)
    if stored == 'binormal' and binormal is None:
        store_binormal = 'axis'
    elif binormal is not None:
        if stored != 'binormal':
            raise ValueError(BINORMAL_REFUSED)
        store_binormal = 'given'
    else:
        store_binormal = None

    base = _frame_for(stored)
    chosen = section_correction(base) if correction is None else correction
    use_aux = bool(twist)
    frame = 'aux' if use_aux else base
    scale_law = None if scale is None else (
        'Law_Linear' if scale == 'linear' else 'Law_Interpol'
    )
    if scale_law is None:
        add_contact: bool | None = False
        add_correction: bool | None = chosen
        law_contact = None
        law_correction = None
    else:
        add_contact = None
        add_correction = None
        law_contact = False
        law_correction = chosen
    transition = 'right_corner' if path_kind == 'polyline' else None
    return PipeShellPlan(
        legacy=None,
        frame=frame,
        base_frame=base,
        add_contact=add_contact,
        add_correction=add_correction,
        law_contact=law_contact,
        law_correction=law_correction,
        transition=transition,
        aux_curvilinear_equivalence=False if use_aux else None,
        aux_contact='no_contact' if use_aux else None,
        store_orientation=stored,
        store_binormal=store_binormal,
        scale_law=scale_law,
        set_mode_explicit=True,
    )


def _active_twist(twist_rad, twist_law):
    """``(stored value or None, whether the aux spine is used)``.

    A zero angle and an all-zero law are omitted. They hash as absent
    and stay on the plain frame.
    """
    if twist_rad is not None and twist_law is not None:
        raise ValueError(TWIST_BOTH)
    if twist_rad is not None:
        encoded = encode_twist_rad(twist_rad)
        if encoded == 0.0:
            return None, False
        return encoded, True
    if twist_law is not None:
        samples = twist_samples(twist_law)
        if all(sample == 0.0 for sample in samples):
            return None, False
        return samples, True
    return None, False


def _active_scale(scale):
    """``(encoded or None, 'linear'/'samples'/None)``. Unit scale is omitted."""
    if scale is None:
        return None, None
    encoded = encode_scale(scale)
    if scale_is_identity(encoded):
        return None, None
    kind = 'samples' if callable(scale) else 'linear'
    return encoded, kind


def extension_params(
    path_kind: str,
    *,
    profile_has_circle: bool,
    orientation: str | None = None,
    binormal=None,
    twist_rad: float | None = None,
    twist_law=None,
    scale=None,
    path_feature: str | None = None,
    guides=None,
    thin_si: float | None = None,
    thin_dir: str | None = None,
) -> dict:
    """New ``Part.sweep`` keys. A legacy circle sweep returns ``{}``.

    Correction is not a key. It is :func:`section_correction` of the
    stored frame, so the same params always build the same solid.
    ``spine`` is not written here and is not a reference key. A zero
    twist and a unit scale are omitted. ``guides`` and ``thin_si``
    are omitted when they are None so an existing call hashes the
    same.
    """
    twist_stored, use_twist = _active_twist(twist_rad, twist_law)
    scale_stored, scale_kind = _active_scale(scale)
    guide_names = list(guides) if guides else None
    use_thin = thin_si is not None
    plan = pipe_shell_plan(
        path_kind,
        profile_has_circle=profile_has_circle,
        orientation=orientation,
        binormal=binormal,
        twist=use_twist,
        scale=scale_kind,
        guides=bool(guide_names),
        thin=use_thin,
    )
    if plan.legacy is not None:
        if path_feature is not None:
            raise ValueError(PATH_FEATURE_REFUSED)
        return {}

    params: dict = {}
    if plan.store_orientation is not None:
        params['orientation'] = plan.store_orientation
    if plan.store_binormal == 'axis':
        params['binormal'] = normalise_binormal(HELIX_AXIS)
    elif plan.store_binormal == 'given':
        params['binormal'] = normalise_binormal(binormal)
    if twist_stored is not None and twist_rad is not None:
        params['twist_rad'] = twist_stored
    if twist_stored is not None and twist_law is not None:
        params['twist_law'] = twist_stored
    if scale_stored is not None:
        params['scale'] = scale_stored
    if path_kind in ('helix', 'polyline'):
        if not path_feature:
            raise ValueError(PATH_FEATURE_REQUIRED)
        params['path_feature'] = path_feature
    elif path_feature is not None:
        raise ValueError(PATH_FEATURE_REFUSED)
    if guide_names:
        params['guides'] = list(guide_names)
    if use_thin:
        params['thin_si'] = float(thin_si)
        params['thin_dir'] = thin_dir if thin_dir is not None else 'both'
    return params
