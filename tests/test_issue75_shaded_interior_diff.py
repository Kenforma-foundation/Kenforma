"""Tests for Issue #75 Feature 1: shaded interior-edge diff & tight-crop reference."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image
import pytest

from kenforma.color import ColorRegistry
from kenforma.gpu.silhouette_diff import (
    CameraSpec,
    compare_part_silhouette,
    render_part_views,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _box_mesh(x0: float, x1: float, y0: float, y1: float, z0: float, z1: float) -> tuple[np.ndarray, np.ndarray]:
    v = np.array(
        [
            [x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
            [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1],
        ],
        dtype=np.float32,
    )
    f = np.array(
        [
            [0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7],
            [0, 1, 5], [0, 5, 4], [2, 3, 7], [2, 7, 6],
            [1, 2, 6], [1, 6, 5], [3, 0, 4], [3, 4, 7],
        ],
        dtype=np.int32,
    )
    return v, f


def _merge_meshes(parts: list[tuple[np.ndarray, np.ndarray]]) -> tuple[np.ndarray, np.ndarray]:
    vs, fs, off = [], [], 0
    for v, f in parts:
        vs.append(v)
        fs.append(f + off)
        off += int(v.shape[0])
    return np.vstack(vs), np.vstack(fs)


def _featureless_wedge_mesh() -> tuple[np.ndarray, np.ndarray]:
    """Single smooth featureless slab (outer silhouette matches recessed hull)."""
    return _box_mesh(0.0, 200.0, -90.0, 90.0, 0.0, 70.0)


def _recessed_nose_hull_mesh() -> tuple[np.ndarray, np.ndarray]:
    """Same outer silhouette plus raised hood/side ridges forming recessed pockets & scoop."""
    base = _box_mesh(0.0, 200.0, -90.0, 90.0, 0.0, 70.0)
    # Interior raised cowl / fang ribs & recessed hood extractor surround (inside outer silhouette)
    left_rib = _box_mesh(25.0, 175.0, -78.0, -52.0, 68.0, 86.0)
    right_rib = _box_mesh(25.0, 175.0, 52.0, 78.0, 68.0, 86.0)
    center_scoop = _box_mesh(55.0, 145.0, -28.0, 28.0, 68.0, 84.0)
    nose_fang_l = _box_mesh(195.0, 206.0, -70.0, -35.0, 15.0, 55.0)
    nose_fang_r = _box_mesh(195.0, 206.0, 35.0, 70.0, 15.0, 55.0)
    return _merge_meshes([base, left_rib, right_rib, center_scoop, nose_fang_l, nose_fang_r])


def test_featureless_wedge_penalized_on_interior_edges_despite_high_outer_iou(tmp_path: Path):
    """Acceptance Criterion 1: outer IoU > 0.85, yet interior edges clearly penalize the wedge."""
    cam = CameraSpec(name="front_34", azimuth_deg=35.0, elevation_deg=24.0, width=256, height=192)
    recessed = _recessed_nose_hull_mesh()
    wedge = _featureless_wedge_mesh()

    ref_vr = render_part_views(recessed, views=(cam,), use_occ=False)["front_34"]
    assert ref_vr.normals is not None and ref_vr.normals.shape == (192, 256, 3)
    assert ref_vr.interior_edges is not None
    assert int(np.count_nonzero(ref_vr.interior_edges)) > 80

    ref_png = tmp_path / "concept_recessed.png"
    Image.fromarray(ref_vr.rgb, mode="RGB").save(ref_png)

    recessed_overlay = tmp_path / "recessed_overlay.png"
    wedge_overlay = tmp_path / "wedge_overlay.png"
    wedge_json = tmp_path / "wedge_metrics.json"

    recessed_rep = compare_part_silhouette(
        recessed,
        ref_png,
        camera=cam,
        mode="shaded_edges",
        overlay_out=recessed_overlay,
        use_occ=False,
    )
    wedge_rep = compare_part_silhouette(
        wedge,
        ref_png,
        camera=cam,
        mode="shaded_edges",
        overlay_out=wedge_overlay,
        metrics_json=wedge_json,
        use_occ=False,
    )

    # Outer 2D IoU alone is high (> 0.85), proving why binary mask diff is insufficient
    assert wedge_rep.iou > 0.85
    # Interior-edge metrics clearly distinguish the recessed hull from the featureless wedge
    assert recessed_rep.iou >= 0.98
    assert recessed_rep.interior_edge_f1 >= 0.80
    assert wedge_rep.interior_edge_f1 < recessed_rep.interior_edge_f1 - 0.20
    assert wedge_rep.interior_edge_chamfer_px > recessed_rep.interior_edge_chamfer_px + 2.0
    assert wedge_rep.composite_score < recessed_rep.composite_score - 0.10

    # Verify overlay PNG contains interior crease markers and JSON has new fields
    ov_img = np.asarray(Image.open(wedge_overlay))
    assert ov_img.shape == (192, 256, 3)
    has_magenta = np.any((ov_img[:, :, 0] == 255) & (ov_img[:, :, 1] == 105) & (ov_img[:, :, 2] == 180))
    assert has_magenta

    data = json.loads(wedge_json.read_text(encoding="utf-8"))
    for key in ("iou", "chamfer_edge_px", "interior_edge_chamfer_px", "interior_edge_f1", "composite_score"):
        assert key in data


def test_tight_crop_reference_aligns_asymmetrically_padded_rgba(tmp_path: Path):
    """Asymmetrically padded RGBA cutout auto-aligns with CameraSpec.margin when tight_crop_reference=True."""
    cam = CameraSpec(name="side", azimuth_deg=90.0, elevation_deg=0.0, width=240, height=180, margin=0.08)
    hull = _featureless_wedge_mesh()
    vr = render_part_views(hull, views=(cam,), use_occ=False)["side"]

    # Embed silhouette in bottom-left corner of a large asymmetrically padded RGBA canvas
    canvas = np.zeros((420, 560, 4), dtype=np.uint8)
    ys, xs = np.nonzero(vr.silhouette)
    sub_rgb = vr.rgb[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
    sub_mask = vr.silhouette[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
    sh, sw = sub_mask.shape
    y_off, x_off = 220, 20
    canvas[y_off : y_off + sh, x_off : x_off + sw, :3] = sub_rgb
    canvas[y_off : y_off + sh, x_off : x_off + sw, 3] = np.where(sub_mask, 255, 0)

    padded_png = tmp_path / "padded_concept.png"
    Image.fromarray(canvas, mode="RGBA").save(padded_png)

    rep_cropped = compare_part_silhouette(
        hull, padded_png, camera=cam, tight_crop_reference=True, use_occ=False
    )
    rep_uncropped = compare_part_silhouette(
        hull, padded_png, camera=cam, tight_crop_reference=False, use_occ=False
    )
    assert rep_cropped.iou >= 0.94
    assert rep_uncropped.iou < 0.50


def test_part_compare_silhouette_forwards_shaded_edges_and_rejects_bad_mode(tmp_path: Path):
    part = Part(
        name="wedge",
        units=UnitSystem("mm", "degree"),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def prof(sk):
        sk.polyline(
            [(0.0 * mm, 0.0 * mm), (120.0 * mm, 0.0 * mm), (120.0 * mm, 60.0 * mm), (0.0 * mm, 60.0 * mm)],
            name="outline",
        )
        return sk

    part.extrude(prof, depth=40.0 * mm, name="Body")
    cam = CameraSpec(name="front_34", width=192, height=144)
    vr = render_part_views(part, views=(cam,), use_occ=False)["front_34"]
    ref_png = tmp_path / "part_ref.png"
    Image.fromarray(vr.rgb, mode="RGB").save(ref_png)

    rep = part.compare_silhouette(ref_png, camera=cam, include_interior_edges=True, use_occ=False)
    assert rep.iou >= 0.98
    assert "interior_edge_f1" in rep
    assert "composite_score" in rep

    with pytest.raises(ValueError, match="Unsupported mode"):
        part.compare_silhouette(ref_png, camera=cam, mode="wireframe_invalid", use_occ=False)
