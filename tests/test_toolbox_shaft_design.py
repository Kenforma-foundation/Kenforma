"""Tests for Mechanical Toolbox v4: ASME B106.1M / DE-Goodman Shaft Sizing Engine."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.toolbox.shaft_design import (
    SHAFT_MATERIAL_PRESETS,
    ShaftLoadSpec,
    ShaftMaterialSpec,
    ShaftSizingResult,
    size_transmission_shaft,
)
from kenforma.units import degree, inch, mm


def test_import_hygiene_zero_occ_qt_opengl() -> None:
    """Importing kenforma.toolbox.shaft_design pulls ZERO OCC/PyQt6/OpenGL."""
    code = (
        'import sys\n'
        'import kenforma.toolbox.shaft_design as m\n'
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
        'assert hasattr(m, "size_transmission_shaft")\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_de_goodman_closed_form_roundtrip_and_cubic_scaling() -> None:
    """Evaluating candidate_diameter == d_min hits fatigue_safety_factor == n to 1e-9."""
    loads = ShaftLoadSpec(
        bending_moment_amp_nm=180.0,
        bending_moment_mean_nm=20.0,
        torque_amp_nm=15.0,
        torque_mean_nm=250.0,
        kf=1.6,
        kfs=1.4,
    )
    res_min = size_transmission_shaft(loads, material='steel_4140', design_safety_factor=2.5)
    assert isinstance(res_min, ShaftSizingResult)
    assert res_min.fatigue_safety_factor == pytest.approx(2.5, abs=1e-9)
    assert res_min.passes_design is True

    # Explicit candidate_diameter == d_min roundtrip
    res_rt = size_transmission_shaft(
        loads,
        material='steel_4140',
        design_safety_factor=2.5,
        candidate_diameter=res_min.min_diameter_mm * mm,
        shaft_length=500.0 * mm,
    )
    assert res_rt.fatigue_safety_factor == pytest.approx(2.5, abs=1e-9)
    assert res_rt.total_twist_deg == pytest.approx(0.5 * res_rt.twist_deg_per_m, rel=1e-9)
    assert '"passes_design": true' in json.dumps(res_rt.to_dict())

    # Undersized shaft fails design
    res_small = size_transmission_shaft(
        loads,
        material='steel_4140',
        design_safety_factor=2.5,
        candidate_diameter=(0.8 * res_min.min_diameter_mm) * mm,
    )
    assert res_small.fatigue_safety_factor < 2.5
    assert res_small.passes_design is False

    # Cubic scaling: doubling all loads scales d_min by 2^(1/3)
    loads_2x = ShaftLoadSpec(
        bending_moment_amp_nm=360.0,
        bending_moment_mean_nm=40.0,
        torque_amp_nm=30.0,
        torque_mean_nm=500.0,
        kf=1.6,
        kfs=1.4,
    )
    res_2x = size_transmission_shaft(loads_2x, material='steel_4140', design_safety_factor=2.5)
    assert res_2x.min_diameter_mm == pytest.approx(
        res_min.min_diameter_mm * (2.0 ** (1.0 / 3.0)), rel=1e-9
    )

    # Higher kf strictly increases d_min
    loads_hi_kf = ShaftLoadSpec(
        bending_moment_amp_nm=180.0, torque_mean_nm=250.0, kf=2.2, kfs=1.4
    )
    loads_lo_kf = ShaftLoadSpec(
        bending_moment_amp_nm=180.0, torque_mean_nm=250.0, kf=1.2, kfs=1.4
    )
    assert (
        size_transmission_shaft(loads_hi_kf).min_diameter_mm
        > size_transmission_shaft(loads_lo_kf).min_diameter_mm
    )


def test_torsional_twist_formula_and_inch_mm_parity() -> None:
    """Exact T*L/(J*G) twist angle and inch/mm Pint parity."""
    loads = ShaftLoadSpec(bending_moment_amp_nm=100.0, torque_mean_nm=300.0)
    d_mm = 30.0
    l_mm = 750.0
    mat = SHAFT_MATERIAL_PRESETS['steel_4340']

    res_mm = size_transmission_shaft(
        loads,
        material=mat,
        candidate_diameter=d_mm * mm,
        shaft_length=l_mm * mm,
    )
    j_mm4 = math.pi * (d_mm ** 4) / 32.0
    expected_rad = (300.0 * 1000.0 * l_mm) / (j_mm4 * mat.shear_modulus_gpa * 1000.0)
    assert res_mm.total_twist_deg == pytest.approx(math.degrees(expected_rad), rel=1e-9)

    res_in = size_transmission_shaft(
        loads,
        material=mat,
        candidate_diameter=(d_mm / 25.4) * inch,
        shaft_length=(l_mm / 25.4) * inch,
    )
    assert res_in.fatigue_safety_factor == pytest.approx(res_mm.fatigue_safety_factor, rel=1e-6)
    assert res_in.total_twist_deg == pytest.approx(res_mm.total_twist_deg, rel=1e-6)


def test_pint_type_error_and_domain_refusals() -> None:
    """Bare floats/wrong units raise TypeError; invalid loads/materials raise ValueError."""
    loads = ShaftLoadSpec(bending_moment_amp_nm=100.0, torque_mean_nm=100.0)
    with pytest.raises(TypeError, match='candidate_diameter'):
        size_transmission_shaft(loads, candidate_diameter=30.0)
    with pytest.raises(TypeError, match='shaft_length'):
        size_transmission_shaft(loads, shaft_length=500.0)
    with pytest.raises(TypeError, match='length Quantity'):
        size_transmission_shaft(loads, candidate_diameter=30.0 * degree)
    with pytest.raises(ValueError, match='At least one'):
        ShaftLoadSpec(bending_moment_amp_nm=0.0)
    with pytest.raises(ValueError, match='kf'):
        ShaftLoadSpec(bending_moment_amp_nm=100.0, kf=0.5)
    with pytest.raises(ValueError, match='Unknown shaft material'):
        size_transmission_shaft(loads, material='butter')
    with pytest.raises(ValueError, match='sy_mpa'):
        ShaftMaterialSpec(sut_mpa=500.0, sy_mpa=600.0, se_mpa=200.0)
