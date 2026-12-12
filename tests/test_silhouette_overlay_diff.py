"""Tests for headless multi-view silhouette renderer and edge-overlay diff."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image
import pytest

from kenforma.color import ColorRegistry
from kenforma.gpu.silhouette_diff import (
    CameraSpec,
    PRESET_CAMERAS,
    compare_part_silhouette,
    render_part_views,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _make_block_part(width_mm: float, length_mm: float, height_mm: float, *, x0: float = 0.0) -> Part:
    part = Part(
        name="block",
        units=UnitSystem("mm", "degree"),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def prof(sk):
        sk.polyline(
            [
                (x0 * mm, 0.0 * mm),
                ((x0 + length_mm) * mm, 0.0 * mm),
                ((x0 + length_mm) * mm, width_mm * mm),
                (x0 * mm, width_mm * mm),
            ],
            name="outline",
        )
        return sk

    part.extrude(prof, depth=height_mm * mm, name="Body")
    return part


def test_identical_silhouette_has_perfect_iou_and_zero_chamfer(tmp_path: Path):
    part = _make_block_part(80.0, 160.0, 50.0)
    cam = CameraSpec(name="side", azimuth_deg=90.0, elevation_deg=0.0, width=256, height=192)

    rendered = render_part_views(part, views=(cam,), use_occ=False)["side"]
    assert rendered.silhouette.shape == (192, 256)
    assert int(np.count_nonzero(rendered.silhouette)) > 1000

    ref_png = tmp_path / "ref_side.png"
    Image.fromarray(rendered.rgb, mode="RGB").save(ref_png)
    overlay_png = tmp_path / "diff_identical.png"
    metrics_path = tmp_path / "metrics.json"

    report = part.compare_silhouette(
        ref_png,
        camera=cam,
        overlay_out=overlay_png,
        metrics_json=metrics_path,
        use_occ=False,
    )
    assert report.iou >= 0.99
    assert report["iou"] >= 0.99
    assert report.chamfer_edge_px <= 1.0
    assert report.max_contour_err_mm <= 1.0
    assert set(report.region_errors.keys()) == {"nose", "greenhouse", "flank", "rear"}
    assert overlay_png.exists()
    assert metrics_path.exists()

    loaded = json.loads(metrics_path.read_text(encoding="utf-8"))
    assert loaded["iou"] >= 0.99
    assert "region_errors" in loaded


def test_modified_geometry_reports_red_blue_delta_and_quadrant_errors(tmp_path: Path):
    cam = CameraSpec(
        name="side",
        azimuth_deg=90.0,
        elevation_deg=0.0,
        width=256,
        height=192,
        bounds_min=(-20.0, -10.0, -10.0),
        bounds_max=(220.0, 90.0, 100.0),
    )
    ref_part = _make_block_part(80.0, 160.0, 50.0, x0=0.0)
    mod_part = _make_block_part(80.0, 160.0, 75.0, x0=35.0)

    ref_vr = render_part_views(ref_part, views=(cam,), use_occ=False)["side"]
    ref_png = tmp_path / "ref_concept.png"
    Image.fromarray(ref_vr.rgb, mode="RGB").save(ref_png)
    overlay_png = tmp_path / "diff_modified.png"

    report = mod_part.compare_silhouette(
        ref_png,
        camera=cam,
        overlay_out=overlay_png,
        use_occ=False,
    )
    assert report.iou < 0.90
    assert report.chamfer_edge_px > 1.0
    assert report.max_contour_err_mm > 1.0
    assert any(q["missing_px"] > 0 for q in report.region_errors.values())
    assert any(q["excess_px"] > 0 for q in report.region_errors.values())

    img = np.asarray(Image.open(overlay_png))
    assert img.shape == (192, 256, 3)
    # Red (231, 76, 60) = missing volume, Blue (52, 152, 219) = excess volume, Green (46, 204, 113) = match
    red_px = np.count_nonzero((img[:, :, 0] == 231) & (img[:, :, 1] == 76) & (img[:, :, 2] == 60))
    blue_px = np.count_nonzero((img[:, :, 0] == 52) & (img[:, :, 1] == 152) & (img[:, :, 2] == 219))
    green_px = np.count_nonzero((img[:, :, 0] == 46) & (img[:, :, 1] == 204) & (img[:, :, 2] == 113))
    assert red_px > 100
    assert blue_px > 100
    assert green_px > 100


def test_multiview_rendering_and_strip_overlay(tmp_path: Path):
    part = _make_block_part(70.0, 150.0, 45.0)
    views = ("front_34", "side", "rear_34", "top")
    renders = render_part_views(part, views=views, use_occ=False)
    assert set(renders.keys()) == set(views)
    for name in views:
        assert int(np.count_nonzero(renders[name].silhouette)) > 500

    ref_map = {name: renders[name].silhouette for name in views}
    strip_png = tmp_path / "multiview_strip.png"
    report = compare_part_silhouette(
        part,
        ref_map,
        views=views,
        overlay_out=strip_png,
        use_occ=False,
    )
    assert report.iou >= 0.99
    assert set(report.views.keys()) == set(views)
    img = np.asarray(Image.open(strip_png))
    assert img.shape == (PRESET_CAMERAS["front_34"].height, 4 * PRESET_CAMERAS["front_34"].width, 3)


def test_rgba_alpha_mask_and_invalid_view_refusal(tmp_path: Path):
    part = _make_block_part(60.0, 120.0, 40.0)
    cam = CameraSpec(name="front_34", width=160, height=120)
    vr = render_part_views(part, views=(cam,), use_occ=False)["front_34"]

    rgba = np.zeros((120, 160, 4), dtype=np.uint8)
    rgba[vr.silhouette] = (200, 180, 160, 255)
    rgba_path = tmp_path / "ref_alpha.png"
    Image.fromarray(rgba, mode="RGBA").save(rgba_path)

    report = part.compare_silhouette(rgba_path, camera=cam, use_occ=False)
    assert report.iou >= 0.99

    with pytest.raises(ValueError, match="Unknown view"):
        render_part_views(part, views=("isometric_fake",), use_occ=False)


@pytest.mark.occ
def test_occ_tessellated_silhouette_diff(tmp_path: Path):
    pytest.importorskip("OCC.Core.BRepPrimAPI", reason="pythonocc-core required")
    part = _make_block_part(60.0, 120.0, 35.0)
    cam = CameraSpec(name="front_34", width=192, height=144)
    vr = render_part_views(part, views=(cam,), use_occ=True)["front_34"]
    assert int(np.count_nonzero(vr.silhouette)) > 500

    ref_png = tmp_path / "occ_ref.png"
    Image.fromarray(vr.rgb, mode="RGB").save(ref_png)
    report = part.compare_silhouette(ref_png, camera=cam, use_occ=True)
    assert report.iou >= 0.99
    assert report.chamfer_edge_px <= 1.0
