"""Centripetal Catmull–Rom law for a points-form sketch curve.

The draft stroke in ``kenforma.ui.sketch_draw.spline_polyline`` is a
centripetal (α = 0.5) Catmull–Rom evaluated by the Barry–Goldman
pyramid. This module is that same polynomial, as cubic Bézier spans,
without importing ``kenforma.ui``.

Continuity of the solid edge is geometrically G1 and parametrically C0
(``GeomAbs_C0``). The knot vector is not the centripetal parameter:
every closed section shares the dimensionless knots ``k/n``, ``n+1``
of them including 1, each of multiplicity 3.
"""

from __future__ import annotations

import math

import numpy as np

#: Same threshold as ``kenforma.ui.sketch_draw.MIN_LENGTH_M``. Kept here
#: so the kernel does not import the UI package.
MIN_SPAN_M = 1e-6

#: Overlay samples. ``spline_polyline`` defaults to the same count.
SAMPLES_PER_SPAN = 12

#: Simplicity test density. The thin trailing edge below is refused at
#: this count; a denser probe (2000/span) is not required.
SELF_INTERSECTION_SAMPLES = 64

#: What ``Geom_BSplineCurve.Continuity()`` reports for these handles on
#: uniform ``k/n`` knots. Do not assert C1 or C2.
SPLINE_CONTINUITY = 'G1, parametric C0'

KNOT_MULTIPLICITY = 3

#: Kernel review of the 28-blade wheel (disk revolve, 3-section loft,
#: ``pattern_circular(28)``, tip ``cut_revolve``). Fewer faces built
#: slower. This module does not claim a speed-up, and T7's under-5 s
#: 28-blade target is not reachable through T3.
SPLINE_WHEEL_NODES = 28
SPLINE_WHEEL_SPLINE_FACES = 118
SPLINE_WHEEL_POLYLINE_FACES = 874
SPLINE_WHEEL_SPLINE_WALL_S = 84.06
SPLINE_WHEEL_POLYLINE_WALL_S = 43.30
SPLINE_WHEEL_SPLINE_CPU_S = 82.91
SPLINE_WHEEL_POLYLINE_CPU_S = 36.57
SPLINE_WHEEL_SPLINE_VOLUME_MM3 = 15892.48
SPLINE_WHEEL_POLYLINE_VOLUME_MM3 = 15871.68
SPLINE_WHEEL_FEWER_FACES_FASTER = False

#: T1 must not assume a C2 periodic spline. The Catmull–Rom trailing
#: edge overshoots the trailing-edge point by this much. Metal angles
#: come from a camber-line fit, not from the spline tangent.
CATMULL_ROM_TRAILING_EDGE_OVERSHOOT_MM = 0.0004
T1_ASSUMES_C2_PERIODIC_SPLINE = False

#: 8-node thin trailing edge, metres. The node polygon is simple. The
#: curve crosses itself (span 0 against span 7). ``BRepCheck_Analyzer``
#: accepts the face; this module must not.
THIN_TRAILING_EDGE_M = (
    (0.04, 0.0),
    (0.020327, 0.000181),
    (0.020304, 0.000401),
    (0.013241, 0.000576),
    (0.0, 0.0),
    (0.01911, -0.000354),
    (0.027978, -0.000649),
    (0.017439, -0.000195),
)


def points_to_si(points_ambient, scale: float) -> np.ndarray:
    """Ambient ``(n, 2)`` times ``scale`` (metres per ambient unit)."""
    pts = np.asarray(points_ambient, dtype=float)
    if pts.ndim != 2 or pts.shape[1] != 2:
        raise ValueError(
            'Sketch.curve_points points must be an (n, 2) array.'
        )
    return pts * float(scale)


def zero_chord_message(name: str, i: int, j: int) -> str:
    return (
        f"Sketch.curve_points '{name}' has a zero-length span between "
        f"nodes {i} and {j}. Consecutive nodes must be distinct, "
        f"including the closing span of a closed curve."
    )


def short_span_message(name: str, i: int, j: int, length_m: float) -> str:
    return (
        f"Sketch.curve_points '{name}' has a span of "
        f"{format(length_m, '.6e')} m between nodes {i} and {j}, "
        f"shorter than the 1e-6 m minimum."
    )


def node_count_message(name: str, closed: bool, n: int) -> str:
    need = 3 if closed else 2
    flag = 'True' if closed else 'False'
    return (
        f"Sketch.curve_points '{name}' needs at least {need} nodes "
        f"when closed={flag}; got {n}."
    )


def self_intersection_message(name: str) -> str:
    return (
        f"Sketch.curve_points '{name}' is not a simple curve. "
        f"A spline profile must not cross itself."
    )


def _span_count(n: int, closed: bool) -> int:
    return n if closed else n - 1


def validate_points_curve(points_si, closed: bool, name: str) -> None:
    """Refuse a points curve that cannot be a profile edge.

    Called from ``SketchCurve.evaluate`` (three or more nodes) and from
    ``Part._require_profile``. A sketch that only draws the curve hits
    the same ``ValueError`` the moment something evaluates it. The
    constructor itself does not raise: a one- or two-node open curve
    stays a segment, which ``evaluate`` returns as the node list.

    The zero-chord test runs before any division. Barry–Goldman divides
    by the square root of the chord; catching ``ZeroDivisionError``
    would miss a formula that does not divide, and a closing duplicate
    must not build a face.
    """
    pts = np.asarray(points_si, dtype=float)
    n = int(pts.shape[0])
    if closed and n < 3 or not closed and n < 2:
        raise ValueError(node_count_message(name, closed, n))
    spans = _span_count(n, closed)
    for i in range(spans):
        j = (i + 1) % n
        length = float(math.hypot(pts[j, 0] - pts[i, 0],
                                   pts[j, 1] - pts[i, 1]))
        if not math.isfinite(length) or length == 0.0:
            raise ValueError(zero_chord_message(name, i, j))
        if length < MIN_SPAN_M:
            raise ValueError(short_span_message(name, i, j, length))
    if curve_self_intersects(pts, closed):
        raise ValueError(self_intersection_message(name))


def _extended_nodes(points: np.ndarray, closed: bool) -> np.ndarray:
    """Nodes plus the neighbours ``spline_polyline`` uses.

    Closed: wrap the last node in front and the first two behind.
    Open: reflected phantoms, so the end tangent is the end chord.
    """
    if closed:
        return np.vstack([points[-1], points, points[0], points[1]])
    phantom0 = 2.0 * points[0] - points[1]
    phantomn = 2.0 * points[-1] - points[-2]
    return np.vstack([phantom0, points, phantomn])


def _chord_sqrt(a: np.ndarray, b: np.ndarray) -> float:
    return math.hypot(float(b[0] - a[0]), float(b[1] - a[1])) ** 0.5


def barry_goldman_tangent(p_prev, p_k, p_next, d_prev: float, d_next: float):
    """Derivative of the centripetal Barry–Goldman pyramid at ``p_k``.

    ``m = (P_k − P_{k−1}) / d_{k−1}
          − (P_{k+1} − P_{k−1}) / (d_{k−1} + d_k)
          + (P_{k+1} − P_k) / d_k``
    with ``d_j = |P_{j+1} − P_j| ** 0.5``.
    """
    p_prev = np.asarray(p_prev, dtype=float)
    p_k = np.asarray(p_k, dtype=float)
    p_next = np.asarray(p_next, dtype=float)
    return ((p_k - p_prev) / d_prev
            - (p_next - p_prev) / (d_prev + d_next)
            + (p_next - p_k) / d_next)


def bezier_spans(points_si, closed: bool) -> list:
    """One ``(B0, B1, B2, B3)`` cubic per span, SI metres.

    ``B1 = P_k + d_k · m_k / 3`` and
    ``B2 = P_{k+1} − d_k · m_{k+1} / 3``.
    ``B3`` of span ``k`` is ``B0`` of the next span. Call
    :func:`validate_points_curve` first: a zero chord is a
    ``ValueError`` here only as a guard, not the profile message.
    """
    pts = np.asarray(points_si, dtype=float)
    n = len(pts)
    ext = _extended_nodes(pts, closed)
    # ext[1] is P_0. Chord roots between ext[j] and ext[j+1].
    d = [_chord_sqrt(ext[j], ext[j + 1]) for j in range(len(ext) - 1)]
    spans = _span_count(n, closed)
    out = []
    for k in range(spans):
        # P_{k-1}, P_k, P_{k+1}, P_{k+2} sit at ext[k : k+4]
        # d_{k-1} is the chord into P_k: ext[k] → ext[k+1], index k.
        # d_k is ext[k+1] → ext[k+2], index k+1.
        d_prev = d[k]
        d_k = d[k + 1]
        d_after = d[k + 2]
        if d_prev == 0.0 or d_k == 0.0 or d_after == 0.0:
            raise ValueError(zero_chord_message('?', k, (k + 1) % n))
        p_prev, p_k, p_next, p_after = ext[k], ext[k + 1], ext[k + 2], ext[k + 3]
        m_k = barry_goldman_tangent(p_prev, p_k, p_next, d_prev, d_k)
        m_next = barry_goldman_tangent(p_k, p_next, p_after, d_k, d_after)
        b0 = p_k.copy()
        b1 = p_k + d_k * m_k / 3.0
        b2 = p_next - d_k * m_next / 3.0
        b3 = p_next.copy()
        out.append((b0, b1, b2, b3))
    return out


def distinct_knots(n: int) -> np.ndarray:
    """``n + 1`` dimensionless knots ``0, 1/n, …, 1``, including 1.

    Each is stored at multiplicity :data:`KNOT_MULTIPLICITY`. Node ``k``
    lies at parameter ``k/n``. The centripetal ``τ`` sizes the handles
    only; it is not this vector.
    """
    if n < 1:
        raise ValueError('a closed spline knot vector needs at least one node')
    return np.arange(n + 1, dtype=float) / float(n)


def periodic_knot_vector(n: int) -> np.ndarray:
    """Distinct knots, each repeated :data:`KNOT_MULTIPLICITY` times."""
    knots = distinct_knots(n)
    return np.repeat(knots, KNOT_MULTIPLICITY)


def periodic_poles(points_si, closed: bool = True) -> np.ndarray:
    """``3n`` poles ``(P_k, B1, B2)`` for a closed curve. ``B3`` is the next ``P``."""
    spans = bezier_spans(points_si, closed)
    poles = []
    for b0, b1, b2, _b3 in spans:
        poles.extend((b0, b1, b2))
    return np.vstack(poles)


def _bezier_point(b0, b1, b2, b3, u: float) -> np.ndarray:
    omt = 1.0 - u
    return (omt ** 3) * b0 + 3.0 * omt ** 2 * u * b1 + 3.0 * omt * u ** 2 * b2 + u ** 3 * b3


def sample_catmull(points_si, closed: bool,
                   samples_per_span: int = SAMPLES_PER_SPAN) -> np.ndarray:
    """Samples of the Bézier spans. Endpoints sit on the nodes.

    A closed curve returns ``n * samples_per_span + 1`` rows. The last
    sample is ``points[0]``, not the last node. An open curve's last
    sample is the last node. Two nodes and no close is the segment
    itself, matching ``spline_polyline``.
    """
    pts = np.asarray(points_si, dtype=float)
    n = len(pts)
    if n == 0:
        return np.zeros((0, 2))
    if n == 1 or (n == 2 and not closed):
        return pts.copy()
    steps = max(1, int(samples_per_span))
    spans = bezier_spans(pts, closed)
    rows = []
    for b0, b1, b2, b3 in spans:
        for k in range(steps):
            rows.append(_bezier_point(b0, b1, b2, b3, k / steps))
    rows.append(pts[0] if closed else pts[-1])
    return np.vstack(rows)


def _orient(a, b, c) -> float:
    return ((b[0] - a[0]) * (c[1] - a[1])
            - (b[1] - a[1]) * (c[0] - a[0]))


def _bbox_hit(a, b, c, d) -> bool:
    return (max(a[0], b[0]) >= min(c[0], d[0])
            and max(c[0], d[0]) >= min(a[0], b[0])
            and max(a[1], b[1]) >= min(c[1], d[1])
            and max(c[1], d[1]) >= min(a[1], b[1]))


def _collinear_overlap(a, b, c, d) -> bool:
    """True when the open interiors of two collinear segments overlap."""
    def _proj(p):
        return p[0] if abs(b[0] - a[0]) >= abs(b[1] - a[1]) else p[1]

    a0, a1 = sorted((_proj(a), _proj(b)))
    c0, c1 = sorted((_proj(c), _proj(d)))
    return min(a1, c1) - max(a0, c0) > 1e-15


def _segments_cross(a, b, c, d) -> bool:
    """Proper crossing, or an interior collinear overlap.

    A shared endpoint is not a crossing. Callers skip segments that
    share a vertex, including the close of a loop.
    """
    o1 = _orient(a, b, c)
    o2 = _orient(a, b, d)
    o3 = _orient(c, d, a)
    o4 = _orient(c, d, b)
    eps = 1e-18
    if abs(o1) <= eps and abs(o2) <= eps and abs(o3) <= eps and abs(o4) <= eps:
        return _collinear_overlap(a, b, c, d)
    return o1 * o2 < 0.0 and o3 * o4 < 0.0


def curve_self_intersects(points_si, closed: bool,
                          samples_per_span: int = SELF_INTERSECTION_SAMPLES
                          ) -> bool:
    """Simplicity of the law sampled at ``samples_per_span`` per span.

    Bounding boxes drop pairs that cannot meet. The segment test then
    runs on what remains. Adjacent samples share a vertex and are not
    compared, so a second crossing of span 0 against the closing span
    is still seen. Endpoint contact of neighbours is not a crossing.
    """
    pts = np.asarray(points_si, dtype=float)
    n = len(pts)
    if n < 3:
        return False
    samples = sample_catmull(pts, closed, samples_per_span)
    if closed and len(samples) >= 2:
        poly = samples[:-1]
    else:
        poly = samples
    m = len(poly)
    if m < 4:
        return False
    segs = []
    limit = m if closed else m - 1
    for i in range(limit):
        a = poly[i]
        b = poly[(i + 1) % m]
        if math.hypot(b[0] - a[0], b[1] - a[1]) <= 1e-15:
            segs.append(None)
        else:
            segs.append((a, b))
    nseg = len(segs)
    for i in range(nseg):
        left = segs[i]
        if left is None:
            continue
        for j in range(i + 1, nseg):
            if j == i + 1 or (closed and i == 0 and j == nseg - 1):
                continue
            right = segs[j]
            if right is None:
                continue
            if not _bbox_hit(left[0], left[1], right[0], right[1]):
                continue
            if _segments_cross(left[0], left[1], right[0], right[1]):
                return True
    return False


def callable_boundary_message(method: str, arg: str, sketch: str,
                              form: str) -> str:
    return (
        f"{method}({arg}=...) got sketch '{sketch}', whose boundary is "
        f"only curve geometry of form '{form}'. A closed curve_points "
        f"is a profile. curve_parametric, curve_explicit, and "
        f"curve_implicit are not. Sample a callable curve into a "
        f"polyline of chords — examples/starfighter_fuselage.kenforma "
        f"does that for its ogive nose."
    )


def open_points_boundary_message(method: str, arg: str, sketch: str,
                                 curve: str) -> str:
    return (
        f"{method}({arg}=...) got sketch '{sketch}', whose only "
        f"boundary is open curve_points '{curve}'. Pass closed=True, "
        f"or join the curve ends with lines into one loop."
    )


def multi_loop_message(method: str, arg: str, sketch: str, curve: str) -> str:
    return (
        f"{method}({arg}=...) got sketch '{sketch}', which holds "
        f"curve_points '{curve}' beside another closed loop. This "
        f"build allows one spline loop only and will not drop the "
        f"other loop. Nesting waits on the loop classifier."
    )


def wrap_spline_message(sketch: str, curve: str) -> str:
    return (
        f"wrap_section got sketch '{sketch}', which holds curve_points "
        f"'{curve}'. A wrapped section does not take a curve_points "
        f"spline until the spline-wrap follow-up."
    )


def closed_spline_not_exported_message(method: str, arg: str, sketch: str,
                                       curve: str) -> str:
    return (
        f"{method}({arg}=...) got sketch '{sketch}', whose boundary is "
        f"closed curve_points '{curve}'. The exporter does not build a "
        f"B-spline edge yet, so this feature would name faces the solid "
        f"will not have. OCC's follow-up PR lands the B-spline exporter "
        f"and lifts this refusal."
    )


def mixed_spline_loop_not_exported_message(method: str, arg: str, sketch: str,
                                           curve: str) -> str:
    return (
        f"{method}({arg}=...) got sketch '{sketch}', whose boundary joins "
        f"curve_points '{curve}' with lines into one loop. The exporter "
        f"does not build a B-spline edge yet, so this feature would name "
        f"faces the solid will not have. OCC's follow-up PR lands the "
        f"B-spline exporter and lifts this refusal."
    )


def stray_spline_line_message(method: str, arg: str, sketch: str,
                              curve: str) -> str:
    return (
        f"{method}({arg}=...) got sketch '{sketch}', which holds open "
        f"curve_points '{curve}' beside a line that does not close one "
        f"loop with it within 1e-7 m. An open spline plus a stray line "
        f"is not a profile."
    )


def extra_spline_geometry_message(method: str, arg: str, sketch: str,
                                  curve: str) -> str:
    return (
        f"{method}({arg}=...) got sketch '{sketch}', which holds "
        f"curve_points '{curve}' beside extra profile geometry. This "
        f"build allows one spline loop only. Remove the extra entities "
        f"or join them into that loop."
    )


def cyclic_shift_to_centroid_seam(section, reference) -> np.ndarray:
    """Roll ``section`` by the one centroid-seam implementation.

    The roll lives in
    ``kenforma.sketch.profile_correspondence.cyclic_shift_to_centroid_seam``.
    This wrapper only returns that roll as an array. It does not
    reverse winding. ``None`` keeps the authored start. For a spline
    the seam is ``points[0]``, rebuilt on the same ``k/n`` knots.
    """
    sec = np.asarray(section, dtype=float)
    ref = np.asarray(reference)
    if len(sec) == 0 or len(ref) == 0:
        return sec.copy()
    from kenforma.sketch.profile_correspondence import (
        cyclic_shift_to_centroid_seam as roll_to_centroid_seam,
    )
    return np.asarray(roll_to_centroid_seam(sec, ref), dtype=float)
