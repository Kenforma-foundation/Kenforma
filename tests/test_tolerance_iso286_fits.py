"""Tests for Sprint 23 Track 2: ISO 286 Limits & Fits and Press-Fit Torque.

Covers:
- Exact 25 mm ISO 286-1 H7/g6 (clearance), H7/k6 (transition), H7/p6 (interference)
- Lamé press-fit interface pressure, push-off force, torque & hub hoop stress
- Mixed ``mm`` / ``inch`` Pint length conversion & ``.to_dict()``
- Pint ``TypeError``, invalid spec, and out-of-range refusals
- Fresh-subprocess zero-OCC and zero-PyQt6 import probe.
"""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from kenforma.tolerance.iso286_fits import (
    compute_iso286_fit,
    compute_press_fit_torque,
    standard_tolerance_factor_um,
)
from kenforma.units import inch, mm


class TestISO286LimitsAndFits:
    """ISO 286-1 table accuracy and Lamé press-fit mechanics tests."""

    def test_25mm_h7g6_h7k6_h7p6_exact_iso286_values(self):
        # 25 mm sits in (18, 30] step: IT7 = 21 um, IT6 = 13 um
        # H7 = +21 / 0 um; g6 = -7 / -20 um -> min_clr = +7 um, max_clr = +41 um (clearance)
        f_clr = compute_iso286_fit(25.0 * mm, 'H7', 'g6')
        assert f_clr.fit_type == 'clearance'
        assert f_clr.hole_upper_um == 21.0 and f_clr.hole_lower_um == 0.0
        assert f_clr.shaft_upper_um == -7.0 and f_clr.shaft_lower_um == -20.0
        assert math.isclose(f_clr.min_clearance_mm, 0.007, abs_tol=1e-9)
        assert math.isclose(f_clr.max_clearance_mm, 0.041, abs_tol=1e-9)
        assert f_clr.to_dict()['fit_type'] == 'clearance'

        # H7/k6: k6 = +15 / +2 um -> min_clr = -15 um, max_clr = +19 um (transition)
        f_trn = compute_iso286_fit(25.0 * mm, 'H7', 'k6')
        assert f_trn.fit_type == 'transition'
        assert math.isclose(f_trn.min_clearance_mm, -0.015, abs_tol=1e-9)
        assert math.isclose(f_trn.max_clearance_mm, 0.019, abs_tol=1e-9)

        # H7/p6: p6 = +35 / +22 um -> min_clr = -35 um, max_clr = -1 um (interference)
        f_int = compute_iso286_fit(25.0 * mm, 'H7', 'p6')
        assert f_int.fit_type == 'interference'
        assert math.isclose(f_int.min_clearance_mm, -0.035, abs_tol=1e-9)
        assert math.isclose(f_int.max_clearance_mm, -0.001, abs_tol=1e-9)

        # Inch nominal diameter (1.0 in = 25.4 mm, same 18..30 step)
        f_in = compute_iso286_fit(1.0 * inch, 'H7', 'g6')
        assert f_in.fit_type == 'clearance'
        assert f_in.hole_upper_um == 21.0
        assert standard_tolerance_factor_um(25.0) > 1.2

    def test_press_fit_lame_pressure_torque_and_scaling(self):
        pf1 = compute_press_fit_torque(
            nominal_diameter=25.0 * mm,
            hub_outer_diameter=50.0 * mm,
            engagement_length=30.0 * mm,
            radial_interference=0.015 * mm,
            elastic_modulus_gpa=207.0,
            friction_coeff=0.15,
        )
        # r = 12.5, ro = 25 -> 1 - (r/ro)^2 = 0.75
        expected_p = (207000.0 * 0.015 / 25.0) * 0.75
        assert math.isclose(pf1.interface_pressure_mpa, expected_p, rel_tol=1e-9)
        assert pf1.hub_inner_hoop_stress_mpa > pf1.interface_pressure_mpa
        assert pf1.axial_push_off_force_n > 0.0
        assert pf1.max_torque_nm > 0.0
        assert 'max_torque_nm' in pf1.to_dict()

        # Doubling radial interference doubles pressure & torque linearly
        pf2 = compute_press_fit_torque(
            nominal_diameter=25.0 * mm,
            hub_outer_diameter=50.0 * mm,
            engagement_length=30.0 * mm,
            radial_interference=0.030 * mm,
        )
        assert math.isclose(pf2.max_torque_nm, 2.0 * pf1.max_torque_nm, rel_tol=1e-9)

    def test_pint_and_validation_refusals(self):
        with pytest.raises(TypeError):
            compute_iso286_fit(25.0, 'H7', 'g6')
        with pytest.raises(ValueError, match='ISO 286-1 range'):
            compute_iso286_fit(600.0 * mm, 'H7', 'g6')
        with pytest.raises(ValueError, match='Unsupported hole symbol'):
            compute_iso286_fit(25.0 * mm, 'Z7', 'g6')
        with pytest.raises(ValueError, match='Unsupported IT grade'):
            compute_iso286_fit(25.0 * mm, 'H7', 'g15')
        with pytest.raises(TypeError):
            compute_press_fit_torque(25.0, 50.0 * mm, 30.0 * mm, 0.01 * mm)
        with pytest.raises(ValueError, match='hub_outer_diameter'):
            compute_press_fit_torque(25.0 * mm, 20.0 * mm, 30.0 * mm, 0.01 * mm)


def test_fresh_subprocess_zero_occ_and_zero_qt_import_probe():
    code = (
        'import sys\n'
        'import kenforma.tolerance.iso286_fits\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith("OCC.") '
        'or m == "PyQt6" or m.startswith("PyQt6.")]\n'
        'assert not bad, f"Unexpected OCC/PyQt6 imports: {bad}"\n'
        'print("ZERO_OCC_QT_OK")\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    assert 'ZERO_OCC_QT_OK' in proc.stdout
