"""Tests for kenforma.solver.solver_convergence_trace."""

from __future__ import annotations

import json
import pytest

from kenforma.solver.solver_convergence_trace import (
    SolverConvergenceTrace,
    classify_trust_region_gain,
)


def test_clean_convergence_trace_and_json_export() -> None:
    trace = SolverConvergenceTrace("flange_profile", residual_tol=1e-9)
    trace.record(residual_norm=1e-1, step_norm=0.5, lambda_damping=1e-3, rho_gain=0.9, pcg_iters=4, accepted=True)
    trace.record(residual_norm=1e-5, step_norm=0.05, lambda_damping=3e-4, rho_gain=0.95, pcg_iters=3, accepted=True)
    trace.record(residual_norm=1e-11, step_norm=1e-6, lambda_damping=1e-4, rho_gain=0.99, pcg_iters=2, accepted=True)

    summary = trace.summary()
    assert summary.converged is True
    assert summary.n_iterations == 3
    assert summary.n_accepted == 3
    assert summary.total_pcg_iters == 9
    assert summary.stall.stalled is False
    assert summary.recommended_action.strategy == "CONVERGED"

    parsed = json.loads(trace.to_json())
    assert parsed["sketch_name"] == "flange_profile"
    assert parsed["converged"] is True
    assert len(parsed["records"]) == 3


def test_stall_detection_oscillation_plateau_and_damping_explosion() -> None:
    # Oscillation -> INCREASE_DAMPING
    osc = SolverConvergenceTrace("osc_sk")
    for r in (0.5, 0.2, 0.45, 0.18, 0.42):
        osc.record(residual_norm=r, step_norm=0.1, lambda_damping=1e-2, rho_gain=0.2, pcg_iters=5, accepted=True)
    s_osc = osc.summary()
    assert s_osc.stall.stalled is True
    assert s_osc.stall.kind == "OSCILLATION"
    assert s_osc.recommended_action.strategy == "INCREASE_DAMPING"
    assert s_osc.recommended_action.next_lambda > 1e-2

    # Plateau -> PERTURB_ESCAPE
    plat = SolverConvergenceTrace("plat_sk")
    for r in (0.1000, 0.09999, 0.09998, 0.09997):
        plat.record(residual_norm=r, step_norm=1e-4, lambda_damping=1e-1, rho_gain=0.1, pcg_iters=6, accepted=True)
    s_plat = plat.summary()
    assert s_plat.stall.kind == "PLATEAU"
    assert s_plat.recommended_action.strategy == "PERTURB_ESCAPE"
    assert s_plat.recommended_action.perturbation_scale > 0.0

    # Damping explosion -> SWITCH_SVD_FALLBACK
    exp = SolverConvergenceTrace("exp_sk")
    exp.record(residual_norm=0.2, step_norm=1e-7, lambda_damping=1e9, rho_gain=-0.5, pcg_iters=10, accepted=False)
    s_exp = exp.summary()
    assert s_exp.stall.kind == "DAMPING_EXPLOSION"
    assert s_exp.recommended_action.strategy == "SWITCH_SVD_FALLBACK"


def test_trust_region_gain_classification() -> None:
    assert classify_trust_region_gain(-0.1) == "REJECT"
    assert classify_trust_region_gain(0.1) == "POOR"
    assert classify_trust_region_gain(0.5) == "GOOD"
    assert classify_trust_region_gain(0.9) == "EXCELLENT"
    assert classify_trust_region_gain(float("nan")) == "REJECT"
    assert pytest.approx(1.0) == 1.0
