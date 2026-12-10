"""Tests for 4-pole transfer-matrix expansion muffler, Helmholtz resonator & backpressure."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.physics.acoustics_muffler import (
    ExhaustGasState,
    ExpansionChamberSpec,
    HelmholtzResonatorSpec,
    PerforatedTubeSpec,
    analyze_muffler_system,
    helmholtz_resonance_hz,
)
from kenforma.units import inch, mm


def test_expansion_chamber_matches_exact_analytical_tl() -> None:
    d_in = 50.0 * mm
    d_ch = 150.0 * mm  # area ratio m = 9
    l_ch = 400.0 * mm
    gas = ExhaustGasState(density_kg_m3=1.2, speed_of_sound_m_s=343.2, mass_flow_kg_s=0.06)
    freqs = (100.0, 214.5, 429.0, 643.5)  # k*L = pi/2 at 214.5 Hz, pi at 429 Hz
    res = analyze_muffler_system(
        [ExpansionChamberSpec(d_in, d_ch, l_ch)],
        inlet_diameter=d_in,
        gas=gas,
        frequencies_hz=freqs,
    )
    m = 9.0
    for f_hz, tl_calc in zip(freqs, res.transmission_loss_db):
        k_l = (2.0 * math.pi * f_hz / 343.2) * 0.4
        tl_exact = 10.0 * math.log10(1.0 + 0.25 * ((m - 1.0 / m) ** 2) * (math.sin(k_l) ** 2))
        assert tl_calc == pytest.approx(tl_exact, abs=1e-6)
    assert res.backpressure_pa > 0.0


def test_helmholtz_notch_and_cascaded_perforated_muffler() -> None:
    hr = HelmholtzResonatorSpec(
        main_duct_diameter=50.0 * mm,
        neck_diameter=25.0 * mm,
        neck_length=40.0 * mm,
        cavity_volume_l=1.5,
        damping_resistance_ratio=0.01,
    )
    f0 = helmholtz_resonance_hz(hr, speed_of_sound_m_s=343.2)
    assert 100.0 < f0 < 400.0

    # Peak TL occurs right at tuned Helmholtz frequency f0
    res_hr = analyze_muffler_system(
        [hr],
        inlet_diameter=50.0 * mm,
        frequencies_hz=(0.6 * f0, f0, 1.5 * f0),
    )
    assert res_hr.peak_tl_freq_hz == pytest.approx(f0, rel=1e-9)
    assert res_hr.peak_tl_db > 15.0

    # Cascading expansion + Helmholtz + perforated tube boosts broadband mean TL
    combo = analyze_muffler_system(
        [
            ExpansionChamberSpec(50.0 * mm, 140.0 * mm, 350.0 * mm),
            hr,
            PerforatedTubeSpec(50.0 * mm, 120.0 * mm, 300.0 * mm),
        ],
        inlet_diameter=50.0 * mm,
    )
    assert len(combo.element_summary) == 3
    assert combo.mean_tl_db > 10.0

    payload = json.loads(json.dumps(combo.to_dict()))
    assert len(payload['frequencies_hz']) == len(payload['transmission_loss_db'])


def test_pint_inch_mm_parity_and_refusals() -> None:
    r_mm = analyze_muffler_system(
        [ExpansionChamberSpec(50.8 * mm, 152.4 * mm, 304.8 * mm)],
        inlet_diameter=50.8 * mm,
        frequencies_hz=(250.0, 500.0),
    )
    r_in = analyze_muffler_system(
        [ExpansionChamberSpec(2.0 * inch, 6.0 * inch, 12.0 * inch)],
        inlet_diameter=2.0 * inch,
        frequencies_hz=(250.0, 500.0),
    )
    assert r_mm.mean_tl_db == pytest.approx(r_in.mean_tl_db, rel=1e-9)
    assert r_mm.backpressure_pa == pytest.approx(r_in.backpressure_pa, rel=1e-9)

    with pytest.raises(TypeError):
        analyze_muffler_system([ExpansionChamberSpec(50.0, 150.0 * mm, 300.0 * mm)], inlet_diameter=50.0 * mm)
    with pytest.raises(ValueError):
        analyze_muffler_system([], inlet_diameter=50.0 * mm)
    with pytest.raises(ValueError):
        analyze_muffler_system([ExpansionChamberSpec(100.0 * mm, 80.0 * mm, 300.0 * mm)], inlet_diameter=100.0 * mm)


def test_fresh_subprocess_zero_occ_qt_gl() -> None:
    code = (
        'import sys\n'
        'import kenforma.physics.acoustics_muffler\n'
        'loaded = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not loaded, f"Unexpected heavy imports: {loaded}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
