"""Tests for kenforma.physics.acoustic_silencer (pure-Python + NumPy, zero OCC/Qt)."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import numpy as np
import pytest

from kenforma.physics.acoustic_silencer import (
    analyze_combined_silencer,
    analyze_expansion_chamber,
    analyze_helmholtz_resonator,
    analyze_quarter_wave_stub,
    size_helmholtz_cavity_volume,
)
from kenforma.units import inch, mm


def test_expansion_chamber_peak_and_passband_exact_tl() -> None:
    c = 343.0
    l_m = 0.5
    f_peak = c / (4.0 * l_m)
    f_pass = c / (2.0 * l_m)
    res = analyze_expansion_chamber(
        duct_diameter=50.0 * mm,
        chamber_diameter=150.0 * mm,
        chamber_length=500.0 * mm,
        freqs_hz=[f_peak, f_pass],
        speed_of_sound_m_s=c,
    )
    m = 9.0
    expected_peak = 10.0 * math.log10(1.0 + 0.25 * ((m - 1.0 / m) ** 2))
    assert res.expansion_ratio_m == pytest.approx(9.0, rel=1e-12)
    assert res.peak_tl_db == pytest.approx(expected_peak, rel=1e-12)
    assert res.tl_db[0] == pytest.approx(expected_peak, rel=1e-12)
    assert res.tl_db[1] == pytest.approx(0.0, abs=1e-10)
    assert res.plane_wave_cutoff_hz == pytest.approx(1.8412 * c / (math.pi * 0.15), rel=1e-9)


def test_helmholtz_sizing_roundtrip_and_flange_end_correction() -> None:
    target_hz = 180.0
    vol_cm3 = size_helmholtz_cavity_volume(target_hz, 25.0 * mm, 40.0 * mm, flanged=True)
    res_fl = analyze_helmholtz_resonator(
        duct_diameter=60.0 * mm,
        neck_diameter=25.0 * mm,
        neck_length=40.0 * mm,
        cavity_volume_cm3=vol_cm3,
        freqs_hz=[90.0, target_hz, 360.0],
        flanged=True,
    )
    res_unfl = analyze_helmholtz_resonator(
        duct_diameter=60.0 * mm,
        neck_diameter=25.0 * mm,
        neck_length=40.0 * mm,
        cavity_volume_cm3=vol_cm3,
        freqs_hz=[90.0, target_hz, 360.0],
        flanged=False,
    )
    assert res_fl.tuning_freq_hz == pytest.approx(target_hz, rel=1e-10)
    assert res_fl.tl_db[1] > res_fl.tl_db[0] and res_fl.tl_db[1] > res_fl.tl_db[2]
    assert res_fl.tuning_freq_hz < res_unfl.tuning_freq_hz


def test_quarter_wave_stub_odd_harmonics_and_combined_silencer() -> None:
    qw = analyze_quarter_wave_stub(
        duct_diameter=50.0 * mm,
        stub_diameter=50.0 * mm,
        stub_length=250.0 * mm,
        include_end_correction=False,
        n_harmonics=3,
        speed_of_sound_m_s=343.0,
    )
    f1, f2, f3 = qw.resonant_freqs_hz
    assert f1 == pytest.approx(343.0 / (4.0 * 0.25), rel=1e-12)
    assert f2 == pytest.approx(3.0 * f1, rel=1e-12)
    assert f3 == pytest.approx(5.0 * f1, rel=1e-12)

    # Combine expansion chamber + Helmholtz tuned to its passband trough (343 Hz)
    freqs = list(np.linspace(100.0, 600.0, 51))
    ec = analyze_expansion_chamber(50.0 * mm, 150.0 * mm, 500.0 * mm, freqs_hz=freqs)
    f_pass = ec.first_passband_freq_hz
    vol_pass = size_helmholtz_cavity_volume(f_pass, 30.0 * mm, 30.0 * mm, flanged=True)
    hh = analyze_helmholtz_resonator(50.0 * mm, 30.0 * mm, 30.0 * mm, vol_pass, freqs_hz=freqs)
    comb = analyze_combined_silencer([ec, hh])
    assert comb.peak_tl_db >= ec.peak_tl_db
    assert comb.mean_tl_db > float(np.mean(ec.tl_db))


def test_inch_mm_parity_json_roundtrip_and_refusals() -> None:
    ec_mm = analyze_expansion_chamber(50.8 * mm, 152.4 * mm, 508.0 * mm)
    ec_in = analyze_expansion_chamber(2.0 * inch, 6.0 * inch, 20.0 * inch)
    assert ec_in.peak_tl_db == pytest.approx(ec_mm.peak_tl_db, rel=1e-12)
    assert ec_in.first_peak_freq_hz == pytest.approx(ec_mm.first_peak_freq_hz, rel=1e-12)

    hh = analyze_helmholtz_resonator(50.0 * mm, 20.0 * mm, 30.0 * mm, 500.0)
    qw = analyze_quarter_wave_stub(50.0 * mm, 40.0 * mm, 200.0 * mm)
    comb = analyze_combined_silencer([ec_mm])
    for obj in (ec_mm, hh, qw, comb):
        assert json.loads(json.dumps(obj.to_dict())) is not None

    with pytest.raises(TypeError):
        analyze_expansion_chamber(50.0, 150.0 * mm, 500.0 * mm)
    with pytest.raises(ValueError, match='must exceed'):
        analyze_expansion_chamber(150.0 * mm, 100.0 * mm, 500.0 * mm)
    with pytest.raises(ValueError, match='same freqs_hz'):
        analyze_combined_silencer([ec_mm, hh])
    with pytest.raises(ValueError, match='at least one'):
        analyze_combined_silencer([])


def test_zero_occ_qt_opengl_import_hygiene() -> None:
    code = (
        'import sys; '
        'import kenforma.physics.acoustic_silencer as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "analyze_helmholtz_resonator")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
