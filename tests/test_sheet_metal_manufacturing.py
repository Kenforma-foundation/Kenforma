"""Tests for pure-Python + NumPy sheet-metal manufacturing calculator."""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from kenforma.sheet_metal.manufacturing import (
    MATERIAL_PRESETS,
    BendAllowanceResult,
    FlatBlankResult,
    compute_bend_allowance,
    compute_flat_blank,
)
from kenforma.units import degree, inch, mm


def test_90_deg_and_acute_obtuse_bend_allowance_and_din6935():
    # 90 deg bend: t=2.0 mm, R=2.0 mm, K=0.40
    res = compute_bend_allowance(2.0 * mm, 2.0 * mm, 90.0, k_factor=0.40, material='steel_mild_1018')
    assert isinstance(res, BendAllowanceResult)
    expected_ba = (math.pi / 2.0) * (2.0 + 0.40 * 2.0)
    expected_ossb = 1.0 * (2.0 + 2.0)
    expected_bd = 2.0 * expected_ossb - expected_ba

    assert res.bend_allowance_mm == pytest.approx(expected_ba, abs=1e-9)
    assert res.outside_setback_mm == pytest.approx(expected_ossb, abs=1e-9)
    assert res.bend_deduction_mm == pytest.approx(expected_bd, abs=1e-9)
    assert res.y_factor == pytest.approx(0.40 * math.pi / 2.0, abs=1e-9)
    # DIN 6935 at R/t = 1.0 -> log10(1)=0 -> k_DIN = 0.65 -> neutral shift = 0.325*t
    assert res.din6935_k_factor == pytest.approx(0.65, abs=1e-9)
    assert res.din6935_compensation_v_mm == pytest.approx(res.din6935_ba_mm - 2.0 * expected_ossb, abs=1e-9)
    assert res.crack_warning is False

    # Acute (45 deg) vs obtuse (120 deg) using Pint degree quantity
    res_45 = compute_bend_allowance(2.0 * mm, 2.0 * mm, 45.0 * degree, k_factor=0.40)
    res_120 = compute_bend_allowance(2.0 * mm, 2.0 * mm, 120.0 * degree, k_factor=0.40)
    assert res_45.bend_allowance_mm < res.bend_allowance_mm < res_120.bend_allowance_mm
    assert res_45.outside_setback_mm < res.outside_setback_mm < res_120.outside_setback_mm


def test_min_bend_radius_crack_warning():
    # 6061-T6 requires min R = 2.5*t = 5.0 mm for t=2.0 mm -> R=2.0 mm triggers crack warning
    bad = compute_bend_allowance(2.0 * mm, 2.0 * mm, 90.0, material='aluminum_6061_t6')
    assert bad.crack_warning is True
    assert bad.min_recommended_radius_mm == pytest.approx(5.0, abs=1e-9)

    ok = compute_bend_allowance(2.0 * mm, 6.0 * mm, 90.0, material='aluminum_6061_t6')
    assert ok.crack_warning is False


def test_u_channel_flat_blank_and_press_brake_tonnage():
    # U-channel: 30 mm flange + 90 deg bend + 60 mm web + 90 deg bend + 30 mm flange, t=2 mm, width=250 mm
    bends = [
        {'inner_radius': 2.0 * mm, 'bend_angle_deg': 90.0},
        {'inner_radius': 2.0 * mm, 'bend_angle_deg': 90.0},
    ]
    res = compute_flat_blank(
        flange_lengths=[30.0 * mm, 60.0 * mm, 30.0 * mm],
        bends=bends,
        bend_width=250.0 * mm,
        thickness=2.0 * mm,
        material='steel_mild_1018',
    )
    assert isinstance(res, FlatBlankResult)
    bd_each = res.bends[0].bend_deduction_mm
    assert res.flat_blank_length_mm == pytest.approx(120.0 - 2.0 * bd_each, abs=1e-9)
    assert res.v_die_opening_mm == pytest.approx(16.0, abs=1e-9)

    # F_kN = 1.33 * 440 * 250 * 4 / 16 / 1000 = 36.575 kN
    expected_kn = (1.33 * MATERIAL_PRESETS['steel_mild_1018'].uts_mpa * 250.0 * 4.0 / 16.0) / 1000.0
    assert res.press_brake_force_kn == pytest.approx(expected_kn, abs=1e-6)
    assert res.press_brake_tonnage_metric == pytest.approx(expected_kn / 9.80665, abs=1e-6)
    assert res.any_crack_warning is False

    # Doubling bend width doubles tonnage linearly
    res_2x = compute_flat_blank(
        flange_lengths=[30.0 * mm, 60.0 * mm, 30.0 * mm],
        bends=bends,
        bend_width=500.0 * mm,
        thickness=2.0 * mm,
        material='steel_mild_1018',
    )
    assert res_2x.press_brake_force_kn == pytest.approx(2.0 * res.press_brake_force_kn, abs=1e-6)

    # Mixed inch/mm unit conversion
    res_in = compute_flat_blank(
        flange_lengths=[1.0 * inch, 2.0 * inch],
        bends=[{'inner_radius': 0.1 * inch, 'bend_angle_deg': 90.0}],
        bend_width=4.0 * inch,
        thickness=0.0625 * inch,
        material='stainless_304',
    )
    assert res_in.thickness_mm == pytest.approx(0.0625 * 25.4, abs=1e-6)
    assert res_in.to_dict()['material'] == 'stainless_304'


def test_pint_typeerror_refusals():
    with pytest.raises(TypeError, match='length Quantity'):
        compute_bend_allowance(2.0, 2.0 * mm, 90.0)
    with pytest.raises(TypeError, match='length Quantity'):
        compute_bend_allowance(2.0 * mm, 2.0, 90.0)
    with pytest.raises(TypeError, match='length Quantity'):
        compute_bend_allowance(2.0 * degree, 2.0 * mm, 90.0)
    with pytest.raises(TypeError, match='length Quantity'):
        compute_flat_blank([30.0, 30.0 * mm], [{'inner_radius': 2.0 * mm, 'bend_angle_deg': 90.0}], 100.0 * mm, 2.0 * mm)
    with pytest.raises(TypeError, match='length Quantity'):
        compute_flat_blank([30.0 * mm, 30.0 * mm], [{'inner_radius': 2.0 * mm, 'bend_angle_deg': 90.0}], 100.0, 2.0 * mm)


def test_zero_occ_qt_import_probe():
    code = (
        'import sys\n'
        'from kenforma.sheet_metal.manufacturing import compute_bend_allowance, compute_flat_blank\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout
