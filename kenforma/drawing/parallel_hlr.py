"""Parallel Multi-View HLR Scheduler & Fast Mesh-Silhouette Draft Projector.

Pure-Python + NumPy drawing projection accelerator providing:
- Fast vectorized mesh-silhouette, boundary, and sharp-crease edge extraction
  and 2D orthographic projection (no OCC required for interactive draft views).
- Deterministic multi-view parallel HLR scheduler using ``ThreadPoolExecutor``
  with cooperative cancellation and per-view statistics.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import math
import threading
from typing import Callable, Dict, List, Optional, Sequence, Tuple
import numpy as np


class HlrCancelledError(RuntimeError):
    """Raised when a parallel multi-view HLR batch is cancelled."""


@dataclass(frozen=True)
class ProjectionViewSpec:
    name: str
    direction: Tuple[float, float, float]
    up_hint: Tuple[float, float, float] = (0.0, 0.0, 1.0)
    crease_angle_deg: float = 30.0
    include_hidden_creases: bool = False


@dataclass(frozen=True)
class ProjectedEdge2D:
    x1: float
    y1: float
    x2: float
    y2: float
    kind: str  # "silhouette" | "crease" | "boundary"
    visible: bool


@dataclass(frozen=True)
class DraftViewResult:
    view_name: str
    edges: Tuple[ProjectedEdge2D, ...]
    silhouette_count: int
    crease_count: int
    boundary_count: int
    bbox_2d: Tuple[float, float, float, float]  # (min_u, min_v, max_u, max_v)


@dataclass(frozen=True)
class ParallelHlrBatchResult:
    views: Tuple[DraftViewResult, ...]
    total_edges: int
    worker_count: int


def _camera_basis(
    direction: Tuple[float, float, float],
    up_hint: Tuple[float, float, float],
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    d = np.asarray(direction, dtype=np.float64)
    norm_d = float(np.linalg.norm(d))
    if norm_d <= 1e-12:
        raise ValueError("View direction must be non-zero")
    view_dir = d / norm_d

    up = np.asarray(up_hint, dtype=np.float64)
    if float(np.linalg.norm(up)) <= 1e-12 or abs(float(np.dot(view_dir, up / np.linalg.norm(up)))) > 0.999:
        up = np.array([0.0, 1.0, 0.0], dtype=np.float64) if abs(view_dir[1]) < 0.9 else np.array([1.0, 0.0, 0.0], dtype=np.float64)
    u = np.cross(up, view_dir)
    u = u / max(float(np.linalg.norm(u)), 1e-12)
    v = np.cross(view_dir, u)
    v = v / max(float(np.linalg.norm(v)), 1e-12)
    return u, v, view_dir


def project_mesh_draft_view(
    vertices: np.ndarray,
    triangles: np.ndarray,
    view: ProjectionViewSpec,
) -> DraftViewResult:
    """Extract silhouette, crease & boundary edges from a triangle mesh and project to 2D."""
    verts = np.asarray(vertices, dtype=np.float64)
    tris = np.asarray(triangles, dtype=np.int32)
    if verts.ndim != 2 or verts.shape[1] != 3:
        raise ValueError(f"vertices must have shape (V, 3), got {verts.shape}")
    if tris.ndim != 2 or tris.shape[1] != 3:
        raise ValueError(f"triangles must have shape (T, 3), got {tris.shape}")
    if tris.shape[0] == 0:
        return DraftViewResult(view.name, (), 0, 0, 0, (0.0, 0.0, 0.0, 0.0))

    u_axis, v_axis, view_dir = _camera_basis(view.direction, view.up_hint)
    v0 = verts[tris[:, 0]]
    v1 = verts[tris[:, 1]]
    v2 = verts[tris[:, 2]]
    raw_n = np.cross(v1 - v0, v2 - v0)
    norms = np.linalg.norm(raw_n, axis=1, keepdims=True)
    face_n = np.where(norms > 1e-12, raw_n / np.where(norms > 1e-12, norms, 1.0), 0.0)
    front_facing = (face_n @ view_dir) > 1e-9

    # Build undirected edge -> incident triangle indices map
    edge_faces: Dict[Tuple[int, int], List[int]] = {}
    for t_idx in range(tris.shape[0]):
        a, b, c = int(tris[t_idx, 0]), int(tris[t_idx, 1]), int(tris[t_idx, 2])
        for p, q in ((a, b), (b, c), (c, a)):
            key = (p, q) if p < q else (q, p)
            edge_faces.setdefault(key, []).append(t_idx)

    # Project all vertices once into 2D camera plane
    uv = np.column_stack((verts @ u_axis, verts @ v_axis))
    cos_crease = math.cos(math.radians(view.crease_angle_deg))

    edges: List[ProjectedEdge2D] = []
    sil_cnt = 0
    crease_cnt = 0
    bnd_cnt = 0

    for (p, q), inc in edge_faces.items():
        if len(inc) == 1:
            vis = bool(front_facing[inc[0]])
            if not vis and not view.include_hidden_creases:
                continue
            kind = "boundary"
            bnd_cnt += 1
        else:
            f0, f1 = inc[0], inc[1]
            ff0, ff1 = bool(front_facing[f0]), bool(front_facing[f1])
            if ff0 != ff1:
                kind = "silhouette"
                vis = True
                sil_cnt += 1
            else:
                dot_n = float(np.dot(face_n[f0], face_n[f1]))
                if dot_n < cos_crease:
                    vis = ff0
                    if not vis and not view.include_hidden_creases:
                        continue
                    kind = "crease"
                    crease_cnt += 1
                else:
                    continue

        x1, y1 = float(uv[p, 0]), float(uv[p, 1])
        x2, y2 = float(uv[q, 0]), float(uv[q, 1])
        if math.hypot(x2 - x1, y2 - y1) <= 1e-9:
            continue
        edges.append(ProjectedEdge2D(x1, y1, x2, y2, kind, vis))

    if edges:
        xs = [e.x1 for e in edges] + [e.x2 for e in edges]
        ys = [e.y1 for e in edges] + [e.y2 for e in edges]
        bbox = (min(xs), min(ys), max(xs), max(ys))
    else:
        bbox = (0.0, 0.0, 0.0, 0.0)

    return DraftViewResult(view.name, tuple(edges), sil_cnt, crease_cnt, bnd_cnt, bbox)


def project_views_parallel(
    views: Sequence[ProjectionViewSpec],
    projector: Callable[[ProjectionViewSpec], DraftViewResult],
    *,
    max_workers: Optional[int] = None,
    cancel_event: Optional[threading.Event] = None,
) -> ParallelHlrBatchResult:
    """Execute multiple HLR/draft view projections in parallel with deterministic ordering."""
    if not views:
        return ParallelHlrBatchResult((), 0, 1)
    if cancel_event is not None and cancel_event.is_set():
        raise HlrCancelledError("Parallel HLR batch cancelled before start")

    workers = max(1, min(len(views), int(max_workers or len(views))))

    def _run_one(spec: ProjectionViewSpec) -> DraftViewResult:
        if cancel_event is not None and cancel_event.is_set():
            raise HlrCancelledError(f"Cancelled before projecting view {spec.name!r}")
        res = projector(spec)
        if cancel_event is not None and cancel_event.is_set():
            raise HlrCancelledError(f"Cancelled after projecting view {spec.name!r}")
        return res

    if workers == 1:
        ordered = tuple(_run_one(v) for v in views)
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(_run_one, v) for v in views]
            ordered = tuple(f.result() for f in futures)

    total_edges = sum(len(r.edges) for r in ordered)
    return ParallelHlrBatchResult(ordered, total_edges, workers)


def project_occ_views_parallel(
    shape: object,
    views: Sequence[ProjectionViewSpec],
    *,
    deflection: float = 0.05,
    include_hidden: bool = True,
    cancel_event: Optional[threading.Event] = None,
    lib_path: object = None,
) -> ParallelHlrBatchResult:
    """Project an OCCT ``TopoDS_Shape`` across multiple views using native C++20/OpenMP HLR.

    Automatically dispatches to ``kenforma._native.occ_hlr.occ_hlr_project_views``
    (C++20/OpenMP ``HLRBRep_Algo``) with 100% PythonOCC fallback when native is
    disabled or unavailable. Zero eager OCC imports at module load.
    """
    if not views:
        return ParallelHlrBatchResult((), 0, 1)
    if cancel_event is not None and cancel_event.is_set():
        raise HlrCancelledError("Parallel OCC HLR batch cancelled before start")

    from kenforma._native.occ_hlr import occ_hlr_project_views

    raw_views = occ_hlr_project_views(
        shape,
        views,
        deflection=deflection,
        include_hidden=include_hidden,
        lib_path=lib_path,  # type: ignore[arg-type]
    )
    if cancel_event is not None and cancel_event.is_set():
        raise HlrCancelledError("Parallel OCC HLR batch cancelled after projection")

    ordered: List[DraftViewResult] = []
    for spec, raw in zip(views, raw_views):
        edges: List[ProjectedEdge2D] = []
        sil_cnt = 0
        crease_cnt = 0
        bnd_cnt = 0
        for pl in raw.get("polylines", ()):
            cat = str(pl.get("category", "visible_sharp"))
            vis = bool(pl.get("visible", True))
            if not vis and not include_hidden:
                continue
            if "outline" in cat:
                kind = "silhouette"
            elif "smooth" in cat:
                kind = "boundary"
            else:
                kind = "crease"
            pts = pl.get("points", ())
            for k in range(len(pts) - 1):
                x1, y1 = float(pts[k][0]), float(pts[k][1])
                x2, y2 = float(pts[k + 1][0]), float(pts[k + 1][1])
                if math.hypot(x2 - x1, y2 - y1) <= 1e-9:
                    continue
                edges.append(ProjectedEdge2D(x1, y1, x2, y2, kind, vis))
                if kind == "silhouette":
                    sil_cnt += 1
                elif kind == "boundary":
                    bnd_cnt += 1
                else:
                    crease_cnt += 1
        bbox_raw = raw.get("bbox_2d", (0.0, 0.0, 0.0, 0.0))
        bbox = (
            float(bbox_raw[0]),
            float(bbox_raw[1]),
            float(bbox_raw[2]),
            float(bbox_raw[3]),
        )
        ordered.append(
            DraftViewResult(spec.name, tuple(edges), sil_cnt, crease_cnt, bnd_cnt, bbox)
        )

    total_edges = sum(len(r.edges) for r in ordered)
    return ParallelHlrBatchResult(tuple(ordered), total_edges, max(1, len(views)))
