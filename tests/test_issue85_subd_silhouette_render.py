"""Regression tests for Issue #85 (subd_hull silhouette render) & #89 (dict subscripting)."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image
import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry.subd_cage import SubDCage
from kenforma.gpu.silhouette_diff import CameraSpec, render_part_views
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _make_wedge_cage() -> SubDCage:
    """Asymmetric convex wedge cage (tapered low nose at +X, taller tail at -X)."""
    verts = [
        (0.0, -90.0, 0.0), (240.0, -80.0, 0.0), (240.0, 80.0, 0.0), (0.0, 90.0, 0.0),
        (0.0, -85.0, 90.0), (240.0, -70.0, 48.0), (240.0, 70.0, 48.0), (0.0, 85.0, 90.0),
    ]
    faces = [
        (0, 3, 2, 1),  # bottom
        (4, 5, 6, 7),  # top / hood-roof
        (0, 1, 5, 4),  # -Y flank
        (2, 3, 7, 6),  # +Y flank
        (1, 2, 6, 5),  # +X nose
        (3, 0, 4, 7),  # -X rear
    ]
    return SubDCage(verts, faces)


def _make_sculpted_cage() -> SubDCage:
    """Same outer wedge envelope with recessed nose grille + sunken hood scoop."""
    cage = _make_wedge_cage()
    # Recessed nose grille cavity on +X face (face 4)
    cage.inset_faces([4], distance_mm=10.0, tag="grille_bezel")
    cage.extrude_faces(cage.last_inset_faces, offset_vec_mm=(-32.0, 0.0, 0.0), crease=1.0, tag="grille_mesh")
    # Sunken hood/roof scoop on top face (face 1)
    cage.inset_faces([1], distance_mm=22.0, tag="hood_bezel")
    cage.extrude_faces(cage.last_inset_faces, offset_vec_mm=(0.0, 0.0, -22.0), crease=1.0, tag="hood_scoop")
    return cage


def _build_subd_part(cage: SubDCage, *, name: str = "Hull", to_brep: bool = False) -> Part:
    part = Part(
        name=name,
        units=UnitSystem("mm", "degree"),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    part.subd_hull(cage=cage, subdivisions=1, to_brep=to_brep, name="MasterHull")
    return part


def test_subd_hull_renders_actual_mesh_and_distinguishes_sculpted_from_wedge(tmp_path: Path):
    """Issue #85 (pure-Python path): subd_hull must not fall back to a rectangular bbox."""
    wedge_part = _build_subd_part(_make_wedge_cage(), name="wedge", to_brep=False)
    sculpted_part = _build_subd_part(_make_sculpted_cage(), name="sculpted", to_brep=False)

    # front_34 and rear_34 must differ for an asymmetric sloped wedge
    views = render_part_views(sculpted_part, views=("front_34", "rear_34"), use_occ=False)
    assert not np.array_equal(views["front_34"].silhouette, views["rear_34"].silhouette)

    cam = CameraSpec(name="front_34", azimuth_deg=35.0, elevation_deg=24.0, width=256, height=192)
    ref_vr = render_part_views(sculpted_part, views=(cam,), use_occ=False)["front_34"]
    assert ref_vr.interior_edges is not None
    assert int(np.count_nonzero(ref_vr.interior_edges)) > 50

    ref_png = tmp_path / "sculpted_ref.png"
    Image.fromarray(ref_vr.rgb, mode="RGB").save(ref_png)
    overlay_png = tmp_path / "diff_shaded.png"

    sculpted_metrics = sculpted_part.compare_silhouette(
        ref_png, camera=cam, mode="shaded_edges", tight_crop_reference=True, use_occ=False
    )
    wedge_metrics = wedge_part.compare_silhouette(
        ref_png,
        camera=cam,
        mode="shaded_edges",
        tight_crop_reference=True,
        overlay_out=overlay_png,
        use_occ=False,
    )

    # Must NOT produce identical metrics!
    assert sculpted_metrics["interior_edge_f1"] > wedge_metrics["interior_edge_f1"] + 0.15
    assert wedge_metrics["interior_edge_chamfer_px"] > sculpted_metrics["interior_edge_chamfer_px"] + 1.5
    assert sculpted_metrics["composite_score"] > wedge_metrics["composite_score"] + 0.08
    assert overlay_png.exists()

    # Issue #89: dict-subscriptable SilhouetteDiffReport
    assert "iou" in wedge_metrics
    assert "interior_edge_f1" in wedge_metrics
    assert wedge_metrics["iou"] == pytest.approx(wedge_metrics.iou, abs=1e-5)
    assert wedge_metrics.get("composite_score") == pytest.approx(wedge_metrics.composite_score, abs=1e-5)
    assert "composite_score" in set(wedge_metrics.keys())
    as_dict = dict(wedge_metrics)
    assert as_dict["iou"] == wedge_metrics["iou"]


@pytest.mark.occ
def test_occ_subd_hull_with_cut_extrude_wheel_arch_renders_post_boolean_brep(tmp_path: Path):
    """Issue #85 (live OCC path): tessellates post-boolean OCC B-Rep including wheel-arch cut."""
    pytest.importorskip("OCC.Core.BRepPrimAPI", reason="pythonocc-core required")

    uncut = _build_subd_part(_make_sculpted_cage(), name="uncut_hull", to_brep=True)
    cut_part = _build_subd_part(_make_sculpted_cage(), name="cut_hull", to_brep=True)

    # Cut a deep wheel-arch / notch through the side of the hull
    @cut_part.sketch(cut_part.XZ_plane)
    def arch_sk(sk):
        sk.polyline(
            [
                (85.0 * mm, -5.0 * mm),
                (155.0 * mm, -5.0 * mm),
                (155.0 * mm, 45.0 * mm),
                (85.0 * mm, 45.0 * mm),
            ],
            name="arch",
        )
        return sk

    cut_part.cut_extrude(arch_sk, depth=220.0 * mm, symmetric=True, name="WheelArchCut")

    cam = CameraSpec(
        name="side",
        azimuth_deg=90.0,
        elevation_deg=0.0,
        width=256,
        height=192,
        bounds_min=(-10.0, -100.0, -10.0),
        bounds_max=(250.0, 100.0, 100.0),
    )
    uncut_vr = render_part_views(uncut, views=(cam,), use_occ=True)["side"]
    cut_vr = render_part_views(cut_part, views=(cam,), use_occ=True)["side"]

    # Wheel-arch cut must visibly remove silhouette pixels from the side view
    assert int(np.count_nonzero(cut_vr.silhouette)) < int(np.count_nonzero(uncut_vr.silhouette)) - 400

    ref_png = tmp_path / "uncut_side.png"
    Image.fromarray(uncut_vr.rgb, mode="RGB").save(ref_png)
    diff_png = tmp_path / "wheel_arch_diff.png"
    metrics = cut_part.compare_silhouette(
        ref_png, camera=cam, mode="shaded_edges", overlay_out=diff_png, use_occ=True
    )
    assert metrics["iou"] < 0.96
    assert diff_png.exists()
