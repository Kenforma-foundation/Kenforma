"""Sub-second headless multi-view silhouette renderer and edge-overlay diff.

Vectorized NumPy headless projection/rasterization (zero display/Xvfb required,
works with or without OpenCASCADE), contour edge extraction, overall +
per-quadrant (``nose``, ``greenhouse``, ``flank``, ``rear``) Silhouette IoU &
Chamfer edge distance, and RGB diff overlay PNG output (red = missing volume,
blue = excess volume, green = matched contour, cyan = edge overlay).
"""
from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence, Tuple, Union

import numpy as np

from kenforma.gpu._silhouette_interior_edges import (
    compose_overlay_rgb as _compose_overlay_rgb,
    compute_chamfer_metrics as _chamfer_metrics,
    compute_composite_score,
    compute_interior_edge_metrics,
    compute_quadrant_errors as _quadrant_errors,
    extract_reference_interior_edges,
    extract_rendered_interior_edges,
    load_reference_image_and_mask,
    paint_interior_edges_on_overlay,
)


@dataclass(frozen=True)
class CameraSpec:
    """Headless multi-view camera specification."""
    name: str = "front_34"
    azimuth_deg: float = 35.0
    elevation_deg: float = 18.0
    width: int = 384
    height: int = 288
    projection: str = "ortho"
    fov_deg: float = 35.0
    margin: float = 0.08
    bounds_min: Optional[Tuple[float, float, float]] = None
    bounds_max: Optional[Tuple[float, float, float]] = None


PRESET_CAMERAS: Dict[str, CameraSpec] = {
    "front_34": CameraSpec(name="front_34", azimuth_deg=35.0, elevation_deg=18.0),
    "side": CameraSpec(name="side", azimuth_deg=90.0, elevation_deg=0.0),
    "rear_34": CameraSpec(name="rear_34", azimuth_deg=215.0, elevation_deg=18.0),
    "top": CameraSpec(name="top", azimuth_deg=0.0, elevation_deg=89.5),
    "front": CameraSpec(name="front", azimuth_deg=0.0, elevation_deg=0.0),
    "rear": CameraSpec(name="rear", azimuth_deg=180.0, elevation_deg=0.0),
}


@dataclass(frozen=True)
class ViewRenderResult:
    """Single-view headless rasterization result."""
    view_name: str
    silhouette: np.ndarray
    depth: np.ndarray
    edges: np.ndarray
    mm_per_px: float
    rgb: np.ndarray
    elapsed_ms: float
    normals: Optional[np.ndarray] = None
    interior_edges: Optional[np.ndarray] = None


@dataclass(frozen=True)
class SilhouetteDiffReport:
    """Objective silhouette & edge-overlay comparison metrics."""
    iou: float
    chamfer_edge_px: float
    max_contour_err_mm: float
    region_errors: Dict[str, Dict[str, float]] = field(default_factory=dict)
    views: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    overlay_path: Optional[str] = None
    metrics_json_path: Optional[str] = None
    elapsed_ms: float = 0.0
    interior_edge_chamfer_px: float = 0.0
    interior_edge_f1: float = 1.0
    composite_score: float = 1.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "iou": round(float(self.iou), 6), "chamfer_edge_px": round(float(self.chamfer_edge_px), 4),
            "max_contour_err_mm": round(float(self.max_contour_err_mm), 4),
            "interior_edge_chamfer_px": round(float(self.interior_edge_chamfer_px), 4),
            "interior_edge_f1": round(float(self.interior_edge_f1), 6),
            "composite_score": round(float(self.composite_score), 6),
            "region_errors": self.region_errors, "views": self.views,
            "overlay_path": self.overlay_path, "metrics_json_path": self.metrics_json_path,
            "elapsed_ms": round(float(self.elapsed_ms), 3),
        }

    def __getitem__(self, key: str) -> Any:
        return self.to_dict()[key]

    def get(self, key: str, default: Any = None) -> Any:
        return self.to_dict().get(key, default)

    def __contains__(self, key: str) -> bool:
        return key in self.to_dict()


def _resolve_camera(view: Union[str, CameraSpec]) -> CameraSpec:
    if isinstance(view, CameraSpec):
        return view
    key = str(view).strip().lower()
    if key not in PRESET_CAMERAS:
        raise ValueError(f"Unknown view {view!r}; expected one of {sorted(PRESET_CAMERAS)}")
    return PRESET_CAMERAS[key]


def _box_mesh_mm(bmin: np.ndarray, bmax: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    x0, y0, z0 = float(bmin[0]), float(bmin[1]), float(bmin[2])
    x1, y1, z1 = float(bmax[0]), float(bmax[1]), float(bmax[2])
    verts = np.array(
        [[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
         [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]], dtype=np.float32,
    )
    faces = np.array(
        [[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4],
         [2, 3, 7], [2, 7, 6], [1, 2, 6], [1, 6, 5], [3, 0, 4], [3, 4, 7]], dtype=np.int32,
    )
    return verts, faces


def _qty_mm(val: Any) -> float:
    if hasattr(val, "to"):
        try:
            return float(val.to("mm").magnitude)
        except Exception:
            return float(val.magnitude)
    return float(val)


def _extrude_polygon_mesh_mm(pts_2d: np.ndarray, z0: float, z1: float) -> Tuple[np.ndarray, np.ndarray]:
    n = int(pts_2d.shape[0])
    if n < 3:
        return np.zeros((0, 3), dtype=np.float32), np.zeros((0, 3), dtype=np.int32)
    verts = np.vstack([
        np.column_stack([pts_2d, np.full(n, z0, dtype=np.float32)]),
        np.column_stack([pts_2d, np.full(n, z1, dtype=np.float32)]),
    ]).astype(np.float32)
    faces = [[0, i + 1, i] for i in range(1, n - 1)] + [[n, n + i, n + i + 1] for i in range(1, n - 1)]
    for i in range(n):
        j = (i + 1) % n
        faces.extend(([i, j, n + j], [i, n + j, n + i]))
    return verts, np.asarray(faces, dtype=np.int32)


def _try_occ_tessellate_mm(part: Any) -> Optional[Tuple[np.ndarray, np.ndarray]]:
    try:
        from OCC.Core.BRep import BRep_Tool  # type: ignore
        from OCC.Core.BRepMesh import BRepMesh_IncrementalMesh  # type: ignore
        from OCC.Core.TopAbs import TopAbs_FACE  # type: ignore
        from OCC.Core.TopExp import TopExp_Explorer  # type: ignore
        from OCC.Core.TopLoc import TopLoc_Location  # type: ignore
        from OCC.Core.TopoDS import topods  # type: ignore
        from kenforma.export._step.evaluator import FeatureEvaluator
        shape = FeatureEvaluator(part).evaluate()
        if shape is None:
            return None
        BRepMesh_IncrementalMesh(shape, 0.5, False, 0.5, True).Perform()
        verts_all, faces_all, offset = [], [], 0
        exp = TopExp_Explorer(shape, TopAbs_FACE)
        while exp.More():
            loc = TopLoc_Location()
            tri = BRep_Tool.Triangulation(topods.Face(exp.Current()), loc)
            if tri is not None and tri.NbNodes() > 0 and tri.NbTriangles() > 0:
                trsf, nv, nt = loc.Transformation(), tri.NbNodes(), tri.NbTriangles()
                verts_all.append(np.array([(p.X(), p.Y(), p.Z()) for p in (tri.Node(i).Transformed(trsf) for i in range(1, nv + 1))], dtype=np.float32))
                faces_all.append(np.array([tuple(offset + k - 1 for k in tri.Triangle(i).Get()) for i in range(1, nt + 1)], dtype=np.int32))
                offset += nv
            exp.Next()
        return (np.vstack(verts_all), np.vstack(faces_all)) if verts_all else None
    except Exception:
        return None


def _sketch_polygon_pts_mm(part: Any, sk_ref: Any) -> list[Tuple[float, float]]:
    sk = sk_ref
    if isinstance(sk_ref, str) and hasattr(part, "get_feature"):
        try:
            sk = part.get_feature(sk_ref).params.get("sketch")
        except Exception:
            sk = None
    if sk is None:
        return []
    polys = getattr(sk, "_polylines", None) or getattr(sk, "polylines", None)
    iterable = polys.values() if isinstance(polys, dict) else (polys or ())
    for poly in iterable:
        pts_si = getattr(poly, "_points_si", None)
        if pts_si and len(pts_si) >= 3:
            return [(float(p[0]) * 1000.0, float(p[1]) * 1000.0) for p in pts_si]
        raw_pts = getattr(poly, "points", ()) or ()
        pts = [(_qty_mm(p[0]), _qty_mm(p[1])) for p in raw_pts]
        if len(pts) >= 3:
            return pts
    pts = [(_qty_mm(pt.x), _qty_mm(pt.y)) for pt in (getattr(sk, "points", ()) or ())]
    return pts if len(pts) >= 3 else []


def _extract_part_triangles_mm(part: Any, *, use_occ: bool = True) -> Tuple[np.ndarray, np.ndarray]:
    if isinstance(part, tuple) and len(part) == 2:
        return np.asarray(part[0], dtype=np.float32).reshape(-1, 3), np.asarray(part[1], dtype=np.int32).reshape(-1, 3)
    if use_occ and hasattr(part, "features"):
        occ_mesh = _try_occ_tessellate_mm(part)
        if occ_mesh is not None and occ_mesh[1].size > 0:
            return occ_mesh

    verts_list, faces_list, offset, z_cursor = [], [], 0, 0.0
    for feat in getattr(part, "features", ()) or ():
        if getattr(feat, "kind", "") != "extrude":
            continue
        params = getattr(feat, "params", {}) or {}
        depth_mm = float(params["depth_si"]) * 1000.0 if "depth_si" in params else _qty_mm(params.get("depth", 10.0))
        pts = _sketch_polygon_pts_mm(part, params.get("sketch"))
        if len(pts) >= 3:
            v, f = _extrude_polygon_mesh_mm(np.asarray(pts, dtype=np.float32), z_cursor, z_cursor + depth_mm)
            if f.size > 0:
                verts_list.append(v)
                faces_list.append(f + offset)
                offset += int(v.shape[0])
                z_cursor += depth_mm
    if verts_list:
        return np.vstack(verts_list), np.vstack(faces_list)
    return _box_mesh_mm(np.array([0.0, 0.0, 0.0]), np.array([100.0, 60.0, 40.0]))


def _camera_basis(az_deg: float, el_deg: float) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    az, el = math.radians(az_deg), math.radians(el_deg)
    eye = np.array([math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)], dtype=np.float32)
    forward = -eye / max(float(np.linalg.norm(eye)), 1e-8)
    world_up = np.array([0.0, 1.0, 0.0] if abs(float(forward[2])) > 0.995 else [0.0, 0.0, 1.0], dtype=np.float32)
    right = np.cross(forward, world_up)
    right /= max(float(np.linalg.norm(right)), 1e-8)
    up = np.cross(right, forward)
    return right, up / max(float(np.linalg.norm(up)), 1e-8), forward


def _contour_edges(mask: np.ndarray) -> np.ndarray:
    """Extract 1-pixel interior contour edges (strict subset of ``mask``)."""
    if not np.any(mask):
        return np.zeros_like(mask, dtype=bool)
    p = np.pad(mask, 1, mode="constant", constant_values=False)
    return mask & ~(p[:-2, 1:-1] & p[2:, 1:-1] & p[1:-1, :-2] & p[1:-1, 2:])


def _rasterize_view(verts_mm: np.ndarray, faces: np.ndarray, cam: CameraSpec) -> ViewRenderResult:
    t0 = time.perf_counter()
    h, w = int(cam.height), int(cam.width)
    basis = np.stack(_camera_basis(cam.azimuth_deg, cam.elevation_deg), axis=1)
    proj = verts_mm @ basis
    ref_p = (
        _box_mesh_mm(np.asarray(cam.bounds_min, dtype=np.float32), np.asarray(cam.bounds_max, dtype=np.float32))[0] @ basis
        if cam.bounds_min is not None and cam.bounds_max is not None else proj
    )
    u_min, u_max = float(np.min(ref_p[:, 0])), float(np.max(ref_p[:, 0]))
    v_min, v_max = float(np.min(ref_p[:, 1])), float(np.max(ref_p[:, 1]))
    scale = min(w * (1.0 - 2.0 * cam.margin) / max(u_max - u_min, 1e-3),
                h * (1.0 - 2.0 * cam.margin) / max(v_max - v_min, 1e-3))
    mm_per_px = 1.0 / max(scale, 1e-9)
    px = (proj[:, 0] - 0.5 * (u_min + u_max)) * scale + 0.5 * (w - 1)
    py = 0.5 * (h - 1) - (proj[:, 1] - 0.5 * (v_min + v_max)) * scale
    pz = proj[:, 2]

    sil = np.zeros((h, w), dtype=bool)
    zbuf = np.full((h, w), np.inf, dtype=np.float32)
    nbuf = np.zeros((h, w, 3), dtype=np.float32)
    tx, ty, tz = px[faces], py[faces], pz[faces]
    p_tri = proj[faces]
    fn_raw = np.cross(p_tri[:, 1] - p_tri[:, 0], p_tri[:, 2] - p_tri[:, 0])
    fn_len = np.linalg.norm(fn_raw, axis=1, keepdims=True)
    fn_unit = fn_raw / np.where(fn_len > 1e-9, fn_len, 1.0)
    fn_unit = np.where(fn_unit[:, 2:3] > 0.0, -fn_unit, fn_unit)
    for i in range(faces.shape[0]):
        x0, x1, x2 = float(tx[i, 0]), float(tx[i, 1]), float(tx[i, 2])
        y0, y1, y2 = float(ty[i, 0]), float(ty[i, 1]), float(ty[i, 2])
        area = (x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0)
        if abs(area) < 1e-6:
            continue
        ix0, ix1 = max(0, int(math.floor(min(x0, x1, x2)))), min(w - 1, int(math.ceil(max(x0, x1, x2))))
        iy0, iy1 = max(0, int(math.floor(min(y0, y1, y2)))), min(h - 1, int(math.ceil(max(y0, y1, y2))))
        if ix1 < ix0 or iy1 < iy0:
            continue
        xs, ys = np.arange(ix0, ix1 + 1, dtype=np.float32)[None, :] + 0.5, np.arange(iy0, iy1 + 1, dtype=np.float32)[:, None] + 0.5
        inv_a = 1.0 / area
        w0 = ((x1 - xs) * (y2 - ys) - (y1 - ys) * (x2 - xs)) * inv_a
        w1 = ((x2 - xs) * (y0 - ys) - (y2 - ys) * (x0 - xs)) * inv_a
        inside = (w0 >= -1e-4) & (w1 >= -1e-4) & ((1.0 - w0 - w1) >= -1e-4)
        if not np.any(inside):
            continue
        zi = w0 * tz[i, 0] + w1 * tz[i, 1] + (1.0 - w0 - w1) * tz[i, 2]
        sub_z = zbuf[iy0 : iy1 + 1, ix0 : ix1 + 1]
        closer = inside & (zi < sub_z)
        sub_z[closer] = zi[closer]
        nbuf[iy0 : iy1 + 1, ix0 : ix1 + 1][closer] = fn_unit[i]
        sil[iy0 : iy1 + 1, ix0 : ix1 + 1] |= inside

    edges = _contour_edges(sil)
    interior_edges = extract_rendered_interior_edges(sil, zbuf, nbuf)
    rgb = np.full((h, w, 3), 24, dtype=np.uint8)
    if np.any(sil):
        zv = zbuf[sil]
        depth_shade = 1.0 - 0.35 * (zbuf - float(np.min(zv))) / max(float(np.max(zv)) - float(np.min(zv)), 1e-3)
        light_dir = np.array([0.38, 0.52, -0.76], dtype=np.float32)
        lambert = np.clip(np.sum(nbuf * light_dir[None, None, :], axis=2), 0.15, 1.0)
        shade = 70.0 + 165.0 * lambert * depth_shade
        rgb[sil] = np.clip(shade[sil], 65.0, 240.0).astype(np.uint8)[:, None]
    rgb[edges] = (0, 240, 255)
    return ViewRenderResult(
        cam.name, sil, zbuf, edges, mm_per_px, rgb, (time.perf_counter() - t0) * 1000.0,
        normals=nbuf, interior_edges=interior_edges,
    )


def render_part_views(
    part: Any, *, views: Sequence[Union[str, CameraSpec]] = ("front_34", "side", "rear_34"), use_occ: bool = True
) -> Dict[str, ViewRenderResult]:
    """Render one or more headless silhouette views of ``part`` in sub-second time."""
    verts_mm, faces = _extract_part_triangles_mm(part, use_occ=use_occ)
    return {_resolve_camera(vw).name: _rasterize_view(verts_mm, faces, _resolve_camera(vw)) for vw in views}


def compare_part_silhouette(
    part: Any,
    reference_image: Union[str, Path, np.ndarray, Mapping[str, Union[str, Path, np.ndarray]]],
    *,
    camera: Optional[Union[str, CameraSpec]] = None,
    views: Sequence[Union[str, CameraSpec]] = ("front_34",),
    overlay_out: Optional[Union[str, Path]] = None,
    metrics_json: Optional[Union[str, Path]] = None,
    use_occ: bool = True,
    mode: str = "silhouette",
    include_interior_edges: bool = False,
    tight_crop_reference: bool = True,
) -> SilhouetteDiffReport:
    """Compare headless rendered silhouette(s) of ``part`` against a reference image."""
    t0 = time.perf_counter()
    mode_norm = str(mode or "silhouette").strip().lower()
    if mode_norm not in ("silhouette", "shaded_edges"):
        raise ValueError(f"Unsupported mode {mode!r}; expected 'silhouette' or 'shaded_edges'")
    use_interior = bool(include_interior_edges or mode_norm == "shaded_edges")

    active_views: Iterable[Union[str, CameraSpec]] = (camera,) if camera is not None else views
    cam_map = {_resolve_camera(vw).name: _resolve_camera(vw) for vw in active_views}
    rendered = render_part_views(part, views=tuple(cam_map.values()), use_occ=use_occ)

    per_view, overlays, ious, chamfers, max_errs, int_ch_list, int_f1_list, comp_list = {}, [], [], [], [], [], [], []
    last_regions: Dict[str, Dict[str, float]] = {}
    for vname, vr in rendered.items():
        cam_v = cam_map[vname]
        ref_src = reference_image[vname] if isinstance(reference_image, Mapping) else reference_image
        do_crop = bool(tight_crop_reference) and cam_v.bounds_min is None and cam_v.bounds_max is None
        ref_rgb, ref_mask = load_reference_image_and_mask(ref_src, vr.silhouette.shape, tight_crop=do_crop, margin=cam_v.margin)
        ref_edges = _contour_edges(ref_mask)
        uni = int(np.count_nonzero(vr.silhouette | ref_mask))
        iou = float(np.count_nonzero(vr.silhouette & ref_mask)) / float(uni) if uni > 0 else 1.0
        ch_px, max_px = _chamfer_metrics(vr.edges, ref_edges)
        max_mm = max_px * vr.mm_per_px
        regions = _quadrant_errors(vr.silhouette, ref_mask, vr.edges, ref_edges)
        ov = _compose_overlay_rgb(vr.silhouette, ref_mask, vr.edges, ref_edges)

        int_ch_px, int_f1 = 0.0, 1.0
        if use_interior:
            ref_int = extract_reference_interior_edges(ref_rgb, ref_mask)
            rend_int = vr.interior_edges if vr.interior_edges is not None else np.zeros_like(vr.silhouette)
            int_ch_px, int_f1 = compute_interior_edge_metrics(rend_int, ref_int)
            ov = paint_interior_edges_on_overlay(ov, rend_int, ref_int)
        comp = compute_composite_score(iou, int_f1, include_interior_edges=use_interior)

        overlays.append(ov)
        ious.append(iou)
        chamfers.append(ch_px)
        max_errs.append(max_mm)
        int_ch_list.append(int_ch_px)
        int_f1_list.append(int_f1)
        comp_list.append(comp)
        last_regions = regions
        per_view[vname] = {
            "iou": round(iou, 6), "chamfer_edge_px": round(ch_px, 4),
            "max_contour_err_mm": round(max_mm, 4), "interior_edge_chamfer_px": round(int_ch_px, 4),
            "interior_edge_f1": round(int_f1, 6), "composite_score": round(comp, 6),
            "region_errors": regions, "mm_per_px": round(vr.mm_per_px, 4),
        }

    overlay_path_str: Optional[str] = None
    if overlay_out is not None and overlays:
        from PIL import Image
        out_p = Path(overlay_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(np.concatenate(overlays, axis=1) if len(overlays) > 1 else overlays[0], mode="RGB").save(out_p)
        overlay_path_str = str(out_p)

    report = SilhouetteDiffReport(
        iou=float(np.mean(ious)) if ious else 1.0, chamfer_edge_px=float(np.mean(chamfers)) if chamfers else 0.0,
        max_contour_err_mm=float(np.max(max_errs)) if max_errs else 0.0, region_errors=last_regions, views=per_view,
        overlay_path=overlay_path_str, metrics_json_path=str(metrics_json) if metrics_json is not None else None,
        elapsed_ms=(time.perf_counter() - t0) * 1000.0,
        interior_edge_chamfer_px=float(np.mean(int_ch_list)) if int_ch_list else 0.0,
        interior_edge_f1=float(np.mean(int_f1_list)) if int_f1_list else 1.0,
        composite_score=float(np.mean(comp_list)) if comp_list else 1.0,
    )
    if metrics_json is not None:
        jp = Path(metrics_json)
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps(report.to_dict(), indent=2), encoding="utf-8")
    return report


__all__ = ["CameraSpec", "PRESET_CAMERAS", "SilhouetteDiffReport", "ViewRenderResult", "compare_part_silhouette", "render_part_views"]
