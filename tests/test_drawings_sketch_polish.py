"""Tests for ASME/ISO drawing templates, DXF R2013 native DIMENSION export, and sketch curvature combs."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.drawing import (
    ASME_Y14_5,
    BOMRow,
    DXFDimensionSpec,
    DrawingTemplate,
    ISO_128,
    RevisionRow,
    STANDARD_SHEET_SIZES_MM,
    TitleBlockSpec,
    ViewPlacementSpec,
    export_dxf2013_dimensions,
    resolve_standards_pack,
)
from kenforma.sketch import (
    CurvatureCombResult,
    CurvatureSample,
    Sketch,
    compute_curvature_comb,
)
from kenforma.units import degree, inch, mm


# ── Standards Packs & Drawing Templates ──────────────────────────────────────

def test_standards_packs_and_sheet_sizes():
    assert ASME_Y14_5.projection == 'third_angle'
    assert ASME_Y14_5.default_unit == 'inch'
    assert ISO_128.projection == 'first_angle'
    assert ISO_128.default_unit == 'mm'
    assert resolve_standards_pack('asme-y14.5') is ASME_Y14_5
    assert resolve_standards_pack('iso_128') is ISO_128
    for size in ('A', 'B', 'C', 'D', 'E', 'A4', 'A3', 'A2', 'A1', 'A0'):
        w, h = STANDARD_SHEET_SIZES_MM[size]
        assert w > h > 0


def test_drawing_template_kendraw_and_config_views():
    tpl = DrawingTemplate(
        standard=ISO_128,
        sheet_size='A3',
        scale='1:2',
        title_block=TitleBlockSpec(
            title='Mounting Bracket',
            part_number='BRK-100',
            revision='B',
            author='Kenforma',
            material='AL 6061-T6',
        ),
        revisions=[RevisionRow('A', 'Initial release', 'AD', '2026-12-01')],
        bom_rows=[BOMRow(1, 'BRK-100', 'Bracket body', 2, '6061-T6')],
        views=[
            ViewPlacementSpec('Front', 'front', 120.0, 180.0),
            ViewPlacementSpec('ISO_Heavy', 'iso', 310.0, 180.0, configuration_name='heavy_duty'),
        ],
    )
    src = tpl.generate_kendraw('parts/bracket.kenforma', configuration_name='standard')
    assert src == tpl.generate_kendraw('parts/bracket.kenforma', configuration_name='standard')
    assert "STANDARD = 'ISO_128'" in src
    assert "PROJECTION = 'first_angle'" in src
    assert "DEFAULT_CONFIGURATION = 'standard'" in src
    assert "'configuration_name': 'standard'" in src
    assert "'configuration_name': 'heavy_duty'" in src
    assert 'REVISION_TABLE' in src and 'BOM_TABLE' in src

    asme_tpl = DrawingTemplate(standard='ASME_Y14_5', sheet_size='B')
    asme_src = asme_tpl.generate_kendraw('parts/flange.kenforma')
    assert "Sheet.B(scale='1:1')" in asme_src
    payload = json.loads(json.dumps(tpl.to_dict()))
    assert payload['sheet_size'] == 'A3'
    assert payload['title_block']['projection'] == 'first_angle'


# ── DXF R2013 (AC1027) Native DIMENSION Export ───────────────────────────────

def test_dxf2013_all_five_dimension_types_and_insunits(tmp_path):
    dims = [
        DXFDimensionSpec('linear', (0 * mm, 0 * mm), (50 * mm, 10 * mm), (25 * mm, -8 * mm), angle=0 * degree),
        DXFDimensionSpec('aligned', (0 * mm, 0 * mm), (30 * mm, 40 * mm), (15 * mm, 25 * mm)),
        DXFDimensionSpec('radial', (10 * mm, 10 * mm), (25 * mm, 10 * mm), (18 * mm, 10 * mm), override_text='R15'),
        DXFDimensionSpec('diametric', (0 * mm, 0 * mm), (20 * mm, 0 * mm), (10 * mm, 0 * mm)),
        DXFDimensionSpec('angular', (0 * mm, 0 * mm), (10 * mm, 0 * mm), (5 * mm, 5 * mm), p3=(0 * mm, 10 * mm)),
    ]
    assert dims[0].measured_value == pytest.approx(50.0, rel=1e-9)
    assert dims[1].measured_value == pytest.approx(50.0, rel=1e-9)
    assert dims[2].measured_value == pytest.approx(15.0, rel=1e-9)
    assert dims[3].measured_value == pytest.approx(20.0, rel=1e-9)
    assert dims[4].measured_value == pytest.approx(90.0, rel=1e-9)

    out_file = tmp_path / 'dims_r2013.dxf'
    dxf_mm = export_dxf2013_dimensions(dims, units='mm', output_path=out_file)
    assert out_file.read_text(encoding='utf-8') == dxf_mm
    assert '$ACADVER\n1\nAC1027' in dxf_mm
    assert '$INSUNITS\n70\n4' in dxf_mm
    assert dxf_mm.count('\nDIMENSION\n') == 5
    for subclass in (
        'AcDbAlignedDimension',
        'AcDbRotatedDimension',
        'AcDbRadialDimension',
        'AcDbDiametricDimension',
        'AcDb3PointAngularDimension',
    ):
        assert subclass in dxf_mm

    dxf_in = export_dxf2013_dimensions(
        [DXFDimensionSpec('linear', (0 * inch, 0 * inch), (2 * inch, 0 * inch), (1 * inch, 0.5 * inch))],
        units='inch',
        text_height=0.125 * inch,
    )
    assert '$INSUNITS\n70\n1' in dxf_in
    assert '42\n2.000000' in dxf_in


def test_dxf_pint_refusals():
    with pytest.raises(TypeError):
        DXFDimensionSpec('linear', (0, 0 * mm), (10 * mm, 0 * mm), (5 * mm, 5 * mm))
    with pytest.raises(TypeError):
        DXFDimensionSpec('linear', (0 * mm, 0 * mm), (10 * mm, 0 * mm), (5 * mm, 5 * mm), angle=45.0)
    with pytest.raises(TypeError):
        export_dxf2013_dimensions([], units='mm', text_height=3.5)


# ── Sketch Curvature Comb & Diagnostics ──────────────────────────────────────

def test_curvature_comb_analytical_circle_and_arc():
    R = 25.0
    res = compute_curvature_comb(
        {'kind': 'circle', 'center': (0 * mm, 0 * mm), 'radius': R * mm},
        n_samples=37,
        comb_scale=5.0,
    )
    assert isinstance(res, CurvatureCombResult)
    assert res.curve_kind == 'circle'
    assert res.inflection_params == ()
    assert res.min_radius == pytest.approx(R, rel=1e-9)
    assert res.max_abs_curvature == pytest.approx(1.0 / R, rel=1e-9)
    for s in res.samples:
        assert isinstance(s, CurvatureSample)
        assert s.curvature == pytest.approx(1.0 / R, rel=1e-9)
        assert s.radius == pytest.approx(R, rel=1e-9)
        # Comb tip points radially outward from circle
        dist_comb = math.hypot(s.comb_x, s.comb_y)
        assert dist_comb == pytest.approx(R + 5.0 / R, rel=1e-6)


def test_curvature_comb_s_curve_cubic_bezier_inflection():
    # Symmetric S-curve cubic Bezier: inflection at t = 0.5
    s_curve = {
        'kind': 'bezier',
        'control_points': [
            (0 * mm, 0 * mm),
            (10 * mm, 20 * mm),
            (20 * mm, -20 * mm),
            (30 * mm, 0 * mm),
        ],
    }
    res = compute_curvature_comb(s_curve, n_samples=64, comb_scale=10.0)
    assert len(res.inflection_params) == 1
    assert res.inflection_params[0] == pytest.approx(0.5, abs=0.02)
    assert res.min_radius is not None and res.min_radius > 0.0
    payload = json.loads(json.dumps(res.as_dict()))
    assert payload['n_samples'] == 64


def test_curvature_comb_bspline_polyline_and_sketch_circle():
    bs = compute_curvature_comb(
        {
            'kind': 'bspline',
            'degree': 3,
            'control_points': [
                (0 * mm, 0 * mm),
                (10 * mm, 15 * mm),
                (20 * mm, -15 * mm),
                (30 * mm, 0 * mm),
            ],
        },
        n_samples=41,
    )
    assert len(bs.inflection_params) == 1
    assert bs.inflection_params[0] == pytest.approx(0.5, abs=0.03)

    pl = compute_curvature_comb(
        {'kind': 'polyline', 'points': [(0 * mm, 0 * mm), (20 * mm, 0 * mm), (40 * mm, 0 * mm)]},
        n_samples=11,
    )
    assert pl.max_abs_curvature == pytest.approx(0.0, abs=1e-9)
    assert pl.min_radius is None

    # Interop with live SketchCircle
    sk = Sketch()
    c = sk.circle(sk.point(0 * mm, 0 * mm), 12.0 * mm)
    c_res = compute_curvature_comb(c, n_samples=17)
    assert c_res.min_radius == pytest.approx(12.0, rel=1e-9)


def test_curvature_comb_pint_refusals():
    with pytest.raises(TypeError):
        compute_curvature_comb({'kind': 'circle', 'center': (0, 0 * mm), 'radius': 10 * mm})
    with pytest.raises(TypeError):
        compute_curvature_comb({'kind': 'circle', 'center': (0 * mm, 0 * mm), 'radius': 10.0})
    with pytest.raises(TypeError):
        compute_curvature_comb({'kind': 'bezier', 'control_points': [(0, 0), (10, 10), (20, 0)]})


def test_zero_occ_or_ezdxf_import_in_fresh_subprocess():
    code = (
        'import sys\n'
        'from kenforma.drawing import DrawingTemplate, ASME_Y14_5, ISO_128, '
        'DXFDimensionSpec, export_dxf2013_dimensions\n'
        'from kenforma.sketch import CurvatureCombResult, CurvatureSample, compute_curvature_comb\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith("OCC.") or m == "ezdxf"]\n'
        'assert not bad, f"unexpected imports: {bad}"\n'
        'print("ZERO_OCC_OK")\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=True)
    assert 'ZERO_OCC_OK' in proc.stdout
