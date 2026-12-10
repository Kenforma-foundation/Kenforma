"""Tests for kenforma.fem.hyperelastic_seal (pure-Python + NumPy, zero OCC/Qt)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.fem.hyperelastic_seal import (
    ORingGlandSpec,
    analyze_oring_gland,
    evaluate_mooney_rivlin_stress,
    shore_a_to_modulus_mpa,
)
from kenforma.units import inch, mm


def test_gent_shore_a_and_mooney_rivlin_tangent_moduli() -> None:
    m50 = shore_a_to_modulus_mpa(50.0)
    m70 = shore_a_to_modulus_mpa(70.0)
    m90 = shore_a_to_modulus_mpa(90.0)
    assert m50.youngs_modulus_mpa < m70.youngs_modulus_mpa < m90.youngs_modulus_mpa
    assert m70.youngs_modulus_mpa == pytest.approx(5.53, rel=0.05)
    assert m70.shear_modulus_mpa == pytest.approx(m70.youngs_modulus_mpa / 3.0, rel=1e-12)

    eps = 1e-5
    e_mpa = m70.youngs_modulus_mpa
    for mode, expected_slope in (
        ('uniaxial', e_mpa),
        ('equibiaxial', 2.0 * e_mpa),
        ('planar', (4.0 / 3.0) * e_mpa),
    ):
        res = evaluate_mooney_rivlin_stress(
            [0.8, 1.0, 1.0 + eps, 1.5], m70.mooney_rivlin_c10_mpa, m70.mooney_rivlin_c01_mpa, mode=mode
        )
        assert res.engineering_stress_mpa[0] < 0.0
        assert res.engineering_stress_mpa[1] == pytest.approx(0.0, abs=1e-12)
        assert res.strain_energy_mj_m3[1] == pytest.approx(0.0, abs=1e-12)
        assert res.engineering_stress_mpa[2] / eps == pytest.approx(expected_slope, rel=1e-3)
        assert res.true_stress_mpa[3] > res.engineering_stress_mpa[3] > 0.0


def test_oring_gland_lindley_force_fill_and_extrusion_checks() -> None:
    good = analyze_oring_gland(
        ORingGlandSpec(
            cord_diameter=3.53 * mm,
            gland_depth=2.80 * mm,
            gland_width=4.80 * mm,
            oring_mean_diameter=28.0 * mm,
            extrusion_gap=0.08 * mm,
            shore_a=70.0,
            sealed_pressure_mpa=10.0,
            service_type='static',
        )
    )
    x = (3.53 - 2.80) / 3.53
    expected_f = good.youngs_modulus_mpa * 3.53 * (1.25 * (x ** 1.5) + 50.0 * (x ** 6))
    assert good.lindley_force_n_per_mm == pytest.approx(expected_f, rel=1e-12)
    assert good.squeeze_ok is True
    assert good.gland_fill_ok is True
    assert good.sealing_ok is True
    assert good.extrusion_ok is True
    assert good.passes_design is True

    # Excessive extrusion gap & overfilled gland fail cleanly
    bad_ext = analyze_oring_gland(
        ORingGlandSpec(3.53 * mm, 2.80 * mm, 4.80 * mm, 28.0 * mm, 0.50 * mm, shore_a=70.0, sealed_pressure_mpa=20.0)
    )
    assert bad_ext.extrusion_ok is False and bad_ext.passes_design is False

    bad_fill = analyze_oring_gland(
        ORingGlandSpec(3.53 * mm, 2.80 * mm, 3.20 * mm, 28.0 * mm, 0.05 * mm, shore_a=70.0, sealed_pressure_mpa=5.0)
    )
    assert bad_fill.gland_fill_ok is False and bad_fill.passes_design is False


def test_inch_mm_parity_json_refusals_and_zero_occ_import_hygiene() -> None:
    r_mm = analyze_oring_gland(
        ORingGlandSpec(3.5306 * mm, 2.794 * mm, 4.826 * mm, 25.4 * mm, 0.0762 * mm)
    )
    r_in = analyze_oring_gland(
        ORingGlandSpec(0.139 * inch, 0.110 * inch, 0.190 * inch, 1.0 * inch, 0.003 * inch)
    )
    assert r_in.squeeze_pct == pytest.approx(r_mm.squeeze_pct, rel=1e-12)
    assert r_in.total_compression_force_n == pytest.approx(r_mm.total_compression_force_n, rel=1e-12)

    for obj in (
        shore_a_to_modulus_mpa(70.0),
        evaluate_mooney_rivlin_stress([1.0, 1.2], 0.8, 0.2),
        r_mm,
    ):
        assert json.loads(json.dumps(obj.to_dict())) is not None

    with pytest.raises(TypeError):
        analyze_oring_gland(ORingGlandSpec(3.53, 2.8 * mm, 4.8 * mm, 28.0 * mm, 0.05 * mm))
    with pytest.raises(ValueError, match='shore_a'):
        shore_a_to_modulus_mpa(105.0)
    with pytest.raises(ValueError, match='gland_depth'):
        analyze_oring_gland(ORingGlandSpec(3.53 * mm, 3.60 * mm, 4.8 * mm, 28.0 * mm, 0.05 * mm))
    with pytest.raises(ValueError, match='mode'):
        evaluate_mooney_rivlin_stress([1.2], 0.8, 0.2, mode='triaxial')

    code = (
        'import sys; '
        'import kenforma.fem.hyperelastic_seal as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "analyze_oring_gland")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
