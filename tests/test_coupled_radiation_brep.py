"""Tests for live OCC B-Rep spacecraft radiative thermal & MLI leak engine."""
from __future__ import annotations

import pytest

from kenforma.physics.coupled_radiation_brep import (
    analyze_brep_spacecraft_radiation,
    solve_spacecraft_radiation_balance,
)


def test_zero_occ_stefan_boltzmann_equilibrium() -> None:
    low_q = solve_spacecraft_radiation_balance(
        radiator_area_m2=0.5,
        mli_area_m2=2.0,
        internal_dissipation_w=80.0,
    )
    high_q = solve_spacecraft_radiation_balance(
        radiator_area_m2=0.5,
        mli_area_m2=2.0,
        internal_dissipation_w=250.0,
    )
    assert high_q.equilibrium_temp_k > low_q.equilibrium_temp_k
    assert low_q.passed is True
    assert low_q.mli_leak_w > 0.0


@pytest.mark.occ
def test_live_occ_spacecraft_bus_radiator_balance() -> None:
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox

    # 600 x 500 x 300 mm spacecraft bus -> +Z radiator = 0.30 m^2
    bus = BRepPrimAPI_MakeBox(600.0, 500.0, 300.0).Shape()
    rep = analyze_brep_spacecraft_radiation(bus, internal_dissipation_w=60.0, max_allowable_temp_c=65.0)
    assert abs(rep.radiator_area_m2 - 0.30) < 1e-3
    assert rep.mli_area_m2 > 0.8
    assert rep.passed is True
