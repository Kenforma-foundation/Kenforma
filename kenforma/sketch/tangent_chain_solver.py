"""Closed-form line-arc-line & arc-arc biarc tangent solver with derivatives.

Computes exact 2D line-arc-line corner fillets (with analytical sensitivities
d(trim)/dR and d(center)/dR) and G1-continuous two-arc biarc interpolants
between oriented endpoints, guarding collinear and oversized-radius degeneracies.
"""

from __future__ import annotations

from dataclasses import dataclass
import math

Vec2 = tuple[float, float]


def _sub(a: Vec2, b: Vec2) -> Vec2:
    return (a[0] - b[0], a[1] - b[1])


def _add(a: Vec2, b: Vec2) -> Vec2:
    return (a[0] + b[0], a[1] + b[1])


def _scale(a: Vec2, s: float) -> Vec2:
    return (a[0] * s, a[1] * s)


def _dot(a: Vec2, b: Vec2) -> float:
    return a[0] * b[0] + a[1] * b[1]


def _cross2(a: Vec2, b: Vec2) -> float:
    return a[0] * b[1] - a[1] * b[0]


def _norm(a: Vec2) -> float:
    return math.hypot(a[0], a[1])


def _unit(a: Vec2) -> Vec2:
    n = _norm(a)
    if n <= 1e-12:
        raise ValueError(f"Zero-length 2D vector: {a}")
    return (a[0] / n, a[1] / n)


@dataclass(frozen=True)
class LineArcFilletResult:
    """Exact closed-form 2D corner fillet between two meeting line segments."""

    center_mm: Vec2
    tangent_start_mm: Vec2
    tangent_end_mm: Vec2
    radius_mm: float
    trim_dist_mm: float
    sweep_angle_deg: float
    d_trim_dr: float
    d_center_dr: Vec2


@dataclass(frozen=True)
class CircularArc2D:
    """2D circular arc segment (radius=inf for straight degenerate segment)."""

    start_mm: Vec2
    end_mm: Vec2
    center_mm: Vec2 | None
    radius_mm: float
    sweep_angle_deg: float
    length_mm: float


@dataclass(frozen=True)
class BiarcResult:
    """G1-continuous two-arc biarc connecting (p0, t0) to (p1, t1)."""

    arc1: CircularArc2D
    arc2: CircularArc2D
    join_point_mm: Vec2
    join_tangent: Vec2
    total_length_mm: float
    is_degenerate_line: bool


def solve_line_arc_line_fillet(
    p_prev: Vec2,
    p_corner: Vec2,
    p_next: Vec2,
    radius_mm: float,
    *,
    collinear_tol_rad: float = 1e-4,
) -> LineArcFilletResult:
    """Solve exact tangent fillet arc at corner p_prev -> p_corner -> p_next."""
    if radius_mm <= 0.0:
        raise ValueError(f"Fillet radius must be positive, got {radius_mm}")

    v1 = _sub(p_prev, p_corner)
    v2 = _sub(p_next, p_corner)
    len1 = _norm(v1)
    len2 = _norm(v2)
    if len1 <= 1e-9 or len2 <= 1e-9:
        raise ValueError("Degenerate zero-length corner segment")

    u1 = (v1[0] / len1, v1[1] / len1)
    u2 = (v2[0] / len2, v2[1] / len2)
    cos_theta = max(-1.0, min(1.0, _dot(u1, u2)))
    theta = math.acos(cos_theta)

    if theta <= collinear_tol_rad or abs(math.pi - theta) <= collinear_tol_rad:
        raise ValueError(
            f"Collinear or folded segments cannot be filleted (angle={math.degrees(theta):.4f} deg)"
        )

    half_theta = 0.5 * theta
    tan_half = math.tan(half_theta)
    sin_half = math.sin(half_theta)
    trim_dist = float(radius_mm) / tan_half
    if trim_dist > min(len1, len2) + 1e-9:
        raise ValueError(
            f"Fillet trim distance {trim_dist:.3f} mm exceeds shortest leg {min(len1, len2):.3f} mm"
        )

    bisector = _unit(_add(u1, u2))
    center_dist = float(radius_mm) / sin_half
    center = _add(p_corner, _scale(bisector, center_dist))
    t_start = _add(p_corner, _scale(u1, trim_dist))
    t_end = _add(p_corner, _scale(u2, trim_dist))
    sweep_deg = math.degrees(math.pi - theta)

    # Analytical derivatives with respect to radius R
    d_trim_dr = 1.0 / tan_half
    d_center_dr = _scale(bisector, 1.0 / sin_half)

    return LineArcFilletResult(
        center_mm=center,
        tangent_start_mm=t_start,
        tangent_end_mm=t_end,
        radius_mm=float(radius_mm),
        trim_dist_mm=trim_dist,
        sweep_angle_deg=sweep_deg,
        d_trim_dr=d_trim_dr,
        d_center_dr=d_center_dr,
    )


def _arc_from_point_tangent_endpoint(p_start: Vec2, t_start: Vec2, p_end: Vec2) -> CircularArc2D:
    """Build the unique circular arc from p_start with unit tangent t_start to p_end."""
    chord = _sub(p_end, p_start)
    chord_len = _norm(chord)
    if chord_len <= 1e-9:
        return CircularArc2D(p_start, p_end, None, float("inf"), 0.0, 0.0)

    u_chord = (chord[0] / chord_len, chord[1] / chord_len)
    sin_alpha = _cross2(t_start, u_chord)
    if abs(sin_alpha) <= 1e-6:
        return CircularArc2D(p_start, p_end, None, float("inf"), 0.0, chord_len)

    # Normal pointing toward center: rotate t_start by +90 deg if sin_alpha > 0 else -90 deg
    n_vec = (-t_start[1], t_start[0]) if sin_alpha > 0.0 else (t_start[1], -t_start[0])
    radius = chord_len / (2.0 * abs(sin_alpha))
    center = _add(p_start, _scale(n_vec, radius))
    sweep_rad = 2.0 * math.asin(max(-1.0, min(1.0, abs(sin_alpha))))
    return CircularArc2D(
        start_mm=p_start,
        end_mm=p_end,
        center_mm=center,
        radius_mm=radius,
        sweep_angle_deg=math.degrees(sweep_rad),
        length_mm=radius * sweep_rad,
    )


def solve_biarc_tangent_chain(
    p0: Vec2,
    t0: Vec2,
    p1: Vec2,
    t1: Vec2,
) -> BiarcResult:
    """Construct an equal-chord G1 biarc connecting (p0, t0) to (p1, t1)."""
    u0 = _unit(t0)
    u1 = _unit(t1)
    v = _sub(p1, p0)
    v_len = _norm(v)
    if v_len <= 1e-9:
        raise ValueError("Biarc endpoints must be distinct")

    # Equal-chord parameter d: (p0 + d*u0) -> join -> (p1 - d*u1)
    # Solve quadratic: (2 - 2*u0·u1)*d^2 + 2*(v·(u0+u1))*d - |v|^2 = 0
    # Using classic Bolton/Nutbourne symmetric biarc parameter d:
    t_sum = _add(u0, u1)
    denom = 2.0 * (1.0 - _dot(u0, u1))
    b_term = _dot(v, t_sum)
    v_sq = _dot(v, v)

    if abs(denom) <= 1e-9:
        # Parallel tangents (u0 == u1): check if collinear with v
        if abs(_cross2(u0, _unit(v))) <= 1e-5:
            mid = _scale(_add(p0, p1), 0.5)
            a1 = CircularArc2D(p0, mid, None, float("inf"), 0.0, 0.5 * v_len)
            a2 = CircularArc2D(mid, p1, None, float("inf"), 0.0, 0.5 * v_len)
            return BiarcResult(a1, a2, mid, u0, v_len, is_degenerate_line=True)
        # Parallel offset (S-curve): symmetric join at midpoint
        d = v_sq / max(2.0 * b_term, 1e-9) if abs(b_term) > 1e-9 else 0.25 * v_len
    else:
        disc = max(0.0, b_term * b_term + denom * v_sq)
        d = (-b_term + math.sqrt(disc)) / denom

    q0 = _add(p0, _scale(u0, d))
    q1 = _sub(p1, _scale(u1, d))
    join = _scale(_add(q0, q1), 0.5)
    join_tan = _unit(_sub(q1, q0)) if _norm(_sub(q1, q0)) > 1e-9 else u0

    arc1 = _arc_from_point_tangent_endpoint(p0, u0, join)
    arc2 = _arc_from_point_tangent_endpoint(join, join_tan, p1)
    return BiarcResult(
        arc1=arc1,
        arc2=arc2,
        join_point_mm=join,
        join_tangent=join_tan,
        total_length_mm=arc1.length_mm + arc2.length_mm,
        is_degenerate_line=False,
    )


__all__ = [
    "BiarcResult",
    "CircularArc2D",
    "LineArcFilletResult",
    "Vec2",
    "solve_biarc_tangent_chain",
    "solve_line_arc_line_fillet",
]
