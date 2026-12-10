"""Multi-Threaded OCC Tessellator with Watertight Vertex Welding & Normal Smoothing.

Pure-Python + NumPy mesh post-processing + multi-threaded OCC tessellation:
- Spatial-hash quantized vertex welding (collapses duplicate seam/face-boundary
  vertices within ``weld_tol_mm`` and remaps triangle indices cleanly).
- Area-weighted smooth vertex normal computation (with optional degenerate
  triangle filtering).
- Parallel per-solid/per-face OCC tessellation using ``ThreadPoolExecutor``
  with lazy OCC imports (zero OCC imports at module load).

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, List, Sequence, Tuple
import numpy as np


@dataclass(frozen=True)
class WeldedMesh:
    vertices: np.ndarray        # (V, 3) float32
    indices: np.ndarray         # (T, 3) uint32
    normals: np.ndarray         # (V, 3) float32
    original_vertex_count: int
    welded_vertex_count: int
    degenerate_removed: int

    @property
    def reduction_ratio(self) -> float:
        if self.original_vertex_count == 0:
            return 0.0
        return 1.0 - (self.welded_vertex_count / float(self.original_vertex_count))


@dataclass(frozen=True)
class ParallelTessReport:
    mesh: WeldedMesh
    n_solids: int
    n_faces: int
    worker_count: int


def weld_mesh_vertices(
    vertices: np.ndarray,
    indices: np.ndarray,
    *,
    weld_tol_mm: float = 1e-4,
) -> WeldedMesh:
    """Collapse coincident vertices via spatial quantization & remove degenerate tris."""
    if weld_tol_mm <= 0.0:
        raise ValueError("weld_tol_mm must be positive")
    v = np.asarray(vertices, dtype=np.float32)
    idx = np.asarray(indices, dtype=np.uint32)
    if v.ndim != 2 or v.shape[1] != 3:
        raise ValueError(f"vertices must have shape (V, 3), got {v.shape}")
    if idx.ndim != 2 or idx.shape[1] != 3:
        raise ValueError(f"indices must have shape (T, 3), got {idx.shape}")
    if v.shape[0] == 0 or idx.shape[0] == 0:
        empty_v = np.zeros((0, 3), dtype=np.float32)
        empty_i = np.zeros((0, 3), dtype=np.uint32)
        return WeldedMesh(empty_v, empty_i, empty_v, int(v.shape[0]), 0, 0)

    # Quantize coordinates to integer grid cells for fast vectorized unique welding
    inv_tol = 1.0 / float(weld_tol_mm)
    quant = np.round(v.astype(np.float64) * inv_tol).astype(np.int64)
    _, first_idx, inverse = np.unique(quant, axis=0, return_index=True, return_inverse=True)

    # Keep deterministic ordering by first appearance
    welded_v = v[first_idx].astype(np.float32)
    remapped = inverse[idx].astype(np.uint32)

    # Remove degenerate triangles where two vertices collapsed to the same index
    valid_tri = (remapped[:, 0] != remapped[:, 1]) & (remapped[:, 1] != remapped[:, 2]) & (remapped[:, 2] != remapped[:, 0])
    clean_idx = remapped[valid_tri]
    degen_removed = int(remapped.shape[0] - clean_idx.shape[0])
    normals = compute_smooth_vertex_normals(welded_v, clean_idx)

    return WeldedMesh(
        vertices=welded_v,
        indices=clean_idx,
        normals=normals,
        original_vertex_count=int(v.shape[0]),
        welded_vertex_count=int(welded_v.shape[0]),
        degenerate_removed=degen_removed,
    )


def compute_smooth_vertex_normals(vertices: np.ndarray, indices: np.ndarray) -> np.ndarray:
    """Compute area-weighted unit smooth vertex normals."""
    v = np.asarray(vertices, dtype=np.float64)
    idx = np.asarray(indices, dtype=np.int32)
    n_verts = v.shape[0]
    acc = np.zeros((n_verts, 3), dtype=np.float64)
    if idx.shape[0] > 0:
        v0 = v[idx[:, 0]]
        v1 = v[idx[:, 1]]
        v2 = v[idx[:, 2]]
        # Cross product magnitude is 2x triangle area -> natural area-weighting
        fn = np.cross(v1 - v0, v2 - v0)
        np.add.at(acc, idx[:, 0], fn)
        np.add.at(acc, idx[:, 1], fn)
        np.add.at(acc, idx[:, 2], fn)

    lengths = np.linalg.norm(acc, axis=1, keepdims=True)
    safe = np.where(lengths > 1e-12, lengths, 1.0)
    unit = np.where(lengths > 1e-12, acc / safe, np.array([0.0, 0.0, 1.0], dtype=np.float64))
    return unit.astype(np.float32)


def _tessellate_single_occ_shape(
    shape: Any,
    linear_deflection: float,
    angular_deflection: float,
) -> Tuple[np.ndarray, np.ndarray, int]:
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepMesh import BRepMesh_IncrementalMesh
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopLoc import TopLoc_Location
    from OCC.Core.TopoDS import topods

    BRepMesh_IncrementalMesh(shape, float(linear_deflection), False, float(angular_deflection), True)

    v_list: List[np.ndarray] = []
    i_list: List[np.ndarray] = []
    v_off = 0
    faces = 0
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = topods.Face(exp.Current())
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation(face, loc)
        if tri is not None:
            trsf = loc.Transformation()
            nn = tri.NbNodes()
            nt = tri.NbTriangles()
            fv = np.empty((nn, 3), dtype=np.float32)
            for k in range(1, nn + 1):
                p = tri.Node(k).Transformed(trsf)
                fv[k - 1, 0] = p.X()
                fv[k - 1, 1] = p.Y()
                fv[k - 1, 2] = p.Z()
            rev = face.Orientation() == TopAbs_REVERSED
            fi = np.empty((nt, 3), dtype=np.uint32)
            for t in range(1, nt + 1):
                a, b, c = tri.Triangle(t).Get()
                if rev:
                    fi[t - 1] = (v_off + a - 1, v_off + c - 1, v_off + b - 1)
                else:
                    fi[t - 1] = (v_off + a - 1, v_off + b - 1, v_off + c - 1)
            v_list.append(fv)
            i_list.append(fi)
            v_off += nn
            faces += 1
        exp.Next()

    if not v_list:
        return np.zeros((0, 3), dtype=np.float32), np.zeros((0, 3), dtype=np.uint32), 0
    return np.concatenate(v_list, axis=0), np.concatenate(i_list, axis=0), faces


def tessellate_shapes_parallel(
    shapes: Sequence[Any],
    *,
    linear_deflection: float = 0.2,
    angular_deflection: float = 0.5,
    weld_tol_mm: float = 1e-4,
    max_workers: int = 4,
) -> ParallelTessReport:
    """Tessellate multiple OCC solids in parallel, weld seam vertices & smooth normals."""
    if linear_deflection <= 0.0 or angular_deflection <= 0.0:
        raise ValueError("Deflection parameters must be positive")
    if max_workers < 1:
        raise ValueError("max_workers must be >= 1")
    if not shapes:
        empty = weld_mesh_vertices(np.zeros((0, 3), dtype=np.float32), np.zeros((0, 3), dtype=np.uint32), weld_tol_mm=weld_tol_mm)
        return ParallelTessReport(empty, 0, 0, 1)

    workers = min(int(max_workers), len(shapes))

    def _job(sh: Any) -> Tuple[np.ndarray, np.ndarray, int]:
        return _tessellate_single_occ_shape(sh, linear_deflection, angular_deflection)

    if workers == 1:
        parts = [_job(s) for s in shapes]
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            parts = list(pool.map(_job, shapes))

    v_all: List[np.ndarray] = []
    i_all: List[np.ndarray] = []
    v_off = 0
    total_faces = 0
    for fv, fi, nf in parts:
        total_faces += nf
        if fv.shape[0] == 0:
            continue
        v_all.append(fv)
        i_all.append(fi + np.uint32(v_off))
        v_off += int(fv.shape[0])

    if not v_all:
        empty = weld_mesh_vertices(np.zeros((0, 3), dtype=np.float32), np.zeros((0, 3), dtype=np.uint32), weld_tol_mm=weld_tol_mm)
        return ParallelTessReport(empty, len(shapes), total_faces, workers)

    welded = weld_mesh_vertices(np.concatenate(v_all, axis=0), np.concatenate(i_all, axis=0), weld_tol_mm=weld_tol_mm)
    return ParallelTessReport(welded, len(shapes), total_faces, workers)
