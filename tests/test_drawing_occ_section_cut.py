"""Tests for real OCC B-Rep 2D section-cut slicer and hatched SVG bridge."""

from __future__ import annotations

import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

from kenforma.drawing.occ_section_cut import OCCSectionCutResult, slice_occ_shape_section


def test_zero_occ_qt_opengl_import_probe():
    code = (
        'import sys\n'
        'from kenforma.drawing.occ_section_cut import OCCSectionCutResult, slice_occ_shape_section\n'
        'assert OCCSectionCutResult is not None and callable(slice_occ_shape_section)\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout


def test_refuses_none_shape_and_invalid_parameters():
    with pytest.raises(ValueError, match='shape must not be None'):
        slice_occ_shape_section(None, [0.0, 0.0, 0.0], [0.0, 0.0, 1.0])

    with pytest.raises(ValueError, match='linear_deflection_mm'):
        slice_occ_shape_section(object(), [0.0, 0.0, 0.0], [0.0, 0.0, 1.0], linear_deflection_mm=0.0)

    with pytest.raises(ValueError, match='linear_deflection_mm'):
        slice_occ_shape_section(object(), [0.0, 0.0, 0.0], [0.0, 0.0, 1.0], linear_deflection_mm=-0.5)

    with pytest.raises(ValueError, match='hatch_spacing_mm'):
        slice_occ_shape_section(object(), [0.0, 0.0, 0.0], [0.0, 0.0, 1.0], hatch_spacing_mm=0.0)

    with pytest.raises(ValueError, match='plane_normal'):
        slice_occ_shape_section(object(), [0.0, 0.0, 0.0], [0.0, 0.0, 0.0])

    with pytest.raises(ValueError, match='section_label'):
        slice_occ_shape_section(object(), [0.0, 0.0, 0.0], [0.0, 0.0, 1.0], section_label='   ')


@pytest.mark.occ
def test_occ_solid_box_section_cut_exact_area_and_svg(tmp_path):
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox

    box = BRepPrimAPI_MakeBox(20.0, 30.0, 10.0).Shape()
    res = slice_occ_shape_section(
        box,
        plane_origin_mm=[0.0, 0.0, 5.0],
        plane_normal=[0.0, 0.0, 1.0],
        section_label='A',
        hatch_spacing_mm=3.0,
        hatch_angle_deg=45.0,
        linear_deflection_mm=0.1,
    )
    assert isinstance(res, OCCSectionCutResult)
    assert res.section_label == 'A'
    assert res.area_mm2 == pytest.approx(600.0, rel=1e-4)
    assert res.segment_count >= 4
    assert res.hatch_line_count > 0
    assert res.triangle_count >= 12
    assert 'SECTION A-A' in res.svg

    root = ET.fromstring(res.svg)
    assert root.tag.endswith('svg')

    d = res.to_dict()
    assert d['section_label'] == 'A'
    assert d['area_mm2'] == pytest.approx(600.0, rel=1e-4)
    assert d['has_svg'] is True

    svg_path = res.write_svg(tmp_path / 'nested' / 'section_a.svg')
    assert svg_path.is_file()
    written = svg_path.read_text(encoding='utf-8')
    assert written == res.svg
    assert ET.fromstring(written).tag.endswith('svg')


@pytest.mark.occ
def test_occ_hollow_tube_section_cut_exact_net_area():
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    outer = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), gp_Pnt(30.0, 30.0, 10.0)).Shape()
    inner = BRepPrimAPI_MakeBox(gp_Pnt(5.0, 5.0, -1.0), gp_Pnt(25.0, 25.0, 11.0)).Shape()
    hollow_tube = BRepAlgoAPI_Cut(outer, inner).Shape()

    res = slice_occ_shape_section(
        hollow_tube,
        plane_origin_mm=[0.0, 0.0, 5.0],
        plane_normal=[0.0, 0.0, 1.0],
        section_label='B',
        hatch_spacing_mm=2.5,
        hatch_angle_deg=45.0,
        linear_deflection_mm=0.1,
    )
    assert res.section_label == 'B'
    assert res.area_mm2 == pytest.approx(500.0, rel=1e-4)
    assert res.segment_count >= 8
    assert res.hatch_line_count > 0
    assert 'SECTION B-B' in res.svg
    assert ET.fromstring(res.svg).tag.endswith('svg')
