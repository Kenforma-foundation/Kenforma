"""Pixar OpenSubdiv / semi-sharp Creased Catmull-Clark subdivision engine.

Supports per-edge crease weights in ``[0.0, 1.0]`` (``1.0`` = infinitely sharp
press-brake crease, ``0.0`` = smooth slip-rolled surface, ``0 < c < 1`` =
semi-sharp), built-in watertight centerline symmetry mirroring
(``"XZ"``, ``"XY"``, ``"YZ"``), and limit-surface quad patch extraction.

Pure Python + NumPy — zero OCC, PyQt6, or OpenGL imports.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Mapping, Sequence

import numpy as np

_SYMMETRY_AXIS: dict[str, int] = {
    'YZ': 0,
    'XZ': 1,
    'XY': 2,
}


@dataclass(frozen=True)
class SubDQuadPatch:
    """Single quad limit patch extracted from a subdivided control cage."""

    face_index: int
    vertex_indices: tuple[int, int, int, int]
    corners: tuple[
        tuple[float, float, float],
        tuple[float, float, float],
        tuple[float, float, float],
        tuple[float, float, float],
    ]
    is_planar: bool
    planarity_err: float
    max_crease: float
    material_tag: str | None = None


@dataclass(frozen=True)
class SubDMeshResult:
    """Result of creased Catmull-Clark subdivision + quad patch extraction."""

    vertices: np.ndarray
    faces: tuple[tuple[int, ...], ...]
    edge_creases: dict[tuple[int, int], float]
    quad_patches: tuple[SubDQuadPatch, ...]
    subdivisions: int
    symmetry_plane: str | None
    is_watertight: bool
    bbox_min: tuple[float, float, float]
    bbox_max: tuple[float, float, float]
    signed_volume: float
    face_tags: dict[int, str] = field(default_factory=dict)


def _canon_edge(u: int, v: int) -> tuple[int, int]:
    return (u, v) if u < v else (v, u)


def _normalize_creases(
    edge_creases: Mapping[tuple[int, int], float] | Sequence[tuple[int, int, float]] | None,
) -> dict[tuple[int, int], float]:
    out: dict[tuple[int, int], float] = {}
    if edge_creases is None:
        return out
    if isinstance(edge_creases, Mapping):
        items = ((int(k[0]), int(k[1]), float(w)) for k, w in edge_creases.items())
    else:
        items = ((int(u), int(v), float(w)) for u, v, w in edge_creases)
    for u, v, w in items:
        if u == v:
            continue
        clamped = min(max(w, 0.0), 1.0)
        if clamped > 0.0:
            edge = _canon_edge(u, v)
            out[edge] = max(out.get(edge, 0.0), clamped)
    return out


def apply_symmetry_mirror(
    vertices: np.ndarray,
    faces: Sequence[Sequence[int]],
    edge_creases: Mapping[tuple[int, int], float],
    symmetry_plane: str | None,
    *,
    weld_tol: float = 1e-6,
    face_tags: Mapping[int, str] | None = None,
    face_tags_out: dict[int, str] | None = None,
) -> tuple[np.ndarray, list[tuple[int, ...]], dict[tuple[int, int], float]]:
    """Mirror a half-hull across ``symmetry_plane`` with welded centerline vertices."""
    verts = np.asarray(vertices, dtype=np.float64).copy()
    face_list = [tuple(int(i) for i in f) for f in faces]
    creases = dict(edge_creases)
    if symmetry_plane is None:
        if face_tags is not None and face_tags_out is not None:
            face_tags_out.update({int(k): str(v) for k, v in face_tags.items() if v is not None})
        return verts, face_list, creases

    key = str(symmetry_plane).strip().upper()
    if key not in _SYMMETRY_AXIS:
        raise ValueError(
            f"Unsupported symmetry_plane {symmetry_plane!r}; expected 'XZ', 'XY', 'YZ', or None"
        )
    axis = _SYMMETRY_AXIS[key]

    new_verts: list[np.ndarray] = [v.copy() for v in verts]
    mirror_map: list[int] = []
    on_plane = np.abs(verts[:, axis]) <= float(weld_tol)

    for idx in range(len(verts)):
        if on_plane[idx]:
            new_verts[idx][axis] = 0.0
            mirror_map.append(idx)
        else:
            mv = verts[idx].copy()
            mv[axis] = -mv[axis]
            mirror_map.append(len(new_verts))
            new_verts.append(mv)

    # Drop any face lying entirely on the symmetry plane (interior cap)
    kept_faces: list[tuple[int, ...]] = []
    mirrored_faces: list[tuple[int, ...]] = []
    kept_orig: list[int] = []
    for fi, f in enumerate(face_list):
        if all(on_plane[i] for i in f):
            continue
        kept_faces.append(f)
        kept_orig.append(fi)
        mirrored_faces.append(tuple(mirror_map[i] for i in reversed(f)))
    if face_tags is not None and face_tags_out is not None:
        n_kept = len(kept_faces)
        for new_i, orig_i in enumerate(kept_orig):
            tag = face_tags.get(orig_i)
            if tag is not None:
                face_tags_out[new_i] = str(tag)
                face_tags_out[n_kept + new_i] = str(tag)

    merged_creases: dict[tuple[int, int], float] = {}
    for (u, v), w in creases.items():
        if u < len(mirror_map) and v < len(mirror_map):
            merged_creases[_canon_edge(u, v)] = max(merged_creases.get(_canon_edge(u, v), 0.0), w)
            mu, mv = mirror_map[u], mirror_map[v]
            if mu != mv:
                me = _canon_edge(mu, mv)
                merged_creases[me] = max(merged_creases.get(me, 0.0), w)

    return np.asarray(new_verts, dtype=np.float64), kept_faces + mirrored_faces, merged_creases


def check_watertight_manifold(faces: Sequence[Sequence[int]]) -> bool:
    """Return True iff every undirected edge is shared by exactly 2 faces."""
    if not faces:
        return False
    counts: dict[tuple[int, int], int] = defaultdict(int)
    for f in faces:
        k = len(f)
        if k < 3:
            return False
        for i in range(k):
            u, v = f[i], f[(i + 1) % k]
            if u == v:
                return False
            counts[_canon_edge(u, v)] += 1
    return bool(counts) and all(c == 2 for c in counts.values())


def compute_signed_volume(vertices: np.ndarray, faces: Sequence[Sequence[int]]) -> float:
    """Compute signed volume of a closed polygon mesh via triangle fan summation."""
    vol6 = 0.0
    for f in faces:
        if len(f) < 3:
            continue
        v0 = vertices[f[0]]
        for i in range(1, len(f) - 1):
            v1 = vertices[f[i]]
            v2 = vertices[f[i + 1]]
            vol6 += float(np.dot(v0, np.cross(v1, v2)))
    return vol6 / 6.0


def _ensure_outward_winding(
    vertices: np.ndarray,
    faces: list[tuple[int, ...]],
) -> list[tuple[int, ...]]:
    if check_watertight_manifold(faces) and compute_signed_volume(vertices, faces) < 0.0:
        return [tuple(reversed(f)) for f in faces]
    return faces


def _catmull_clark_step(
    verts: np.ndarray,
    faces: Sequence[tuple[int, ...]],
    edge_creases: Mapping[tuple[int, int], float],
    face_tags: Mapping[int, str] | None = None,
) -> tuple[np.ndarray, list[tuple[int, ...]], dict[tuple[int, int], float], dict[int, str]]:
    """Run one exact DeRose-Kass-Truong / OpenSubdiv semi-sharp Catmull-Clark step."""
    n_verts = len(verts)
    n_faces = len(faces)

    # 1. Face points
    face_pts = np.zeros((n_faces, 3), dtype=np.float64)
    edge_to_faces: dict[tuple[int, int], list[int]] = defaultdict(list)
    vert_to_faces: list[list[int]] = [[] for _ in range(n_verts)]
    vert_to_edges: list[set[tuple[int, int]]] = [set() for _ in range(n_verts)]

    for fi, f in enumerate(faces):
        pts = verts[list(f)]
        face_pts[fi] = pts.mean(axis=0)
        k = len(f)
        for i in range(k):
            u, v = f[i], f[(i + 1) % k]
            e = _canon_edge(u, v)
            edge_to_faces[e].append(fi)
            vert_to_faces[u].append(fi)
            vert_to_edges[u].add(e)
            vert_to_edges[v].add(e)

    # 2. Edge points (with semi-sharp crease interpolation)
    edge_list = sorted(edge_to_faces.keys())
    edge_index: dict[tuple[int, int], int] = {}
    edge_pts = np.zeros((len(edge_list), 3), dtype=np.float64)

    for ei, e in enumerate(edge_list):
        edge_index[e] = ei
        u, v = e
        adj_f = edge_to_faces[e]
        e_sharp = 0.5 * (verts[u] + verts[v])
        s = float(edge_creases.get(e, 0.0))
        if len(adj_f) != 2 or s >= 1.0:
            edge_pts[ei] = e_sharp
        else:
            e_smooth = 0.25 * (verts[u] + verts[v] + face_pts[adj_f[0]] + face_pts[adj_f[1]])
            if s <= 0.0:
                edge_pts[ei] = e_smooth
            else:
                edge_pts[ei] = (1.0 - s) * e_smooth + s * e_sharp

    # 3. Updated original vertices (smooth, crease, corner, or semi-sharp blend)
    new_orig = np.zeros_like(verts)
    for vi in range(n_verts):
        inc_edges = vert_to_edges[vi]
        inc_faces = vert_to_faces[vi]
        n = len(inc_edges)
        if n == 0 or not inc_faces:
            new_orig[vi] = verts[vi]
            continue

        boundary_edges = [e for e in inc_edges if len(edge_to_faces[e]) < 2]
        sharp_edges = [
            e for e in inc_edges
            if float(edge_creases.get(e, 0.0)) > 0.0 or len(edge_to_faces[e]) < 2
        ]

        # Smooth Catmull-Clark position
        q_avg = face_pts[inc_faces].mean(axis=0)
        r_sum = np.zeros(3, dtype=np.float64)
        for u, v in inc_edges:
            r_sum += 0.5 * (verts[u] + verts[v])
        r_avg = r_sum / float(n)
        v_smooth = (q_avg + 2.0 * r_avg + (float(n) - 3.0) * verts[vi]) / float(n)

        if len(boundary_edges) == 2 and len(sharp_edges) == 2:
            nbrs = [u if v == vi else v for u, v in boundary_edges]
            new_orig[vi] = (verts[nbrs[0]] + 6.0 * verts[vi] + verts[nbrs[1]]) / 8.0
        elif len(boundary_edges) >= 3:
            new_orig[vi] = verts[vi]
        elif len(sharp_edges) <= 1:
            new_orig[vi] = v_smooth
        elif len(sharp_edges) == 2:
            nbrs = [u if v == vi else v for u, v in sharp_edges]
            v_crease = (verts[nbrs[0]] + 6.0 * verts[vi] + verts[nbrs[1]]) / 8.0
            weights = [
                1.0 if len(edge_to_faces[e]) < 2 else float(edge_creases.get(e, 0.0))
                for e in sharp_edges
            ]
            s_avg = 0.5 * (weights[0] + weights[1])
            new_orig[vi] = v_crease if s_avg >= 1.0 else (1.0 - s_avg) * v_smooth + s_avg * v_crease
        else:
            # 3 or more incident crease edges -> corner (or semi-sharp corner blend)
            weights = [
                1.0 if len(edge_to_faces[e]) < 2 else float(edge_creases.get(e, 0.0))
                for e in sharp_edges
            ]
            s_avg = float(sum(weights)) / float(len(weights))
            v_corner = verts[vi]
            new_orig[vi] = v_corner if s_avg >= 1.0 else (1.0 - s_avg) * v_smooth + s_avg * v_corner

    # 4. Assemble vertex buffer: [orig verts | face pts | edge pts]
    face_offset = n_verts
    edge_offset = n_verts + n_faces
    next_verts = np.vstack([new_orig, face_pts, edge_pts])

    # 5. Child quad faces, tag propagation & child edge crease propagation
    next_faces: list[tuple[int, ...]] = []
    next_tags: dict[int, str] = {}
    for fi, f in enumerate(faces):
        k = len(f)
        fp_idx = face_offset + fi
        ftag = face_tags.get(fi) if face_tags else None
        for i in range(k):
            v_cur, v_next, v_prev = f[i], f[(i + 1) % k], f[(i - 1) % k]
            e_next_idx = edge_offset + edge_index[_canon_edge(v_cur, v_next)]
            e_prev_idx = edge_offset + edge_index[_canon_edge(v_prev, v_cur)]
            if ftag is not None:
                next_tags[len(next_faces)] = ftag
            next_faces.append((v_cur, e_next_idx, fp_idx, e_prev_idx))

    next_creases: dict[tuple[int, int], float] = {}
    for e, s in edge_creases.items():
        if e not in edge_index or s <= 0.0:
            continue
        child_s = 1.0 if s >= 1.0 else max(0.0, s * 0.5)
        if child_s <= 0.0:
            continue
        u, v = e
        ep_idx = edge_offset + edge_index[e]
        next_creases[_canon_edge(u, ep_idx)] = child_s
        next_creases[_canon_edge(v, ep_idx)] = child_s

    return next_verts, next_faces, next_creases, next_tags


def extract_quad_patches(
    vertices: np.ndarray,
    faces: Sequence[tuple[int, ...]],
    edge_creases: Mapping[tuple[int, int], float],
    *,
    planarity_tol: float = 1e-6,
    face_tags: Mapping[int, str] | None = None,
) -> tuple[SubDQuadPatch, ...]:
    """Extract quad limit patches with per-patch planarity and crease metadata."""
    patches: list[SubDQuadPatch] = []
    for fi, f in enumerate(faces):
        if len(f) != 4:
            continue
        p0, p1, p2, p3 = (vertices[f[0]], vertices[f[1]], vertices[f[2]], vertices[f[3]])
        nrm = np.cross(p1 - p0, p2 - p0)
        nlen = float(np.linalg.norm(nrm))
        if nlen > 1e-12:
            perr = abs(float(np.dot(p3 - p0, nrm / nlen)))
        else:
            perr = 0.0
        max_c = max(
            float(edge_creases.get(_canon_edge(f[i], f[(i + 1) % 4]), 0.0))
            for i in range(4)
        )
        patches.append(
            SubDQuadPatch(
                face_index=fi,
                vertex_indices=(f[0], f[1], f[2], f[3]),
                corners=(
                    (float(p0[0]), float(p0[1]), float(p0[2])),
                    (float(p1[0]), float(p1[1]), float(p1[2])),
                    (float(p2[0]), float(p2[1]), float(p2[2])),
                    (float(p3[0]), float(p3[1]), float(p3[2])),
                ),
                is_planar=perr <= float(planarity_tol),
                planarity_err=perr,
                max_crease=max_c,
                material_tag=face_tags.get(fi) if face_tags else None,
            )
        )
    return tuple(patches)


def subdivide_creased_catmull_clark(
    vertices: Sequence[Sequence[float]] | np.ndarray,
    faces: Sequence[Sequence[int]],
    *,
    edge_creases: Mapping[tuple[int, int], float] | Sequence[tuple[int, int, float]] | None = None,
    face_tags: Mapping[int, str] | None = None,
    subdivisions: int = 2,
    symmetry_plane: str | None = None,
    weld_tol: float = 1e-6,
) -> SubDMeshResult:
    """Run creased Catmull-Clark subdivision with optional centerline symmetry."""
    if subdivisions < 0:
        raise ValueError(f'subdivisions must be >= 0, got {subdivisions}')
    verts = np.asarray(vertices, dtype=np.float64)
    if verts.ndim != 2 or verts.shape[1] != 3 or len(verts) < 3:
        raise ValueError('vertices must be an (N, 3) array with N >= 3')
    if not faces:
        raise ValueError('faces must be non-empty')

    creases = _normalize_creases(edge_creases)
    tags: dict[int, str] = {}
    verts, face_list, creases = apply_symmetry_mirror(
        verts, faces, creases, symmetry_plane, weld_tol=weld_tol,
        face_tags=face_tags, face_tags_out=tags,
    )
    face_list = _ensure_outward_winding(verts, face_list)

    for _ in range(int(subdivisions)):
        verts, face_list, creases, tags = _catmull_clark_step(verts, face_list, creases, tags)

    face_list = _ensure_outward_winding(verts, face_list)
    watertight = check_watertight_manifold(face_list)
    signed_vol = compute_signed_volume(verts, face_list) if watertight else 0.0
    patches = extract_quad_patches(verts, face_list, creases, face_tags=tags)
    lo, hi = verts.min(axis=0), verts.max(axis=0)

    return SubDMeshResult(
        vertices=verts, faces=tuple(face_list), edge_creases=creases,
        quad_patches=patches, subdivisions=int(subdivisions),
        symmetry_plane=symmetry_plane, is_watertight=watertight,
        bbox_min=(float(lo[0]), float(lo[1]), float(lo[2])),
        bbox_max=(float(hi[0]), float(hi[1]), float(hi[2])),
        signed_volume=signed_vol, face_tags=tags,
    )


__all__ = [
    'SubDMeshResult',
    'SubDQuadPatch',
    'apply_symmetry_mirror',
    'check_watertight_manifold',
    'compute_signed_volume',
    'extract_quad_patches',
    'subdivide_creased_catmull_clark',
]
