"""Tests for mold slider, angled lifter, and ejector-pin sizing + OCC B-Rep builder."""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from kenforma.mold.occ_ejector_slider import (
    OCCMoldSliderAssemblyResult,
    build_mold_slider_assembly_occ,
    size_angled_lifter,
    size_ejector_pin_system,
    size_mold_slider,
)
from kenforma.units import inch, mm


def test_zero_occ_qt_opengl_import_probe():
    code = (
        'import sys\n'
        'from kenforma.mold.occ_ejector_slider import size_mold_slider, size_angled_lifter, '
        'size_ejector_pin_system, build_mold_slider_assembly_occ\n'
        'assert callable(build_mold_slider_assembly_occ)\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout


def test_slider_lifter_and_ejector_engineering_sizing():
    sl = size_mold_slider(
        undercut_depth=8.0 * mm,
        safety_margin=3.0 * mm,
        horn_pin_angle_deg=18.0,
        cavity_pressure_mpa=50.0,
        projected_slider_area_mm2=1000.0,
    )
    assert sl.required_stroke_mm == pytest.approx(11.0)
    assert sl.mold_opening_travel_mm == pytest.approx(11.0 / math.tan(math.radians(18.0)))
    assert sl.cavity_thrust_n == pytest.approx(50000.0)
    assert sl.lock_block_heel_load_n > sl.cavity_thrust_n
    assert sl.cam_opening_force_n > 0.0
    assert sl.wear_plate_contact_pressure_mpa > 0.0
    assert sl.to_dict()['required_stroke_mm'] == pytest.approx(11.0)

    lf = size_angled_lifter(undercut_depth=5.0 * mm, safety_margin=2.0 * mm, lifter_angle_deg=10.0)
    assert lf.required_lateral_stroke_mm == pytest.approx(7.0)
    assert lf.ejection_stroke_mm == pytest.approx(7.0 / math.tan(math.radians(10.0)))
    assert lf.tip_deflection_mm > 0.0
    assert lf.max_bending_stress_mpa > 0.0

    ej = size_ejector_pin_system(
        core_perimeter=200.0 * mm,
        core_depth=40.0 * mm,
        wall_thickness=2.5 * mm,
        pin_diameter=6.0 * mm,
        pin_length=120.0 * mm,
        n_pins=4,
    )
    assert ej.total_ejection_force_n > 0.0
    assert ej.load_per_pin_n == pytest.approx(ej.total_ejection_force_n / 4.0)
    assert ej.buckling_safety_factor > 1.0
    assert len(ej.pin_coordinates_mm) == 4


def test_inch_pint_parity_and_validation_refusals():
    r_mm = size_mold_slider(undercut_depth=25.4 * mm, safety_margin=2.54 * mm)
    r_in = size_mold_slider(undercut_depth=1.0 * inch, safety_margin=0.1 * inch)
    assert r_in.required_stroke_mm == pytest.approx(r_mm.required_stroke_mm, rel=1e-9)

    with pytest.raises(TypeError, match='Pint length Quantity'):
        size_mold_slider(undercut_depth=8.0)
    with pytest.raises(ValueError, match='horn_pin_angle_deg'):
        size_mold_slider(undercut_depth=8.0 * mm, horn_pin_angle_deg=35.0)
    with pytest.raises(ValueError, match='lifter_angle_deg'):
        size_angled_lifter(undercut_depth=4.0 * mm, lifter_angle_deg=25.0)
    with pytest.raises(ValueError, match='n_pins'):
        size_ejector_pin_system(100.0 * mm, 20.0 * mm, 2.0 * mm, n_pins=0)


@pytest.mark.occ
def test_occ_mold_slider_assembly_valid_and_exact_volume():
    res = build_mold_slider_assembly_occ(
        undercut_depth=8.0 * mm,
        horn_pin_angle_deg=18.0,
        horn_pin_diameter=12.0 * mm,
        slider_dims_mm=(45.0, 50.0, 35.0),
        pin_diameter=6.0 * mm,
        pin_length=80.0 * mm,
        n_pins=4,
    )
    assert isinstance(res, OCCMoldSliderAssemblyResult)
    assert res.valid is True
    assert res.part_count == 7

    # Exact analytical volume of the 7 non-overlapping solids:
    # slider box + horn pin cylinder + wedge (0.5*(22+12)*50*35) + 4 ejector pins
    vol_slider = 45.0 * 50.0 * 35.0
    vol_horn = math.pi * (6.0 ** 2) * res.slider_result.horn_pin_length_mm
    vol_wedge = 0.5 * (22.0 + 12.0) * 50.0 * 35.0
    vol_pins = 4.0 * math.pi * (3.0 ** 2) * 80.0
    expected_vol = vol_slider + vol_horn + vol_wedge + vol_pins
    assert res.total_volume_mm3 == pytest.approx(expected_vol, rel=1e-4)
    assert res.to_dict()['valid'] is True
