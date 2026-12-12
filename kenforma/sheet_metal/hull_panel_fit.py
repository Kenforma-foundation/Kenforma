"""Curve-projected hull panel splitting, manufacturable B-Rep fitting, STEP & DXF export."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any, Mapping, Sequence

import numpy as np

from kenforma.sheet_metal.hull_curvature import CurvatureField, HullMesh
from kenforma.sheet_metal.hull_panel_export import build_occ_panel_solid

__all__ = [
    'ExtractedPanel',
    'PanelFitMetrics',
    'PanelFitReport',
    'PanelSpec',
    'fit_panel_manufacturable',
    'split_hull_into_panels',
]


@dataclass(frozen=True)
class PanelSpec:
    """Cut definition for extracting a named panel from a ``MasterHull``."""

    name: str
    bounds_x: tuple[float, float] | None = None
    bounds_y: tuple[float, float] | None = None
    bounds_z: tuple[float, float] | None = None
    polygon_2d: tuple[tuple[float, float], ...] | None = None
    projection_plane: str = 'XY'  # 'XY' | 'XZ' | 'YZ'
    preferred_process: str | None = None


@dataclass
class ExtractedPanel:
    """A single split panel with trimmed perimeter, inward hem return, and fitted surface."""

    name: str
    vertices: np.ndarray  # (N, 3) trimmed vertices in mm
    faces: np.ndarray  # (M, 3) local int32 triangle indices
    hem_vertices: np.ndarray  # (H, 3) inward 90-deg weld/bolt flange points in mm
    shutline_gap_mm: float
    hem_return_mm: float
    process_class: str = 'press_brake'
    thickness_mm: float = 1.2
    max_dev_mm: float = 0.0
    rms_dev_mm: float = 0.0
    bend_count: int = 0
    draw_depth_mm: float = 0.0
    dxf_ready: bool = True
    flat_outline_2d: list[tuple[float, float]] = field(default_factory=list)
    bend_lines_2d: list[tuple[tuple[float, float], tuple[float, float]]] = field(default_factory=list)
    occ_shape: Any = None


@dataclass(frozen=True)
class PanelFitMetrics:
    """Manufacturability & deviation audit metrics for one fitted panel."""

    name: str
    process_class: str
    max_dev_mm: float
    rms_dev_mm: float
    bend_count: int
    draw_depth_mm: float
    dxf_ready: bool
    thickness_mm: float
    within_tolerance: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PanelFitReport:
    """Structured manufacturability report across all panels in a ``PanelSet``."""

    thickness_mm: float
    max_deviation_mm: float
    panels: tuple[PanelFitMetrics, ...]
    all_within_tolerance: bool
    dxf_ready_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            'thickness_mm': self.thickness_mm,
            'max_deviation_mm': self.max_deviation_mm,
            'all_within_tolerance': self.all_within_tolerance,
            'dxf_ready_count': self.dxf_ready_count,
            'panels': [p.to_dict() for p in self.panels],
        }


def _point_in_polygon_2d(pts: np.ndarray, poly: Sequence[tuple[float, float]]) -> np.ndarray:
    """Vectorized ray-casting point-in-polygon test for ``(M, 2)`` points."""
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


def _normalize_cut_specs(cut_curves: Any) -> list[PanelSpec]:
    if cut_curves is None:
        return []
    specs: list[PanelSpec] = []
    if isinstance(cut_curves, Mapping):
        for name, raw in cut_curves.items():
            if isinstance(raw, PanelSpec):
                specs.append(raw)
            elif isinstance(raw, Mapping):
                specs.append(PanelSpec(name=str(name), **dict(raw)))
            else:
                pts = tuple((float(p[0]), float(p[1])) for p in raw)
                specs.append(PanelSpec(name=str(name), polygon_2d=pts))
        return specs
    for idx, item in enumerate(cut_curves):
        if isinstance(item, PanelSpec):
            specs.append(item)
        elif isinstance(item, Mapping):
            data = dict(item)
            name = str(data.pop('name', f'panel_{idx}'))
            specs.append(PanelSpec(name=name, **data))
        else:
            pts = tuple((float(p[0]), float(p[1])) for p in item)
            specs.append(PanelSpec(name=f'panel_{idx}', polygon_2d=pts))
    return specs


def _select_faces_for_spec(centroids: np.ndarray, spec: PanelSpec) -> np.ndarray:
    mask = np.ones(centroids.shape[0], dtype=bool)
    if spec.bounds_x is not None:
        mask &= (centroids[:, 0] >= spec.bounds_x[0]) & (centroids[:, 0] <= spec.bounds_x[1])
    if spec.bounds_y is not None:
        mask &= (centroids[:, 1] >= spec.bounds_y[0]) & (centroids[:, 1] <= spec.bounds_y[1])
    if spec.bounds_z is not None:
        mask &= (centroids[:, 2] >= spec.bounds_z[0]) & (centroids[:, 2] <= spec.bounds_z[1])
    if spec.polygon_2d is not None and len(spec.polygon_2d) >= 3:
        plane = spec.projection_plane.upper()
        cols = (0, 1) if plane == 'XY' else ((0, 2) if plane == 'XZ' else (1, 2))
        mask &= _point_in_polygon_2d(centroids[:, cols], spec.polygon_2d)
    return np.where(mask)[0]


def _extract_submesh_with_trim_and_hem(
    mesh: HullMesh,
    face_indices: np.ndarray,
    *,
    name: str,
    shutline_gap_mm: float,
    hem_return_mm: float,
    initial_process: str,
) -> ExtractedPanel:
    sub_faces_global = mesh.faces[face_indices]
    used_verts, inv = np.unique(sub_faces_global.reshape(-1), return_inverse=True)
    local_verts = mesh.vertices[used_verts].copy()
    local_faces = inv.reshape(-1, 3).astype(np.int32)

    # Identify boundary edges (count == 1) for shutline trim & inward 90-deg hem flange
    edge_counts: dict[tuple[int, int], int] = {}
    for tri in local_faces:
        for a, b in ((int(tri[0]), int(tri[1])), (int(tri[1]), int(tri[2])), (int(tri[2]), int(tri[0]))):
            key = (a, b) if a < b else (b, a)
            edge_counts[key] = edge_counts.get(key, 0) + 1
    b_verts = sorted({v for (a, b), c in edge_counts.items() if c == 1 for v in (a, b)})

    centroid = np.mean(local_verts, axis=0)
    # Compute average outward panel normal via PCA smallest singular vector
    centered = local_verts - centroid
    _, _, vt = np.linalg.svd(centered, full_matrices=False)
    normal = vt[-1]
    if float(np.linalg.norm(normal)) > 1e-12:
        normal = normal / float(np.linalg.norm(normal))
    # Orient normal away from hull center so inward hem points into the vehicle
    hull_center = np.mean(mesh.vertices, axis=0)
    if float(np.dot(normal, centroid - hull_center)) < 0.0:
        normal = -normal

    # Trim boundary vertices inward along tangent plane by 0.5 * shutline_gap_mm
    half_gap = 0.5 * max(0.0, float(shutline_gap_mm))
    if half_gap > 0.0 and b_verts:
        for vi in b_verts:
            vec = centroid - local_verts[vi]
            vec = vec - float(np.dot(vec, normal)) * normal
            dist = float(np.linalg.norm(vec))
            if dist > half_gap * 2.0:
                local_verts[vi] += (vec / dist) * half_gap

    hem_pts = (
        local_verts[b_verts] - normal * max(0.0, float(hem_return_mm))
        if b_verts and hem_return_mm > 0.0
        else np.zeros((0, 3), dtype=np.float64)
    )
    return ExtractedPanel(
        name=name,
        vertices=local_verts,
        faces=local_faces,
        hem_vertices=hem_pts,
        shutline_gap_mm=float(shutline_gap_mm),
        hem_return_mm=float(hem_return_mm),
        process_class=initial_process,
    )


def split_hull_into_panels(
    mesh: HullMesh,
    curvature: CurvatureField,
    *,
    cut_curves: Any = None,
    shutline_gap_mm: float = 3.0,
    hem_return_mm: float = 8.0,
) -> list[ExtractedPanel]:
    """Split ``mesh`` into trimmed panels with inward hem flanges."""
    centroids = np.mean(mesh.vertices[mesh.faces], axis=1)
    specs = _normalize_cut_specs(cut_curves)
    panels: list[ExtractedPanel] = []

    if specs:
        for spec in specs:
            f_idx = _select_faces_for_spec(centroids, spec)
            if f_idx.size == 0:
                continue
            procs = [curvature.face_process[int(i)] for i in f_idx]
            dominant = spec.preferred_process or max(set(procs), key=procs.count)
            panels.append(
                _extract_submesh_with_trim_and_hem(
                    mesh,
                    f_idx,
                    name=spec.name,
                    shutline_gap_mm=shutline_gap_mm,
                    hem_return_mm=hem_return_mm,
                    initial_process=dominant,
                )
            )
        return panels

    # Default automatic curvature-region segmentation
    for proc in ('press_brake', 'slip_roll', 'stamp'):
        f_idx = np.array([i for i, p in enumerate(curvature.face_process) if p == proc], dtype=np.int32)
        if f_idx.size == 0:
            continue
        panels.append(
            _extract_submesh_with_trim_and_hem(
                mesh,
                f_idx,
                name=f'{proc}_region',
                shutline_gap_mm=shutline_gap_mm,
                hem_return_mm=hem_return_mm,
                initial_process=proc,
            )
        )
    return panels


def _convex_hull_2d(points: np.ndarray) -> list[tuple[float, float]]:
    """Andrew's monotone chain 2D convex hull for clean CNC DXF flat-pattern outline."""
    pts = sorted({(round(float(p[0]), 6), round(float(p[1]), 6)) for p in points})
    if len(pts) <= 2:
        return pts

    def _cross(o: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[tuple[float, float]] = []
    for p in pts:
        while len(lower) >= 2 and _cross(lower[-2], lower[-1], p) <= 0.0:
            lower.pop()
        lower.append(p)
    upper: list[tuple[float, float]] = []
    for p in reversed(pts):
        while len(upper) >= 2 and _cross(upper[-2], upper[-1], p) <= 0.0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def _fit_cylinder_profile(v_2d: np.ndarray) -> tuple[float, float, np.ndarray]:
    """Fit a circle ``(cx, cy, r)`` to 2D cross-section points via algebraic least squares."""
    x, y = v_2d[:, 0], v_2d[:, 1]
    a_mat = np.column_stack([2.0 * x, 2.0 * y, np.ones_like(x)])
    b_vec = x * x + y * y
    sol, _, _, _ = np.linalg.lstsq(a_mat, b_vec, rcond=None)
    cx, cy, c0 = float(sol[0]), float(sol[1]), float(sol[2])
    r = math.sqrt(max(cx * cx + cy * cy + c0, 1e-9))
    dists = np.sqrt((x - cx) ** 2 + (y - cy) ** 2)
    res = np.abs(dists - r)
    return float(np.max(res)), float(np.sqrt(np.mean(res * res))), np.array([cx, cy, r])


def _fit_polynomial_surface(uv: np.ndarray, w: np.ndarray) -> tuple[float, float, np.ndarray]:
    """Fit a smooth bicubic polynomial surface w(u, v) for draw-stamped B-spline audit."""
    u, v = uv[:, 0], uv[:, 1]
    su = max(float(np.std(u)), 1e-6)
    sv = max(float(np.std(v)), 1e-6)
    un, vn = u / su, v / sv
    basis = np.column_stack([
        np.ones_like(un), un, vn,
        un * un, un * vn, vn * vn,
        un ** 3, (un ** 2) * vn, un * (vn ** 2), vn ** 3,
    ])
    coef, _, _, _ = np.linalg.lstsq(basis, w, rcond=None)
    pred = basis @ coef
    err = np.abs(w - pred)
    return float(np.max(err)), float(np.sqrt(np.mean(err * err))), coef


def fit_panel_manufacturable(
    panel: ExtractedPanel,
    *,
    thickness_mm: float = 1.2,
    max_deviation_mm: float = 1.5,
    allowed_processes: Sequence[str] = ('press_brake', 'slip_roll', 'stamp'),
    build_occ: bool = False,
) -> PanelFitMetrics:
    """Fit a manufacturable surface to ``panel`` and audit deviation & DXF readiness."""
    verts = panel.vertices
    centroid = np.mean(verts, axis=0)
    centered = verts - centroid
    _, _, vt = np.linalg.svd(centered, full_matrices=False)
    u_axis, v_axis, n_axis = vt[0], vt[1], vt[2]
    proj_u = centered @ u_axis
    proj_v = centered @ v_axis
    proj_w = centered @ n_axis
    draw_depth = float(np.max(proj_w) - np.min(proj_w))

    allowed = tuple(str(p).lower() for p in allowed_processes)
    planar_max = float(np.max(np.abs(proj_w)))
    planar_rms = float(np.sqrt(np.mean(proj_w * proj_w)))

    # Evaluate cylindrical/ruled fit along both principal axes, pick lower RMS
    cyl_a = _fit_cylinder_profile(np.column_stack([proj_v, proj_w]))
    cyl_b = _fit_cylinder_profile(np.column_stack([proj_u, proj_w]))
    slip_max, slip_rms, slip_params = cyl_a if cyl_a[1] <= cyl_b[1] else cyl_b
    use_u_ruling = cyl_a[1] <= cyl_b[1]

    stamp_max, stamp_rms, _ = _fit_polynomial_surface(np.column_stack([proj_u, proj_v]), proj_w)

    # Pick simplest manufacturable process within tolerance
    chosen = panel.process_class if panel.process_class in allowed else allowed[0]
    if 'press_brake' in allowed and planar_rms <= max_deviation_mm and planar_max <= max_deviation_mm * 1.5:
        chosen, max_dev, rms_dev = 'press_brake', planar_max, planar_rms
    elif 'slip_roll' in allowed and slip_rms <= max_deviation_mm:
        chosen, max_dev, rms_dev = 'slip_roll', slip_max, slip_rms
    elif 'stamp' in allowed:
        chosen, max_dev, rms_dev = 'stamp', stamp_max, stamp_rms
    elif 'slip_roll' in allowed:
        chosen, max_dev, rms_dev = 'slip_roll', slip_max, slip_rms
    else:
        chosen, max_dev, rms_dev = 'press_brake', planar_max, planar_rms

    dxf_ready = chosen in ('press_brake', 'slip_roll')
    bend_count = 0
    if chosen == 'press_brake':
        flat_pts = np.column_stack([proj_u, proj_v])
        panel.flat_outline_2d = _convex_hull_2d(flat_pts)
        panel.bend_lines_2d = []
    elif chosen == 'slip_roll':
        cx, cy, r = float(slip_params[0]), float(slip_params[1]), float(slip_params[2])
        if use_u_ruling:
            angles = np.arctan2(proj_w - cy, proj_v - cx)
            arc_s = r * (angles - float(np.mean(angles)))
            flat_pts = np.column_stack([proj_u, arc_s])
        else:
            angles = np.arctan2(proj_w - cy, proj_u - cx)
            arc_s = r * (angles - float(np.mean(angles)))
            flat_pts = np.column_stack([arc_s, proj_v])
        panel.flat_outline_2d = _convex_hull_2d(flat_pts)
        panel.bend_lines_2d = []
        bend_count = 1
    else:
        panel.flat_outline_2d = []
        panel.bend_lines_2d = []

    panel.process_class = chosen
    panel.thickness_mm = float(thickness_mm)
    panel.max_dev_mm = round(max_dev, 4)
    panel.rms_dev_mm = round(rms_dev, 4)
    panel.bend_count = bend_count
    panel.draw_depth_mm = round(draw_depth, 4)
    panel.dxf_ready = dxf_ready

    if build_occ:
        panel.occ_shape = build_occ_panel_solid(panel, float(thickness_mm))

    return PanelFitMetrics(
        name=panel.name,
        process_class=chosen,
        max_dev_mm=panel.max_dev_mm,
        rms_dev_mm=panel.rms_dev_mm,
        bend_count=bend_count,
        draw_depth_mm=panel.draw_depth_mm,
        dxf_ready=dxf_ready,
        thickness_mm=float(thickness_mm),
        within_tolerance=(panel.rms_dev_mm <= float(max_deviation_mm)),
    )
