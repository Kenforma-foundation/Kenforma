"""Pure-Python + NumPy engineering drawing section-cut & detail view generators.

Provides:
1. :class:`SectionViewResult` & :func:`generate_mesh_section_view` — arbitrary-plane
   3D triangle mesh slicing, orthonormal 2D projection, exact cross-sectional area,
   ANSI/ISO clipped 45° hatch lines, and XML-valid ``<svg>`` export.
2. :class:`DetailViewResult` & :func:`generate_detail_view` — analytical line-circle
   clipping of 2D geometry, magnification by ``scale``, and XML-valid ``<svg>`` export.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence
from xml.sax.saxutils import escape as _xml_escape

import numpy as np

Seg2D = tuple[tuple[float, float], tuple[float, float]]


def _unit_vec3(vec: Sequence[float], name: str) -> np.ndarray:
    arr = np.asarray(vec, dtype=np.float64).reshape(-1)
    if arr.size != 3 or not np.all(np.isfinite(arr)):
        raise ValueError(f'{name} must be a finite 3-vector, got {vec!r}')
    norm = float(np.linalg.norm(arr))
    if norm <= 1e-12:
        raise ValueError(f'{name} must be non-zero, got {vec!r}')
    return arr / norm


def _section_basis(normal: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    ref = np.array([1.0, 0.0, 0.0]) if abs(float(normal[0])) < 0.9 else np.array([0.0, 1.0, 0.0])
    u = np.cross(normal, ref)
    u /= np.linalg.norm(u)
    v = np.cross(normal, u)
    v /= np.linalg.norm(v)
    return u, v


@dataclass(frozen=True)
class SectionViewResult:
    """2D planar cross-section view with clipped hatch lines and SVG/JSON export."""

    section_label: str
    segments_2d_mm: tuple[Seg2D, ...]
    hatch_lines_mm: tuple[Seg2D, ...]
    area_mm2: float
    bbox_mm: tuple[float, float, float, float]

    def to_dict(self) -> dict[str, Any]:
        return {
            'section_label': self.section_label,
            'area_mm2': round(self.area_mm2, 6),
            'bbox_mm': [round(v, 6) for v in self.bbox_mm],
            'n_segments': len(self.segments_2d_mm),
            'n_hatch_lines': len(self.hatch_lines_mm),
            'segments_2d_mm': [
                [[round(p0[0], 6), round(p0[1], 6)], [round(p1[0], 6), round(p1[1], 6)]]
                for p0, p1 in self.segments_2d_mm
            ],
            'hatch_lines_mm': [
                [[round(p0[0], 6), round(p0[1], 6)], [round(p1[0], 6), round(p1[1], 6)]]
                for p0, p1 in self.hatch_lines_mm
            ],
        }

    def to_svg(self, margin_mm: float = 10.0) -> str:
        """Render an XML-valid ``SECTION X-X`` SVG with hatch lines and bold outline."""
        min_x, min_y, max_x, max_y = self.bbox_mm
        w = max(max_x - min_x, 1.0) + 2.0 * margin_mm
        h = max(max_y - min_y, 1.0) + 2.0 * margin_mm + 12.0
        ox = margin_mm - min_x
        oy = margin_mm + max_y  # flip Y so +V is upward in engineering drawings

        lbl = _xml_escape(f'SECTION {self.section_label}-{self.section_label}')
        parts: list[str] = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.2f}mm" height="{h:.2f}mm" '
            f'viewBox="0 0 {w:.3f} {h:.3f}" font-family="DejaVu Sans, Arial, sans-serif">',
            f'  <rect x="0.000" y="0.000" width="{w:.3f}" height="{h:.3f}" fill="#ffffff" stroke="none"/>',
            '  <g class="section-hatch" stroke="#666666" stroke-width="0.25">',
        ]
        for (x0, y0), (x1, y1) in self.hatch_lines_mm:
            parts.append(
                f'    <line x1="{x0 + ox:.3f}" y1="{oy - y0:.3f}" '
                f'x2="{x1 + ox:.3f}" y2="{oy - y1:.3f}"/>'
            )
        parts.append('  </g>')
        parts.append('  <g class="section-outline" stroke="#111111" stroke-width="0.55" stroke-linecap="round">')
        for (x0, y0), (x1, y1) in self.segments_2d_mm:
            parts.append(
                f'    <line x1="{x0 + ox:.3f}" y1="{oy - y0:.3f}" '
                f'x2="{x1 + ox:.3f}" y2="{oy - y1:.3f}"/>'
            )
        parts.append('  </g>')
        parts.append(
            f'  <text x="{0.5 * w:.3f}" y="{h - 4.0:.3f}" font-size="4.0" '
            f'font-weight="bold" text-anchor="middle">{lbl}</text>'
        )
        parts.append('</svg>')
        return '\n'.join(parts)


def _generate_hatch_lines(
    segments: Sequence[Seg2D],
    spacing_mm: float,
    angle_deg: float,
) -> tuple[Seg2D, ...]:
    if not segments:
        return ()
    rad = math.radians(angle_deg)
    ca, sa = math.cos(rad), math.sin(rad)

    # Rotate segments by -angle_deg so hatch scanlines are horizontal (s = const)
    rot_segs: list[tuple[float, float, float, float]] = []
    s_vals: list[float] = []
    for (x0, y0), (x1, y1) in segments:
        r0 = x0 * ca + y0 * sa
        s0 = -x0 * sa + y0 * ca
        r1 = x1 * ca + y1 * sa
        s1 = -x1 * sa + y1 * ca
        rot_segs.append((r0, s0, r1, s1))
        s_vals.extend((s0, s1))

    s_min, s_max = min(s_vals), max(s_vals)
    if s_max - s_min <= 1e-9:
        return ()

    n_lines = int(math.floor((s_max - s_min) / spacing_mm))
    hatches: list[Seg2D] = []
    for k in range(1, n_lines + 1):
        s_scan = s_min + k * spacing_mm
        if s_scan >= s_max - 1e-9:
            break
        xs: list[float] = []
        for r0, s0, r1, s1 in rot_segs:
            lo, hi = (s0, s1) if s0 <= s1 else (s1, s0)
            if lo <= s_scan < hi and abs(s1 - s0) > 1e-12:
                t = (s_scan - s0) / (s1 - s0)
                xs.append(r0 + t * (r1 - r0))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            ra, rb = xs[i], xs[i + 1]
            if rb - ra <= 1e-6:
                continue
            # Rotate back by +angle_deg
            xa, ya = ra * ca - s_scan * sa, ra * sa + s_scan * ca
            xb, yb = rb * ca - s_scan * sa, rb * sa + s_scan * ca
            hatches.append(((xa, ya), (xb, yb)))
    return tuple(hatches)


def generate_mesh_section_view(
    vertices: Sequence[Sequence[float]] | np.ndarray,
    triangles: Sequence[Sequence[int]] | np.ndarray,
    plane_origin_mm: Sequence[float],
    plane_normal: Sequence[float],
    hatch_spacing_mm: float = 3.0,
    hatch_angle_deg: float = 45.0,
    section_label: str = 'A',
) -> SectionViewResult:
    """Slice a 3D triangle mesh by an arbitrary plane and generate hatched 2D section view."""
    verts = np.asarray(vertices, dtype=np.float64)
    tris = np.asarray(triangles, dtype=np.int64)
    if verts.ndim != 2 or verts.shape[1] != 3 or verts.shape[0] < 3:
        raise ValueError(f'vertices must have shape (V, 3) with V >= 3, got {verts.shape}.')
    if tris.ndim != 2 or tris.shape[1] != 3 or tris.shape[0] < 1:
        raise ValueError(f'triangles must have shape (T, 3) with T >= 1, got {tris.shape}.')
    if not np.all(np.isfinite(verts)):
        raise ValueError('vertices contains non-finite coordinates.')

    origin = np.asarray(plane_origin_mm, dtype=np.float64).reshape(-1)
    if origin.size != 3 or not np.all(np.isfinite(origin)):
        raise ValueError(f'plane_origin_mm must be a finite 3-point, got {plane_origin_mm!r}')
    normal = _unit_vec3(plane_normal, 'plane_normal')

    spacing = float(hatch_spacing_mm)
    if not math.isfinite(spacing) or spacing <= 0.0:
        raise ValueError(f'hatch_spacing_mm must be finite and > 0, got {hatch_spacing_mm!r}')
    label = str(section_label).strip()
    if not label:
        raise ValueError('section_label must be non-empty.')

    u_axis, v_axis = _section_basis(normal)
    dists = (verts - origin) @ normal
    # Perturb exact-zero vertices slightly so shared edges on the plane are sliced consistently
    eps = 1e-9
    dists = np.where(np.abs(dists) < eps, eps, dists)

    segments: list[Seg2D] = []
    signed_area_2 = 0.0

    for i0, i1, i2 in tris:
        d0, d1, d2 = float(dists[i0]), float(dists[i1]), float(dists[i2])
        pos = (d0 > 0.0) + (d1 > 0.0) + (d2 > 0.0)
        if pos == 0 or pos == 3:
            continue

        pts_3d: list[np.ndarray] = []
        tri_idx = (int(i0), int(i1), int(i2))
        tri_d = (d0, d1, d2)
        for a_k, b_k in ((0, 1), (1, 2), (2, 0)):
            da, db = tri_d[a_k], tri_d[b_k]
            if (da > 0.0) != (db > 0.0):
                t = da / (da - db)
                pts_3d.append(verts[tri_idx[a_k]] + t * (verts[tri_idx[b_k]] - verts[tri_idx[a_k]]))
        if len(pts_3d) != 2:
            continue

        p_a, p_b = pts_3d[0], pts_3d[1]
        # Orient segment consistently with cross(plane_normal, tri_outward_normal) for exact area
        tri_n = np.cross(verts[i1] - verts[i0], verts[i2] - verts[i0])
        ccw_dir = np.cross(normal, tri_n)
        if float(np.dot(p_b - p_a, ccw_dir)) < 0.0:
            p_a, p_b = p_b, p_a

        rel_a, rel_b = p_a - origin, p_b - origin
        qa = (float(np.dot(rel_a, u_axis)), float(np.dot(rel_a, v_axis)))
        qb = (float(np.dot(rel_b, u_axis)), float(np.dot(rel_b, v_axis)))
        if math.dist(qa, qb) <= 1e-9:
            continue
        segments.append((qa, qb))
        signed_area_2 += qa[0] * qb[1] - qb[0] * qa[1]

    if not segments:
        raise ValueError('Cutting plane does not intersect the mesh.')

    xs = [pt[0] for p0, p1 in segments for pt in (p0, p1)]
    ys = [pt[1] for p0, p1 in segments for pt in (p0, p1)]
    bbox = (min(xs), min(ys), max(xs), max(ys))
    hatches = _generate_hatch_lines(segments, spacing, float(hatch_angle_deg))

    return SectionViewResult(
        section_label=label,
        segments_2d_mm=tuple(segments),
        hatch_lines_mm=hatches,
        area_mm2=abs(0.5 * signed_area_2),
        bbox_mm=bbox,
    )


@dataclass(frozen=True)
class DetailViewResult:
    """Circularly clipped and magnified 2D detail view with SVG/JSON export."""

    detail_label: str
    scale: float
    radius_mm: float
    clipped_segments_mm: tuple[Seg2D, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'detail_label': self.detail_label,
            'scale': round(self.scale, 6),
            'radius_mm': round(self.radius_mm, 6),
            'n_segments': len(self.clipped_segments_mm),
            'clipped_segments_mm': [
                [[round(p0[0], 6), round(p0[1], 6)], [round(p1[0], 6), round(p1[1], 6)]]
                for p0, p1 in self.clipped_segments_mm
            ],
        }

    def to_svg(self, margin_mm: float = 8.0) -> str:
        """Render an XML-valid ``DETAIL X — SCALE S:1`` circular detail SVG."""
        r_scaled = self.radius_mm * self.scale
        w = 2.0 * r_scaled + 2.0 * margin_mm
        h = 2.0 * r_scaled + 2.0 * margin_mm + 12.0
        cx, cy = 0.5 * w, margin_mm + r_scaled
        title = _xml_escape(f'DETAIL {self.detail_label} — SCALE {self.scale:g}:1')

        parts: list[str] = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.2f}mm" height="{h:.2f}mm" '
            f'viewBox="0 0 {w:.3f} {h:.3f}" font-family="DejaVu Sans, Arial, sans-serif">',
            f'  <rect x="0.000" y="0.000" width="{w:.3f}" height="{h:.3f}" fill="#ffffff" stroke="none"/>',
            f'  <circle cx="{cx:.3f}" cy="{cy:.3f}" r="{r_scaled:.3f}" fill="none" '
            'stroke="#333333" stroke-width="0.40" stroke-dasharray="3.0,1.5"/>',
            '  <g class="detail-geometry" stroke="#111111" stroke-width="0.55" stroke-linecap="round">',
        ]
        for (x0, y0), (x1, y1) in self.clipped_segments_mm:
            parts.append(
                f'    <line x1="{cx + x0:.3f}" y1="{cy - y0:.3f}" '
                f'x2="{cx + x1:.3f}" y2="{cy - y1:.3f}"/>'
            )
        parts.append('  </g>')
        parts.append(
            f'  <text x="{cx:.3f}" y="{h - 4.0:.3f}" font-size="4.0" '
            f'font-weight="bold" text-anchor="middle">{title}</text>'
        )
        parts.append('</svg>')
        return '\n'.join(parts)


def _clip_segment_to_circle(
    p0: tuple[float, float],
    p1: tuple[float, float],
    center: tuple[float, float],
    radius: float,
) -> Seg2D | None:
    fx, fy = p0[0] - center[0], p0[1] - center[1]
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    a = dx * dx + dy * dy
    if a <= 1e-15:
        return None
    b = 2.0 * (fx * dx + fy * dy)
    c = fx * fx + fy * fy - radius * radius
    disc = b * b - 4.0 * a * c
    if disc < 0.0:
        return None
    sqrt_d = math.sqrt(disc)
    t_enter = max(0.0, (-b - sqrt_d) / (2.0 * a))
    t_exit = min(1.0, (-b + sqrt_d) / (2.0 * a))
    if t_exit - t_enter <= 1e-9:
        return None
    q0 = (fx + t_enter * dx, fy + t_enter * dy)
    q1 = (fx + t_exit * dx, fy + t_exit * dy)
    return (q0, q1)


def generate_detail_view(
    segments_2d_mm: Sequence[Seg2D],
    center_xy_mm: Sequence[float],
    radius_mm: float,
    scale: float = 3.0,
    detail_label: str = 'B',
) -> DetailViewResult:
    """Analytically clip 2D segments to a circular callout and magnify by ``scale``."""
    r = float(radius_mm)
    sc = float(scale)
    if not math.isfinite(r) or r <= 0.0:
        raise ValueError(f'radius_mm must be finite and > 0, got {radius_mm!r}')
    if not math.isfinite(sc) or sc <= 0.0:
        raise ValueError(f'scale must be finite and > 0, got {scale!r}')
    if len(center_xy_mm) != 2:
        raise ValueError(f'center_xy_mm must be a 2-tuple, got {center_xy_mm!r}')
    cx, cy = float(center_xy_mm[0]), float(center_xy_mm[1])
    if not (math.isfinite(cx) and math.isfinite(cy)):
        raise ValueError(f'center_xy_mm must be finite, got {center_xy_mm!r}')
    label = str(detail_label).strip()
    if not label:
        raise ValueError('detail_label must be non-empty.')

    clipped: list[Seg2D] = []
    for p0, p1 in segments_2d_mm:
        seg = _clip_segment_to_circle((float(p0[0]), float(p0[1])), (float(p1[0]), float(p1[1])), (cx, cy), r)
        if seg is not None:
            (x0, y0), (x1, y1) = seg
            clipped.append(((x0 * sc, y0 * sc), (x1 * sc, y1 * sc)))

    return DetailViewResult(
        detail_label=label,
        scale=sc,
        radius_mm=r,
        clipped_segments_mm=tuple(clipped),
    )
