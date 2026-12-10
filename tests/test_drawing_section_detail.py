"""Tests for pure-Python engineering drawing section-cut & detail view generators."""

from __future__ import annotations

import math
import subprocess
import sys
import xml.etree.ElementTree as ET

import numpy as np
import pytest

from kenforma.drawing.section_detail import (
    DetailViewResult,
    SectionViewResult,
    generate_detail_view,
    generate_mesh_section_view,
)


def _cube_mesh(size_mm: float = 20.0):
    s = float(size_mm)
    verts = np.array([
        [0, 0, 0], [s, 0, 0], [s, s, 0], [0, s, 0],
        [0, 0, s], [s, 0, s], [s, s, s], [0, s, s],
    ], dtype=np.float64)
    tris = np.array([
        [0, 2, 1], [0, 3, 2],
        [4, 5, 6], [4, 6, 7],
        [0, 1, 5], [0, 5, 4],
        [2, 3, 7], [2, 7, 6],
        [0, 4, 7], [0, 7, 3],
        [1, 2, 6], [1, 6, 5],
    ], dtype=np.int64)
    return verts, tris


def test_cube_midplane_and_oblique_section_area_and_hatching():
    verts, tris = _cube_mesh(20.0)

    # 1. Z=10 midplane slice -> exact 20x20 = 400 mm^2 square cross-section
    sec_z = generate_mesh_section_view(
        verts, tris,
        plane_origin_mm=(10.0, 10.0, 10.0),
        plane_normal=(0.0, 0.0, 1.0),
        hatch_spacing_mm=3.0,
        hatch_angle_deg=45.0,
        section_label='A',
    )
    assert isinstance(sec_z, SectionViewResult)
    assert sec_z.area_mm2 == pytest.approx(400.0, rel=1e-6)
    assert len(sec_z.hatch_lines_mm) > 0
    svg = sec_z.to_svg()
    root = ET.fromstring(svg)
    assert root.tag.endswith('svg')
    assert 'SECTION A-A' in svg
    assert sec_z.to_dict()['area_mm2'] == pytest.approx(400.0, abs=1e-4)

    # 2. 45-deg diagonal oblique slice through cube center -> 20 x (20*sqrt(2)) = 400*sqrt(2) mm^2
    sec_diag = generate_mesh_section_view(
        verts, tris,
        plane_origin_mm=(10.0, 10.0, 10.0),
        plane_normal=(1.0, 0.0, 1.0),
        hatch_spacing_mm=3.0,
        section_label='B',
    )
    assert sec_diag.area_mm2 == pytest.approx(400.0 * math.sqrt(2.0), rel=1e-6)
    assert len(sec_diag.hatch_lines_mm) > 0


def test_detail_view_exact_circle_clipping_and_magnification():
    # Horizontal line from (-20, 0) to (+20, 0) clipped by circle centered at (0, 0), R=5, scale=3x
    # Clipped segment is (-5, 0) -> (+5, 0), magnified to (-15, 0) -> (+15, 0) (length 30 mm)
    segs = [
        ((-20.0, 0.0), (20.0, 0.0)),
        ((50.0, 50.0), (60.0, 50.0)),  # completely outside -> dropped
    ]
    det = generate_detail_view(segs, center_xy_mm=(0.0, 0.0), radius_mm=5.0, scale=3.0, detail_label='B')
    assert isinstance(det, DetailViewResult)
    assert len(det.clipped_segments_mm) == 1
    p0, p1 = det.clipped_segments_mm[0]
    assert p0 == pytest.approx((-15.0, 0.0), abs=1e-6)
    assert p1 == pytest.approx((15.0, 0.0), abs=1e-6)
    assert det.to_dict()['n_segments'] == 1

    svg = det.to_svg()
    root = ET.fromstring(svg)
    assert root.tag.endswith('svg')
    assert 'DETAIL B' in svg and '3:1' in svg


def test_invalid_inputs_refused():
    verts, tris = _cube_mesh(10.0)
    with pytest.raises(ValueError, match='does not intersect'):
        generate_mesh_section_view(verts, tris, (0.0, 0.0, 50.0), (0.0, 0.0, 1.0))
    with pytest.raises(ValueError, match='non-zero'):
        generate_mesh_section_view(verts, tris, (0.0, 0.0, 5.0), (0.0, 0.0, 0.0))
    with pytest.raises(ValueError, match='radius_mm'):
        generate_detail_view([], (0.0, 0.0), radius_mm=-2.0)
    with pytest.raises(ValueError, match='scale'):
        generate_detail_view([], (0.0, 0.0), radius_mm=5.0, scale=0.0)


def test_zero_occ_qt_import_probe():
    code = (
        'import sys\n'
        'from kenforma.drawing.section_detail import generate_mesh_section_view, generate_detail_view\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout
