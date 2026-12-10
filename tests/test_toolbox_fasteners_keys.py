"""Tests for Sprint 22 Track 2: ISO Metric Bolts & DIN 6885 Parallel Shaft Keys.

Covers:
- ISO 898-1 M8 8.8 & M12 10.9 proof load, preload, and tightening torque exact checks
- Property class scaling (4.8 < 8.8 < 10.9 < 12.9)
- DIN 6885 parallel key lookup & shear vs bearing governing failure modes
- Mixed ``mm`` / ``inch`` Pint length conversion
- Pint ``TypeError`` & unknown size/class/out-of-range refusals
- Fresh-subprocess zero-OCC and zero-PyQt6 import probe.
"""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from kenforma.toolbox.fasteners_and_keys import (
    METRIC_BOLT_TABLE,
    PROPERTY_CLASSES,
    compute_bolt_torque_and_preload,
    design_parallel_key,
)
from kenforma.units import inch, mm


class TestFastenersAndKeys:
    """ISO 898-1 metric bolts and DIN 6885 parallel shaft keys tests."""

    def test_m8_88_and_m12_109_exact_preload_and_torque(self):
        # M8 8.8: As = 36.6 mm^2, proof = 600 MPa -> Fp = 21.96 kN
        # Fi = 0.75 * 21.96 = 16.47 kN; T = 0.20 * 16.47 * 8 = 26.352 N*m
        m8 = compute_bolt_torque_and_preload('M8', '8.8', nut_factor_k=0.20, preload_fraction=0.75)
        assert math.isclose(m8.proof_load_kn, 21.96, rel_tol=1e-9)
        assert math.isclose(m8.target_preload_kn, 16.47, rel_tol=1e-9)
        assert math.isclose(m8.tightening_torque_nm, 26.352, rel_tol=1e-9)
        assert math.isclose(m8.tensile_stress_mpa, 450.0, rel_tol=1e-9)
        assert math.isclose(m8.min_thread_engagement_mm, 8.0, rel_tol=1e-9)
        assert m8.to_dict()['size'] == 'M8'

        # M12 10.9: As = 84.3 mm^2, proof = 830 MPa -> Fp = 69.969 kN
        # Fi = 0.75 * 69.969 = 52.47675 kN; T = 0.20 * 52.47675 * 12 = 125.9442 N*m
        m12 = compute_bolt_torque_and_preload('m12', '10.9')
        assert math.isclose(m12.proof_load_kn, 69.969, rel_tol=1e-9)
        assert math.isclose(m12.tightening_torque_nm, 125.9442, rel_tol=1e-9)

        # Property class ordering strictly monotonic
        torques = [
            compute_bolt_torque_and_preload('M10', cls).tightening_torque_nm
            for cls in ('4.8', '8.8', '10.9', '12.9')
        ]
        assert torques == sorted(torques) and len(set(torques)) == 4
        assert len(METRIC_BOLT_TABLE) == 10
        assert len(PROPERTY_CLASSES) == 4

    def test_din_6885_parallel_key_shear_vs_bearing_and_inch_conversion(self):
        # 25 mm shaft -> DIN 6885 8 x 7 key (b=8, h=7)
        # T = 100 N*m -> Ft = 2000 * 100 / 25 = 8000 N
        # Case 1: bearing governs (tau_allow=60 MPa -> L_s=16.67, sig_b=100 MPa -> L_b=22.86)
        k_bear = design_parallel_key(25.0 * mm, torque_nm=100.0, allowable_shear_mpa=60.0, allowable_bearing_mpa=100.0)
        assert k_bear.key_width_b_mm == 8.0 and k_bear.key_height_h_mm == 7.0
        assert math.isclose(k_bear.tangential_force_n, 8000.0, rel_tol=1e-9)
        assert math.isclose(k_bear.required_length_shear_mm, 8000.0 / (8.0 * 60.0), rel_tol=1e-9)
        assert math.isclose(k_bear.required_length_bearing_mm, 8000.0 / (3.5 * 100.0), rel_tol=1e-9)
        assert k_bear.governing_mode == 'bearing'
        assert k_bear.to_dict()['governing_mode'] == 'bearing'

        # Case 2: shear governs (tau_allow=40 MPa -> L_s=25.0, sig_b=150 MPa -> L_b=15.24)
        k_shear = design_parallel_key(25.0 * mm, torque_nm=100.0, allowable_shear_mpa=40.0, allowable_bearing_mpa=150.0)
        assert k_shear.governing_mode == 'shear'
        assert math.isclose(k_shear.required_length_mm, 25.0, rel_tol=1e-9)

        # Inch shaft: 1.0 inch = 25.4 mm -> same 8 x 7 DIN 6885 key
        k_in = design_parallel_key(1.0 * inch, torque_nm=100.0, allowable_shear_mpa=60.0, allowable_bearing_mpa=100.0)
        assert k_in.key_width_b_mm == 8.0 and k_in.key_height_h_mm == 7.0

    def test_pint_and_lookup_refusals(self):
        with pytest.raises(TypeError):
            design_parallel_key(25.0, 100.0, 60.0, 100.0)
        with pytest.raises(ValueError, match='DIN 6885'):
            design_parallel_key(4.0 * mm, 10.0, 60.0, 100.0)
        with pytest.raises(KeyError):
            compute_bolt_torque_and_preload('M99', '8.8')
        with pytest.raises(KeyError):
            compute_bolt_torque_and_preload('M8', '99.9')
        with pytest.raises(ValueError):
            compute_bolt_torque_and_preload('M8', '8.8', preload_fraction=1.2)


def test_fresh_subprocess_zero_occ_and_zero_qt_import_probe():
    code = (
        'import sys\n'
        'import kenforma.toolbox.fasteners_and_keys\n'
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
