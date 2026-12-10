"""Tests for Hero Assembly v12: 7-solid OCC 6000m deep-subsea ROV thruster."""
from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.features.occ_hero_rov_thruster import (
    ROVThrusterSpec,
    build_hero_rov_thruster_assembly,
    compute_rov_thruster_performance,
    export_hero_rov_thruster_step,
)


def test_zero_occ_import_and_6000m_implosion_thrust() -> None:
    perf = compute_rov_thruster_performance(ROVThrusterSpec())
    assert 59.0 < perf.hydrostatic_pressure_mpa < 62.0
    assert perf.implosion_yield_sf > 3.0
    assert perf.implosion_buckling_sf > 5.0
    assert perf.bollard_thrust_n > 1000.0
    assert perf.rated_for_depth is True


@pytest.mark.occ
def test_hero_rov_thruster_7_solids_valid_and_step_export(tmp_path: Path) -> None:
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer

    asm = build_hero_rov_thruster_assembly()
    assert asm.n_solids == 7
    assert asm.all_valid is True
    assert asm.total_volume_mm3 > 500000.0
    assert asm.total_mass_kg > 2.0
    assert abs(asm.center_of_mass_mm[0]) < 1e-2

    exp = TopExp_Explorer(asm.compound, TopAbs_SOLID)
    n_occ_solids = 0
    while exp.More():
        n_occ_solids += 1
        exp.Next()
    assert n_occ_solids == 7

    step_path = export_hero_rov_thruster_step(asm, tmp_path / "hero_rov_thruster.step")
    assert step_path.exists()
    assert step_path.stat().st_size > 5000
