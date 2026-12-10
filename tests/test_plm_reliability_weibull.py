"""Tests for PLM v8: Reliability MTBF, Weibull Life & Redundancy (MIL-HDBK-217)."""

from __future__ import annotations

import itertools
import json
import math
import subprocess
import sys

import pytest

from kenforma.plm.reliability_weibull import (
    BOLTZMANN_EV_PER_K,
    HOURS_PER_FIT_BASIS,
    MIL_HDBK_217_ENV_FACTORS,
    ComponentReliabilitySpec,
    analyze_weibull_life,
    compute_arrhenius_acceleration,
    evaluate_system_reliability,
    weibull_b_life,
    weibull_curve,
)


def test_zero_occ_qt_gl_import_probe() -> None:
    """Module must import cleanly without OCC, PyQt6, or OpenGL."""
    code = (
        "import sys; "
        "import kenforma.plm.reliability_weibull as rw; "
        "bad = [m for m in sys.modules if m.startswith(('OCC', 'PyQt6', 'OpenGL'))]; "
        "assert not bad, f'Forbidden imports loaded: {bad}'"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_weibull_exponential_special_case() -> None:
    """beta == 1 reduces to exponential: MTTF == eta, constant h(t) == 1/eta."""
    eta = 10_000.0
    res = analyze_weibull_life(beta=1.0, eta_hours=eta, mission_hours=eta)
    assert res.failure_regime == "constant_random"
    assert res.mttf_hours == pytest.approx(eta, rel=1e-12)
    assert res.reliability == pytest.approx(math.exp(-1.0), rel=1e-12)
    assert res.unreliability == pytest.approx(1.0 - math.exp(-1.0), rel=1e-12)
    assert res.hazard_rate_per_hour == pytest.approx(1.0 / eta, rel=1e-12)
    assert res.b10_hours == pytest.approx(-eta * math.log(0.9), rel=1e-12)
    assert res.b50_hours == pytest.approx(eta * math.log(2.0), rel=1e-12)

    t0 = analyze_weibull_life(beta=1.0, eta_hours=eta, mission_hours=0.0)
    assert t0.reliability == 1.0
    assert t0.hazard_rate_per_hour == pytest.approx(1.0 / eta, rel=1e-12)


def test_weibull_wear_out_and_infant_mortality() -> None:
    """Wear-out (beta > 1) has increasing hazard; infant mortality (beta < 1) decreasing."""
    w_early = analyze_weibull_life(beta=2.5, eta_hours=5000.0, mission_hours=1000.0)
    w_late = analyze_weibull_life(
        beta=2.5,
        eta_hours=5000.0,
        mission_hours=4000.0,
        b_percentiles=(5.0, 10.0, 50.0, 90.0),
    )
    assert w_early.failure_regime == "wear_out"
    assert w_late.hazard_rate_per_hour > w_early.hazard_rate_per_hour
    assert w_late.reliability < w_early.reliability
    assert w_late.mttf_hours == pytest.approx(5000.0 * math.gamma(1.0 + 1.0 / 2.5), rel=1e-12)
    assert set(w_late.percentiles_hours) == {"B5", "B10", "B50", "B90"}
    assert w_late.percentiles_hours["B5"] < w_late.b10_hours < w_late.b50_hours
    assert analyze_weibull_life(beta=2.5, eta_hours=5000.0, mission_hours=0.0).hazard_rate_per_hour == 0.0

    inf_early = analyze_weibull_life(beta=0.6, eta_hours=5000.0, mission_hours=500.0)
    inf_late = analyze_weibull_life(beta=0.6, eta_hours=5000.0, mission_hours=2000.0)
    assert inf_early.failure_regime == "infant_mortality"
    assert inf_late.hazard_rate_per_hour < inf_early.hazard_rate_per_hour
    assert math.isinf(
        analyze_weibull_life(beta=0.6, eta_hours=5000.0, mission_hours=0.0).hazard_rate_per_hour
    )

    payload = json.loads(json.dumps(w_late.to_dict()))
    assert payload["failure_regime"] == "wear_out"
    assert payload["b10_hours"] == pytest.approx(w_late.b10_hours)


def test_weibull_curve_monotonic() -> None:
    """Sampled Weibull curve starts at R=1 and decreases monotonically."""
    curve = weibull_curve(beta=1.8, eta_hours=2000.0, t_max_hours=4000.0, n_points=11)
    assert len(curve["hours"]) == 11
    assert curve["hours"][0] == 0.0
    assert curve["hours"][-1] == pytest.approx(4000.0)
    assert curve["reliability"][0] == pytest.approx(1.0)
    for idx in range(len(curve["reliability"]) - 1):
        assert curve["reliability"][idx] > curve["reliability"][idx + 1]
        assert curve["reliability"][idx] + curve["unreliability"][idx] == pytest.approx(1.0)


def test_arrhenius_thermal_acceleration() -> None:
    """Higher test temperature accelerates aging (AF > 1) and scales hours/FIT."""
    ea = 0.7
    t_use = 40.0
    t_test = 125.0
    res = compute_arrhenius_acceleration(
        activation_energy_ev=ea,
        t_use_c=t_use,
        t_test_c=t_test,
        test_hours=1000.0,
        base_fit=25.0,
    )
    expected_af = math.exp((ea / BOLTZMANN_EV_PER_K) * (1.0 / (t_use + 273.15) - 1.0 / (t_test + 273.15)))
    assert res.acceleration_factor > 1.0
    assert res.acceleration_factor == pytest.approx(expected_af, rel=1e-12)
    assert res.equivalent_field_hours == pytest.approx(1000.0 * expected_af, rel=1e-12)
    assert res.accelerated_fit == pytest.approx(25.0 * expected_af, rel=1e-12)

    same = compute_arrhenius_acceleration(0.7, 55.0, 55.0)
    assert same.acceleration_factor == pytest.approx(1.0, rel=1e-12)
    cooler = compute_arrhenius_acceleration(0.7, 85.0, 25.0)
    assert 0.0 < cooler.acceleration_factor < 1.0

    data = json.loads(json.dumps(res.to_dict()))
    assert data["acceleration_factor"] == pytest.approx(expected_af)


def test_series_mil_hdbk_217_fit_and_mtbf_rollup() -> None:
    """Series MIL-HDBK-217 parts-count sums FITs and gives MTBF = 1e9 / sum(FIT)."""
    specs = [
        ComponentReliabilitySpec(
            name="MCU",
            qty=1,
            failure_rate_fit=120.0,
            environment_factor=MIL_HDBK_217_ENV_FACTORS["GF"],
            quality_factor=1.5,
        ),
        ComponentReliabilitySpec(
            name="MOSFET",
            qty=4,
            failure_rate_fit=30.0,
            environment_factor=MIL_HDBK_217_ENV_FACTORS["GB"],
            temperature_factor=2.0,
        ),
    ]
    t = 8760.0
    res = evaluate_system_reliability(specs, mission_hours=t, topology="series")

    expected_fit = 120.0 * 2.0 * 1.5 + 4 * (30.0 * 1.0 * 2.0)
    assert res.total_units == 5
    assert res.k_required == 5
    assert res.series_fit_sum == pytest.approx(expected_fit, rel=1e-12)
    assert res.equivalent_system_fit == pytest.approx(expected_fit, rel=1e-12)
    assert res.system_mtbf_hours == pytest.approx(HOURS_PER_FIT_BASIS / expected_fit, rel=1e-12)
    assert res.system_reliability == pytest.approx(math.exp(-expected_fit * t / HOURS_PER_FIT_BASIS), rel=1e-12)

    md = res.to_markdown()
    assert "MCU" in md and "MOSFET" in md and "series" in md
    payload = json.loads(json.dumps(res.to_dict()))
    assert payload["equivalent_system_fit"] == pytest.approx(expected_fit)


def test_parallel_and_k_of_n_redundancy_identities() -> None:
    """Parallel, 2-of-3 TMR, and boundary k=1 / k=n match closed-form formulas."""
    spec = [ComponentReliabilitySpec(name="PSU", qty=3, failure_rate_fit=5000.0)]
    t = 10_000.0

    r_unit = math.exp(-5000.0 * t / HOURS_PER_FIT_BASIS)
    series_res = evaluate_system_reliability(spec, t, topology="series")
    parallel_res = evaluate_system_reliability(spec, t, topology="parallel")
    tmr_res = evaluate_system_reliability(spec, t, topology="k_of_n", k_required=2)
    k1_res = evaluate_system_reliability(spec, t, topology="k_of_n", k_required=1)
    k3_res = evaluate_system_reliability(spec, t, topology="k_of_n", k_required=3)

    assert series_res.system_reliability == pytest.approx(r_unit ** 3, rel=1e-12)
    assert parallel_res.system_reliability == pytest.approx(1.0 - (1.0 - r_unit) ** 3, rel=1e-12)
    assert tmr_res.system_reliability == pytest.approx(3.0 * (r_unit ** 2) - 2.0 * (r_unit ** 3), rel=1e-12)
    assert k1_res.system_reliability == pytest.approx(parallel_res.system_reliability, rel=1e-12)
    assert k3_res.system_reliability == pytest.approx(series_res.system_reliability, rel=1e-12)
    assert parallel_res.system_mtbf_hours > tmr_res.system_mtbf_hours > series_res.system_mtbf_hours


def test_heterogeneous_k_of_n_matches_exact_enumeration() -> None:
    """Heterogeneous k-of-n DP matches brute-force enumeration over 2^n states."""
    specs = [
        ComponentReliabilitySpec(name="BearingA", qty=1, beta=2.0, eta_hours=20_000.0),
        ComponentReliabilitySpec(name="BearingB", qty=1, beta=1.5, eta_hours=15_000.0),
        ComponentReliabilitySpec(name="SensorC", qty=2, failure_rate_fit=25_000.0),
    ]
    t = 5000.0
    res = evaluate_system_reliability(specs, mission_hours=t, topology="k_of_n", k_required=3)

    unit_rs: list[float] = []
    for item in res.items:
        unit_rs.extend([item.unit_reliability] * item.qty)

    exact = 0.0
    for bits in itertools.product((0, 1), repeat=len(unit_rs)):
        if sum(bits) >= 3:
            prob = 1.0
            for alive, r in zip(bits, unit_rs):
                prob *= r if alive else (1.0 - r)
            exact += prob

    assert res.system_reliability == pytest.approx(exact, rel=1e-12)


def test_validation_refusals() -> None:
    """Invalid parameters raise clear ValueError diagnostics."""
    with pytest.raises(ValueError, match="beta"):
        analyze_weibull_life(beta=0.0, eta_hours=1000.0, mission_hours=100.0)
    with pytest.raises(ValueError, match="eta_hours"):
        analyze_weibull_life(beta=1.5, eta_hours=-10.0, mission_hours=100.0)
    with pytest.raises(ValueError, match="mission_hours"):
        analyze_weibull_life(beta=1.5, eta_hours=1000.0, mission_hours=-1.0)
    with pytest.raises(ValueError, match="b_pct"):
        weibull_b_life(beta=1.5, eta_hours=1000.0, b_pct=100.0)
    with pytest.raises(ValueError, match="n_points"):
        weibull_curve(beta=1.5, eta_hours=1000.0, t_max_hours=2000.0, n_points=1)
    with pytest.raises(ValueError, match="activation_energy_ev"):
        compute_arrhenius_acceleration(0.0, 25.0, 85.0)
    with pytest.raises(ValueError, match="t_use_k"):
        compute_arrhenius_acceleration(0.7, -300.0, 85.0)
    with pytest.raises(ValueError, match="non-empty"):
        evaluate_system_reliability([], mission_hours=1000.0)
    with pytest.raises(ValueError, match="topology"):
        evaluate_system_reliability(
            [ComponentReliabilitySpec(name="R1", failure_rate_fit=10.0)],
            mission_hours=1000.0,
            topology="mesh",
        )
    with pytest.raises(ValueError, match="k_required"):
        evaluate_system_reliability(
            [ComponentReliabilitySpec(name="R1", qty=2, failure_rate_fit=10.0)],
            mission_hours=1000.0,
            topology="k_of_n",
            k_required=3,
        )
    with pytest.raises(ValueError, match="either failure_rate_fit or"):
        evaluate_system_reliability(
            [ComponentReliabilitySpec(name="Bad", failure_rate_fit=10.0, beta=2.0, eta_hours=1000.0)],
            mission_hours=1000.0,
        )
