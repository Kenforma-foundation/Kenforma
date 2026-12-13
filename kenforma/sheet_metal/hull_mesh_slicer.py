"""Exact half-space plane and 2D-polygon triangle slicing for ``MasterHull`` panels.

Splits triangles straddling cut planes along exact edge intersections (``< 1e-12 mm``
off-plane error, zero sawtooth borders) and welds shared vertices cleanly.
"""

from __future__ import annotations

from typing import Any, Sequence

import numpy as np

from kenforma.sheet_metal.hull_curvature import _deduplicate_vertices


def _normalize_plane(plane: Any) -> tuple[np.ndarray, np.ndarray]:
    """Normalize a plane spec into ``(origin, unit_normal)`` keeping ``(p - origin) . n >= 0``."""
    if isinstance(plane, dict):
        origin = np.asarray(plane['origin'], dtype=np.float64)
        normal = np.asarray(plane['normal'], dtype=np.float64)
    elif len(plane) == 2:
        origin = np.asarray(plane[0], dtype=np.float64)
        normal = np.asarray(plane[1], dtype=np.float64)
    elif len(plane) == 4:
        # Plane equation a*x + b*y + c*z + d >= 0
        a, b, c, d = (float(x) for x in plane)
        normal = np.array([a, b, c], dtype=np.float64)
        n2 = float(np.dot(normal, normal))
        if n2 < 1e-24:
            raise ValueError('Plane normal cannot be zero')
        origin = (-d / n2) * normal
    else:
        raise ValueError(f'Unsupported cut plane format: {plane!r}')

    n_norm = float(np.linalg.norm(normal))
    if n_norm < 1e-12:
        raise ValueError('Plane normal cannot be zero')
    return origin.reshape(3), (normal / n_norm).reshape(3)


def clip_mesh_by_plane(
    vertices: np.ndarray,
    faces: np.ndarray,
    origin: Sequence[float] | np.ndarray,
    normal: Sequence[float] | np.ndarray,
    *,
    eps: float = 1e-9,
) -> tuple[np.ndarray, np.ndarray]:
    """Clip a triangle mesh against half-space ``(p - origin) . normal >= 0`` with exact edge splits."""
    if vertices.size == 0 or faces.size == 0:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)

    orig, nrm = _normalize_plane((origin, normal))
    dists = (vertices - orig) @ nrm

    out_verts: list[np.ndarray] = []
    out_faces: list[tuple[int, int, int]] = []

    def _emit_tri(p0: np.ndarray, p1: np.ndarray, p2: np.ndarray) -> None:
        area2 = float(np.linalg.norm(np.cross(p1 - p0, p2 - p0)))
        if area2 <= 1e-12:
            return
        base = len(out_verts)
        out_verts.append(p0)
        out_verts.append(p1)
        out_verts.append(p2)
        out_faces.append((base, base + 1, base + 2))

    def _interp(pa: np.ndarray, pb: np.ndarray, da: float, db: float) -> np.ndarray:
        denom = da - db
        t = 0.5 if abs(denom) < 1e-18 else da / denom
        t = max(0.0, min(1.0, float(t)))
        pt = pa + t * (pb - pa)
        # Snap intersection point exactly onto plane for sub-1e-12 precision
        return pt - float(np.dot(pt - orig, nrm)) * nrm

    for tri in faces:
        idx = (int(tri[0]), int(tri[1]), int(tri[2]))
        d = (float(dists[idx[0]]), float(dists[idx[1]]), float(dists[idx[2]]))
        inside = [di >= -eps for di in d]
        n_in = int(inside[0]) + int(inside[1]) + int(inside[2])
        if n_in == 0:
            continue
        pts = (vertices[idx[0]], vertices[idx[1]], vertices[idx[2]])
        if n_in == 3:
            _emit_tri(pts[0], pts[1], pts[2])
            continue

        if n_in == 1:
            # Rotate triangle indices so vertex 0 is the sole inside vertex (preserves winding)
            k = 0 if inside[0] else (1 if inside[1] else 2)
            p0, p1, p2 = pts[k], pts[(k + 1) % 3], pts[(k + 2) % 3]
            d0, d1, d2 = d[k], d[(k + 1) % 3], d[(k + 2) % 3]
            q01 = _interp(p0, p1, d0, d1)
            q02 = _interp(p0, p2, d0, d2)
            _emit_tri(p0, q01, q02)
        else:
            # Rotate so vertex 2 is the sole outside vertex (vertices 0, 1 are inside)
            k_out = 0 if not inside[0] else (1 if not inside[1] else 2)
            k0, k1, k2 = (k_out + 1) % 3, (k_out + 2) % 3, k_out
            p0, p1, p2 = pts[k0], pts[k1], pts[k2]
            d0, d1, d2 = d[k0], d[k1], d[k2]
            q02 = _interp(p0, p2, d0, d2)
            q12 = _interp(p1, p2, d1, d2)
            _emit_tri(p0, p1, q12)
            _emit_tri(p0, q12, q02)

    if not out_faces:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)

    v_arr = np.asarray(out_verts, dtype=np.float64)
    f_arr = np.asarray(out_faces, dtype=np.int32)
    return _deduplicate_vertices(v_arr, f_arr)


def clip_mesh_by_planes(
    vertices: np.ndarray,
    faces: np.ndarray,
    cut_planes: Sequence[Any],
) -> tuple[np.ndarray, np.ndarray]:
    """Sequentially clip a mesh against every half-space plane in ``cut_planes``."""
    v, f = vertices, faces
    for plane in cut_planes:
        if f.size == 0:
            break
        orig, nrm = _normalize_plane(plane)
        v, f = clip_mesh_by_plane(v, f, orig, nrm)
    return v, f


def clip_mesh_by_bounds(
    vertices: np.ndarray,
    faces: np.ndarray,
    *,
    bounds_x: tuple[float, float] | None = None,
    bounds_y: tuple[float, float] | None = None,
    bounds_z: tuple[float, float] | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Clip a mesh against axis-aligned bounding planes with exact triangle splitting."""
    planes: list[tuple[tuple[float, float, float], tuple[float, float, float]]] = []
    if bounds_x is not None:
        planes.append(((float(bounds_x[0]), 0.0, 0.0), (1.0, 0.0, 0.0)))
        planes.append(((float(bounds_x[1]), 0.0, 0.0), (-1.0, 0.0, 0.0)))
    if bounds_y is not None:
        planes.append(((0.0, float(bounds_y[0]), 0.0), (0.0, 1.0, 0.0)))
        planes.append(((0.0, float(bounds_y[1]), 0.0), (0.0, -1.0, 0.0)))
    if bounds_z is not None:
        planes.append(((0.0, 0.0, float(bounds_z[0])), (0.0, 0.0, 1.0)))
        planes.append(((0.0, 0.0, float(bounds_z[1])), (0.0, 0.0, -1.0)))
    return clip_mesh_by_planes(vertices, faces, planes)


def _polygon_signed_area_2d(poly: Sequence[tuple[float, float]]) -> float:
    area = 0.0
    n = len(poly)
    for i in range(n):
        x1, y1 = float(poly[i][0]), float(poly[i][1])
        x2, y2 = float(poly[(i + 1) % n][0]), float(poly[(i + 1) % n][1])
        area += x1 * y2 - x2 * y1
    return 0.5 * area


def _is_convex_polygon_2d(poly: Sequence[tuple[float, float]]) -> bool:
    n = len(poly)
    if n < 3:
        return False
    sign = 0.0
    for i in range(n):
        ax, ay = float(poly[i][0]), float(poly[i][1])
        bx, by = float(poly[(i + 1) % n][0]), float(poly[(i + 1) % n][1])
        cx, cy = float(poly[(i + 2) % n][0]), float(poly[(i + 2) % n][1])
        cross = (bx - ax) * (cy - by) - (by - ay) * (cx - bx)
        if abs(cross) > 1e-12:
            if sign == 0.0:
                sign = cross
            elif sign * cross < 0.0:
                return False
    return True


def _point_in_polygon_2d(pts: np.ndarray, poly: Sequence[tuple[float, float]]) -> np.ndarray:
    x = pts[:, 0]
    y = pts[:, 1]
    inside = np.zeros(pts.shape[0], dtype=bool)
    n = len(poly)
    for i in range(n):
        x1, y1 = float(poly[i][0]), float(poly[i][1])
        x2, y2 = float(poly[(i + 1) % n][0]), float(poly[(i + 1) % n][1])
        cond = (y1 > y) != (y2 > y)
        x_int = (x2 - x1) * (y - y1) / ((y2 - y1) + 1e-15) + x1
        inside ^= cond & (x < x_int)
    return inside


def _lift_2d_to_3d(u: float, v: float, plane: str) -> tuple[float, float, float]:
    p = plane.upper()
    if p == 'XY':
        return (u, v, 0.0)
    if p == 'XZ':
        return (u, 0.0, v)
    return (0.0, u, v)


def clip_mesh_by_polygon_2d(
    vertices: np.ndarray,
    faces: np.ndarray,
    polygon_2d: Sequence[tuple[float, float]],
    *,
    projection_plane: str = 'XY',
) -> tuple[np.ndarray, np.ndarray]:
    """Clip a mesh against a projected 2D polygon with exact triangle splitting on every edge."""
    if vertices.size == 0 or faces.size == 0 or len(polygon_2d) < 3:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)

    poly = [(float(p[0]), float(p[1])) for p in polygon_2d]
    if _polygon_signed_area_2d(poly) < 0.0:
        poly = list(reversed(poly))

    if _is_convex_polygon_2d(poly):
        # Exact convex half-space clipping along every polygon edge
        planes = []
        n = len(poly)
        for i in range(n):
            x1, y1 = poly[i]
            x2, y2 = poly[(i + 1) % n]
            ex, ey = x2 - x1, y2 - y1
            if ex * ex + ey * ey < 1e-18:
                continue
            # Left-hand inward normal for CCW polygon is (-ey, ex)
            orig = _lift_2d_to_3d(x1, y1, projection_plane)
            nrm = _lift_2d_to_3d(-ey, ex, projection_plane)
            planes.append((orig, nrm))
        return clip_mesh_by_planes(vertices, faces, planes)

    # Non-convex polygon: split mesh by every edge plane (keeping both sides), then filter centroids
    cur_v, cur_f = vertices, faces
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        ex, ey = x2 - x1, y2 - y1
        if ex * ex + ey * ey < 1e-18:
            continue
        orig = _lift_2d_to_3d(x1, y1, projection_plane)
        nrm_pos = _lift_2d_to_3d(-ey, ex, projection_plane)
        nrm_neg = _lift_2d_to_3d(ey, -ex, projection_plane)
        vp, fp = clip_mesh_by_plane(cur_v, cur_f, orig, nrm_pos)
        vn, fn = clip_mesh_by_plane(cur_v, cur_f, orig, nrm_neg)
        if fp.size == 0:
            cur_v, cur_f = vn, fn
        elif fn.size == 0:
            cur_v, cur_f = vp, fp
        else:
            cur_v = np.vstack([vp, vn])
            cur_f = np.vstack([fp, fn + vp.shape[0]])
            cur_v, cur_f = _deduplicate_vertices(cur_v, cur_f)

    if cur_f.size == 0:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)
    centroids = np.mean(cur_v[cur_f], axis=1)
    plane = projection_plane.upper()
    cols = (0, 1) if plane == 'XY' else ((0, 2) if plane == 'XZ' else (1, 2))
    keep = _point_in_polygon_2d(centroids[:, cols], poly)
    kept_f = cur_f[keep]
    if kept_f.size == 0:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)
    used, inv = np.unique(kept_f.reshape(-1), return_inverse=True)
    return cur_v[used].copy(), inv.reshape(-1, 3).astype(np.int32)
