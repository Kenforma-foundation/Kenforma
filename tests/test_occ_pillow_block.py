"""Tests for bearing housing & pillow-block sizing and OCC B-Rep assembly builder."""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from kenforma.toolbox.occ_pillow_block import (
    OCCPillowBlockResult,
    PillowBlockResult,
    build_pillow_block_occ,
    size_pillow_block,
)
from kenforma.units import inch, mm


def test_zero_occ_qt_opengl_import_probe():
    code = (
        'import sys\n'
        'from kenforma.toolbox.occ_pillow_block import size_pillow_block, build_pillow_block_occ\n'
        'assert callable(build_pillow_block_occ)\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout


def test_pillow_block_sizing_fit_bolts_stress_and_thermal():
    res = size_pillow_block(
        bearing_od=52.0 * mm,
        bearing_width=22.0 * mm,
        shaft_height=50.0 * mm,
        radial_load_n=2500.0,
        axial_load_n=400.0,
        shaft_rpm=900.0,
    )
    assert isinstance(res, PillowBlockResult)
    assert res.fit_class == 'clearance'
    assert res.min_clearance_um == pytest.approx(0.0)
    assert res.max_clearance_um == pytest.approx(42.0)
    assert res.wall_thickness_mm == pytest.approx(14.0)
    assert res.housing_safety_factor > 2.0
    assert res.bolt_safety_factor > 2.0
    assert res.friction_power_w > 0.0
    assert 25.0 < res.steady_housing_temp_c < 85.0
    assert res.passes_design is True
    assert res.to_dict()['passes_design'] is True

    hot = size_pillow_block(
        bearing_od=52.0 * mm,
        bearing_width=22.0 * mm,
        shaft_height=50.0 * mm,
        radial_load_n=4000.0,
        shaft_rpm=3600.0,
    )
    assert hot.steady_housing_temp_c > 85.0
    assert hot.passes_design is False


def test_inch_pint_parity_and_validation_refusals():
    r_mm = size_pillow_block(50.8 * mm, 25.4 * mm, 50.8 * mm, 3000.0)
    r_in = size_pillow_block(2.0 * inch, 1.0 * inch, 2.0 * inch, 3000.0)
    assert r_in.housing_peak_stress_mpa == pytest.approx(r_mm.housing_peak_stress_mpa, rel=1e-6)

    with pytest.raises(TypeError, match='Pint length Quantity'):
        size_pillow_block(52.0, 22.0 * mm, 50.0 * mm, 4000.0)
    with pytest.raises(ValueError, match='housing_outer_radius'):
        size_pillow_block(52.0 * mm, 22.0 * mm, 50.0 * mm, 4000.0, housing_outer_radius=25.0 * mm)
    with pytest.raises(ValueError, match='shaft_height'):
        size_pillow_block(52.0 * mm, 22.0 * mm, 30.0 * mm, 4000.0)


@pytest.mark.occ
def test_occ_pillow_block_valid_exact_volume_and_bbox():
    res = build_pillow_block_occ(
        bearing_od=52.0 * mm,
        bearing_width=22.0 * mm,
        shaft_height=50.0 * mm,
        radial_load_n=4000.0,
        axial_load_n=500.0,
        shaft_rpm=1500.0,
        base_length=160.0 * mm,
        base_width=42.0 * mm,
        base_thickness=16.0 * mm,
        bolt_spacing=125.0 * mm,
        bolt_diameter=12.0 * mm,
    )
    assert isinstance(res, OCCPillowBlockResult)
    assert res.valid is True

    # Exact analytical solid volume:
    # base (160*42*16) + pedestal (80*28*(50-16)) + upper semicircle (0.5*pi*40^2*28)
    # minus bearing bore (pi*26^2*28) minus 2 bolt holes (2*pi*6.5^2*16)
    hw = 28.0
    r_out = 40.0
    vol_base = 160.0 * 42.0 * 16.0
    vol_ped = (2.0 * r_out) * hw * (50.0 - 16.0)
    vol_arch = 0.5 * math.pi * (r_out ** 2) * hw
    vol_bore = math.pi * (26.0 ** 2) * hw
    vol_holes = 2.0 * math.pi * (6.5 ** 2) * 16.0
    expected = vol_base + vol_ped + vol_arch - vol_bore - vol_holes
    assert res.solid_volume_mm3 == pytest.approx(expected, rel=1e-3)

    xmin, ymin, zmin, xmax, ymax, zmax = res.bbox_mm
    assert (xmax - xmin) == pytest.approx(160.0, abs=0.5)
    assert (ymax - ymin) == pytest.approx(42.0, abs=0.5)
    assert (zmax - zmin) == pytest.approx(90.0, abs=0.5)
    assert res.to_dict()['valid'] is True
