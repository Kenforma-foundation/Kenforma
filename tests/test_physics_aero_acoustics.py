"""Tests for pure-Python + NumPy aerodynamics (NACA 4-digit) & acoustics engine."""

from __future__ import annotations

import subprocess
import sys

import pytest

from kenforma.physics.aero_acoustics import (
    AcousticResult,
    AirfoilPolarResult,
    NACA4ProfileResult,
    analyze_acoustic_attenuation,
    analyze_airfoil_polar,
    combine_decibels,
    naca4_coordinates,
)
from kenforma.units import degree, inch, mm


def test_naca4_symmetric_vs_cambered_and_polar():
    # 1. Symmetric NACA 0012: zero camber, zero lift at aoa = 0 deg
    p0012 = naca4_coordinates('0012', chord=100.0 * mm, n_points=41)
    assert isinstance(p0012, NACA4ProfileResult)
    assert p0012.max_camber_pct == pytest.approx(0.0)
    assert p0012.max_thickness_pct == pytest.approx(12.0)
    assert p0012.zero_lift_aoa_deg == pytest.approx(0.0, abs=1e-9)
    assert len(p0012.upper_xy_mm) == 41

    pol_0012_0 = analyze_airfoil_polar('0012', 0.0, 30.0, 200.0 * mm, 1200.0 * mm)
    assert isinstance(pol_0012_0, AirfoilPolarResult)
    assert pol_0012_0.cl == pytest.approx(0.0, abs=1e-9)
    assert pol_0012_0.lift_n == pytest.approx(0.0, abs=1e-9)
    assert pol_0012_0.cd_induced == pytest.approx(0.0, abs=1e-9)

    # 2. Cambered NACA 2412: negative zero-lift AoA -> positive lift at aoa = 0 deg
    pol_2412_0 = analyze_airfoil_polar('2412', 0.0, 30.0, 200.0 * mm, 1200.0 * mm)
    assert pol_2412_0.zero_lift_aoa_deg < -1.5
    assert pol_2412_0.cl > 0.1
    assert pol_2412_0.lift_n > 0.0
    assert pol_2412_0.drag_power_w == pytest.approx(pol_2412_0.drag_n * 30.0, rel=1e-9)
    assert pol_2412_0.to_dict()['naca_code'] == '2412'

    # 3. Higher aspect ratio strictly reduces induced drag at same Cl / AoA
    pol_low_ar = analyze_airfoil_polar('0012', 5.0, 30.0, 200.0 * mm, 800.0 * mm)
    pol_high_ar = analyze_airfoil_polar('0012', 5.0, 30.0, 200.0 * mm, 2400.0 * mm)
    assert pol_high_ar.lift_to_drag > pol_low_ar.lift_to_drag

    # 4. Inch/mm unit equivalence
    pol_in = analyze_airfoil_polar('2412', 4.0, 25.0, (200.0 / 25.4) * inch, (1200.0 / 25.4) * inch)
    pol_mm = analyze_airfoil_polar('2412', 4.0, 25.0, 200.0 * mm, 1200.0 * mm)
    assert pol_in.lift_n == pytest.approx(pol_mm.lift_n, rel=1e-9)


def test_acoustic_spreading_mass_law_and_db_addition():
    # Doubling distance from 1 m to 2 m in free field (wall_mass=0) drops SPL by 6.0206 dB
    r_free = analyze_acoustic_attenuation(90.0, distance_m=2.0, wall_mass_kg_m2=0.0, freq_hz=500.0, ref_distance_m=1.0)
    assert isinstance(r_free, AcousticResult)
    assert r_free.spreading_loss_db == pytest.approx(6.0205999, abs=1e-4)
    assert r_free.transmission_loss_db == pytest.approx(0.0)
    assert r_free.receiver_spl_db == pytest.approx(90.0 - 6.0205999, abs=1e-4)

    # Heavy enclosure wall adds positive mass-law transmission loss
    r_wall = analyze_acoustic_attenuation(90.0, distance_m=2.0, wall_mass_kg_m2=20.0, freq_hz=500.0, ref_distance_m=1.0)
    assert r_wall.transmission_loss_db > 20.0
    assert r_wall.receiver_spl_db < r_free.receiver_spl_db
    assert r_wall.to_dict()['freq_hz'] == pytest.approx(500.0)

    # Combining two identical 80 dB sources yields 83.0103 dB (+3.01 dB)
    assert combine_decibels([80.0, 80.0]) == pytest.approx(83.0103, abs=1e-4)


def test_pint_and_invalid_input_refusals():
    with pytest.raises(TypeError, match='length Quantity'):
        naca4_coordinates('2412', chord=100.0)
    with pytest.raises(TypeError, match='length Quantity'):
        naca4_coordinates('2412', chord=100.0 * degree)
    with pytest.raises(TypeError, match='length Quantity'):
        analyze_airfoil_polar('2412', 4.0, 20.0, 100.0 * mm, 500.0)
    with pytest.raises(ValueError, match='4 digits'):
        naca4_coordinates('24120', chord=100.0 * mm)
    with pytest.raises(ValueError, match='non-empty'):
        combine_decibels([])


def test_zero_occ_qt_import_probe():
    code = (
        'import sys\n'
        'from kenforma.physics.aero_acoustics import naca4_coordinates, analyze_airfoil_polar, analyze_acoustic_attenuation, combine_decibels\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout
