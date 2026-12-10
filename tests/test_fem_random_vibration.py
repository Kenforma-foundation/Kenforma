"""Tests for kenforma.fem.random_vibration (pure-Python + NumPy, zero OCC/Qt)."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.fem.random_vibration import (
    analyze_miles_sdof,
    analyze_steinberg_3band_fatigue,
    compute_steinberg_pcb_allowable_deflection,
    integrate_psd_grms,
    integrate_sdof_response_grms,
    interpolate_psd,
)
from kenforma.units import inch, mm


def test_psd_log_log_integration_presets_and_special_slopes() -> None:
    gevs = integrate_psd_grms('nasa_gevs_14_1grms')
    assert gevs.g_rms == pytest.approx(14.1, abs=0.1)
    acc = integrate_psd_grms('nasa_gevs_acceptance')
    assert acc.g_rms == pytest.approx(gevs.g_rms / math.sqrt(2.0), rel=1e-9)

    # Flat white noise: area = W * (f2 - f1)
    flat = integrate_psd_grms([(100.0, 0.1), (500.0, 0.1)])
    assert flat.mean_square_g2 == pytest.approx(40.0, rel=1e-12)
    assert flat.g_rms == pytest.approx(math.sqrt(40.0), rel=1e-12)
    assert flat.segment_slopes_db_oct[0] == pytest.approx(0.0, abs=1e-12)

    # Exact m = -1 (-3 dB/oct) analytical branch: W1 * f1 * ln(f2 / f1)
    m_neg1 = integrate_psd_grms([(100.0, 0.2), (200.0, 0.1)])
    assert m_neg1.mean_square_g2 == pytest.approx(0.2 * 100.0 * math.log(2.0), rel=1e-12)
    assert interpolate_psd([(100.0, 0.2), (200.0, 0.1)], 150.0) == pytest.approx(0.2 * (100.0 / 150.0), rel=1e-12)


def test_miles_equation_and_numerical_sdof_agreement() -> None:
    miles = analyze_miles_sdof(fn_hz=200.0, q_factor=10.0, psd_or_w0='nasa_gevs_14_1grms')
    expected_grms = math.sqrt(0.5 * math.pi * 200.0 * 10.0 * 0.16)
    assert miles.input_psd_g2_hz == pytest.approx(0.16, rel=1e-12)
    assert miles.g_rms_response == pytest.approx(expected_grms, rel=1e-12)
    assert miles.g_3sigma_response == pytest.approx(3.0 * expected_grms, rel=1e-12)
    assert miles.z_3sigma_mm == pytest.approx(3.0 * miles.z_rms_mm, rel=1e-12)
    assert miles.damping_ratio == pytest.approx(0.05, rel=1e-12)

    # Full SDOF transfer-function integral on wide flat PSD closely matches Miles' equation
    wide_flat = [(10.0, 0.1), (2000.0, 0.1)]
    m_flat = analyze_miles_sdof(200.0, 10.0, wide_flat)
    num_grms = integrate_sdof_response_grms(200.0, 10.0, wide_flat, n_grid=3000)
    assert num_grms == pytest.approx(m_flat.g_rms_response, rel=0.05)


def test_steinberg_3band_fatigue_and_damage_scaling() -> None:
    f1 = analyze_steinberg_3band_fatigue(
        fn_hz=200.0, sigma_1_mpa=25.0, duration_hours=2.0, s_ref_mpa=150.0, n_ref_cycles=1e7, basquin_slope_b=6.4
    )
    assert f1.total_cycles == pytest.approx(200.0 * 2.0 * 3600.0, rel=1e-12)
    assert f1.damage_3sigma > f1.damage_2sigma > f1.damage_1sigma
    assert f1.cumulative_damage == pytest.approx(f1.damage_1sigma + f1.damage_2sigma + f1.damage_3sigma, rel=1e-12)
    assert f1.predicted_life_hours == pytest.approx(2.0 / f1.cumulative_damage, rel=1e-12)
    assert f1.passes_fatigue is True

    # Doubling RMS stress scales Miner damage by 2^b
    f2 = analyze_steinberg_3band_fatigue(
        fn_hz=200.0, sigma_1_mpa=50.0, duration_hours=2.0, s_ref_mpa=150.0, n_ref_cycles=1e7, basquin_slope_b=6.4
    )
    assert f2.cumulative_damage == pytest.approx(f1.cumulative_damage * (2.0 ** 6.4), rel=1e-9)

    f_fail = analyze_steinberg_3band_fatigue(
        fn_hz=200.0, sigma_1_mpa=120.0, duration_hours=2.0, s_ref_mpa=150.0, n_ref_cycles=1e7, basquin_slope_b=6.4
    )
    assert f_fail.cumulative_damage > 1.0
    assert f_fail.passes_fatigue is False


def test_steinberg_pcb_deflection_pint_parity_json_and_refusals() -> None:
    pcb_mm = compute_steinberg_pcb_allowable_deflection(
        pcb_length=152.4 * mm,
        pcb_thickness=1.524 * mm,
        component_length=25.4 * mm,
        component_type='qfp',
        actual_z_3sigma=0.254 * mm,
    )
    pcb_in = compute_steinberg_pcb_allowable_deflection(
        pcb_length=6.0 * inch,
        pcb_thickness=0.06 * inch,
        component_length=1.0 * inch,
        component_type='qfp',
        actual_z_3sigma=0.01 * inch,
    )
    assert pcb_in.z_allow_3sigma_mm == pytest.approx(pcb_mm.z_allow_3sigma_mm, rel=1e-12)
    assert pcb_in.deflection_margin == pytest.approx(pcb_mm.deflection_margin, rel=1e-12)
    assert pcb_mm.passes_deflection is True

    bga = compute_steinberg_pcb_allowable_deflection(152.4 * mm, 1.524 * mm, 25.4 * mm, component_type='bga')
    dip = compute_steinberg_pcb_allowable_deflection(152.4 * mm, 1.524 * mm, 25.4 * mm, component_type='dip')
    assert bga.z_allow_3sigma_mm < pcb_mm.z_allow_3sigma_mm < dip.z_allow_3sigma_mm

    for obj in (
        integrate_psd_grms('nasa_gevs_14_1grms'),
        analyze_miles_sdof(200.0, 10.0, 0.16),
        analyze_steinberg_3band_fatigue(200.0, 25.0, 1.0, 150.0),
        pcb_mm,
    ):
        assert json.loads(json.dumps(obj.to_dict())) is not None

    with pytest.raises(TypeError):
        compute_steinberg_pcb_allowable_deflection(150.0, 1.6 * mm, 20.0 * mm)
    with pytest.raises(ValueError, match='strictly increasing'):
        integrate_psd_grms([(100.0, 0.1), (50.0, 0.1)])
    with pytest.raises(ValueError, match='outside PSD range'):
        interpolate_psd('nasa_gevs_14_1grms', 5000.0)
    with pytest.raises(ValueError, match='Unknown component_type'):
        compute_steinberg_pcb_allowable_deflection(150.0 * mm, 1.6 * mm, 20.0 * mm, component_type='unknown')


def test_zero_occ_qt_opengl_import_hygiene() -> None:
    code = (
        'import sys; '
        'import kenforma.fem.random_vibration as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "analyze_steinberg_3band_fatigue")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
