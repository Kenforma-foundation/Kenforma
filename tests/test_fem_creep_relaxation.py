"""Tests for kenforma.fem.creep_relaxation (pure-Python + NumPy, zero OCC/Qt)."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.fem.creep_relaxation import (
    CREEP_ALLOY_PRESETS,
    CreepAlloySpec,
    CreepDutyStage,
    analyze_norton_creep,
    analyze_robinson_creep_duty,
    analyze_stress_relaxation,
    compute_lmp_value,
    predict_larson_miller_rupture,
)


@pytest.mark.parametrize('alloy_name', ['Inconel_718', 'Ti_6Al_4V', 'SS_316H', 'CrMo_P91'])
def test_all_four_alloy_presets_norton_and_lmp(alloy_name: str) -> None:
    nc = analyze_norton_creep(stress_mpa=200.0, temp_c=450.0, alloy=alloy_name, duration_hours=100.0)
    lm = predict_larson_miller_rupture(stress_mpa=200.0, temp_c=450.0, alloy=alloy_name)
    assert nc.creep_strain_rate_per_hr > 0.0
    assert nc.time_to_critical_strain_hr > 0.0
    assert nc.strain_at_duration == pytest.approx(nc.creep_strain_rate_per_hr * 100.0, rel=1e-12)
    assert lm.rupture_life_hours > 0.0
    # Exact LMP roundtrip: T_K * (C + log10(t_r)) == lmp_value
    assert compute_lmp_value(450.0, lm.rupture_life_hours, lm.lmp_c) == pytest.approx(lm.lmp_value, rel=1e-9)


def test_norton_power_law_and_arrhenius_monotonicity() -> None:
    al = CREEP_ALLOY_PRESETS['inconel_718']
    c1 = analyze_norton_creep(200.0, 650.0, 'Inconel_718')
    c2 = analyze_norton_creep(400.0, 650.0, 'Inconel_718')
    c_hot = analyze_norton_creep(200.0, 720.0, 'Inconel_718')

    assert c2.creep_strain_rate_per_hr == pytest.approx(c1.creep_strain_rate_per_hr * (2.0 ** al.norton_n), rel=1e-9)
    assert c_hot.creep_strain_rate_per_hr > c1.creep_strain_rate_per_hr
    assert c_hot.time_to_critical_strain_hr < c1.time_to_critical_strain_hr
    assert c_hot.exceeds_service_temp is True


def test_robinson_linear_creep_damage_summation() -> None:
    r_lo = predict_larson_miller_rupture(400.0, 620.0, 'Inconel_718')
    r_hi = predict_larson_miller_rupture(600.0, 650.0, 'Inconel_718')
    stages = [
        CreepDutyStage(400.0, 620.0, 0.25 * r_lo.rupture_life_hours),
        CreepDutyStage(600.0, 650.0, 0.35 * r_hi.rupture_life_hours),
    ]
    duty = analyze_robinson_creep_duty(stages, alloy='Inconel_718')
    assert duty.cumulative_damage == pytest.approx(0.60, rel=1e-9)
    assert duty.passes_robinson is True
    assert duty.remaining_life_factor == pytest.approx(1.0 / 0.60, rel=1e-9)

    fail_duty = analyze_robinson_creep_duty(
        [CreepDutyStage(600.0, 650.0, 1.5 * r_hi.rupture_life_hours)], alloy='Inconel_718'
    )
    assert fail_duty.cumulative_damage == pytest.approx(1.5, rel=1e-9)
    assert fail_duty.passes_robinson is False


def test_stress_relaxation_closed_form_ode_and_maxwell_limit() -> None:
    rel = analyze_stress_relaxation(
        initial_stress_mpa=500.0, temp_c=650.0, duration_hours=1000.0,
        alloy='Inconel_718', min_required_stress_mpa=300.0, n_points=51,
    )
    assert rel.stress_curve_mpa[0] == pytest.approx(500.0, abs=1e-12)
    assert 0.0 < rel.final_stress_mpa < 500.0
    assert all(rel.stress_curve_mpa[i] >= rel.stress_curve_mpa[i + 1] for i in range(len(rel.stress_curve_mpa) - 1))
    assert rel.preload_loss_pct == pytest.approx(100.0 * (1.0 - rel.remaining_preload_ratio), rel=1e-12)
    assert rel.passes_preload == (rel.final_stress_mpa >= 300.0)

    # Verify exact Maxwell n=1 exponential relaxation sigma(t) = sigma0 * exp(-E*B*t)
    maxwell = CreepAlloySpec('Maxwell', 1e-4, 1.0, 100.0, 20.0, 25000.0, 4000.0, 100.0, 600.0)
    m_res = analyze_stress_relaxation(200.0, 500.0, 50.0, alloy=maxwell)
    b_rate = 1e-4 * math.exp(-100.0 / (8.314462618e-3 * 773.15))
    expected_final = 200.0 * math.exp(-100e3 * b_rate * 50.0)
    assert m_res.final_stress_mpa == pytest.approx(expected_final, rel=1e-12)


def test_json_roundtrip_and_refusals() -> None:
    for obj in (
        analyze_norton_creep(300.0, 600.0, 'CrMo_P91'),
        predict_larson_miller_rupture(300.0, 600.0, 'CrMo_P91'),
        analyze_robinson_creep_duty([CreepDutyStage(200.0, 600.0, 100.0)], 'SS_316H'),
        analyze_stress_relaxation(300.0, 600.0, 500.0, 'SS_316H'),
    ):
        assert json.loads(json.dumps(obj.to_dict())) is not None

    with pytest.raises(ValueError, match='Unknown alloy'):
        analyze_norton_creep(200.0, 500.0, 'unobtanium')
    with pytest.raises(ValueError, match='-273.15'):
        analyze_norton_creep(200.0, -300.0, 'Inconel_718')
    with pytest.raises(ValueError, match='at least one'):
        analyze_robinson_creep_duty([], 'Inconel_718')
    with pytest.raises(TypeError):
        analyze_norton_creep('200', 500.0, 'Inconel_718')  # type: ignore[arg-type]


def test_zero_occ_qt_opengl_import_hygiene() -> None:
    code = (
        'import sys; '
        'import kenforma.fem.creep_relaxation as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "analyze_stress_relaxation")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
