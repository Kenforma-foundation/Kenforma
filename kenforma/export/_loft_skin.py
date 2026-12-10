"""Ruled two-guide loft skin: 3-D Catmull spans and a self-cross check."""

from __future__ import annotations

import numpy as np

_CROSS_EPS = 1e-10
_SHARE_TOL_MM = 1e-7
_CHUNK = 256

def bezier_spans_nd(points, closed: bool = False):
    """Centripetal Catmull–Rom spans in 2-D or 3-D."""
    pts = np.asarray(points, dtype=float)
    n = int(pts.shape[0])
    if n < 2:
        return []
    ext = (np.vstack([pts[-1], pts, pts[0], pts[1]]) if closed
           else np.vstack([2.0 * pts[0] - pts[1], pts, 2.0 * pts[-1] - pts[-2]]))
    d = [float(np.linalg.norm(ext[j + 1] - ext[j])) ** 0.5
         for j in range(len(ext) - 1)]
    out = []
    for k in range(n if closed else n - 1):
        d_prev, d_k, d_after = d[k], d[k + 1], d[k + 2]
        if d_prev == 0.0 or d_k == 0.0 or d_after == 0.0:
            continue
        p_prev, p_k, p_next, p_after = ext[k], ext[k + 1], ext[k + 2], ext[k + 3]
        m_k = ((p_k - p_prev) / d_prev - (p_next - p_prev) / (d_prev + d_k)
               + (p_next - p_k) / d_k)
        m_next = ((p_next - p_k) / d_k - (p_after - p_k) / (d_k + d_after)
                  + (p_after - p_next) / d_after)
        out.append((p_k.copy(), p_k + d_k * m_k / 3.0,
                    p_next - d_k * m_next / 3.0, p_next.copy()))
    return out

def sample_open_nd(points, samples_per_span: int = 8) -> np.ndarray:
    pts = np.asarray(points, dtype=float)
    if len(pts) <= 2:
        return pts.copy()
    steps = max(1, int(samples_per_span))
    rows = []
    for b0, b1, b2, b3 in bezier_spans_nd(pts, False):
        for k in range(steps):
            u, omt = k / steps, 1.0 - k / steps
            rows.append((omt ** 3) * b0 + 3.0 * omt ** 2 * u * b1
                        + 3.0 * omt * u ** 2 * b2 + u ** 3 * b3)
    rows.append(pts[-1])
    return np.vstack(rows)

def _moller_hits(p0, p1, a, b, c, eps=_CROSS_EPS):
    direction = p1 - p0
    edge1 = b - a
    edge2 = c - a
    h = np.cross(direction, edge2)
    det = np.einsum('...i,...i', edge1, h)
    parallel = np.abs(det) < eps
    safe = np.where(parallel, 1.0, det)
    f = np.where(parallel, 0.0, 1.0 / safe)
    s = p0 - a
    u = f * np.einsum('...i,...i', s, h)
    q = np.cross(s, edge1)
    v = f * np.einsum('...i,...i', direction, q)
    t = f * np.einsum('...i,...i', edge2, q)
    return (
        (~parallel)
        & (u > eps) & (u < 1.0 - eps)
        & (v > eps) & ((u + v) < 1.0 - eps)
        & (t > eps) & (t < 1.0 - eps)
    )

def _shares_vertex(p0, p1, a, b, c, tol=_SHARE_TOL_MM):
    verts = np.stack((a, b, c), axis=-2)
    d0 = np.linalg.norm(p0[..., None, :] - verts, axis=-1)
    d1 = np.linalg.norm(p1[..., None, :] - verts, axis=-1)
    return np.any((d0 < tol) | (d1 < tol), axis=-1)

def ruled_skin_triangles(stations):
    """``(triangles, band)`` for ruled quads between consecutive stations."""
    arrays = [np.asarray(s, dtype=float) for s in stations]
    if len(arrays) < 2:
        return np.zeros((0, 3, 3)), np.zeros((0,), dtype=int)
    count = arrays[0].shape[0]
    tris = []
    bands = []
    for k in range(len(arrays) - 1):
        lower, upper = arrays[k], arrays[k + 1]
        if lower.shape[0] != count or upper.shape[0] != count:
            raise ValueError('ruled_skin_triangles needs matching vertex counts')
        nxt = (np.arange(count) + 1) % count
        p0, p1, q0, q1 = lower, lower[nxt], upper, upper[nxt]
        tris.extend((np.stack((p0, p1, q0), 1), np.stack((p1, q1, q0), 1)))
        bands.extend((np.full(count, k, dtype=int),) * 2)
    return np.concatenate(tris, axis=0), np.concatenate(bands, axis=0)

def _live_triangles(triangles):
    e1 = triangles[:, 1] - triangles[:, 0]
    e2 = triangles[:, 2] - triangles[:, 0]
    return triangles[np.linalg.norm(np.cross(e1, e2), axis=-1) > 1e-12]

def _aabb_overlap(a, b, eps=_CROSS_EPS):
    return bool(np.all(a[0] <= b[1] + eps) and np.all(b[0] <= a[1] + eps))

def _first_hit(segments, triangles, eps=_CROSS_EPS):
    if len(segments) == 0 or len(triangles) < 1:
        return False
    a, b, c = triangles[:, 0], triangles[:, 1], triangles[:, 2]
    tmin, tmax = triangles.min(axis=1), triangles.max(axis=1)
    for start in range(0, len(segments), _CHUNK):
        chunk = segments[start:start + _CHUNK]
        p0, p1 = chunk[:, 0], chunk[:, 1]
        smin, smax = np.minimum(p0, p1), np.maximum(p0, p1)
        overlap = np.ones((len(chunk), len(triangles)), dtype=bool)
        for ax in range(3):
            overlap &= (smin[:, None, ax] <= tmax[None, :, ax] + eps)
            overlap &= (tmin[None, :, ax] <= smax[:, None, ax] + eps)
        if not np.any(overlap):
            continue
        si, ti = np.nonzero(overlap)
        keep = ~_shares_vertex(p0[si], p1[si], a[ti], b[ti], c[ti])
        if np.any(keep) and np.any(_moller_hits(
                p0[si][keep], p1[si][keep],
                a[ti][keep], b[ti][keep], c[ti][keep], eps=eps)):
            return True
    return False

def _segments_of(triangles):
    return np.stack((
        triangles[:, [0, 1]],
        triangles[:, [1, 2]],
        triangles[:, [2, 0]],
    ), axis=1).reshape(-1, 2, 3)

def first_ruled_skin_crossing(stations, *, eps=_CROSS_EPS):
    """First ``(k1, k2)`` whose ruled triangles pierce, or ``None``."""
    triangles, bands = ruled_skin_triangles(stations)
    if triangles.shape[0] < 2:
        return None
    n_band = int(bands.max()) + 1 if bands.size else 0
    by_band = [_live_triangles(triangles[bands == k]) for k in range(n_band)]
    aabbs = [
        (tris.min(axis=(0, 1)), tris.max(axis=(0, 1))) if len(tris)
        else None for tris in by_band]
    for k, tris in enumerate(by_band):
        if len(tris) >= 2 and _first_hit(_segments_of(tris), tris, eps=eps):
            return k, k + 1
    for k1 in range(n_band):
        if aabbs[k1] is None:
            continue
        for k2 in range(k1 + 1, n_band):
            if aabbs[k2] is None or not _aabb_overlap(
                    aabbs[k1], aabbs[k2], eps=eps):
                continue
            if (_first_hit(_segments_of(by_band[k1]), by_band[k2], eps=eps)
                    or _first_hit(
                        _segments_of(by_band[k2]), by_band[k1], eps=eps)):
                return k1, k2 + 1
    return None

def orient_side_le_te(side, le_pt, te_pt):
    rows = [tuple(float(c) for c in pt) for pt in side]
    d0 = sum((rows[0][i] - le_pt[i]) ** 2 for i in range(3))
    d1 = sum((rows[-1][i] - le_pt[i]) ** 2 for i in range(3))
    return list(reversed(rows)) if d1 < d0 else rows

def sample_two_spline_ring(upper, lower, samples=4):
    u_s, l_s = sample_open_nd(upper, samples), sample_open_nd(lower, samples)
    return list(u_s) + list(reversed(l_s[1:-1]))

def _build_error(msg):
    from kenforma.export.step import FeatureBuildError
    raise FeatureBuildError(msg)


def bspline_geom_from_nodes_3d(nodes_3d):
    pts = [tuple(float(c) for c in row) for row in nodes_3d]
    n = len(pts)
    if n < 2:
        _build_error('a two-guide spline loft side needs at least two nodes')
    spans = bezier_spans_nd(pts, False)
    if not spans:
        _build_error('a two-guide spline loft side produced no Catmull spans')
    if len(spans) != n - 1:
        _build_error('a two-guide spline loft side cannot repeat a node')
    from OCC.Core.Geom import Geom_BSplineCurve
    from OCC.Core.TColgp import TColgp_Array1OfPnt
    from OCC.Core.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
    from OCC.Core.gp import gp_Pnt
    poles = []
    for b0, b1, b2, _b3 in spans:
        poles.extend((b0, b1, b2))
    poles.append(spans[-1][3])
    knots = ([0.0, 1.0] if n == 2
             else [float(k) / float(n - 1) for k in range(n)])
    mults = [4, 4] if n == 2 else [4] + [3] * (n - 2) + [4]
    arr = TColgp_Array1OfPnt(1, len(poles))
    for i, xyz in enumerate(poles, 1):
        arr.SetValue(i, gp_Pnt(float(xyz[0]), float(xyz[1]), float(xyz[2])))
    karr = TColStd_Array1OfReal(1, len(knots))
    for i, knot in enumerate(knots, 1):
        karr.SetValue(i, float(knot))
    marr = TColStd_Array1OfInteger(1, len(mults))
    for i, mult in enumerate(mults, 1):
        marr.SetValue(i, int(mult))
    return Geom_BSplineCurve(arr, karr, marr, 3, False)


def wire_from_two_splines_3d(upper, lower):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeVertex,
        BRepBuilderAPI_MakeWire)
    from OCC.Core.gp import gp_Pnt
    cache = {}

    def _v(xyz):
        key = tuple(round(float(c) / 1e-7) for c in xyz)
        if key not in cache:
            cache[key] = BRepBuilderAPI_MakeVertex(
                gp_Pnt(float(xyz[0]), float(xyz[1]), float(xyz[2]))).Vertex()
        return cache[key]

    le, te = _v(upper[0]), _v(upper[-1])
    low = [upper[0]] + list(lower[1:-1]) + [upper[-1]]
    maker = BRepBuilderAPI_MakeWire()
    for nodes, a, b in ((upper, le, te), (list(reversed(low)), te, le)):
        edge = BRepBuilderAPI_MakeEdge(bspline_geom_from_nodes_3d(nodes), a, b)
        if not edge.IsDone():
            _build_error('BRepBuilderAPI_MakeEdge failed for a 3-D open B-spline')
        maker.Add(edge.Edge())
    if not maker.IsDone():
        _build_error('BRepBuilderAPI_MakeWire failed for a two-spline loft station')
    return maker.Wire()
