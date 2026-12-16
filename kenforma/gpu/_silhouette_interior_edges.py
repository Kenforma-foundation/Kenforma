"""Interior normal/depth crease extraction and tight-crop reference alignment.

Helper module for :mod:`kenforma.gpu.silhouette_diff` implementing Issue #75
Feature 1:
- Depth-step + normal-dot-product interior crease edge extraction on rendered
  views.
- Sobel luminance interior edge extraction on reference concept images.
- Tight-crop foreground alignment for asymmetrically padded RGBA/RGB reference
  images so they align cleanly with ``CameraSpec.margin``.
- Interior edge Chamfer distance, tolerance-matched F1, composite score, and
  enhanced diff overlay compositing.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Optional, Tuple, Union

import numpy as np


def erode_mask(mask: np.ndarray, radius: int = 2) -> np.ndarray:
    """Erode a 2D boolean mask by ``radius`` pixels (4-connected)."""
    out = np.asarray(mask, dtype=bool)
    for _ in range(max(0, int(radius))):
        if not np.any(out):
            return out
        p = np.pad(out, 1, mode="constant", constant_values=False)
        out = out & p[:-2, 1:-1] & p[2:, 1:-1] & p[1:-1, :-2] & p[1:-1, 2:]
    return out


def extract_rendered_interior_edges(
    silhouette: np.ndarray,
    depth: np.ndarray,
    normals: Optional[np.ndarray],
    *,
    normal_dot_threshold: float = 0.88,
    depth_rel_threshold: float = 0.045,
) -> np.ndarray:
    """Extract interior depth-discontinuity and normal-crease edges inside ``silhouette``."""
    interior = erode_mask(silhouette, radius=2)
    if not np.any(interior):
        return np.zeros_like(silhouette, dtype=bool)

    edges = np.zeros_like(silhouette, dtype=bool)

    # 1. Depth discontinuities inside the silhouette interior
    z_vals = depth[silhouette]
    z_finite = z_vals[np.isfinite(z_vals)]
    if z_finite.size > 0:
        z_span = max(float(np.max(z_finite) - np.min(z_finite)), 1e-3)
        z_safe = np.where(np.isfinite(depth), depth, 0.0).astype(np.float32)
        dz_x = np.abs(np.pad(z_safe[:, 1:] - z_safe[:, :-1], ((0, 0), (0, 1))))
        dz_y = np.abs(np.pad(z_safe[1:, :] - z_safe[:-1, :], ((0, 1), (0, 0))))
        edges |= interior & ((dz_x > depth_rel_threshold * z_span) | (dz_y > depth_rel_threshold * z_span))

    # 2. Normal-map crease edges (adjacent pixel face normals diverge)
    if normals is not None and normals.shape[:2] == silhouette.shape:
        nrm = np.asarray(normals, dtype=np.float32)
        dot_x = np.sum(nrm[:, :-1, :] * nrm[:, 1:, :], axis=2)
        dot_y = np.sum(nrm[:-1, :, :] * nrm[1:, :, :], axis=2)
        n_edge_x = np.pad(dot_x < normal_dot_threshold, ((0, 0), (0, 1)), constant_values=False)
        n_edge_y = np.pad(dot_y < normal_dot_threshold, ((0, 1), (0, 0)), constant_values=False)
        edges |= interior & (n_edge_x | n_edge_y)

    return edges


def extract_reference_interior_edges(
    ref_arr: np.ndarray,
    ref_mask: np.ndarray,
    *,
    grad_threshold: float = 18.0,
) -> np.ndarray:
    """Extract Sobel gradient interior edges from a reference RGB/gray image inside ``ref_mask``."""
    interior = erode_mask(ref_mask, radius=2)
    if not np.any(interior):
        return np.zeros_like(ref_mask, dtype=bool)

    if ref_arr.ndim == 2:
        gray = ref_arr.astype(np.float32)
    else:
        rgb = ref_arr[:, :, :3].astype(np.float32)
        gray = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]

    # 3x3 Sobel operator via vectorized slicing
    p = np.pad(gray, 1, mode="edge")
    gx = (
        -p[:-2, :-2] + p[:-2, 2:]
        - 2.0 * p[1:-1, :-2] + 2.0 * p[1:-1, 2:]
        - p[2:, :-2] + p[2:, 2:]
    ) * 0.25
    gy = (
        -p[:-2, :-2] - 2.0 * p[:-2, 1:-1] - p[:-2, 2:]
        + p[2:, :-2] + 2.0 * p[2:, 1:-1] + p[2:, 2:]
    ) * 0.25
    mag = np.hypot(gx, gy)
    return interior & (mag >= float(grad_threshold))


def load_reference_image_and_mask(
    reference_image: Union[str, Path, np.ndarray],
    target_hw: Tuple[int, int],
    *,
    tight_crop: bool = True,
    margin: float = 0.08,
) -> Tuple[np.ndarray, np.ndarray]:
    """Load reference image + binary mask, optionally tight-cropping to align with ``margin``."""
    h, w = int(target_hw[0]), int(target_hw[1])
    if isinstance(reference_image, np.ndarray):
        arr = reference_image
    else:
        from PIL import Image

        with Image.open(Path(reference_image)) as img:
            arr = np.asarray(img)

    # Extract raw foreground mask at native resolution before cropping/resizing
    if arr.ndim == 2:
        raw_mask = arr > 0
        raw_rgb = np.repeat((arr.astype(np.uint8) * (255 if arr.dtype == bool else 1))[:, :, None], 3, axis=2)
    else:
        raw_rgb = arr[:, :, :3].astype(np.uint8)
        if arr.shape[2] == 4 and np.any(arr[:, :, 3] < 128):
            raw_mask = arr[:, :, 3] >= 128
        else:
            rgb_f = raw_rgb.astype(np.float32)
            bg = np.median(
                np.array([rgb_f[0, 0], rgb_f[0, -1], rgb_f[-1, 0], rgb_f[-1, -1]], dtype=np.float32),
                axis=0,
            )
            raw_mask = np.linalg.norm(rgb_f - bg[None, None, :], axis=2) > 18.0

    if tight_crop and np.any(raw_mask):
        return _tight_crop_fit(raw_rgb, raw_mask, (h, w), margin=margin)

    if raw_mask.shape != (h, w):
        from PIL import Image

        mask_out = np.asarray(
            Image.fromarray(raw_mask.astype(np.uint8) * 255).resize((w, h), Image.Resampling.NEAREST)
        ) > 127
        rgb_out = np.asarray(
            Image.fromarray(raw_rgb, mode="RGB").resize((w, h), Image.Resampling.BILINEAR)
        )
        return rgb_out, mask_out
    return raw_rgb, raw_mask


def _tight_crop_fit(
    raw_rgb: np.ndarray,
    raw_mask: np.ndarray,
    target_hw: Tuple[int, int],
    *,
    margin: float = 0.08,
) -> Tuple[np.ndarray, np.ndarray]:
    """Crop foreground bbox tightly and center-fit into ``target_hw`` with ``margin``."""
    from PIL import Image

    h, w = target_hw
    ys, xs = np.nonzero(raw_mask)
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    crop_h, crop_w = y1 - y0, x1 - x0

    usable_w = max(1, int(round(w * (1.0 - 2.0 * float(margin)))))
    usable_h = max(1, int(round(h * (1.0 - 2.0 * float(margin)))))
    scale = min(usable_w / max(crop_w, 1), usable_h / max(crop_h, 1))
    new_w = max(1, min(w, int(round(crop_w * scale))))
    new_h = max(1, min(h, int(round(crop_h * scale))))

    # Avoid unnecessary resampling jitter when already aligned within 1 px
    pad_y = (h - new_h) // 2
    pad_x = (w - new_w) // 2
    if raw_mask.shape == (h, w) and abs(x0 - pad_x) <= 2 and abs(y0 - pad_y) <= 2 and abs(crop_w - new_w) <= 2 and abs(crop_h - new_h) <= 2:
        return raw_rgb, raw_mask

    crop_mask_img = Image.fromarray(raw_mask[y0:y1, x0:x1].astype(np.uint8) * 255)
    crop_rgb_img = Image.fromarray(raw_rgb[y0:y1, x0:x1], mode="RGB")
    res_mask = np.asarray(crop_mask_img.resize((new_w, new_h), Image.Resampling.NEAREST)) > 127
    res_rgb = np.asarray(crop_rgb_img.resize((new_w, new_h), Image.Resampling.BILINEAR))

    out_mask = np.zeros((h, w), dtype=bool)
    out_rgb = np.full((h, w, 3), 24, dtype=np.uint8)
    out_mask[pad_y : pad_y + new_h, pad_x : pad_x + new_w] = res_mask
    out_rgb[pad_y : pad_y + new_h, pad_x : pad_x + new_w] = res_rgb
    return out_rgb, out_mask


def compute_interior_edge_metrics(
    rend_edges: np.ndarray,
    ref_edges: np.ndarray,
    *,
    tol_px: float = 2.5,
) -> Tuple[float, float]:
    """Return ``(interior_edge_chamfer_px, interior_edge_f1)``."""
    has_rend = bool(np.any(rend_edges))
    has_ref = bool(np.any(ref_edges))
    if not has_rend and not has_ref:
        return 0.0, 1.0
    if not has_rend or not has_ref:
        diag = math.hypot(*rend_edges.shape)
        return 0.25 * diag, 0.0

    from scipy.ndimage import distance_transform_edt

    dt_ref = distance_transform_edt(~ref_edges)
    dt_rend = distance_transform_edt(~rend_edges)
    d_r2ref = dt_ref[rend_edges]
    d_ref2r = dt_rend[ref_edges]

    chamfer_px = 0.5 * (float(np.mean(d_r2ref)) + float(np.mean(d_ref2r)))
    precision = float(np.mean(d_r2ref <= float(tol_px)))
    recall = float(np.mean(d_ref2r <= float(tol_px)))
    f1 = (2.0 * precision * recall / (precision + recall)) if (precision + recall) > 1e-9 else 0.0
    return chamfer_px, f1


def compute_composite_score(
    iou: float,
    interior_edge_f1: float,
    *,
    include_interior_edges: bool = False,
) -> float:
    """Weighted composite score combining outer silhouette IoU and interior edge F1."""
    if not include_interior_edges:
        return float(iou)
    return 0.55 * float(iou) + 0.45 * float(interior_edge_f1)


def paint_interior_edges_on_overlay(
    overlay_rgb: np.ndarray,
    rend_interior: Optional[np.ndarray],
    ref_interior: Optional[np.ndarray],
) -> np.ndarray:
    """Draw rendered (yellow) and missing reference (magenta) interior creases onto overlay."""
    out = overlay_rgb.copy()
    if ref_interior is not None and np.any(ref_interior):
        out[ref_interior] = (255, 105, 180)      # magenta: reference interior crease
    if rend_interior is not None and np.any(rend_interior):
        out[rend_interior] = (255, 220, 60)      # yellow: rendered interior crease
        if ref_interior is not None:
            out[rend_interior & ref_interior] = (180, 255, 120)  # bright lime: matched crease
    return out


def compute_chamfer_metrics(edges_a: np.ndarray, edges_b: np.ndarray) -> Tuple[float, float]:
    """Symmetric Chamfer mean & max edge distance in pixels."""
    has_a, has_b = bool(np.any(edges_a)), bool(np.any(edges_b))
    if not has_a and not has_b:
        return 0.0, 0.0
    if not has_a or not has_b:
        diag = math.hypot(*edges_a.shape)
        return diag, diag
    from scipy.ndimage import distance_transform_edt

    d_ab, d_ba = distance_transform_edt(~edges_b)[edges_a], distance_transform_edt(~edges_a)[edges_b]
    return 0.5 * (float(np.mean(d_ab)) + float(np.mean(d_ba))), max(float(np.max(d_ab)), float(np.max(d_ba)))


def compute_quadrant_errors(rend: np.ndarray, ref: np.ndarray, e_rend: np.ndarray, e_ref: np.ndarray) -> dict[str, dict[str, float]]:
    """Per-quadrant (nose, greenhouse, flank, rear) IoU, missing/excess px, and Chamfer."""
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
    out: dict[str, dict[str, float]] = {}
    for name, (sy, sx) in slices.items():
        ra, rb = rend[sy, sx], ref[sy, sx]
        uni = int(np.count_nonzero(ra | rb))
        ch_px, _ = compute_chamfer_metrics(e_rend[sy, sx], e_ref[sy, sx])
        out[name] = {
            "iou": round(float(np.count_nonzero(ra & rb)) / float(uni) if uni > 0 else 1.0, 6),
            "missing_px": float(np.count_nonzero(rb & ~ra)),
            "excess_px": float(np.count_nonzero(ra & ~rb)),
            "chamfer_edge_px": round(ch_px, 4),
        }
    return out


def compose_overlay_rgb(rend: np.ndarray, ref: np.ndarray, e_rend: np.ndarray, e_ref: np.ndarray) -> np.ndarray:
    """Compose base red/blue/green/cyan silhouette diff RGB overlay."""
    img = np.full((*rend.shape, 3), (20, 22, 28), dtype=np.uint8)
    img[rend & ref] = (46, 204, 113)
    img[ref & ~rend] = (231, 76, 60)
    img[rend & ~ref] = (52, 152, 219)
    img[e_rend | e_ref] = (0, 240, 255)
    return img


def box_mesh_mm(bmin: np.ndarray, bmax: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Axis-aligned box triangle mesh in mm."""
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


def extrude_polygon_mesh_mm(pts_2d: np.ndarray, z0: float, z1: float) -> Tuple[np.ndarray, np.ndarray]:
    """Extrude a 2D polygon in mm between ``z0`` and ``z1`` into a closed triangle mesh."""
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


def subd_result_to_triangles_mm(subd_result: object) -> Optional[Tuple[np.ndarray, np.ndarray]]:
    """Convert a ``SubDMeshResult`` (SI meters, quad/n-gon faces) into mm triangles."""
    verts_raw = getattr(subd_result, "vertices", None)
    faces_raw = getattr(subd_result, "faces", None)
    if verts_raw is None or not faces_raw:
        return None
    verts = np.asarray(verts_raw, dtype=np.float32).reshape(-1, 3) * 1000.0
    tris = []
    for face in faces_raw:
        n = len(face)
        if n < 3:
            continue
        v0 = int(face[0])
        for k in range(1, n - 1):
            tris.append((v0, int(face[k]), int(face[k + 1])))
    if not tris:
        return None
    return verts, np.asarray(tris, dtype=np.int32)


__all__ = [
    "box_mesh_mm",
    "compose_overlay_rgb",
    "compute_chamfer_metrics",
    "compute_composite_score",
    "compute_interior_edge_metrics",
    "compute_quadrant_errors",
    "erode_mask",
    "extract_reference_interior_edges",
    "extract_rendered_interior_edges",
    "extrude_polygon_mesh_mm",
    "load_reference_image_and_mask",
    "paint_interior_edges_on_overlay",
    "subd_result_to_triangles_mm",
]
