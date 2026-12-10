"""Tests for minimum-energy elastica/catenary flexible hose spline solver."""

from __future__ import annotations

import pytest

from kenforma.routing.flexible_hose_catenary import (
    FlexibleHoseSpec,
    solve_flexible_hose,
)


def test_fixed_length_hose_achieves_target_length_and_gravity_sag() -> None:
    spec = FlexibleHoseSpec(
        hose_id="HYD-HOSE-01",
        start_mm=(0.0, 0.0, 100.0),
        end_mm=(300.0, 0.0, 100.0),
        start_tangent=(1.0, 0.0, 0.0),
        end_tangent=(1.0, 0.0, 0.0),
        hose_length_mm=315.0,
        outer_diam_mm=12.0,
        min_bend_radius_mm=48.0,
    )
    res = solve_flexible_hose(spec)
    assert res.length_error_pct < 0.05
    assert res.max_sag_mm > 20.0
    assert res.bend_radius_ok is True
    assert res.min_bend_radius_mm >= 48.0
    assert res.bending_energy_mj > 0.0
    assert res.gravity_energy_mj > 0.0
    # Endpoints match exactly
    assert res.centerline_mm[0] == (0.0, 0.0, 100.0)
    assert res.centerline_mm[-1] == (300.0, 0.0, 100.0)


def test_tight_kink_flags_bend_radius_violation_and_determinism() -> None:
    tight = FlexibleHoseSpec(
        hose_id="TIGHT-01",
        start_mm=(0.0, 0.0, 0.0),
        end_mm=(100.0, 0.0, 0.0),
        start_tangent=(1.0, 0.0, 0.0),
        end_tangent=(1.0, 0.0, 0.0),
        hose_length_mm=220.0,
        min_bend_radius_mm=80.0,
    )
    r1 = solve_flexible_hose(tight)
    r2 = solve_flexible_hose(tight)
    assert r1.sha256 == r2.sha256
    assert r1.bend_radius_ok is False

    with pytest.raises(ValueError, match="must exceed chord"):
        FlexibleHoseSpec("BAD", (0.0, 0.0, 0.0), (100.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 0.0, 0.0), 90.0)
