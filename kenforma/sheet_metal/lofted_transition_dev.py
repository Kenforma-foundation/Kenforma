"""Sheet-metal lofted transition flat-pattern triangulation and bend-line developer.

Develops exact 2D press-brake flat patterns and bend-line schedules for
square-to-round, rectangular-to-round, and eccentric-oblong sheet-metal
transitions via neutral-axis 3D triangulation and exact triangle unfolding.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass

Vec2 = tuple[float, float]
Vec3 = tuple[float, float, float]


@dataclass(frozen=True)
class LoftedTransitionSpec:
    """Parameters for a sheet-metal rectangular-to-round/oblong transition."""

    base_width_mm: float = 120.0
    base_depth_mm: float = 100.0
    top_diameter_mm: float = 60.0
    top_oblong_straight_mm: float = 0.0
    height_mm: float = 90.0
    eccentricity_xy_mm: Vec2 = (0.0, 0.0)
    thickness_mm: float = 2.0
    k_factor: float = 0.44
    segments_per_quadrant: int = 4

    def __post_init__(self) -> None:
        if self.base_width_mm <= 0.0 or self.base_depth_mm <= 0.0 or self.top_diameter_mm <= 0.0:
            raise ValueError("Transition dimensions must be strictly positive.")
        if self.top_oblong_straight_mm < 0.0 or self.height_mm <= 0.0 or self.thickness_mm <= 0.0:
            raise ValueError("Height, thickness must be > 0 and oblong straight >= 0.")
        if not (2 <= self.segments_per_quadrant <= 16):
            raise ValueError("segments_per_quadrant must be in [2, 16].")


@dataclass(frozen=True)
class TransitionBendLine:
    """Single press-brake crease line on the unfolded 2D flat pattern."""

    bend_index: int
    start_xy_mm: Vec2
    end_xy_mm: Vec2
    length_mm: float
    bend_angle_deg: float


@dataclass(frozen=True)
class LoftedTransitionDevelopment:
    """Unfolded 2D flat-pattern development and press-brake bend schedule."""

    flat_outline_xy_mm: tuple[Vec2, ...]
    bend_lines: tuple[TransitionBendLine, ...]
    flat_area_mm2: float
    surface_area_3d_mm2: float
    area_conservation_err_pct: float
    blank_bbox_mm: tuple[float, float]
    total_bend_count: int
    sha256: str


def _dist3(a: Vec3, b: Vec3) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def _tri_area3(a: Vec3, b: Vec3, c: Vec3) -> float:
    ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    cx = uy * vz - uz * vy
    cy = uz * vx - ux * vz
    cz = ux * vy - uy * vx
    return 0.5 * math.sqrt(cx * cx + cy * cy + cz * cz)


def _tri_normal3(a: Vec3, b: Vec3, c: Vec3) -> Vec3:
    ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    cx, cy, cz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    n = math.sqrt(cx * cx + cy * cy + cz * cz)
    return (0.0, 0.0, 1.0) if n <= 1e-12 else (cx / n, cy / n, cz / n)


def _place_third_vertex_2d(
    p0: Vec2,
    p1: Vec2,
    len_02: float,
    len_12: float,
    side: float = 1.0,
) -> Vec2:
    """Place vertex p2 in 2D at exact distances len_02 from p0 and len_12 from p1."""
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    d = max(math.hypot(dx, dy), 1e-9)
    a = (len_02 * len_02 - len_12 * len_12 + d * d) / (2.0 * d)
    h_sq = max(0.0, len_02 * len_02 - a * a)
    h = math.sqrt(h_sq)
    ex, ey = dx / d, dy / d
    px = p0[0] + a * ex - side * h * ey
    py = p0[1] + a * ey + side * h * ex
    return (px, py)


def _sample_top_ring_3d(spec: LoftedTransitionSpec) -> list[Vec3]:
    """Sample neutral-axis top ring (circle or oblong) in 4 quadrants CCW from +X."""
    n_q = spec.segments_per_quadrant
    r = 0.5 * spec.top_diameter_mm - (0.5 - spec.k_factor) * spec.thickness_mm
    half_s = 0.5 * spec.top_oblong_straight_mm
    ex, ey = spec.eccentricity_xy_mm
    pts: list[Vec3] = []
    # 4 quadrants: 0..pi/2, pi/2..pi, pi..3pi/2, 3pi/2..2pi
    for q in range(4):
        cx_off = half_s if q in (0, 3) else -half_s
        for k in range(n_q):
            ang = (q + k / n_q) * (0.5 * math.pi)
            pts.append((ex + cx_off + r * math.cos(ang), ey + r * math.sin(ang), spec.height_mm))
    return pts


def develop_lofted_transition(spec: LoftedTransitionSpec) -> LoftedTransitionDevelopment:
    """Triangulate a lofted sheet-metal transition and unfold its 2D flat pattern."""
    # Neutral-axis base rectangle corners (CCW from Q1)
    hw = 0.5 * spec.base_width_mm - (0.5 - spec.k_factor) * spec.thickness_mm
    hd = 0.5 * spec.base_depth_mm - (0.5 - spec.k_factor) * spec.thickness_mm
    base_corners: tuple[Vec3, ...] = (
        (hw, hd, 0.0),
        (-hw, hd, 0.0),
        (-hw, -hd, 0.0),
        (hw, -hd, 0.0),
    )
    top_pts = _sample_top_ring_3d(spec)
    n_q = spec.segments_per_quadrant
    n_top = len(top_pts)

    # Build ordered strip of 3D triangles around one full perimeter (seam at Q1 start)
    # Each triangle is (b_idx, t_i, t_j) or (b_i, b_j, t_idx) sharing a consecutive edge
    tris_3d: list[tuple[Vec3, Vec3, Vec3]] = []
    for q in range(4):
        b_cur = base_corners[q]
        b_next = base_corners[(q + 1) % 4]
        t_start = q * n_q
        for k in range(n_q):
            t0 = top_pts[(t_start + k) % n_top]
            t1 = top_pts[(t_start + k + 1) % n_top]
            tris_3d.append((b_cur, t0, t1))
        # Flat side panel triangle connecting b_cur -> b_next -> t_end
        t_end = top_pts[((q + 1) * n_q) % n_top]
        tris_3d.append((b_cur, t_end, b_next))

    # Unfold the triangle fan/strip sequentially onto the 2D flat-pattern plane
    a0, b0, c0 = tris_3d[0]
    p_b = (0.0, 0.0)
    p_t = (_dist3(a0, b0), 0.0)
    p_next = _place_third_vertex_2d(p_b, p_t, _dist3(a0, c0), _dist3(b0, c0), side=1.0)

    top_poly: list[Vec2] = [p_t, p_next]
    bot_poly: list[Vec2] = [p_b]
    bends: list[TransitionBendLine] = []
    flat_area = 0.5 * abs((p_t[0] - p_b[0]) * (p_next[1] - p_b[1]) - (p_t[1] - p_b[1]) * (p_next[0] - p_b[0]))
    area_3d = _tri_area3(a0, b0, c0)
    prev_n = _tri_normal3(a0, b0, c0)

    # Shared edge state: (base_2d, top_2d)
    cur_base_2d = p_b
    cur_top_2d = p_next
    cur_base_3d = a0
    cur_top_3d = c0

    for idx in range(1, len(tris_3d)):
        v0, v1, v2 = tris_3d[idx]
        area_3d += _tri_area3(v0, v1, v2)
        cur_n = _tri_normal3(v0, v1, v2)
        cos_d = max(-1.0, min(1.0, prev_n[0] * cur_n[0] + prev_n[1] * cur_n[1] + prev_n[2] * cur_n[2]))
        bend_deg = math.degrees(math.acos(cos_d))

        if v0 == cur_base_3d and v1 == cur_top_3d:
            # New vertex v2 unfolds across shared edge (cur_base_2d -> cur_top_2d)
            d_b = _dist3(cur_base_3d, v2)
            d_t = _dist3(cur_top_3d, v2)
            new_pt = _place_third_vertex_2d(cur_base_2d, cur_top_2d, d_b, d_t, side=1.0)
            tri_a = 0.5 * abs(
                (cur_top_2d[0] - cur_base_2d[0]) * (new_pt[1] - cur_base_2d[1])
                - (cur_top_2d[1] - cur_base_2d[1]) * (new_pt[0] - cur_base_2d[0])
            )
            flat_area += tri_a
            bends.append(
                TransitionBendLine(
                    bend_index=len(bends) + 1,
                    start_xy_mm=cur_base_2d,
                    end_xy_mm=cur_top_2d,
                    length_mm=_dist3(cur_base_3d, cur_top_3d),
                    bend_angle_deg=bend_deg,
                )
            )
            if abs(v2[2]) < 1e-6:
                # v2 is the next base corner!
                bot_poly.append(new_pt)
                cur_base_2d = new_pt
                cur_base_3d = v2
            else:
                # v2 is the next top ring vertex!
                top_poly.append(new_pt)
                cur_top_2d = new_pt
                cur_top_3d = v2
        prev_n = cur_n

    outline = tuple(bot_poly + list(reversed(top_poly)))
    xs = [p[0] for p in outline]
    ys = [p[1] for p in outline]
    bbox = (max(xs) - min(xs), max(ys) - min(ys))
    err_pct = abs(flat_area - area_3d) / max(area_3d, 1e-9) * 100.0

    payload = {
        "n_bends": len(bends),
        "flat_area": round(flat_area, 4),
        "area_3d": round(area_3d, 4),
        "bbox": [round(bbox[0], 4), round(bbox[1], 4)],
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    return LoftedTransitionDevelopment(
        flat_outline_xy_mm=outline,
        bend_lines=tuple(bends),
        flat_area_mm2=flat_area,
        surface_area_3d_mm2=area_3d,
        area_conservation_err_pct=err_pct,
        blank_bbox_mm=bbox,
        total_bend_count=len(bends),
        sha256=digest,
    )
