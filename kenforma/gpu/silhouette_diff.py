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

    def to_dict(self) -> Dict[str, Any]:
        return {
            "iou": round(float(self.iou), 6), "chamfer_edge_px": round(float(self.chamfer_edge_px), 4),
            "max_contour_err_mm": round(float(self.max_contour_err_mm), 4),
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
    tx, ty, tz = px[faces], py[faces], pz[faces]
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
        sil[iy0 : iy1 + 1, ix0 : ix1 + 1] |= inside

    edges = _contour_edges(sil)
    rgb = np.full((h, w, 3), 24, dtype=np.uint8)
    if np.any(sil):
        zv = zbuf[sil]
        shade = 220.0 - 110.0 * (zbuf - float(np.min(zv))) / max(float(np.max(zv)) - float(np.min(zv)), 1e-3)
        rgb[sil] = np.clip(shade[sil], 90.0, 235.0).astype(np.uint8)[:, None]
    rgb[edges] = (0, 240, 255)
    return ViewRenderResult(cam.name, sil, zbuf, edges, mm_per_px, rgb, (time.perf_counter() - t0) * 1000.0)


def _load_reference_mask(reference_image: Union[str, Path, np.ndarray], target_hw: Tuple[int, int]) -> np.ndarray:
    h, w = target_hw
    if isinstance(reference_image, np.ndarray):
        arr = reference_image
    else:
        from PIL import Image
        with Image.open(Path(reference_image)) as img:
            arr = np.asarray(img.resize((w, h), Image.Resampling.NEAREST) if img.size != (w, h) else img)
    if arr.ndim == 2:
        if arr.shape != (h, w):
            from PIL import Image
            arr = np.asarray(Image.fromarray(arr.astype(np.uint8)).resize((w, h), Image.Resampling.NEAREST))
        return arr > 0
    if arr.shape[2] == 4 and np.any(arr[:, :, 3] < 128):
        return arr[:, :, 3] >= 128
    rgb = arr[:, :, :3].astype(np.float32)
    bg = np.median(np.array([rgb[0, 0], rgb[0, -1], rgb[-1, 0], rgb[-1, -1]], dtype=np.float32), axis=0)
    return np.linalg.norm(rgb - bg[None, None, :], axis=2) > 18.0


def _chamfer_metrics(edges_a: np.ndarray, edges_b: np.ndarray) -> Tuple[float, float]:
    has_a, has_b = bool(np.any(edges_a)), bool(np.any(edges_b))
    if not has_a and not has_b:
        return 0.0, 0.0
    if not has_a or not has_b:
        diag = math.hypot(*edges_a.shape)
        return diag, diag
    from scipy.ndimage import distance_transform_edt
    d_ab, d_ba = distance_transform_edt(~edges_b)[edges_a], distance_transform_edt(~edges_a)[edges_b]
    return 0.5 * (float(np.mean(d_ab)) + float(np.mean(d_ba))), max(float(np.max(d_ab)), float(np.max(d_ba)))


def _quadrant_errors(rend: np.ndarray, ref: np.ndarray, e_rend: np.ndarray, e_ref: np.ndarray) -> Dict[str, Dict[str, float]]:
    union = rend | ref
    if not np.any(union):
        return {q: {"iou": 1.0, "missing_px": 0.0, "excess_px": 0.0, "chamfer_edge_px": 0.0} for q in ("nose", "greenhouse", "flank", "rear")}
    ys, xs = np.nonzero(union)
    y0, y1, x0, x1 = int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1
    xm1, xm2, ym = x0 + max(1, (x1 - x0) // 3), x0 + max(2, (2 * (x1 - x0)) // 3), y0 + max(1, (y1 - y0) // 2)
    slices = {
        "nose": (slice(y0, y1), slice(x0, xm1)), "greenhouse": (slice(y0, ym), slice(xm1, xm2)),
        "flank": (slice(ym, y1), slice(xm1, xm2)), "rear": (slice(y0, y1), slice(xm2, x1)),
    }
    out: Dict[str, Dict[str, float]] = {}
    for name, (sy, sx) in slices.items():
        ra, rb = rend[sy, sx], ref[sy, sx]
        uni = int(np.count_nonzero(ra | rb))
        ch_px, _ = _chamfer_metrics(e_rend[sy, sx], e_ref[sy, sx])
        out[name] = {
            "iou": round(float(np.count_nonzero(ra & rb)) / float(uni) if uni > 0 else 1.0, 6),
            "missing_px": float(np.count_nonzero(rb & ~ra)),
            "excess_px": float(np.count_nonzero(ra & ~rb)),
            "chamfer_edge_px": round(ch_px, 4),
        }
    return out


def _compose_overlay_rgb(rend: np.ndarray, ref: np.ndarray, e_rend: np.ndarray, e_ref: np.ndarray) -> np.ndarray:
    img = np.full((*rend.shape, 3), (20, 22, 28), dtype=np.uint8)
    img[rend & ref] = (46, 204, 113)
    img[ref & ~rend] = (231, 76, 60)
    img[rend & ~ref] = (52, 152, 219)
    img[e_rend | e_ref] = (0, 240, 255)
    return img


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
) -> SilhouetteDiffReport:
    """Compare headless rendered silhouette(s) of ``part`` against a reference image."""
    t0 = time.perf_counter()
    active_views: Iterable[Union[str, CameraSpec]] = (camera,) if camera is not None else views
    rendered = render_part_views(part, views=tuple(active_views), use_occ=use_occ)
    per_view, overlays, ious, chamfers, max_errs, last_regions = {}, [], [], [], [], {}
    for vname, vr in rendered.items():
        ref_src = reference_image[vname] if isinstance(reference_image, Mapping) else reference_image
        ref_mask = _load_reference_mask(ref_src, vr.silhouette.shape)
        ref_edges = _contour_edges(ref_mask)
        uni = int(np.count_nonzero(vr.silhouette | ref_mask))
        iou = float(np.count_nonzero(vr.silhouette & ref_mask)) / float(uni) if uni > 0 else 1.0
        ch_px, max_px = _chamfer_metrics(vr.edges, ref_edges)
        max_mm = max_px * vr.mm_per_px
        regions = _quadrant_errors(vr.silhouette, ref_mask, vr.edges, ref_edges)
        overlays.append(_compose_overlay_rgb(vr.silhouette, ref_mask, vr.edges, ref_edges))
        ious.append(iou)
        chamfers.append(ch_px)
        max_errs.append(max_mm)
        last_regions = regions
        per_view[vname] = {"iou": round(iou, 6), "chamfer_edge_px": round(ch_px, 4), "max_contour_err_mm": round(max_mm, 4), "region_errors": regions, "mm_per_px": round(vr.mm_per_px, 4)}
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
    )
    if metrics_json is not None:
        jp = Path(metrics_json)
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps(report.to_dict(), indent=2), encoding="utf-8")
    return report


__all__ = ["CameraSpec", "PRESET_CAMERAS", "SilhouetteDiffReport", "ViewRenderResult", "compare_part_silhouette", "render_part_views"]
