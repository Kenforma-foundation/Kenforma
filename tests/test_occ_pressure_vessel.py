"""Tests for OCC pressure vessel dome/nozzle assembly builder (ASME Sec. VIII Div. 1)."""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from kenforma.fem.occ_pressure_vessel import (
    ASMEVesselResult,
    OCCPressureVesselResult,
    build_pressure_vessel_occ,
    size_asme_pressure_vessel,
)
from kenforma.units import inch, mm


def test_zero_occ_qt_opengl_import_probe():
    code = (
        'import sys\n'
        'from kenforma.fem.occ_pressure_vessel import size_asme_pressure_vessel, build_pressure_vessel_occ\n'
        'assert callable(build_pressure_vessel_occ)\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout


def test_asme_ug27_ug32_ug37_sizing_and_reinforcement():
    hemi = size_asme_pressure_vessel(
        shell_id=300.0 * mm,
        shell_thickness=12.0 * mm,
        head_thickness=12.0 * mm,
        nozzle_id=60.0 * mm,
        nozzle_thickness=10.0 * mm,
        nozzle_projection=90.0 * mm,
        design_pressure_mpa=3.5,
        head_type='hemispherical',
    )
    ellip = size_asme_pressure_vessel(
        shell_id=300.0 * mm,
        shell_thickness=12.0 * mm,
        head_thickness=12.0 * mm,
        nozzle_id=60.0 * mm,
        nozzle_thickness=10.0 * mm,
        nozzle_projection=90.0 * mm,
        design_pressure_mpa=3.5,
        head_type='ellipsoidal_2_1',
    )
    assert isinstance(hemi, ASMEVesselResult)
    assert hemi.passes_asme is True
    assert hemi.nozzle_reinforced is True
    assert hemi.mawp_vessel_mpa > 3.5
    assert ellip.head_req_thickness_mm > hemi.head_req_thickness_mm
    assert hemi.to_dict()['passes_asme'] is True


def test_inch_pint_parity_and_validation_refusals():
    r_mm = size_asme_pressure_vessel(254.0 * mm, 12.7 * mm, 12.7 * mm, 50.8 * mm, 7.62 * mm, 76.2 * mm, 2.5)
    r_in = size_asme_pressure_vessel(10.0 * inch, 0.5 * inch, 0.5 * inch, 2.0 * inch, 0.3 * inch, 3.0 * inch, 2.5)
    assert r_in.mawp_vessel_mpa == pytest.approx(r_mm.mawp_vessel_mpa, rel=1e-6)

    with pytest.raises(TypeError, match='Pint length Quantity'):
        size_asme_pressure_vessel(300.0, 12.0 * mm, 12.0 * mm, 60.0 * mm, 10.0 * mm, 90.0 * mm, 3.5)
    with pytest.raises(ValueError, match='head_type'):
        size_asme_pressure_vessel(300.0 * mm, 12.0 * mm, 12.0 * mm, 60.0 * mm, 10.0 * mm, 90.0 * mm, 3.5, head_type='flat')


@pytest.mark.occ
def test_occ_pressure_vessel_valid_volume_and_bbox():
    res = build_pressure_vessel_occ(
        shell_id=300.0 * mm,
        shell_length=500.0 * mm,
        shell_thickness=12.0 * mm,
        nozzle_id=60.0 * mm,
        nozzle_thickness=10.0 * mm,
        nozzle_projection=90.0 * mm,
        design_pressure_mpa=3.5,
    )
    assert isinstance(res, OCCPressureVesselResult)
    assert res.valid is True
    assert res.asme_result.passes_asme is True

    # Analytical baseline without nozzle intersection overlap:
    r_in, r_out = 150.0, 162.0
    v_shell_heads = math.pi * (r_out ** 2 - r_in ** 2) * 500.0 + (4.0 / 3.0) * math.pi * (r_out ** 3 - r_in ** 3)
    assert res.solid_volume_mm3 == pytest.approx(v_shell_heads, rel=0.08)
    assert res.internal_volume_liters == pytest.approx((math.pi * r_in ** 2 * 500.0 + (4.0 / 3.0) * math.pi * r_in ** 3) * 1e-6, rel=1e-5)

    xmin, ymin, zmin, xmax, ymax, zmax = res.bbox_mm
    assert (zmax - zmin) == pytest.approx(500.0 + 2.0 * 162.0, abs=1.0)
    assert xmax == pytest.approx(162.0 + 90.0, abs=1.0)
    assert res.to_dict()['valid'] is True
