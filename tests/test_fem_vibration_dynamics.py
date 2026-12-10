"""Tests for Sprint 24 Track 2: Mechanical Vibration & Shaft Critical Speed.

Covers:
- Exact SDOF resonance ``DMF == 1 / (2 * zeta)`` and 90-degree phase lag
- Base-isolation transmissibility ``TR < 1`` for ``r > sqrt(2)`` and ``TR == 1`` at ``r == sqrt(2)``
- Damping regimes (underdamped, critically_damped, overdamped)
- Dunkerley shaft whirling critical speed: single-disk exact bound, multi-disk lower bound,
  resonance margin warning (< 20%), and inch/mm Pint conversion
- Pint ``TypeError`` & validation refusals
- Fresh-subprocess zero-OCC, zero-PyQt6, and zero-gmsh import probe.
"""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from kenforma.fem.vibration_dynamics import (
    analyze_sdof_vibration,
    analyze_shaft_critical_speed,
)
from kenforma.units import inch, mm


class TestVibrationAndRotorDynamics:
    """SDOF harmonic response, transmissibility, and Dunkerley critical speed tests."""

    def test_sdof_resonance_dmf_and_isolation_transmissibility(self):
        # m = 2 kg, k = 800 N/m -> wn = 20 rad/s -> fn = 20 / (2*pi) Hz
        fn = 20.0 / (2.0 * math.pi)
        zeta = 0.05

        # Exact resonance (r == 1): DMF == 1 / (2*zeta) == 10.0, phase == 90 deg
        r_res = analyze_sdof_vibration(2.0, 800.0, zeta, fn, force_amplitude_n=10.0)
        assert r_res.regime == 'underdamped'
        assert math.isclose(r_res.frequency_ratio_r, 1.0, rel_tol=1e-12)
        assert math.isclose(r_res.dynamic_magnification_factor, 1.0 / (2.0 * zeta), rel_tol=1e-12)
        assert math.isclose(r_res.phase_lag_deg, 90.0, abs_tol=1e-9)
        assert math.isclose(r_res.displacement_amplitude_m, (10.0 / 800.0) * 10.0, rel_tol=1e-12)
        assert r_res.transmissibility > 1.0
        assert 'transmissibility' in r_res.to_dict()

        # Isolation crossover r == sqrt(2): TR == 1.0 identically for any zeta
        r_cross = analyze_sdof_vibration(2.0, 800.0, 0.25, fn * math.sqrt(2.0))
        assert math.isclose(r_cross.transmissibility, 1.0, rel_tol=1e-12)

        # Isolation zone r == 3.0 > sqrt(2): TR < 1.0
        r_iso = analyze_sdof_vibration(2.0, 800.0, 0.10, fn * 3.0)
        assert r_iso.transmissibility < 0.2

        # Critically damped & overdamped regimes
        assert analyze_sdof_vibration(1.0, 100.0, 1.0, 1.0).regime == 'critically_damped'
        assert analyze_sdof_vibration(1.0, 100.0, 1.5, 1.0).regime == 'overdamped'

    def test_dunkerley_shaft_critical_speed_and_resonance_margin(self):
        # Single mid-span disk on 500 mm, 25 mm steel shaft
        res1 = analyze_shaft_critical_speed(
            span=500.0 * mm,
            shaft_diameter=25.0 * mm,
            elastic_modulus_gpa=207.0,
            disk_masses_kg=[5.0],
            disk_positions=[250.0 * mm],
            operating_rpm=1000.0,
        )
        # Dunkerley combines shaft + disk -> strictly lower than both individually
        assert res1.critical_speed_rpm < res1.shaft_only_critical_rpm
        assert res1.critical_speed_rpm < res1.disk_critical_rpms[0]
        assert res1.resonance_warning is False
        assert 'critical_speed_rpm' in res1.to_dict()

        # Adding a second disk lowers the first critical speed further
        res2 = analyze_shaft_critical_speed(
            span=500.0 * mm,
            shaft_diameter=25.0 * mm,
            elastic_modulus_gpa=207.0,
            disk_masses_kg=[5.0, 3.0],
            disk_positions=[250.0 * mm, 125.0 * mm],
            operating_rpm=res1.critical_speed_rpm * 0.90,
        )
        assert res2.critical_speed_rpm < res1.critical_speed_rpm

        # Operating within 20% of critical speed triggers resonance_warning
        res_near = analyze_shaft_critical_speed(
            span=500.0 * mm,
            shaft_diameter=25.0 * mm,
            elastic_modulus_gpa=207.0,
            disk_masses_kg=[5.0],
            disk_positions=[250.0 * mm],
            operating_rpm=res1.critical_speed_rpm * 0.92,
        )
        assert res_near.resonance_warning is True
        assert res_near.separation_margin_pct < 20.0

        # Inch unit conversion matches mm identically
        res_in = analyze_shaft_critical_speed(
            span=(500.0 / 25.4) * inch,
            shaft_diameter=(25.0 / 25.4) * inch,
            elastic_modulus_gpa=207.0,
            disk_masses_kg=[5.0],
            disk_positions=[(250.0 / 25.4) * inch],
            operating_rpm=1000.0,
        )
        assert math.isclose(res_in.critical_speed_rpm, res1.critical_speed_rpm, rel_tol=1e-9)

    def test_pint_and_validation_refusals(self):
        # Undamped exact resonance refused
        fn = 10.0 / (2.0 * math.pi)
        with pytest.raises(ValueError, match='Undamped resonance'):
            analyze_sdof_vibration(1.0, 100.0, 0.0, fn)

        # Bare floats refused with TypeError
        with pytest.raises(TypeError):
            analyze_shaft_critical_speed(500.0, 25.0 * mm, 207.0, [5.0], [250.0 * mm], 1000.0)
        with pytest.raises(TypeError):
            analyze_shaft_critical_speed(500.0 * mm, 25.0 * mm, 207.0, [5.0], [250.0], 1000.0)
        # Disk outside span refused
        with pytest.raises(ValueError, match='strictly inside span'):
            analyze_shaft_critical_speed(500.0 * mm, 25.0 * mm, 207.0, [5.0], [500.0 * mm], 1000.0)


def test_fresh_subprocess_zero_occ_qt_gmsh_import_probe():
    code = (
        'import sys\n'
        'import kenforma.fem.vibration_dynamics\n'
        'bad = [m for m in sys.modules if m in ("OCC", "PyQt6", "gmsh") '
        'or m.startswith(("OCC.", "PyQt6.", "gmsh."))]\n'
        'assert not bad, f"Unexpected OCC/PyQt6/gmsh imports: {bad}"\n'
        'print("ZERO_OCC_QT_GMSH_OK")\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    assert 'ZERO_OCC_QT_GMSH_OK' in proc.stdout
