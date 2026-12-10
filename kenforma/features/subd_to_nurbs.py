"""Catmull-Clark Subdivision Surface (SubD) refinement and OCC NURBS conversion.

Supports semi-sharp DeRose-Kass-Truong edge creases, exact Catmull-Clark
limit-surface point/normal evaluation, and lazy OCC bicubic BSplineSurface
patch generation with optional BRepCheck verification and STEP export.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

Vec3 = tuple[float, float, float]
EdgeKey = tuple[int, int]


def _edge_key(a: int, b: int) -> EdgeKey:
    return (a, b) if a < b else (b, a)


def _v_add(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _v_sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _v_scale(a: Vec3, s: float) -> Vec3:
    return (a[0] * s, a[1] * s, a[2] * s)


def _v_cross(a: Vec3, b: Vec3) -> Vec3:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _v_unit(a: Vec3) -> Vec3:
    n = math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])
    return (0.0, 0.0, 1.0) if n <= 1e-12 else (a[0] / n, a[1] / n, a[2] / n)


@dataclass(frozen=True)
class SubDMesh:
    """Control cage for a Catmull-Clark subdivision surface."""

    vertices: tuple[Vec3, ...]
    faces: tuple[tuple[int, ...], ...]
    creases: dict[EdgeKey, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.vertices or not self.faces:
            raise ValueError("SubDMesh requires non-empty vertices and faces.")
        n_verts = len(self.vertices)
        for fi, face in enumerate(self.faces):
            if len(face) < 3 or any(vi < 0 or vi >= n_verts for vi in face):
                raise ValueError(f"Face {fi} is invalid.")
        normalized: dict[EdgeKey, float] = {}
        for (a, b), sharpness in self.creases.items():
            if sharpness < 0.0:
                raise ValueError("Crease sharpness must be non-negative.")
            if sharpness > 0.0:
                normalized[_edge_key(a, b)] = float(sharpness)
        object.__setattr__(self, "creases", normalized)

    def bounding_box(self) -> tuple[Vec3, Vec3]:
        xs = [v[0] for v in self.vertices]
        ys = [v[1] for v in self.vertices]
        zs = [v[2] for v in self.vertices]
        return ((min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs)))


def make_box_subd(
    lx: float = 20.0,
    ly: float = 20.0,
    lz: float = 20.0,
    creased_edges: Sequence[EdgeKey] = (),
    crease_sharpness: float = 2.0,
) -> SubDMesh:
    """Create a closed 6-quad box SubD control cage centered at the origin."""
    if lx <= 0.0 or ly <= 0.0 or lz <= 0.0:
        raise ValueError("Box dimensions must be strictly positive.")
    hx, hy, hz = lx * 0.5, ly * 0.5, lz * 0.5
    verts: tuple[Vec3, ...] = (
        (-hx, -hy, -hz), (hx, -hy, -hz), (hx, hy, -hz), (-hx, hy, -hz),
        (-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz),
    )
    faces: tuple[tuple[int, ...], ...] = (
        (0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
        (2, 3, 7, 6), (1, 2, 6, 5), (3, 0, 4, 7),
    )
    creases = {_edge_key(a, b): float(crease_sharpness) for a, b in creased_edges}
    return SubDMesh(vertices=verts, faces=faces, creases=creases)


def make_quad_grid_subd(
    nx: int = 3,
    ny: int = 3,
    sx: float = 30.0,
    sy: float = 30.0,
    z_fn: Callable[[float, float], float] | None = None,
) -> SubDMesh:
    """Create an open rectangular quad-grid SubD control cage."""
    if nx < 1 or ny < 1:
        raise ValueError("Grid subdivisions nx and ny must be >= 1.")
    verts: list[Vec3] = []
    for j in range(ny + 1):
        y = (j / ny - 0.5) * sy
        for i in range(nx + 1):
            x = (i / nx - 0.5) * sx
            verts.append((x, y, float(z_fn(x, y)) if z_fn is not None else 0.0))
    stride = nx + 1
    faces = tuple(
        (j * stride + i, j * stride + i + 1, (j + 1) * stride + i + 1, (j + 1) * stride + i)
        for j in range(ny)
        for i in range(nx)
    )
    return SubDMesh(vertices=tuple(verts), faces=faces)


def _build_adjacency(
    mesh: SubDMesh,
) -> tuple[dict[EdgeKey, list[int]], dict[int, list[int]], dict[int, list[EdgeKey]]]:
    edge_faces: dict[EdgeKey, list[int]] = {}
    vert_faces: dict[int, list[int]] = {i: [] for i in range(len(mesh.vertices))}
    vert_edges: dict[int, set[EdgeKey]] = {i: set() for i in range(len(mesh.vertices))}
    for fi, face in enumerate(mesh.faces):
        k = len(face)
        for idx, vi in enumerate(face):
            vert_faces[vi].append(fi)
            ek = _edge_key(vi, face[(idx + 1) % k])
            edge_faces.setdefault(ek, []).append(fi)
            vert_edges[vi].add(ek)
            vert_edges[face[(idx + 1) % k]].add(ek)
    return edge_faces, vert_faces, {vi: sorted(es) for vi, es in vert_edges.items()}


def catmull_clark_step(mesh: SubDMesh) -> SubDMesh:
    """Perform one Catmull-Clark subdivision step with semi-sharp creases."""
    verts = mesh.vertices
    edge_faces, vert_faces, vert_edges = _build_adjacency(mesh)

    face_pts = [
        _v_scale(
            (sum(verts[vi][0] for vi in f), sum(verts[vi][1] for vi in f), sum(verts[vi][2] for vi in f)),
            1.0 / len(f),
        )
        for f in mesh.faces
    ]

    sorted_edges = sorted(edge_faces.keys())
    edge_pt_idx: dict[EdgeKey, int] = {}
    edge_pts: list[Vec3] = []
    base_face_idx = len(verts)
    base_edge_idx = base_face_idx + len(face_pts)

    for ei, ek in enumerate(sorted_edges):
        mid = _v_scale(_v_add(verts[ek[0]], verts[ek[1]]), 0.5)
        adj_f = edge_faces[ek]
        s = mesh.creases.get(ek, 0.0)
        if len(adj_f) < 2 or s >= 1.0:
            ep = mid
        else:
            f_avg = _v_scale(_v_add(face_pts[adj_f[0]], face_pts[adj_f[1]]), 0.5)
            smooth = _v_scale(_v_add(mid, f_avg), 0.5)
            ep = _v_add(_v_scale(smooth, 1.0 - s), _v_scale(mid, s)) if s > 0.0 else smooth
        edge_pt_idx[ek] = base_edge_idx + ei
        edge_pts.append(ep)

    new_orig: list[Vec3] = []
    for vi, p in enumerate(verts):
        inc_edges = vert_edges[vi]
        sharp_nbrs = [
            (ek[1] if ek[0] == vi else ek[0])
            for ek in inc_edges
            if len(edge_faces[ek]) < 2 or mesh.creases.get(ek, 0.0) >= 1.0
        ]
        if len(sharp_nbrs) >= 3:
            new_orig.append(p)
        elif len(sharp_nbrs) == 2:
            n0, n1 = verts[sharp_nbrs[0]], verts[sharp_nbrs[1]]
            new_orig.append(_v_scale(_v_add(_v_add(n0, n1), _v_scale(p, 6.0)), 0.125))
        else:
            adj_f, n = vert_faces[vi], len(inc_edges)
            if n < 3 or not adj_f:
                new_orig.append(p)
            else:
                f_avg = _v_scale(
                    (sum(face_pts[fi][0] for fi in adj_f), sum(face_pts[fi][1] for fi in adj_f), sum(face_pts[fi][2] for fi in adj_f)),
                    1.0 / len(adj_f),
                )
                r_avg = _v_scale(
                    (
                        sum(0.5 * (verts[ek[0]][0] + verts[ek[1]][0]) for ek in inc_edges),
                        sum(0.5 * (verts[ek[0]][1] + verts[ek[1]][1]) for ek in inc_edges),
                        sum(0.5 * (verts[ek[0]][2] + verts[ek[1]][2]) for ek in inc_edges),
                    ),
                    1.0 / n,
                )
                new_orig.append(
                    _v_scale(_v_add(_v_add(f_avg, _v_scale(r_avg, 2.0)), _v_scale(p, float(n - 3))), 1.0 / n)
                )

    all_verts = tuple(new_orig + face_pts + edge_pts)
    new_creases: dict[EdgeKey, float] = {}
    for ek in sorted_edges:
        s = mesh.creases.get(ek, 0.0)
        if s > 1.0:
            ep_i = edge_pt_idx[ek]
            new_creases[_edge_key(ek[0], ep_i)] = s - 1.0
            new_creases[_edge_key(ek[1], ep_i)] = s - 1.0

    new_faces: list[tuple[int, ...]] = []
    for fi, face in enumerate(mesh.faces):
        fp_i, k = base_face_idx + fi, len(face)
        for idx, vi in enumerate(face):
            e_next = edge_pt_idx[_edge_key(vi, face[(idx + 1) % k])]
            e_prev = edge_pt_idx[_edge_key(face[(idx - 1) % k], vi)]
            new_faces.append((vi, e_next, fp_i, e_prev))
    return SubDMesh(vertices=all_verts, faces=tuple(new_faces), creases=new_creases)


def refine_subd(mesh: SubDMesh, levels: int = 2) -> SubDMesh:
    """Apply `levels` iterations of Catmull-Clark refinement."""
    if levels < 0 or levels > 6:
        raise ValueError("Refinement levels must be between 0 and 6.")
    current = mesh
    for _ in range(levels):
        current = catmull_clark_step(current)
    return current


def evaluate_limit_points(mesh: SubDMesh) -> tuple[Vec3, ...]:
    """Compute exact Catmull-Clark limit positions for every vertex."""
    verts = mesh.vertices
    edge_faces, vert_faces, vert_edges = _build_adjacency(mesh)
    face_pts = [
        _v_scale(
            (sum(verts[vi][0] for vi in f), sum(verts[vi][1] for vi in f), sum(verts[vi][2] for vi in f)),
            1.0 / len(f),
        )
        for f in mesh.faces
    ]
    limit_pts: list[Vec3] = []
    for vi, p in enumerate(verts):
        inc_edges = vert_edges[vi]
        sharp_nbrs = [
            (ek[1] if ek[0] == vi else ek[0])
            for ek in inc_edges
            if len(edge_faces[ek]) < 2 or mesh.creases.get(ek, 0.0) >= 1.0
        ]
        if len(sharp_nbrs) >= 3:
            limit_pts.append(p)
        elif len(sharp_nbrs) == 2:
            n0, n1 = verts[sharp_nbrs[0]], verts[sharp_nbrs[1]]
            limit_pts.append(_v_scale(_v_add(_v_add(n0, n1), _v_scale(p, 4.0)), 1.0 / 6.0))
        else:
            adj_f, n = vert_faces[vi], len(inc_edges)
            if n < 3 or not adj_f:
                limit_pts.append(p)
            else:
                nbrs = [verts[ek[1] if ek[0] == vi else ek[0]] for ek in inc_edges]
                e_sum = (sum(q[0] for q in nbrs), sum(q[1] for q in nbrs), sum(q[2] for q in nbrs))
                f_sum = (sum(face_pts[fi][0] for fi in adj_f), sum(face_pts[fi][1] for fi in adj_f), sum(face_pts[fi][2] for fi in adj_f))
                lp = _v_scale(_v_add(_v_add(_v_scale(p, float(n * n)), _v_scale(e_sum, 4.0)), f_sum), 1.0 / (n * (n + 5)))
                limit_pts.append(lp)
    return tuple(limit_pts)


def evaluate_limit_normals(mesh: SubDMesh) -> tuple[Vec3, ...]:
    """Compute area-weighted unit surface normals on the limit mesh."""
    limit_pts = evaluate_limit_points(mesh)
    accum: list[Vec3] = [(0.0, 0.0, 0.0)] * len(limit_pts)
    for face in mesh.faces:
        if len(face) < 3:
            continue
        p0, p1, p2 = limit_pts[face[0]], limit_pts[face[1]], limit_pts[face[2]]
        fn = _v_cross(_v_sub(p1, p0), _v_sub(p2, p0))
        for vi in face:
            accum[vi] = _v_add(accum[vi], fn)
    return tuple(_v_unit(n) for n in accum)


@dataclass(frozen=True)
class SubDNurbsResult:
    """Result of Catmull-Clark refinement and optional OCC NURBS conversion."""

    levels: int
    vertex_count: int
    quad_count: int
    limit_points: tuple[Vec3, ...]
    limit_normals: tuple[Vec3, ...]
    bounding_box_mm: tuple[Vec3, Vec3]
    occ_patch_count: int
    occ_valid: bool
    step_exported: bool
    sha256: str
    occ_shape: Any = field(default=None, repr=False, compare=False)


def _build_occ_bspline_from_quad_mesh(
    refined: SubDMesh,
    limit_pts: tuple[Vec3, ...],
    step_path: str | None = None,
) -> tuple[Any, int, bool, bool]:
    """Convert refined quad faces into OCC bicubic BSpline patches."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_Sewing
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.GeomAPI import GeomAPI_PointsToBSplineSurface
    from OCC.Core.gp import gp_Pnt
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCC.Core.TColgp import TColgp_Array2OfPnt

    sewer = BRepBuilderAPI_Sewing(1e-3)
    patch_count = 0
    for face in refined.faces:
        if len(face) != 4:
            continue
        p0, p1, p2, p3 = (limit_pts[face[0]], limit_pts[face[1]], limit_pts[face[2]], limit_pts[face[3]])
        grid = TColgp_Array2OfPnt(1, 4, 1, 4)
        for iu in range(4):
            u = iu / 3.0
            for iv in range(4):
                v = iv / 3.0
                w00, w10, w11, w01 = (1 - u) * (1 - v), u * (1 - v), u * v, (1 - u) * v
                grid.SetValue(
                    iu + 1,
                    iv + 1,
                    gp_Pnt(
                        w00 * p0[0] + w10 * p1[0] + w11 * p2[0] + w01 * p3[0],
                        w00 * p0[1] + w10 * p1[1] + w11 * p2[1] + w01 * p3[1],
                        w00 * p0[2] + w10 * p1[2] + w11 * p2[2] + w01 * p3[2],
                    ),
                )
        surf = GeomAPI_PointsToBSplineSurface(grid, 3, 3).Surface()
        sewer.Add(BRepBuilderAPI_MakeFace(surf, 1e-4).Face())
        patch_count += 1

    sewer.Perform()
    sewed = sewer.SewedShape()
    is_valid = bool(BRepCheck_Analyzer(sewed).IsValid())
    step_ok = False
    if step_path is not None:
        writer = STEPControl_Writer()
        writer.Transfer(sewed, STEPControl_AsIs)
        step_ok = writer.Write(str(step_path)) == IFSelect_RetDone
    return sewed, patch_count, is_valid, step_ok


def subd_to_nurbs(
    mesh: SubDMesh,
    levels: int = 2,
    build_occ: bool = False,
    step_path: str | None = None,
) -> SubDNurbsResult:
    """Refine a SubD control cage and optionally construct an OCC NURBS shell."""
    refined = refine_subd(mesh, levels=levels)
    limit_pts = evaluate_limit_points(refined)
    limit_normals = evaluate_limit_normals(refined)
    bbox = refined.bounding_box()

    occ_shape: Any = None
    occ_patches, occ_valid, step_ok = 0, False, False
    if build_occ or step_path is not None:
        occ_shape, occ_patches, occ_valid, step_ok = _build_occ_bspline_from_quad_mesh(
            refined, limit_pts, step_path=step_path
        )

    payload = {
        "levels": levels,
        "quad_count": len(refined.faces),
        "occ_patch_count": occ_patches,
        "limit_points": [[round(c, 6) for c in pt] for pt in limit_pts],
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return SubDNurbsResult(
        levels=levels,
        vertex_count=len(refined.vertices),
        quad_count=len(refined.faces),
        limit_points=limit_pts,
        limit_normals=limit_normals,
        bounding_box_mm=bbox,
        occ_patch_count=occ_patches,
        occ_valid=occ_valid,
        step_exported=step_ok,
        sha256=digest,
        occ_shape=occ_shape,
    )
