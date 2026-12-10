"""Tests for OCC finned heat-sink extrusion builder and natural/forced convection optimizer."""

from __future__ import annotations

import subprocess
import sys

import pytest

from kenforma.physics.occ_finned_heatsink import (
    HeatsinkThermalResult,
    OCCHeatsinkResult,
    analyze_finned_heatsink,
    build_finned_heatsink_occ,
    optimize_fin_count,
)
from kenforma.units import inch, mm


def test_zero_occ_qt_opengl_import_probe():
    code = (
        'import sys\n'
        'from kenforma.physics.occ_finned_heatsink import analyze_finned_heatsink, '
        'optimize_fin_count, build_finned_heatsink_occ\n'
        'assert callable(build_finned_heatsink_occ)\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout


def test_natural_vs_forced_convection_and_fin_optimizer():
    nat = analyze_finned_heatsink(
        100.0 * mm, 80.0 * mm, 6.0 * mm, 30.0 * mm, 2.0 * mm, 9, 40.0,
        mode='natural', source_area_mm2=900.0,
    )
    frc = analyze_finned_heatsink(
        100.0 * mm, 80.0 * mm, 6.0 * mm, 30.0 * mm, 2.0 * mm, 9, 40.0,
        mode='forced', air_velocity_m_s=3.0, source_area_mm2=900.0,
    )
    assert isinstance(nat, HeatsinkThermalResult)
    assert frc.htc_w_m2k > nat.htc_w_m2k
    assert frc.r_th_total_c_w < nat.r_th_total_c_w
    assert nat.r_th_spreading_c_w > 0.0
    assert frc.pressure_drop_pa > 0.0
    assert 0.0 < nat.fin_efficiency <= 1.0
    assert nat.to_dict()['fin_count'] == 9

    opt = optimize_fin_count(100.0 * mm, 80.0 * mm, 6.0 * mm, 30.0 * mm, 2.0 * mm, 40.0, mode='natural')
    assert opt.r_th_total_c_w <= nat.r_th_total_c_w + 1e-9


def test_inch_pint_parity_and_validation_refusals():
    r_mm = analyze_finned_heatsink(101.6 * mm, 50.8 * mm, 5.08 * mm, 25.4 * mm, 2.54 * mm, 6, 30.0)
    r_in = analyze_finned_heatsink(4.0 * inch, 2.0 * inch, 0.2 * inch, 1.0 * inch, 0.1 * inch, 6, 30.0)
    assert r_in.r_th_total_c_w == pytest.approx(r_mm.r_th_total_c_w, rel=1e-6)

    with pytest.raises(TypeError, match='Pint length Quantity'):
        analyze_finned_heatsink(100.0, 80.0 * mm, 6.0 * mm, 25.0 * mm, 2.0 * mm, 8, 30.0)
    with pytest.raises(ValueError, match='exceeds base_width'):
        analyze_finned_heatsink(100.0 * mm, 20.0 * mm, 6.0 * mm, 25.0 * mm, 3.0 * mm, 8, 30.0)


@pytest.mark.occ
def test_occ_finned_heatsink_valid_exact_volume_and_bbox():
    res = build_finned_heatsink_occ(
        base_length=80.0 * mm,
        base_width=60.0 * mm,
        base_thickness=6.0 * mm,
        fin_height=25.0 * mm,
        fin_thickness=2.0 * mm,
        fin_count=8,
        heat_load_w=35.0,
    )
    assert isinstance(res, OCCHeatsinkResult)
    assert res.valid is True

    # Exact analytical volume = 80 * (60 * 6 + 8 * 2 * 25) = 80 * (360 + 400) = 60800 mm3
    expected_vol = 80.0 * (60.0 * 6.0 + 8.0 * 2.0 * 25.0)
    assert res.solid_volume_mm3 == pytest.approx(expected_vol, rel=1e-5)

    xmin, ymin, zmin, xmax, ymax, zmax = res.bbox_mm
    assert (xmax - xmin) == pytest.approx(80.0, abs=0.5)
    assert (ymax - ymin) == pytest.approx(60.0, abs=0.5)
    assert (zmax - zmin) == pytest.approx(31.0, abs=0.5)
    assert res.to_dict()['valid'] is True
