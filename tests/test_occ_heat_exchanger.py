"""Tests for TEMA shell-and-tube heat exchanger sizing and OCC B-Rep tube-bundle builder."""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from kenforma.physics.occ_heat_exchanger import (
    HeatExchangerResult,
    OCCTubeBundleResult,
    build_tube_bundle_occ,
    generate_tube_layout,
    size_shell_and_tube_hx,
)
from kenforma.units import inch, mm


def test_zero_occ_qt_opengl_import_probe():
    code = (
        'import sys\n'
        'from kenforma.physics.occ_heat_exchanger import generate_tube_layout, '
        'size_shell_and_tube_hx, build_tube_bundle_occ\n'
        'assert callable(build_tube_bundle_occ)\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout


def test_tema_triangular_vs_square_layout_and_thermal_sizing():
    tri = generate_tube_layout(200.0 * mm, 16.0 * mm, 22.0 * mm, layout='triangular')
    sq = generate_tube_layout(200.0 * mm, 16.0 * mm, 22.0 * mm, layout='square')
    assert len(tri) >= len(sq) > 10

    res = size_shell_and_tube_hx(
        shell_id=200.0 * mm,
        tube_od=16.0 * mm,
        tube_wall=1.5 * mm,
        tube_pitch=22.0 * mm,
        tube_length=1500.0 * mm,
        baffle_spacing=120.0 * mm,
        hot_mass_flow_kg_s=2.5,
        hot_t_in_c=85.0,
        hot_t_out_c=55.0,
        cold_mass_flow_kg_s=3.0,
        cold_t_in_c=20.0,
        cold_t_out_c=45.0,
        layout='triangular',
    )
    assert isinstance(res, HeatExchangerResult)
    assert res.n_tubes == len(tri)
    assert res.heat_duty_w == pytest.approx(2.5 * 4180.0 * 30.0)
    assert res.lmtd_c > 30.0
    assert res.h_tube_w_m2k > 0.0 and res.h_shell_w_m2k > 0.0
    assert res.overall_u_w_m2k > 0.0
    assert res.tube_dp_kpa > 0.0 and res.shell_dp_kpa > 0.0
    assert res.to_dict()['n_tubes'] == len(tri)


def test_inch_pint_parity_and_validation_refusals():
    c_mm = generate_tube_layout(127.0 * mm, 12.7 * mm, 19.05 * mm, layout='square')
    c_in = generate_tube_layout(5.0 * inch, 0.5 * inch, 0.75 * inch, layout='square')
    assert len(c_mm) == len(c_in)

    with pytest.raises(TypeError, match='Pint length Quantity'):
        generate_tube_layout(120.0, 16.0 * mm, 24.0 * mm)
    with pytest.raises(ValueError, match='tube_pitch'):
        generate_tube_layout(120.0 * mm, 16.0 * mm, 16.0 * mm)
    with pytest.raises(ValueError, match='Temperature cross'):
        size_shell_and_tube_hx(
            200.0 * mm, 16.0 * mm, 1.5 * mm, 22.0 * mm, 1000.0 * mm, 100.0 * mm,
            1.0, 60.0, 30.0, 1.0, 35.0, 55.0,
        )


@pytest.mark.occ
def test_occ_tube_bundle_valid_and_exact_volume():
    res = build_tube_bundle_occ(
        shell_id=110.0 * mm,
        tube_od=16.0 * mm,
        tube_wall=2.0 * mm,
        tube_pitch=24.0 * mm,
        tube_length=250.0 * mm,
        tubesheet_thickness=12.0 * mm,
        n_baffles=2,
        baffle_thickness=4.0 * mm,
        layout='triangular',
    )
    assert isinstance(res, OCCTubeBundleResult)
    assert res.valid is True
    assert res.n_tubes >= 7
    assert res.n_baffles == 2

    # Exact analytical volume: 2 perforated tubesheets + 2 perforated baffles + n_tubes hollow tubes
    r_s, r_b, r_o, r_i = 55.0, 54.0, 8.0, 6.0
    n = res.n_tubes
    vol_ts = 2.0 * 12.0 * math.pi * (r_s ** 2 - n * (r_o ** 2))
    vol_baf = 2.0 * 4.0 * math.pi * (r_b ** 2 - n * (r_o ** 2))
    vol_tubes = n * 250.0 * math.pi * (r_o ** 2 - r_i ** 2)
    expected = vol_ts + vol_baf + vol_tubes
    assert res.total_volume_mm3 == pytest.approx(expected, rel=1e-4)
    assert res.to_dict()['valid'] is True
