"""Mesh section slicing and B-Rep surface curvature / zebra diagnostics.

Provides:
  - ``slice_mesh_stations``: slices a triangle mesh at plane stations along X/Y/Z
    into ordered polylines and fits smooth OpenCASCADE B-spline curves/wires.
  - ``surface_curvature_diagnostics``: evaluates Gaussian, Mean, min/max principal
    curvatures, surface normals, and zebra reflection stripe values on a ``TopoDS_Face``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Iterable, Sequence

import numpy as np


_AXIS_MAP = {"X": 0, "Y": 1, "Z": 2}


@dataclass
class StationSlice:
    """Result of slicing a triangle mesh at a single plane station."""

    station: float
    axis: str
    polylines: list[np.ndarray] = field(default_factory=list)
    curves: list[object] = field(default_factory=list)
    wires: list[object] = field(default_factory=list)


@dataclass
class CurvatureDiagnostics:
    """UV-grid curvature, normal, and zebra-stripe diagnostics for a B-Rep face."""

    points: np.ndarray
    normals: np.ndarray
    gaussian: np.ndarray
    mean: np.ndarray
    k_min: np.ndarray
    k_max: np.ndarray
    zebra: np.ndarray
    u_bounds: tuple[float, float]
    v_bounds: tuple[float, float]

    @property
    def max_abs_gaussian(self) -> float:
        return float(np.max(np.abs(self.gaussian)))

    @property
    def max_abs_mean(self) -> float:
        return float(np.max(np.abs(self.mean)))

    @property
    def is_planar(self) -> bool:
        return self.max_abs_gaussian < 1e-6 and self.max_abs_mean < 1e-6


def _require_occ() -> None:
    try:
        import OCC.Core.BRepLProp  # noqa: F401
        import OCC.Core.GeomAPI  # noqa: F401
    except ImportError as exc:
        raise ImportError("pythonocc-core is required for surface_diagnostics") from exc


def _extract_plane_segments(
    verts: np.ndarray,
    tris: np.ndarray,
    axis_idx: int,
    station: float,
    eps: float = 1e-9,
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Intersect all triangles with ``coord[axis_idx] == station``."""
    d = verts[:, axis_idx] - station
    segments: list[tuple[np.ndarray, np.ndarray]] = []

    for i0, i1, i2 in tris:
        ds = (float(d[i0]), float(d[i1]), float(d[i2]))
        pts_v = (verts[i0], verts[i1], verts[i2])

        # Skip triangles strictly on one side of the plane
        if (ds[0] > eps and ds[1] > eps and ds[2] > eps) or (
            ds[0] < -eps and ds[1] < -eps and ds[2] < -eps
        ):
            continue

        on_plane = [k for k in range(3) if abs(ds[k]) <= eps]
        if len(on_plane) == 3:
            # Coplanar triangle: skip to avoid interior duplicate edges
            continue
        if len(on_plane) == 2:
            # Emit edge only if third vertex is strictly positive (avoids double-counting)
            other = [k for k in range(3) if k not in on_plane][0]
            if ds[other] > eps:
                p_a = pts_v[on_plane[0]].copy()
                p_b = pts_v[on_plane[1]].copy()
                p_a[axis_idx] = station
                p_b[axis_idx] = station
                if np.linalg.norm(p_b - p_a) > eps:
                    segments.append((p_a, p_b))
            continue

        hit_pts: list[np.ndarray] = []
        if len(on_plane) == 1:
            k_on = on_plane[0]
            k_a, k_b = (k_on + 1) % 3, (k_on + 2) % 3
            if ds[k_a] * ds[k_b] < -eps * eps:
                p_on = pts_v[k_on].copy()
                p_on[axis_idx] = station
                t = ds[k_a] / (ds[k_a] - ds[k_b])
                p_cross = pts_v[k_a] + t * (pts_v[k_b] - pts_v[k_a])
                p_cross[axis_idx] = station
                hit_pts = [p_on, p_cross]
        else:
            for a, b in ((0, 1), (1, 2), (2, 0)):
                if ds[a] * ds[b] < 0.0:
                    t = ds[a] / (ds[a] - ds[b])
                    p = pts_v[a] + t * (pts_v[b] - pts_v[a])
                    p[axis_idx] = station
                    hit_pts.append(p)

        if len(hit_pts) == 2 and np.linalg.norm(hit_pts[1] - hit_pts[0]) > eps:
            segments.append((hit_pts[0], hit_pts[1]))

    return segments


def _chain_segments(
    segments: list[tuple[np.ndarray, np.ndarray]],
    merge_tol: float,
) -> list[np.ndarray]:
    """Chain unordered 3D line segments into ordered polylines."""
    if not segments:
        return []

    unused = list(range(len(segments)))
    polylines: list[np.ndarray] = []

    while unused:
        seed = unused.pop(0)
        p0, p1 = segments[seed]
        chain = [p0, p1]

        # Grow forward from chain[-1] and backward from chain[0]
        changed = True
        while changed and unused:
            changed = False
            best_idx = -1
            best_pos = -1
            best_dist = merge_tol
            attach_front = False
            matched_a = True

            head = chain[0]
            tail = chain[-1]
            for pos, seg_idx in enumerate(unused):
                a, b = segments[seg_idx]
                for end_pt, is_front in ((tail, False), (head, True)):
                    da = float(np.linalg.norm(a - end_pt))
                    if da <= best_dist:
                        best_dist = da
                        best_idx = seg_idx
                        best_pos = pos
                        attach_front = is_front
                        matched_a = True
                    db = float(np.linalg.norm(b - end_pt))
                    if db <= best_dist:
                        best_dist = db
                        best_idx = seg_idx
                        best_pos = pos
                        attach_front = is_front
                        matched_a = False

            if best_idx >= 0:
                unused.pop(best_pos)
                a, b = segments[best_idx]
                pt_new = b if matched_a else a
                if attach_front:
                    chain.insert(0, pt_new)
                else:
                    chain.append(pt_new)
                changed = True

        # Deduplicate consecutive near-identical points
        cleaned = [chain[0]]
        for pt in chain[1:]:
            if float(np.linalg.norm(pt - cleaned[-1])) > merge_tol * 0.1:
                cleaned.append(pt)
        if len(cleaned) >= 2:
            polylines.append(np.asarray(cleaned, dtype=float))

    return polylines


def _is_collinear_polyline(poly: np.ndarray, tol: float = 1e-6) -> bool:
    """True when every point lies on the first non-degenerate span."""
    if len(poly) < 3:
        return True
    origin = poly[0]
    direction = None
    for p in poly[1:]:
        v = p - origin
        n = float(np.linalg.norm(v))
        if n > tol:
            direction = v / n
            break
    if direction is None:
        return True
    for p in poly[1:]:
        v = p - origin
        if float(np.linalg.norm(np.cross(v, direction))) > tol:
            return False
    return True


def _fit_polyline_occ(
    poly: np.ndarray,
    fit_bspline: bool,
    deg_min: int,
    deg_max: int,
    continuity,
    bspline_tol: float,
    merge_tol: float,
) -> tuple[object | None, object | None]:
    """Fit an OCC B-spline curve and build a TopoDS_Wire from an ordered polyline."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
    from OCC.Core.GeomAPI import GeomAPI_PointsToBSpline
    from OCC.Core.GeomAbs import GeomAbs_C2
    from OCC.Core.TColgp import TColgp_Array1OfPnt
    from OCC.Core.gp import gp_Pnt

    try:
        from OCC.Core.StdFail import StdFail_NotDone
    except ImportError:
        StdFail_NotDone = RuntimeError

    if len(poly) < 2:
        return None, None

    cont = continuity if continuity is not None else GeomAbs_C2
    is_closed = len(poly) >= 4 and float(np.linalg.norm(poly[0] - poly[-1])) <= merge_tol

    if fit_bspline and len(poly) >= 3 and not _is_collinear_polyline(poly):
        pts_for_fit = poly.copy()
        if is_closed:
            pts_for_fit[-1] = pts_for_fit[0]
        arr = TColgp_Array1OfPnt(1, len(pts_for_fit))
        for idx, p in enumerate(pts_for_fit, start=1):
            arr.SetValue(idx, gp_Pnt(float(p[0]), float(p[1]), float(p[2])))
        try:
            builder = GeomAPI_PointsToBSpline(
                arr,
                min(deg_min, len(pts_for_fit) - 1),
                min(deg_max, len(pts_for_fit) - 1),
                cont,
                bspline_tol,
            )
            if builder.IsDone():
                curve = builder.Curve()
                edge = BRepBuilderAPI_MakeEdge(curve).Edge()
                wire_maker = BRepBuilderAPI_MakeWire(edge)
                if wire_maker.IsDone():
                    return curve, wire_maker.Wire()
        except (RuntimeError, StdFail_NotDone):
            pass

    # Linear fallback for 2-point segments or degenerate/collinear chains
    wire_maker = BRepBuilderAPI_MakeWire()
    for i in range(len(poly) - 1):
        p_a = gp_Pnt(float(poly[i][0]), float(poly[i][1]), float(poly[i][2]))
        p_b = gp_Pnt(float(poly[i + 1][0]), float(poly[i + 1][1]), float(poly[i + 1][2]))
        if p_a.Distance(p_b) > 1e-7:
            wire_maker.Add(BRepBuilderAPI_MakeEdge(p_a, p_b).Edge())
    if wire_maker.IsDone():
        return None, wire_maker.Wire()
    return None, None


def slice_mesh_stations(
    vertices: Sequence[Sequence[float]] | np.ndarray,
    faces: Sequence[Sequence[int]] | np.ndarray,
    axis: str = "X",
    stations: Iterable[float] = (0.0,),
    *,
    merge_tol: float = 1e-3,
    fit_bspline: bool = True,
    deg_min: int = 2,
    deg_max: int = 5,
    continuity=None,
    bspline_tol: float = 1e-2,
) -> dict[float, StationSlice]:
    """Slice a triangle mesh at plane stations and fit OCC B-spline curves/wires.

    Parameters
    ----------
    vertices:
        ``(N, 3)`` array-like of vertex coordinates.
    faces:
        ``(M, 3)`` array-like of integer triangle vertex indices.
    axis:
        Slicing normal axis: ``"X"``, ``"Y"``, or ``"Z"`` (case-insensitive).
    stations:
        Iterable of scalar station positions along ``axis``.
    merge_tol:
        Endpoint snapping tolerance when chaining triangle intersection segments.
    fit_bspline:
        When True, fit smooth ``Geom_BSplineCurve`` via ``GeomAPI_PointsToBSpline``.
    """
    _require_occ()

    axis_key = str(axis).strip().upper()
    if axis_key not in _AXIS_MAP:
        raise ValueError(f"axis must be 'X', 'Y', or 'Z', got {axis!r}")
    axis_idx = _AXIS_MAP[axis_key]

    verts = np.asarray(vertices, dtype=float)
    tris = np.asarray(faces, dtype=int)
    if verts.ndim != 2 or verts.shape[1] != 3:
        raise ValueError(f"vertices must have shape (N, 3), got {verts.shape}")
    if tris.ndim != 2 or tris.shape[1] != 3:
        raise ValueError(f"faces must have shape (M, 3), got {tris.shape}")

    results: dict[float, StationSlice] = {}
    for s in stations:
        st = float(s)
        segs = _extract_plane_segments(verts, tris, axis_idx, st)
        polys = _chain_segments(segs, merge_tol=merge_tol)
        curves: list[object] = []
        wires: list[object] = []
        for poly in polys:
            curve, wire = _fit_polyline_occ(
                poly,
                fit_bspline=fit_bspline,
                deg_min=deg_min,
                deg_max=deg_max,
                continuity=continuity,
                bspline_tol=bspline_tol,
                merge_tol=merge_tol,
            )
            if curve is not None:
                curves.append(curve)
            if wire is not None:
                wires.append(wire)
        results[st] = StationSlice(
            station=st,
            axis=axis_key,
            polylines=polys,
            curves=curves,
            wires=wires,
        )
    return results


def _as_face(shape_or_face):
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import TopoDS_Face, topods

    if isinstance(shape_or_face, TopoDS_Face):
        return shape_or_face
    exp = TopExp_Explorer(shape_or_face, TopAbs_FACE)
    if exp.More():
        return topods.Face(exp.Current())
    raise ValueError("Input shape contains no TopoDS_Face")


def surface_curvature_diagnostics(
    face,
    nu: int = 20,
    nv: int = 20,
    *,
    light_dir: tuple[float, float, float] = (0.0, 0.0, 1.0),
    stripe_freq: float = 8.0,
) -> CurvatureDiagnostics:
    """Evaluate curvature, normals, and zebra reflection stripes on a B-Rep face.

    Uses ``BRepLProp_SLProps`` on a ``(nu, nv)`` UV parameter grid.
    """
    _require_occ()
    if nu < 2 or nv < 2:
        raise ValueError("nu and nv must each be >= 2")

    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepLProp import BRepLProp_SLProps
    from OCC.Core.BRepTools import breptools
    from OCC.Core.TopAbs import TopAbs_REVERSED

    occ_face = _as_face(face)
    umin, umax, vmin, vmax = breptools.UVBounds(occ_face)
    surf = BRepAdaptor_Surface(occ_face, True)
    props = BRepLProp_SLProps(surf, 2, 1e-6)
    orient_sign = -1.0 if occ_face.Orientation() == TopAbs_REVERSED else 1.0

    l_vec = np.asarray(light_dir, dtype=float)
    l_norm = float(np.linalg.norm(l_vec))
    if l_norm <= 1e-12:
        raise ValueError("light_dir must be non-zero")
    l_vec /= l_norm

    us = np.linspace(umin, umax, nu)
    vs = np.linspace(vmin, vmax, nv)

    points = np.zeros((nu, nv, 3), dtype=float)
    normals = np.zeros((nu, nv, 3), dtype=float)
    gaussian = np.zeros((nu, nv), dtype=float)
    mean = np.zeros((nu, nv), dtype=float)
    k_min = np.zeros((nu, nv), dtype=float)
    k_max = np.zeros((nu, nv), dtype=float)
    zebra = np.zeros((nu, nv), dtype=float)

    for i, u in enumerate(us):
        for j, v in enumerate(vs):
            props.SetParameters(float(u), float(v))
            p = props.Value()
            points[i, j] = (p.X(), p.Y(), p.Z())

            if props.IsNormalDefined():
                n = props.Normal()
                nv_arr = np.array([n.X(), n.Y(), n.Z()], dtype=float) * orient_sign
                n_len = float(np.linalg.norm(nv_arr))
                if n_len > 1e-12:
                    nv_arr /= n_len
                normals[i, j] = nv_arr

                # Reflected ray R = 2*(N·L)*N - L (view along L); zebra stripes from R·L
                ndotl = float(np.dot(nv_arr, l_vec))
                refl = 2.0 * ndotl * nv_arr - l_vec
                r_proj = float(np.clip(np.dot(refl, l_vec), -1.0, 1.0))
                zebra[i, j] = 0.5 * (1.0 + math.cos(math.pi * stripe_freq * r_proj))

            if props.IsCurvatureDefined():
                k1 = float(props.MinCurvature()) * orient_sign
                k2 = float(props.MaxCurvature()) * orient_sign
                if k1 > k2:
                    k1, k2 = k2, k1
                k_min[i, j] = k1
                k_max[i, j] = k2
                gaussian[i, j] = float(props.GaussianCurvature())
                mean[i, j] = float(props.MeanCurvature()) * orient_sign

    return CurvatureDiagnostics(
        points=points,
        normals=normals,
        gaussian=gaussian,
        mean=mean,
        k_min=k_min,
        k_max=k_max,
        zebra=zebra,
        u_bounds=(float(umin), float(umax)),
        v_bounds=(float(vmin), float(vmax)),
    )
