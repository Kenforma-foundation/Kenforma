"""Tests for AI Design-Optimization Closed-Loop Agent (Sprint 130 Track 1)."""

from __future__ import annotations

import pytest

from kenforma.ai.design_optimizer_loop import (
    DesignOptimizationSpec,
    run_design_optimization_loop,
)


def test_coordinate_search_reduces_mass_satisfying_all_coupled_constraints() -> None:
    spec = DesignOptimizationSpec(
        part_id="OPT-BEAM-130",
        initial_width_mm=45.0,
        initial_height_mm=55.0,
        initial_fillet_mm=3.0,
    )
    rep = run_design_optimization_loop(spec, method="coordinate_search")
    assert rep.optimal.feasible is True
    assert rep.optimal.mass_kg < rep.initial.mass_kg
    assert rep.mass_reduction_pct > 20.0
    assert rep.optimal.yield_sf >= spec.min_yield_sf
    assert rep.optimal.buckling_sf >= spec.min_buckling_sf
    assert rep.optimal.fatigue_sf >= spec.min_fatigue_sf
    assert rep.optimal.dfm_ok is True
    assert rep.digital_thread.chain_complete is True
    assert rep.merkle_proof_verified is True
    assert len(rep.digital_thread.merkle_root_hex) == 64

    # Deterministic repeat produces identical Merkle root
    rep2 = run_design_optimization_loop(spec, method="coordinate_search")
    assert rep2.digital_thread.merkle_root_hex == rep.digital_thread.merkle_root_hex
    assert rep.to_dict()["schema"] == "kenforma.design_optimizer_loop.v1"


def test_nelder_mead_converges_and_invalid_method_raises() -> None:
    spec = DesignOptimizationSpec(initial_width_mm=40.0, initial_height_mm=50.0)
    rep = run_design_optimization_loop(spec, method="nelder_mead")
    assert rep.optimal.feasible is True
    assert rep.optimal.mass_kg < rep.initial.mass_kg
    assert rep.merkle_proof_verified is True

    with pytest.raises(ValueError, match="Unsupported optimization method"):
        run_design_optimization_loop(spec, method="genetic_magic")
