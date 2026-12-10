"""Deterministic triangle-mesh repair pipeline (OBJ/PLY/STL mesh arrays).

Performs spatial-grid vertex welding, degenerate & duplicate face removal,
non-manifold edge auditing, naked-boundary hole filling, and BFS winding
unification with outward signed-volume orientation.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import deque
from dataclasses import dataclass
from typing import Sequence

Vec3 = tuple[float, float, float]
Tri = tuple[int, int, int]


@dataclass(frozen=True)
class MeshRepairReport:
    """Repaired triangle mesh and topological audit metrics."""

    vertices: tuple[Vec3, ...]
    triangles: tuple[Tri, ...]
    initial_vertex_count: int
    initial_triangle_count: int
    welded_vertex_count: int
    removed_degenerate_count: int
    holes_filled: int
    non_manifold_edge_count: int
    naked_edge_count: int
    is_watertight: bool
    signed_volume_mm3: float
    sha256: str


def _tri_area(p0: Vec3, p1: Vec3, p2: Vec3) -> float:
    e1 = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
    e2 = (p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2])
    cx = e1[1] * e2[2] - e1[2] * e2[1]
    cy = e1[2] * e2[0] - e1[0] * e2[2]
    cz = e1[0] * e2[1] - e1[1] * e2[0]
    return 0.5 * math.sqrt(cx * cx + cy * cy + cz * cz)


def _signed_volume(verts: Sequence[Vec3], tris: Sequence[Tri]) -> float:
    vol = 0.0
    for a, b, c in tris:
        p0, p1, p2 = verts[a], verts[b], verts[c]
        cx = p1[1] * p2[2] - p1[2] * p2[1]
        cy = p1[2] * p2[0] - p1[0] * p2[2]
        cz = p1[0] * p2[1] - p1[1] * p2[0]
        vol += (p0[0] * cx + p0[1] * cy + p0[2] * cz) / 6.0
    return vol


def _weld_vertices(
    vertices: Sequence[Vec3],
    triangles: Sequence[Tri],
    tol: float,
) -> tuple[list[Vec3], list[Tri], int]:
    cell_map: dict[tuple[int, int, int], int] = {}
    new_verts: list[Vec3] = []
    old_to_new: list[int] = []
    inv_tol = 1.0 / max(tol, 1e-9)
    for v in vertices:
        key = (int(round(v[0] * inv_tol)), int(round(v[1] * inv_tol)), int(round(v[2] * inv_tol)))
        existing = cell_map.get(key)
        if existing is None:
            idx = len(new_verts)
            cell_map[key] = idx
            new_verts.append((float(v[0]), float(v[1]), float(v[2])))
            old_to_new.append(idx)
        else:
            old_to_new.append(existing)
    welded_cnt = len(vertices) - len(new_verts)
    remapped = [(old_to_new[a], old_to_new[b], old_to_new[c]) for a, b, c in triangles]
    return new_verts, remapped, welded_cnt


def _clean_triangles(
    verts: Sequence[Vec3],
    tris: Sequence[Tri],
    area_tol: float,
) -> tuple[list[Tri], int]:
    cleaned: list[Tri] = []
    seen_sets: set[tuple[int, int, int]] = set()
    removed = 0
    for a, b, c in tris:
        if a == b or b == c or c == a:
            removed += 1
            continue
        if _tri_area(verts[a], verts[b], verts[c]) <= area_tol:
            removed += 1
            continue
        key = tuple(sorted((a, b, c)))
        if key in seen_sets:
            removed += 1
            continue
        seen_sets.add(key)
        cleaned.append((a, b, c))
    return cleaned, removed


def _unify_winding(verts: Sequence[Vec3], tris: list[Tri]) -> list[Tri]:
    """BFS winding unification across manifold shared edges + outward volume check."""
    if not tris:
        return tris
    edge_to_tris: dict[tuple[int, int], list[int]] = {}
    for ti, (a, b, c) in enumerate(tris):
        for u, v in ((a, b), (b, c), (c, a)):
            ek = (u, v) if u < v else (v, u)
            edge_to_tris.setdefault(ek, []).append(ti)

    oriented = list(tris)
    visited = [False] * len(tris)
    for seed in range(len(tris)):
        if visited[seed]:
            continue
        visited[seed] = True
        q: deque[int] = deque([seed])
        while q:
            cur = q.popleft()
            a, b, c = oriented[cur]
            cur_edges = ((a, b), (b, c), (c, a))
            for u, v in cur_edges:
                ek = (u, v) if u < v else (v, u)
                nbrs = edge_to_tris.get(ek, [])
                if len(nbrs) != 2:
                    continue
                nxt = nbrs[1] if nbrs[0] == cur else nbrs[0]
                if visited[nxt]:
                    continue
                na, nb, nc = oriented[nxt]
                nxt_edges = ((na, nb), (nb, nc), (nc, na))
                # Consistent winding requires nxt to traverse (v, u), not (u, v)
                if (u, v) in nxt_edges:
                    oriented[nxt] = (na, nc, nb)
                visited[nxt] = True
                q.append(nxt)

    if _signed_volume(verts, oriented) < 0.0:
        oriented = [(a, c, b) for a, b, c in oriented]
    return oriented


def _fill_boundary_holes(
    verts: list[Vec3],
    tris: list[Tri],
    max_hole_edges: int = 16,
) -> tuple[list[Tri], int]:
    """Extract naked boundary loops and fill small holes via centroid fan."""
    directed: dict[tuple[int, int], int] = {}
    for a, b, c in tris:
        for u, v in ((a, b), (b, c), (c, a)):
            directed[(u, v)] = directed.get((u, v), 0) + 1

    # Naked half-edge (u, v) has no opposite (v, u); hole boundary runs in reverse (v -> u)
    next_map: dict[int, int] = {}
    for (u, v), cnt in directed.items():
        if cnt == 1 and directed.get((v, u), 0) == 0:
            next_map[v] = u

    visited_v: set[int] = set()
    holes_filled = 0
    out_tris = list(tris)

    for start in sorted(next_map.keys()):
        if start in visited_v:
            continue
        loop: list[int] = []
        cur = start
        while cur not in visited_v and cur in next_map and len(loop) <= max_hole_edges + 1:
            visited_v.add(cur)
            loop.append(cur)
            cur = next_map[cur]
        if cur == start and 3 <= len(loop) <= max_hole_edges:
            if len(loop) == 3:
                out_tris.append((loop[0], loop[1], loop[2]))
            else:
                cx = sum(verts[i][0] for i in loop) / len(loop)
                cy = sum(verts[i][1] for i in loop) / len(loop)
                cz = sum(verts[i][2] for i in loop) / len(loop)
                c_idx = len(verts)
                verts.append((cx, cy, cz))
                for k in range(len(loop)):
                    out_tris.append((loop[k], loop[(k + 1) % len(loop)], c_idx))
            holes_filled += 1

    return out_tris, holes_filled


def repair_triangle_mesh(
    vertices: Sequence[Vec3],
    triangles: Sequence[Tri],
    weld_tol_mm: float = 1e-4,
    area_tol_mm2: float = 1e-9,
    fill_holes: bool = True,
) -> MeshRepairReport:
    """Run the complete deterministic triangle-mesh repair pipeline."""
    if not vertices or not triangles:
        raise ValueError("vertices and triangles must be non-empty.")

    w_verts, w_tris, welded_cnt = _weld_vertices(vertices, triangles, weld_tol_mm)
    c_tris, rem_cnt = _clean_triangles(w_verts, w_tris, area_tol_mm2)
    u_tris = _unify_winding(w_verts, c_tris)

    holes_filled = 0
    if fill_holes:
        u_tris, holes_filled = _fill_boundary_holes(w_verts, u_tris)
        if holes_filled > 0:
            u_tris = _unify_winding(w_verts, u_tris)

    # Topological edge audit
    directed: dict[tuple[int, int], int] = {}
    undirected: dict[tuple[int, int], int] = {}
    for a, b, c in u_tris:
        for u, v in ((a, b), (b, c), (c, a)):
            directed[(u, v)] = directed.get((u, v), 0) + 1
            ek = (u, v) if u < v else (v, u)
            undirected[ek] = undirected.get(ek, 0) + 1

    non_manifold = sum(1 for cnt in undirected.values() if cnt > 2)
    naked = sum(1 for (u, v), cnt in directed.items() if directed.get((v, u), 0) != cnt)
    watertight = bool(u_tris) and non_manifold == 0 and naked == 0
    vol = abs(_signed_volume(w_verts, u_tris))

    payload = {
        "n_verts": len(w_verts),
        "n_tris": len(u_tris),
        "welded": welded_cnt,
        "removed": rem_cnt,
        "holes": holes_filled,
        "watertight": watertight,
        "vol": round(vol, 5),
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    return MeshRepairReport(
        vertices=tuple(w_verts),
        triangles=tuple(u_tris),
        initial_vertex_count=len(vertices),
        initial_triangle_count=len(triangles),
        welded_vertex_count=welded_cnt,
        removed_degenerate_count=rem_cnt,
        holes_filled=holes_filled,
        non_manifold_edge_count=non_manifold,
        naked_edge_count=naked,
        is_watertight=watertight,
        signed_volume_mm3=vol,
        sha256=digest,
    )
