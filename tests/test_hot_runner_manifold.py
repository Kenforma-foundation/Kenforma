"""Tests for multi-cavity hot-runner H-manifold rheology & thermal sizing."""

from __future__ import annotations

import json

import pytest

from kenforma.mold.hot_runner_manifold import (
    HOT_RUNNER_PRESETS,
    HotRunnerManifoldSpec,
    analyze_hot_runner_manifold,
)
from kenforma.units import mm


def test_hot_runner_presets_and_json_roundtrip() -> None:
    for name, spec in HOT_RUNNER_PRESETS.items():
        res = analyze_hot_runner_manifold(spec)
        assert res.total_pressure_drop_mpa > 0.0, name
        assert res.nozzle_pressure_drop_mpa <= res.total_pressure_drop_mpa, name
        assert res.viscous_shear_delta_t_c > 0.0, name
        assert res.residence_time_s > 0.0, name
        assert res.heater_power_w > 100.0, name
        assert res.recommended_preload_gap_mm > res.manifold_expansion_z_mm, name
        assert res.design_acceptable is True, name
        payload = json.dumps(res.to_dict())
        assert '"design_acceptable": true' in payload


def test_smaller_nozzle_increases_pressure_drop_and_shear_heating() -> None:
    base = HOT_RUNNER_PRESETS["medical_pp_8cav"]
    tight = HotRunnerManifoldSpec(
        n_cavities=base.n_cavities,
        sprue_diameter=base.sprue_diameter,
        runner_diameter=base.runner_diameter,
        main_runner_span=base.main_runner_span,
        branch_runner_span=base.branch_runner_span,
        nozzle_orifice_diameter=1.4 * mm,
        shot_weight_per_cavity_g=base.shot_weight_per_cavity_g,
        fill_time_s=base.fill_time_s,
        cycle_time_s=base.cycle_time_s,
    )
    r_base = analyze_hot_runner_manifold(base)
    r_tight = analyze_hot_runner_manifold(tight)
    assert r_tight.total_pressure_drop_mpa > r_base.total_pressure_drop_mpa
    assert r_tight.viscous_shear_delta_t_c > r_base.viscous_shear_delta_t_c


def test_validation_rejects_unbalanced_cavities_and_bare_numbers() -> None:
    with pytest.raises(ValueError):
        HotRunnerManifoldSpec(n_cavities=6).validate()
    with pytest.raises(TypeError):
        HotRunnerManifoldSpec(runner_diameter=8.0).validate()  # type: ignore[arg-type]
