"""Tests for unified surface modeling controls suite (Sprint 104 Track 1)."""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from kenforma.features.surface_controls_suite import (
    extend_surface_g1_occ,
    extract_mid_surface_occ,
    filled_n_sided_surface_occ,
    flatten_developable_surface,
    knit_surfaces_occ,
    trim_and_untrim_surface_occ,
)
from kenforma.units import mm


def test_flatten_developable_cylinder_and_cone() -> None:
    cyl = flatten_developable_surface('cylinder', radius=40.0 * mm, height=60.0 * mm, arc_angle_deg=180.0)
    assert cyl.is_developable is True
    assert cyl.max_strain_pct == 0.0
    assert cyl.flat_width_mm == pytest.approx(40.0 * math.pi)
    assert cyl.area_flat_mm2 == pytest.approx(cyl.area_3d_mm2)

    cone = flatten_developable_surface('cone', radius=50.0 * mm, top_radius=20.0 * mm, height=40.0 * mm)
    assert cone.is_developable is True
    assert cone.flat_height_mm == pytest.approx(50.0)
    assert cone.area_flat_mm2 == pytest.approx(cone.area_3d_mm2)


@pytest.mark.occ
def test_surface_controls_knit_trim_extend_fill_midsurface() -> None:
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    box = BRepPrimAPI_MakeBox(40.0, 30.0, 20.0).Shape()
    faces = []
    exp = TopExp_Explorer(box, TopAbs_FACE)
    while exp.More():
        faces.append(exp.Current())
        exp.Next()

    knitted = knit_surfaces_occ(faces, try_make_solid=True)
    assert knitted.is_valid is True
    assert knitted.n_input_faces == 6
    assert knitted.n_free_edges == 0
    assert knitted.upgraded_to_solid is True
    assert knitted.volume_mm3 == pytest.approx(24_000.0, rel=1e-4)

    trimmed, untrimmed = trim_and_untrim_surface_occ()
    assert trimmed.is_valid and untrimmed.is_valid
    assert untrimmed.surface_area_mm2 == pytest.approx(8000.0)
    assert trimmed.surface_area_mm2 < untrimmed.surface_area_mm2

    ext = extend_surface_g1_occ(base_width=80.0 * mm, base_height=60.0 * mm, extend_u=20.0 * mm)
    assert ext.is_valid is True
    assert ext.surface_area_mm2 == pytest.approx(6000.0)

    pent = filled_n_sided_surface_occ(n_sides=5, radius=30.0 * mm)
    assert pent.is_valid is True
    assert pent.surface_area_mm2 > 2000.0

    mid = extract_mid_surface_occ(plate_width=100.0 * mm, plate_depth=50.0 * mm, wall_thickness=4.0 * mm)
    assert mid.is_valid is True
    assert mid.surface_area_mm2 == pytest.approx(5000.0)
    assert mid.bbox_mm[2] == pytest.approx(2.0, abs=1e-3)


def test_surface_controls_zero_occ_and_sketch_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.features.surface_controls_suite import flatten_developable_surface\n'
        'r = flatten_developable_surface("cylinder")\n'
        'assert r.is_developable\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
