"""Planar half-edge DCEL closed-contour & island finder for selective sketch extrude/cut."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

_EPS = 1e-6


@dataclass(frozen=True)
class ShadedContour:
    """Single closed minimal planar region extracted from a sketch arrangement."""

    contour_id: int
    vertices_mm: tuple[tuple[float, float], ...]
    area_mm2: float
    perimeter_mm: float
    centroid_mm: tuple[float, float]
    parent_id: int | None
    hole_ids: tuple[int, ...]
    depth: int
    is_island: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "contour_id": int(self.contour_id),
            "vertices_mm": [[float(x), float(y)] for x, y in self.vertices_mm],
            "area_mm2": float(self.area_mm2),
            "perimeter_mm": float(self.perimeter_mm),
            "centroid_mm": [float(self.centroid_mm[0]), float(self.centroid_mm[1])],
            "parent_id": None if self.parent_id is None else int(self.parent_id),
            "hole_ids": [int(h) for h in self.hole_ids],
            "depth": int(self.depth),
            "is_island": bool(self.is_island),
        }


def _snap_pt(x: float, y: float, tol: float = 1e-4) -> tuple[float, float]:
    return (round(x / tol) * tol, round(y / tol) * tol)


def _seg_intersection(
    a: tuple[float, float],
    b: tuple[float, float],
    c: tuple[float, float],
    d: tuple[float, float],
) -> tuple[float, float, float, float] | None:
    """Return (t_ab, t_cd, ix, iy) if segments ab and cd intersect in [0, 1]."""
    dx1, dy1 = b[0] - a[0], b[1] - a[1]
    dx2, dy2 = d[0] - c[0], d[1] - c[1]
    denom = dx1 * dy2 - dy1 * dx2
    if abs(denom) < 1e-12:
        return None
    rx, ry = c[0] - a[0], c[1] - a[1]
    t = (rx * dy2 - ry * dx2) / denom
    u = (rx * dy1 - ry * dx1) / denom
    if -_EPS <= t <= 1.0 + _EPS and -_EPS <= u <= 1.0 + _EPS:
        tc = max(0.0, min(1.0, t))
        uc = max(0.0, min(1.0, u))
        return (tc, uc, a[0] + tc * dx1, a[1] + tc * dy1)
    return None


def _split_segments_at_intersections(
    segments: list[tuple[tuple[float, float], tuple[float, float]]],
) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Split all segments at pairwise intersections to form a planar straight-line graph."""
    n = len(segments)
    params: list[list[float]] = [[0.0, 1.0] for _ in range(n)]
    for i in range(n):
        a, b = segments[i]
        for j in range(i + 1, n):
            c, d = segments[j]
            hit = _seg_intersection(a, b, c, d)
            if hit is not None:
                t_ab, t_cd, _, _ = hit
                if _EPS < t_ab < 1.0 - _EPS:
                    params[i].append(t_ab)
                if _EPS < t_cd < 1.0 - _EPS:
                    params[j].append(t_cd)

    split: list[tuple[tuple[float, float], tuple[float, float]]] = []
    seen_edges: set[tuple[tuple[float, float], tuple[float, float]]] = set()
    for i, (a, b) in enumerate(segments):
        ts = sorted(params[i])
        dedup_ts = [ts[0]]
        for t in ts[1:]:
            if t - dedup_ts[-1] > 1e-6:
                dedup_ts.append(t)
        for k in range(len(dedup_ts) - 1):
            t0, t1 = dedup_ts[k], dedup_ts[k + 1]
            p0 = _snap_pt(a[0] + t0 * (b[0] - a[0]), a[1] + t0 * (b[1] - a[1]))
            p1 = _snap_pt(a[0] + t1 * (b[0] - a[0]), a[1] + t1 * (b[1] - a[1]))
            if p0 == p1:
                continue
            key = (p0, p1) if p0 < p1 else (p1, p0)
            if key not in seen_edges:
                seen_edges.add(key)
                split.append((p0, p1))
    return split


def _polygon_signed_area(pts: list[tuple[float, float]]) -> float:
    area = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        area += x0 * y1 - x1 * y0
    return 0.5 * area


def _polygon_centroid(pts: list[tuple[float, float]], signed_area: float) -> tuple[float, float]:
    if abs(signed_area) <= 1e-12:
        n = max(1, len(pts))
        return (sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n)
    cx = 0.0
    cy = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        cross = x0 * y1 - x1 * y0
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    inv = 1.0 / (6.0 * signed_area)
    return (cx * inv, cy * inv)


def _polygon_perimeter(pts: list[tuple[float, float]]) -> float:
    total = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        total += math.hypot(x1 - x0, y1 - y0)
    return total


def point_in_polygon(pt: tuple[float, float], poly: tuple[tuple[float, float], ...]) -> bool:
    """Ray-casting point-in-polygon test (strictly interior)."""
    px, py = pt
    inside = False
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        if (y0 > py) != (y1 > py):
            x_int = x0 + (py - y0) * (x1 - x0) / (y1 - y0)
            if px < x_int:
                inside = not inside
    return inside


def _trace_dcel_faces(
    edges: list[tuple[tuple[float, float], tuple[float, float]]],
) -> list[list[tuple[float, float]]]:
    """Trace all minimal bounded CCW faces of a planar graph via half-edge next pointers."""
    adj: dict[tuple[float, float], list[tuple[float, tuple[float, float]]]] = {}
    half_edges: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for u, v in edges:
        half_edges.append((u, v))
        half_edges.append((v, u))
        ang_uv = math.atan2(v[1] - u[1], v[0] - u[0])
        ang_vu = math.atan2(u[1] - v[1], u[0] - v[0])
        adj.setdefault(u, []).append((ang_uv, v))
        adj.setdefault(v, []).append((ang_vu, u))

    # Sort outgoing half-edges CCW by angle around each vertex
    sorted_nbrs: dict[tuple[float, float], list[tuple[float, float]]] = {}
    for v, items in adj.items():
        items.sort(key=_angle_key)
        sorted_nbrs[v] = [nbr for _, nbr in items]

    visited: set[tuple[tuple[float, float], tuple[float, float]]] = set()
    faces: list[list[tuple[float, float]]] = []

    for start_he in half_edges:
        if start_he in visited:
            continue
        cycle: list[tuple[float, float]] = []
        cur = start_he
        guard = 0
        max_steps = len(half_edges) + 2
        while cur not in visited and guard < max_steps:
            visited.add(cur)
            u, v = cur
            cycle.append(u)
            nbrs = sorted_nbrs[v]
            # Next edge for a CCW bounded face: turn maximally RIGHT (previous in CCW list from u)
            idx_back = nbrs.index(u)
            nxt_v = nbrs[(idx_back - 1) % len(nbrs)]
            cur = (v, nxt_v)
            guard += 1
            if cur == start_he:
                break

        if cur == start_he and len(cycle) >= 3:
            area = _polygon_signed_area(cycle)
            if area > 1e-4:
                faces.append(cycle)

    return faces


def _angle_key(item: tuple[float, tuple[float, float]]) -> float:
    return item[0]


def find_shaded_contours(
    segments_mm: list[tuple[tuple[float, float], tuple[float, float]]],
) -> list[ShadedContour]:
    """Find all closed minimal shaded contours & island containment hierarchy."""
    if not segments_mm:
        return []
    split_edges = _split_segments_at_intersections(segments_mm)
    raw_faces = _trace_dcel_faces(split_edges)
    if not raw_faces:
        return []

    # Build basic face records sorted by descending area for deterministic hierarchy
    records: list[tuple[float, float, tuple[float, float], tuple[tuple[float, float], ...]]] = []
    for face in raw_faces:
        area = _polygon_signed_area(face)
        perim = _polygon_perimeter(face)
        cent = _polygon_centroid(face, area)
        records.append((area, perim, cent, tuple(face)))
    records.sort(key=_area_desc_key)

    n = len(records)
    parents: list[int | None] = [None] * n
    holes: list[list[int]] = [[] for _ in range(n)]

    # Direct parent is the smallest-area contour that strictly contains this contour's sample point
    for i in range(n):
        sample_pt = records[i][2]
        for j in range(i - 1, -1, -1):
            if records[j][0] > records[i][0] + 1e-4 and point_in_polygon(sample_pt, records[j][3]):
                parents[i] = j
                holes[j].append(i)
                break

    depths: list[int] = [0] * n
    for i in range(n):
        d = 0
        p = parents[i]
        while p is not None:
            d += 1
            p = parents[p]
        depths[i] = d

    contours: list[ShadedContour] = []
    for i, (area, perim, cent, verts) in enumerate(records):
        contours.append(
            ShadedContour(
                contour_id=i,
                vertices_mm=verts,
                area_mm2=float(area),
                perimeter_mm=float(perim),
                centroid_mm=(float(cent[0]), float(cent[1])),
                parent_id=parents[i],
                hole_ids=tuple(holes[i]),
                depth=depths[i],
                is_island=depths[i] > 0 and (depths[i] % 2 == 0),
            )
        )
    return contours


def _area_desc_key(
    rec: tuple[float, float, tuple[float, float], tuple[tuple[float, float], ...]],
) -> tuple[float, float, float]:
    return (-rec[0], rec[2][0], rec[2][1])


def find_sketch_contours(sketch: Any, *, circle_segments: int = 24) -> list[ShadedContour]:
    """Extract all closed shaded contours directly from a kenforma.sketch.Sketch."""
    from kenforma.sketch._entities import SketchCircle, SketchLine

    segs: list[tuple[tuple[float, float], tuple[float, float]]] = []
    entities = sketch.entities.values() if isinstance(sketch.entities, dict) else sketch.entities
    for ent in entities:
        if isinstance(ent, SketchLine):
            x0, y0 = float(ent.start.x) * 1000.0, float(ent.start.y) * 1000.0
            x1, y1 = float(ent.end.x) * 1000.0, float(ent.end.y) * 1000.0
            segs.append(((x0, y0), (x1, y1)))
        elif isinstance(ent, SketchCircle):
            cx, cy = float(ent.center.x) * 1000.0, float(ent.center.y) * 1000.0
            r = float(ent.radius) * 1000.0
            pts = [
                (
                    cx + r * math.cos(2.0 * math.pi * k / circle_segments),
                    cy + r * math.sin(2.0 * math.pi * k / circle_segments),
                )
                for k in range(circle_segments)
            ]
            for k in range(circle_segments):
                segs.append((pts[k], pts[(k + 1) % circle_segments]))
    return find_shaded_contours(segs)


def pick_contour_at(
    contours: list[ShadedContour], x_mm: float, y_mm: float
) -> ShadedContour | None:
    """Pick the innermost shaded contour containing (x_mm, y_mm) for selective extrude/cut."""
    hits = [c for c in contours if point_in_polygon((x_mm, y_mm), c.vertices_mm)]
    if not hits:
        return None
    hits.sort(key=_deepest_smallest_key)
    return hits[0]


def _deepest_smallest_key(c: ShadedContour) -> tuple[int, float]:
    return (-c.depth, c.area_mm2)
